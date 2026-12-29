"""Compute passes, revisit, phasing and the telemetry demo, then write one self-contained HTML console."""
import json
from datetime import datetime

import numpy as np

import orbit
import planning
import telemetry

SITES = {"Boise, ID": (43.6, -116.2), "Los Angeles, CA": (34.05, -118.25), "Fort McMurray, AB": (56.7, -111.4),
         "Dubbo, NSW": (-32.25, 148.6), "Porto, PT": (41.2, -8.6), "Athens, GR": (38.0, 23.7), "Manaus, BR": (-3.1, -60.0)}
HOURS = 168


def main():
    start = orbit.now_utc()
    sats = orbit.load()
    times, lat, lon, _alt = orbit.ground_track([s[1] for s in sats], start, HOURS)
    ops = [i for i, s in enumerate(sats) if s[0] in ("FIRESAT1", "FIRESAT2", "FIRESAT3")]
    sites = []
    for name, p in SITES.items():
        found = sorted(({**x, "sat": sats[i][0]} for i in ops for x in orbit.looks(times, lat[i], lon[i], p)),
                       key=lambda x: x["t"])
        r = orbit.revisit(found, start, HOURS)
        full_days = [sum(1 for x in found if (x["t"] - start).days == d) for d in range(HOURS // 24)]
        sites.append({"name": name, "p": p, "min_day": min(full_days), **{k: round(v, 2) for k, v in r.items()},
                      "looks": [[int((x["t"] - start).total_seconds()), x["sat"], round(x["offset_km"])]
                                for x in found if (x["t"] - start).total_seconds() < 48 * 3600]})
    fleet = [{"name": n, "epoch": g["EPOCH"][:16], "alt": round(orbit.altitude_from_mean_motion(g["MEAN_MOTION"]), 1),
              "raan": g["RA_OF_ASC_NODE"], "ndot": g["MEAN_MOTION_DOT"], "bstar": g["BSTAR"],
              "age_h": round((start.replace(tzinfo=None) - datetime.fromisoformat(g["EPOCH"])).total_seconds() / 3600, 1)}
             for n, _, g in sats]
    k = 3  # one minute between animation points
    track = [{"name": s[0], "pts": [[round(float(a), 2), round(float(b), 2)] for a, b in
                                    zip(lat[i][: 24 * 180 + 1: k], lon[i][: 24 * 180 + 1: k])]}
             for i, s in enumerate(sats)]
    _, _, ch, truth = telemetry.simulate()
    alerts = [{"ch": a.channel, "level": a.level, "i": a.start, "v": round(a.first_value, 2), "note": a.note,
               "do": telemetry.LIMITS[a.channel][5]} for a in telemetry.monitor(ch)]
    land = json.loads((orbit.ROOT / "data" / "land.json").read_text())
    rings = []
    for f in land["features"]:
        g = f["geometry"]
        for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            rings.append([[round(x, 1), round(y, 1)] for x, y in poly[0]])
    data = {"start": start.isoformat(), "sites": sites, "fleet": fleet, "track": track, "land": rings,
            "tm": {n: np.round(x, 2).tolist() for n, x in ch.items()}, "truth": truth, "alerts": alerts,
            "limits": {n: v[:5] for n, v in telemetry.LIMITS.items()}}
    g = next(x for n, _, x in sats if n == "FIRESAT2")
    data["whatif"] = [{"p": p, "n": n, **planning.score(planning.constellation(g, p, n), list(SITES.values()), start)}
                      for p, n in ((1, 3), (1, 6), (2, 3), (3, 3), (3, 6), (6, 8))]
    data["ecl"] = {n: [len(e), round(max(x[1] for x in e), 1)] for n, r, _ in sats for e in [planning.eclipses(r, start, 24)]}
    hist = planning.drag_history(fleet, orbit.ROOT / "data" / "drag_history.json")
    data["sets"] = len({h["epoch"] for h in hist if h["name"] == "FIRESAT3"})
    html = (orbit.ROOT / "src" / "console.html").read_text(encoding="utf-8")
    out = orbit.ROOT / "out" / "firesat_console.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html.replace("/*DATA*/null", json.dumps(data, separators=(",", ":"))), encoding="utf-8")
    print("wrote", out, out.stat().st_size // 1024, "KB")
    for s in sites:
        print(f"{s['name']:18} {s['per_day']:.1f}/day  worst day {s['min_day']}  longest gap {s['max_gap_h']:.1f} h")
    for a in alerts:
        print(a["ch"], a["level"], f"{a['i'] / 60:.1f} h", a["v"])
    print("fault injected at", {n: i / 60 for n, i in truth.items()})


if __name__ == "__main__":
    main()
