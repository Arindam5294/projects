"""Tests for SinchaiPlan — checked against worked examples in FAO Irrigation & Drainage Paper 56."""
from datetime import date

import pytest

import sinchai as s


def test_saturation_vapour_pressure_fao_table():
    # FAO-56 Annex 2, Table 2.3: e°(25 °C) = 3.168 kPa, e°(15 °C) = 1.705 kPa
    assert s.sat_vp(25) == pytest.approx(3.168, abs=0.002)
    assert s.sat_vp(15) == pytest.approx(1.705, abs=0.002)


def test_wind_conversion_example_14():
    # FAO-56 Example 14: 3.2 m/s at 10 m -> 2.4 m/s at 2 m
    assert s.u2_from_uz(3.2, 10) == pytest.approx(2.4, abs=0.02)


def test_extraterrestrial_radiation_example_8():
    # FAO-56 Example 8: 20 °S on 3 September (day 246): Ra = 32.2 MJ m-2 day-1
    ra, n = s.extraterrestrial_radiation(-20.0, 246)
    assert ra == pytest.approx(32.2, abs=0.15)
    assert n == pytest.approx(11.7, abs=0.1)  # Example 9


def test_et0_example_18_uccle():
    # FAO-56 Example 18: Uccle (50°48'N, 100 m) on 6 July -> ET0 = 3.9 mm/day
    v = s.et0_penman_monteith(21.5, 12.3, 84, 63, s.u2_from_uz(10 / 3.6, 10), 50.8, 187,
                              100, sunshine_hours=9.25)
    assert v == pytest.approx(3.9, abs=0.1)


def test_et0_rejects_bad_input():
    with pytest.raises(ValueError):
        s.et0_penman_monteith(10, 20, 80, 50, 2, 20, 100)
    with pytest.raises(ValueError):
        s.et0_penman_monteith(30, 20, 40, 60, 2, 20, 100)


def test_et0_hargreaves_fallback_reasonable_for_odisha_winter():
    v = s.et0_penman_monteith(27, 15, 90, 40, 1.2, 20.3, 352, 50)
    assert 2.0 < v < 4.5


def test_kc_curve_shape_wheat():
    w = s.CROPS["wheat"]
    assert s.kc_on_day(w, 0) == w.kc_ini
    assert s.kc_on_day(w, 15 + 12) == pytest.approx(w.kc_ini + 12 / 25 * (w.kc_mid - w.kc_ini))
    assert s.kc_on_day(w, 60) == w.kc_mid
    assert s.kc_on_day(w, w.season_days - 1) == pytest.approx(w.kc_end, abs=0.04)
    assert s.kc_on_day(w, 500) == w.kc_end
    assert s.stage_on_day(w, 0) == "initial" and s.stage_on_day(w, 200) == "harvest"


def test_root_depth_grows_then_caps():
    m = s.CROPS["maize"]
    assert s.root_depth(m, 0) == pytest.approx(0.15)
    assert s.root_depth(m, 100) == m.root_max_m
    assert s.root_depth(m, 20) < s.root_depth(m, 40)


def test_effective_rain_and_pump_hours():
    assert s.effective_rain(3) == 0
    assert s.effective_rain(20) == pytest.approx(16)
    # 50 mm over 1 acre = 202 343 L; 5 L/s pump -> 11.24 h
    assert s.pump_hours(50, s.ACRE_M2, 5) == pytest.approx(11.24, abs=0.01)
    with pytest.raises(ValueError):
        s.pump_hours(10, 100, 0)


def test_schedule_irrigates_when_raw_is_reached_and_refills():
    crop = s.CROPS["wheat"]
    days = s.schedule(crop, date(2026, 11, 20), date(2026, 11, 20), [4.0] * 120,
                      soil="loam", method="drip", pump_lps=5)
    irr = [d for d in days if d.irrigate]
    assert irr, "a 120-day dry season must need irrigation"
    for d in irr:
        assert d.depletion_mm >= d.raw_mm or (d.critical and d.depletion_mm >= 0.3 * d.raw_mm)
        assert d.gross_mm == pytest.approx(d.net_mm / 0.90, abs=0.1)
        assert d.pump_h > 0
    # water applied (net) can never exceed what the crop used
    assert sum(d.net_mm for d in irr) <= sum(d.etc for d in days) + 1e-6
    assert len(days) == crop.season_days


def test_schedule_rain_delays_irrigation():
    crop = s.CROPS["onion"]     # shallow roots: dries out quickly
    dry = s.schedule(crop, date(2026, 11, 1), date(2026, 11, 1), [4.0] * 30)
    wet = s.schedule(crop, date(2026, 11, 1), date(2026, 11, 1), [4.0] * 30,
                     rain_series=[0, 0, 0, 0, 0, 0, 0, 30] + [0] * 22)
    water = lambda ds: sum(d.gross_mm for d in ds)
    assert water(wet) < water(dry)
    assert wet[7].depletion_mm == 0 and wet[7].rain == 30


def test_schedule_validates_inputs():
    crop = s.CROPS["rice"]
    with pytest.raises(ValueError):
        s.schedule(crop, date(2026, 7, 1), date(2026, 6, 1), [5.0])
    with pytest.raises(ValueError):
        s.schedule(crop, date(2026, 7, 1), date(2026, 7, 1), [5.0], soil="moon_dust")


def test_forecast_parser_skips_incomplete_days():
    fc = {"elevation": 54, "time": ["2026-12-18", "2026-12-19"],
          "temperature_2m_max": [27.0, None], "temperature_2m_min": [19.1, 16.4],
          "relative_humidity_2m_max": [97, 89], "relative_humidity_2m_min": [61, 43],
          "wind_speed_10m_mean": [1.5, 2.17], "shortwave_radiation_sum": [13.25, 15.34],
          "precipitation_sum": [0.9, 0.0], "et0_fao_evapotranspiration": [2.64, 3.24]}
    dates, et0, rain = s.et0_from_forecast(fc, 20.28)
    assert dates == ["2026-12-18"]
    assert et0[0] == pytest.approx(2.64, abs=0.35)   # agrees with Open-Meteo's own FAO ET0
    assert rain == [0.9]


def test_cli_plan_offline(capsys):
    rc = s.main(["plan", "--crop", "wheat", "--sown", "2026-11-20", "--et0", "3.5",
                 "--method", "sprinkler", "--pump-lps", "4"])
    out = capsys.readouterr().out
    assert rc == 0 and "IRRIGATE" in out and "next irrigation" in out


def test_cli_json_and_unknown_crop(capsys):
    assert s.main(["plan", "--crop", "banana", "--sown", "2026-11-20", "--et0", "3"]) == 2
    assert s.main(["et0", "--tmax", "30", "--tmin", "18", "--rhmax", "90", "--rhmin", "40",
                   "--u10", "2", "--lat", "20.3", "--date", "2026-12-18", "--json"]) == 0
    assert '"et0_mm_day"' in capsys.readouterr().out


def test_critical_stage_triggers_early_irrigation():
    w = s.CROPS["wheat"]
    assert s.critical_stage(w, 21) == "crown root initiation"
    assert s.critical_stage(w, 22) is None
    days = s.schedule(w, date(2026, 11, 20), date(2026, 11, 20), [3.5] * 40)
    cri = days[21]
    assert cri.critical == "crown root initiation"
    assert cri.irrigate and cri.depletion_mm < cri.raw_mm   # irrigated before RAW because CRI
