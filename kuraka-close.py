#!/usr/bin/env python3
"""kuraka-close — close (or abandon) a cycle in ONE command (0 tokens).

132 of 294 archived cycles have no verdict, 98 no telemetry, and ~100 more sit
open in their projects with no way to tell "abandoned" from "forgot Phase 7".
Closing was four manual steps spread over prose; this is the one gate.

    python3 kuraka-close.py <root> --list
    python3 kuraka-close.py <root> --req REQ [--sin-aceptacion "motivo"]
    python3 kuraka-close.py <root> --req REQ --abandonar --motivo "…"

Closing checks, in order: RETRO with its `## Confidence:` line · user
acceptance (Phase 6.9 ledger) · locked acceptance tests intact · telemetry
(reconciled against HOOK-LOG.jsonl; DERIVED from it when the curated JSON was
never written) · then kuraka-backup, which archives the cycle and stamps
mode/size/invocations/rework into meta.yaml. A blocker skips the archive, still
backs up the state, and exits 1. Standalone Python 3, no dependencies.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kuraka_common as kc  # noqa: E402

DEFAULT_VAULT = str(Path(__file__).resolve().parent)
HERE = Path(__file__).resolve().parent


def _doctor():
    spec = importlib.util.spec_from_file_location("kuraka_doctor", HERE / "kuraka-doctor.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _slug(vault: Path, root: Path) -> str:
    return kc.registered_slug_for_path(vault, root) or kc.project_slug(root)


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


DEMANDS_SINCE = (1, 3, 0)   # suite version from which kuraka-close demands the rescued protections
UI_EXT = (".tsx", ".jsx", ".vue", ".svelte", ".html", ".css", ".scss")
NOT_UI = re.compile(r"(\.test\.|\.spec\.|\.stories\.|/e2e/|/__tests__/|/tests?/|/__mocks__/)")


def _gates_mod():
    spec = importlib.util.spec_from_file_location("kuraka_gates_c", HERE / "kuraka-gates.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_PRE = None


def kc_pre():
    global _PRE
    if _PRE is None:
        spec = importlib.util.spec_from_file_location("kuraka_pre_c", HERE / "kuraka-preflight.py")
        _PRE = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_PRE)
    return _PRE


def _write_revision(telem_dir: Path, req: str, revision: dict) -> None:
    """Stamp the review's findings/resolutions into the cycle's telemetry JSON (meta.yaml takes them from there)."""
    f = telem_dir / f"{req}{kc.TELEMETRY_SUFFIX}"
    data = _read_json(f) if f.is_file() else {}
    if not data or data.get("revision") == revision:
        return
    data["revision"] = revision
    f.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def directo_scope(root: Path, req: str) -> dict:
    """What the cycle touched that asks for more than one reviewer: screens and migrations."""
    g = _gates_mod()
    pre = g._preflight()
    cfg_p = root / "kuraka.config.yaml"
    cfg = pre.config_scalars(cfg_p.read_text(encoding="utf-8", errors="ignore")) if cfg_p.is_file() else {}
    fe = (cfg.get("architecture.paths.frontend_root") or "frontend/").strip("/") + "/"
    mig = (cfg.get("architecture.paths.migrations_root") or "").strip("/")
    files = g.cycle_files(pre, root, req)
    return {"pantallas": [f for f in files if f.startswith(fe) and f.endswith(UI_EXT) and not NOT_UI.search("/" + f)],
            "migraciones": [f for f in files if mig and f.startswith(mig + "/") and f.endswith(".py")
                            or (not mig and "/migrations/" in f)]}


def find_retro(root: Path, docs_root: str, req: str) -> "Path | None":
    cands = []
    for d in kc._retro_dirs(root, docs_root):
        exact = d / f"RETRO-{req}.md"
        if exact.is_file():
            return exact
        cands += [f for f in d.glob(f"RETRO-{req}*.md") if not f.name.startswith("._")]
    return cands[0] if len(cands) == 1 else None


def cycle_window(root: Path, docs_root: str, req: str) -> "tuple[str | None, dict]":
    """Start of the cycle: the preflight marker, else the REQ's date stamp."""
    pre = _read_json(root / docs_root / "checkpoints" / f"PREFLIGHT-{req}.json")
    if pre.get("started_at"):
        return str(pre["started_at"]), pre
    m = re.match(r"^REQ-(?:LITE-)?(\d{4})(\d{2})(\d{2})", req)
    return (f"{m.group(1)}-{m.group(2)}-{m.group(3)}T00:00:00+00:00" if m else None), pre


def cycle_rows(rows: list, since: "str | None", pre: dict, forced: list) -> "tuple[list, str]":
    """The HOOK-LOG rows of THIS cycle and how sure the attribution is:
    `session` (filtered by the sessions the preflight recorded, or --session),
    `single` (only one session wrote in the window), `mixed` (several sessions
    and no way to tell them apart) or `none` (no start marker at all)."""
    sessions = [x for x in (forced or pre.get("sessions") or []) if x]
    if sessions:
        return kc.session_rows(rows, sessions), "session"
    if not since:
        return [], "none"
    inside = {r.get("session_id") for r in rows
              if r.get("session_id") and str(r.get("ts") or "") >= since}
    return rows, ("mixed" if len(inside) > 1 else "single")


def settle_partial(runs: list) -> int:
    """Recompute the cost of runs the hook read before the transcript was
    complete (`partial`), now that the agent is long finished."""
    pending = [r for r in runs if r.get("partial") and r.get("transcript")]
    if not pending:
        return 0
    spec = importlib.util.spec_from_file_location("telemetry_append", HERE / "hooks" / "telemetry_append.py")
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    n = 0
    for r in pending:
        u = hook.transcript_usage(r["transcript"])
        if u.get("total_tokens") is not None:
            u.pop("last_text", None)
            r.update({k: v for k, v in u.items() if v is not None})
            r["partial"] = False
            n += 1
    return n


def derive_telemetry(req: str, runs: list, pre: dict, main: "dict | None" = None) -> dict:
    return {
        "req_name": req, "mode": pre.get("mode", ""), "size": pre.get("size", ""),
        "source": "hook-derived",
        **({"main_session": main} if main else {}),
        "note": "Generado por kuraka-close desde HOOK-LOG.jsonl: el orquestador no escribió "
                "la telemetría curada. `phase` es null (el hook no la conoce).",
        "runs": [{
            "phase": None, "agent": r.get("agent"), "description": r.get("description"),
            "model": r.get("model"), "total_tokens": r.get("total_tokens"),
            "tool_uses": r.get("tool_uses"), "duration_ms": r.get("duration_ms"),
            "status": "lost" if r.get("lost") else "ok", "agent_id": r.get("agent_id"),
            "resumed": bool(r.get("resumed")),
        } for r in runs],
    }


def cmd_list(vault: Path, root: Path, docs_root: str, slug: str) -> int:
    opened = _doctor().open_cycles(vault, root, slug, docs_root, min_age_h=0)
    if not opened:
        print(f"✅ {slug}: ningún ciclo abierto")
        return 0
    print(f"{slug}: {len(opened)} ciclo(s) abierto(s)")
    now = time.time()
    for req in opened:
        m = re.match(r"^REQ-(?:LITE-)?(\d{8})", req)
        try:
            ts = datetime.strptime(m.group(1), "%Y%m%d").timestamp() if m else (root / docs_root / f"{req}.md").stat().st_mtime
            age = f"{int((now - ts) // 86400)} d"
        except (ValueError, OSError):
            age = "?"
        st = _read_json(root / docs_root / "checkpoints" / f"{req}-state.json")
        phase = str(st.get("current_phase") or st.get("phase") or "—")[:28]
        aj = kc.ajustes_summary(kc.find_ajustes(req, root / docs_root / "ajustes"))
        acc = aj.get("aceptacion") if aj.get("registro") else "sin 6.9"
        retro = "RETRO ✓" if find_retro(root, docs_root, req) else "sin RETRO"
        print(f"   · {req}  ·  {age}  ·  fase: {phase}  ·  {acc}  ·  {retro}")
    print(f"   cerrar:    python3 {HERE / 'kuraka-close.py'} {root} --req <REQ>")
    print(f"   abandonar: python3 {HERE / 'kuraka-close.py'} {root} --req <REQ> --abandonar --motivo \"…\"")
    return 0


def main() -> int:
    kc.force_utf8_io()
    ap = argparse.ArgumentParser(description="Cerrar o abandonar un ciclo Kuraka.")
    ap.add_argument("project", nargs="?", default=os.getcwd())
    ap.add_argument("--req")
    ap.add_argument("--list", action="store_true", help="listar los ciclos abiertos")
    ap.add_argument("--abandonar", action="store_true", help="cerrar SIN RETRO, con motivo")
    ap.add_argument("--motivo", default="")
    ap.add_argument("--session", action="append", default=[], metavar="ID",
                    help="sesión de Claude del ciclo (repetible): limita el HOOK-LOG a ella. "
                         "Por defecto, las que registró kuraka-preflight.")
    ap.add_argument("--sin-segunda-revision", default="", metavar="MOTIVO",
                    help="Directo: cerrar aunque una revisión con BLOCKER/CRITICAL no tuvo segunda pasada")
    ap.add_argument("--sin-gates-verdes", default="", metavar="MOTIVO",
                    help="Directo: cerrar aunque el último registro de gates no esté en verde (queda registrado)")
    ap.add_argument("--sin-pruebas-bloqueadas", default="", metavar="MOTIVO",
                    help="Directo: cerrar sin pruebas de aceptación bloqueadas antes del código")
    ap.add_argument("--sin-e2e", default="", metavar="MOTIVO",
                    help="Directo: cerrar aunque el cambio tocó pantallas y el e2e-tester no las recorrió")
    ap.add_argument("--sin-diseno", default="", metavar="MOTIVO",
                    help="Directo: cerrar un ciclo L o con migración sin revisión de diseño previa")
    ap.add_argument("--sin-observaciones-resueltas", default="", metavar="MOTIVO",
                    help="cerrar con observaciones de los revisores abiertas o sin anotar en el REQ (decisión del usuario)")
    ap.add_argument("--sin-revisor-extra", default="", metavar="MOTIVO",
                    help="cerrar sin el informe de un revisor de workflow.revisores_extra (decisión del usuario)")
    ap.add_argument("--sin-aceptacion", default="", metavar="MOTIVO",
                    help="cerrar aunque el usuario no haya aceptado (queda registrado)")
    ap.add_argument("--allow-incomplete-retro", action="store_true")
    ap.add_argument("--no-backup", action="store_true", help="solo verificar, no archivar")
    ap.add_argument("--target", choices=("claude", "antigravity", "cursor", "codex"),
                    help="plataforma montada (se pasa a kuraka-backup)")
    ap.add_argument("--vault", default=os.environ.get("KURAKA_VAULT", DEFAULT_VAULT))
    args = ap.parse_args()

    root = Path(args.project).expanduser().resolve()
    vault = Path(args.vault).expanduser().resolve()
    if not root.is_dir() or not vault.is_dir():
        print(f"❌ ruta inválida: {root if not root.is_dir() else vault}", file=sys.stderr)
        return 2
    docs_root = kc.config_docs_root(root)
    slug = _slug(vault, root)

    if args.list:
        return cmd_list(vault, root, docs_root, slug)
    if not args.req:
        print("❌ falta --req (o usá --list)", file=sys.stderr)
        return 2
    req = args.req

    if args.abandonar:
        if len(args.motivo.strip()) < 8:
            print("❌ --abandonar exige --motivo \"por qué se dejó\" (para el harvest)", file=sys.stderr)
            return 2
        if find_retro(root, docs_root, req):
            print(f"❌ {req} ya tiene RETRO: cerralo normalmente (sin --abandonar)", file=sys.stderr)
            return 2
        dest = kc.cycles_dir(vault, slug) / req
        if (dest / "meta.yaml").is_file() and kc.ABANDONED not in (dest / "meta.yaml").read_text(encoding="utf-8", errors="ignore"):
            print(f"❌ {req} ya está archivado como ciclo cerrado", file=sys.stderr)
            return 2
        branch = kc.git_branch(root)
        kc.abandon_cycle(vault, slug, req, args.motivo, branch, kc.mounted_suite_version(root))
        kc.update_index(vault, [{"req": req, "status": "archived", "verdict": kc.ABANDONED,
                                 "telem": False, "branch": branch}], slug, force=False)
        print(f"🗄  {req} cerrado como ABANDONADO — {args.motivo.strip()}")
        print(f"   {dest / 'meta.yaml'}")
        return 0

    blockers: list = []
    warns: list = []
    oks: list = []

    # 1. RETRO + verdict
    retro = find_retro(root, docs_root, req)
    if retro is None:
        blockers.append(f"no hay RETRO-{req}.md — falta la fase 7 (final-auditor)")
    else:
        verdict = kc.find_verdict(retro.read_text(encoding="utf-8", errors="ignore"))
        if verdict:
            oks.append(f"RETRO con veredicto {verdict}")
        elif args.allow_incomplete_retro:
            warns.append("RETRO sin `## Confidence:` (--allow-incomplete-retro)")
        else:
            blockers.append(f"{retro.name} no tiene la línea `## Confidence: HIGH|MEDIUM|LOW`")

    # 2. user acceptance (Phase 6.9)
    aj = kc.ajustes_summary(kc.find_ajustes(req, root / docs_root / "ajustes"))
    if not aj.get("registro"):
        warns.append("sin registro de validación del usuario (fase 6.9 no corrida)")
    elif aj.get("aceptado") and aj.get("delegada"):
        warns.append(f"validación DELEGADA por el usuario («{aj['delegada']}»): nadie fuera del "
                     "ciclo probó el resultado — no cuenta como aceptación en primera ronda")
    elif aj.get("aceptado"):
        oks.append(f"aceptado por el usuario · {aj.get('ajustes_total', 0)} ajuste(s), "
                   f"{aj.get('ajustes_falto', 0)} «faltó»")
    elif aj.get("cierre_sin_aceptacion"):
        warns.append(f"cerrado sin aceptación: {aj['cierre_sin_aceptacion']}")
    elif args.sin_aceptacion.strip():
        subprocess.run([sys.executable, str(HERE / "kuraka-ajuste.py"), "cerrar", str(root),
                        "--req", req, "--motivo", args.sin_aceptacion.strip()],
                       capture_output=True, text=True)
        warns.append(f"cerrado sin aceptación: {args.sin_aceptacion.strip()}")
    else:
        blockers.append(f"el usuario no aceptó el ciclo ({aj.get('pendientes', 0)} ajuste(s) pendientes) — "
                        "`kuraka-ajuste.py aceptar`, o --sin-aceptacion \"motivo\"")

    # 3. locked acceptance tests
    if (root / docs_root / "checkpoints" / f"TESTLOCK-{req}.json").is_file():
        r = subprocess.run([sys.executable, str(HERE / "kuraka-testlock.py"), "verify", str(root), "--req", req, "--all"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            oks.append("tests de aceptación bloqueados: intactos")
        else:
            blockers.append("tests de aceptación cambiados sin unlock:\n" + (r.stdout or "").strip())
    elif kc.normalize_mode(_read_json(root / docs_root / "checkpoints" / f"PREFLIGHT-{req}.json").get("mode", "")) \
            not in ("directo", "ronda"):
        warns.append("sin tests de aceptación bloqueados (fase 3.95 no corrida)")   # Directo: a demand, below

    # 4. telemetry: reconcile with / derive from the hook log
    telem_dir = root / docs_root / "agent-telemetry"
    since, pre = cycle_window(root, docs_root, req)
    rows, attribution = cycle_rows(kc.read_hook_log(telem_dir / "HOOK-LOG.jsonl"), since, pre, args.session)
    marked = bool(pre.get("started_at"))
    # Several sessions wrote to the log since the cycle's start and nothing says
    # which one is this cycle's. With a real start marker the window is still a
    # usable upper bound (flagged); with only the REQ's date it is the whole day
    # of every cycle, so nothing is derived from it.
    usable = attribution in ("session", "single") or (attribution == "mixed" and marked)
    hruns = kc.hook_runs(rows, since=since) if (since and usable) else []
    if attribution == "mixed":
        warns.append("HOOK-LOG con varias sesiones en la ventana del ciclo y sin sesión registrada: "
                     + ("la telemetría puede incluir agentes de otro ciclo — pasá --session <id>"
                        if marked else
                        "no se deriva telemetría (sin PREFLIGHT el inicio es solo la fecha del REQ) — "
                        "pasá --session <id>"))
    settle_partial(hruns)
    costed = [r for r in hruns if r.get("total_tokens") is not None]
    lost = [r for r in hruns if r.get("lost")]
    curated = kc._find_telemetry(req, [telem_dir], retro or (root / docs_root / "x" / "y"))
    if curated is not None and _read_json(curated).get("source") == "hook-derived":
        curated = None     # ours, not curated: re-derived on every close, so work after a first close is counted
    # The main session's own spend, from its transcript: the orchestrator of a
    # delegated cycle (about half its cost, invisible to subagent telemetry) or
    # the executor in Directo. Only when the cycle's sessions are known.
    main = None
    known = [x for x in (args.session or pre.get("sessions") or []) if x]
    if known and since:
        spend = kc.transcript_spend(kc.session_transcripts(known), since=since)
        if spend["turns"]:
            main = spend
            oks.append(f"sesión principal: {spend['turns']} turno(s) · salida {spend['output']:,} · "
                       f"caché leída {spend['cache_read']:,} · caché escrita {spend['cache_write']:,}")
    if curated is None:
        if costed or main:
            out = telem_dir / f"{req}{kc.TELEMETRY_SUFFIX}"
            telem_dir.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(derive_telemetry(req, hruns, pre, main), indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
            warns.append(f"telemetría curada ausente → derivada de HOOK-LOG ({len(hruns)} corrida(s), sin fase): {out.name}")
        else:
            warns.append("sin telemetría: ni JSON curado ni filas con costo en HOOK-LOG"
                         + ("" if pre else " (y sin PREFLIGHT que marque el inicio del ciclo)"))
    else:
        data = _read_json(curated)
        cruns = [r for r in data.get("runs") or [] if isinstance(r, dict) and r.get("agent") != "orchestrator"]
        touched = False
        for k in ("mode", "size"):
            if not data.get(k) and pre.get(k):
                data[k] = pre[k]
                touched = True
        if main and data.get("main_session") != main:
            data["main_session"] = main
            touched = True
        if touched:
            curated.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if pre and len(hruns) > len(cruns):
            warns.append(f"HOOK-LOG registra {len(hruns)} corrida(s) en el ciclo y la telemetría curada {len(cruns)} "
                         f"— {len(hruns) - len(cruns)} sin contabilizar")
        else:
            oks.append(f"telemetría curada: {len(cruns)} corrida(s)")
    # 5. Directo: the two rules the mode cannot afford to leave to memory.
    decl = _read_json(root / ".claude" / "directo" / f"{req}.json")
    if decl.get("mode") == "directo" or kc.normalize_mode(pre.get("mode", "")) in ("directo", "ronda"):
        # Gates: what kuraka-gates.py MEASURED (GATES-<REQ>.json); the list a
        # model typed into the declaration is only a fallback for older cycles.
        measured = _read_json(root / docs_root / "checkpoints" / f"GATES-{req}.json")
        gates = measured.get("gates") if measured else decl.get("gates")
        if not (isinstance(gates, list) and gates):
            warns.append("Directo: no hay registro de gates (`kuraka-gates.py --req <REQ>` antes de la revisión) "
                         "— un bloqueante de revisión que es un test roto es un gate que no se corrió")
        elif measured and (measured.get("deferred") or measured.get("stage") == "pre-revision"
                           or measured.get("busy") or any(isinstance(g, dict) and g.get("exit") not in (0, "0")
                                                          for g in gates)):
            # C20c closed over a record whose frontend suite never ran (the machine was busy); the green run
            # that replaced it lived only in a scratchpad log. The record is the evidence: it must be green.
            busy = measured.get("busy") or [g.get("gate") for g in gates if isinstance(g, dict) and g.get("busy")]
            if measured.get("deferred") or measured.get("stage") == "pre-revision":
                msg = ("el último registro de gates es el PREVIO a la revisión — falta la corrida completa después "
                       "de los arreglos (`kuraka-gates.py --req <REQ>`)")
            elif busy:
                msg = (f"{', '.join(busy)} no corrió (equipo ocupado) — repetí solo esa: "
                       f"`kuraka-gates.py --req <REQ> --solo {busy[0]}`")
            else:
                msg = "el último registro de gates tiene alguno en ROJO"
            if args.sin_gates_verdes.strip():
                warns.append(f"Directo: {msg} — aceptado: {args.sin_gates_verdes.strip()}")
            else:
                blockers.append(f"Directo: {msg}, o --sin-gates-verdes \"motivo\"")
        elif measured:
            oks.append(f"gates medidos en verde ({len(gates)}) · {measured.get('ran_at', '')}")
        else:
            warns.append("Directo: los gates están declarados a mano, no medidos (usá kuraka-gates.py)")
        ran: dict = {}
        for r_ in hruns:
            ran[str(r_.get("agent"))] = ran.get(str(r_.get("agent")), 0) + 1
        # What the delegated pipeline did by role and Directo had dropped (2026-12-01): acceptance tests locked
        # before the code, the screens walked by someone other than the author, the design read before building.
        reviews_dir = root / docs_root / "reviews"
        did = lambda agent: ran.get(agent, 0) > 0 or (reviews_dir / f"{req}-{agent}.md").is_file()  # noqa: E731

        # a cycle opened before these demands existed is judged by the rules it started with
        ver = str(pre.get("suite_version") or "")
        try:
            strict = tuple(int(x) for x in ver.split(".")[:3]) >= DEMANDS_SINCE
        except ValueError:
            strict = True                       # unknown version: apply them

        def demand(ok: bool, waiver: str, flag: str, msg: str, fine: str) -> None:
            if ok:
                oks.append(fine)
            elif not strict:
                warns.append(f"Directo: {msg} (el ciclo empezó con la suite {ver}: exigido desde "
                             f"{'.'.join(map(str, DEMANDS_SINCE))})")
            elif waiver.strip():
                warns.append(f"Directo: {msg} — aceptado: {waiver.strip()}")
            else:
                blockers.append(f"Directo: {msg}, o {flag} \"motivo\"")
        if decl.get("kind") != "ronda":
            try:
                scope = directo_scope(root, req)
            except Exception:
                scope = {"pantallas": [], "migraciones": []}
            demand((root / docs_root / "checkpoints" / f"TESTLOCK-{req}.json").is_file(),
                   args.sin_pruebas_bloqueadas, "--sin-pruebas-bloqueadas",
                   "sin pruebas de aceptación bloqueadas — una prueba en rojo por escenario, bloqueada con "
                   "`kuraka-testlock.py lock` ANTES del código (quien escribe el código no se fija su propio oráculo)",
                   "pruebas de aceptación bloqueadas antes del código")
            if scope["pantallas"]:
                demand(did("e2e-tester"), args.sin_e2e, "--sin-e2e",
                       f"el cambio toca {len(scope['pantallas'])} archivo(s) de pantalla "
                       f"({', '.join(scope['pantallas'][:3])}) y el e2e-tester no recorrió los escenarios",
                       "pantallas recorridas por el e2e-tester")
            big = str(pre.get("size", "")).upper() == "L"
            if big or scope["migraciones"]:
                why = "tamaño L" if big else f"migración ({scope['migraciones'][0]})"
                demand(did("architect-reviewer"), args.sin_diseno, "--sin-diseno",
                       f"{why} sin revisión de diseño antes del código (`architect-reviewer` sobre el REQ)",
                       f"diseño revisado antes del código ({why})")
        # The project's own reviewers (workflow.revisores_extra, e.g. a pre-PR reviewer) belong to §4, not after the
        # close: guai-azure 3964 closed first and then ran revisor-observaciones and fixed 22 findings unmeasured.
        try:
            cfgs = kc_pre().config_scalars((root / "kuraka.config.yaml").read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            cfgs = {}
        for extra in [x.strip() for x in str(cfgs.get("workflow.revisores_extra") or "").strip("[]").split(",") if x.strip()]:
            demand(did(extra), args.sin_revisor_extra, "--sin-revisor-extra",
                   f"`{extra}` (workflow.revisores_extra) no revisó el ciclo — va en §4 con los demás revisores",
                   f"{extra} revisó el ciclo")
        # Every finding is resolved INSIDE the cycle and written down: the REQ's `## Observaciones de la revisión`
        # (the table the panel reads). A reviewer that approved in its last round needs nothing more.
        req_md_p = root / docs_root / f"{req}.md"
        req_md = req_md_p.read_text(encoding="utf-8", errors="ignore") if req_md_p.is_file() else ""
        status = kc.review_status(reviews_dir, req, req_md)
        for agent, st in sorted(status.items()):
            total = st["blocking"] + st["important"] + st["minor"]
            if st["approved"] and not st["open"]:
                continue
            if st["tracked"] == 0 and (st["blocking"] + st["important"]) > 0:
                demand(False, args.sin_observaciones_resueltas, "--sin-observaciones-resueltas",
                       f"{agent} dejó {total} observación(es) ({st['blocking']} bloq, {st['important']} imp) y el REQ "
                       "no las anota en `## Observaciones de la revisión` (| revisor | # | severidad | observación | "
                       "estado |)", "")
            elif st["open"]:
                demand(False, args.sin_observaciones_resueltas, "--sin-observaciones-resueltas",
                       f"{agent}: {st['open']} de {st['tracked']} observación(es) siguen abiertas en el REQ", "")
            elif st["tracked"]:
                oks.append(f"{agent}: {st['done']}/{st['tracked']} observación(es) resueltas")
        revision = {"observaciones": sum(st["tracked"] or (st["blocking"] + st["important"] + st["minor"])
                                         for st in status.values()),
                    "resueltas": sum(st["done"] for st in status.values()),
                    "rondas": max((st["round"] for st in status.values()), default=0)}
        # the last gates must have measured the code being closed: fixes after them are unmeasured code
        if measured.get("code"):
            try:
                now_code = kc_pre().code_fingerprint(root)
            except Exception:
                now_code = ""
            if now_code and now_code != measured["code"]:
                msg = "el código cambió después de los últimos gates (arreglos de la revisión sin medir)"
                if args.sin_gates_verdes.strip():
                    warns.append(f"Directo: {msg} — aceptado: {args.sin_gates_verdes.strip()}")
                else:
                    blockers.append(f"Directo: {msg} — `kuraka-gates.py --req <REQ>`, o --sin-gates-verdes \"motivo\"")
        acc_ts = str(aj.get("aceptado_ts") or "")
        last_fix = max([p_.stat().st_mtime for p_ in reviews_dir.glob(f"{req}-*.md")] or [0]) if reviews_dir.is_dir() else 0
        if acc_ts and last_fix:
            try:
                from datetime import datetime as _dt
                if _dt.fromisoformat(acc_ts.replace("Z", "+00:00")).timestamp() < last_fix - 60:
                    warns.append("Directo: el usuario aceptó ANTES de la última revisión: recorrió un árbol anterior a "
                                 "los arreglos — §5 va después de §4")
            except ValueError:
                pass
        _write_revision(telem_dir, req, revision)
        third = sorted(f.name for f in reviews_dir.glob(f"{req}-*-r[3-9].md")) if reviews_dir.is_dir() else []
        if third:
            warns.append(f"Directo: {len(third)} revisión(es) en una tercera ronda o más ({third[0]}): el tope es dos; "
                         "lo abierto tras la segunda lo decide el usuario")
        lines = measured.get("lineas_ciclo") if measured else None
        if isinstance(lines, int) and lines > 2000:
            warns.append(f"Directo: el ciclo sumó {lines} líneas (tope 2000): partilo antes del código la próxima vez")
        for agent, reports in sorted(kc.blocking_reviews(root / docs_root / "reviews", req).items()):
            if ran.get(agent, 0) >= 2 or len(reports) >= 2:
                oks.append(f"{agent}: bloqueante con segunda pasada")
                continue
            msg = (f"{agent} reportó BLOCKER/CRITICAL ({reports[0]}) y no hubo segunda pasada: "
                   "los arreglos quedaron sin revisar")
            if args.sin_segunda_revision.strip():
                warns.append(f"{msg} — aceptado: {args.sin_segunda_revision.strip()}")
            else:
                blockers.append(f"{msg} — relanzá el revisor sobre los hunks cambiados, o "
                                "--sin-segunda-revision \"motivo\"")
    if lost:
        warns.append(f"{len(lost)} subagente(s) lanzado(s) que nunca terminaron: "
                     + ", ".join(sorted({str(r.get('agent')) for r in lost})))

    for m in oks:
        print(f"   ✓ {m}")
    for m in warns:
        print(f"   ⚠ {m}")
    for m in blockers:
        print(f"   ✗ {m}")

    if args.no_backup:
        return 1 if blockers else 0

    backup = [sys.executable, str(HERE / "kuraka-backup.py"), str(root), "--vault", str(vault)]
    if args.target:
        backup += ["--target", args.target]
    if blockers:
        # The cycle does not close, but its state must still leave the working tree.
        subprocess.run(backup + ["--state-only"], capture_output=True, text=True)
        print(f"❌ {req} NO cierra: {len(blockers)} bloqueo(s). El estado quedó respaldado igual.")
        return 1
    if args.allow_incomplete_retro:
        backup.append("--allow-incomplete-retro")
    r = subprocess.run(backup, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print((r.stdout or "")[-1200:] + (r.stderr or "")[-1200:])
        print(f"❌ {req}: kuraka-backup salió {r.returncode} — el ciclo no quedó cerrado")
        return 1

    meta = kc.cycles_dir(vault, slug) / (retro.stem[len("RETRO-"):] if retro else req) / "meta.yaml"
    text = meta.read_text(encoding="utf-8", errors="ignore") if meta.is_file() else ""
    g = lambda k: (re.search(rf'^{k}:\s*"?([^"\n]*)"?\s*$', text, re.M) or [None, "—"])[1] or "—"  # noqa: E731
    tok = g("tokens_total")
    tok = f"{int(tok) / 1e6:.2f}M" if tok.isdigit() else tok
    print(f"✅ {req} cerrado · veredicto {g('verdict')} · modo {g('mode')} · tamaño {g('size')} · "
          f"{g('invocaciones')} invocación(es) · {g('retrabajo')} de retrabajo · {tok} tokens · "
          f"aceptación {g('aceptacion')}"
          + (f" · {g('observaciones_resueltas')}/{g('observaciones')} observación(es) resueltas"
             if g('observaciones') not in ("—", "0") else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
