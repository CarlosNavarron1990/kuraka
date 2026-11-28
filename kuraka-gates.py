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

Usage:
    kuraka-gates.py <root> --req REQ [--timeout 1800] [--solo test_cmd,lint_cmd]

Exit 0 = every gate green · 1 = at least one red · 2 = nothing to run.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kuraka_common as kc  # noqa: E402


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
    ap.add_argument("--timeout", type=int, default=1800, help="segundos por gate")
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

    results = []
    for name, cmd in todo:
        t0 = time.time()
        rc, out = pre.sh(cmd, root, timeout=a.timeout)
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
    out_p = gates_path(root, a.req)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(("✅ gates en verde" if green else "❌ hay gates en ROJO") + f" · {out_p.relative_to(root).as_posix()}")
    return 0 if green else 1


if __name__ == "__main__":
    sys.exit(main())
