"""Write the shift handover: python src/handover.py [--telemetry file.csv] [--limits limits.json] [--hours 12] [--refresh]"""
import argparse
import json
from datetime import timedelta
from pathlib import Path

import orbit
import planning
import telemetry
from build import SITES

URL = "https://celestrak.org/NORAD/elements/gp.php?NAME=FIRESAT&FORMAT=json"


def report(start, hours, tm=None, limits=None):
    sats = [s for s in orbit.load() if s[0] in ("FIRESAT1", "FIRESAT2", "FIRESAT3")]
    end = start + timedelta(hours=hours)
    out = [f"# Shift handover: {start:%Y-%m-%d %H:%M} to {end:%m-%d %H:%M} UTC", "", "## Needs attention"]
    if tm:
        _, ch = tm
        first = {}
        for a in telemetry.monitor(ch, limits=limits):
            first.setdefault(a.channel, []).append(a)
        for name, al in first.items():
            worst = next(a for lv in ("RED", "YELLOW", "TREND") for a in al if a.level == lv)
            out.append(f"- **{worst.level} {name}**: first seen {al[0].start / 60:.1f} h into the data, now {ch[name][-1]:.1f}. "
                       f"{(limits or telemetry.LIMITS)[name][5]}")
        if not first:
            out.append("- No limit or drift alerts in the telemetry supplied.")
    else:
        out.append("- No telemetry file supplied, so spacecraft health was not checked.")
    for n, _, g in sats:
        age = (start.replace(tzinfo=None) - __import__("datetime").datetime.fromisoformat(g["EPOCH"])).total_seconds() / 3600
        if age > 72:
            out.append(f"- **Stale orbit data for {n}** ({age:.0f} h old). Rerun with --refresh before trusting pass times.")
    out += ["", "## Passes over watched sites", "| UTC | Satellite | Site | Off track |", "|---|---|---|---|"]
    t, la, lo, _ = orbit.ground_track([s[1] for s in sats], start, hours)
    rows = sorted((x["t"], sats[i][0], name, x["offset_km"]) for i in range(len(sats)) for name, p in SITES.items()
                  for x in orbit.looks(t, la[i], lo[i], p))
    out += [f"| {a:%m-%d %H:%M} | {b} | {c} | {d:.0f} km |" for a, b, c, d in rows]
    out += ["", "## Time in Earth's shadow", "| Satellite | Eclipses | Longest | Next starts |", "|---|---|---|---|"]
    for n, rec, _ in sats:
        e = planning.eclipses(rec, start, hours)
        out.append(f"| {n} | {len(e)} | {max(x[1] for x in e):.1f} min | {e[0][0]:%m-%d %H:%M} |" if e else f"| {n} | 0 | - | - |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--telemetry", type=Path)
    ap.add_argument("--limits", type=Path)
    ap.add_argument("--hours", type=int, default=12)
    ap.add_argument("--refresh", action="store_true", help="download today's public orbit data first")
    a = ap.parse_args()
    if a.refresh:
        from urllib.request import urlopen
        new = json.load(urlopen(URL, timeout=30))
        (orbit.ROOT / "data/gp.json").write_text(json.dumps(new))
    txt = report(orbit.now_utc(), a.hours, telemetry.read_csv(a.telemetry) if a.telemetry else None,
                 json.loads(a.limits.read_text()) if a.limits else None)
    (orbit.ROOT / "out").mkdir(exist_ok=True)
    (orbit.ROOT / "out/handover.md").write_text(txt, encoding="utf-8")
    print(txt)
