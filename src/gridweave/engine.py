"""Deterministic multi-agent workflow for a synthetic community microgrid."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Site:
    site_id: str
    name: str
    demand_kw: float
    criticality: int
    households: int
    solar_kw: float
    battery_kwh: float
    battery_soc: float


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    title: str
    available_generation_kw: float
    reserve_margin_kw: float
    sites: tuple[Site, ...]


def load_scenario(path: str) -> Scenario:
    import json

    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    sites = tuple(Site(**s) for s in raw["sites"])
    return Scenario(
        raw["scenario_id"], raw["title"], float(raw["available_generation_kw"]), float(raw["reserve_margin_kw"]), sites
    )


def run_agents(s: Scenario) -> dict[str, Any]:
    """Run six auditable agents; output is a proposal, never an actuator command."""
    # 1. Telemetry agent: validate values and flag missing/out-of-range telemetry.
    telemetry_flags = []
    for site in s.sites:
        if site.demand_kw < 0 or site.solar_kw < 0 or site.battery_kwh < 0:
            telemetry_flags.append(f"{site.site_id}: negative telemetry")
        if not 0 <= site.battery_soc <= 1:
            telemetry_flags.append(f"{site.site_id}: battery_soc outside 0..1")
        if not 1 <= site.criticality <= 5:
            telemetry_flags.append(f"{site.site_id}: criticality outside 1..5")
    # 2. Forecast agent: net demand is demand less on-site solar, floored at zero.
    forecasts = [
        {
            "site_id": x.site_id,
            "name": x.name,
            "net_demand_kw": round(max(0.0, x.demand_kw - x.solar_kw), 2),
            "battery_available_kwh": round(x.battery_kwh * x.battery_soc, 2),
        }
        for x in s.sites
    ]
    # 3. Criticality agent: transparent weighted score, not a prediction of human worth.
    ranked = []
    for x in s.sites:
        score = x.criticality * 20 + min(x.households, 500) / 25
        ranked.append(
            {
                "site_id": x.site_id,
                "priority_score": round(score, 2),
                "criticality": x.criticality,
                "households": x.households,
            }
        )
    ranked.sort(key=lambda r: (-r["priority_score"], r["site_id"]))
    # 4. Dispatch agent: allocate only available generation after reserve.
    budget = max(0.0, s.available_generation_kw - s.reserve_margin_kw)
    by_id = {x.site_id: x for x in s.sites}
    allocations = []
    for item in ranked:
        site = by_id[item["site_id"]]
        need = max(0.0, site.demand_kw - site.solar_kw)
        served = min(need, budget)
        budget -= served
        allocations.append(
            {
                "site_id": site.site_id,
                "requested_kw": round(need, 2),
                "proposed_kw": round(served, 2),
                "unserved_kw": round(max(0.0, need - served), 2),
            }
        )
    # 5. Equity agent: identify disproportionate unserved demand by site and household.
    equity_flags = []
    for a in allocations:
        site = by_id[a["site_id"]]
        if a["unserved_kw"] > 0 and site.criticality >= 4:
            equity_flags.append(f"{site.site_id}: critical site has {a['unserved_kw']:.2f} kW unserved")
        if site.households <= 0:
            equity_flags.append(f"{site.site_id}: household count missing or invalid")
    # 6. Safety/audit agent: require human approval; block unsafe proposals.
    total_proposed = round(sum(a["proposed_kw"] for a in allocations), 2)
    safety_flags = list(telemetry_flags)
    if total_proposed > max(0.0, s.available_generation_kw - s.reserve_margin_kw) + 1e-8:
        safety_flags.append("dispatch exceeds generation budget")
    if s.reserve_margin_kw < 0:
        safety_flags.append("reserve margin cannot be negative")
    if s.available_generation_kw < 0:
        safety_flags.append("available generation cannot be negative")
    blocked = bool(safety_flags)
    return {
        "scenario": {
            "id": s.scenario_id,
            "title": s.title,
            "available_generation_kw": s.available_generation_kw,
            "reserve_margin_kw": s.reserve_margin_kw,
        },
        "agent_trace": [
            {
                "agent": "TelemetryAgent",
                "status": "flagged" if telemetry_flags else "complete",
                "findings": telemetry_flags,
            },
            {
                "agent": "ForecastAgent",
                "status": "complete",
                "findings": ["Calculated net demand and usable battery energy"],
            },
            {
                "agent": "CriticalityAgent",
                "status": "complete",
                "findings": ["Ranked sites using disclosed criticality and household weights"],
            },
            {
                "agent": "DispatchAgent",
                "status": "complete",
                "findings": ["Allocated generation greedily in priority order while preserving reserve"],
            },
            {"agent": "EquityAgent", "status": "review" if equity_flags else "complete", "findings": equity_flags},
            {
                "agent": "SafetyAuditAgent",
                "status": "blocked" if blocked else "human_review_required",
                "findings": safety_flags or ["No automated actuation; human approval remains mandatory"],
            },
        ],
        "forecasts": forecasts,
        "priority_ranking": ranked,
        "allocations": allocations,
        "summary": {
            "total_proposed_kw": total_proposed,
            "generation_budget_kw": round(max(0.0, s.available_generation_kw - s.reserve_margin_kw), 2),
            "total_unserved_kw": round(sum(a["unserved_kw"] for a in allocations), 2),
            "decision": "BLOCKED" if blocked else "AWAITING_HUMAN_APPROVAL",
            "human_approval_required": True,
        },
        "equity_flags": equity_flags,
        "safety_flags": safety_flags,
        "limitations": [
            "Synthetic demonstration data only",
            "Not connected to grid hardware or SCADA",
            "Not an electrical engineering or emergency operations recommendation",
            "Never execute dispatch without qualified human review",
        ],
    }
