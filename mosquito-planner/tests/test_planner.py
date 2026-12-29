import sys
import tomllib
from pathlib import Path

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import crew
import flight
import flood
import habitat

CFG = tomllib.loads((ROOT / "config.toml").read_text())


def one(level=None, rain=None, dem=0.2, reach=0.2, store=0.0, seep=1.0, temp=28.0, n=80):
    a = lambda v, d: np.full(n, d, float) if v is None else np.array(v + [d] * (n - len(v)), float)
    return flood.run(np.array([dem]), np.array([reach]), np.array([store]), np.array([seep]), a(level, -0.3), a(rain, 0.0), np.full(n, 3.0), np.full(n, temp), CFG)[0]


def test_a_dike_blocks_the_lagoon_until_it_is_overtopped():
    dem = np.full((5, 9), 0.1)
    dem[:, 0], dem[:, 4] = -0.5, 0.8  # lagoon on the left, dike down the middle
    lagoon = np.zeros_like(dem, bool)
    lagoon[:, 0] = True
    r = habitat.reach_level(dem, lagoon)
    assert r[2, 2] == pytest.approx(0.1) and r[2, 7] == pytest.approx(0.8)
    dem[2, 4] = 0.3  # a gap in the dike
    assert habitat.reach_level(dem, lagoon)[2, 7] == pytest.approx(0.3)


def test_storage_is_depth_below_the_spill_point():
    dem = np.full((7, 7), 1.0)
    dem[3, 3], dem[0:3, 3] = 0.2, 0.9
    assert habitat.storage(dem)[3, 3] == pytest.approx(0.7)


@pytest.mark.parametrize("code,want", [("E2SS3Pd", "P"), ("PUBHx", "H"), ("PFO1Cd", "C"), ("E1ABL", "L"), ("", None)])
def test_regime(code, want):
    assert habitat.regime(code) == want


def test_nothing_hatches_without_water():
    assert one() == []


def test_high_water_that_drains_strands_the_larvae_but_a_hollow_keeps_them():
    lv = [-0.3] * 40 + [0.35] * 2
    (flat,) = one(lv)
    assert flat[1] == 40 and flat[4:] == ("dried", "tide")
    (hollow,) = one(lv, store=0.4)
    assert hollow[4] == "adult" and 6 <= hollow[3] - 40 <= 8


def test_rain_needs_a_hollow():
    rn = [0.0] * 40 + [120.0]
    assert one(rain=rn, reach=5, store=0.0) == []
    assert one(rain=rn, reach=5, store=0.3)[0][4:] == ("adult", "rain")


def test_heat_speeds_growth_and_cold_stops_it():
    g = CFG["growth"]
    assert flood.growth_per_day(30, g) > flood.growth_per_day(20, g) > flood.growth_per_day(14, g) > 0
    assert flood.growth_per_day(10, g) == 0


def test_planner_cannot_see_how_a_brood_ends():
    g = gpd.GeoDataFrame({"block": [0, 1], "marsh_ha": 1.0, "people": 100}, geometry=[box(0, 0, 1, 1), box(5, 0, 6, 1)], crs=26917)
    mk = lambda r0, r1: [crew.Brood(0, 40, 1.0, 50, r0, "rain"), crew.Brood(1, 40, 0.9, 50, r1, "rain")]
    a = crew.simulate(mk("adult", "dried"), g, np.zeros(60), CFG, "model", 60, stops=1)[0]
    b = crew.simulate(mk("dried", "adult"), g, np.zeros(60), CFG, "model", 60, stops=1)[0]
    assert a == b


def test_grading_uses_the_truth_not_the_plan():
    g = gpd.GeoDataFrame({"block": [0, 1], "marsh_ha": 1.0, "people": 100}, geometry=[box(0, 0, 1, 1), box(5, 0, 6, 1)], crs=26917)
    plan, truth = [crew.Brood(0, 40, 1.0, 50, "adult", "rain")], [crew.Brood(1, 40, 1.0, 50, "adult", "rain")]
    assert crew.simulate(plan, g, np.zeros(60), CFG, "model", 60)[1]["treated"] == 1
    assert crew.simulate(plan, g, np.zeros(60), CFG, "model", 60, truth=truth)[1]["treated"] == 0


def test_route_visits_everyone_and_is_shorter():
    p, s = np.random.default_rng(3).uniform(0, 1000, (12, 2)), np.zeros(2)
    order, m = crew.route(p, s)
    assert sorted(order) == list(range(12)) and m < np.hypot(*np.diff(np.vstack([s, p, s]), axis=0).T).sum()


def test_flight_covers_the_block_at_legal_height():
    area = box(0, 0, 150, 150)
    line, info = flight.flight_plan(area)
    assert info["altitude_m"] < 121.9 and area.difference(line.buffer(info["line_spacing_m"] * 0.75)).area < 1
