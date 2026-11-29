#!/usr/bin/env python3
"""Kuraka hook — orchestrator write guard (PreToolUse, matchers: Write|Edit|
MultiEdit|NotebookEdit and Bash).

Makes the hard invariant of skills/kuraka.md §Orchestrator constraint
structurally impossible instead of prose-enforced: the ORCHESTRATOR (the main
session — no agent_id in the hook input) never writes source files under the
project's configured code roots (backend_root / frontend_root / tests_root /
migrations_root). Implementation must route through backend-developer /
frontend-developer. Subagent writes pass through untouched (their own
tools/disallowedTools govern them), as do docs/config/.claude writes.

One-shot escape hatch for the documented, USER-APPROVED exception (≤5 LOC
post-review fix, kuraka-policies §Rate-limit): create the marker file
`.claude/hooks/ALLOW-ORCH-WRITE`; the hook consumes it and allows exactly one
write.

Standing exception for the USER-SELECTED **Ultra Ahorro** mode
(skills/kuraka-ahorro.md), where the main session IS the implementer: a write is
allowed when an active scope declaration in `.claude/ultra-ahorro/<cycle>.json`
names exactly this file. The first such write binds the cycle to the calling
session (`<cycle>.owner`, created O_EXCL from the real hook payload), so a second
session never inherits it; any status other than `active` revokes it at once.
The exception is per file and per session — never a global allow-file — and it
does not extend to shell writes, which the mode reviews in the final diff.

Standing exception for the USER-SELECTED **Directo** mode
(skills/kuraka-directo.md), where the main session implements the whole change
and one reviewer subagent checks the diff: any write under the code roots is
allowed while `.claude/directo/<REQ>.json` declares an `active` cycle bound to
the calling session (same O_EXCL owner binding). It is per session, not per
file — the mode's scope is a requirement, not a file list — and a status other
than `active` revokes it at once.

A Directo cycle may continue in a SECOND session (a long cycle is cut after
its gates to stop re-reading 600K of context per turn): the new session re-runs
`kuraka-preflight.py --req <REQ>`, which appends it to the PREFLIGHT's
`sessions`, and the guard accepts every session listed there.

**Shell writes.** The same decision applies to a Bash command that WRITES under
a code root: a redirection (`> file`, `>> file`, `tee file`), `sed -i` /
`perl -pi`, `cp` / `mv` into the root, or an inline script that opens a file
for writing. Detection is static and deliberately narrow (it follows `cd` and
resolves literal paths; it does not execute anything) — a command it cannot
read is allowed. It exists because of one measurement: a Directo cycle wrote
70 of its 74 code edits through Bash, so the guard above saw four of them.

Fail-open: no kuraka.config.yaml, or no roots configured -> exit 0.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

CYCLE_RE = re.compile(r"REQ-\d{8}-AHORRO-[A-Za-z0-9_-]{1,32}")


def _ultra_ahorro_allows(proj: Path, target: str, session: str) -> bool:
    """True when an ACTIVE Ultra Ahorro cycle owned by `session` declares
    `target` (an absolute, symlink-resolved path) in its allowed_files."""
    if not session:
        return False  # no verified session identity -> no exception
    root = proj / ".claude" / "ultra-ahorro"
    if not root.is_dir():
        return False
    for decl in sorted(root.glob("*.json")):
        try:
            state = json.loads(decl.read_text(encoding="utf-8"))
        except Exception:
            continue  # corrupt declaration grants nothing
        cycle = state.get("cycle_id")
        if (state.get("mode") != "ultra-ahorro" or state.get("status") != "active"
                or cycle != decl.stem or not CYCLE_RE.fullmatch(str(cycle))):
            continue
        allowed = state.get("allowed_files")
        if not isinstance(allowed, list):
            continue
        for entry in allowed:
            if (not isinstance(entry, str) or not entry or os.path.isabs(entry)
                    or ".." in entry.replace(os.sep, "/").split("/")):
                continue  # a malformed entry is ignored, never expanded
            if os.path.realpath(os.path.join(proj, entry)) != target:
                continue
            owner = root / f"{cycle}.owner"
            try:  # bind the cycle to the first session that actually writes
                fd = os.open(owner, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump({"session_id": session}, fh)
                return True
            except FileExistsError:
                try:
                    bound = json.loads(owner.read_text(encoding="utf-8"))
                except Exception:
                    return False
                return bound.get("session_id") == session
            except OSError:
                return False
    return False


DIRECTO_RE = re.compile(r"REQ-(?:LITE-)?\d{8}-[A-Za-z0-9_.-]{1,80}")


def _bind(owner: Path, session: str) -> bool:
    """Bind a cycle to the first session that writes; True if `session` owns it."""
    try:
        fd = os.open(owner, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"session_id": session}, fh)
        return True
    except FileExistsError:
        try:
            return json.loads(owner.read_text(encoding="utf-8")).get("session_id") == session
        except Exception:
            return False
    except OSError:
        return False


def _docs_root(cfg: str) -> str:
    m = re.search(r"^\s*docs_process_root:\s*\"?([^\"\n#]+?)\"?\s*$", cfg, re.M)
    return (m.group(1).strip().strip("/") if m else "") or "docs/process"


def _directo_allows(proj: Path, session: str, cfg: str = "") -> "bool | str":
    """True when an ACTIVE Directo cycle is bound to `session` AND was opened
    with kuraka-preflight. An active cycle with no PREFLIGHT returns the string
    "no-preflight": the first Directo cycle ran its preflight 22 minutes into
    the work, with no test baseline, so the close under-counted its cost and
    nobody knew what was already red."""
    if not session:
        return False
    root = proj / ".claude" / "directo"
    if not root.is_dir():
        return False
    pending = False
    for decl in sorted(root.glob("*.json")):
        try:
            state = json.loads(decl.read_text(encoding="utf-8"))
        except Exception:
            continue
        cycle = state.get("cycle_id")
        if (state.get("mode") != "directo" or state.get("status") != "active"
                or cycle != decl.stem or not DIRECTO_RE.fullmatch(str(cycle))):
            continue
        if not (proj / _docs_root(cfg) / "checkpoints" / f"PREFLIGHT-{cycle}.json").is_file():
            pending = True
            continue
        pre = proj / _docs_root(cfg) / "checkpoints" / f"PREFLIGHT-{cycle}.json"
        if _bind(root / f"{cycle}.owner", session):
            return True
        try:  # a later session that re-ran the preflight continues the cycle
            if session in (json.loads(pre.read_text(encoding="utf-8")).get("sessions") or []):
                return True
        except Exception:
            pass
    return "no-preflight" if pending else False


_TOK = r"""("[^"\n]*"|'[^'\n]*'|[^\s;&|()<>"']+)"""
_CD_RE = re.compile(r"(?:^|[;&|\n(]|&&|\|\|)\s*cd\s+" + _TOK)
_REDIR_RE = re.compile(r"(?<![0-9&<>=\-])>>?\s*" + _TOK)
_TEE_RE = re.compile(r"\btee\s+(?:-a\s+|--append\s+)?" + _TOK)
_INPLACE_RE = re.compile(r"\b(?:sed\s+(?:-[A-Za-z]*\s+)*-[A-Za-z]*i|perl\s+(?:-[A-Za-z]*\s+)*-[A-Za-z]*i|cp|mv)\b([^;&|\n]*)")
_OPEN_W_RE = re.compile(r"""open\(\s*(?:r|f)?(["'])([^"'\n]+)\1\s*,\s*(?:mode\s*=\s*)?["'][wax]""")
_SCRIPT_WRITE_RE = re.compile(r"""open\([^)\n]*,\s*(?:mode\s*=\s*)?["'][wax]|\.write_text\(|\.write_bytes\(|writeFileSync\(|appendFileSync\(""")
_LITERAL_RE = re.compile(r"""(["'])([A-Za-z0-9_./@+\- ]{3,200})\1""")


def _expand(tok: str, proj: Path) -> str:
    tok = tok.strip()
    if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in "\"'":
        tok = tok[1:-1]
    for var in ("$CLAUDE_PROJECT_DIR", "${CLAUDE_PROJECT_DIR}", "$PWD", "${PWD}"):
        tok = tok.replace(var, str(proj))
    return tok


def bash_write_targets(cmd: str, proj: Path, cwd: Path) -> "list[str]":
    """Absolute paths a shell command writes, as far as its TEXT shows.
    Follows `cd` in order; a token with an unexpanded variable is skipped."""
    events = []  # (pos, kind, token)
    for m in _CD_RE.finditer(cmd):
        events.append((m.start(), "cd", m.group(1)))
    for rx in (_REDIR_RE, _TEE_RE):
        for m in rx.finditer(cmd):
            events.append((m.start(), "w", m.group(1)))
    for m in _INPLACE_RE.finditer(cmd):
        for t in re.findall(_TOK, m.group(1)):
            if not t.startswith("-"):
                events.append((m.start(), "w", t))
    for m in _OPEN_W_RE.finditer(cmd):
        events.append((m.start(), "w", m.group(2)))
    if _SCRIPT_WRITE_RE.search(cmd) and not _OPEN_W_RE.search(cmd):
        # the script writes to a path held in a variable: every literal that
        # names an existing file is a candidate
        for m in _LITERAL_RE.finditer(cmd):
            if "/" in m.group(2) or "." in m.group(2):
                events.append((m.start(), "lit", m.group(2)))
    base, out = cwd, []
    for _, kind, tok in sorted(events, key=lambda e: e[0]):
        tok = _expand(tok, proj)
        if not tok or "$" in tok or "`" in tok or tok.startswith(("&", "/dev/")):
            continue
        path = Path(tok) if os.path.isabs(tok) else base / tok
        if kind == "cd":
            base = path
        elif kind == "w" or path.is_file():
            out.append(os.path.abspath(path))
    return out


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    if data.get("agent_id") or data.get("agent_type"):
        return 0  # a subagent is writing — governed by its own tool config

    proj = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd())
    ti = data.get("tool_input") or {}
    via_shell = False
    if data.get("tool_name") == "Bash" or (ti.get("command") and not ti.get("file_path")):
        via_shell = True
        try:
            fps = bash_write_targets(str(ti.get("command") or ""), proj, Path(data.get("cwd") or proj))
        except Exception:
            return 0
    else:
        fps = [ti.get("file_path") or ti.get("notebook_path") or ""]
    fps = [f for f in fps if f]
    if not fps:
        return 0

    config = proj / "kuraka.config.yaml"
    if not config.is_file():
        return 0
    try:
        cfg = config.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return 0

    roots = []
    for m in re.finditer(
            r"^\s*(?:backend_root|frontend_root|tests_root|migrations_root):"
            r"\s*\"?([^\"\n#]+?)\"?\s*$", cfg, re.M):
        r = m.group(1).strip().strip("/")
        if r and r != ".":
            roots.append(r)
    if not roots:
        return 0

    hits = []  # (file, rel, root) of every target under a code root
    for fp in fps:
        try:
            rel = os.path.relpath(os.path.abspath(fp), proj).replace(os.sep, "/")
        except Exception:
            continue
        if rel.startswith(".."):
            continue  # outside the project — not ours to police
        root = next((r for r in roots if rel == r or rel.startswith(r + "/")), None)
        if root:
            hits.append((fp, rel, root))
    if not hits:
        return 0
    fp, rel, hit = hits[0]

    session = str(data.get("session_id") or "")
    try:
        if all(_ultra_ahorro_allows(Path(os.path.realpath(proj)), os.path.realpath(f), session)
               for f, _, _ in hits):
            return 0  # user-selected Ultra Ahorro: declared file(s), bound session
    except Exception:
        return 0
    directo = _directo_allows(Path(os.path.realpath(proj)), str(data.get("session_id") or ""), cfg)
    if directo is True:
        return 0  # user-selected Directo: the session is the implementer
    if directo == "no-preflight":
        sys.stderr.write(
            f"BLOCKED by Kuraka orchestrator-guard hook: the Directo cycle is declared but "
            f"not OPENED — run `python3 \"$KURAKA_VAULT/kuraka-preflight.py\" <project-root> "
            f"--req <REQ> --mode directo --size <S|M|L> --tests` first (skills/kuraka-directo.md "
            f"§0). It records the session and the test baseline; code is written after it.\n")
        return 2

    marker = proj / ".claude" / "hooks" / "ALLOW-ORCH-WRITE"
    if marker.is_file():
        try:
            marker.unlink()
        except Exception:
            pass
        return 0  # one user-approved exception consumed

    if via_shell:
        sys.stderr.write(
            f"(This Bash command writes `{rel}` — a shell write under a code root is the same "
            f"write as an Edit. If the command does NOT write there, say so to the user: the "
            f"detection is static.)\n")
    sys.stderr.write(
        f"BLOCKED by Kuraka orchestrator-guard hook: `{rel}` is under the code root "
        f"`{hit}/`, and the ORCHESTRATOR never writes source files — all "
        f"implementation routes through `backend-developer` / `frontend-developer` "
        f"(skills/kuraka.md §Orchestrator constraint; editing docs/, .claude/ and "
        f"process artifacts stays allowed).\n"
        f"If this is the documented USER-APPROVED exception (≤5 LOC precise fix, "
        f"announced first — kuraka-policies §Rate-limit), have the user approve and "
        f"run: touch .claude/hooks/ALLOW-ORCH-WRITE  (allows exactly ONE write, then "
        f"a mandatory re-review by the owning agent).\n"
    )
    if (proj / ".claude" / "ultra-ahorro").is_dir():
        sys.stderr.write(
            f"Ultra Ahorro is in use in this project but `{rel}` is NOT in the "
            f"active cycle's allowed_files (or the cycle is closed/aborted, or "
            f"bound to another session). Widening the scope means updating the "
            f"declaration AND re-checking eligibility — skills/kuraka-ahorro.md "
            f"§2; if the new surface breaks a criterion, leave the mode.\n"
        )
    return 2


if __name__ == "__main__":
    sys.exit(main())
