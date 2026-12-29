"""Orbit propagation, imaging opportunities and phasing for the FireSat satellites (public GP data)."""
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from sgp4 import omm
from sgp4.api import Satrec, SatrecArray, jday

ROOT = Path(__file__).resolve().parents[1]
RE = 6371.0
SWATH_KM = 1500.0  # Muon's published observation swath
MU = 398600.4418


def load(path=ROOT / "data" / "gp.json"):
    sats = []
    for g in json.loads(Path(path).read_text()):
        rec = Satrec()
        omm.initialize(rec, {k: str(v) for k, v in g.items()})
        sats.append((g["OBJECT_NAME"], rec, g))
    return sorted(sats, key=lambda s: s[0])


def gmst(jd):
    """Greenwich mean sidereal time in radians (UT1 ~ UTC)."""
    t = (jd - 2451545.0) / 36525.0
    s = 67310.54841 + (876600 * 3600 + 8640184.812866) * t + 0.093104 * t**2 - 6.2e-6 * t**3
    return np.radians((s / 240.0) % 360.0)


def ground_track(recs, start, hours, step_s=20):
    """Return times and arrays lat, lon (deg), alt (km) shaped (sat, time)."""
    n = int(hours * 3600 / step_s) + 1
    jd0, fr0 = jday(start.year, start.month, start.day, start.hour, start.minute, start.second)
    jd, fr = np.full(n, jd0), fr0 + np.arange(n) * step_s / 86400.0
    err, r, _ = SatrecArray(recs).sgp4(jd, fr)
    if err.any():
        raise RuntimeError(f"SGP4 error codes: {set(err[err > 0].tolist())}")
    theta = gmst(jd + fr)
    lon = (np.degrees(np.arctan2(r[..., 1], r[..., 0]) - theta) + 180) % 360 - 180
    rxy = np.hypot(r[..., 0], r[..., 1])
    a, e2 = 6378.137, 0.00669437999014
    lat = np.arctan2(r[..., 2], rxy * (1 - e2))
    for _ in range(4):
        nn = a / np.sqrt(1 - e2 * np.sin(lat) ** 2)
        alt = rxy / np.cos(lat) - nn
        lat = np.arctan2(r[..., 2], rxy * (1 - e2 * nn / (nn + alt)))
    times = [start + timedelta(seconds=i * step_s) for i in range(n)]
    return times, np.degrees(lat), lon, alt


def distance_km(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    h = (np.sin((p2 - p1) / 2) ** 2
         + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2)
    return 2 * RE * np.arcsin(np.sqrt(h))


def looks(times, lat, lon, target, half_swath=SWATH_KM / 2):
    """One entry per pass whose closest ground-track approach falls inside the swath."""
    d = distance_km(lat, lon, target[0], target[1])
    inside = d <= half_swath
    edges = np.flatnonzero(np.diff(np.concatenate([[0], inside.astype(int), [0]])))
    out = []
    for a, b in zip(edges[::2], edges[1::2]):
        i = a + int(np.argmin(d[a:b]))
        out.append({"t": times[i], "offset_km": float(d[i])})
    return out


def revisit(all_looks, start, hours):
    """Looks per day plus average and longest gap in hours, counting window edges as gaps."""
    ts = sorted(x["t"] for x in all_looks)
    end = start + timedelta(hours=hours)
    if not ts:
        return {"per_day": 0.0, "mean_gap_h": float(hours), "max_gap_h": float(hours)}
    gaps = [(b - a).total_seconds() / 3600 for a, b in zip([start, *ts], [*ts, end])]
    return {"per_day": len(ts) / (hours / 24), "mean_gap_h": sum(gaps) / len(gaps), "max_gap_h": max(gaps)}


def altitude_from_mean_motion(rev_per_day):
    n = rev_per_day * 2 * math.pi / 86400
    return (MU / n**2) ** (1 / 3) - 6378.137


def now_utc():
    return datetime.now(UTC).replace(microsecond=0)
