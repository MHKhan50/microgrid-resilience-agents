from __future__ import annotations

import argparse
import json
from pathlib import Path

from .engine import load_scenario, run_agents

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCENARIO = ROOT / "data" / "community_microgrid.json"


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(
        prog="gridweave", description="GridWeave local microgrid decision-support prototype"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="run the bundled synthetic microgrid scenario")
    demo.add_argument("--scenario", default=str(DEFAULT_SCENARIO))
    demo.add_argument("--output", default="")
    sub.add_parser("agents", help="list the agents in the workflow")
    _planner_parsers(sub)
    args = parser.parse_args(argv)
    if args.command in PLANNER:
        raise SystemExit(_planner(args))
    if args.command == "agents":
        print("TelemetryAgent -> ForecastAgent -> CriticalityAgent -> DispatchAgent -> EquityAgent -> SafetyAuditAgent")
        return
    result = run_agents(load_scenario(args.scenario))
    rendered = json.dumps(result, indent=2)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        print(f"Saved report: {args.output}")
    print(rendered)


PLANNER = {"plan", "pump", "faults", "rotate", "bill"}


def _planner_parsers(sub) -> None:
    p = sub.add_parser("plan", help="tomorrow hour by hour: solar, battery, grid, generator, cost, report")
    p.add_argument("--lat", type=float)
    p.add_argument("--lon", type=float)
    p.add_argument("--kwp", type=float, required=True, help="solar panels in kWp")
    p.add_argument("--weather-file", help="saved Open-Meteo JSON instead of fetching")
    p.add_argument("--load", type=float, default=1.0, help="flat load in kW (or --load-file)")
    p.add_argument("--load-file", help="CSV with 24 rows: hour,kw")
    p.add_argument("--battery-kwh", type=float, default=10)
    p.add_argument("--soc", type=float, default=0.5)
    p.add_argument("--generator-kw", type=float, default=0)
    p.add_argument("--no-grid", action="store_true")
    p.add_argument("--shedding", default="", help="hours without grid, e.g. '08-10,20-22'")
    p.add_argument("--grid-price", type=float, default=60)
    p.add_argument("--export-price", type=float, default=20)
    p.add_argument("--diesel-price", type=float, default=280)
    p.add_argument("--lang", choices=("en", "ur"), default="en")
    p.add_argument("--out", default="out")
    q = sub.add_parser("pump", help="tube-well hours in the sunniest part of tomorrow")
    q.add_argument("--kwp", type=float, required=True)
    q.add_argument("--pump-kw", type=float, required=True)
    q.add_argument("--hours", type=float, required=True)
    q.add_argument("--lat", type=float)
    q.add_argument("--lon", type=float)
    q.add_argument("--weather-file")
    f = sub.add_parser("faults", help="compare an inverter export with what the weather says it should produce")
    f.add_argument("inverter_csv")
    f.add_argument("--kwp", type=float, required=True)
    f.add_argument("--weather-file", required=True)
    r = sub.add_parser("rotate", help="fair rotation of cuts across non-critical sites")
    r.add_argument("--scenario", default=str(DEFAULT_SCENARIO))
    r.add_argument("--deficit-kw", type=float, required=True)
    r.add_argument("--hours", type=int, default=4)
    b = sub.add_parser("bill", help="net metering or net billing")
    b.add_argument("--import-kwh", type=float, required=True)
    b.add_argument("--export-kwh", type=float, required=True)
    b.add_argument("--import-price", type=float, required=True)
    b.add_argument("--export-price", type=float, required=True)
    b.add_argument("--netted", action="store_true")


def _weather(a):
    from . import planner

    if a.weather_file:
        return json.loads(Path(a.weather_file).read_text())
    if a.lat is None or a.lon is None:
        raise SystemExit("give --lat and --lon, or --weather-file")
    return planner.solar_forecast(a.lat, a.lon)


def _planner(a) -> int:
    import csv as _csv

    from . import planner

    if a.command == "bill":
        print(json.dumps(planner.net_metering(a.import_kwh, a.export_kwh, a.import_price, a.export_price, a.netted)))
        return 0
    if a.command == "rotate":
        raw = json.loads(Path(a.scenario).read_text())
        plan = planner.rotate_cuts(raw["sites"], a.deficit_kw, a.hours)
        for p in plan:
            print(f"hour {p['hour']}: cut {', '.join(p['cut']) or 'none'}  (still short {p['still_short_kw']} kW)")
        print("hours served:", planner.hours_served(plan, raw["sites"]))
        return 0
    if a.command == "faults":
        w = json.loads(Path(a.weather_file).read_text())
        exp = [x["pv_kw"] for x in planner.pv_hourly(w, a.kwp)]
        found = planner.faults(planner.read_inverter(Path(a.inverter_csv)), exp)
        print("\n".join(found) or "no faults found")
        return 1 if found else 0
    pv = [x["pv_kw"] for x in planner.pv_hourly(_weather(a), a.kwp)][24:48] or None
    if a.command == "pump":
        print(json.dumps(planner.pump_schedule(pv, [0.0] * 24, a.pump_kw, a.hours)))
        return 0
    if a.load_file:
        with open(a.load_file, encoding="utf-8") as fh:
            load = [float(r["kw"]) for r in _csv.DictReader(fh)]
    else:
        load = [a.load] * 24
    s = planner.System(
        battery_kwh=a.battery_kwh,
        soc=a.soc,
        generator_kw=a.generator_kw,
        grid=not a.no_grid,
        grid_price=a.grid_price,
        export_price=a.export_price,
        diesel_price=a.diesel_price,
    )
    res = planner.plan_day(pv, load, s, planner.shedding_hours(a.shedding))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "plan.json").write_text(json.dumps(res, indent=1))
    (out / "plan.svg").write_text(planner.chart_svg(res), encoding="utf-8")
    (out / "daily_report.md").write_text(planner.daily_report(res, a.lang), encoding="utf-8")
    (out / "message.txt").write_text(planner.sms_text(res), encoding="utf-8")
    print(planner.daily_report(res, a.lang))
    return 0


if __name__ == "__main__":
    main()
