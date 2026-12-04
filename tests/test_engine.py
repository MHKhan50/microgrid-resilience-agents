import json
from pathlib import Path
from gridweave.engine import load_scenario, run_agents, Scenario, Site

DATA = Path(__file__).parents[1] / "data" / "community_microgrid.json"

def test_demo_requires_human_approval():
    result = run_agents(load_scenario(str(DATA)))
    assert result["summary"]["human_approval_required"] is True
    assert result["summary"]["decision"] in {"BLOCKED", "AWAITING_HUMAN_APPROVAL"}

def test_dispatch_respects_generation_budget():
    result = run_agents(load_scenario(str(DATA)))
    assert result["summary"]["total_proposed_kw"] <= result["summary"]["generation_budget_kw"]

def test_every_site_has_allocation():
    scenario = load_scenario(str(DATA))
    result = run_agents(scenario)
    assert {x["site_id"] for x in result["allocations"]} == {x.site_id for x in scenario.sites}

def test_bad_soc_is_flagged_and_blocks():
    site = Site("X", "Test", 10, 3, 10, 0, 0, 1.4)
    result = run_agents(Scenario("T", "test", 20, 2, (site,)))
    assert result["summary"]["decision"] == "BLOCKED"
    assert any("battery_soc" in flag for flag in result["safety_flags"])

def test_negative_reserve_is_blocked():
    site = Site("X", "Test", 10, 3, 10, 0, 0, 0.5)
    result = run_agents(Scenario("T", "test", 20, -1, (site,)))
    assert result["summary"]["decision"] == "BLOCKED"
