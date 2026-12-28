import random
from datetime import datetime, timedelta

from gridweave.reserve import evening_energy, main, plan, shed


def meter(tmp_path, days=90, seed=0):
    rnd = random.Random(seed)
    p = tmp_path / "load.csv"
    t0 = datetime(2026, 1, 1)
    with open(p, "w") as fh:
        fh.write("time,kw\n")
        for h in range(days * 24):
            t = t0 + timedelta(hours=h)
            kw = (1.5 + (2.5 if rnd.random() < 0.15 else 0)) if 17 <= t.hour < 22 else 0.4
            fh.write(f"{t.isoformat()},{kw}\n")
    return p


def test_quantile_plan_is_above_typical_and_rarely_short(tmp_path):
    p = plan(evening_energy(meter(tmp_path), 17, 22), q=0.9)
    assert p["need_kwh"] > p["typical_kwh"]
    assert p["short_rate"] < 0.2


def test_median_plan_runs_short_much_more(tmp_path):
    e = evening_energy(meter(tmp_path), 17, 22)
    assert plan(e, q=0.5)["short_rate"] > plan(e, q=0.9)["short_rate"]


def test_shed_lowest_priority_first():
    loads = [
        {"name": "fridge", "kw": "0.2", "priority": "1"},
        {"name": "AC", "kw": "1.5", "priority": "3"},
        {"name": "fans", "kw": "0.3", "priority": "2"},
    ]
    assert [c["name"] for c in shed(loads, 5, 5)] == ["AC"]
    assert [c["name"] for c in shed(loads, 9, 5)] == ["AC", "fans"]


def test_cli_short_battery(tmp_path, capsys):
    loads = tmp_path / "loads.csv"
    loads.write_text("name,kw,priority\nfridge,0.2,1\nAC,1.5,3\n")
    main([str(meter(tmp_path)), "--battery-kwh", "5", "--loads", str(loads)])
    out = capsys.readouterr().out
    assert "short" in out and "Switch off, in this order: AC" in out
