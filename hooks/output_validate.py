#!/usr/bin/env python3
"""Kuraka hook — output validator (SubagentStop).

Replaces the prose `verify-output` tail (each agent re-reading the 207-line
output-schemas.md at the end of EVERY phase) with a deterministic, zero-token
structural check on the subagent's final message. Conservative by design: it
checks only the universal contract (the `Confidence` line) plus the verdict
line for reviewer agents — the deep per-section schema stays documented in
output-schemas.md for humans and non-Claude platforms.

If a required marker is missing, exit 2 blocks the stop and feeds the missing
list back so the agent re-emits its final report once. Loop-guarded: it never
blocks the same agent twice (stop_hook_active / one-shot marker), and unknown
agent types always pass.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

REQUIRED: dict[str, list[str]] = {
    "po-analyst": ["Confidence"],
    "story-refiner": ["Confidence"],
    "architect-reviewer": ["Verdict:", "Confidence"],
    "code-reviewer": ["Verdict:", "Confidence"],
    "security-reviewer": ["Verdict:", "Confidence"],
    "migration-reviewer": ["Verdict:", "Confidence"],
    "backend-developer": ["Confidence"],
    "frontend-developer": ["Confidence"],
    "test-engineer": ["Confidence"],
    "e2e-tester": ["Confidence"],
    "deployment-verifier": ["Confidence"],
    "final-auditor": ["Confidence"],
    "pattern-detector": ["Confidence"],
}


HANDBACK_TOOL = "SubagentHandback"


def _final_report(transcript: Path) -> "tuple[str, bool]":
    """(text, delivered) of the SUBAGENT's own transcript.

    Newer Claude Code makes a subagent deliver its report through a
    `SubagentHandback` tool call (`input.message`), not as plain assistant
    text; the last such call is the report, and `delivered` is True. Without
    one, the last assistant text stands in for it (older harness)."""
    text, handback = "", None
    try:
        with transcript.open(encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj
                if not (obj.get("type") == "assistant" or msg.get("role") == "assistant"):
                    continue
                content = msg.get("content")
                if isinstance(content, str):
                    text = content
                elif isinstance(content, list):
                    parts = [c.get("text", "") for c in content
                             if isinstance(c, dict) and c.get("type") == "text"]
                    if parts:
                        text = "\n".join(parts)
                    for c in content:
                        if (isinstance(c, dict) and c.get("type") == "tool_use"
                                and c.get("name") == HANDBACK_TOOL):
                            m = (c.get("input") or {}).get("message")
                            if isinstance(m, str) and m.strip():
                                handback = m
    except Exception:
        return "", False
    return (handback, True) if handback is not None else (text, False)


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    if data.get("stop_hook_active"):
        return 0  # already continued once because of this hook — never loop

    agent = data.get("agent_type") or ""
    req = REQUIRED.get(agent)
    if not req:
        return 0

    proj = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd())
    if not (proj / "kuraka.config.yaml").is_file():
        return 0

    # The SUBAGENT's transcript. `transcript_path` is the parent session's: its
    # last assistant text is the orchestrator's, so validating it asked agents
    # for a Confidence line at every intermediate stop (editorial: 25 blocks
    # for 17 deliveries). It stays only as a fallback for older payloads.
    tp = data.get("agent_transcript_path") or data.get("transcript_path")
    if not tp:
        return 0
    text, delivered = _final_report(Path(tp))
    if not text and not data.get("agent_transcript_path"):
        text = str(data.get("last_assistant_message") or "")
    if not text:
        return 0  # cannot judge — never block blind

    # one-shot guard per kind of stop (belt and braces alongside
    # stop_hook_active): a nudge spent on a stop WITHOUT a delivered report must
    # not exempt the real delivery that comes later.
    agent_id = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("agent_id") or ""))
    marker = None
    if agent_id:
        marker = proj / ".claude" / "hooks" / f".ov-{agent_id}{'-hb' if delivered else ''}"
        if marker.is_file():
            return 0

    missing = [s for s in req if s not in text]
    if not missing:
        return 0

    if marker is not None:
        try:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("1")
        except Exception:
            pass
    sys.stderr.write(
        f"Kuraka output-validate hook: your final report is missing required "
        f"element(s): {', '.join(missing)}. Re-emit your COMPLETE final report "
        f"including them (contract: .claude/agents/contexts/output-schemas.md"
        f"#{agent}), then end your turn.\n"
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
