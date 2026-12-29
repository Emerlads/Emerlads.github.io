"""SIMULATED spacecraft telemetry and the monitor that watches it.

Muon's real telemetry is private. These channels are generic low-orbit values invented for the demo;
the monitoring logic (limits, persistence, trend) is the part being shown.
"""
import csv
from dataclasses import dataclass

import numpy as np

STEP_S = 60
ORBIT_S = 96.8 * 60
# channel: (yellow low, yellow high, red low, red high, unit, response)
LIMITS = {
    "battery_v": (28.0, 33.8, 26.5, 34.5, "V",
                  "Confirm eclipse state, compare array current with last orbit, then shed non-critical loads per procedure."),
    "wheel_temp_c": (-5, 45, -15, 55, "C",
                     "Check wheel speed and current for friction rise; if confirmed, page attitude control and prepare wheel swap."),
    "payload_fpa_k": (68, 82, 65, 88, "K",
                      "Pause imaging, check cooler power and radiator pointing, flag affected scenes to data processing."),
    "link_margin_db": (3.0, 99, 1.0, 99, "dB",
                       "Compare across ground sites or terminals to separate a spacecraft fault from a ground fault."),
}


@dataclass
class Alert:
    channel: str
    level: str
    start: int
    first_value: float
    note: str


def read_csv(path):
    """Real data in: a CSV with a `time_s` column (even steps, one minute) and one column per channel."""
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows or "time_s" not in rows[0]:
        raise ValueError("telemetry CSV needs a time_s column and at least one row")
    t = np.array([float(r["time_s"]) for r in rows])
    if t.size < 3 * round(ORBIT_S / STEP_S):
        raise ValueError("need at least three orbits of data for the drift check")
    if not np.allclose(np.diff(t), STEP_S):
        raise ValueError(f"samples must be evenly spaced at {STEP_S} s; resample first")
    return t, {k: np.array([float(r[k]) for r in rows]) for k in rows[0] if k != "time_s"}


def simulate(hours=12, seed=7, faults=True):
    rng = np.random.default_rng(seed)
    t = np.arange(int(hours * 3600 / STEP_S)) * STEP_S
    phase = 2 * np.pi * t / ORBIT_S
    sunlit = np.cos(phase) > -0.35
    ch = {
        "battery_v": 31.2 + 1.5 * np.cos(phase) + rng.normal(0, 0.05, t.size),
        "wheel_temp_c": 24 + 4 * np.cos(phase - 0.6) + rng.normal(0, 0.25, t.size),
        "payload_fpa_k": 75 + 0.6 * np.cos(phase) + rng.normal(0, 0.12, t.size),
        "link_margin_db": 7 + 0.8 * np.sin(phase * 2) + rng.normal(0, 0.25, t.size),
    }
    truth = {}
    if faults:
        k = int(5.0 * 3600 / STEP_S)
        ramp = np.clip((t - t[k]) / 3600, 0, None)
        ch["wheel_temp_c"] = ch["wheel_temp_c"] + 5.0 * ramp  # slow bearing drift
        truth["wheel_temp_c"] = k
        ch["link_margin_db"][200] = 0.4  # one bad sample: must NOT alarm
    return t, sunlit, ch, truth


def _runs(mask, n):
    """First index of every run of at least n consecutive True values."""
    e = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(int), [0]])))
    return [int(a) for a, b in zip(e[::2], e[1::2]) if b - a >= n]


def monitor(ch, persist=3, orbits=2, trend_sigma=6.0, limits=None):
    """Limit alarms need `persist` samples in a row. Trend alarms compare each sample with the same
    point one orbit earlier, so normal day/night swings cancel and slow drifts show up early."""
    limits = limits or LIMITS
    alerts = []
    per = round(ORBIT_S / STEP_S)
    for name, x in ch.items():
        yl, yh, rl, rh, *_ = limits[name]
        for level, mask in (("RED", (x < rl) | (x > rh)), ("YELLOW", (x < yl) | (x > yh))):
            hit = _runs(mask, persist)
            if hit:
                alerts.append(Alert(name, level, hit[0], float(x[hit[0]]), "limit"))
        diff = x[per:] - x[:-per]
        win = 30
        smooth = np.convolve(diff, np.ones(win) / win, mode="valid")
        base = smooth[: per * (orbits - 1)]
        sigma = max(base.std(), 0.02 * (yh - yl if yh < 90 else 5))
        hit = _runs(np.abs(smooth - base.mean()) > trend_sigma * sigma, 10)
        if hit:
            i = hit[0] + per + win - 1 + 9  # index at which the monitor could really have known
            alerts.append(Alert(name, "TREND", i, float(x[i]), "drift against previous orbit"))
    return sorted(alerts, key=lambda a: a.start)
