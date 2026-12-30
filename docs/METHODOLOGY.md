# Planetary Stability Score methodology

The live service currently runs model version 2.1.0. The sections below first describe model 1.0.0, which the stored history starts with, and then the changes in versions 2.0.0 and 2.1.0.

The Aerostratospheric Planetary Stability Score is a transparent 0-100 index. Higher means calmer conditions across the monitored systems. It is computed by Aerostratospheric from public scientific feeds. Missing feeds are marked unavailable and the remaining weights are reweighted proportionally. Readings are never fabricated.

The reference implementation is [src/planetary_stability/scoring.py](../src/planetary_stability/scoring.py). On identical upstream inputs and the same timestamp it reproduces the live service output exactly (checked with tests/compare_fixture.py).

## Reference points

Sixteen geographically balanced points are used for the temperature and atmosphere factors: New York, Phoenix, Anchorage, Honolulu, Sao Paulo, Buenos Aires, London, Reykjavik, Helsinki, Cairo, Nairobi, Cape Town, Mumbai, Singapore, Tokyo, and Sydney. Each has 1991-2020 monthly mean temperatures. The normal for the current UTC date is linearly interpolated between monthly normals, treating each monthly normal as the value at mid-month.

For each point, the next 24 hourly steps of the MET Norway Locationforecast are used:
- mean 24 h temperature, compared with the interpolated normal to give the anomaly
- peak wind speed
- lowest sea-level pressure
- total precipitation

At least 4 reporting points are needed for these two factors to be scored.

## 1. Global temperature anomalies (30%)

    score = 100 - max(0, mean_abs_anomaly - 1.0) * 14 - (share of points with |anomaly| >= 6 C) * 25

## 2. Atmospheric dynamics (25%)

    wind_pen   = max(0, mean_peak_wind - 6 m/s) * 4.5 + (share of points with peak wind >= 14 m/s) * 35
    press_pen  = max(0, mean |min pressure - 1013.25 hPa| - 6) * 2.5 + (share of points with min pressure < 990 hPa) * 30
    precip_pen = (share of points with 24 h precipitation >= 25 mm) * 25
    score = 100 - wind_pen - press_pen - precip_pen

## 3. Geomagnetic and space weather (20%)

Uses the latest planetary Kp index, the current NOAA R, S, and G scales, and the latest GOES 0.1-0.8 nm X-ray flux.

    kp_pen    = min(95, (Kp / 9) ^ 1.55 * 98)
    flare_pen = 0 (A class), 1 (B), 3 + (C/10)*7 (C), 15 + (M/10)*15 (M), min(50, 35 + X*3) (X)
    scale_pen = max(0, max(R, S, G) - 1) * 5
    score = 100 - kp_pen - flare_pen - scale_pen

This factor is unavailable if Kp cannot be read.

## 4. Seismic activity, past 24 hours (15%)

From the USGS past-day M2.5+ feed:

    score = 100 - max(0, count(M >= 4.5) - 12) * 1.4 - count(M >= 6.0) * 14 - magnitude_pen
    magnitude_pen = (max_mag - 5.5) * 16  if max_mag >= 6.0, else max(0, max_mag - 4.5) * 4

## 5. Surface and atmospheric hazards, open events over 14 days (10%)

From NASA EONET open events. Each event is weighted by its first category: severe storms 2.5, dust and haze 2.0, volcanoes 1.5, floods 1.5, wildfires 1.2, other 0.5, sea and lake ice 0.3.

    score = 100 - max(0, weighted_sum - 3.0) * 2.5

## Composite score

Every factor score is clamped to 0-100 and rounded to one decimal. The composite is the weighted mean of the available factors, with weights renormalized over the available factors, then clamped and rounded to one decimal.

| Status | Meaning |
|---|---|
| live | all 5 factors available |
| degraded | some factors unavailable, weights reweighted |
| unavailable | no factor available, no score |

## Bands and colors

| Band | Score | Rating | Color | Shape |
|---|---|---|---|---|
| BAND 1 | 85 and above | Calm | #34d399 | circle |
| BAND 2 | 70 to 84.9 | Steady | #38bdf8 | diamond |
| BAND 3 | 55 to 69.9 | Active | #fbbf24 | triangle |
| BAND 4 | 35 to 54.9 | Elevated | #fb923c | hexagon |
| BAND 5 | below 35 | Disturbed | #fb7185 | octagon |

## Update cadence

The live service refreshes about every 15 minutes and keeps a rolling history of about 3.75 days. The collector in this repository reads the public API hourly and stores every reading it has not stored before.

## Limits

- The temperature and atmosphere factors use forecast-model values for 16 points, not a full global grid.
- The score is informational. It is not an official warning, advisory, or forecast.

## Model 2.0.0

Model 2.0.0 keeps the five earlier factors, reweights them, and adds a marine factor:

| Factor | Weight |
|---|---|
| Global temperature anomalies | 26% |
| Atmospheric dynamics | 22% |
| Geomagnetic and space weather | 18% |
| Marine | 12% |
| Seismic activity, past 24 hours | 13% |
| Surface and atmospheric hazards | 9% |

Changes:
- Temperature and atmosphere use a 10% trimmed mean across the 16 reference points, with a physical-bounds filter and a median-absolute-deviation outlier guard.
- Space weather uses NOAA SWPC, with the UOGW space-weather snapshot as a standby if SWPC cannot be read and the snapshot is less than 6 hours old.
- Seismic uses the USGS past-day M2.5+ feed, with the M4.5+ feed as a fallback.
- The marine factor used UOGW's 6 NOAA NDBC buoys (46026, 44025, 46013, 46042, 41008, 46029), falling back to direct NOAA NDBC realtime files when the UOGW observations were more than 6 hours old.
- A gentle EMA smoothing (70% current raw score + 30% previous score, when the previous v2 reading is 60 minutes old or less) reduces single-reading jumps. Both raw_score and score are published.
- A data-confidence score from 0 to 100 reflects how many factors, reference points, and buoys reported, with small deductions for outliers and fallbacks.
- UOGW feeds older than 6 hours are excluded, and UOGW layers under non-commercial terms are not used.

## Model 2.1.0: global marine factor

Model 2.0.0's marine factor rested on 6 buoys off the US coast, mostly in the northeast Pacific, and ordinary rough coastal seas could pull it down sharply. Model 2.1.0 broadens it to a global sample and keeps the UOGW buoys in the mix.

Global component (75%):
- Source: WaveWatch III global significant wave height, served by PacIOOS (University of Hawaii). The dataset license allows free use and redistribution. MET Norway Oceanforecast was considered, but it only covers northern and western Europe.
- Sample: a 5-degree grid from 70 S to 70 N, about 1,400 ocean points, covering the Southern Ocean, the southern mid-latitudes, the tropics, and the northern oceans. Statistics are weighted by the cosine of latitude so high latitudes are not over-represented.
- Thresholds are set above ordinary sea states seen across the seasons (area-weighted median about 2.1-2.5 m, 90th percentile about 3.9-5.0 m, share of ocean at 8 m or more about 0.2-1.6%):

    global = 100 - max(0, median - 3.0 m) * 20 - max(0, p90 - 5.5 m) * 8 - max(0, share(waves >= 8 m) - 0.03) * 400

Buoy component (25%):
- UOGW's 6 NOAA NDBC buoys, with direct NOAA NDBC realtime files when the UOGW observation is older than 6 hours.
- Thresholds follow the buoys' own seasonal range (December median of the buoy-median wave about 2.4 m, 90th percentile about 3.9 m):

    buoys = 100 - max(0, median buoy wave - 4.0 m) * 10 - (share of buoys with waves >= 6 m) * 25 - max(0, mean buoy wind - 15 m/s) * 2 - (buoys below 995 hPa) * 2

Marine score = 0.75 * global + 0.25 * buoys. If one component is unavailable, the other is used alone. If both are unavailable, the marine factor is unavailable and the other weights are reweighted.

The weights of the six factors are unchanged from 2.0.0.
