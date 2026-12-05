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
It also measures the session's context and says when to cut it.

Before any suite starts it checks the project's lessons against the diff: a
lesson whose `paths:` the change now touches and that this cycle was never
handed stops the run once (exit 1) with its name — the list `kuraka-oficio`
gave was computed before a line of code existed. Each gate's whole output is
kept in a log and the failing tests are printed, so a red never costs a second
full run just to learn which test it was.

`workflow.smoke_cmd` is the project's fast test gate (the registries a change
breaks far from where it was made: permission counts, migration heads, seeds).
It runs after lint/typecheck and before the suites, and a red one stops them.

`--pre-revision` is the run BEFORE the independent review. When the full suite
is slow (over 5 minutes in this project's own records) it is NOT started here:
it runs once, after the review's fixes — C19b ran a 50-minute suite before the
review and again after it. A heavy session does not start a slow suite either:
the new session launches it (`--sin-corte` overrides).

A suite the project refuses because the machine is busy (exit 75, "OCUPADO")
is retried here until the load drops, up to `workflow.busy_wait` seconds
(600 by default), and recorded as `busy` — never as a pass. C20c: the session
improvised its own wait loop, read the load wrong and waited 86 minutes for a
suite that never started. `--solo` takes a kind (`test_cmd`) or one gate
(`frontend.test_cmd`); the gates it does not re-run are kept from the last
record over the same code, so re-running one suite never re-runs the others.

Every run also measures the cycle's SIZE (lines added since the preflight's
baseline, process paths excluded) and, over `workflow.max_lineas_ciclo` (2000),
says to cut what is left into another ticket: C20 and C20b reached 4,700 lines
and nobody saw it until the close; C20c, at 860, was the cleanest cycle.

Usage:
    kuraka-gates.py <root> --req REQ [--pre-revision] [--timeout N] [--solo test_cmd,frontend.test_cmd] [--todo]

Exit 0 = every gate green · 1 = at least one red · 2 = nothing to run.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kuraka_common as kc  # noqa: E402


CUT_SESSION_TOKENS = 500_000  # default; kuraka-preflight.cut_tokens reads workflow.corte_contexto
SLOW_SUITE_SECONDS = 300      # a suite slower than this runs once per cycle and never in a heavy session


RECENT_RUNS = 3          # a suite's duration = the median of its last finished runs
BUSY_EXIT = 75
BUSY_TEXT = re.compile(r"\bOCUPADO\b|\(exit 75\)|\bError 75\b")


def slowest_suite(pre, root: Path, gate: str = "") -> float:
    """Seconds a test suite takes NOW: the median of its last finished runs (of `gate` alone when given; the
    slowest suite otherwise). Not the worst ever recorded: editorial's backend suite went from 58 to 10 minutes
    and the old record kept it '58 minutes' for every cycle after (C20c)."""
    runs: "dict[str, list[float]]" = {}
    for _, d in pre.past_gates(root):                       # newest first
        for g in d.get("gates") or []:
            name = str(g.get("gate", "")) if isinstance(g, dict) else ""
            if (name.endswith(".test_cmd") and (not gate or name == gate)
                    and g.get("exit") not in (None, 124, BUSY_EXIT) and not g.get("busy")):
                if len(runs.setdefault(name, [])) < RECENT_RUNS:
                    runs[name].append(float(g.get("seconds") or 0))
    meds = [sorted(v)[len(v) // 2] for v in runs.values() if v]
    return max(meds, default=0.0)


MAX_CYCLE_LINES = 2000
PROCESS_PATHS = (".claude/", ".agents/", ".codex/", ".cursor/")


def baseline_head(root: Path, req: str) -> str:
    try:
        return json.loads((root / kc.config_docs_root(root) / "checkpoints" / f"PREFLIGHT-{req}.json")
                          .read_text(encoding="utf-8")).get("baseline_git_head") or ""
    except Exception:
        return ""


def cycle_size(root: Path, req: str) -> "tuple[int, list[str]] | None":
    """(lines added, files) since the preflight's baseline head — working tree and untracked files
    included, process and platform paths excluded. None without a baseline."""
    base = baseline_head(root, req)
    if not base:
        return None
    spec = importlib.util.spec_from_file_location("kuraka_prcheck_g", HERE / "kuraka-prcheck.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.diff_stats(root, base, (kc.config_docs_root(root).strip("/") + "/",) + PROCESS_PATHS)


APPLEDOUBLE_MAGIC = b"\x00\x05\x16\x07"
APPLEDOUBLE_SKIP = {"node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}


def clean_appledouble(root: Path) -> int:
    """Delete the `._*` files macOS writes next to every file on an exFAT/external disk. They break
    test discovery, linters and git refs; only files carrying the AppleDouble header are removed, so a
    real file named `._x` survives (guai-azure 3964: the relay prefixed every command with a
    `find -delete` for them, and that prefix was most of its permission asks)."""
    gone = 0
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in APPLEDOUBLE_SKIP]
        for f in files:
            if not f.startswith("._"):
                continue
            p = Path(d) / f
            try:
                with open(p, "rb") as fh:
                    if fh.read(4) != APPLEDOUBLE_MAGIC:
                        continue
                p.unlink()
                gone += 1
            except OSError:
                pass
    return gone


def is_busy(rc: int, out: str) -> bool:
    """The project refused to start the suite because the machine is loaded (not a red)."""
    return rc == BUSY_EXIT or (rc != 0 and bool(BUSY_TEXT.search(out[-4000:])))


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


def _memoria():
    spec = importlib.util.spec_from_file_location("kuraka_memoria_g", HERE / "kuraka-memoria.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cycle_files(pre, root: Path, req: str) -> "list[str]":
    """What the cycle touched: the working tree plus every commit since the
    baseline head the preflight recorded."""
    rc, out = pre.sh(["git", "status", "--porcelain", "-uall"], root, timeout=60)
    files = [l[3:].strip().strip('"').split(" -> ")[-1] for l in out.splitlines() if len(l) > 3] if rc == 0 else []
    try:
        base = json.loads((root / kc.config_docs_root(root) / "checkpoints" / f"PREFLIGHT-{req}.json")
                          .read_text(encoding="utf-8")).get("baseline_git_head") or ""
    except Exception:
        base = ""
    if base:
        rc, out = pre.sh(["git", "diff", "--name-only", f"{base}..HEAD"], root, timeout=60)
        if rc == 0:
            files += [l.strip() for l in out.splitlines() if l.strip()]
    return sorted(set(files))


def late_lessons(pre, root: Path, req: str, platform: str) -> "list[tuple[str, str]]":
    """(file, title) of the lessons the diff activates by path that this cycle
    was not handed. Recorded as delivered once reported, so the next run passes."""
    mem = _memoria()
    d = mem.lessons_dir(root, platform)
    if not d.is_dir():
        return []
    files = cycle_files(pre, root, req)
    if not files:
        return []
    uso = mem._load_uso(d)
    late, every = [], []
    for p in mem.lesson_files(d):
        meta = mem.lesson_meta(p)
        every.append(p.name)
        if mem.only_delegated(meta) or not meta.get("paths"):
            continue
        if req in (uso["lecciones"].get(p.name) or {}).get("entregas", []):
            continue
        if any(mem._path_hit(pat, files) for pat in meta["paths"]):
            late.append((p.name, meta.get("title") or p.stem))
    if late:
        mem.record_delivery(root, platform, req, [n for n, _ in late], every)
    return late


FAILED_LINE = re.compile(r"^\s*(FAILED|ERROR)\s+\S|^\s*(FAIL|×|✗|✖)\s+\S|^\s*not ok\b")


def failed_lines(out: str, limit: int = 40) -> "list[str]":
    seen, rows = set(), []
    for l in out.splitlines():
        if FAILED_LINE.search(l) and l.strip() not in seen:
            seen.add(l.strip())
            rows.append(l.strip()[:220])
    return rows[:limit]


def log_path(root: Path, req: str, gate: str) -> Path:
    tag = hashlib.sha1(str(root).encode("utf-8")).hexdigest()[:8]
    d = Path(tempfile.gettempdir()) / "kuraka-gates" / f"{kc.project_slug(root)}-{tag}"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"GATES-{req}.{gate}.log"


def cut_how(root: Path, req: str) -> str:
    """How to cut: a relay session marks it and ends; an interactive one hands
    the rest to kuraka-relevo instead of asking the user for /clear."""
    if os.environ.get("KURAKA_RELEVO") == "1":
        return (f"Marcá `python3 \"{HERE}/kuraka-relevo.py\" \"{root}\" --req {req} --marcar continuar "
                "--motivo \"<qué sigue>\"` y terminá: el relevo abre la sesión siguiente.")
    return (f"Lanzá el relevo EN SEGUNDO PLANO, que sigue en sesiones nuevas sin que el usuario haga nada: "
            f"`python3 \"{HERE}/kuraka-relevo.py\" \"{root}\" --req {req}`.")


def gates_path(root: Path, req: str) -> Path:
    return root / kc.config_docs_root(root) / "checkpoints" / f"GATES-{req}.json"


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(prog="kuraka-gates", description=__doc__.split("\n\n")[0])
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--req", required=True)
    ap.add_argument("--timeout", type=int, default=0,
                    help="segundos por gate (por defecto workflow.gate_timeout del config, o 1800)")
    ap.add_argument("--todo", action="store_true",
                    help="correr los tests aunque lint/typecheck estén en rojo o haya lecciones sin leer")
    ap.add_argument("--pre-revision", action="store_true",
                    help="corrida previa a la revisión: una suite lenta se deja para después de los arreglos")
    ap.add_argument("--sin-corte", action="store_true",
                    help="correr una suite lenta aunque la sesión esté pesada")
    ap.add_argument("--platform", default=".claude")
    ap.add_argument("--solo", default="",
                    help="lista separada por comas de tipos (test_cmd,lint_cmd,typecheck_cmd,pre_review_cmd,"
                         "smoke_cmd) o de gates (frontend.test_cmd): corre solo esos y conserva el resto del "
                         "último registro sobre el mismo código")
    a = ap.parse_args(argv)
    root = Path(a.root).expanduser().resolve()
    cfg_p = root / "kuraka.config.yaml"
    if not cfg_p.is_file():
        print(f"❌ no hay kuraka.config.yaml en {root}", file=sys.stderr)
        return 2
    pre = _preflight()
    cfg = pre.config_scalars(cfg_p.read_text(encoding="utf-8", errors="ignore"))
    only = {x.strip() for x in a.solo.split(",") if x.strip()}
    every = [(f"{side}.{kind}", kind, cmd) for side, kind, cmd in pre.gate_commands(cfg) if not pre.is_placeholder(cmd)]
    for kind in ("pre_review_cmd", "smoke_cmd"):
        extra = cfg.get(f"workflow.{kind}")
        if extra and not pre.is_placeholder(extra):
            every.append((f"workflow.{kind}", kind, extra))
    todo = [(name, cmd) for name, kind, cmd in every if not only or kind in only or name in only]
    unknown = only - {k for _, k, _ in every} - {n for n, _, _ in every}
    if unknown:
        print(f"❌ --solo no reconoce: {', '.join(sorted(unknown))} (gates: {', '.join(n for n, _, _ in every)})",
              file=sys.stderr)
        return 2
    smoke = cfg.get("workflow.smoke_cmd")
    try:
        busy_wait = float(cfg.get("workflow.busy_wait") or 600)
    except ValueError:
        busy_wait = 600.0
    if not todo:
        print("⚠️  ningún gate que correr (revisá stack.*.test_cmd / lint_cmd / typecheck_cmd)")
        return 2

    timeout = a.timeout or pre.gate_timeout(cfg, pre.observed_timeout(root, 1800))
    # stable: cheap gates first, then the fast test gate, the suites last
    todo.sort(key=lambda g: 2 if g[0].endswith(".test_cmd") else 1 if g[0] == "workflow.smoke_cmd" else 0)
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
    tpaths = kc.session_transcripts([sid]) if sid else []
    ctx = kc.session_context(tpaths)[0] if sid else 0
    smodel = kc.session_model(tpaths) if sid else ""
    slow = slowest_suite(pre, root)
    cut = pre.cut_tokens(root, smodel)
    has_suite = any(n.endswith(".test_cmd") for n, _ in todo)

    def hold_for(gate: str) -> str:
        """A SLOW suite (by its own records) waits; a fast one runs — C20b deferred a 45-second frontend
        suite because the backend one took 58 minutes."""
        own = slowest_suite(pre, root, gate)
        if a.todo or own <= SLOW_SUITE_SECONDS:
            return ""
        if a.pre_revision:
            return f"la suite tarda ~{int(own // 60)} min: corre UNA vez, después de los arreglos de la revisión"
        if ctx >= cut and not a.sin_corte:
            return f"la sesión carga ~{ctx // 1000}K y la suite tarda ~{int(own // 60)} min: la lanza la sesión nueva"
        return ""
    try:
        late = late_lessons(pre, root, a.req, a.platform)
    except Exception:
        late = []
    if late:
        print(f"   📌 tu cambio activó {len(late)} lección(es) que este ciclo no había recibido — leelas y "
              f"aplicá lo que pidan ANTES de la suite:")
        for name, title in late:
            print(f"       · {a.platform}/project/lessons-learned/{name}  — {title[:110]}")
    swept = clean_appledouble(root)
    if swept:
        print(f"   🧹 {swept} archivo(s) ._* de macOS (AppleDouble) borrados antes de los gates")
    results = []
    for name, cmd in todo:
        # a suite left for later (deferred) or not started is not a red: it must not block the next one
        blocked = ("un gate rápido está en rojo" if any(r["exit"] not in (0, None) for r in results)
                   else "hay lecciones recién activadas sin leer" if late else "")
        hold = hold_for(name) if name.endswith(".test_cmd") else ""
        if name.endswith(".test_cmd") and not a.todo and (blocked or hold):
            row = {"gate": name, "cmd": cmd, "exit": None, "seconds": 0, "tail": [], "skipped": blocked or hold}
            if not blocked:
                row["deferred"] = True
            results.append(row)
            print(f"   – {name}  NO corrido: {blocked or hold}  ({cmd})")
            continue
        t0 = time.time()
        rc, out = pre.sh(cmd, root, timeout=timeout)
        waited, deadline = 0.0, time.time() + busy_wait
        while is_busy(rc, out) and time.time() < deadline:
            if not waited:
                print(f"   … {name}: el equipo está ocupado; reintento hasta {int(busy_wait // 60) or 1} min "
                      f"(carga {os.getloadavg()[0]:.1f})", flush=True)
            pause = min(30.0, max(1.0, busy_wait / 10), max(0.0, deadline - time.time()))
            time.sleep(pause)
            waited += pause
            t0 = time.time()
            rc, out = pre.sh(cmd, root, timeout=timeout)
        busy = is_busy(rc, out)
        tail = [l for l in out.splitlines() if l.strip()][-8:]
        res = {"gate": name, "cmd": cmd, "exit": rc, "seconds": round(time.time() - t0, 1), "tail": tail}
        if waited:
            res["busy_wait_s"] = round(waited)
        if busy:
            res["busy"] = True
        try:
            lp = log_path(root, a.req, name)
            lp.write_text(out, encoding="utf-8", errors="replace")
            res["log"] = str(lp)
        except OSError:
            lp = None
        mark = "✓" if rc == 0 else "⏳" if busy else "✗"
        print(f"   {mark} {name}  exit {rc}  ({res['seconds']}s)  {cmd}"
              + (f"  — OCUPADO tras {int(busy_wait // 60) or 1} min de reintentos: NO es un rojo ni un verde; "
                 f"repetí solo esta con `--solo {name}`" if busy else ""))
        if rc != 0 and not busy:
            failed = failed_lines(out)
            if failed:
                res["failed"] = failed
            for l in (failed[:25] or tail[-4:]):
                print(f"       {l[:200]}")
            if lp:
                print(f"       salida completa: {lp}  (leela ahí; no repitas la suite para saber qué falló)")
        results.append(res)
    code = pre.code_fingerprint(root)
    kept: "list[str]" = []
    if only:
        # what --solo did not re-run is taken from the last record over the SAME code
        try:
            prev = json.loads(gates_path(root, a.req).read_text(encoding="utf-8"))
        except Exception:
            prev = {}
        if prev.get("code") and prev.get("code") == code:
            ran = {r["gate"] for r in results}
            for r in prev.get("gates") or []:
                if isinstance(r, dict) and r.get("gate") not in ran:
                    results.append({**r, "kept_from": prev.get("ran_at", "")})
                    kept.append(str(r.get("gate")))
            order = {n: i for i, (n, _, _) in enumerate(every)}
            results.sort(key=lambda r: order.get(r["gate"], 99))
    deferred = [r["gate"] for r in results if r.get("deferred")]
    busy_gates = [r["gate"] for r in results if r.get("busy")]
    missing = [n for n, _, _ in every if n not in {r["gate"] for r in results}]
    green = all(r["exit"] == 0 for r in results if not r.get("deferred")) and not (late and not a.todo)
    record = {"req": a.req, "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "green": green, "partial": bool(missing) or bool(deferred), "tree": tree_fingerprint(pre, root),
              "code": code, "gates": results}
    if busy_gates:
        record["busy"] = busy_gates
    try:
        size = cycle_size(root, a.req)
    except Exception:
        size = None
    try:
        ceiling = int(cfg.get("workflow.max_lineas_ciclo") or MAX_CYCLE_LINES)
    except ValueError:
        ceiling = MAX_CYCLE_LINES
    if size is not None:
        record["lineas_ciclo"] = size[0]
    if a.pre_revision:
        record["stage"] = "pre-revision"
    if deferred:
        record["deferred"] = deferred
    if late:
        record["lecciones_tardias"] = [n for n, _ in late]
    if ctx:
        record["context_tokens"] = ctx
        record["context_cut"] = cut
        if smodel:
            record["session_model"] = smodel
    out_p = gates_path(root, a.req)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    cut_pending = bool(deferred) and not a.pre_revision
    head = "❌ hay gates en ROJO" if not green else "✅ gates en verde"
    if not green and busy_gates and all(r["exit"] == 0 or r.get("busy") or r.get("deferred") for r in results):
        head = (f"⏳ {', '.join(busy_gates)} no corrió: el equipo siguió ocupado. No es un rojo; tampoco cierra. "
                f"Repetí solo esa con `--solo {busy_gates[0]}` (las demás se conservan)")
    if size is not None and size[0] > ceiling:
        print(f"✂  alcance: el ciclo ya suma {size[0]} líneas en {len(size[1])} archivo(s), sobre el tope de {ceiling} "
              "(`workflow.max_lineas_ciclo`). Cerrá lo que está completo y proponé al usuario pasar lo que falta a "
              "otro ticket (`<REQ>b`) ANTES de seguir: los ciclos de más de 3000 líneas promedian dos rondas de revisión.")
    elif size is not None:
        print(f"   📏 tamaño del ciclo: {size[0]} líneas añadidas (tope {ceiling})")
    if kept:
        print(f"   ↺ conservados del registro anterior sobre el mismo código: {', '.join(kept)}")
    if green and deferred:
        head = ("✅ gates rápidos en verde — podés lanzar la revisión; la suite completa corre después de sus arreglos"
                if a.pre_revision else "⏸  gates rápidos en verde, la suite completa NO corrió (no es un rojo)")
    print(head + f" · {out_p.relative_to(root).as_posix()}")
    if has_suite and slow > 2 * SLOW_SUITE_SECONDS and not smoke and not only:
        print(f"   ℹ️  la suite tarda ~{int(slow // 60)} min y no hay `workflow.smoke_cmd`: declarà ahí las pruebas "
              "de registro (conteos de permisos, cabeza de migraciones, semillas) para verlas en segundos")
    if cut_pending:
        print(f"✂  Cortá acá: anotá `## Estado` en el REQ; la sesión nueva lanza esta misma corrida. {cut_how(root, a.req)}")
        return 1
    if ctx >= cut:
        print(f"✂  la sesión carga ~{ctx // 1000}K tokens (corte {cut // 1000}K{' · ' + smodel if smodel else ''}) y cada turno los relee. "
              + ("Buen punto de corte: " if green else "Cortá YA, antes de arreglar el rojo (queda en este registro y en su log): ")
              + f"anotá en el REQ qué sigue (`## Estado`). {cut_how(root, a.req)}")
    return 0 if green else 1


if __name__ == "__main__":
    sys.exit(main())
