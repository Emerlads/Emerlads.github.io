"""python src/worklist.py   Write this week's crew sheets, drone flights and the map from today's data."""
import csv
import json
import tomllib
from datetime import date

import geopandas as gpd
import numpy as np

import crew
import fetch_drivers
import flight
import flood
import habitat
from habitat import ROOT


def main():
    cfg = tomllib.loads((ROOT / "config.toml").read_text())
    L = habitat.load(cfg)
    inv, g = crew.blocks(L, cfg)
    m = L.marsh
    days, level, rain, et, temp = flood.drivers(cfg, *fetch_drivers.recent())
    now = days.index(date.today().isoformat())
    ev, _ = flood.run(L.dem[m], L.reach[m], L.store[m], L.seep[m], level, rain, et, temp, cfg, inv)
    bs = crew.broods(ev, cfg)
    log, _ = crew.simulate(bs, g, rain, cfg, "model", len(days), start=now)
    xy = np.c_[g.geometry.centroid.x, g.geometry.centroid.y]
    yard = gpd.GeoSeries.from_xy([cfg["crew"]["start"][0]], [cfg["crew"]["start"][1]], crs=4326).to_crs(g.crs).get_coordinates().to_numpy()[0]
    rows = []
    for d in range(now, len(days)):
        today = [b for q, b in log if q == d]
        if not today:
            continue
        order, dist = crew.route(xy[today], yard)
        for n, i in enumerate(order):
            live = [x for x in bs if x.block == today[i] and x.flood + cfg["crew"]["inspect_after_days"] <= d < x.end]
            old = min(live, key=lambda x: x.flood)
            grown = sum(flood.growth_per_day(t, cfg["growth"]) for t in temp[old.flood + 1 : d + 1])
            rows.append({"date": days[d], "stop": n + 1, "block": today[i], "wet_marsh_ha": round(sum(x.ha for x in live), 2), "flooded_on": days[old.flood],
                         "cause": old.cause, "growth_pct": round(100 * min(grown, 1)), "route_km": round(float(dist) / 1000, 1)})
    fields = ["date", "stop", "block", "wet_marsh_ha", "flooded_on", "cause", "growth_pct", "route_km"]
    (ROOT / "out").mkdir(exist_ok=True)
    with open(ROOT / "out/worklist.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    # How often each block hatched adults over the two-year record, for the map
    d2, l2, r2, e2, t2 = flood.drivers(cfg)
    hist = crew.broods(flood.run(L.dem[m], L.reach[m], L.store[m], L.seep[m], l2, r2, e2, t2, cfg, inv)[0], cfg)
    g["adult_ha_yr"] = [round(sum(x.ha for x in hist if x.block == b and x.result == "adult") / (len(d2) / 365), 2) for b in g.block]
    tide = {b: sum(x.ha for x in hist if x.block == b and x.result == "adult" and x.cause == "tide") for b in g.block}
    g["tide_pct"] = [round(100 * tide[b] / (a * len(d2) / 365)) if a else 0 for b, a in zip(g.block, g.adult_ha_yr)]
    first = [r["block"] for r in rows if r["date"] == rows[0]["date"]] if rows else g.nlargest(3, "adult_ha_yr").block.tolist()
    kml = ""
    for b in first[:12]:
        line, _ = flight.flight_plan(g.geometry[b])
        pts = gpd.GeoSeries([line], crs=g.crs).to_crs(4326).iloc[0].coords
        kml += f"<Placemark><name>Block {b}</name><LineString><tessellate>1</tessellate><coordinates>{' '.join(f'{x:.7f},{y:.7f},0' for x, y in pts)}</coordinates></LineString></Placemark>"
    (ROOT / "out/flights.kml").write_text(f'<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>{kml}</Document></kml>')
    info = {"today": days[now], "rows": rows, "rain_7d_mm": round(float(rain[now:].sum()), 1), "top_level_m": round(float(level[now:].max()), 2),
            "marsh_ha": round(float(m.sum() * crew.CELL_HA), 1), "blocks": len(g), "eval": json.loads((ROOT / "out/evaluation.json").read_text()),
            "learn": json.loads((ROOT / "out/learning.json").read_text())}
    page = (ROOT / "src/map.html").read_text(encoding="utf-8")
    page = page.replace("/*B*/null", g.to_crs(4326).drop(columns="ground_m").to_json()).replace("/*I*/null", json.dumps(info))
    (ROOT / "out/map.html").write_text(page, encoding="utf-8")
    print(f"{len(rows)} stops this week, first {rows[:2]}; map {len(page) // 1024} KB; lagoon peak {info['top_level_m']} m, rain {info['rain_7d_mm']} mm")
    print("hatch causes over 2 years, adult ha:", {c: round(sum(x.ha for x in hist if x.result == 'adult' and x.cause == c)) for c in ("tide", "rain")})


if __name__ == "__main__":
    main()
