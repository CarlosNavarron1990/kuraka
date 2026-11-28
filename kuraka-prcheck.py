#!/usr/bin/env python3
"""kuraka-prcheck — mechanical check BEFORE asking for a human review (0 tokens).

Built from 400 PRs of one repo (2026-11): review rounds track PR size (0.14
rounds under 300 added lines, 2.0 over 3000), 60% of the observations of the
two worst PRs were about code written DURING the review, collisions with other
open PRs came up in 8 rounds of one PR, and reviewers kept finding framework
residue in the code. None of that needs a model to detect.

Checks:
  tamaño      added lines / files against a ceiling, and how many tickets the
              branch mixes (one PR, one concern)
  crecimiento growth since the review was first requested (`--marcar-revision`
              stores the snapshot): scope added with the PR open belongs in
              another PR
  restos      process residue in the ADDED lines or the PR description: plan /
              freeze / REQ references, orchestrator drafts, generator footers
  migraciones more than one alembic head
  choques     (--prs) files this branch shares with other OPEN PRs, via `gh`

Usage:
    kuraka-prcheck.py <root> [--base develop] [--max-lineas 3000] [--prs]
                             [--descripcion FILE] [--marcar-revision] [--estricto]

Exit 1 on a failing check (restos, migraciones; with --estricto also tamaño,
crecimiento and choques); warnings otherwise.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kuraka_common as kc  # noqa: E402

RESIDUE = [
    (re.compile(r"\bTEST-PLAN-[A-Za-z0-9]"), "cita un plan de tests del proceso"),
    (re.compile(r"\bSCHEMA-FROZEN\b|\bfreeze\s*§"), "cita el freeze de esquema"),
    (re.compile(r"\bRETRO-REQ-|\bREQ-\d{8}-"), "cita un REQ/RETRO del proceso"),
    (re.compile(r"Borrador del orquestador|orchestrator draft", re.I), "borrador del orquestador"),
    (re.compile(r"Generated with \[?Claude Code", re.I), "pie del generador"),
    (re.compile(r"docs/process/"), "ruta a documentos del proceso"),
]
TICKET_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9}-\d+)\b")


def git(root: Path, *args: str, timeout: int = 60) -> "tuple[int, str]":
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return r.returncode, r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def _preflight():
    spec = importlib.util.spec_from_file_location("kuraka_preflight_p", HERE / "kuraka-preflight.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def resolve_base(root: Path, cfg: dict, given: str) -> str:
    for cand in (given, cfg.get("workflow.base_branch", "")):
        if cand:
            for ref in (cand, f"origin/{cand}"):
                if git(root, "rev-parse", "--verify", "-q", ref)[0] == 0:
                    return ref
    rc, out = git(root, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    if rc == 0 and out.strip():
        return out.strip().replace("refs/remotes/", "")
    for ref in ("origin/develop", "develop", "origin/main", "main", "origin/master", "master"):
        if git(root, "rev-parse", "--verify", "-q", ref)[0] == 0:
            return ref
    return ""


def diff_stats(root: Path, mb: str, skip: tuple) -> "tuple[int, list[str]]":
    """(added lines, changed files) of the working tree against the merge base,
    untracked files included; process/framework paths are not product."""
    added, files = 0, []
    _, out = git(root, "diff", "--numstat", mb)
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and not parts[2].startswith(skip):
            files.append(parts[2])
            added += int(parts[0]) if parts[0].isdigit() else 0
    _, out = git(root, "ls-files", "--others", "--exclude-standard")
    for f in out.splitlines():
        if f and not f.startswith(skip):
            files.append(f)
            try:
                added += sum(1 for _ in (root / f).open(encoding="utf-8", errors="ignore"))
            except OSError:
                pass
    return added, sorted(set(files))


def added_lines(root: Path, mb: str, skip: tuple) -> "list[tuple[str, str]]":
    out_lines, current = [], ""
    _, out = git(root, "diff", "-U0", mb)
    for line in out.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
        elif line.startswith("+") and not line.startswith("+++") and current and not current.startswith(skip):
            out_lines.append((current, line[1:]))
    # a file git does not track yet is added in full
    _, out = git(root, "ls-files", "--others", "--exclude-standard")
    for f in out.splitlines():
        if not f or f.startswith(skip):
            continue
        try:
            if (root / f).stat().st_size > 2_000_000:
                continue
            for text in (root / f).read_text(encoding="utf-8", errors="ignore").splitlines():
                out_lines.append((f, text))
        except OSError:
            pass
    return out_lines


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(prog="kuraka-prcheck", description=__doc__.split("\n\n")[0])
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--base", default="")
    ap.add_argument("--max-lineas", type=int, default=0)
    ap.add_argument("--prs", action="store_true", help="consultar las PR abiertas con gh")
    ap.add_argument("--descripcion", default="", help="archivo con la descripción de la PR")
    ap.add_argument("--marcar-revision", action="store_true",
                    help="guardar el estado actual como el que se envió a revisión")
    ap.add_argument("--estricto", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).expanduser().resolve()
    pre = _preflight()
    try:
        cfg = pre.config_scalars((root / "kuraka.config.yaml").read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        cfg = {}
    docs_root = kc.config_docs_root(root).strip("/")
    skip = (docs_root + "/", ".claude/", ".agents/", ".codex/", ".cursor/")
    fails, warns, oks = [], [], []

    base = resolve_base(root, cfg, a.base)
    if not base:
        print("❌ no encontré la rama base (usá --base)", file=sys.stderr)
        return 2
    rc, mb = git(root, "merge-base", base, "HEAD")
    mb = mb.strip() if rc == 0 and mb.strip() else base
    _, branch = git(root, "rev-parse", "--abbrev-ref", "HEAD")
    branch = branch.strip()

    # 1. size and concerns
    added, files = diff_stats(root, mb, skip)
    ceiling = a.max_lineas or int(cfg.get("workflow.pr.max_lines", "0") or 0) or 3000
    _, subjects = git(root, "log", "--format=%s", f"{mb}..HEAD")
    tickets = sorted(set(TICKET_RE.findall(branch + "\n" + subjects)))
    msg = f"{added} líneas añadidas en {len(files)} archivo(s)"
    if added > ceiling:
        warns.append(("tamaño", f"{msg}: supera el tope de {ceiling}. Las PR de más de 3000 líneas "
                                "promedian 2 rondas de cambios pedidos; dividila por asunto antes de pedir revisión"))
    else:
        oks.append(f"tamaño: {msg} (tope {ceiling})")
    if len(tickets) > 1:
        warns.append(("tamaño", f"la rama mezcla {len(tickets)} tickets ({', '.join(tickets[:6])}): una PR, un asunto"))

    # 2. growth since the review was requested
    snap_p = root / docs_root / "checkpoints" / f"PRCHECK-{re.sub(r'[^A-Za-z0-9_.-]', '_', branch)}.json"
    snap = {}
    try:
        snap = json.loads(snap_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if a.marcar_revision:
        snap_p.parent.mkdir(parents=True, exist_ok=True)
        snap = {"marked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "lines": added, "files": files, "branch": branch}
        snap_p.write_text(json.dumps(snap, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        oks.append(f"revisión marcada: {added} líneas, {len(files)} archivos")
    elif snap.get("lines"):
        new_files = [f for f in files if f not in set(snap.get("files") or [])]
        grow = added - int(snap["lines"])
        pct = 100 * grow / max(1, int(snap["lines"]))
        if pct > 15 or len(new_files) > 5:
            warns.append(("crecimiento", f"desde que se pidió revisión la PR creció {grow:+d} líneas ({pct:+.0f}%) "
                                         f"y {len(new_files)} archivo(s) nuevo(s). El 60% de las observaciones de las "
                                         "PR con más rondas eran sobre código escrito durante la revisión: el alcance "
                                         "nuevo va en otra PR, y un arreglo es mínimo"))
        else:
            oks.append(f"crecimiento desde la revisión: {grow:+d} líneas ({pct:+.0f}%)")

    # 3. process residue in what the PR adds
    hits = []
    for path, text in added_lines(root, mb, skip):
        for rx, why in RESIDUE:
            if rx.search(text):
                hits.append(f"{path}: {why} — «{text.strip()[:90]}»")
                break
    if a.descripcion:
        try:
            for n, text in enumerate(Path(a.descripcion).read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                for rx, why in RESIDUE:
                    if rx.search(text):
                        hits.append(f"descripción:{n}: {why} — «{text.strip()[:90]}»")
                        break
        except OSError:
            warns.append(("restos", f"no pude leer {a.descripcion}"))
    if hits:
        fails.append(("restos", f"{len(hits)} resto(s) del proceso en lo que la PR añade:\n      " + "\n      ".join(hits[:12])))
    else:
        oks.append("restos del proceso: ninguno")

    # 4. migrations
    rep = pre.Report()
    pre.check_migrations(root, cfg, rep)
    for c in rep.checks:
        if c["status"] == pre.FAIL:
            fails.append(("migraciones", c["msg"]))
        elif c["status"] == pre.OK:
            oks.append(c["msg"])

    # 5. collisions with other open PRs
    if a.prs:
        if shutil.which("gh") is None:
            warns.append(("choques", "gh no está instalado: no pude mirar las PR abiertas"))
        else:
            try:
                r = subprocess.run(["gh", "pr", "list", "--state", "open", "--limit", "100",
                                    "--json", "number,title,headRefName,files"],
                                   cwd=root, capture_output=True, text=True, timeout=120)
                prs = json.loads(r.stdout or "[]") if r.returncode == 0 else None
            except (OSError, ValueError, subprocess.TimeoutExpired):
                prs = None
            if prs is None:
                warns.append(("choques", "gh no respondió: choques con otras PR sin comprobar"))
            else:
                mine, mroot = set(files), (cfg.get("architecture.paths.migrations_root") or "").strip("/")
                clash = []
                for pr in prs:
                    if pr.get("headRefName") == branch:
                        continue
                    theirs = {f.get("path") for f in pr.get("files") or []}
                    both = sorted(mine & theirs)
                    mig = bool(mroot) and any(f.startswith(mroot + "/") for f in mine) \
                        and any(str(f).startswith(mroot + "/") for f in theirs)
                    if both or mig:
                        clash.append(f"#{pr['number']} ({len(both)} archivo(s) en común"
                                     + (", también añade migraciones" if mig else "") + f"): {', '.join(both[:4])}")
                if clash:
                    warns.append(("choques", f"{len(clash)} PR abierta(s) tocan lo mismo:\n      " + "\n      ".join(clash[:10])))
                else:
                    oks.append(f"choques: ninguna de las {len(prs)} PR abiertas toca estos archivos")

    strict = {"tamaño", "crecimiento", "choques"} if a.estricto else set()
    for k, m in list(warns):
        if k in strict:
            fails.append((k, m))
            warns.remove((k, m))
    print(f"kuraka-prcheck · {branch} contra {base}")
    for m in oks:
        print(f"   ✓ {m}")
    for k, m in warns:
        print(f"   ⚠ [{k}] {m}")
    for k, m in fails:
        print(f"   ✗ [{k}] {m}")
    print("❌ no pidas revisión todavía" if fails else ("⚠️  revisá los avisos" if warns else "✅ lista para pedir revisión"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
