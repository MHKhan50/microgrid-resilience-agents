# GridWeave: Microgrid Resilience Agents

Version `0.1.0`

**Local-first multi-agent decision-support prototype for community microgrid resilience.**

GridWeave models a constrained winter-evening microgrid scenario and coordinates six auditable agents to validate telemetry, calculate net demand, rank service sites, propose a generation allocation, review equity concerns, and perform a safety gate. The output is a proposal requiring human approval—not an automated control action.

## Why this project is distinct
This is an energy-systems operations and resilience project, not a medical evidence benchmark, historical NLP benchmark, public-service navigator, industrial fault triage tool, or humanitarian allocation simulator.

## Quick start (macOS / Python 3.11)
```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
pytest -q
gridweave demo --output reports/demo.json
```

## Commands
```bash
gridweave agents
gridweave demo
gridweave demo --scenario data/community_microgrid.json --output reports/demo.json
```

## Workflow
```text
Telemetry -> Forecast -> Criticality ranking -> Dispatch proposal -> Equity review -> Safety audit
```

The bundled scenario contains five fictional sites: a community clinic, water pumping station, shelter, and two residential clusters. All values are invented for software testing.

## Output interpretation
- `priority_ranking`: transparent weighted ranking (criticality × 20 + capped households / 25).
- `allocations`: requested, proposed, and unserved kW per site.
- `agent_trace`: per-agent status and findings for auditability.
- `safety_flags`: invalid telemetry or constraint issues; any flag blocks the proposal.
- `summary.decision`: `BLOCKED` or `AWAITING_HUMAN_APPROVAL`.

## Research direction
See [`docs/RESEARCH_PROTOCOL.md`](docs/RESEARCH_PROTOCOL.md) for baseline comparisons, ablations, perturbation tests, and metrics.

## Safety and limitations
**Synthetic research prototype only.** No live grid data, SCADA, DERMS, utility APIs, or physical actuators are connected. Outputs are not engineering advice and must not be used to operate electrical infrastructure. Human approval is mandatory; a qualified power-systems professional must independently assess any real-world application.

## Repository
Suggested GitHub repository: `gridweave-agenticops`

## License
MIT. See `LICENSE`.

## Real-data study: evening load and reserve through winter (in progress)
`load_study/` uses the UCI household electric power data (one house near Paris, minute readings, Dec 2006 - Nov 2010;
CC BY 4.0; downloaded at run time). At 15:00 each day it forecasts the 17:00-22:00 load a small microgrid must cover from
storage, and asks which forecaster and training window keeps the reserve from running short in winter. Models:
seasonal naive, ridge, gradient boosting; windows: all history vs last 8 weeks. Kaggle (CPU, Internet on):
`notebooks/load_study_cpu.ipynb`; on a Mac: `pip3 install pandas scikit-learn matplotlib && python3 load_study/load_study.py --out load_study/results`.
