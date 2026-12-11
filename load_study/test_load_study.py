import numpy as np, pandas as pd
import load_study as L


def synth(years=4, seed=0):
    idx = pd.date_range("2006-12-01", periods=24 * 365 * years, freq="1h")
    rng = np.random.default_rng(seed)
    winter = np.isin(idx.month, [12, 1, 2]).astype(float)
    y = 0.6 + 1.2 * np.isin(idx.hour, L.EVENING) * (1 + winter) + rng.gamma(2, 0.1, len(idx))
    return pd.Series(y, index=idx)


def test_hourly_interpolates_short_gaps_only():
    m = pd.Series(1.0, index=pd.date_range("2007-01-01", periods=60 * 10, freq="1min"))
    m.iloc[60:120] = np.nan; m.iloc[240:540] = np.nan        # 1 h gap, then 5 h gap
    h = L.hourly(m)
    assert h.iloc[1] == 1.0 and h.isna().sum() == 2         # 5 h gap: 3 interpolated (limit), 2 left missing


def test_features_known_at_15h():
    df = L.features(synth(1))
    assert set(df.hour) == set(L.EVENING)
    r = df.iloc[100]; h = synth(1)
    assert r.now == h[r.name.normalize() + pd.Timedelta(hours=14)]


def test_study_runs_and_scores():
    df, preds, res, paired = L.study(synth())
    assert res["boosting_expanding"]["all"]["mae_kw"] < res["naive_week"]["all"]["mae_kw"] + 0.2
    assert 0 <= res["ridge_recent"]["winter"]["peak_underforecast_rate"] <= 1
