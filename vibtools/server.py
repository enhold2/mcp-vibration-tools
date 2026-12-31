"""MCP server exposing vibration-engineering tools to AI assistants.

Run over stdio:
    python -m vibtools.server
"""

from __future__ import annotations

from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from . import core

server = MCPServer(
    name="vibration-tools",
    version="0.1.0",
    instructions=(
        "Deterministic calculators for machine-vibration analysis. Use them instead of "
        "estimating numbers: bearing defect frequencies, ISO 10816-3 severity zones, unit "
        "conversion, and labelling spectrum peaks. Always state the assumptions "
        "(machine group, foundation, bearing geometry) back to the user."
    ),
)


def _checked(fn, *args):
    """Run a core function; turn input errors into messages the model can act on.

    A plain exception would be reported to the client only as a generic crash.
    """
    try:
        return fn(*args)
    except ValueError as e:
        raise ToolError(str(e)) from e


def _bearing(
    preset: str | None,
    n_balls: int | None,
    ball_diameter_mm: float | None,
    pitch_diameter_mm: float | None,
    contact_angle_deg: float,
) -> core.Bearing:
    if preset:
        if preset not in core.PRESETS:
            raise ToolError(
                f"unknown preset {preset!r}; available: {sorted(core.PRESETS)}. "
                "Otherwise pass n_balls, ball_diameter_mm and pitch_diameter_mm."
            )
        return core.PRESETS[preset]
    if None in (n_balls, ball_diameter_mm, pitch_diameter_mm):
        raise ToolError("give a preset or all of n_balls, ball_diameter_mm, pitch_diameter_mm")
    b = core.Bearing(n_balls, ball_diameter_mm, pitch_diameter_mm, contact_angle_deg)
    _checked(b.validate)
    return b


BearingPreset = Annotated[
    str | None, Field(description="Known bearing, e.g. 'SKF 6205'. Omit to give dimensions.")
]
NBalls = Annotated[int | None, Field(description="Number of rolling elements")]
BallD = Annotated[float | None, Field(description="Rolling element diameter d [mm]")]
PitchD = Annotated[float | None, Field(description="Pitch diameter D [mm]")]
Angle = Annotated[float, Field(description="Contact angle [deg], 0 for deep-groove")]


@server.tool(title="Bearing defect frequencies")
def bearing_defect_frequencies(
    rpm: Annotated[float, Field(gt=0, description="Shaft speed [rpm]")],
    preset: BearingPreset = None,
    n_balls: NBalls = None,
    ball_diameter_mm: BallD = None,
    pitch_diameter_mm: PitchD = None,
    contact_angle_deg: Angle = 0.0,
) -> dict[str, float]:
    """Compute shaft 1x, FTF, BPFO, BPFI and BSF in Hz for a rolling-element bearing."""
    b = _bearing(preset, n_balls, ball_diameter_mm, pitch_diameter_mm, contact_angle_deg)
    freqs = _checked(core.defect_frequencies, b, rpm)
    return {k: round(v, 3) for k, v in freqs.items()}


@server.tool(title="ISO 10816-3 severity zone")
def iso10816_zone(
    velocity_rms_mm_s: Annotated[float, Field(ge=0, description="Overall velocity [mm/s RMS]")],
    machine_group: Annotated[
        Literal["group1", "group2"],
        Field(description="group1: 300 kW-50 MW; group2: 15-300 kW"),
    ],
    foundation: Literal["rigid", "flexible"],
) -> dict:
    """Classify overall vibration velocity into ISO 10816-3 zones A-D.

    Boundary values follow ISO 10816-3:2009; the standard has been revised as
    ISO 20816-3, so confirm against the current edition for acceptance tests.
    """
    return _checked(core.iso_zone, velocity_rms_mm_s, machine_group, foundation)


@server.tool(title="Convert vibration units")
def convert_vibration(
    value: Annotated[float, Field(description="RMS amplitude to convert")],
    from_unit: core.Unit,
    to_unit: core.Unit,
    frequency_hz: Annotated[float, Field(gt=0, description="Frequency of the component [Hz]")],
) -> dict[str, float | str]:
    """Convert a single-frequency RMS amplitude between g, m/s2, mm/s and um."""
    out = _checked(core.convert, value, from_unit, to_unit, frequency_hz)
    return {"value": round(out, 6), "unit": to_unit, "assumes": "single sinusoidal component"}


@server.tool(title="Label spectrum peaks")
def match_spectrum_peaks(
    peaks_hz: Annotated[list[float], Field(min_length=1, description="Peak frequencies [Hz]")],
    rpm: Annotated[float, Field(gt=0)],
    preset: BearingPreset = None,
    n_balls: NBalls = None,
    ball_diameter_mm: BallD = None,
    pitch_diameter_mm: PitchD = None,
    contact_angle_deg: Angle = 0.0,
    tolerance: Annotated[float, Field(gt=0, le=0.1, description="Relative, 0.03 = 3 %")] = 0.03,
) -> dict:
    """Match measured spectrum peaks to shaft harmonics and bearing defect frequencies.

    Returns each peak's label, a ranked list of fault families with the number
    of matching peaks, and peaks that match nothing.
    """
    b = _bearing(preset, n_balls, ball_diameter_mm, pitch_diameter_mm, contact_angle_deg)
    return _checked(core.match_peaks, peaks_hz, b, rpm, tolerance)


@server.resource(
    "vibration://reference/iso10816-3",
    title="ISO 10816-3 zone table",
    mime_type="text/markdown",
)
def iso_reference() -> str:
    """Zone boundaries used by iso10816_zone."""
    lines = ["| group | foundation | A/B | B/C | C/D |", "|---|---|---|---|---|"]
    for (g, f), (ab, bc, cd) in core.ISO_10816_3.items():
        lines.append(f"| {g} | {f} | {ab} | {bc} | {cd} |")
    lines.append("\nValues in mm/s RMS (ISO 10816-3:2009). Revised as ISO 20816-3.")
    return "\n".join(lines)


@server.prompt(title="Diagnose from a spectrum")
def diagnose_spectrum(machine: str, rpm: str, peaks_hz: str) -> str:
    """Guided diagnosis using the tools above."""
    return (
        f"Machine: {machine}. Shaft speed: {rpm} rpm. Spectrum peaks (Hz): {peaks_hz}.\n"
        "1. Call match_spectrum_peaks with these peaks (ask for the bearing if unknown).\n"
        "2. If an overall velocity is available, call iso10816_zone.\n"
        "3. Report the most likely fault family, the evidence (which peaks matched), "
        "what to check on site, and what data would confirm it. Do not invent numbers."
    )


def main() -> None:
    server.run()  # stdio


if __name__ == "__main__":
    main()
