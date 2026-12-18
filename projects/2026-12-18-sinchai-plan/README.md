# SinchaiPlan 💧🌾 · सिंचाई योजना

**When to irrigate, how much water, and how long to run the pump** — an FAO-56 irrigation scheduler for Indian crops, with a free 16-day weather forecast for the exact field and moisture-critical stages (like wheat CRI at 21 DAS) flagged.

![SinchaiPlan web app](screenshot.png)

## Problem
Most Indian farmers irrigate by habit or by calendar. Over-irrigation wastes groundwater and diesel or electricity, and leaches fertiliser. Under-irrigation at a critical stage (crown-root initiation in wheat, panicle initiation in rice, tuber initiation in potato) quietly cuts yield. The science to fix this exists (FAO-56 Penman–Monteith crop water balance), but it sits in textbooks and spreadsheets that farmers and extension staff never open.

## Who it helps in Indian agriculture
- **Farmers with a borewell, canal or pump set:** a dated plan in plain numbers: irrigate on 30 Dec, 107 mm, run the 5 L/s pump for 24 h.
- **KVK / ATMA extension officers and FPOs:** schedules for a village's crops in seconds, ready to print or share on WhatsApp.
- **Drip and sprinkler dealers, PMKSY "Per Drop More Crop" field staff:** show the water and pump hours saved versus flood irrigation.
- **Agricultural Engineering students (GATE AG, ICAR exams):** a tested reference implementation of FAO-56 equations 6–50, the Kc curve and the soil-water balance.

## What it does
| | |
|---|---|
| ET₀ | FAO-56 Penman–Monteith from Tmax/Tmin, RH, wind, sunshine or radiation (Hargreaves fallback) |
| Weather | Free [Open-Meteo](https://open-meteo.com/) 16-day forecast by lat/lon, no API key; ET₀ computed locally |
| Crops | wheat, rice, maize, sugarcane, cotton, mustard, potato, tomato, onion, groundnut, chickpea, soybean (FAO-56 Kc and stage lengths) |
| Soils | sandy, sandy loam, loam, clay loam, clay, black cotton (vertisol) |
| Methods | flood 60%, furrow 65%, border 70%, sprinkler 75%, drip 90% efficiency |
| Output | irrigation dates, net and gross depth (mm), kilolitres per field, pump running hours, critical-stage alerts, JSON |

## How to run
No installs: Python 3.9+ standard library only.

```bash
# whole-season plan offline (average ET0 3.5 mm/day)
python sinchai.py plan --crop wheat --sown 2026-11-20 --soil loam --method sprinkler --et0 3.5 --area-acre 1 --pump-lps 4

# next 16 days for a real field from the live forecast (Bhubaneswar here)
python sinchai.py plan --crop wheat --sown 2026-11-18 --lat 20.30 --lon 85.82 --pump-lps 5 --depletion 35

# one-day ET0, list crops
python sinchai.py et0 --tmax 32 --tmin 18 --rhmax 85 --rhmin 40 --u10 2 --lat 20.3 --sun 8
python sinchai.py crops
```

**Web app:** open `index.html` (it uses `sinchai.js`, the same maths in JavaScript) or serve the folder with `python -m http.server`. It works on a phone.

Sample output: see [`demo.txt`](demo.txt). Real output from 18 Dec 2026:
```
2026-12-30  42 mid-season   3.3 1.15  3.8    0    69/99     [tillering] IRRIGATE 69 mm net / 107 mm gross (431 kL), pump 24.0 h
next irrigation: 2026-12-30
```

## How it works
1. **ET₀:** FAO-56 eq. 6, with Ra from eq. 21, Rs from Ångström (eq. 35) or Hargreaves (eq. 50), net longwave from eq. 39, and wind adjusted to 2 m (eq. 47).
2. **Kc curve:** linear FAO-56 four-stage curve (Kc ini → mid → end).
3. **Root-zone balance:** roots grow from 0.15 m to the crop's maximum depth. TAW = soil water holding × root depth, and RAW = p × TAW. Effective rain is 80% of any shower of 5 mm or more.
4. **Decision:** irrigate when depletion ≥ RAW, or on a moisture-critical stage day once 30% of RAW is used. The field is refilled to field capacity, and gross depth = net ÷ efficiency.
5. **Pump hours:** litres = gross mm × area m², and hours = litres ÷ (L/s × 3600).

## Tests
```bash
pip install pytest && python -m pytest -q      # 16 tests, checked against FAO-56 worked examples 8, 14 and 18
node test_sinchai_js.cjs                       # browser core gives the same dates and depths as Python
```

## Limits
Kc values, stage lengths and critical stages are typical FAO-56 and Indian package-of-practice figures, so tune them to your variety and region with your KVK. Transplanted rice under standing water needs a ponding model; here rice is treated as an AWD (alternate wetting and drying) field. The soil starts at field capacity unless you pass `--depletion`.

MIT © Swanix Labs · Weather data © Open-Meteo (CC BY 4.0)
