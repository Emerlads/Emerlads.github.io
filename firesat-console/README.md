# FireSat pass and health console

An independent demo built from public orbit data (CelesTrak). Not affiliated with Muon Space or Earth Fire Alliance.

- `src/orbit.py` propagates the four FireSat satellites with SGP4 and counts passes that put a site inside the published 1,500 km swath.
- `src/telemetry.py` watches **simulated** spacecraft channels with limit alarms (three samples in a row) and a trend alarm that compares each sample with the same point one orbit earlier.
- `src/build.py` writes `out/firesat_console.html`, one file that opens offline.

**Findings (late Dec 2026 orbits, 7 days):** the three operational satellites give 3.4 to 6.4 looks a day at seven fire-prone sites, never fewer than 3, which agrees with Muon's "at least twice-daily" statement. They share one plane about 32 minutes apart, so the longest gap is still about 12 hours. FIRESAT3's fitted drag term is about 4 times its siblings', from a single orbit set, which cannot explain why.

**Constellation planner:** six satellites in one plane leave a 12.4 h worst gap; six in two planes, 6.6 h.

## Shift use

`python src/handover.py --refresh --telemetry file.csv --limits limits.json` downloads today's orbits and writes `out/handover.md`: alerts with the response step, stale-orbit warnings, passes over watched sites and time in shadow. The CSV needs `time_s` at one-minute steps plus one column per channel. `data/sample_telemetry_SIMULATED.csv` shows the format. Each build appends new orbits to `data/drag_history.json`.

**Checked against:** Skyfield, an independent orbit library (ground position within 2 km over 24 h).

**Limits:** passes are geometric only (no clouds, tasking or duty cycle). Orbits age, so refresh `data/gp.json` before use. The wheel fault and all telemetry are invented.

Run: `python -m venv .venv`, install `numpy sgp4 skyfield pytest`, then `python src/build.py`. Tests: `pytest`.
