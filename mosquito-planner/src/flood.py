"""Daily flooding, hatching and growth for every marsh cell."""
import json

import numpy as np

from habitat import ROOT


def growth_per_day(temp_c, g):
    """Share of flood-to-adult development completed in one day at this temperature."""
    if temp_c <= g["stop_c"]:
        return 0.0
    if temp_c < g["cool_c"]:
        return (temp_c - g["stop_c"]) / (g["cool_c"] - g["stop_c"]) / g["cool_days"]
    return 1.0 / float(np.interp(temp_c, [g["cool_c"], g["warm_c"]], [g["cool_days"], g["warm_days"]]))


def drivers(cfg, weather=None, tide=None, surge=None):
    """Aligned daily arrays. Lagoon level = predicted lagoon high tide + weather-driven rise at the ocean gauge."""
    rd = lambda n: json.loads((ROOT / "data" / n).read_text())
    wx, tide, surge = weather or rd("weather.json")["daily"], tide or rd("tide.json"), surge or rd("surge.json")
    days = wx["time"]
    last, lift = 0.0, []
    for d in days:
        last = surge.get(d, last)
        lift.append(last)
    level = np.array([tide[d] for d in days]) + cfg["water"]["surge_share"] * np.array(lift)
    num = lambda k: np.nan_to_num(np.array(wx[k], float))
    return days, level, num("precipitation_sum"), num("et0_fao_evapotranspiration"), num("temperature_2m_mean")


def run(dem, reach, store, seep, level, rain, et, temp, cfg, block=None, spin=30, wet_share=None):
    """Step all cells through time. Returns one row per hatch: block, flood day, cells, end day, outcome, cause.

    Pass a (days, blocks) array as `wet_share` to have it filled with the wet fraction of each block.
    Rows are only kept after `spin` days, once the assumed dry start no longer matters.
    """
    w, n = cfg["water"], dem.size
    block = np.zeros(n, int) if block is None else block
    rainw, dry = np.zeros(n), np.full(n, cfg["eggs"]["dry_days"])
    dev, born = np.full(n, np.nan), np.full(n, -1)
    by_tide, wetted = np.zeros(n, bool), np.zeros((len(level), 2))
    out, size = [], np.bincount(block)

    def close(mask, day, result):
        if mask.any():
            key, cnt = np.unique(np.c_[block[mask], born[mask], by_tide[mask]], axis=0, return_counts=True)
            out.extend((int(b), int(f), int(c), day, result, "tide" if t else "rain") for (b, f, t), c in zip(key, cnt) if f >= spin)
        dev[mask], born[mask] = np.nan, -1

    for d in range(len(level)):
        tidal = level[d] >= reach
        rainw = np.clip(rainw + (rain[d] * w["runoff_multiplier"] - et[d] - seep) / 1000, 0, store)
        rainw[tidal] = store[tidal]  # high water leaves the hollows full when it drops
        depth = np.maximum(rainw, np.where(tidal, level[d] - dem, 0))
        wet = depth >= w["wet_m"]
        if wet_share is not None:
            wet_share[d] = np.bincount(block[wet], minlength=size.size) / size
        live = born >= 0
        dev[live] += growth_per_day(temp[d], cfg["growth"])
        close(live & (dev >= 1 - 1e-9), d, "adult")
        close((born >= 0) & ~wet & (dev < 0.85), d, "dried")
        hatch = wet & (dry >= cfg["eggs"]["dry_days"]) & (born < 0)
        born[hatch], dev[hatch], by_tide[hatch] = d, 0.0, tidal[hatch]
        dry = np.where(wet, 0, dry + 1)
        wetted[d] = wet.mean(), tidal.mean()
    close(born >= 0, len(level) - 1, "open")
    return out, wetted
