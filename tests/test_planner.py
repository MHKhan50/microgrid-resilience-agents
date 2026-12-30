import json
import math

import pytest

from gridweave import planner as P
from gridweave.cli import main

PV = [max(0.0, 5 * math.sin(math.pi * (h - 6) / 12)) if 6 <= h <= 18 else 0.0 for h in range(24)]


def weather_json():
    hours = [f"2027-01-0{d + 1}T{h:02d}:00" for d in range(2) for h in range(24)]
    ghi = [max(0.0, 800 * math.sin(math.pi * ((i % 24) - 6) / 12)) if 6 <= i % 24 <= 18 else 0.0 for i in range(48)]
    return {
        "hourly": {"time": hours, "shortwave_radiation": ghi, "temperature_2m": [20.0] * 48, "cloud_cover": [0] * 48}
    }


def test_pv_model():
    assert P.pv_kw(1000, 5, temp_c=0) > P.pv_kw(1000, 5, temp_c=40)
    assert P.pv_kw(0, 5) == 0
    assert 3.4 < P.pv_kw(1000, 5, temp_c=0) < 4.1
    assert len(P.pv_hourly(weather_json(), 5)) == 48


def test_plan_day_balances_energy():
    s = P.System(battery_kwh=10, generator_kw=5)
    r = P.plan_day(PV, [1.5] * 24, s, P.shedding_hours("20-24,0-2"))
    for h in r["hours"]:
        supply = h["pv"] - max(h["battery"], 0) + max(-h["battery"], 0) + h["grid"] + h["generator"] + h["unserved"]
        assert supply - h["export"] == pytest.approx(h["load"], abs=0.02)
        assert 0.2 - 1e-6 <= h["soc"] <= 1.0
    assert r["diesel_litres"] > 0 and r["unserved_kwh"] == 0
    off = P.plan_day(PV, [1.5] * 24, P.System(battery_kwh=2, grid=False))
    assert off["unserved_kwh"] > 0
    assert P.generator_litres(5, 5) == pytest.approx(0.0845 * 5 + 0.246 * 5)
    assert P.shedding_hours("22-02") == [0, 1, 22, 23]


def test_pump_upsizing_wear_bill_rotation():
    p = P.pump_schedule(PV, [0.0] * 24, 3, 4)
    assert p["hours_short"] == 0 and all(PV[h] >= 3 for h in p["hours"])
    up = P.upsizing(PV, [1.5] * 24, P.System(battery_kwh=5, grid=False, generator_kw=5), 5, battery_cost=1000)
    assert up["+5 kWh battery"]["cost_saved_per_day"] > 0
    assert P.battery_wear(1)["years"] == pytest.approx(16.4, abs=0.1)
    assert P.net_metering(300, 200, 60, 20, netted=True)["bill"] == 6000
    assert P.net_metering(300, 200, 60, 20)["bill"] == 14000
    sites = [
        {"site_id": "H", "demand_kw": 50, "criticality": 5},
        {"site_id": "A", "demand_kw": 20, "criticality": 3},
        {"site_id": "B", "demand_kw": 20, "criticality": 3},
    ]
    plan = P.rotate_cuts(sites, 15, 4)
    served = P.hours_served(plan, sites)
    assert served["H"] == 4 and served["A"] == served["B"] == 2


def test_inverter_faults_and_outputs(tmp_path):
    f = tmp_path / "inv.csv"
    lines = ["Plant export", "Time,PV Power(W),Load(W),SOC"]
    for h in range(24):
        pv = 0 if h in (11, 12) else int(PV[h] * 1000 * 0.5 if h == 9 else PV[h] * 1000)
        lines.append(f"2027-01-01 {h:02d}:00,{pv},1500,60")
    f.write_text("\n".join(lines))
    rows = P.read_inverter(f)
    assert rows[12]["pv_kw"] == 0 and rows[13]["load_kw"] == 1.5
    found = P.faults(rows, PV)
    assert any("no solar output" in x for x in found) and any("clean" in x for x in found)
    r = P.plan_day(PV, [1.5] * 24, P.System())
    assert "روزانہ" in P.daily_report(r, "ur") and P.chart_svg(r).startswith("<svg") and "solar" in P.sms_text(r)
    wf = tmp_path / "w.json"
    wf.write_text(json.dumps(weather_json()))
    with pytest.raises(SystemExit) as e:
        main(["plan", "--kwp", "5", "--weather-file", str(wf), "--out", str(tmp_path / "o")])
    assert e.value.code == 0 and (tmp_path / "o" / "plan.svg").exists()
    with pytest.raises(SystemExit) as e:
        main(["rotate", "--deficit-kw", "40", "--hours", "2"])
    assert e.value.code == 0
