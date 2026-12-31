---
license: cc-by-4.0
pretty_name: Aerostratospheric Planetary Stability Score
language:
  - en
tags:
  - weather
  - climate
  - space-weather
  - seismology
  - natural-hazards
  - time-series
  - atmospheric-science
  - tabular
size_categories:
  - n<1K
configs:
  - config_name: scores
    default: true
    data_files:
      - split: train
        path: data/scores.parquet
  - config_name: stations
    data_files:
      - split: train
        path: data/stations.parquet
---

# Aerostratospheric Planetary Stability Score

Time series of the **Aerostratospheric Planetary Stability Score**, Aerostratospheric's own 0-100 index of how calm or disturbed Earth's atmosphere, space environment, and seismic activity are. Higher means calmer. Each reading also carries a color-coded band and rating.

- Live score: https://www.aerostratospheric.com/planetary-stability.html
- Public API: https://www.aerostratospheric.com/planetary-stability-api.php
- Code, collector, and methodology: https://github.com/Midwest-Stratospheric/planetary-stability-score

## Dataset summary

| Config | File | Contents |
|---|---|---|
| scores | data/scores.parquet (and data/scores.csv) | One row per reading: model version, composite score, band, rating, factor scores (five in model 1.0.0, six from model 2.0.0), confidence, and factor metrics |
| stations | data/stations.parquet (and data/stations.csv) | The 16 global reference points for each full reading: temperature, anomaly from the 1991-2020 normal, wind, pressure, precipitation |

New readings are appended hourly by a GitHub Actions workflow that reads the public API. The API refreshes about every 15 minutes and keeps a rolling history, so the collector also stores history readings it has not stored before. Rows are keyed by reading timestamp and never duplicated.

record_detail is "full" for readings captured directly from the API (with factor metrics) and "history" for readings taken from the API's rolling history (score, band, and factor scores only).

## Model

| Factor | Weight | Source |
|---|---|---|
| Global temperature anomalies | 30% | MET Norway Locationforecast 2.0 vs. 1991-2020 normals, 16 reference points |
| Atmospheric dynamics (wind, pressure, precipitation) | 25% | MET Norway Locationforecast 2.0 |
| Geomagnetic and space weather | 20% | NOAA Space Weather Prediction Center |
| Seismic activity, past 24 hours | 15% | U.S. Geological Survey |
| Surface and atmospheric hazards, open events over 14 days | 10% | NASA EONET |

The table above is model 1.0.0. Model 2.0.0 added a marine factor and changed the weights to temperature 26%, atmosphere 22%, space weather 18%, marine 12%, seismic 13%, and hazards 9%. Model 2.1.0 keeps those weights and broadens the marine factor to a global WaveWatch III sea-state sample (PacIOOS / University of Hawaii), blended 75/25 with UOGW's 6 NOAA NDBC buoys, with thresholds above ordinary seasonal seas. The model_version column identifies the version of each reading.

| Band | Score | Rating | Color |
|---|---|---|---|
| BAND 1 | 85-100 | Calm | #34d399 |
| BAND 2 | 70-84.9 | Steady | #38bdf8 |
| BAND 3 | 55-69.9 | Active | #fbbf24 |
| BAND 4 | 35-54.9 | Elevated | #fb923c |
| BAND 5 | 0-34.9 | Disturbed | #fb7185 |

If a feed is unavailable, it is marked unavailable and the other weights are reweighted. Readings are never fabricated.

## Uses

Research, education, dashboards, and tracking how the index changes over time. Not for safety decisions.

## Limitations

- The temperature and atmosphere factors use forecast-model values at 16 reference points, not a full global grid.
- Readings from different model versions are not strictly comparable; filter or group by model_version.
- The series starts on December 30, 2026, when the score went live.
- The score is an independent informational index computed by Aerostratospheric. It is not an official government warning, flight advisory, or safety forecast.

## License and attribution

Data: Creative Commons Attribution 4.0 International (CC BY 4.0). Code: MIT.

Please credit Aerostratospheric and the upstream sources:

- Weather data by MET Norway, licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Values derived from MET Norway Locationforecast 2.0 were modified by Aerostratospheric (aggregated, compared with normals, and scored).
- NOAA Space Weather Prediction Center (https://www.swpc.noaa.gov/).
- U.S. Geological Survey Earthquake Hazards Program (https://earthquake.usgs.gov/).
- NASA Earth Observatory Natural Event Tracker (EONET) (https://eonet.gsfc.nasa.gov/).
- NOAA National Data Buoy Center (https://www.ndbc.noaa.gov/).
- WaveWatch III global wave model output served by PacIOOS, University of Hawaii.

Naming these data sources does not imply any endorsement by or affiliation with MET Norway, NOAA, USGS, or NASA.

## Citation

    Aerostratospheric (2026). Aerostratospheric Planetary Stability Score [Data set].
    https://huggingface.co/datasets/aerostratospheric/planetary-stability-score
