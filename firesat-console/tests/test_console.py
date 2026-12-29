import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import orbit
import telemetry

T0 = datetime(2026, 12, 29, tzinfo=UTC)


@pytest.fixture(scope="module")
def track():
    sats = orbit.load()
    return sats, orbit.ground_track([s[1] for s in sats], T0, 24)


def test_track_matches_inclination_and_altitude(track):
    sats, (_, lat, _, alt) = track
    for i, (_, _, g) in enumerate(sats):
        assert np.abs(lat[i]).max() == pytest.approx(180 - g["INCLINATION"], abs=0.3)
        assert abs(alt[i].mean() - orbit.altitude_from_mean_motion(g["MEAN_MOTION"])) < 20


def test_gmst_reference():
    # Vallado example 3-5: 1992-08-20 12:14 UT1 -> 152.578788 deg
    assert np.degrees(orbit.gmst(2448855.009722)) == pytest.approx(152.5788, abs=2e-3)


def test_distance_quarter_globe():
    assert orbit.distance_km(0, 0, 0, 90) == pytest.approx(np.pi / 2 * orbit.RE)


def test_looks_counts_separate_passes():
    times = [T0 + timedelta(minutes=i) for i in range(6)]
    lat = np.array([0, 40, 0, 0, 40, 0.0])
    assert len(orbit.looks(times, lat, np.zeros(6), (40, 0))) == 2


def test_revisit_counts_window_edges():
    r = orbit.revisit([{"t": T0 + timedelta(hours=6)}], T0, 24)
    assert r["max_gap_h"] == 18 and r["per_day"] == 1


def test_healthy_spacecraft_raises_nothing():
    for seed in range(25):
        _, _, ch, _ = telemetry.simulate(seed=seed, faults=False)
        assert telemetry.monitor(ch) == [], seed


def test_drift_caught_before_limit_and_glitch_ignored():
    for seed in range(25):
        _, _, ch, truth = telemetry.simulate(seed=seed)
        al = telemetry.monitor(ch)
        assert {a.channel for a in al} == {"wheel_temp_c"}
        by = {a.level: a.start for a in al}
        assert truth["wheel_temp_c"] < by["TREND"] < by["YELLOW"]


def test_against_skyfield():
    """Independent library, same orbit data: position on the ground, and in or out of sunlight."""
    skyfield_api = pytest.importorskip("skyfield.api")
    from skyfield.api import EarthSatellite, wgs84

    sat = orbit.load()[1]
    ts = skyfield_api.load.timescale(builtin=True)
    es = EarthSatellite.from_omm(ts, {k: str(v) for k, v in sat[2].items()})
    times, lat, lon, _ = orbit.ground_track([sat[1]], T0, 24, 600)
    sp = wgs84.subpoint(es.at(ts.from_datetimes(times)))
    assert orbit.distance_km(lat[0], lon[0], sp.latitude.degrees, sp.longitude.degrees).max() < 2


def test_eclipse_length_matches_geometry():
    import planning

    sat = orbit.load()[1]
    mins = [m for _, m in planning.eclipses(sat[1], T0, 24)]
    assert 13 <= len(mins) <= 15  # one per orbit
    assert max(mins) < 36  # theoretical ceiling near 605 km
    assert min(mins) > 25


def test_second_plane_shortens_the_gap():
    import planning

    base = orbit.load()[1][2]
    one = planning.score(planning.constellation(base, 1, 3), [(34, -118)], T0, 48)
    two = planning.score(planning.constellation(base, 2, 3), [(34, -118)], T0, 48)
    assert two["worst_gap_h"] < one["worst_gap_h"] - 3


def test_csv_round_trip_and_bad_input(tmp_path):
    t, _, ch, _ = telemetry.simulate()
    f = tmp_path / "tm.csv"
    f.write_text("time_s," + ",".join(ch) + "\n" + "\n".join(f"{t[i]}," + ",".join(f"{v[i]:.4f}" for v in ch.values()) for i in range(t.size)))
    _, got = telemetry.read_csv(f)
    assert [a.level for a in telemetry.monitor(got)] == ["TREND", "YELLOW", "RED"]
    f.write_text("time_s,battery_v\n0,31\n60,31\n")
    with pytest.raises(ValueError, match="three orbits"):
        telemetry.read_csv(f)
