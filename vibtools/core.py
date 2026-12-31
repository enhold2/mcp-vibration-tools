"""Pure vibration-engineering calculations used by the MCP tools.

Kept free of any MCP dependency so the logic can be unit-tested and reused.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

G = 9.80665  # m/s^2 per g

# ---------------------------------------------------------------- bearings


@dataclass(frozen=True)
class Bearing:
    n_balls: int
    ball_diameter_mm: float
    pitch_diameter_mm: float
    contact_angle_deg: float = 0.0

    def validate(self) -> None:
        if self.n_balls < 3:
            raise ValueError("n_balls must be at least 3")
        if not 0 < self.ball_diameter_mm < self.pitch_diameter_mm:
            raise ValueError("ball_diameter_mm must be > 0 and smaller than pitch_diameter_mm")
        if not 0 <= self.contact_angle_deg < 90:
            raise ValueError("contact_angle_deg must be in [0, 90)")


# Only geometries we can vouch for. Anything else: pass dimensions explicitly
# from the manufacturer's datasheet.
PRESETS: dict[str, Bearing] = {
    "SKF 6205": Bearing(n_balls=9, ball_diameter_mm=7.94, pitch_diameter_mm=39.04),
}


def defect_frequencies(bearing: Bearing, rpm: float) -> dict[str, float]:
    """FTF, BPFO, BPFI, BSF (Hz) for a stationary outer race."""
    bearing.validate()
    if rpm <= 0:
        raise ValueError("rpm must be positive")
    fr = rpm / 60.0
    r = bearing.ball_diameter_mm / bearing.pitch_diameter_mm * math.cos(
        math.radians(bearing.contact_angle_deg)
    )
    n = bearing.n_balls
    return {
        "shaft_1x": fr,
        "ftf": fr / 2 * (1 - r),
        "bpfo": n * fr / 2 * (1 - r),
        "bpfi": n * fr / 2 * (1 + r),
        "bsf": bearing.pitch_diameter_mm / (2 * bearing.ball_diameter_mm) * fr * (1 - r**2),
    }


# ------------------------------------------------------- severity (ISO 10816-3)

MachineGroup = Literal["group1", "group2"]
Foundation = Literal["rigid", "flexible"]

# Zone boundaries A/B, B/C, C/D in mm/s RMS (ISO 10816-3:2009, Table A.1/A.2).
ISO_10816_3: dict[tuple[str, str], tuple[float, float, float]] = {
    ("group1", "rigid"): (2.3, 4.5, 7.1),
    ("group1", "flexible"): (3.5, 7.1, 11.0),
    ("group2", "rigid"): (1.4, 2.8, 4.5),
    ("group2", "flexible"): (2.3, 4.5, 7.1),
}

ZONE_MEANING = {
    "A": "Typical of newly commissioned machines.",
    "B": "Acceptable for unrestricted long-term operation.",
    "C": "Unsatisfactory for long-term continuous operation; plan corrective action.",
    "D": "Severe enough to cause damage; act immediately.",
}


def iso_zone(velocity_rms_mm_s: float, group: str, foundation: str) -> dict:
    if velocity_rms_mm_s < 0:
        raise ValueError("velocity must be >= 0")
    key = (group, foundation)
    if key not in ISO_10816_3:
        raise ValueError("group must be 'group1' or 'group2'; foundation 'rigid' or 'flexible'")
    ab, bc, cd = ISO_10816_3[key]
    zone = "A" if velocity_rms_mm_s <= ab else "B" if velocity_rms_mm_s <= bc else (
        "C" if velocity_rms_mm_s <= cd else "D"
    )
    return {
        "zone": zone,
        "meaning": ZONE_MEANING[zone],
        "boundaries_mm_s": {"A/B": ab, "B/C": bc, "C/D": cd},
        "headroom_to_next_zone_mm_s": round(
            {"A": ab, "B": bc, "C": cd, "D": math.inf}[zone] - velocity_rms_mm_s, 3
        ) if zone != "D" else None,
    }


# ------------------------------------------------------------- unit conversion

Unit = Literal["g", "m/s2", "mm/s", "um"]


def convert(value: float, from_unit: str, to_unit: str, frequency_hz: float) -> float:
    """Convert a single-frequency (sinusoidal) RMS amplitude between quantities.

    acceleration a [m/s^2] = 2*pi*f * velocity v [m/s] = (2*pi*f)^2 * displacement d [m]
    """
    if frequency_hz <= 0:
        raise ValueError("frequency_hz must be positive")
    w = 2 * math.pi * frequency_hz
    to_si = {  # -> displacement in metres
        "g": lambda x: x * G / w**2,
        "m/s2": lambda x: x / w**2,
        "mm/s": lambda x: x / 1000 / w,
        "um": lambda x: x / 1e6,
    }
    from_si = {
        "g": lambda d: d * w**2 / G,
        "m/s2": lambda d: d * w**2,
        "mm/s": lambda d: d * w * 1000,
        "um": lambda d: d * 1e6,
    }
    if from_unit not in to_si or to_unit not in from_si:
        raise ValueError(f"units must be one of {sorted(to_si)}")
    return from_si[to_unit](to_si[from_unit](value))


# ------------------------------------------------------------ peak matching

_HINTS = {
    "shaft_1x": "1x running speed: unbalance, bent shaft or eccentricity (check phase).",
    "shaft_2x": "2x running speed: misalignment, especially with high axial vibration.",
    "shaft_3x": "3x running speed: misalignment or looseness.",
    "bpfo": "Outer-race defect frequency.",
    "bpfi": "Inner-race defect frequency (look for 1x sidebands).",
    "bsf_2x": "Rolling-element defect (2x ball spin; look for cage sidebands).",
    "ftf": "Cage frequency: cage wear or damage.",
}


def match_peaks(
    peaks_hz: list[float], bearing: Bearing, rpm: float, tolerance: float = 0.03
) -> dict:
    """Label each measured peak with the closest characteristic frequency/harmonic.

    tolerance is relative (0.03 = +/-3 %) to absorb rolling-element slip and
    speed uncertainty.
    """
    if not 0 < tolerance <= 0.1:
        raise ValueError("tolerance must be in (0, 0.1]")
    f = defect_frequencies(bearing, rpm)
    targets = {
        "shaft_1x": f["shaft_1x"],
        "shaft_2x": 2 * f["shaft_1x"],
        "shaft_3x": 3 * f["shaft_1x"],
        "ftf": f["ftf"],
        "bpfo": f["bpfo"],
        "bpfi": f["bpfi"],
        "bsf_2x": 2 * f["bsf"],
    }
    matches = []
    for p in peaks_hz:
        best = None
        for name, base in targets.items():
            for h in range(1, 6):
                if name.startswith("shaft") and h > 1:
                    continue  # shaft harmonics are already explicit targets
                expected = base * h
                err = abs(p - expected) / expected
                if err <= tolerance and (best is None or err < best[2]):
                    best = (name, h, err, expected)
        if best:
            name, h, err, expected = best
            matches.append({
                "peak_hz": p,
                "match": name if h == 1 else f"{name} x{h}",
                "expected_hz": round(expected, 2),
                "error_pct": round(err * 100, 2),
            })
        else:
            matches.append({"peak_hz": p, "match": None, "expected_hz": None, "error_pct": None})

    families: dict[str, int] = {}
    for m in matches:
        if m["match"]:
            fam = m["match"].split(" x")[0]
            families[fam] = families.get(fam, 0) + 1
    # Rank by number of matched peaks; bearing families with >=2 harmonics are
    # much stronger evidence than a single coincidental match.
    ranked = sorted(families.items(), key=lambda kv: -kv[1])
    findings = [
        {
            "family": fam,
            "matched_peaks": n,
            "hint": _HINTS[fam],
            "confidence": "strong" if n >= 2 else "weak (single peak)",
        }
        for fam, n in ranked
    ]
    return {
        "characteristic_hz": {k: round(v, 2) for k, v in targets.items()},
        "peaks": matches,
        "findings": findings,
        "unmatched": [m["peak_hz"] for m in matches if m["match"] is None],
    }
