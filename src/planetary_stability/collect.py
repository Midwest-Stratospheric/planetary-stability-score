#!/usr/bin/env python3
"""Append real Planetary Stability Score readings from the public API to CSV/Parquet.

Source: https://www.aerostratospheric.com/planetary-stability-api.php (public, read-only).

Each run:
  1. Reads the public API once.
  2. Adds the current reading (full detail: factor metrics and the 16 reference
     points) and any readings in the API's rolling history that are not stored yet.
  3. Skips readings already stored (keyed by the reading timestamp), and upgrades
     a history-only row if the full detail for that timestamp arrives later.
  4. Rewrites data/scores.csv, data/stations.csv and, when pyarrow is installed,
     data/scores.parquet and data/stations.parquet.

Nothing is invented: if the API is unreachable or reports no score, no row is added.
Only derived values published by the API are stored; no raw upstream payloads.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

API_URL = "https://www.aerostratospheric.com/planetary-stability-api.php"
USER_AGENT = "AerostratosphericPlanetaryStabilityCollector/2.1 (+https://www.aerostratospheric.com/planetary-stability.html)"
FACTORS = ["temperature", "atmosphere", "space", "seismic", "hazards"]
# Added with model v2. Columns for these are appended after the v1 columns so the
# original column order stays unchanged.
V2_FACTORS = ["marine"]
HAZARD_CATS = ["wildfires", "severeStorms", "volcanoes", "dustHaze", "floods", "seaLakeIce", "other"]

SCORE_COLUMNS: list[tuple[str, str]] = [
    ("reading_unix", "int64"), ("reading_utc", "string"), ("collected_utc", "string"),
    ("record_detail", "string"), ("model_version", "string"), ("status", "string"), ("stale", "bool"),
    ("score", "float64"), ("band_code", "string"), ("band_label", "string"), ("band_tier", "int64"),
    ("active_factors", "int64"), ("reweighted", "bool"),
]
for _f in FACTORS:
    SCORE_COLUMNS += [(f"{_f}_score", "float64"), (f"{_f}_status", "string"), (f"{_f}_effective_weight", "float64")]
SCORE_COLUMNS += [
    ("temperature_stations_reporting", "int64"), ("temperature_mean_abs_anomaly_c", "float64"),
    ("temperature_mean_signed_anomaly_c", "float64"), ("temperature_extreme_stations_6c", "int64"),
    ("atmosphere_mean_peak_wind_ms", "float64"), ("atmosphere_gale_stations_14ms", "int64"),
    ("atmosphere_mean_pressure_dev_hpa", "float64"), ("atmosphere_deep_low_stations_990hpa", "int64"),
    ("atmosphere_heavy_precip_stations_25mm", "int64"),
    ("space_kp_index", "float64"), ("space_kp_time_utc", "string"), ("space_xray_class", "string"),
    ("space_xray_flux_wm2", "float64"), ("space_r_scale", "int64"), ("space_s_scale", "int64"), ("space_g_scale", "int64"),
    ("seismic_count_m25_24h", "int64"), ("seismic_count_m45_24h", "int64"), ("seismic_count_m60_24h", "int64"),
    ("seismic_max_magnitude", "float64"), ("seismic_max_event_place", "string"),
    ("hazards_open_events_14d", "int64"), ("hazards_weighted_index", "float64"),
] + [(f"hazards_cat_{c}", "int64") for c in HAZARD_CATS]
# v2 / v2.1 columns, appended at the end.
SCORE_COLUMNS += [("raw_score", "float64"), ("smoothed", "bool"), ("confidence_score", "int64"), ("confidence_level", "string")]
for _f in V2_FACTORS:
    SCORE_COLUMNS += [(f"{_f}_score", "float64"), (f"{_f}_status", "string"), (f"{_f}_effective_weight", "float64")]
SCORE_COLUMNS += [
    ("marine_global_points", "int64"), ("marine_global_valid_time_utc", "string"),
    ("marine_global_median_wave_m", "float64"), ("marine_global_p90_wave_m", "float64"),
    ("marine_global_share_waves_6m", "float64"), ("marine_global_share_waves_8m", "float64"),
    ("marine_global_score", "float64"), ("marine_buoy_score", "float64"), ("marine_blend", "string"),
    ("marine_buoys_reporting", "int64"), ("marine_buoys_total", "int64"),
    ("marine_median_wave_height_m", "float64"), ("marine_max_wave_height_m", "float64"),
    ("marine_mean_marine_wind_ms", "float64"), ("marine_high_wave_buoys_4m", "int64"),
    ("marine_rough_wave_buoys_6m", "int64"), ("marine_low_pressure_buoys_995hpa", "int64"),
    ("marine_via_direct_fallback", "int64"),
]

STATION_COLUMNS: list[tuple[str, str]] = [
    ("reading_unix", "int64"), ("reading_utc", "string"), ("station_id", "string"), ("name", "string"),
    ("region", "string"), ("lat", "float64"), ("lon", "float64"), ("status", "string"),
    ("normal_c", "float64"), ("current_c", "float64"), ("mean_24h_c", "float64"), ("anomaly_c", "float64"),
    ("wind_peak_ms", "float64"), ("pressure_hpa", "float64"), ("pressure_min_24h_hpa", "float64"),
    ("precip_24h_mm", "float64"),
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_api(url: str, fixture: str | None = None, attempts: int = 3) -> dict[str, Any]:
    if fixture:
        return json.loads(Path(fixture).read_text())
    last: Exception | None = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"HTTP {resp.status}")
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # retry transient failures
            last = exc
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"API unreachable after {attempts} attempts: {last}")


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def full_row(api: dict[str, Any], collected: str) -> dict[str, Any] | None:
    if not _is_num(api.get("score")) or not _is_num(api.get("updated_unix")):
        return None
    band = api.get("band") or {}
    row: dict[str, Any] = {
        "reading_unix": int(api["updated_unix"]),
        "reading_utc": api.get("updated_utc"),
        "collected_utc": collected,
        "record_detail": "full",
        "model_version": api.get("version"),
        "status": api.get("status"),
        "stale": bool(api.get("stale")),
        "score": api.get("score"),
        "band_code": band.get("code"),
        "band_label": band.get("label"),
        "band_tier": band.get("tier"),
        "active_factors": api.get("active_factors"),
        "reweighted": bool(api.get("reweighted")),
    }
    factors = api.get("factors") or {}
    for f in FACTORS:
        fd = factors.get(f) or {}
        row[f"{f}_score"] = fd.get("score")
        row[f"{f}_status"] = fd.get("status")
        row[f"{f}_effective_weight"] = fd.get("effective_weight")
    tm = (factors.get("temperature") or {}).get("metrics") or {}
    row["temperature_stations_reporting"] = tm.get("stations_reporting")
    row["temperature_mean_abs_anomaly_c"] = tm.get("mean_abs_anomaly_c")
    row["temperature_mean_signed_anomaly_c"] = tm.get("mean_signed_anomaly_c")
    row["temperature_extreme_stations_6c"] = tm.get("extreme_stations_6c")
    am = (factors.get("atmosphere") or {}).get("metrics") or {}
    for k in ["mean_peak_wind_ms", "gale_stations_14ms", "mean_pressure_dev_hpa",
              "deep_low_stations_990hpa", "heavy_precip_stations_25mm"]:
        row[f"atmosphere_{k}"] = am.get(k)
    sm = (factors.get("space") or {}).get("metrics") or {}
    for k in ["kp_index", "kp_time_utc", "xray_class", "xray_flux_wm2", "r_scale", "s_scale", "g_scale"]:
        row[f"space_{k}"] = sm.get(k)
    qm = (factors.get("seismic") or {}).get("metrics") or {}
    for k in ["count_m25_24h", "count_m45_24h", "count_m60_24h", "max_magnitude", "max_event_place"]:
        row[f"seismic_{k}"] = qm.get(k)
    hm = (factors.get("hazards") or {}).get("metrics") or {}
    row["hazards_open_events_14d"] = hm.get("open_events_14d")
    row["hazards_weighted_index"] = hm.get("weighted_index")
    cats = hm.get("categories") or {}
    for c in HAZARD_CATS:
        row[f"hazards_cat_{c}"] = cats.get(c)
    row["raw_score"] = api.get("raw_score")
    row["smoothed"] = api.get("smoothed") if isinstance(api.get("smoothed"), bool) else None
    conf = api.get("confidence") if isinstance(api.get("confidence"), dict) else {}
    row["confidence_score"] = conf.get("score")
    row["confidence_level"] = conf.get("level")
    for f in V2_FACTORS:
        fd = factors.get(f) or {}
        row[f"{f}_score"] = fd.get("score")
        row[f"{f}_status"] = fd.get("status")
        row[f"{f}_effective_weight"] = fd.get("effective_weight")
    mm = (factors.get("marine") or {}).get("metrics") or {}
    for k in ["global_points", "global_valid_time_utc", "global_median_wave_m", "global_p90_wave_m",
              "global_share_waves_6m", "global_share_waves_8m", "global_score", "buoy_score", "blend",
              "buoys_reporting", "buoys_total", "median_wave_height_m", "max_wave_height_m",
              "mean_marine_wind_ms", "high_wave_buoys_4m", "rough_wave_buoys_6m",
              "low_pressure_buoys_995hpa", "via_direct_fallback"]:
        row[f"marine_{k}"] = mm.get(k)
    if api.get("model_version"):
        row["model_version"] = api.get("model_version")
    return row


def history_row(h: dict[str, Any], collected: str, version: str | None) -> dict[str, Any] | None:
    if not _is_num(h.get("score")) or not _is_num(h.get("ts")):
        return None
    row: dict[str, Any] = {
        "reading_unix": int(h["ts"]),
        "reading_utc": h.get("iso"),
        "collected_utc": collected,
        "record_detail": "history",
        "model_version": history_version(h, version),
        "score": h.get("score"),
        "band_code": h.get("band_code"),
        "band_label": h.get("band"),
    }
    for f in FACTORS + V2_FACTORS:
        row[f"{f}_score"] = (h.get("factors") or {}).get(f)
    row["raw_score"] = h.get("raw_score")
    row["confidence_score"] = h.get("confidence")
    return row


def history_version(h: dict[str, Any], current_version: str | None) -> str | None:
    """Model version of a history reading.

    v2 history entries carry model_version. Older v1 entries do not, and they have
    no marine factor, so they are recorded as 1.0.0 rather than the current version.
    """
    if h.get("model_version"):
        return str(h["model_version"])
    if "marine" not in (h.get("factors") or {}):
        return "1.0.0"
    return current_version


def station_rows(api: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for s in api.get("stations") or []:
        if not isinstance(s, dict) or not s.get("id"):
            continue
        row = {"reading_unix": int(api["updated_unix"]), "reading_utc": api.get("updated_utc"),
               "station_id": s.get("id")}
        for k in ["name", "region", "lat", "lon", "status", "normal_c", "current_c", "mean_24h_c", "anomaly_c",
                  "wind_peak_ms", "pressure_hpa", "pressure_min_24h_hpa", "precip_24h_mm"]:
            row[k] = s.get(k)
        out.append(row)
    return out


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _fmt(value: Any, kind: str) -> str:
    if value is None or value == "":
        return ""
    if kind == "bool":
        if isinstance(value, str):
            return "true" if value.lower() == "true" else "false"
        return "true" if value else "false"
    if kind == "int64":
        return str(int(float(value)))
    if kind == "float64":
        f = float(value)
        return repr(f) if f != int(f) or abs(f) >= 1e15 else str(int(f)) if abs(f) < 1e15 else repr(f)
    return str(value)


def write_csv(path: Path, columns: list[tuple[str, str]], rows: list[dict[str, Any]]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow([c for c, _ in columns])
        for r in rows:
            w.writerow([_fmt(r.get(c), k) for c, k in columns])
    os.replace(tmp, path)


def write_parquet(path: Path, columns: list[tuple[str, str]], rows: list[dict[str, Any]]) -> bool:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        return False
    arrays = []
    for c, kind in columns:
        vals = []
        for r in rows:
            v = r.get(c)
            if v is None or v == "":
                vals.append(None)
            elif kind == "int64":
                vals.append(int(float(v)))
            elif kind == "float64":
                vals.append(float(v))
            elif kind == "bool":
                vals.append(v if isinstance(v, bool) else str(v).lower() == "true")
            else:
                vals.append(str(v))
        arrays.append(pa.array(vals, type={"int64": pa.int64(), "float64": pa.float64(), "bool": pa.bool_(), "string": pa.string()}[kind]))
    table = pa.Table.from_arrays(arrays, names=[c for c, _ in columns])
    tmp = path.with_suffix(path.suffix + ".tmp")
    pq.write_table(table, tmp, compression="zstd")
    os.replace(tmp, path)
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=str(Path(__file__).resolve().parents[2] / "data"))
    ap.add_argument("--api-url", default=API_URL)
    ap.add_argument("--fixture", help="read a saved API response instead of the network (testing)")
    ap.add_argument("--no-history", action="store_true", help="only store the current reading")
    args = ap.parse_args(argv)

    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    collected = utc_now_iso()

    try:
        api = fetch_api(args.api_url, args.fixture)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if not isinstance(api, dict) or "score" not in api:
        print("ERROR: unexpected API response", file=sys.stderr)
        return 2

    scores_path = data_dir / "scores.csv"
    stations_path = data_dir / "stations.csv"
    scores: dict[int, dict[str, Any]] = {int(r["reading_unix"]): dict(r) for r in read_csv(scores_path)}
    stations: dict[tuple[int, str], dict[str, Any]] = {
        (int(r["reading_unix"]), r["station_id"]): dict(r) for r in read_csv(stations_path)
    }
    before = len(scores)

    added = upgraded = skipped = 0
    if not args.no_history:
        for h in api.get("history") or []:
            if not isinstance(h, dict):
                continue
            row = history_row(h, collected, api.get("version"))
            if row is None:
                continue
            if row["reading_unix"] in scores:
                skipped += 1
                continue
            scores[row["reading_unix"]] = row
            added += 1

    cur = full_row(api, collected)
    if cur is None:
        print(f"No current score (status={api.get('status')!r}); nothing added for the current reading.")
    else:
        key = cur["reading_unix"]
        existing = scores.get(key)
        if existing is None:
            scores[key] = cur
            added += 1
        elif existing.get("record_detail") != "full":
            scores[key] = cur
            upgraded += 1
        elif existing.get("model_version") != cur.get("model_version") and cur.get("model_version"):
            # Same timestamp stored under an older model label: replace with the API detail.
            scores[key] = cur
            upgraded += 1
        else:
            skipped += 1
        if not cur["stale"]:
            for s in station_rows(api):
                stations.setdefault((s["reading_unix"], s["station_id"]), s)

    score_rows = [scores[k] for k in sorted(scores)]
    station_list = [stations[k] for k in sorted(stations)]
    write_csv(scores_path, SCORE_COLUMNS, score_rows)
    write_csv(stations_path, STATION_COLUMNS, station_list)
    pq_ok = write_parquet(data_dir / "scores.parquet", SCORE_COLUMNS, score_rows)
    write_parquet(data_dir / "stations.parquet", STATION_COLUMNS, station_list)

    latest = score_rows[-1] if score_rows else {}
    summary = {
        "collected_utc": collected,
        "api_reading_utc": api.get("updated_utc"),
        "api_status": api.get("status"),
        "api_stale": bool(api.get("stale")),
        "rows_before": before,
        "rows_added": added,
        "rows_upgraded": upgraded,
        "duplicates_skipped": skipped,
        "rows_total": len(score_rows),
        "station_rows_total": len(station_list),
        "latest_score": float(latest["score"]) if latest.get("score") not in (None, "") else None,
        "latest_band": latest.get("band_label"),
        "latest_model_version": latest.get("model_version") or None,
        "parquet_written": pq_ok,
    }
    (data_dir / "last_collection.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
