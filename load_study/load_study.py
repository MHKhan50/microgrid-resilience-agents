"""Can a microgrid size its evening reserve from a load forecast, and which training window keeps it safe in winter?

Data: UCI "Individual household electric power consumption" (Hebrail & Berard, 2012; doi:10.24432/C58K54;
CC BY 4.0): one house near Paris, one-minute readings, December 2006 - November 2010. Downloaded at run time.
Resampled to hourly mean active power (kW); gaps of up to 3 hours interpolated, longer gaps left out.

Task: at 15:00 each day, forecast the 17:00-22:00 evening load (the hours a small microgrid must cover from storage).
Models: seasonal naive (same hours yesterday; same hours a week ago), ridge regression and gradient boosting on lags,
hour, weekday and month. Training windows, refitted every 28 days: expanding (all history) vs recent (last 8 weeks).
Test period: December 2008 - November 2010 (two full years). Reported overall and for winter (Dec-Feb):
MAE of hourly load, and the evening peak under-forecast rate: the share of days whose actual peak exceeded the
forecast peak by more than 20% (the reserve would have run short).
"""

from __future__ import annotations

import argparse
import json
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

URL = "https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip"
EVENING = list(range(17, 23))
TEST_START = "2008-12-01"


def download(cache: Path) -> pd.Series:
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / "household_power.zip"
    if not f.exists():
        urllib.request.urlretrieve(URL, f)
    with zipfile.ZipFile(f) as z:
        name = next(n for n in z.namelist() if n.endswith(".txt"))
        df = pd.read_csv(
            z.open(name),
            sep=";",
            na_values="?",
            usecols=["Date", "Time", "Global_active_power"],
            dtype={"Global_active_power": float},
        )
    t = pd.to_datetime(df.Date + " " + df.Time, format="%d/%m/%Y %H:%M:%S")
    return hourly(pd.Series(df.Global_active_power.to_numpy(), index=t))


def hourly(minute: pd.Series) -> pd.Series:
    h = minute.resample("1h").mean()
    return h.interpolate(limit=3, limit_area="inside")


def features(h: pd.Series) -> pd.DataFrame:
    """One row per (day, evening hour); every feature is known at 15:00 that day."""
    df = pd.DataFrame({"y": h})
    df["hour"], df["dow"], df["month"] = df.index.hour, df.index.dayofweek, df.index.month
    df["lag24"] = h.shift(24)
    df["lag168"] = h.shift(168)
    df["lag48"] = h.shift(48)
    at15 = h.where(h.index.hour == 14).ffill()  # last complete hour before 15:00 (14:00-15:00)
    df["now"] = at15
    day_mean = h.rolling(24).mean().where(h.index.hour == 14).ffill()
    df["mean24_at15"] = day_mean
    df = df[df.hour.isin(EVENING)].dropna()
    df["day"] = df.index.normalize()
    return df


X_COLS = ["hour", "dow", "month", "lag24", "lag48", "lag168", "now", "mean24_at15"]


def forecast(
    df: pd.DataFrame,
    model: str,
    window: str,
    refit_days: int = 28,
    recent_weeks: int = 8,
    seed=0,
    quantile: float | None = None,
) -> pd.Series:
    if model == "naive_day":
        return df.lag24.loc[df.index >= TEST_START]
    if model == "naive_week":
        return df.lag168.loc[df.index >= TEST_START]
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    test_days = sorted(df.day[df.index >= TEST_START].unique())
    out = []
    for i in range(0, len(test_days), refit_days):
        start = test_days[i]
        end = test_days[min(i + refit_days, len(test_days)) - 1]
        tr = df[df.day < start]
        if window == "recent":
            tr = tr[tr.day >= start - pd.Timedelta(weeks=recent_weeks)]
        te = df[(df.day >= start) & (df.day <= end)]
        if model == "ridge":
            pre = ColumnTransformer(
                [("cat", OneHotEncoder(handle_unknown="ignore"), ["hour", "dow", "month"])], remainder=StandardScaler()
            )
            m = make_pipeline(pre, Ridge(alpha=1.0))
        elif quantile is not None:
            m = HistGradientBoostingRegressor(
                loss="quantile", quantile=quantile, max_iter=300, learning_rate=0.05, random_state=seed
            )
        else:
            m = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=seed)
        m.fit(tr[X_COLS], tr.y)
        out.append(pd.Series(np.clip(m.predict(te[X_COLS]), 0, None), index=te.index))
    return pd.concat(out)


def score(df: pd.DataFrame, pred: pd.Series, months=None, margin=0.2) -> dict:
    d = df.loc[pred.index].assign(pred=pred)
    if months:
        d = d[d.month.isin(months)]
    g = d.groupby("day").agg(peak=("y", "max"), fpeak=("pred", "max"))
    short = g.peak > (1 + margin) * g.fpeak
    return {
        "mae_kw": float((d.y - d.pred).abs().mean()),
        "peak_mae_kw": float((g.peak - g.fpeak).abs().mean()),
        "peak_underforecast_rate": float(short.mean()),
        "n_days": int(len(g)),
    }


def boot_diff(df, a: pd.Series, b: pd.Series, months=None, n=2000, seed=0):
    """Paired bootstrap over days: under-forecast rate of a minus b."""

    def per_day(p):
        d = df.loc[p.index].assign(pred=p)
        if months:
            d = d[d.month.isin(months)]
        g = d.groupby("day").agg(peak=("y", "max"), fpeak=("pred", "max"))
        return (g.peak > 1.2 * g.fpeak).astype(float)

    sa, sb = per_day(a), per_day(b)
    idx = sa.index.intersection(sb.index)
    d = (sa[idx] - sb[idx]).to_numpy()
    rng = np.random.default_rng(seed)
    bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(n)]
    return {"diff": float(d.mean()), "lo": float(np.quantile(bs, 0.025)), "hi": float(np.quantile(bs, 0.975))}


def study(h: pd.Series):
    df = features(h)
    preds = {"naive_day": forecast(df, "naive_day", "-"), "naive_week": forecast(df, "naive_week", "-")}
    for m in ("ridge", "boosting"):
        for w in ("expanding", "recent"):
            preds[f"{m}_{w}"] = forecast(df, m, w)
            print("done", m, w, flush=True)
    for q in (0.75, 0.9):  # upper forecasts for reserve sizing
        preds[f"boosting_q{int(q * 100)}"] = forecast(df, "boosting", "expanding", quantile=q)
        print("done quantile", q, flush=True)
    res = {
        k: {"all": score(df, p), "winter": score(df, p, months=[12, 1, 2]), "summer": score(df, p, months=[6, 7, 8])}
        for k, p in preds.items()
    }
    paired = {
        f"{m}: recent - expanding (winter)": boot_diff(df, preds[f"{m}_recent"], preds[f"{m}_expanding"], [12, 1, 2])
        for m in ("ridge", "boosting")
    }
    paired["boosting_expanding - naive_day (winter)"] = boot_diff(
        df, preds["boosting_expanding"], preds["naive_day"], [12, 1, 2]
    )
    for q in ("q75", "q90"):
        paired[f"boosting_{q} - naive_week (winter)"] = boot_diff(
            df, preds[f"boosting_{q}"], preds["naive_week"], [12, 1, 2]
        )
    return df, preds, res, paired


def figure(res: dict, out: Path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    keys = list(res)
    labels = [k.replace("_", "\n") for k in keys]
    col = {"summer": "#e8b400", "all": "#1f5fb4", "winter": "#c62828"}
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.3))
    x = np.arange(len(keys))
    w = 0.27
    for i, s in enumerate(("summer", "all", "winter")):
        ax[0].bar(x + (i - 1) * w, [res[k][s]["mae_kw"] for k in keys], w - 0.02, color=col[s], label=s)
        ax[1].bar(
            x + (i - 1) * w, [res[k][s]["peak_underforecast_rate"] for k in keys], w - 0.02, color=col[s], label=s
        )
    ax[0].set_title("Evening-hour MAE (kW)")
    ax[1].set_title("Days the evening peak beat the forecast by >20%")
    for a in ax:
        a.set_xticks(x, labels, fontsize=8)
        a.spines[["top", "right"]].set_visible(False)
        a.grid(axis="y", alpha=0.3)
        a.set_axisbelow(True)
        a.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "evening_load.png", dpi=150)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results")
    ap.add_argument("--cache", default="uci_cache")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    h = download(Path(a.cache))
    print(
        f"{len(h)} hours, {h.isna().mean():.3%} missing after interpolation, {h.index[0]} to {h.index[-1]}", flush=True
    )
    df, preds, res, paired = study(h)
    s = {
        "hours": int(len(h)),
        "missing_share": float(h.isna().mean()),
        "start": str(h.index[0]),
        "end": str(h.index[-1]),
        "test_start": TEST_START,
        "models": res,
        "paired": paired,
    }
    (out / "summary.json").write_text(json.dumps(s, indent=1))
    figure(res, out)
    print(
        json.dumps(
            {
                k: (round(v["winter"]["mae_kw"], 3), round(v["winter"]["peak_underforecast_rate"], 3))
                for k, v in res.items()
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
