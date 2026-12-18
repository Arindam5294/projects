/* SinchaiPlan core (browser + Node). Same maths as sinchai.py — FAO-56. MIT. */
(function (root) {
  const SIGMA = 4.903e-9, GSC = 0.082, ACRE_M2 = 4046.86;
  const satVp = t => 0.6108 * Math.exp(17.27 * t / (t + 237.3));
  const u2FromUz = (uz, z = 10) => uz * 4.87 / Math.log(67.8 * z - 5.42);
  function ra(lat, doy) {
    const phi = lat * Math.PI / 180, dr = 1 + 0.033 * Math.cos(2 * Math.PI * doy / 365);
    const d = 0.409 * Math.sin(2 * Math.PI * doy / 365 - 1.39);
    const ws = Math.acos(Math.max(-1, Math.min(1, -Math.tan(phi) * Math.tan(d))));
    return [(24 * 60 / Math.PI) * GSC * dr * (ws * Math.sin(phi) * Math.sin(d) + Math.cos(phi) * Math.cos(d) * Math.sin(ws)), 24 * ws / Math.PI];
  }
  function et0({ tmax, tmin, rhmax, rhmin, u2, lat, doy, elev = 0, rs = null, sun = null }) {
    if (tmax < tmin) throw new Error("tmax must be >= tmin");
    const tm = (tmax + tmin) / 2, p = 101.3 * Math.pow((293 - 0.0065 * elev) / 293, 5.26), g = 0.000665 * p;
    const de = 4098 * satVp(tm) / Math.pow(tm + 237.3, 2);
    const es = (satVp(tmax) + satVp(tmin)) / 2, ea = (satVp(tmin) * rhmax / 100 + satVp(tmax) * rhmin / 100) / 2;
    const [R, N] = ra(lat, doy);
    if (rs == null) rs = sun != null ? (0.25 + 0.5 * Math.min(sun, N) / N) * R : 0.16 * Math.sqrt(tmax - tmin) * R;
    const rso = (0.75 + 2e-5 * elev) * R, ratio = rso > 0 ? Math.min(rs / rso, 1) : 1;
    const rnl = SIGMA * (Math.pow(tmax + 273.16, 4) + Math.pow(tmin + 273.16, 4)) / 2 * (0.34 - 0.14 * Math.sqrt(Math.max(ea, 0))) * (1.35 * ratio - 0.35);
    const rn = 0.77 * rs - rnl;
    return Math.max(0, (0.408 * de * rn + g * 900 / (tm + 273) * u2 * (es - ea)) / (de + g * (1 + 0.34 * u2)));
  }
  const C = (name, hindi, stages, ki, km, ke, root, p, critical) => ({ name, hindi, stages, ki, km, ke, root, p, critical, season: stages.reduce((a, b) => a + b) });
  const CROPS = [
    C("wheat", "गेहूँ", [15, 25, 50, 30], .30, 1.15, .25, 1.2, .55, [[21, "crown root initiation"], [42, "tillering"], [63, "jointing"], [84, "flowering"], [105, "milk"]]),
    C("rice", "धान", [30, 30, 60, 30], 1.05, 1.20, .90, .5, .20, [[25, "active tillering"], [60, "panicle initiation"], [90, "flowering"]]),
    C("maize", "मक्का", [20, 35, 40, 30], .30, 1.20, .35, 1.0, .55, [[30, "knee-high"], [55, "tasselling"], [65, "silking"], [85, "grain filling"]]),
    C("sugarcane", "गन्ना", [35, 60, 190, 120], .40, 1.25, .75, 1.2, .65, [[45, "germination"], [90, "tillering"], [150, "grand growth"]]),
    C("cotton", "कपास", [30, 50, 60, 55], .35, 1.18, .60, 1.2, .65, [[45, "squaring"], [75, "flowering"], [105, "boll development"]]),
    C("mustard", "सरसों", [25, 35, 45, 25], .35, 1.10, .35, 1.0, .60, [[30, "pre-flowering"], [60, "pod filling"]]),
    C("potato", "आलू", [25, 30, 30, 20], .50, 1.15, .75, .5, .35, [[20, "stolon formation"], [45, "tuber initiation"], [65, "tuber bulking"]]),
    C("tomato", "टमाटर", [30, 40, 40, 25], .60, 1.15, .80, .9, .40, [[35, "flowering"], [60, "fruit set"], [80, "fruit enlargement"]]),
    C("onion", "प्याज", [15, 25, 70, 40], .70, 1.05, .75, .4, .30, [[40, "bulb initiation"], [75, "bulb development"]]),
    C("groundnut", "मूँगफली", [25, 35, 45, 25], .40, 1.15, .60, .6, .50, [[30, "flowering"], [50, "pegging"], [75, "pod development"]]),
    C("chickpea", "चना", [20, 30, 35, 25], .40, 1.00, .35, .8, .50, [[45, "pre-flowering"], [75, "pod filling"]]),
    C("soybean", "सोयाबीन", [20, 30, 50, 20], .40, 1.15, .50, .8, .50, [[40, "flowering"], [65, "pod filling"]]),
  ];
  const SOILS = { sandy: 80, sandy_loam: 120, loam: 150, clay_loam: 170, clay: 180, black_cotton: 200 };
  const METHODS = { flood: .60, furrow: .65, border: .70, sprinkler: .75, drip: .90 };
  function kc(c, d) {
    const [i, v, m, l] = c.stages;
    if (d < i) return c.ki; if (d < i + v) return c.ki + (d - i) / v * (c.km - c.ki);
    if (d < i + v + m) return c.km; if (d < c.season) return c.km + (d - i - v - m) / l * (c.ke - c.km); return c.ke;
  }
  function stage(c, d) { const [i, v, m] = c.stages; return d < i ? "initial" : d < i + v ? "development" : d < i + v + m ? "mid-season" : d < c.season ? "late" : "harvest"; }
  const rootDepth = (c, d) => { const f = c.stages[0] + c.stages[1]; return d >= f ? c.root : 0.15 + (c.root - 0.15) * d / f; };
  const effRain = r => r < 5 ? 0 : 0.8 * r;
  const addDays = (iso, n) => { const t = new Date(iso + "T00:00:00Z"); t.setUTCDate(t.getUTCDate() + n); return t.toISOString().slice(0, 10); };
  const diffDays = (a, b) => Math.round((new Date(a + "T00:00:00Z") - new Date(b + "T00:00:00Z")) / 864e5);
  function schedule({ crop, sown, start, et0s, rains = [], soil = "loam", method = "furrow", areaM2 = ACRE_M2, pumpLps = null, depletion = 0 }) {
    const eff = METHODS[method]; let dr = Math.max(0, depletion); const out = [];
    for (let i = 0; i < et0s.length; i++) {
      const dt = addDays(start, i), cd = diffDays(dt, sown); if (cd >= crop.season) break; if (cd < 0) continue;
      const k = kc(crop, cd), etc = k * et0s[i], rain = rains[i] || 0, taw = SOILS[soil] * rootDepth(crop, cd), raw = crop.p * taw;
      dr = Math.min(Math.max(0, dr + etc - effRain(rain)), taw);
      const crit = (crop.critical.find(x => x[0] === cd) || [])[1] || "";
      const row = { date: dt, day: cd, stage: stage(crop, cd), et0: et0s[i], kc: k, etc, rain, dr, raw, critical: crit, irrigate: false };
      if (dr >= raw || (crit && dr >= 0.3 * raw && dr > 0)) {
        row.irrigate = true; row.net = dr; row.gross = dr / eff; row.litres = row.gross * areaM2;
        if (pumpLps) row.pumpH = row.litres / pumpLps / 3600; dr = 0;
      }
      out.push(row);
    }
    return out;
  }
  async function forecast(lat, lon) {
    const q = new URLSearchParams({ latitude: lat, longitude: lon, timezone: "Asia/Kolkata", wind_speed_unit: "ms", forecast_days: 16,
      daily: "temperature_2m_max,temperature_2m_min,relative_humidity_2m_max,relative_humidity_2m_min,wind_speed_10m_mean,shortwave_radiation_sum,precipitation_sum" });
    const j = await (await fetch("https://api.open-meteo.com/v1/forecast?" + q)).json(), d = j.daily, dates = [], et0s = [], rains = [];
    for (let i = 0; i < d.time.length; i++) {
      const v = ["temperature_2m_max", "temperature_2m_min", "relative_humidity_2m_max", "relative_humidity_2m_min", "wind_speed_10m_mean", "shortwave_radiation_sum"].map(k => d[k][i]);
      if (v.some(x => x == null)) break;
      const doy = diffDays(d.time[i], d.time[i].slice(0, 4) + "-01-01") + 1;
      et0s.push(et0({ tmax: v[0], tmin: v[1], rhmax: v[2], rhmin: v[3], u2: u2FromUz(v[4]), lat, doy, elev: j.elevation || 0, rs: v[5] }));
      rains.push(d.precipitation_sum[i] || 0); dates.push(d.time[i]);
    }
    return { dates, et0s, rains };
  }
  const api = { satVp, u2FromUz, ra, et0, CROPS, SOILS, METHODS, kc, stage, rootDepth, schedule, forecast, ACRE_M2, addDays, diffDays };
  if (typeof module !== "undefined") module.exports = api; else root.Sinchai = api;
})(this);
