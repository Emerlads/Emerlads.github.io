"""Learn local water behaviour from what crews see.

python src/calibrate.py observations.csv     columns: date, block, wet_share (0 to 1, by eye is fine)

Tries a grid of runoff, seepage and surge settings and prints the one that best matches the notes.
"""
import copy
import csv
import sys
import tomllib
from concurrent.futures import ProcessPoolExecutor
from itertools import product

import numpy as np

import crew
import flood
import habitat
from habitat import ROOT

GRID = list(product((0.75, 1.0, 1.5, 2.5), (0.5, 1.0, 2.0, 3.0), (0.5, 1.0)))
_L = {}


def setup():
    if not _L:
        cfg = tomllib.loads((ROOT / "config.toml").read_text())
        L = habitat.load(cfg)
        inv, g = crew.blocks(L, cfg)
        _L.update(cfg=cfg, L=L, inv=inv, g=g)
    return _L["cfg"], _L["L"], _L["inv"], _L["g"]


def apply(cfg, L, setting):
    runoff, seep, surge = setting
    c = copy.deepcopy(cfg)
    c["water"].update(runoff_multiplier=runoff, surge_share=surge)
    return c, L.seep * seep


def error(job):
    setting, obs, n_days = job
    cfg, L, inv, g = setup()
    c, seep = apply(cfg, L, setting)
    _, level, rain, et, temp = flood.drivers(c)
    share, m = np.zeros((n_days, len(g))), L.marsh
    flood.run(L.dem[m], L.reach[m], L.store[m], seep[m], level[:n_days], rain[:n_days], et[:n_days], temp[:n_days], c, inv, wet_share=share)
    return float(np.sqrt(np.mean([(share[d, b] - s) ** 2 for d, b, s in obs])))


def fit(obs, ex):
    """obs: list of (day index, block, wet share). Returns the best setting and its typical error."""
    n = max(o[0] for o in obs) + 1
    errs = list(ex.map(error, [(s, obs, n) for s in GRID]))
    i = int(np.argmin(errs))
    return GRID[i], errs[i], errs[GRID.index((1.5, 1.0, 1.0))]


if __name__ == "__main__":
    cfg = tomllib.loads((ROOT / "config.toml").read_text())
    idx = {d: i for i, d in enumerate(flood.drivers(cfg)[0])}
    with open(sys.argv[1], newline="") as f:
        obs = [(idx[r["date"]], int(r["block"]), float(r["wet_share"])) for r in csv.DictReader(f) if r["date"] in idx]
    if len(obs) < 30:
        sys.exit(f"only {len(obs)} usable notes; collect at least 30 before changing settings")
    with ProcessPoolExecutor(5) as ex:
        (r, s, u), e, e0 = fit(obs, ex)
    print(f"runoff_multiplier = {r}, seepage x {s}, surge_share = {u}  (typical error {e:.2f}, was {e0:.2f})")
