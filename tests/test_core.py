import math

import pytest

from vibtools import core

B6205 = core.PRESETS["SKF 6205"]


def test_6205_multiples():
    f = core.defect_frequencies(B6205, 60)  # 1 Hz shaft
    assert f["bpfo"] == pytest.approx(3.585, abs=0.01)
    assert f["bpfi"] == pytest.approx(5.415, abs=0.01)
    assert f["ftf"] == pytest.approx(0.398, abs=0.005)


@pytest.mark.parametrize(
    "v,group,foundation,zone",
    [(1.0, "group2", "rigid", "A"), (2.0, "group2", "rigid", "B"), (3.0, "group2", "rigid", "C"),
     (5.0, "group2", "rigid", "D"), (5.0, "group1", "flexible", "B"), (11.5, "group1", "flexible", "D")],
)
def test_iso_zones(v, group, foundation, zone):
    assert core.iso_zone(v, group, foundation)["zone"] == zone


def test_iso_boundary_is_inclusive_of_lower_zone():
    assert core.iso_zone(2.8, "group2", "rigid")["zone"] == "B"


def test_iso_rejects_bad_input():
    with pytest.raises(ValueError):
        core.iso_zone(1.0, "group3", "rigid")


def test_conversion_round_trip_and_known_value():
    # 10 mm/s at 100 Hz -> a = 2*pi*100*0.01 = 6.283 m/s2
    assert core.convert(10, "mm/s", "m/s2", 100) == pytest.approx(2 * math.pi, rel=1e-9)
    v = core.convert(core.convert(3.3, "um", "g", 50), "g", "um", 50)
    assert v == pytest.approx(3.3, rel=1e-9)


def test_match_peaks_finds_outer_race_family():
    f = core.defect_frequencies(B6205, 1750)
    peaks = [f["shaft_1x"], f["bpfo"] * 1.01, 2 * f["bpfo"], 3 * f["bpfo"] * 0.99, 900.0]
    out = core.match_peaks(peaks, B6205, 1750)
    top = out["findings"][0]
    assert top["family"] == "bpfo" and top["matched_peaks"] == 3 and top["confidence"] == "strong"
    assert out["unmatched"] == [900.0]


def test_bearing_validation():
    with pytest.raises(ValueError):
        core.defect_frequencies(core.Bearing(9, 40, 39), 1000)
