from __future__ import annotations

import argparse
import json
from pathlib import Path

from .engine import load_scenario, run_agents

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCENARIO = ROOT / "data" / "community_microgrid.json"


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="gridweave", description="GridWeave local microgrid decision-support prototype"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="run the bundled synthetic microgrid scenario")
    demo.add_argument("--scenario", default=str(DEFAULT_SCENARIO))
    demo.add_argument("--output", default="")
    sub.add_parser("agents", help="list the agents in the workflow")
    args = parser.parse_args()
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


if __name__ == "__main__":
    main()
