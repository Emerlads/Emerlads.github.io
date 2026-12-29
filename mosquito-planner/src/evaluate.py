"""Try to prove the model wrong. Writes out/evaluation.json."""
import copy
import json
import tomllib
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy import stats

import crew
import flood
import habitat
from fetch_wetness import grid
from habitat import ROOT

CASES = {"baseline": {}, "half the surge": {"water": {"surge_share": 0.5}}, "no surge": {"water": {"surge_share": 0.0}},
         "less runoff": {"water": {"runoff_multiplier": 1.0}}, "more runoff": {"water": {"runoff_multiplier": 2.5}},
         "eggs need 3 dry days": {"eggs": {"dry_days": 3}}, "eggs need 10 dry days": {"eggs": {"dry_days": 10}},
         "slower growth": {"growth": {"warm_days": 8.0}},
         "leakier soils": {"seepage_mm": {"Very poorly drained": 4.0, "Poorly drained": 8.0}},
         "local rain differs from the gauge": {"rain_noise": 0.6},
         "everything off": {"rain_noise": 0.6, "water": {"surge_share": 0.5, "runoff_multiplier": 1.0}, "eggs": {"dry_days": 7},
                            "growth": {"warm_days": 8.0}, "seepage_mm": {"Very poorly drained": 3.0, "Poorly drained": 7.0}}}


POLICIES = ("model", "rotation", "after_rain")


def world(name):
    """Broods that would really occur if this case were true. Rain noise stands in for storms missing the gauge."""
    cfg = tomllib.loads((ROOT / "config.toml").read_text())
    L = habitat.load(cfg)
    inv, _ = crew.blocks(L, cfg)
    c, seep = copy.deepcopy(cfg), L.seep.copy()
    for k, v in CASES[name].items():
        if k != "rain_noise":
            c[k].update(v)
    for k, v in cfg["seepage_mm"].items():
        seep[L.seep == v] = c["seepage_mm"][k]
    _, level, rain, et, temp = flood.drivers(c)
    if "rain_noise" in CASES[name]:
        s = CASES[name]["rain_noise"]
        rain = rain * np.random.default_rng(11).lognormal(-s * s / 2, s, rain.size)
    ev, wet = flood.run(L.dem[L.marsh], L.reach[L.marsh], L.store[L.marsh], seep[L.marsh], level, rain, et, temp, c, inv)
    return crew.broods(ev, c), wet[:, 0]


def grade(a):
    plan, truth, g, rain, cfg, policy, n, stops = a
    return crew.simulate(plan, g, rain, cfg, policy, n, stops=stops, truth=truth)[1]


def auc(score, truth):
    r = stats.rankdata(score)
    n1 = truth.sum()
    return float((r[truth].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(truth) - n1)))


def lift(score, truth, share):
    k = int(share * len(score))
    return float(truth[np.argpartition(-score, k)[:k]].mean() / truth.mean())


def main():
    cfg = tomllib.loads((ROOT / "config.toml").read_text())
    L = habitat.load(cfg)
    res = {}
    # 1. Map: terrain only, judged against the USDA field soil survey, which the terrain never sees.
    land = ~L.lagoon & (L.dem > -0.4)
    truth = (L.soil_pond >= 75)[land]
    share = float(truth.mean())
    res["map"] = {n: {"auc": round(auc(s[land], truth), 3), "lift": round(lift(s[land], truth, share), 1)}
                  for n, s in {"lagoon reach (new)": -L.reach, "lowest ground": -L.dem, "hollows (old method)": L.store}.items()}
    # 2. The planner always uses the default settings. Each case is a different reality it does not know about.
    days, _level, rain, _et, _temp = flood.drivers(cfg)
    _inv, g = crew.blocks(L, cfg)
    m = L.marsh
    with ProcessPoolExecutor(5) as ex:
        worlds = dict(zip(CASES, ex.map(world, CASES)))
    plan, frac = worlds["baseline"]
    tasks = [(plan, worlds[n][0], g, rain, cfg, p, len(days), 12) for n in CASES for p in POLICIES]
    tasks += [(plan, worlds["everything off"][0], g, rain, cfg, "model", len(days), k) for k in (4, 8, 20)]
    with ProcessPoolExecutor(5) as ex:
        got = list(ex.map(grade, tasks))
    res["cases"] = {n: {p: got[i * len(POLICIES) + j] for j, p in enumerate(POLICIES)} for i, n in enumerate(CASES)}
    res["crew_sizes_everything_off"] = {k: got[len(CASES) * len(POLICIES) + i]["treated"] for i, k in enumerate((4, 8, 20))}
    # 3. Satellite: does marsh look wetter than nearby dry vegetation on days the model says it is wetter?
    z = np.load(ROOT / "data/wetness.npz")
    x0, _, _, y1, h, w = grid()
    rr, cc = np.indices((h, w))
    r3 = ((L.tf.f - (y1 - rr * 20 - 10)) // 3).astype(int).clip(0, L.dem.shape[0] - 1)
    c3 = ((x0 + cc * 20 + 10 - L.tf.c) // 3).astype(int).clip(0, L.dem.shape[1] - 1)
    med = np.nanmedian(z["mndwi"], 0)
    ref = ~L.nwi[r3, c3] & (L.dem[r3, c3] > 2) & (med < -0.4)
    tidal = m[r3, c3] & (L.reach[r3, c3] < 0.4)
    idx = {d: i for i, d in enumerate(days)}
    use = [i for i, d in enumerate(z["dates"]) if str(d) in idx]
    sig = np.array([np.nanmedian(z["mndwi"][i][tidal]) - np.nanmedian(z["mndwi"][i][ref]) for i in use])
    mod = np.array([frac[idx[str(z["dates"][i])]] for i in use])
    ok = np.isfinite(sig)
    rho = stats.spearmanr(mod[ok], sig[ok])
    mon = np.array([int(str(z["dates"][i])[5:7]) for i in use])[ok]
    dm = lambda v: v - np.array([v[mon == q].mean() for q in mon])
    rho2 = stats.spearmanr(dm(mod[ok]), dm(sig[ok]))
    res["satellite"] = {"dates": int(ok.sum()), "rho": round(float(rho[0]), 2), "p": round(float(rho[1]), 4),
                        "rho_same_month": round(float(rho2[0]), 2), "p_same_month": round(float(rho2[1]), 4)}
    res["blocks"], res["marsh_ha"] = len(g), round(float(m.sum() * 9e-4), 1)
    (ROOT / "out/evaluation.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
