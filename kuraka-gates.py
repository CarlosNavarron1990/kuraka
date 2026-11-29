#!/usr/bin/env python3
"""kuraka-gates — run the project's gates and RECORD the result (0 tokens).

The gates are the commands kuraka.config.yaml declares (test / lint / typecheck
per workspace) plus `workflow.pre_review_cmd`, the project's own mechanical
checker. This script runs them unpiped and writes what it measured to
<docs_process_root>/checkpoints/GATES-<REQ>.json — exit codes included.

Why a script: in the first Directo cycle the session launched the independent
review with existing tests broken, and the reviewer spent its run reporting
them as BLOCKERs. A gate result the model declares is a claim; this is a
measurement. `kuraka-close` reads this file.

The cheap gates run first (lint, typecheck, the project checker) and a red one
stops the run BEFORE the test suites: a 32-minute suite launched with lint in
red is 32 minutes for a verdict that was already known (`--todo` runs all).
On green it also measures the session's context and says when to cut it.

Usage:
    kuraka-gates.py <root> --req REQ [--timeout N] [--solo test_cmd,lint_cmd] [--todo]

Exit 0 = every gate green · 1 = at least one red · 2 = nothing to run.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kuraka_common as kc  # noqa: E402


CUT_SESSION_TOKENS = 300_000  # above this, the review + validation turns cost more than a reload


def _preflight():
    spec = importlib.util.spec_from_file_location("kuraka_preflight_g", HERE / "kuraka-preflight.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def tree_fingerprint(pre, root: Path) -> str:
    """Hash of HEAD + the working-tree diff + untracked file names: tells
    whether the code changed after the gates ran."""
    parts = []
    for cmd in (["git", "rev-parse", "HEAD"], ["git", "diff", "HEAD"],
                ["git", "ls-files", "--others", "--exclude-standard"]):
        rc, out = pre.sh(cmd, root, timeout=60)
        parts.append(out if rc == 0 else "")
    return hashlib.sha256("\x00".join(parts).encode("utf-8", "replace")).hexdigest()[:16]


def gates_path(root: Path, req: str) -> Path:
    return root / kc.config_docs_root(root) / "checkpoints" / f"GATES-{req}.json"


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(prog="kuraka-gates", description=__doc__.split("\n\n")[0])
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--req", required=True)
    ap.add_argument("--timeout", type=int, default=0,
                    help="segundos por gate (por defecto workflow.gate_timeout del config, o 1800)")
    ap.add_argument("--todo", action="store_true", help="correr los tests aunque lint/typecheck estén en rojo")
    ap.add_argument("--solo", default="", help="lista separada por comas: test_cmd,lint_cmd,typecheck_cmd,pre_review_cmd")
    a = ap.parse_args(argv)
    root = Path(a.root).expanduser().resolve()
    cfg_p = root / "kuraka.config.yaml"
    if not cfg_p.is_file():
        print(f"❌ no hay kuraka.config.yaml en {root}", file=sys.stderr)
        return 2
    pre = _preflight()
    cfg = pre.config_scalars(cfg_p.read_text(encoding="utf-8", errors="ignore"))
    only = {x.strip() for x in a.solo.split(",") if x.strip()}
    todo = [(f"{side}.{kind}", cmd) for side, kind, cmd in pre.gate_commands(cfg)
            if not pre.is_placeholder(cmd) and (not only or kind in only)]
    extra = cfg.get("workflow.pre_review_cmd")
    if extra and not pre.is_placeholder(extra) and (not only or "pre_review_cmd" in only):
        todo.append(("workflow.pre_review_cmd", extra))
    if not todo:
        print("⚠️  ningún gate que correr (revisá stack.*.test_cmd / lint_cmd / typecheck_cmd)")
        return 2

    timeout = a.timeout or pre.gate_timeout(cfg, 1800)
    todo.sort(key=lambda g: g[0].endswith(".test_cmd"))  # stable: cheap gates first
    results = []
    for name, cmd in todo:
        if name.endswith(".test_cmd") and not a.todo and any(r["exit"] != 0 for r in results):
            results.append({"gate": name, "cmd": cmd, "exit": None, "seconds": 0, "tail": [],
                            "skipped": "un gate rápido está en rojo"})
            print(f"   – {name}  NO corrido: arreglá primero el gate en rojo  ({cmd})")
            continue
        t0 = time.time()
        rc, out = pre.sh(cmd, root, timeout=timeout)
        tail = [l for l in out.splitlines() if l.strip()][-8:]
        results.append({"gate": name, "cmd": cmd, "exit": rc,
                        "seconds": round(time.time() - t0, 1), "tail": tail})
        mark = "✓" if rc == 0 else "✗"
        print(f"   {mark} {name}  exit {rc}  ({results[-1]['seconds']}s)  {cmd}")
        if rc != 0:
            for l in tail[-4:]:
                print(f"       {l[:160]}")
    green = all(r["exit"] == 0 for r in results)
    record = {"req": a.req, "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "green": green, "partial": bool(only), "tree": tree_fingerprint(pre, root),
              "gates": results}
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
    ctx = kc.session_context(kc.session_transcripts([sid]))[0] if sid else 0
    if ctx:
        record["context_tokens"] = ctx
    out_p = gates_path(root, a.req)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(("✅ gates en verde" if green else "❌ hay gates en ROJO") + f" · {out_p.relative_to(root).as_posix()}")
    if green and ctx >= CUT_SESSION_TOKENS:
        print(f"✂  la sesión carga ~{ctx // 1000}K tokens y cada turno los relee. Buen punto de corte: "
              f"anotá en el REQ qué sigue (`## Estado`), y continuá en una sesión NUEVA con "
              f"`/kuraka-directo --continuar {a.req}`.")
    return 0 if green else 1


if __name__ == "__main__":
    sys.exit(main())
