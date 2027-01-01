# GridWeave: Microgrid Resilience Agents

[![CI](https://github.com/MHKhan50/microgrid-resilience-agents/actions/workflows/ci.yml/badge.svg)](https://github.com/MHKhan50/microgrid-resilience-agents/actions/workflows/ci.yml)

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25127351.svg)](https://doi.org/10.5281/zenodo.25127351)

Version `0.2.0`

**Local-first multi-agent decision-support prototype for community microgrid resilience.**

GridWeave models a constrained winter-evening microgrid scenario and coordinates six auditable agents to validate telemetry, calculate net demand, rank service sites, propose a generation allocation, review equity concerns, and perform a safety gate. The output is a proposal requiring human approval—not an automated control action.

**Main finding (real data):** The most accurate forecast was the least safe.

## Planning a real solar system day by day

`gridweave.planner` works on one real system (a home, shop, clinic or farm); the community workflow above is
unchanged. Every output is a proposal: switching is a person's decision.

```bash
gridweave plan --lat 29.4 --lon 72.6 --kwp 10 --battery-kwh 15 --generator-kw 8 --shedding "08-10,20-22" --lang ur
gridweave pump --lat 29.4 --lon 72.6 --kwp 25 --pump-kw 15 --hours 6     # tube-well hours in the sunniest part of tomorrow
gridweave faults inverter_export.csv --kwp 10 --weather-file today.json  # dirty panels, tripped strings, inverter off
gridweave rotate --deficit-kw 40 --hours 4                                # fair rotation of cuts; critical sites kept on
gridweave bill --import-kwh 300 --export-kwh 200 --import-price 60 --export-price 20 [--netted]
```

| Part | What it does |
|---|---|
| Solar forecast | Open-Meteo sunlight and temperature (free, no key) to PV output with a performance ratio and heat loss |
| Hourly plan | solar to the load, surplus to the battery then export; shortfall from the battery, grid (unless shed), generator; unserved energy, cost and diesel |
| Generator and battery | diesel by the usual linear fuel curve; battery cycles per day and years to end of life by cycling |
| Load shedding | the grid's off hours from a schedule such as "08-10,20-22" |
| Tube-well | pump hours placed where solar covers the pump |
| Inverter data | Growatt, Huawei, Solis, SolarEdge-style exports; hours far below the forecast and zero output in sun |
| Decisions | value of one more battery block or more panels, with payback; net metering and net billing bills |
| Fairness | rotation of cuts by hours already cut, hours served per site |
| Outputs | daily report in English or Urdu, a chart, a message draft |

## Easy start (no terminal needed)

1. Download this repository (green **Code** button → **Download ZIP**) and unzip it, or clone it.
2. On a Mac, double-click **`start.command`** (the first time, right-click → Open, because it was downloaded).
   On Windows or Linux, run `python -m gridweave.ui` after `pip install -e .`.
3. A page opens in your browser. Pick the task, choose your files, press **Run**. The result and every file it
   writes appear on the page, with download links.

The page runs only on your computer and needs the private link printed in the window; nothing is uploaded anywhere.
It is built from the command line, so it always offers exactly what the tool can do.

## Real-data study: evening load and reserve through winter
`load_study/` uses the UCI household electric power data (one house near Paris, minute readings, Dec 2006 - Nov 2010;
CC BY 4.0; downloaded at run time). At 15:00 each day it forecasts the 17:00-22:00 load a small microgrid must cover from
storage, and asks which forecaster and training window keeps the reserve from running short in winter. Models:
seasonal naive, ridge, gradient boosting; windows: all history vs last 8 weeks. Kaggle (CPU, Internet on):
`notebooks/load_study_cpu.ipynb`; on a Mac: `pip3 install pandas scikit-learn matplotlib && python3 load_study/load_study.py --out load_study/results`.

### Results (Kaggle CPU; test period Dec 2008 - Nov 2010, 694 days, 176 of them in winter)
34,589 hours, 1.2% still missing after short gaps were filled. A "short day" is one whose actual evening peak exceeded
the forecast peak by more than 20%, so a reserve sized on the forecast would have run out.

![Evening-hour error and short days by model and season](load_study/results/evening_load.png)

| Model | Winter MAE (kW) | Winter short days | All-year MAE | All-year short days |
|---|---|---|---|---|
| Same hours yesterday | 1.057 | 32% | 0.815 | 31% |
| Same hours last week | 1.011 | **29%** | 0.821 | 31% |
| Ridge, all history | **0.782** | 49% | **0.635** | 52% |
| Ridge, last 8 weeks | 0.846 | 54% | 0.705 | 55% |
| Boosting, all history | 0.813 | 40% | 0.656 | 42% |
| Boosting, last 8 weeks | 0.844 | 43% | 0.713 | 46% |

1. **The most accurate forecast was the least safe.** Ridge regression cut winter error by 26% against yesterday's
   load (0.78 vs 1.06 kW), yet the reserve would have run short on 49% of winter days instead of 32%. Boosting was
   also worse than yesterday's load on short days (+8 points, 95% CI 0 to +16).
2. **The reason is that regression forecasts are smooth.** They predict a typical evening, and a single house's peaks
   (a kettle, an oven) sit far above it. A naive copy of a real past evening keeps one of those peaks.
3. **The training window mattered little.** Using only the last 8 weeks was slightly worse than all history
   (winter short days +5 points for ridge, +3 for boosting; both intervals include zero).
4. **For reserve sizing, a point forecast is the wrong target.** Even the best point forecast left 29% of winter days
   short. Gradient boosting trained for the 75th and 90th percentiles instead of the mean:

| Upper forecast | Winter short days | Paired change vs last week's load [95% CI] | Winter MAE (kW) |
|---|---|---|---|
| 75th percentile | 20% | -9 points [-17, -2] | 0.93 |
| 90th percentile | **9%** | -20 points [-27, -14] | 1.22 |

5. **A quantile forecast cut short days by two-thirds, at a price.** The 90th-percentile forecast ran short on 9% of
   winter days instead of 29%, but over-estimated a typical evening (MAE 1.22 kW): the reserve is larger and sits idle
   more often. The quantile sets that trade-off explicitly; a point forecast hides it.

Limits: one house, one climate; the 20% margin is a choice, not a standard. Status: complete for this question; the
synthetic six-agent prototype above is unchanged.

## Use it: will the battery last tonight?

```bash
python -m gridweave.reserve load.csv --battery-kwh 10 --usable 0.8 --window 17-22 --loads loads.csv
```

For a home, shop or clinic with a battery or UPS and evening load shedding. Input is the load history from an
inverter or smart meter (`time,kw`), and optionally a list of loads with priorities (`name,kw,priority`). Following
findings 1, 4 and 5 above, tonight's need is the 90th percentile of the same evening window over the last 8 weeks,
not an average forecast. The tool backtests that rule on the meter's own history (how often it would have run
short), compares the need with the usable battery energy, and if the battery is too small lists which loads to
switch off, lowest priority first. `--q` sets the safety level; a higher quantile means fewer short evenings and
more unused reserve.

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

## Safety and limitations
**Synthetic research prototype only.** No live grid data, SCADA, DERMS, utility APIs, or physical actuators are connected. Outputs are not engineering advice and must not be used to operate electrical infrastructure. Human approval is mandatory; a qualified power-systems professional must independently assess any real-world application.

- **Real-data study:** One house, one climate; the 20% margin is a choice, not a standard.

## Roadmap

See [`docs/RESEARCH_PROTOCOL.md`](docs/RESEARCH_PROTOCOL.md) for baseline comparisons, ablations, perturbation tests, and metrics.

## Development

```bash
make install   # dependencies
make test      # unit tests
make lint      # ruff lint and format check
make run       # gridweave --help
make docker    # build the image and run the CLI
```

Every push runs lint and tests on Python 3.10 and 3.12 (GitHub Actions).

## Repository
Suggested GitHub repository: `gridweave-agenticops`

## License
MIT. See `LICENSE`.


## Use it as an MCP server

MCP (Model Context Protocol) is the open standard agents and AI apps use to find and call each other's tools.
`gridweave-mcp` (or `python -m gridweave.mcp_server`) starts gridweave-agenticops as an MCP server over stdio, with no extra packages:
its commands become tools that MUAVİN, other agents, or any MCP client can call. Commands that serve, send, publish
or delete are not offered, so a person still takes those steps. A client configuration looks like:

```json
{"mcpServers": {"gridweave": {"command": "gridweave-mcp"}}}
```

## Authors

**Muzammal Hussain**

Software engineer, data scientist and AI researcher based in Glasgow, United Kingdom (ORCID: [0009-0001-2570-5686](https://orcid.org/0009-0001-2570-5686)).
