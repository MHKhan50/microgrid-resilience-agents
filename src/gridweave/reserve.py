"""Will the battery last through tonight's outage? A planner for a home, shop or clinic with a battery/UPS.

    python -m gridweave.reserve load.csv --battery-kwh 10 --usable 0.8 --window 17-22 [--q 0.9] [--loads loads.csv]
    load.csv: time,kw    (any interval; an inverter or smart-meter export)
    loads.csv (optional): name,kw,priority   (1 = keep on longest)

The study (README, real-data section) found that the most accurate point forecast was the least safe for sizing a
reserve: smooth forecasts miss the evening peaks, and a 90th-percentile forecast cut short days by two-thirds. So
this tool plans from a quantile, not an average: tonight's energy need is the q-quantile of the same evening window
over the last 8 weeks. It backtests that rule on the meter's own history (how often it would have run short) and,
if the battery is too small, lists which loads to switch off, lowest priority first.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from datetime import datetime
from typing import Dict, List

import numpy as np


def evening_energy(path: str, start: int, end: int) -> Dict[str, float]:
    """kWh used in [start, end) each day, from samples of kW (trapezoid-free: mean kW x hours, per day)."""
    by_day = defaultdict(list)
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            t = datetime.fromisoformat(r["time"].strip().replace("Z", ""))
            if start <= t.hour < end:
                by_day[t.date().isoformat()].append(float(r["kw"]))
    return {d: float(np.mean(v)) * (end - start) for d, v in sorted(by_day.items()) if len(v) >= (end - start)}


def plan(energy: Dict[str, float], q: float = 0.9, weeks: int = 8) -> Dict:
    days = list(energy)
    n = weeks * 7
    hist = [energy[d] for d in days[-n:]]
    need = float(np.quantile(hist, q))
    # backtest: for each day after the first n, plan from the previous n days and see if it ran short
    short = [energy[days[i]] > np.quantile([energy[d] for d in days[i - n : i]], q) for i in range(n, len(days))]
    return {
        "need_kwh": round(need, 2),
        "typical_kwh": round(float(np.median(hist)), 2),
        "backtest_days": len(short),
        "short_rate": round(float(np.mean(short)), 3) if short else None,
    }


def shed(loads: List[Dict], deficit_kwh: float, hours: float) -> List[Dict]:
    """Switch off loads from the lowest priority until the deficit is covered."""
    out, saved = [], 0.0
    for ld in sorted(loads, key=lambda x: -int(x["priority"])):
        if saved >= deficit_kwh:
            break
        kwh = float(ld["kw"]) * hours
        out.append({"name": ld["name"], "saves_kwh": round(kwh, 2)})
        saved += kwh
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gridweave reserve")
    ap.add_argument("load")
    ap.add_argument("--battery-kwh", type=float, required=True)
    ap.add_argument("--usable", type=float, default=0.8, help="usable share of the battery (depth of discharge)")
    ap.add_argument("--window", default="17-22")
    ap.add_argument("--q", type=float, default=0.9)
    ap.add_argument("--loads")
    a = ap.parse_args(argv)
    s, e = (int(x) for x in a.window.split("-"))
    p = plan(evening_energy(a.load, s, e), a.q)
    have = a.battery_kwh * a.usable
    print(
        f"Tonight {s}:00-{e}:00: plan for {p['need_kwh']} kWh ({int(a.q * 100)}th percentile of the last 8 weeks; "
        f"a typical evening uses {p['typical_kwh']} kWh). Usable battery: {have:.1f} kWh."
    )
    if p["short_rate"] is not None:
        print(
            f"Backtest on this meter: planning this way would have run short on {p['short_rate']:.0%} of "
            f"{p['backtest_days']} evenings."
        )
    if have >= p["need_kwh"]:
        print("The battery should last.")
        return p
    deficit = p["need_kwh"] - have
    print(f"The battery is about {deficit:.1f} kWh short.")
    if a.loads:
        with open(a.loads, newline="") as fh:
            cut = shed(list(csv.DictReader(fh)), deficit, e - s)
        print("Switch off, in this order: " + ", ".join(f"{c['name']} (saves {c['saves_kwh']} kWh)" for c in cut))
    return p


if __name__ == "__main__":
    main()
