"""Per-run metrics derived from the saved transcripts and claude.json.

Why: with subagents running in the background, `claude -p --output-format json` reports
`num_turns`, `duration_ms` and `usage` for the *last segment* of the session only (the coordinator
is re-woken by subagent notifications). `total_cost_usd` and `modelUsage` are cumulative. So
turns and duration come from the transcripts and tokens from `modelUsage`, the same way for both
configurations.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


def _transcript_stats(path: Path) -> tuple[int, datetime | None, datetime | None, int]:
    """(assistant API turns, first timestamp, last timestamp, MCP tool calls) of one transcript."""
    ids, first, last, mcp_calls = set(), None, None, 0
    for line in path.open():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        ts = e.get("timestamp")
        if ts:
            t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            first = t if first is None or t < first else first
            last = t if last is None or t > last else last
        if e.get("type") == "assistant":
            msg = e.get("message") or {}
            ids.add(msg.get("id"))
            for c in msg.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name", "").startswith("mcp__"):
                    mcp_calls += 1
    return len(ids), first, last, mcp_calls


def derive(workdir: Path) -> dict:
    """Metrics for one run directory; empty dict if the transcript is missing."""
    workdir = Path(workdir)
    main = workdir / "transcript.jsonl"
    out: dict = {}
    if main.exists():
        turns_main, first, last, mcp_calls = _transcript_stats(main)
        sub_turns, n_sub = 0, 0
        for f in sorted((workdir / "transcript" / "subagents").glob("*.jsonl")):
            t, _, sub_last, sub_mcp = _transcript_stats(f)
            sub_turns += t
            mcp_calls += sub_mcp
            n_sub += 1
            if sub_last and (last is None or sub_last > last):
                last = sub_last
        out.update(
            turns_main=turns_main,
            turns_subagents=sub_turns,
            turns_total=turns_main + sub_turns,
            subagent_calls=n_sub,
            mcp_calls=mcp_calls,
            duration_s=round((last - first).total_seconds(), 1) if first and last else None,
        )
    cj = workdir / "claude.json"
    if cj.exists():
        try:
            data = json.loads(cj.read_text())
        except json.JSONDecodeError:
            data = {}
        mu = data.get("modelUsage") or {}
        if mu:
            out.update(
                input_tokens=sum(v.get("inputTokens", 0) for v in mu.values()),
                output_tokens=sum(v.get("outputTokens", 0) for v in mu.values()),
                cache_creation_tokens=sum(v.get("cacheCreationInputTokens", 0) for v in mu.values()),
                cache_read_tokens=sum(v.get("cacheReadInputTokens", 0) for v in mu.values()),
            )
        if "total_cost_usd" in data:
            out["cost_usd"] = data["total_cost_usd"]
    return out
