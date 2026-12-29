"""Eclipses, constellation what-ifs and the drag watch."""
import json
from datetime import timedelta

import numpy as np
from sgp4 import omm
from sgp4.api import Satrec, SatrecArray, jday

import orbit


def sun_vector(jd):
    """Unit vector to the Sun (low-precision almanac, about 0.01 deg)."""
    n = jd - 2451545.0
    g, lam0 = np.radians(357.528 + 0.9856003 * n), 280.460 + 0.9856474 * n
    lam, eps = np.radians(lam0 + 1.915 * np.sin(g) + 0.020 * np.sin(2 * g)), np.radians(23.439 - 4e-7 * n)
    return np.stack([np.cos(lam), np.cos(eps) * np.sin(lam), np.sin(eps) * np.sin(lam)], -1)


def in_shadow(rec, start, hours, step_s=10):
    n = int(hours * 3600 / step_s) + 1
    jd0, fr0 = jday(start.year, start.month, start.day, start.hour, start.minute, start.second)
    fr = fr0 + np.arange(n) * step_s / 86400
    _, r, _ = SatrecArray([rec]).sgp4(np.full(n, jd0), fr)
    r, s = r[0], sun_vector(jd0 + fr)
    along = (r * s).sum(-1)
    return (along < 0) & (np.linalg.norm(r - along[:, None] * s, axis=-1) < 6378.137)


def eclipses(rec, start, hours, step_s=10):
    m = in_shadow(rec, start, hours, step_s).astype(int)
    e = np.flatnonzero(np.diff(np.concatenate([[0], m, [0]])))
    return [(start + timedelta(seconds=int(a) * step_s), (b - a) * step_s / 60) for a, b in zip(e[::2], e[1::2])
            if a > 0 and b < m.size]


def variant(g, draan=0.0, dphase=0.0):
    h = {k: str(v) for k, v in g.items()}
    h["RA_OF_ASC_NODE"] = str((g["RA_OF_ASC_NODE"] + draan) % 360)
    h["MEAN_ANOMALY"] = str((g["MEAN_ANOMALY"] + dphase) % 360)
    rec = Satrec()
    omm.initialize(rec, h)
    return rec


def constellation(base, planes, per_plane, spread=180.0):
    """Evenly phased satellites in `planes` orbit planes, spread across `spread` degrees of node."""
    return [variant(base, p * spread / planes, s * 360 / per_plane + p * 180 / per_plane)
            for p in range(planes) for s in range(per_plane)]


def score(recs, sites, start, hours=72):
    times, lat, lon, _ = orbit.ground_track(recs, start, hours, 30)
    r = [orbit.revisit([x for i in range(len(recs)) for x in orbit.looks(times, lat[i], lon[i], p)], start, hours)
         for p in sites]
    return {"looks_per_day": round(float(np.mean([x["per_day"] for x in r])), 1),
            "worst_gap_h": round(max(x["max_gap_h"] for x in r), 1)}


def drag_history(fleet, path):
    """Append each new orbit set once, so repeat runs turn one odd reading into a trend or clear it."""
    seen = json.loads(path.read_text()) if path.exists() else []
    keys = {(h["name"], h["epoch"]) for h in seen}
    seen += [{"name": f["name"], "epoch": f["epoch"], "bstar": f["bstar"]} for f in fleet if (f["name"], f["epoch"]) not in keys]
    path.write_text(json.dumps(seen, indent=1))
    return seen
