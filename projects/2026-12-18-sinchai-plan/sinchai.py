#!/usr/bin/env python3
"""SinchaiPlan — FAO-56 crop water & irrigation scheduler for Indian farms.

Answers the question every farmer and extension officer asks: *"When do I irrigate next,
how much water, and how long do I run the pump?"*

* ET0 by FAO-56 Penman-Monteith (daily), from weather you type in or a free
  16-day Open-Meteo forecast (no API key).
* Crop coefficient (Kc) curve for 12 common Indian crops (FAO-56 Tables 11/12).
* Daily root-zone soil-water balance -> irrigation dates, net/gross depth (mm),
  water volume per acre and pump running hours.

Pure Python standard library. Run ``python sinchai.py --help``.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, asdict
from datetime import date, timedelta
from typing import Iterable, Sequence

__version__ = "1.0.0"

SIGMA = 4.903e-9          # Stefan-Boltzmann, MJ K-4 m-2 day-1
GSC = 0.0820              # solar constant, MJ m-2 min-1
ACRE_M2 = 4046.86
HECTARE_M2 = 10000.0


# --------------------------------------------------------------------------- ET0
def sat_vp(t: float) -> float:
    """Saturation vapour pressure e°(T) in kPa (FAO-56 eq. 11)."""
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def u2_from_uz(uz: float, z: float = 10.0) -> float:
    """Convert wind speed measured at height z (m) to 2 m (FAO-56 eq. 47)."""
    return uz * 4.87 / math.log(67.8 * z - 5.42)


def extraterrestrial_radiation(lat_deg: float, doy: int) -> tuple[float, float]:
    """Return (Ra MJ m-2 day-1, daylight hours N) for latitude and day of year (eq. 21, 34)."""
    phi = math.radians(lat_deg)
    dr = 1 + 0.033 * math.cos(2 * math.pi * doy / 365)
    delta = 0.409 * math.sin(2 * math.pi * doy / 365 - 1.39)
    ws = math.acos(max(-1.0, min(1.0, -math.tan(phi) * math.tan(delta))))
    ra = (24 * 60 / math.pi) * GSC * dr * (
        ws * math.sin(phi) * math.sin(delta) + math.cos(phi) * math.cos(delta) * math.sin(ws))
    return ra, 24 * ws / math.pi


def et0_penman_monteith(tmax: float, tmin: float, rh_max: float, rh_min: float, u2: float,
                        lat: float, doy: int, elevation: float = 0.0,
                        rs: float | None = None, sunshine_hours: float | None = None) -> float:
    """Daily reference evapotranspiration ET0 (mm/day), FAO-56 Penman-Monteith (eq. 6).

    Give solar radiation ``rs`` (MJ m-2 day-1) or ``sunshine_hours`` (n). If neither is
    given, Rs is estimated from the temperature range (Hargreaves, eq. 50, kRs=0.16 inland).
    """
    if tmax < tmin:
        raise ValueError("tmax must be >= tmin")
    if not (0 <= rh_min <= rh_max <= 100):
        raise ValueError("need 0 <= rh_min <= rh_max <= 100")
    if u2 < 0:
        raise ValueError("wind speed cannot be negative")
    tmean = (tmax + tmin) / 2
    p = 101.3 * ((293 - 0.0065 * elevation) / 293) ** 5.26
    gamma = 0.000665 * p
    delta = 4098 * sat_vp(tmean) / (tmean + 237.3) ** 2
    es = (sat_vp(tmax) + sat_vp(tmin)) / 2
    ea = (sat_vp(tmin) * rh_max / 100 + sat_vp(tmax) * rh_min / 100) / 2
    ra, n_max = extraterrestrial_radiation(lat, doy)
    if rs is None:
        if sunshine_hours is not None:
            rs = (0.25 + 0.50 * min(sunshine_hours, n_max) / n_max) * ra
        else:
            rs = 0.16 * math.sqrt(tmax - tmin) * ra
    rso = (0.75 + 2e-5 * elevation) * ra
    rns = 0.77 * rs
    ratio = min(rs / rso, 1.0) if rso > 0 else 1.0
    rnl = SIGMA * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2 * (
        0.34 - 0.14 * math.sqrt(max(ea, 0))) * (1.35 * ratio - 0.35)
    rn = rns - rnl
    num = 0.408 * delta * rn + gamma * 900 / (tmean + 273) * u2 * (es - ea)
    den = delta + gamma * (1 + 0.34 * u2)
    return max(0.0, num / den)


# --------------------------------------------------------------------------- crops & soils
@dataclass(frozen=True)
class Crop:
    name: str
    hindi: str
    stages: tuple[int, int, int, int]   # initial, development, mid-season, late (days)
    kc_ini: float
    kc_mid: float
    kc_end: float
    root_max_m: float
    p: float                             # allowable depletion fraction before stress
    critical: tuple[tuple[int, str], ...] = ()   # (days after sowing, moisture-critical stage)

    @property
    def season_days(self) -> int:
        return sum(self.stages)


# FAO-56 Tables 11, 12 and 22, stage lengths adapted to typical Indian seasons.
CROPS: dict[str, Crop] = {c.name: c for c in [
    Crop("wheat", "गेहूँ", (15, 25, 50, 30), 0.30, 1.15, 0.25, 1.2, 0.55,
         ((21, "crown root initiation"), (42, "tillering"), (63, "jointing"), (84, "flowering"),
          (105, "milk"))),
    Crop("rice", "धान", (30, 30, 60, 30), 1.05, 1.20, 0.90, 0.5, 0.20,
         ((25, "active tillering"), (60, "panicle initiation"), (90, "flowering"))),
    Crop("maize", "मक्का", (20, 35, 40, 30), 0.30, 1.20, 0.35, 1.0, 0.55,
         ((30, "knee-high"), (55, "tasselling"), (65, "silking"), (85, "grain filling"))),
    Crop("sugarcane", "गन्ना", (35, 60, 190, 120), 0.40, 1.25, 0.75, 1.2, 0.65,
         ((45, "germination"), (90, "tillering"), (150, "grand growth"))),
    Crop("cotton", "कपास", (30, 50, 60, 55), 0.35, 1.18, 0.60, 1.2, 0.65,
         ((45, "squaring"), (75, "flowering"), (105, "boll development"))),
    Crop("mustard", "सरसों", (25, 35, 45, 25), 0.35, 1.10, 0.35, 1.0, 0.60,
         ((30, "pre-flowering"), (60, "pod filling"))),
    Crop("potato", "आलू", (25, 30, 30, 20), 0.50, 1.15, 0.75, 0.5, 0.35,
         ((20, "stolon formation"), (45, "tuber initiation"), (65, "tuber bulking"))),
    Crop("tomato", "टमाटर", (30, 40, 40, 25), 0.60, 1.15, 0.80, 0.9, 0.40,
         ((35, "flowering"), (60, "fruit set"), (80, "fruit enlargement"))),
    Crop("onion", "प्याज", (15, 25, 70, 40), 0.70, 1.05, 0.75, 0.4, 0.30,
         ((40, "bulb initiation"), (75, "bulb development"))),
    Crop("groundnut", "मूँगफली", (25, 35, 45, 25), 0.40, 1.15, 0.60, 0.6, 0.50,
         ((30, "flowering"), (50, "pegging"), (75, "pod development"))),
    Crop("chickpea", "चना", (20, 30, 35, 25), 0.40, 1.00, 0.35, 0.8, 0.50,
         ((45, "pre-flowering"), (75, "pod filling"))),
    Crop("soybean", "सोयाबीन", (20, 30, 50, 20), 0.40, 1.15, 0.50, 0.8, 0.50,
         ((40, "flowering"), (65, "pod filling"))),
]}

# Typical total available water (mm of water per m of soil depth).
SOILS: dict[str, float] = {
    "sandy": 80, "sandy_loam": 120, "loam": 150, "clay_loam": 170, "clay": 180,
    "black_cotton": 200,   # vertisols of Deccan / central India
}

# Application efficiency of common Indian irrigation methods.
METHODS: dict[str, float] = {"flood": 0.60, "furrow": 0.65, "border": 0.70,
                             "sprinkler": 0.75, "drip": 0.90}


def kc_on_day(crop: Crop, day: int) -> float:
    """Crop coefficient on day ``day`` after sowing (0-based), FAO-56 linear Kc curve."""
    ini, dev, mid, late = crop.stages
    if day < 0:
        raise ValueError("day must be >= 0")
    if day < ini:
        return crop.kc_ini
    if day < ini + dev:
        return crop.kc_ini + (day - ini) / dev * (crop.kc_mid - crop.kc_ini)
    if day < ini + dev + mid:
        return crop.kc_mid
    if day < crop.season_days:
        return crop.kc_mid + (day - ini - dev - mid) / late * (crop.kc_end - crop.kc_mid)
    return crop.kc_end


def stage_on_day(crop: Crop, day: int) -> str:
    ini, dev, mid, _ = crop.stages
    if day < ini:
        return "initial"
    if day < ini + dev:
        return "development"
    if day < ini + dev + mid:
        return "mid-season"
    return "late" if day < crop.season_days else "harvest"


def critical_stage(crop: Crop, day: int) -> str | None:
    """Name of the moisture-critical stage that falls on this crop day, if any."""
    for das, label in crop.critical:
        if das == day:
            return label
    return None


def root_depth(crop: Crop, day: int, start: float = 0.15) -> float:
    """Effective root depth (m): grows linearly until the end of the development stage."""
    full = crop.stages[0] + crop.stages[1]
    if day >= full:
        return crop.root_max_m
    return start + (crop.root_max_m - start) * day / full


def effective_rain(rain_mm: float) -> float:
    """Simple field rule: light showers (<5 mm) are lost to evaporation, 80 % of the rest counts."""
    return 0.0 if rain_mm < 5 else 0.8 * rain_mm


def pump_hours(gross_mm: float, area_m2: float, pump_lps: float) -> float:
    """Hours a pump of ``pump_lps`` litres/second must run to apply ``gross_mm`` over the area."""
    if pump_lps <= 0:
        raise ValueError("pump discharge must be positive")
    litres = gross_mm * area_m2          # 1 mm over 1 m² = 1 litre
    return litres / pump_lps / 3600


# --------------------------------------------------------------------------- scheduler
@dataclass
class Day:
    date: str
    crop_day: int
    stage: str
    et0: float
    kc: float
    etc: float
    rain: float
    depletion_mm: float
    raw_mm: float
    irrigate: bool = False
    net_mm: float = 0.0
    gross_mm: float = 0.0
    litres: float = 0.0
    pump_h: float = 0.0
    critical: str = ""


def schedule(crop: Crop, sown: date, start: date, et0_series: Sequence[float],
             soil: str = "loam", method: str = "furrow", area_m2: float = ACRE_M2,
             pump_lps: float | None = None, rain_series: Sequence[float] | None = None,
             start_depletion: float = 0.0) -> list[Day]:
    """Run a daily root-zone water balance and decide irrigation days.

    Irrigate when root-zone depletion reaches readily available water (RAW = p x TAW),
    or on a moisture-critical stage day (e.g. wheat CRI at 21 DAS) once depletion reaches 30 %
    of RAW, because stress there costs yield. Refill to field capacity.
    Gross depth = net / method efficiency.
    """
    if soil not in SOILS:
        raise ValueError(f"unknown soil '{soil}', choose from {', '.join(SOILS)}")
    if method not in METHODS:
        raise ValueError(f"unknown method '{method}', choose from {', '.join(METHODS)}")
    if start < sown:
        raise ValueError("start date is before sowing date")
    eff = METHODS[method]
    rain_series = list(rain_series or [])
    dr = max(0.0, start_depletion)
    out: list[Day] = []
    for i, et0 in enumerate(et0_series):
        d = start + timedelta(days=i)
        cday = (d - sown).days
        if cday >= crop.season_days:
            break
        kc = kc_on_day(crop, cday)
        etc = kc * et0
        rain = rain_series[i] if i < len(rain_series) and rain_series[i] is not None else 0.0
        taw = SOILS[soil] * root_depth(crop, cday)
        raw = crop.p * taw
        dr = min(max(0.0, dr + etc - effective_rain(rain)), taw)
        day = Day(d.isoformat(), cday, stage_on_day(crop, cday), round(et0, 2), round(kc, 3),
                  round(etc, 2), round(rain, 1), round(dr, 1), round(raw, 1))
        crit = critical_stage(crop, cday)
        if crit:
            day.critical = crit
        if dr >= raw or (crit and dr >= 0.3 * raw and dr > 0):
            day.irrigate = True
            day.net_mm = round(dr, 1)
            day.gross_mm = round(dr / eff, 1)
            day.litres = round(day.gross_mm * area_m2)
            if pump_lps:
                day.pump_h = round(pump_hours(day.gross_mm, area_m2, pump_lps), 2)
            dr = 0.0
        out.append(day)
    return out


def summarise(days: Iterable[Day]) -> dict:
    days = list(days)
    irr = [d for d in days if d.irrigate]
    return {
        "days": len(days),
        "total_etc_mm": round(sum(d.etc for d in days), 1),
        "irrigations": len(irr),
        "total_gross_mm": round(sum(d.gross_mm for d in irr), 1),
        "total_litres": round(sum(d.litres for d in irr)),
        "total_pump_h": round(sum(d.pump_h for d in irr), 1),
        "next_irrigation": irr[0].date if irr else None,
        "critical_stages": [f"{d.date} {d.critical}" for d in days if d.critical],
    }


# --------------------------------------------------------------------------- forecast
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"


def fetch_forecast(lat: float, lon: float, days: int = 16, timeout: float = 20) -> dict:
    """Free 16-day daily forecast from Open-Meteo (no key). Returns parallel lists."""
    q = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "timezone": "Asia/Kolkata", "wind_speed_unit": "ms",
        "forecast_days": max(1, min(days, 16)),
        "daily": ",".join(["temperature_2m_max", "temperature_2m_min", "relative_humidity_2m_max",
                           "relative_humidity_2m_min", "wind_speed_10m_mean",
                           "shortwave_radiation_sum", "precipitation_sum",
                           "et0_fao_evapotranspiration"]),
    })
    req = urllib.request.Request(f"{OPEN_METEO}?{q}", headers={"User-Agent": "SinchaiPlan/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    return {"elevation": data.get("elevation", 0.0), **data["daily"]}


def et0_from_forecast(fc: dict, lat: float) -> tuple[list[str], list[float], list[float]]:
    """Compute our own FAO-56 ET0 for each complete forecast day. Returns (dates, et0, rain)."""
    dates, et0s, rains = [], [], []
    for i, ds in enumerate(fc["time"]):
        vals = [fc[k][i] for k in ("temperature_2m_max", "temperature_2m_min",
                                   "relative_humidity_2m_max", "relative_humidity_2m_min",
                                   "wind_speed_10m_mean", "shortwave_radiation_sum")]
        if any(v is None for v in vals):
            break
        tmax, tmin, rhx, rhn, u10, rs = vals
        doy = date.fromisoformat(ds).timetuple().tm_yday
        et0s.append(et0_penman_monteith(tmax, tmin, rhx, rhn, u2_from_uz(u10), lat, doy,
                                        fc.get("elevation") or 0.0, rs=rs))
        rains.append(fc["precipitation_sum"][i] or 0.0)
        dates.append(ds)
    return dates, et0s, rains


# --------------------------------------------------------------------------- CLI
def _table(days: list[Day], pump: bool) -> str:
    head = f"{'date':<10} {'day':>3} {'stage':<11} {'ET0':>4} {'Kc':>4} {'ETc':>4} {'rain':>4} {'Dr/RAW':>11}  action"
    lines = [head, "-" * len(head)]
    for d in days:
        act = f"[{d.critical}] " if d.critical else ""
        if d.irrigate:
            act += f"IRRIGATE {d.net_mm:.0f} mm net / {d.gross_mm:.0f} mm gross ({d.litres/1000:.0f} kL)"
            if pump:
                act += f", pump {d.pump_h:.1f} h"
        lines.append(f"{d.date:<10} {d.crop_day:>3} {d.stage:<11} {d.et0:>4.1f} {d.kc:>4.2f} "
                     f"{d.etc:>4.1f} {d.rain:>4.0f} {d.depletion_mm:>5.0f}/{d.raw_mm:<5.0f}  {act}")
    return "\n".join(lines)


def _area_m2(a: argparse.Namespace) -> float:
    if a.area_ha:
        return a.area_ha * HECTARE_M2
    return (a.area_acre or 1.0) * ACRE_M2


def cmd_et0(a: argparse.Namespace) -> int:
    d = date.fromisoformat(a.date) if a.date else date.today()
    u2 = a.u2 if a.u2 is not None else u2_from_uz(a.u10)
    v = et0_penman_monteith(a.tmax, a.tmin, a.rhmax, a.rhmin, u2, a.lat, d.timetuple().tm_yday,
                            a.elev, rs=a.rs, sunshine_hours=a.sun)
    print(json.dumps({"date": d.isoformat(), "et0_mm_day": round(v, 2)}) if a.json
          else f"ET0 on {d.isoformat()}: {v:.2f} mm/day")
    return 0


def cmd_crops(a: argparse.Namespace) -> int:
    print(f"{'crop':<10} {'हिंदी':<8} {'days':>4}  stages(ini/dev/mid/late)  Kc ini/mid/end  root m   p")
    for c in CROPS.values():
        print(f"{c.name:<10} {c.hindi:<8} {c.season_days:>4}  {'/'.join(map(str, c.stages)):<24}"
              f"  {c.kc_ini:.2f}/{c.kc_mid:.2f}/{c.kc_end:.2f}   {c.root_max_m:<5} {c.p}")
    print("\nsoils:", ", ".join(f"{k} ({v:.0f} mm/m)" for k, v in SOILS.items()))
    print("methods:", ", ".join(f"{k} ({v:.0%})" for k, v in METHODS.items()))
    return 0


def cmd_plan(a: argparse.Namespace) -> int:
    if a.crop not in CROPS:
        print(f"unknown crop '{a.crop}'. Try: {', '.join(CROPS)}", file=sys.stderr)
        return 2
    crop, sown = CROPS[a.crop], date.fromisoformat(a.sown)
    rain: list[float] = []
    source = ""
    if a.lat is not None and a.lon is not None and a.et0 is None:
        try:
            fc = fetch_forecast(a.lat, a.lon, a.days or 16)
        except Exception as e:  # network or API problem: tell the user how to go offline
            print(f"could not fetch forecast ({e}); pass --et0 MM to plan offline", file=sys.stderr)
            return 3
        dates, et0s, rain = et0_from_forecast(fc, a.lat)
        start = date.fromisoformat(dates[0])
        if start < sown:
            skip = (sown - start).days
            dates, et0s, rain = dates[skip:], et0s[skip:], rain[skip:]
            start = sown
        source = f"Open-Meteo forecast at {a.lat}, {a.lon} (FAO-56 ET0 computed locally)"
    elif a.et0 is not None:
        start = date.fromisoformat(a.start) if a.start else sown
        n = a.days or max(0, crop.season_days - (start - sown).days)
        et0s = [a.et0] * n
        source = f"constant ET0 {a.et0} mm/day"
    else:
        print("give --et0 MM (offline) or --lat/--lon (16-day forecast)", file=sys.stderr)
        return 2
    try:
        days = schedule(crop, sown, start, et0s, a.soil, a.method, _area_m2(a), a.pump_lps,
                        rain, a.depletion)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    s = summarise(days)
    if a.json:
        print(json.dumps({"crop": crop.name, "source": source, "summary": s,
                          "days": [asdict(d) for d in days]}, ensure_ascii=False, indent=1))
        return 0
    print(f"SinchaiPlan · {crop.name} ({crop.hindi}) sown {sown} · soil {a.soil} · {a.method} "
          f"({METHODS[a.method]:.0%} efficient) · {_area_m2(a)/ACRE_M2:.2f} acre")
    print(f"weather: {source}\n")
    rows = days if a.all or len(days) <= 20 else [d for d in days if d.irrigate or d.critical]
    if rows is not days:
        print("(showing irrigation and critical-stage days; add --all for every day)")
    print(_table(rows, bool(a.pump_lps)))
    print(f"\n{s['irrigations']} irrigation(s) over {s['days']} days · crop water use "
          f"{s['total_etc_mm']} mm · water to apply {s['total_gross_mm']} mm "
          f"= {s['total_litres']/1000:.0f} kL" + (f" · pump {s['total_pump_h']} h" if a.pump_lps else ""))
    print(f"next irrigation: {s['next_irrigation'] or 'not needed in this window'}")
    if s["critical_stages"]:
        print("moisture-critical stages in window: " + "; ".join(s["critical_stages"]))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="sinchai", description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("et0", help="FAO-56 Penman-Monteith ET0 for one day")
    e.add_argument("--tmax", type=float, required=True)
    e.add_argument("--tmin", type=float, required=True)
    e.add_argument("--rhmax", type=float, required=True)
    e.add_argument("--rhmin", type=float, required=True)
    w = e.add_mutually_exclusive_group(required=True)
    w.add_argument("--u2", type=float, help="wind at 2 m, m/s")
    w.add_argument("--u10", type=float, help="wind at 10 m, m/s")
    e.add_argument("--lat", type=float, required=True)
    e.add_argument("--elev", type=float, default=0.0)
    e.add_argument("--date", help="YYYY-MM-DD (default today)")
    e.add_argument("--rs", type=float, help="solar radiation MJ/m2/day")
    e.add_argument("--sun", type=float, help="bright sunshine hours")
    e.add_argument("--json", action="store_true")
    e.set_defaults(fn=cmd_et0)

    c = sub.add_parser("crops", help="list crops, soils and irrigation methods")
    c.set_defaults(fn=cmd_crops)

    p = sub.add_parser("plan", help="irrigation schedule for a crop")
    p.add_argument("--crop", required=True)
    p.add_argument("--sown", required=True, help="sowing/transplanting date YYYY-MM-DD")
    p.add_argument("--soil", default="loam", choices=list(SOILS))
    p.add_argument("--method", default="furrow", choices=list(METHODS))
    p.add_argument("--et0", type=float, help="constant ET0 mm/day (offline planning)")
    p.add_argument("--lat", type=float, help="farm latitude (uses 16-day forecast)")
    p.add_argument("--lon", type=float, help="farm longitude")
    p.add_argument("--start", help="first day to plan (offline mode, default sowing date)")
    p.add_argument("--days", type=int, help="days to plan")
    p.add_argument("--depletion", type=float, default=0.0,
                   help="root-zone depletion today in mm (0 = just irrigated / soaked)")
    p.add_argument("--area-acre", type=float)
    p.add_argument("--area-ha", type=float)
    p.add_argument("--pump-lps", type=float, help="pump discharge litres/second")
    p.add_argument("--all", action="store_true", help="show every day")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_plan)
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
