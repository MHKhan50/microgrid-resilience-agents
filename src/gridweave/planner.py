"""Day-to-day planning for a real solar microgrid, a shop or a farm: solar from the weather forecast, an hourly plan
for tomorrow (solar, battery, grid, generator), generator fuel, battery wear, load-shedding schedules, tube-well
pump hours in daylight, inverter exports, faults, upsizing, net metering, fair rotation of cuts, a daily report in
English and Urdu, and a message draft. Every output is a proposal: switching is a person's decision.
"""

from __future__ import annotations

import csv
import json
import math
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

BLUE, YELLOW, GREEN, RED = "#1F5AA6", "#F2B705", "#5BAE5B", "#D62828"


# --------------------------------------------------------------------------- solar


def solar_forecast(lat: float, lon: float, days: int = 2, opener=None) -> dict:
    q = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "forecast_days": days,
            "timezone": "auto",
            "hourly": "shortwave_radiation,temperature_2m,cloud_cover",
        }
    )
    with (opener or urllib.request.urlopen)(f"https://api.open-meteo.com/v1/forecast?{q}") as r:
        return json.loads(r.read().decode())


def pv_kw(ghi_wm2: float, kwp: float, temp_c: float = 25.0, pr: float = 0.8, gamma: float = -0.004) -> float:
    """PV output: rated kWp × sunlight / 1000 × performance ratio, less about 0.4% per °C the cells run above 25 °C
    (cells run about 25 °C hotter than the air in full sun)."""
    cell = temp_c + 25.0 * ghi_wm2 / 1000.0
    return max(0.0, kwp * ghi_wm2 / 1000.0 * pr * (1 + gamma * (cell - 25.0)))


def pv_hourly(weather: dict, kwp: float, pr: float = 0.8) -> list[dict]:
    h = weather["hourly"]
    return [
        {"time": t, "pv_kw": round(pv_kw(g or 0.0, kwp, tc if tc is not None else 25.0, pr), 3)}
        for t, g, tc in zip(h["time"], h["shortwave_radiation"], h["temperature_2m"])
    ]


# --------------------------------------------------------------------------- the hourly plan


@dataclass
class System:
    battery_kwh: float = 10.0
    soc: float = 0.5  # now, 0..1
    min_soc: float = 0.2
    max_charge_kw: float = 5.0
    efficiency: float = 0.92  # one way
    generator_kw: float = 0.0
    grid: bool = True
    grid_price: float = 60.0  # per kWh (PKR or £, as long as all prices use the same unit)
    export_price: float = 20.0
    diesel_price: float = 280.0  # per litre


def generator_litres(kw_out: float, kw_rated: float, hours: float = 1.0) -> float:
    """Diesel use with the common linear fuel curve: 0.0845 L per rated kW plus 0.246 L per kWh produced, per hour."""
    if kw_out <= 0 or kw_rated <= 0:
        return 0.0
    return (0.0845 * kw_rated + 0.246 * kw_out) * hours


def plan_day(pv: Sequence[float], load: Sequence[float], s: System, grid_off: Iterable[int] = ()) -> dict:
    """Hour by hour: solar to the load first, the surplus to the battery, then export; a shortfall from the battery
    (down to min_soc), then the grid if it is on, then the generator; what is left is unserved."""
    off = set(grid_off)
    soc_kwh = s.battery_kwh * s.soc
    floor = s.battery_kwh * s.min_soc
    rows, cost, litres, unserved, thru = [], 0.0, 0.0, 0.0, 0.0
    for h, (p, l) in enumerate(zip(pv, load)):
        r = {"hour": h, "pv": round(p, 2), "load": round(l, 2), "grid_on": h not in off}
        net = p - l
        if net >= 0:
            room = (s.battery_kwh - soc_kwh) / s.efficiency
            ch = min(net, s.max_charge_kw, room)
            soc_kwh += ch * s.efficiency
            thru += ch
            exp = net - ch if (s.grid and h not in off) else 0.0
            cost -= exp * s.export_price
            r.update(battery=round(ch, 2), export=round(exp, 2), grid=0.0, generator=0.0, unserved=0.0)
        else:
            need = -net
            dis = min(need, s.max_charge_kw, max(0.0, (soc_kwh - floor) * s.efficiency))
            soc_kwh -= dis / s.efficiency
            thru += dis
            need -= dis
            g = need if (s.grid and h not in off) else 0.0
            need -= g
            gen = min(need, s.generator_kw)
            need -= gen
            lit = generator_litres(gen, s.generator_kw)
            cost += g * s.grid_price + lit * s.diesel_price
            litres += lit
            unserved += need
            r.update(
                battery=round(-dis, 2), export=0.0, grid=round(g, 2), generator=round(gen, 2), unserved=round(need, 2)
            )
        r["soc"] = round(soc_kwh / s.battery_kwh, 3) if s.battery_kwh else 0.0
        rows.append(r)
    cycles = thru / (2 * s.battery_kwh) if s.battery_kwh else 0.0
    return {
        "hours": rows,
        "cost": round(cost, 1),
        "diesel_litres": round(litres, 2),
        "unserved_kwh": round(unserved, 2),
        "battery_cycles": round(cycles, 3),
        "solar_kwh": round(sum(pv), 2),
        "load_kwh": round(sum(load), 2),
    }


def battery_wear(cycles_per_day: float, rated_cycles: int = 6000, end_of_life: float = 0.8) -> dict:
    """Years until the battery reaches end of life by cycling alone (LiFePO4 is often rated about 6000 cycles to
    80%); calendar ageing can end it sooner."""
    if cycles_per_day <= 0:
        return {"years": None, "note": "no cycling"}
    years = rated_cycles / cycles_per_day / 365
    return {"years": round(years, 1), "capacity_loss_per_year_pct": round((1 - end_of_life) * 100 / years, 2)}


# --------------------------------------------------------------------------- loads, schedules and data


def shedding_hours(schedule: str) -> list[int]:
    """'08-10, 14-16, 22-24' to the hours the grid is off: [8, 9, 14, 15, 22, 23]."""
    hours = []
    for part in schedule.replace(" ", "").split(","):
        if not part:
            continue
        a, b = (int(x) for x in part.split("-"))
        hours += list(range(a, b if b > a else b + 24))
    return sorted({h % 24 for h in hours})


def pump_schedule(pv: Sequence[float], other_load: Sequence[float], pump_kw: float, hours_needed: float) -> dict:
    """The tube-well's running hours put in the sunniest hours where solar left after other loads covers the pump."""
    spare = [(p - o, h) for h, (p, o) in enumerate(zip(pv, other_load))]
    good = sorted([x for x in spare if x[0] >= pump_kw], reverse=True)
    chosen = sorted(h for _, h in good[: math.ceil(hours_needed)])
    short = max(0.0, hours_needed - len(chosen))
    return {
        "hours": chosen,
        "solar_hours_found": len(chosen),
        "hours_short": round(short, 1),
        "note": "run the rest at night on grid or generator" if short else "all on solar",
    }


def read_inverter(path: Path) -> list[dict]:
    """An inverter or monitoring-app export (Growatt, Huawei FusionSolar, Solis, SolarEdge and similar): finds the
    time, PV power, load and battery columns by name and reads them in kW."""
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    head_i = next(i for i, r in enumerate(rows) if any("time" in c.lower() or "date" in c.lower() for c in r))
    head = [c.strip().lower() for c in rows[head_i]]

    def col(*names):
        for n in names:
            for i, h in enumerate(head):
                if n in h:
                    return i
        return None

    ti = col("time", "date")
    pi = col("pv power", "pv(w)", "pv(kw)", "solar", "pv", "production", "yield")
    li = col("load", "consumption")
    si = col("soc", "battery")
    out = []
    for r in rows[head_i + 1 :]:
        if len(r) <= ti or not r[ti].strip():
            continue

        def num(i, unit_from=None):
            if i is None or i >= len(r) or not r[i].strip():
                return None
            v = float(r[i].replace(",", ""))
            name = head[i]
            return v / 1000 if "(w)" in name or name.endswith(" w") else v

        out.append({"time": r[ti].strip(), "pv_kw": num(pi), "load_kw": num(li), "soc": num(si)})
    return out


def faults(readings: Sequence[dict], expected_pv: Sequence[float], ratio: float = 0.7) -> list[str]:
    """Daylight hours where the inverter reported far less than the forecast expected (dirty panels, shading, a
    tripped string), and stretches of zero output in full sun (inverter off)."""
    out, zeros = [], 0
    for r, e in zip(readings, expected_pv):
        pv = r.get("pv_kw")
        if pv is None or e < 0.5:
            zeros = 0
            continue
        if pv == 0:
            zeros += 1
            if zeros == 2:
                out.append(f"{r['time']}: no solar output in good sun for 2 hours: check the inverter")
        else:
            zeros = 0
            if pv < ratio * e:
                out.append(f"{r['time']}: solar {pv:.1f} kW vs {e:.1f} kW expected: clean or check the panels")
    return out


# --------------------------------------------------------------------------- decisions


def upsizing(
    pv: Sequence[float],
    load: Sequence[float],
    s: System,
    kwp_now: float,
    add_kwh: float = 5,
    add_kwp: float = 2,
    battery_cost: float = 0.0,
    panel_cost: float = 0.0,
) -> dict:
    """What one more battery block or a few more panels would change in a typical day: cost and unserved energy."""
    base = plan_day(pv, load, s)
    bigger_b = plan_day(pv, load, System(**{**s.__dict__, "battery_kwh": s.battery_kwh + add_kwh}))
    scale = (kwp_now + add_kwp) / kwp_now if kwp_now else 1
    bigger_p = plan_day([p * scale for p in pv], load, s)

    def gain(x):
        saved = base["cost"] - x["cost"]
        return {
            "cost_saved_per_day": round(saved, 1),
            "unserved_kwh_less": round(base["unserved_kwh"] - x["unserved_kwh"], 2),
        }

    b, p = gain(bigger_b), gain(bigger_p)
    if battery_cost and b["cost_saved_per_day"] > 0:
        b["payback_years"] = round(battery_cost / b["cost_saved_per_day"] / 365, 1)
    if panel_cost and p["cost_saved_per_day"] > 0:
        p["payback_years"] = round(panel_cost / p["cost_saved_per_day"] / 365, 1)
    return {f"+{add_kwh} kWh battery": b, f"+{add_kwp} kWp panels": p}


def net_metering(
    import_kwh: float, export_kwh: float, import_price: float, export_price: float, netted: bool = False
) -> dict:
    """A bill under net metering (units netted, then the balance priced) or net billing (exports bought at their own
    price, as with Pakistan's newer rules and the UK Smart Export Guarantee). Check your tariff's current terms."""
    if netted:
        bal = import_kwh - export_kwh
        bill = bal * import_price if bal > 0 else bal * export_price
    else:
        bill = import_kwh * import_price - export_kwh * export_price
    return {"bill": round(bill, 1), "method": "net metering" if netted else "net billing"}


def rotate_cuts(sites: Sequence[dict], deficit_kw: float, hours: int, history: dict | None = None) -> list[dict]:
    """Fair rotation: each hour, cut the non-critical sites with the fewest hours already cut (critical sites,
    criticality 5, are never cut), until the deficit is covered."""
    hist = dict(history or {})
    plan = []
    for h in range(hours):
        need = deficit_kw
        cut = []
        for s in sorted(
            [x for x in sites if x.get("criticality", 1) < 5],
            key=lambda x: (hist.get(x["site_id"], 0), x.get("criticality", 1)),
        ):
            if need <= 0:
                break
            cut.append(s["site_id"])
            need -= s["demand_kw"]
            hist[s["site_id"]] = hist.get(s["site_id"], 0) + 1
        plan.append({"hour": h, "cut": cut, "still_short_kw": round(max(0.0, need), 2)})
    return plan


def hours_served(plan: Sequence[dict], sites: Sequence[dict]) -> dict:
    total = len(plan)
    return {s["site_id"]: total - sum(s["site_id"] in p["cut"] for p in plan) for s in sites}


# --------------------------------------------------------------------------- report and message


def daily_report(result: dict, lang: str = "en", alerts: Sequence[str] = ()) -> str:
    r = result
    if lang == "ur":
        lines = [
            "# روزانہ بجلی رپورٹ",
            "",
            f"سولر: {r['solar_kwh']} یونٹ؛ استعمال: {r['load_kwh']} یونٹ؛ "
            f"جنریٹر کا ڈیزل: {r['diesel_litres']} لیٹر؛ کمی: {r['unserved_kwh']} یونٹ؛ خرچ: {r['cost']}۔",
        ]
        if alerts:
            lines += ["", "## الرٹ", ""] + [f"- {a}" for a in alerts]
        lines += ["", "یہ صرف تجویز ہے؛ سوئچ کرنا آپ کا فیصلہ ہے۔"]
    else:
        lines = [
            "# Daily power report",
            "",
            f"Solar {r['solar_kwh']} kWh; use {r['load_kwh']} kWh; diesel "
            f"{r['diesel_litres']} L; unserved {r['unserved_kwh']} kWh; cost {r['cost']}; battery "
            f"{r['battery_cycles']} cycles.",
        ]
        if alerts:
            lines += ["", "## Alerts", ""] + [f"- {a}" for a in alerts]
        lines += ["", "A proposal only: switching is a person's decision."]
    return "\n".join(lines) + "\n"


def sms_text(result: dict, name: str = "") -> str:
    return (
        f"{name + ': ' if name else ''}solar {result['solar_kwh']} kWh, diesel {result['diesel_litres']} L, "
        f"unserved {result['unserved_kwh']} kWh. Plan in the daily report."
    )


def chart_svg(result: dict, w: int = 680, h: int = 260) -> str:
    rows = result["hours"]
    top = max([max(r["pv"], r["load"]) for r in rows] + [1])
    n = len(rows)

    def xy(i, v):
        return f"{40 + i * (w - 60) / max(n - 1, 1):.1f},{h - 30 - v / top * (h - 60):.1f}"

    pv = " ".join(xy(i, r["pv"]) for i, r in enumerate(rows))
    ld = " ".join(xy(i, r["load"]) for i, r in enumerate(rows))
    soc = " ".join(xy(i, r["soc"] * top) for i, r in enumerate(rows))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" font-family="sans-serif">'
        f'<text x="10" y="18" font-size="13">Solar (yellow), load (blue), battery charge (green)</text>'
        f'<polyline points="{pv}" fill="none" stroke="{YELLOW}" stroke-width="2"/>'
        f'<polyline points="{ld}" fill="none" stroke="{BLUE}" stroke-width="2"/>'
        f'<polyline points="{soc}" fill="none" stroke="{GREEN}" stroke-width="2" stroke-dasharray="5 3"/>'
        "</svg>"
    )
