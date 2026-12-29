"""Treatment blocks, crew policies and routes. A policy only sees what is known that morning, never how a brood ends."""
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
from scipy import ndimage
from shapely.geometry import box

from habitat import ROOT

CELL_HA = 9e-4


@dataclass
class Brood:
    block: int
    flood: int
    ha: float
    end: int
    result: str
    cause: str


def blocks(L, cfg):
    """Square blocks holding marsh. Returns the block id of each marsh cell and one row per block."""
    k = round(cfg["blocks"]["size_m"] / L.tf.a)
    r, c = np.indices(L.dem.shape)
    ncol = L.dem.shape[1] // k + 1
    raw = (r // k * ncol + c // k)[L.marsh]
    ids, inv = np.unique(raw, return_inverse=True)
    size = k * L.tf.a
    geo = [box(L.tf.c + (i % ncol) * size, L.tf.f - (i // ncol + 1) * size, L.tf.c + (i % ncol + 1) * size, L.tf.f - (i // ncol) * size) for i in ids]
    g = gpd.GeoDataFrame({"block": range(len(ids)), "marsh_ha": np.bincount(inv) * CELL_HA}, geometry=geo, crs=L.crs)
    g["ground_m"] = ndimage.median(L.dem[L.marsh], inv, range(len(ids)))
    g["reach_m"] = ndimage.median(L.reach[L.marsh], inv, range(len(ids)))
    pop = gpd.read_file(ROOT / "data/blocks.gpkg").to_crs(L.crs)
    pc, p = pop.geometry.centroid, pop.POP100.astype(float).to_numpy()
    g["people"] = [int(p[(pc.distance(q) <= 1600).to_numpy()].sum()) for q in g.geometry.centroid]
    return inv, g


def broods(events, cfg):
    """Merge cell counts into one brood per block, flood day and outcome, dropping scraps no crew would treat."""
    out = [Brood(b, f, n * CELL_HA, e, r, c) for b, f, n, e, r, c in events]
    tot = {}
    for x in out:
        tot[x.block, x.flood] = tot.get((x.block, x.flood), 0) + x.ha
    return [x for x in out if tot[x.block, x.flood] >= cfg["blocks"]["min_hatch_ha"]]


def live_area(bs, day, wait):
    a = {}
    for x in bs:
        if x.flood + wait <= day < x.end:
            a[x.block] = a.get(x.block, 0) + x.ha
    return a


def index(bs):
    out = {}
    for x in bs:
        out.setdefault(x.block, []).append(x)
    return out


def simulate(bs, g, rain, cfg, policy, n_days, start=30, stops=None, truth=None):
    """Visit log and the share of adult-producing marsh treated in time.

    `bs` is what the planner believes. `truth` is what really happened, when the two differ: visits are chosen from
    `bs` and graded on `truth`.
    """
    truth = bs if truth is None else truth
    c, stops = cfg["crew"], stops or cfg["crew"]["stops_per_day"]
    weight = np.log1p(g.people.to_numpy())
    by_size = np.argsort(-g.marsh_ha.to_numpy())
    turn, log, treated, done, queue = 0, [], set(), set(), []
    by_block, true_block = index(bs), index(truth)
    for d in range(start, n_days):
        if policy == "model":
            a = live_area([x for x in bs if (x.block, x.flood) not in done], d, c["inspect_after_days"])
            worth = [b for b in a if a[b] >= cfg["blocks"]["min_hatch_ha"]]
            today = sorted(worth, key=lambda b: -a[b] * weight[b])[:stops]
        elif policy == "rotation":  # same loop all year
            today = [(turn + i) % len(g) for i in range(stops)]
            turn += stops
        elif policy == "after_rain":  # biggest marsh first, starting two days after a 25 mm day
            if d >= c["inspect_after_days"] and rain[d - c["inspect_after_days"]] >= 25:
                queue = list(by_size)
            today, queue = queue[:stops], queue[stops:]
        else:
            raise ValueError(policy)
        for b in today:
            log.append((d, int(b)))
            done |= {(x.block, x.flood) for x in by_block.get(b, []) if x.flood + c["inspect_after_days"] <= d < x.end}
            treated |= {(x.block, x.flood) for x in true_block.get(b, []) if x.flood + c["inspect_after_days"] <= d < x.end}
    adult = [x for x in truth if x.result == "adult" and x.flood >= start]
    ha = sum(x.ha for x in adult)
    return log, {"visits": len(log), "adult_ha": round(ha, 1), "treated": round(sum(x.ha for x in adult if (x.block, x.flood) in treated) / ha, 3) if ha else 0.0}


def route(points, start):
    """Visit order: nearest neighbour, then 2-opt until no swap helps. Straight-line distance."""
    left, order, here = list(range(len(points))), [], start
    while left:
        i = min(left, key=lambda k: np.hypot(*(points[k] - here)))
        order.append(i)
        left.remove(i)
        here = points[i]

    def length(o):
        return np.hypot(*np.diff(np.vstack([start, points[o], start]), axis=0).T).sum()

    best, better = length(order), True
    while better:
        better = False
        for i in range(len(order) - 1):
            for j in range(i + 1, len(order)):
                o = order[:i] + order[i : j + 1][::-1] + order[j + 1 :]
                if length(o) < best - 1e-6:
                    order, best, better = o, length(o), True
    return order, best
