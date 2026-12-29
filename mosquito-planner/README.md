# Marsh mosquito planner (Vero Beach, FL)

Salt-marsh mosquitoes hatch when dry marsh floods. This tells a crew which blocks have standing water with larvae, how grown they should be, and in what order to drive. It also writes drone survey flights.

**How it works.** For each 3 m square of marsh (218 ha, 203 blocks) it works out the lagoon level needed to reach it over the lowest bank or dike (USGS lidar), how much rain it holds, and how fast that drains (USDA soils). Each day it applies measured lagoon level, rain and temperature, then follows eggs to adults. All settings are in `config.toml`.

**Use**

| Command | Result |
|---|---|
| `python src/worklist.py` | this week's `out/worklist.csv`, `out/flights.kml`, `out/map.html` |
| `python src/calibrate.py notes.csv` | better water settings from crew notes (`date, block, wet_share`) |
| `python src/evaluate.py`, `src/learning_test.py` | the tests below, about 2 minutes each |

First run: install `requirements.txt`, then `fetch.py`, `fetch_drivers.py`, `fetch_wetness.py`, `evaluate.py`, `learning_test.py`, `worklist.py`.

## What I tested

Everything here is simulation. **No trap counts or field checks.**

- **Wrong assumptions.** The plan uses default settings and is graded in worlds that differ. With one thing wrong it reaches 46 to 95% of adult-producing marsh; a fixed loop with almost 5 times the visits reaches 40 to 56%. With **everything** wrong it reaches 27%, worse than the loop (51%) and worse than treating the biggest marsh first after rain (37%).
- **Learning.** 150 crew notes from 2025, graded on 2026: 46% to 94% when runoff was wrong, 65% to 86% when soils were wrong, only 25% to 35% when everything was.
- **Map alone.** Against the USDA soil survey, lagoon reach scores AUC 0.885. Picking the lowest ground scores 0.888. The map is not the advance; the timing is.
- **Satellite.** On 77 Sentinel-2 dates, marsh did not look wetter when the model said it was (rho -0.08 within month, p 0.5). Mangrove canopy hides the water, so this neither supports nor rules out the model.

## Known gaps

Culverts and pumped impoundments are missing, and many marshes here are managed impoundments. Lagoon level is predicted tide plus the weather-driven rise measured at Port Canaveral, not a local gauge. Growth and hatch rules are general, not fitted to local mosquitoes. Distances are straight lines.
