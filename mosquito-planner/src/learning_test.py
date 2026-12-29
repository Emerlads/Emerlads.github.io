"""Does learning help? Crews follow the default plan through 2025 and note wetness; the fitted plan is graded on 2026."""
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import calibrate
import crew
import flood
from evaluate import CASES
from habitat import ROOT

WORLDS = ("less runoff", "leakier soils", "everything off")


def reality(name):
    cfg, L, inv, g = calibrate.setup()
    c = json.loads(json.dumps(cfg))
    for k, v in CASES[name].items():
        if k != "rain_noise":
            c[k].update(v)
    seep = L.seep.copy()
    for k, v in cfg["seepage_mm"].items():
        seep[L.seep == v] = c["seepage_mm"][k]
    _, level, rain, et, temp = flood.drivers(c)
    if "rain_noise" in CASES[name]:
        s = CASES[name]["rain_noise"]
        rain = rain * np.random.default_rng(11).lognormal(-s * s / 2, s, rain.size)
    return events(c, seep, level, rain, et, temp, L, inv, g)


def events(c, seep, level, rain, et, temp, L, inv, g):
    m, share = L.marsh, np.zeros((len(level), len(g)), "f4")
    ev, _ = flood.run(L.dem[m], L.reach[m], L.store[m], seep[m], level, rain, et, temp, c, inv, wet_share=share)
    return crew.broods(ev, c), share


def planned(setting):
    cfg, L, inv, g = calibrate.setup()
    c, seep = calibrate.apply(cfg, L, setting)
    _, level, rain, et, temp = flood.drivers(c)
    return events(c, seep, level, rain, et, temp, L, inv, g)[0]


def main():
    cfg, _L, _inv, g = calibrate.setup()
    days, _, rain, *_ = flood.drivers(cfg)
    split = days.index("2026-01-01")
    out, rng = {}, np.random.default_rng(5)
    with ProcessPoolExecutor(5) as ex:
        real = dict(zip(WORLDS, ex.map(reality, WORLDS)))
        base = planned((1.5, 1.0, 1.0))
        log, _ = crew.simulate(base, g, rain, cfg, "model", split)
        fits = {}
        for n in WORLDS:
            pick = rng.choice(len(log), 150, replace=False)
            obs = [(log[i][0], log[i][1], float(np.clip(round((real[n][1][log[i]] + rng.normal(0, 0.15)) * 4) / 4, 0, 1))) for i in pick]
            fits[n] = calibrate.fit(obs, ex)
        plans = dict(zip(WORLDS, ex.map(planned, [fits[n][0] for n in WORLDS])))
    for n in WORLDS:
        run = lambda bs, p: crew.simulate(bs, g, rain, cfg, p, len(days), start=split, truth=real[n][0])[1]  # noqa: B023
        out[n] = {"fitted": fits[n][0], "error": round(fits[n][1], 2), "error_before": round(fits[n][2], 2), "before": run(base, "model"),
                  "after": run(plans[n], "model"), "rotation": run(base, "rotation"), "after_rain": run(base, "after_rain")}
        print(n, json.dumps(out[n]))
    (ROOT / "out/learning.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
