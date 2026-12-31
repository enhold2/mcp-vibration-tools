"""End-to-end tests through a real MCP client connected in-process."""

import json

import pytest
from mcp import Client

from vibtools.server import server

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _payload(result):
    if result.structured_content is not None:
        sc = result.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    return json.loads(result.content[0].text)


async def test_lists_all_tools():
    async with Client(server) as client:
        names = {t.name for t in (await client.list_tools()).tools}
    assert names == {"bearing_defect_frequencies", "iso10816_zone", "convert_vibration",
                     "match_spectrum_peaks"}


async def test_call_bearing_tool_with_preset():
    async with Client(server) as client:
        res = await client.call_tool("bearing_defect_frequencies", {"rpm": 1750, "preset": "SKF 6205"})
    assert not res.is_error
    assert _payload(res)["bpfo"] == pytest.approx(104.56, abs=0.05)


async def test_iso_tool():
    async with Client(server) as client:
        res = await client.call_tool(
            "iso10816_zone", {"velocity_rms_mm_s": 3.2, "machine_group": "group2", "foundation": "rigid"})
    assert _payload(res)["zone"] == "C"


async def test_invalid_input_is_reported_as_tool_error():
    async with Client(server) as client:
        res = await client.call_tool("bearing_defect_frequencies", {"rpm": 1750, "preset": "XYZ 999"})
    assert res.is_error
    assert "unknown preset" in res.content[0].text


async def test_resource_and_prompt():
    async with Client(server) as client:
        res = await client.read_resource("vibration://reference/iso10816-3")
        prompts = {p.name for p in (await client.list_prompts()).prompts}
    assert "group2" in res.contents[0].text
    assert "diagnose_spectrum" in prompts
