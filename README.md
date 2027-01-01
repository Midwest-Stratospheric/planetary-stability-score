# Aerostratospheric Planetary Stability Score

The Planetary Stability Score is Aerostratospheric's own 0-100 index of how calm or disturbed Earth's atmosphere, space environment, and seismic activity are right now. It is computed live from public scientific feeds and shown with a color-coded rating.

- Live score and methodology: https://www.aerostratospheric.com/planetary-stability.html
- Public JSON API: https://www.aerostratospheric.com/planetary-stability-api.php
- Hugging Face dataset: https://huggingface.co/datasets/aerostratospheric/planetary-stability-score

## What the score combines

| Factor | Weight | Source |
|---|---|---|
| Global temperature anomalies | 30% | MET Norway Locationforecast 2.0, compared with 1991-2020 normals at 16 reference points |
| Atmospheric dynamics (wind, pressure, precipitation) | 25% | MET Norway Locationforecast 2.0 |
| Geomagnetic and space weather | 20% | NOAA Space Weather Prediction Center (planetary Kp, R/S/G scales, GOES X-ray flux) |
| Seismic activity, past 24 hours | 15% | USGS earthquake feed (M2.5+) |
| Surface and atmospheric hazards, open events over 14 days | 10% | NASA EONET |

The table above is model 1.0.0. From model 2.0.0 the score has six factors: temperature 26%, atmosphere 22%, space weather 18%, marine 12%, seismic 13%, and hazards 9%. In model 2.1.0 the marine factor combines a global WaveWatch III sea-state sample (PacIOOS / University of Hawaii) with UOGW's 6 NOAA NDBC buoys. See [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

| Band | Score | Rating | Color |
|---|---|---|---|
| BAND 1 | 85-100 | Calm | Green #34d399 |
| BAND 2 | 70-84.9 | Steady | Sky blue #38bdf8 |
| BAND 3 | 55-69.9 | Active | Amber #fbbf24 |
| BAND 4 | 35-54.9 | Elevated | Orange #fb923c |
| BAND 5 | 0-34.9 | Disturbed | Rose #fb7185 |

Full formulas are in [docs/METHODOLOGY.md](docs/METHODOLOGY.md). Column definitions are in [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md).

## Model versions

| Version | Factors and weights | Notes |
|---|---|---|
| 1.0.0 | Temperature 30%, atmosphere 25%, space weather 20%, seismic 15%, hazards 10% | Five factors |
| 2.0.0 | Temperature 26%, atmosphere 22%, space weather 18%, marine 12%, seismic 13%, hazards 9% | Adds the marine factor from UOGW's 6 NOAA NDBC buoys; adds trimmed means, an outlier guard, spike smoothing, and a data-confidence score |
| 2.1.0 | Same six factors and weights as 2.0.0 | Marine factor broadened to a global sea-state sample and recalibrated |

Each stored row carries its model_version, so readings from different versions can be told apart. Scores from different versions are not strictly comparable, because the factor set and weights changed.

## Repository layout

| Path | Contents |
|---|---|
| src/planetary_stability/scoring.py | Reference implementation of the scoring model (Python port of the live service, standard library only) |
| src/planetary_stability/collect.py | Collector that appends real readings from the public API to CSV and Parquet, without duplicates |
| data/scores.csv, data/scores.parquet | One row per reading: model version, score, band, factor scores, confidence, and factor metrics |
| data/stations.csv, data/stations.parquet | The 16 reference points for each full reading |
| data/last_collection.json | Summary of the latest collector run |
| huggingface/README.md | Dataset card published to Hugging Face |
| .github/workflows/collect.yml | Hourly workflow: collect and commit new readings |
| tests/compare_fixture.py | Checks the Python port against the live service on identical inputs |

## Collecting data

    pip install -r requirements.txt
    python src/planetary_stability/collect.py

The collector reads the public API once per run. It stores the current reading with full detail and any earlier readings from the API's rolling history (about 3.75 days, one point about every 15 minutes) that are not stored yet. Readings are keyed by their timestamp, so running it twice never duplicates a row. If the API is unreachable or reports no score, nothing is added. Readings are never fabricated.

Rows marked record_detail = history came from the API history and carry the score, band, and factor scores only. Rows marked full also carry factor metrics and status. If the full detail for a history row arrives later, the row is upgraded in place.

## Recomputing the score

    PYTHONPATH=src python -c "from planetary_stability.scoring import fetch_upstreams, compute_score; import time, json; print(json.dumps(compute_score(fetch_upstreams(), int(time.time()))['score']))"

## Automation

The workflow runs hourly at :23 UTC and can be started by hand. It collects and commits new readings to this repository. Publishing to Hugging Face is handled by a separate sync workflow in the Aerostratospheric weather data repository (Unified-Open-Global-Weather), which copies the data files and dataset card from here to the dataset. This repository holds no Hugging Face token.

## License and attribution

- Code: MIT License ([LICENSE](LICENSE)), copyright Aerostratospheric.
- Data: Creative Commons Attribution 4.0 International ([LICENSE-DATA](LICENSE-DATA)), copyright Aerostratospheric.

Please credit Aerostratospheric and the upstream sources:

- Weather data by MET Norway, licensed under CC BY 4.0. Values derived from MET Norway Locationforecast 2.0 were modified by Aerostratospheric (aggregated, compared with normals, and scored).
- NOAA Space Weather Prediction Center.
- U.S. Geological Survey Earthquake Hazards Program.
- NASA Earth Observatory Natural Event Tracker (EONET).
- NOAA National Data Buoy Center (marine buoys).
- WaveWatch III global wave model output served by PacIOOS, University of Hawaii (global sea state).
- Aerostratospheric Unified Open Global Weather (UOGW): https://github.com/Midwest-Stratospheric/Unified-Open-Global-Weather

The score is an independent informational index computed by Aerostratospheric. It is not an official government warning, flight advisory, or safety forecast. Naming these data sources does not imply any endorsement or affiliation.


## Related Aerostratospheric pages

- [Planetary stability](https://www.aerostratospheric.com/planetary-stability.html)
- [Research](https://www.aerostratospheric.com/research.html)
- [Open science hub](https://www.aerostratospheric.com/open-science-hub.html)
