# Data dictionary

## data/scores.csv and data/scores.parquet

One row per reading, sorted by reading_unix. Key: reading_unix.

| Column | Type | Description |
|---|---|---|
| reading_unix | int | Reading time, Unix seconds (UTC) |
| reading_utc | string | Reading time, ISO 8601 UTC |
| collected_utc | string | When the collector stored the row |
| record_detail | string | full (current API reading) or history (from the API rolling history) |
| model_version | string | Score model version |
| status | string | live, degraded, or unavailable (full rows) |
| stale | bool | True if the API served an older cached reading (full rows) |
| score | float | Composite score, 0-100 |
| band_code, band_label, band_tier | string, string, int | Band, rating label, tier 1-5 |
| active_factors | int | Number of factors available |
| reweighted | bool | True if weights were renormalized |
| {factor}_score | float | Factor score for temperature, atmosphere, space, seismic, hazards (v1 column order) |
| {factor}_status | string | ok or unavailable (full rows) |
| {factor}_effective_weight | float | Weight actually used after reweighting (full rows) |
| temperature_stations_reporting | int | Reference points reporting |
| temperature_mean_abs_anomaly_c | float | Mean absolute temperature anomaly, C |
| temperature_mean_signed_anomaly_c | float | Mean signed temperature anomaly, C |
| temperature_extreme_stations_6c | int | Points with absolute anomaly of 6 C or more |
| atmosphere_mean_peak_wind_ms | float | Mean peak wind, m/s |
| atmosphere_gale_stations_14ms | int | Points with peak wind of 14 m/s or more |
| atmosphere_mean_pressure_dev_hpa | float | Mean absolute deviation of lowest pressure from 1013.25 hPa |
| atmosphere_deep_low_stations_990hpa | int | Points with lowest pressure below 990 hPa |
| atmosphere_heavy_precip_stations_25mm | int | Points with 24 h precipitation of 25 mm or more |
| space_kp_index | float | Planetary Kp index |
| space_kp_time_utc | string | Time of the Kp value |
| space_xray_class | string | GOES X-ray flare class, e.g. B6.6 |
| space_xray_flux_wm2 | float | GOES 0.1-0.8 nm X-ray flux, W/m^2 |
| space_r_scale, space_s_scale, space_g_scale | int | NOAA R, S, G scales |
| seismic_count_m25_24h, seismic_count_m45_24h, seismic_count_m60_24h | int | Earthquakes in the past day at or above M2.5, M4.5, M6.0 |
| seismic_max_magnitude | float | Largest magnitude in the past day |
| seismic_max_event_place | string | USGS place description of the largest event |
| hazards_open_events_14d | int | Open EONET events in the last 14 days |
| hazards_weighted_index | float | Category-weighted event index |
| hazards_cat_* | int | Open events per category |

Columns added for model v2, appended after the v1 columns:

| Column | Type | Description |
|---|---|---|
| raw_score | float | Composite before EMA spike smoothing (v2) |
| smoothed | bool | True if EMA smoothing was applied (full rows, v2) |
| confidence_score | int | Data-confidence score, 0-100 (v2) |
| confidence_level | string | High, Moderate, Low, or Unavailable (full rows, v2) |
| marine_score, marine_status, marine_effective_weight | float, string, float | Marine factor score, status, and weight used |
| marine_global_points | int | Ocean grid points in the global sea-state sample (v2.1) |
| marine_global_valid_time_utc | string | Valid time of the global wave model sample (v2.1) |
| marine_global_median_wave_m, marine_global_p90_wave_m | float | Area-weighted median and 90th percentile significant wave height, m (v2.1) |
| marine_global_share_waves_6m, marine_global_share_waves_8m | float | Area-weighted share of ocean points with waves of 6 m or more, and 8 m or more (v2.1) |
| marine_global_score | float | Global sea-state component score (v2.1) |
| marine_buoy_score | float | UOGW/NDBC buoy component score (v2.1) |
| marine_blend | string | How the marine components were combined (v2.1) |
| marine_buoys_reporting, marine_buoys_total | int | UOGW/NDBC buoys reporting, and in the set |
| marine_median_wave_height_m, marine_max_wave_height_m | float | Median and maximum buoy wave height, m |
| marine_mean_marine_wind_ms | float | Mean buoy wind speed, m/s |
| marine_high_wave_buoys_4m, marine_rough_wave_buoys_6m | int | Buoys with waves of 4 m or more, and 6 m or more |
| marine_low_pressure_buoys_995hpa | int | Buoys with pressure below 995 hPa |
| marine_via_direct_fallback | int | Buoys read directly from NOAA NDBC because the UOGW observation was stale |

For history rows, marine_score, raw_score, and confidence_score are filled when the API history provides them; metric columns are filled only for full rows. Columns added later are empty for earlier readings.

## data/stations.csv and data/stations.parquet

One row per reference point per full reading. Key: reading_unix + station_id.

| Column | Description |
|---|---|
| reading_unix, reading_utc | Reading time |
| station_id, name, region | Reference point |
| lat, lon | Coordinates, decimal degrees |
| status | ok or unavailable |
| normal_c | Interpolated 1991-2020 normal temperature, C |
| current_c | Current temperature, C |
| mean_24h_c | Mean temperature over the next 24 h, C |
| anomaly_c | mean_24h_c minus normal_c, C |
| wind_peak_ms | Peak wind over 24 h, m/s |
| pressure_hpa | Current sea-level pressure, hPa |
| pressure_min_24h_hpa | Lowest sea-level pressure over 24 h, hPa |
| precip_24h_mm | Total precipitation over 24 h, mm |
