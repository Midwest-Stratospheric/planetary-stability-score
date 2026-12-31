"""Reference implementation of the Aerostratospheric Planetary Stability Score.

This is a faithful Python port of the scoring logic served live at
https://www.aerostratospheric.com/planetary-stability-api.php (model version 1.0.0).
Given the same upstream responses and the same timestamp, it produces the
same factor scores, composite score, band, and station rows.

Standard library only. Readings are never fabricated: a feed that cannot be
read is marked unavailable and the remaining weights are reweighted.
"""
from __future__ import annotations

import calendar
import json
import math
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

MODEL_VERSION = "1.0.0"
USER_AGENT = "AerostratosphericPlanetaryStability/1.0 (https://www.aerostratospheric.com/planetary-stability.html)"

UPSTREAM = {
    "swpc_kp": "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json",
    "swpc_scales": "https://services.swpc.noaa.gov/products/noaa-scales.json",
    "goes_xray": "https://services.swpc.noaa.gov/json/goes/primary/xrays-6-hour.json",
    "usgs_25": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson",
    "nasa_eonet": "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&days=14",
}
MET_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={lat:.2f}&lon={lon:.2f}"

# 16 geographically balanced reference points with 1991-2020 monthly mean
# temperatures (deg C, January to December), identical to the live service.
STATIONS = [
    {"id": "nyc", "name": "New York", "region": "North America", "lat": 40.71, "lon": -74.01, "normals": [0.9, 2.2, 6.0, 12.1, 17.4, 22.4, 25.3, 24.6, 20.6, 14.4, 8.9, 3.9]},
    {"id": "phx", "name": "Phoenix", "region": "North America", "lat": 33.45, "lon": -112.07, "normals": [13.8, 15.7, 19.2, 23.1, 28.0, 33.3, 35.3, 34.8, 31.8, 25.1, 18.2, 13.4]},
    {"id": "anc", "name": "Anchorage", "region": "Subarctic NA", "lat": 61.22, "lon": -149.90, "normals": [-8.4, -6.5, -3.2, 2.9, 9.0, 13.3, 15.3, 14.1, 9.4, 2.2, -5.0, -7.2]},
    {"id": "hnl", "name": "Honolulu", "region": "Central Pacific", "lat": 21.31, "lon": -157.86, "normals": [23.1, 23.1, 23.7, 24.7, 25.6, 26.8, 27.4, 27.8, 27.6, 26.8, 25.3, 23.9]},
    {"id": "gru", "name": "Sao Paulo", "region": "South America", "lat": -23.55, "lon": -46.63, "normals": [23.1, 23.5, 22.5, 20.7, 18.0, 16.8, 16.3, 17.4, 18.7, 20.2, 21.1, 22.6]},
    {"id": "bue", "name": "Buenos Aires", "region": "South America", "lat": -34.60, "lon": -58.38, "normals": [24.9, 23.6, 21.9, 17.9, 14.5, 11.7, 11.0, 12.8, 14.6, 17.8, 20.7, 23.3]},
    {"id": "lon", "name": "London", "region": "Europe", "lat": 51.51, "lon": -0.13, "normals": [5.6, 5.8, 7.9, 10.5, 13.7, 16.8, 19.0, 18.7, 15.9, 12.3, 8.4, 5.9]},
    {"id": "rek", "name": "Reykjavik", "region": "North Atlantic", "lat": 64.15, "lon": -21.94, "normals": [0.4, 0.7, 1.3, 3.6, 6.9, 9.9, 11.6, 11.1, 8.3, 4.9, 2.1, 0.6]},
    {"id": "hel", "name": "Helsinki", "region": "Northern Europe", "lat": 60.17, "lon": 24.94, "normals": [-3.1, -3.8, -0.7, 4.4, 10.4, 14.9, 18.1, 16.9, 12.3, 6.6, 2.4, -0.7]},
    {"id": "cai", "name": "Cairo", "region": "North Africa", "lat": 30.04, "lon": 31.24, "normals": [14.0, 15.4, 18.0, 21.6, 25.3, 28.0, 28.8, 28.8, 27.1, 24.0, 19.4, 15.3]},
    {"id": "nbo", "name": "Nairobi", "region": "East Africa", "lat": -1.29, "lon": 36.82, "normals": [19.7, 20.5, 20.7, 19.9, 18.9, 17.5, 16.6, 17.1, 18.6, 19.7, 19.2, 19.1]},
    {"id": "cpt", "name": "Cape Town", "region": "Southern Africa", "lat": -33.92, "lon": 18.42, "normals": [21.2, 21.3, 20.0, 17.6, 15.1, 13.0, 12.5, 13.0, 14.4, 16.5, 18.4, 20.1]},
    {"id": "bom", "name": "Mumbai", "region": "South Asia", "lat": 19.08, "lon": 72.88, "normals": [24.5, 25.4, 27.7, 29.4, 30.8, 29.3, 27.8, 27.6, 27.9, 28.9, 28.0, 25.8]},
    {"id": "sin", "name": "Singapore", "region": "Southeast Asia", "lat": 1.35, "lon": 103.82, "normals": [26.8, 27.3, 27.8, 28.2, 28.6, 28.5, 28.2, 28.1, 28.0, 27.9, 27.2, 26.7]},
    {"id": "tyo", "name": "Tokyo", "region": "East Asia", "lat": 35.68, "lon": 139.65, "normals": [5.4, 6.1, 9.4, 14.3, 18.8, 21.9, 25.7, 26.9, 23.3, 18.0, 12.5, 7.7]},
    {"id": "syd", "name": "Sydney", "region": "Oceania", "lat": -33.87, "lon": 151.21, "normals": [23.5, 23.3, 22.1, 19.4, 16.3, 13.8, 13.0, 14.3, 16.8, 18.9, 20.6, 22.3]},
]

BASE_WEIGHTS = {"temperature": 0.30, "atmosphere": 0.25, "space": 0.20, "seismic": 0.15, "hazards": 0.10}

DISCLAIMER = (
    "Independent informational index computed by Aerostratospheric from public scientific feeds. "
    "Not an official government warning, flight advisory, or safety forecast."
)


def php_round(value: float, digits: int = 0) -> float:
    """Round half away from zero, as PHP round() does by default."""
    # PHP rounds the 15-significant-digit decimal representation, so a value
    # stored as 3.9499999999999997 is treated as 3.95 before rounding.
    q = Decimal(1).scaleb(-digits)
    return float(Decimal(format(float(value), ".15g")).quantize(q, rounding=ROUND_HALF_UP))


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) or (
        isinstance(v, str) and _is_numeric_str(v)
    )


def _is_numeric_str(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


def expected_normal(normals: list[float], ts: int) -> float:
    """Interpolate the monthly normal for the UTC date, matching the live service."""
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    month, day = dt.month, dt.day
    days_in_month = calendar.monthrange(dt.year, dt.month)[1]
    mid = 15.0
    if day >= mid:
        m1 = month - 1
        m2 = month % 12
        frac = (day - mid) / max(15.0, float(days_in_month - mid + 15))
    else:
        m1 = (month + 10) % 12
        m2 = month - 1
        frac = (day + 15.0) / 30.0
    frac = max(0.0, min(1.0, frac))
    return normals[m1] + (normals[m2] - normals[m1]) * frac


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def band_for(score: float | None) -> dict[str, Any]:
    if score is None:
        return {"code": "UNAVAIL", "tier": 0, "label": "Unavailable", "color": "#94a3b8",
                "bg": "rgba(148,163,184,0.14)", "shape": "dash",
                "summary": "Live upstream data feeds are temporarily unreachable. Readings are never fabricated."}
    bands = [
        (85.0, "BAND 1", 1, "Calm", "#34d399", "rgba(16,185,129,0.14)", "circle",
         "Global temperatures, atmospheric flow, space weather, and geophysical activity are tracking close to seasonal baselines."),
        (70.0, "BAND 2", 2, "Steady", "#38bdf8", "rgba(56,189,248,0.14)", "diamond",
         "Routine synoptic variation across weather, geomagnetic, or seismic feeds with localized departures from normal."),
        (55.0, "BAND 3", 3, "Active", "#fbbf24", "rgba(245,158,11,0.15)", "triangle",
         "Notable departures across one or more monitored planetary feeds, such as strong temperature anomalies, storm systems, or elevated geomagnetic activity."),
        (35.0, "BAND 4", 4, "Elevated", "#fb923c", "rgba(249,115,22,0.15)", "hexagon",
         "Broad or pronounced activity across multiple monitored planetary systems simultaneously."),
    ]
    for threshold, code, tier, label, color, bg, shape, summary in bands:
        if score >= threshold:
            return {"code": code, "tier": tier, "label": label, "color": color, "bg": bg, "shape": shape, "summary": summary}
    return {"code": "BAND 5", "tier": 5, "label": "Disturbed", "color": "#fb7185",
            "bg": "rgba(244,63,94,0.16)", "shape": "octagon",
            "summary": "Significant multi-system departure across monitored global atmospheric, geomagnetic, or geophysical feeds."}


def _fetch(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = resp.read().decode("utf-8", "replace")
            ok = 200 <= resp.status < 300 and body != ""
            return {"ok": ok, "status": resp.status, "body": body}
    except Exception as exc:  # network failure -> feed unavailable
        return {"ok": False, "status": 0, "body": "", "error": str(exc)}


def fetch_upstreams() -> dict[str, dict[str, Any]]:
    urls = dict(UPSTREAM)
    for st in STATIONS:
        urls["met_" + st["id"]] = MET_URL.format(lat=st["lat"], lon=st["lon"])
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(_fetch, urls.values()))
    return dict(zip(urls.keys(), results))


def _json(resp: dict[str, Any] | None) -> Any:
    if not resp or not resp.get("ok"):
        return None
    try:
        return json.loads(resp.get("body") or "")
    except ValueError:
        return None


def _get(d: Any, *path: str) -> Any:
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def compute_score(responses: dict[str, dict[str, Any]], now: int) -> dict[str, Any]:
    """Compute the score from upstream responses.

    responses maps keys (swpc_kp, swpc_scales, goes_xray, usgs_25, nasa_eonet,
    met_<station id>) to dicts with "ok" (bool) and "body" (JSON text).
    """
    station_rows: list[dict[str, Any]] = []
    abs_anoms: list[float] = []
    signed_anoms: list[float] = []
    extreme = 0
    peak_winds: list[float] = []
    gales = 0
    press_devs: list[float] = []
    deep_lows = 0
    heavy_precip = 0

    for st in STATIONS:
        r = responses.get("met_" + st["id"]) or {"ok": False}
        expected = php_round(expected_normal(st["normals"], now), 1)
        base = {"id": st["id"], "name": st["name"], "region": st["region"], "lat": st["lat"], "lon": st["lon"]}
        unavailable = {**base, "status": "unavailable", "normal_c": expected, "mean_24h_c": None,
                       "current_c": None, "anomaly_c": None, "wind_peak_ms": None,
                       "pressure_hpa": None, "precip_24h_mm": None}
        if not r.get("ok"):
            station_rows.append(unavailable)
            continue
        series = _get(_json(r), "properties", "timeseries")
        if not isinstance(series, list) or len(series) < 6:
            station_rows.append(unavailable)
            continue

        temps: list[float] = []
        winds: list[float] = []
        pressures: list[float] = []
        precip_sum = 0.0
        current_temp = None
        current_press = None
        for idx, pt in enumerate(series[:24]):
            det = _get(pt, "data", "instant", "details") or {}
            if _num(det.get("air_temperature")):
                t = float(det["air_temperature"])
                temps.append(t)
                if idx == 0:
                    current_temp = t
            if _num(det.get("wind_speed")):
                winds.append(float(det["wind_speed"]))
            if _num(det.get("air_pressure_at_sea_level")):
                p = float(det["air_pressure_at_sea_level"])
                pressures.append(p)
                if idx == 0:
                    current_press = p
            p1h = _get(pt, "data", "next_1_hours", "details", "precipitation_amount")
            if _num(p1h):
                precip_sum += float(p1h)

        if not temps:
            continue  # live service omits stations with no temperature values
        mean24h = sum(temps) / len(temps)
        anom = mean24h - expected
        abs_anom = abs(anom)
        peak_wind = max(winds) if winds else 0.0
        min_press = min(pressures) if pressures else 1013.25
        press_dev = abs(min_press - 1013.25)

        abs_anoms.append(abs_anom)
        signed_anoms.append(anom)
        if abs_anom >= 6.0:
            extreme += 1
        peak_winds.append(peak_wind)
        if peak_wind >= 14.0:
            gales += 1
        press_devs.append(press_dev)
        if min_press < 990.0:
            deep_lows += 1
        if precip_sum >= 25.0:
            heavy_precip += 1

        station_rows.append({
            **base, "status": "ok", "normal_c": expected,
            "current_c": php_round(current_temp, 1) if current_temp is not None else None,
            "mean_24h_c": php_round(mean24h, 1),
            "anomaly_c": php_round(anom, 1),
            "wind_peak_ms": php_round(peak_wind, 1),
            "pressure_hpa": php_round(current_press, 1) if current_press is not None else None,
            "pressure_min_24h_hpa": php_round(min_press, 1),
            "precip_24h_mm": php_round(precip_sum, 1),
        })

    reporting = len(abs_anoms)
    met_doc = "https://api.met.no/weatherapi/locationforecast/2.0/documentation"
    if reporting >= 4:
        mean_abs = sum(abs_anoms) / reporting
        mean_signed = sum(signed_anoms) / reporting
        extreme_frac = extreme / reporting
        temp_score = php_round(clamp(100.0 - max(0.0, mean_abs - 1.0) * 14.0 - extreme_frac * 25.0, 0.0, 100.0), 1)

        mean_peak_wind = sum(peak_winds) / reporting
        gale_frac = gales / reporting
        mean_press_dev = sum(press_devs) / reporting
        deep_low_frac = deep_lows / reporting
        heavy_frac = heavy_precip / reporting
        wind_pen = max(0.0, mean_peak_wind - 6.0) * 4.5 + gale_frac * 35.0
        press_pen = max(0.0, mean_press_dev - 6.0) * 2.5 + deep_low_frac * 30.0
        precip_pen = heavy_frac * 25.0
        atmo_score = php_round(clamp(100.0 - wind_pen - press_pen - precip_pen, 0.0, 100.0), 1)

        temp_factor = {"name": "Global Temperature Anomalies", "base_weight": 0.30, "status": "ok", "score": temp_score,
                       "source": "MET Norway Locationforecast 2.0 vs. 1991-2020 normals", "source_url": met_doc,
                       "metrics": {"stations_reporting": reporting, "stations_total": len(STATIONS),
                                   "mean_abs_anomaly_c": php_round(mean_abs, 2),
                                   "mean_signed_anomaly_c": php_round(mean_signed, 2),
                                   "extreme_stations_6c": extreme}}
        atmo_factor = {"name": "Atmospheric Dynamics (Wind, Pressure & Precip)", "base_weight": 0.25, "status": "ok",
                       "score": atmo_score, "source": "MET Norway Locationforecast 2.0", "source_url": met_doc,
                       "metrics": {"stations_reporting": reporting,
                                   "mean_peak_wind_ms": php_round(mean_peak_wind, 1),
                                   "gale_stations_14ms": gales,
                                   "mean_pressure_dev_hpa": php_round(mean_press_dev, 1),
                                   "deep_low_stations_990hpa": deep_lows,
                                   "heavy_precip_stations_25mm": heavy_precip}}
    else:
        temp_factor = {"name": "Global Temperature Anomalies", "base_weight": 0.30, "status": "unavailable", "score": None,
                       "source": "MET Norway Locationforecast 2.0", "source_url": met_doc,
                       "metrics": {"stations_reporting": reporting, "stations_total": len(STATIONS)}}
        atmo_factor = {"name": "Atmospheric Dynamics (Wind, Pressure & Precip)", "base_weight": 0.25,
                       "status": "unavailable", "score": None, "source": "MET Norway Locationforecast 2.0",
                       "source_url": met_doc,
                       "metrics": {"stations_reporting": reporting, "stations_total": len(STATIONS)}}

    # Geomagnetic and space weather (NOAA SWPC)
    kp_val = None
    kp_time = None
    kp_json = _json(responses.get("swpc_kp"))
    if isinstance(kp_json, list) and kp_json:
        last = kp_json[-1]
        if isinstance(last, dict):
            if _num(last.get("Kp")):
                kp_val = float(last["Kp"])
                kp_time = str(last.get("time_tag") or "")
        elif isinstance(last, list) and len(last) > 1 and _num(last[1]):
            kp_val = float(last[1])
            kp_time = str(last[0] or "")

    r_scale = s_scale = g_scale = 0
    sc_json = _json(responses.get("swpc_scales"))
    cur = sc_json.get("0") if isinstance(sc_json, dict) else None
    if isinstance(cur, dict):
        for key, setter in (("R", "r"), ("S", "s"), ("G", "g")):
            v = _get(cur, key, "Scale")
            val = int(float(v)) if _num(v) else 0
            if setter == "r":
                r_scale = val
            elif setter == "s":
                s_scale = val
            else:
                g_scale = val

    xray_flux = None
    xray_class = "Unknown"
    xr_json = _json(responses.get("goes_xray"))
    if isinstance(xr_json, list):
        for row in reversed(xr_json):
            if isinstance(row, dict) and row.get("energy") == "0.1-0.8nm" and _num(row.get("flux")):
                xray_flux = float(row["flux"])
                break
    flare_pen = 0.0
    if xray_flux is not None:
        if xray_flux < 1e-7:
            xray_class = "A" + _fmt_round(xray_flux / 1e-8)
        elif xray_flux < 1e-6:
            xray_class = "B" + _fmt_round(xray_flux / 1e-7)
            flare_pen = 1.0
        elif xray_flux < 1e-5:
            c = xray_flux / 1e-6
            xray_class = "C" + _fmt_round(c)
            flare_pen = 3.0 + (c / 10.0) * 7.0
        elif xray_flux < 1e-4:
            m = xray_flux / 1e-5
            xray_class = "M" + _fmt_round(m)
            flare_pen = 15.0 + (m / 10.0) * 15.0
        else:
            x = xray_flux / 1e-4
            xray_class = "X" + _fmt_round(x)
            flare_pen = min(50.0, 35.0 + x * 3.0)

    swpc = "NOAA Space Weather Prediction Center (SWPC)"
    if kp_val is not None:
        kp_pen = min(95.0, math.pow(max(0.0, kp_val) / 9.0, 1.55) * 98.0)
        scale_pen = max(0, max(r_scale, s_scale, g_scale) - 1) * 5.0
        space_score = php_round(clamp(100.0 - kp_pen - flare_pen - scale_pen, 0.0, 100.0), 1)
        space_factor = {"name": "Geomagnetic & Space Weather", "base_weight": 0.20, "status": "ok", "score": space_score,
                        "source": swpc, "source_url": "https://www.swpc.noaa.gov/",
                        "metrics": {"kp_index": php_round(kp_val, 2), "kp_time_utc": kp_time, "xray_class": xray_class,
                                    "xray_flux_wm2": xray_flux, "r_scale": r_scale, "s_scale": s_scale, "g_scale": g_scale}}
    else:
        space_factor = {"name": "Geomagnetic & Space Weather", "base_weight": 0.20, "status": "unavailable",
                        "score": None, "source": swpc, "source_url": "https://www.swpc.noaa.gov/", "metrics": []}

    # Seismic activity (USGS, past day, M2.5+)
    eq = _json(responses.get("usgs_25"))
    features = eq.get("features") if isinstance(eq, dict) and isinstance(eq.get("features"), list) else None
    usgs_name = "USGS Earthquake Hazards Program"
    usgs_url = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php"
    if features is not None:
        c25 = c45 = c60 = 0
        max_mag = 0.0
        max_place = ""
        for f in features:
            mag = _get(f, "properties", "mag")
            if not _num(mag):
                continue
            m = float(mag)
            c25 += 1
            if m >= 4.5:
                c45 += 1
            if m >= 6.0:
                c60 += 1
            if m > max_mag:
                max_mag = m
                max_place = str(_get(f, "properties", "place") or "")
        m45_pen = max(0.0, c45 - 12.0) * 1.4
        m60_pen = c60 * 14.0
        mag_pen = (max_mag - 5.5) * 16.0 if max_mag >= 6.0 else max(0.0, max_mag - 4.5) * 4.0
        seismic_score = php_round(clamp(100.0 - m45_pen - m60_pen - mag_pen, 0.0, 100.0), 1)
        seismic_factor = {"name": "Seismic Activity (24h Global)", "base_weight": 0.15, "status": "ok",
                          "score": seismic_score, "source": usgs_name, "source_url": usgs_url,
                          "metrics": {"count_m25_24h": c25, "count_m45_24h": c45, "count_m60_24h": c60,
                                      "max_magnitude": php_round(max_mag, 1), "max_event_place": max_place}}
    else:
        seismic_factor = {"name": "Seismic Activity (24h Global)", "base_weight": 0.15, "status": "unavailable",
                          "score": None, "source": usgs_name, "source_url": usgs_url, "metrics": []}

    # Surface and atmospheric hazards (NASA EONET v3, open events, 14 days)
    eo = _json(responses.get("nasa_eonet"))
    events = eo.get("events") if isinstance(eo, dict) and isinstance(eo.get("events"), list) else None
    eonet_name = "NASA Earth Observatory Natural Event Tracker (EONET)"
    eonet_url = "https://eonet.gsfc.nasa.gov/docs/v3"
    if events is not None:
        cats = {"wildfires": 0, "severeStorms": 0, "volcanoes": 0, "dustHaze": 0, "floods": 0, "seaLakeIce": 0, "other": 0}
        weights = {"wildfires": 1.2, "severeStorms": 2.5, "volcanoes": 1.5, "dustHaze": 2.0, "floods": 1.5,
                   "seaLakeIce": 0.3, "other": 0.5}
        weighted = 0.0
        for ev in events:
            ev_cats = ev.get("categories") if isinstance(ev, dict) else None
            cid = "other"
            if isinstance(ev_cats, list) and ev_cats and isinstance(ev_cats[0], dict) and "id" in ev_cats[0]:
                cid = str(ev_cats[0]["id"])
            if cid not in cats:
                cid = "other"
            cats[cid] += 1
            weighted += weights[cid]
        hazard_score = php_round(clamp(100.0 - max(0.0, weighted - 3.0) * 2.5, 0.0, 100.0), 1)
        hazards_factor = {"name": "Surface & Atmospheric Hazards (14d Open)", "base_weight": 0.10, "status": "ok",
                          "score": hazard_score, "source": eonet_name, "source_url": eonet_url,
                          "metrics": {"open_events_14d": len(events), "weighted_index": php_round(weighted, 1),
                                      "categories": cats}}
    else:
        hazards_factor = {"name": "Surface & Atmospheric Hazards (14d Open)", "base_weight": 0.10,
                          "status": "unavailable", "score": None, "source": eonet_name, "source_url": eonet_url,
                          "metrics": []}

    factors = {"temperature": temp_factor, "atmosphere": atmo_factor, "space": space_factor,
               "seismic": seismic_factor, "hazards": hazards_factor}
    active_weight = sum(f["base_weight"] for f in factors.values() if f["status"] == "ok" and f["score"] is not None)
    active_count = sum(1 for f in factors.values() if f["status"] == "ok" and f["score"] is not None)
    composite = None
    if active_weight > 0.0:
        acc = 0.0
        for f in factors.values():
            if f["status"] == "ok" and f["score"] is not None:
                eff = f["base_weight"] / active_weight
                f["effective_weight"] = php_round(eff, 4)
                acc += f["score"] * eff
            else:
                f["effective_weight"] = 0.0
        composite = php_round(clamp(acc, 0.0, 100.0), 1)
    else:
        for f in factors.values():
            f["effective_weight"] = 0.0

    return {
        "version": MODEL_VERSION,
        "index_name": "Aerostratospheric Planetary Stability Score",
        "status": ("live" if active_count == 5 else "degraded") if composite is not None else "unavailable",
        "stale": False,
        "score": composite,
        "band": band_for(composite),
        "active_factors": active_count,
        "total_factors": 5,
        "reweighted": 0 < active_count < 5,
        "updated_unix": now,
        "updated_utc": datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "factors": factors,
        "stations": station_rows,
        "disclaimer": DISCLAIMER,
    }


def _fmt_round(v: float) -> str:
    """PHP string concatenation of round($v, 1): 5.0 becomes '5'."""
    r = php_round(v, 1)
    return str(int(r)) if r == int(r) else repr(r)
