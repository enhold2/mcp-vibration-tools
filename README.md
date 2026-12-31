# vibration-tools (MCP server)

**Deterministic vibration-engineering calculators for AI assistants, exposed over the Model Context Protocol.**

Ask a general-purpose assistant for an inner-race defect frequency or an ISO severity limit and you may get a plausible number that is wrong. This server gives the assistant tools instead. The numbers come from code and tests, and the model does the reasoning and explaining.

| Tool | What it does |
|---|---|
| `bearing_defect_frequencies` | Shaft 1x, FTF, BPFO, BPFI and BSF from shaft speed and bearing geometry (or a known preset) |
| `iso10816_zone` | Classifies overall velocity (mm/s RMS) into ISO 10816-3 zones A–D, with boundaries and headroom |
| `convert_vibration` | Converts single-frequency RMS amplitude between g, m/s², mm/s and µm |
| `match_spectrum_peaks` | Labels measured peaks as shaft harmonics or bearing defect frequencies and ranks fault families by evidence |

It also provides one **resource** (`vibration://reference/iso10816-3`, the zone table) and one **prompt** (`diagnose_spectrum`, a guided diagnosis that chains the tools).

## Example

The user tells the assistant: *"Motor at 1750 rpm, SKF 6205 bearing. Spectrum peaks at 29.2, 58.5, 105.4, 209.0 and 313.1 Hz. What's going on?"*

The assistant calls `match_spectrum_peaks` and receives (abridged):

```json
{
  "peaks": [
    {"peak_hz": 29.2,  "match": "shaft_1x", "error_pct": 0.11},
    {"peak_hz": 105.4, "match": "bpfo",     "error_pct": 0.81},
    {"peak_hz": 209.0, "match": "bpfo x2",  "error_pct": 0.05},
    {"peak_hz": 313.1, "match": "bpfo x3",  "error_pct": 0.18},
    {"peak_hz": 58.5,  "match": "shaft_2x", "error_pct": 0.29}
  ],
  "findings": [
    {"family": "bpfo", "matched_peaks": 3, "confidence": "strong",
     "hint": "Outer-race defect frequency."},
    ...
  ]
}
```

From this, the assistant can say: three harmonics of BPFO point to an outer-race defect. It can suggest an envelope measurement to confirm it and quote the evidence peak by peak.

## Design decisions

- **Logic and protocol are separated.** `vibtools/core.py` is plain Python with unit tests. `vibtools/server.py` only describes the tools. The same calculations can run in a notebook, an API, or this server.
- **Tool errors guide the model.** Bad input (an unknown bearing, a ball larger than its pitch circle) comes back as a clear tool error that the assistant can act on, for example by asking the user for datasheet dimensions. It does not end as a generic crash.
- **No invented data.** Only one bearing preset is included (SKF 6205, whose geometry is widely published). Any other bearing needs its datasheet dimensions. A wrong preset would be worse than none.
- **Evidence-ranked findings.** A single matching peak can be coincidence, especially at high harmonics. A family with two or more matching harmonics is reported as strong evidence.
- **Standards are versioned.** The zone limits follow ISO 10816-3:2009, which has been revised as ISO 20816-3. The tool description says so, and the assistant is told to state its assumptions.

## Install and connect

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[test]"
pytest                        # 17 tests: core logic + a real MCP client in-process
```

**Claude Code:**

```bash
claude mcp add vibration-tools -- /absolute/path/to/.venv/bin/vibration-tools
```

**Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "vibration-tools": { "command": "/absolute/path/to/.venv/bin/vibration-tools" }
  }
}
```

Any MCP client that supports stdio servers works the same way.

## Tests

- `tests/test_core.py`:
  - 6205 defect-frequency multiples,
  - ISO zone edges,
  - unit conversion round trips,
  - peak matching with a decoy peak.
- `tests/test_server.py`: connects a real `mcp.Client` to the server in-process and checks
  - the tool list,
  - tool calls,
  - error reporting,
  - the resource and the prompt.

---

#### 한국어 요약

AI 비서가 진동 계산을 추측하지 않도록 계산을 도구로 제공하는 MCP 서버입니다. 제공하는 도구는 베어링 결함 주파수, ISO 10816-3 심각도 구역, 단위 변환, 스펙트럼 피크 판별입니다. 계산 로직과 MCP 서버를 분리했고, 실제 MCP 클라이언트로 호출하는 테스트까지 17개를 통과합니다. Claude Code와 Claude Desktop에 바로 연결할 수 있습니다.
