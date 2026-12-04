#!/usr/bin/env python3
"""kuraka-relevo — carry a Directo cycle across as many FRESH sessions as it needs (0 tokens itself).

A Directo cycle that outgrows one session used to stop at the `✂` and wait for
the user to type `/clear` and `/kuraka-directo --continuar <REQ>` — C20 needed
four sessions that way. This script does the relay: it launches a headless
session (`claude -p "/kuraka-directo --continuar <REQ> --relevo"`), waits for it,
reads what that session said comes next, and launches the next one. It stops
when the cycle needs the user (a decision, the validation of §5) or is closed.

Every relay session ends by calling this same script with `--marcar`:

    continuar   the session cut itself (heavy context, a long suite to launch) —
                the next fresh session goes on from the REQ's `## Estado`
    revision    the code is ready for the independent review: the INTERACTIVE session
                launches the reviewers (a headless session that ends kills the
                subagents it launched in the background — editorial C21 lost three
                reviews that way), persists the reports and launches the relay again
                for the fixes. A third round is not requested: past two, the open
                findings become a question for the user.
    usuario     a decision only the user can make; the questions are in the REQ
    listo       the work is done and the gates are green: §5, the user validates
    cerrado     the cycle was closed

Sessions run unattended, so they cannot ask for permission: file edits inside
the project are accepted, Bash is limited to the commands a cycle uses (plus
`workflow.relevo_permitir` from kuraka.config.yaml), and push/commit/reset,
asking the user and launching subagents are denied. A denied command makes the session stop with
`usuario` and name it.

Parts (`--partes REQ-a,REQ-b`): a requirement split in several cycles. They run
in PARALLEL only when every part declares `rutas` in its `.claude/directo/<REQ>.json`,
the routes do not overlap, no part has a migration (`"migracion": true`) and the
code is committed — each part then works in its own git worktree, on its own
branch. Otherwise they run one after another, in the order given.

Usage:
    kuraka-relevo.py <root> --req REQ [--max-sesiones 8] [--modelo M]
    kuraka-relevo.py <root> --partes REQ-a,REQ-b [...]
    kuraka-relevo.py <root> --req REQ --marcar continuar|revision|usuario|listo|cerrado --motivo "..." [--pendiente "..."]...

Exit 0 = listo/cerrado · 3 = waits for the user or for the review · 1 = stopped without a verdict.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kuraka_common as kc  # noqa: E402

NEXT = ("continuar", "revision", "usuario", "listo", "cerrado")
MAX_REVIEW_ROUNDS = 2
PERM_SERVER = "kuraka_permisos"
PERM_WAIT = 1800  # seconds a permission request waits for the user before it is refused
SESSION_TIMEOUT = 6 * 3600

ALLOW = [
    "Read", "Edit", "Write", "MultiEdit", "Glob", "Grep", "TodoWrite", "NotebookEdit",
    "Bash(make:*)", "Bash(docker compose:*)", "Bash(docker ps:*)", "Bash(docker logs:*)",
    "Bash(docker run:*)", "Bash(docker stop:*)", "Bash(docker exec:*)", "Bash(docker inspect:*)",
    "Bash(git add:*)", "Bash(cmp:*)", "Bash(uptime:*)", "Bash(xargs:*)", "Bash(stat:*)", "Bash(du:*)",
    "Bash(lsof:*)", "Bash(ps:*)", "Bash(pgrep:*)", "Bash(ruff:*)", "Bash(mypy:*)", "Bash(black:*)", "Bash(isort:*)",
    "Bash(pyright:*)", "Bash(eslint:*)", "Bash(prettier:*)", "Bash(tsc:*)", "Bash(jq:*)", "Bash(which:*)",
    "Bash(basename:*)", "Bash(dirname:*)", "Bash(realpath:*)", "Bash(tr:*)", "Bash(file:*)", "Bash(shasum:*)",
    "Bash(column:*)", "Bash(nl:*)", "Bash(comm:*)", "Bash(paste:*)", "Bash(printf:*)", "Bash(git rev-list:*)",
    "Bash(git blame:*)", "Bash(git stash list:*)", "Bash(git worktree list:*)",
    "Bash(npm:*)", "Bash(npx:*)", "Bash(pnpm:*)", "Bash(yarn:*)", "Bash(node:*)",
    "Bash(python3:*)", "Bash(python:*)", "Bash(pytest:*)", "Bash(uv:*)", "Bash(alembic:*)",
    "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)", "Bash(git ls-files:*)",
    "Bash(git rev-parse:*)", "Bash(git branch --show-current:*)", "Bash(git hash-object:*)",
    "Bash(ls:*)", "Bash(cat:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(wc:*)", "Bash(grep:*)", "Bash(rg:*)",
    "Bash(find:*)", "Bash(sed -n:*)", "Bash(awk:*)", "Bash(sort:*)", "Bash(uniq:*)", "Bash(cut:*)",
    "Bash(diff:*)", "Bash(echo:*)", "Bash(cd:*)", "Bash(pwd:*)", "Bash(mkdir:*)", "Bash(touch:*)",
    "Bash(dot_clean:*)", "Bash(sleep:*)", "Bash(date:*)", "Bash(test:*)", "Bash(true:*)",
    "Bash(.claude/project/tools/*)", "Bash(./scripts/*)", "Bash(bash scripts/*)",
    "Bash(rtk:*)",
]
DENY = [
    "AskUserQuestion",
    # a headless session that ends kills the subagents it launched in the background (editorial C21: three
    # reviews lost, relaunched by hand): the reviewers and the e2e walk run from the interactive session
    "Agent", "Task",
    "Bash(rm -r:*)", "Bash(rm -R:*)", "Bash(rm -fr:*)", "Bash(rm -Rf:*)", "Bash(rm -fR:*)",
    "Bash(git push:*)", "Bash(git commit:*)", "Bash(git reset:*)", "Bash(git checkout:*)",
    "Bash(git switch:*)", "Bash(git clean:*)", "Bash(git rebase:*)", "Bash(git merge:*)",
    "Bash(rtk git push:*)", "Bash(rtk git commit:*)", "Bash(rtk git reset:*)", "Bash(rtk git checkout:*)",
    "Bash(rm -rf:*)", "Bash(sudo:*)", "Bash(docker system prune:*)", "Bash(docker volume rm:*)",
    "Bash(docker compose down -v:*)", "Bash(terraform apply:*)", "Bash(terraform destroy:*)",
]


def permisos_dir(root: Path, req: str) -> Path:
    return root / ".claude" / "directo" / f"{req}.permisos"


def pending_permissions(root: Path, req: str) -> "list[dict]":
    d = permisos_dir(root, req)
    rows = []
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        if p.name.endswith(".respuesta.json") or p.name.startswith("._"):
            continue
        r = _read(p)
        if r.get("estado") == "pendiente" and not (d / f"{r.get('id')}.respuesta.json").exists():
            rows.append(r)
    return rows


def answer(root: Path, req: str, pid: str, decision: str, nota: str, siempre: bool = False) -> int:
    pend = pending_permissions(root, req)
    if pid in ("ultimo", "último") and pend:
        pid = pend[-1]["id"]
    if pid in ("todos", "all"):
        ids = [r["id"] for r in pend]
    else:
        ids = [pid] if any(r["id"] == pid for r in pend) else []
    if not ids:
        print(f"❌ no hay un permiso pendiente «{pid}» en {req}", file=sys.stderr)
        return 1
    for i in ids:
        (permisos_dir(root, req) / f"{i}.respuesta.json").write_text(json.dumps(
            {"decision": decision, "nota": nota.strip(), "at": _now(), **({"siempre": True} if siempre else {}),
             "por": "sesión" if os.environ.get("CLAUDE_CODE_SESSION_ID") else "terminal"}, ensure_ascii=False) + "\n",
            encoding="utf-8")
        print(f"✓ {i}: {'aprobado' if decision == 'aprobar' else 'rechazado'}"
              + (" — y la regla queda aprendida para este proyecto (.claude/directo/permitir.json)" if siempre else ""))
    return 0


def list_permissions(root: Path, req: str) -> int:
    pend = pending_permissions(root, req)
    if not pend:
        print(f"sin permisos pendientes en {req}")
        return 0
    for r in pend:
        print(f"· {r['id']}  {r['resumen']}  (pedido {r.get('pedido_en', '')})")
        for line in str(r.get("detalle") or "").splitlines()[:8]:
            print(f"    {line[:160]}")
    print(f"→ kuraka relevo --req {req} --aprobar <id>|ultimo|todos   ·   --rechazar <id> [--nota \"…\"]")
    return 3


def directo_dir(root: Path) -> Path:
    return root / ".claude" / "directo"


def handoff_path(root: Path, req: str) -> Path:
    return directo_dir(root) / f"{req}.relevo.json"


def history_path(root: Path, req: str) -> Path:
    return directo_dir(root) / f"{req}.relevo.jsonl"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _append(p: Path, row: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def marcar(root: Path, req: str, siguiente: str, motivo: str, pendiente: "list[str]") -> int:
    if siguiente not in NEXT:
        print(f"❌ --marcar debe ser uno de {', '.join(NEXT)}", file=sys.stderr)
        return 2
    pendiente = [p for p in pendiente if p.strip()]
    if siguiente == "revision":
        done = review_rounds(root, req)
        if done >= MAX_REVIEW_ROUNDS:
            siguiente = "usuario"
            pendiente.append(f"Ya hubo {done} rondas de revisión y quedan hallazgos abiertos: ¿se arreglan sin otra "
                             "revisión, pasan a otro ticket, o se hace una tercera ronda? (si un HIGH reapareció en el "
                             "mismo archivo, la recomendación es rediseñar ese componente, no parcharlo otra vez)")
            print(f"⚠️  ya hubo {done} rondas de revisión (tope {MAX_REVIEW_ROUNDS}): queda marcado `usuario`.")
    row = {"req": req, "siguiente": siguiente, "motivo": motivo.strip(), "pendiente": pendiente,
           "session": os.environ.get("CLAUDE_CODE_SESSION_ID", ""), "at": _now()}
    p = handoff_path(root, req)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"✓ relevo marcado: {siguiente}" + (f" — {motivo.strip()}" if motivo.strip() else ""))
    if siguiente == "continuar":
        print("   terminá la sesión ahora: el relevo lanza la siguiente con el contexto limpio.")
    return 0


def review_rounds(root: Path, req: str) -> int:
    """Review rounds already persisted for the cycle: `<REQ>-<agent>.md` is round 1, `-r2.md` round 2…"""
    d = root / kc.config_docs_root(root) / "reviews"
    rounds = 0
    for f in d.glob(f"{req}-*.md") if d.is_dir() else []:
        if f.name.startswith("._") or "architect-reviewer" in f.name or "e2e-tester" in f.name:
            continue
        m = re.search(r"-r(\d+)\.md$", f.name)
        rounds = max(rounds, int(m.group(1)) if m else 1)
    return rounds


def estado_signature(root: Path, req: str) -> str:
    """Hash of the REQ document: a `continuar` that changed nothing is a loop."""
    p = root / kc.config_docs_root(root) / f"{req}.md"
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


DEFAULT_RELAY_MODEL = "opus"   # the relay WRITES the code: the plan's `heavy` tier (Opus on max/max-plus, Sonnet
                                # on pro/team, whose seats ration Opus), never Fable — 2026-12-02


def _cut(root: Path, model: str) -> int:
    spec = importlib.util.spec_from_file_location("kuraka_preflight_r", HERE / "kuraka-preflight.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.cut_tokens(root, model)


def relay_model(root: Path, asked: str = "") -> str:
    if asked:
        return asked
    try:
        text = (root / "kuraka.config.yaml").read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"^\s*relevo_modelo:\s*[\"']?([\w.\-\[\]]+)", text, re.M)
        if m:
            return m.group(1)
    except OSError:
        pass
    try:
        heavy = (json.loads((root / ".claude" / kc.MOUNT_MANIFEST_NAME).read_text(encoding="utf-8"))
                 .get("claude_plan_models") or {}).get("heavy")
        if heavy and heavy != "fable":
            return heavy
    except (OSError, json.JSONDecodeError):
        pass
    return DEFAULT_RELAY_MODEL


def session_footprint(session: str) -> dict:
    """Context the session ended at, and its model — what tells whether it cut where it should."""
    if not session:
        return {}
    paths = kc.session_transcripts([session])
    ctx, _ = kc.session_context(paths)
    model = kc.session_model(paths)
    return {"ctx": ctx, "model": model} if ctx else {}


def permissions(root: Path) -> dict:
    allow = list(ALLOW)
    try:
        text = (root / "kuraka.config.yaml").read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"^\s*relevo_permitir:\s*(.+)$", text, re.M)
        if m:
            allow += [x.strip().strip("\"'") for x in re.split(r",(?![^()]*\))", m.group(1).strip().strip("\"'"))
                      if x.strip()]
    except OSError:
        pass
    try:   # what the person taught with «aprobar siempre» in this project (kuraka-permisos.learn)
        learned = json.loads((root / ".claude" / "directo" / "permitir.json").read_text(encoding="utf-8"))
        allow += [r for r in learned if isinstance(r, str) and r.startswith("Bash(") and r not in allow]
    except (OSError, json.JSONDecodeError):
        pass
    return {"permissions": {"allow": allow, "deny": DENY, "defaultMode": "acceptEdits"}}


def claude_cmd(root: Path, req: str, model: str) -> "list[str]":
    exe = os.environ.get("KURAKA_CLAUDE_BIN") or shutil.which("claude") or "claude"
    prompt = (f"/kuraka-directo --continuar {req} --relevo\n\n"
              f"Sesión de relevo sin supervisión. Vault: {HERE} · proyecto: {root}. Escribí estas rutas LITERALES "
              "en cada comando: los permisos rechazan cualquier comando con variables de shell ($VAR, ${VAR}, $(…)).")
    cmd = [exe, "-p", prompt, "--output-format", "json",
           "--permission-mode", "acceptEdits", "--settings", json.dumps(permissions(root)),
           # what the lists do not settle is asked to the user, not refused (kuraka-permisos.py)
           "--mcp-config", json.dumps({"mcpServers": {PERM_SERVER: {
               "command": sys.executable, "args": [str(HERE / "kuraka-permisos.py"), str(root), "--req", req,
                                                   "--espera", str(PERM_WAIT)]}}}),
           "--permission-prompt-tool", f"mcp__{PERM_SERVER}__aprobar"]
    if model:
        cmd += ["--model", model]
    return cmd


def session_env(root: Path) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    env["KURAKA_RELEVO"] = "1"
    env["KURAKA_VAULT"] = str(HERE)
    # a permission may wait for the user: the MCP call must outlive that wait
    env.setdefault("MCP_TOOL_TIMEOUT", str((PERM_WAIT + 120) * 1000))
    return env


def run_session(root: Path, req: str, model: str, log: Path, env_extra: "dict | None" = None) -> dict:
    t0 = time.time()
    env = session_env(root)
    env.update(env_extra or {})
    try:
        r = subprocess.run(claude_cmd(root, req, model), cwd=root, env=env, capture_output=True,
                           text=True, timeout=SESSION_TIMEOUT)
        rc, out, err = r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        rc, out, err = 124, (e.stdout or "") if isinstance(e.stdout, str) else "", "timeout"
    except OSError as e:
        rc, out, err = 127, "", str(e)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(f"\n===== {_now()} sesión (exit {rc}) =====\n{out}\n{err}\n")
    res = {"exit": rc, "seconds": round(time.time() - t0, 1)}
    try:
        d = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
        res.update({"session": d.get("session_id", ""), "cost_usd": d.get("total_cost_usd"),
                    "turns": d.get("num_turns"), "result": str(d.get("result") or "")[-600:],
                    "is_error": bool(d.get("is_error"))})
    except Exception:
        res["result"] = (out or err)[-600:]
    return res


class Lock:
    def __init__(self, root: Path, req: str) -> None:
        self.p = directo_dir(root) / f"{req}.relevo.lock"

    def __enter__(self) -> "Lock":
        self.p.parent.mkdir(parents=True, exist_ok=True)
        if self.p.exists():
            try:
                pid = int(self.p.read_text().strip())
                os.kill(pid, 0)
                raise SystemExit(f"❌ ya hay un relevo corriendo para este ciclo (pid {pid})")
            except (ValueError, ProcessLookupError, PermissionError):
                pass
        self.p.write_text(str(os.getpid()))
        return self

    def __exit__(self, *exc) -> None:
        try:
            self.p.unlink()
        except OSError:
            pass


def relay(root: Path, req: str, max_sessions: int, model: str, tag: str = "",
          env_extra: "dict | None" = None) -> "tuple[str, dict]":
    """Run fresh sessions until the cycle needs the user, is done, or loops."""
    say = (lambda m: print(f"[{tag}] {m}", flush=True)) if tag else (lambda m: print(m, flush=True))
    decl = directo_dir(root) / f"{req}.json"
    if not decl.is_file():
        return "sin-ciclo", {"motivo": f"no existe {decl}: el ciclo se abre en la sesión interactiva (§0–§1)"}
    log = Path(os.environ.get("TMPDIR", "/tmp")) / "kuraka-relevo" / f"{req}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    last_sig, h = "", {}
    with Lock(root, req):
        for n in range(1, max_sessions + 1):
            if _read(decl).get("status") != "active":
                return "cerrado", {"motivo": f"la declaración ya no está activa ({_read(decl).get('status')})"}
            hp = handoff_path(root, req)
            if hp.exists():
                hp.unlink()
            say(f"▶ sesión {n} de {req} (log: {log})")
            res = run_session(root, req, model, log, env_extra)
            h = _read(hp)
            foot = session_footprint(str(res.get("session") or ""))
            _append(history_path(root, req), {"n": n, "at": _now(), **res, **foot, "siguiente": h.get("siguiente", ""),
                                              "motivo": h.get("motivo", "")})
            if h.get("siguiente") == "continuar" and foot.get("ctx"):
                cut = _cut(root, foot.get("model", ""))
                if foot["ctx"] < 0.8 * cut:
                    say(f"  ⚠ cortó a {foot['ctx'] // 1000}K, debajo del corte de {cut // 1000}K: cada sesión nueva "
                        "paga 70–170K por reorientarse — el skill pide cortar solo al llegar al corte")
            cost = f" · US$ {res['cost_usd']:.2f}" if isinstance(res.get("cost_usd"), (int, float)) else ""
            say(f"  terminó en {int(res['seconds'] // 60)} min{cost} → {h.get('siguiente') or 'sin relevo'}"
                + (f": {h.get('motivo')}" if h.get("motivo") else ""))
            if not h:
                return "sin-relevo", {"motivo": "la sesión terminó sin marcar qué sigue", "ultimo": res.get("result", ""),
                                      "log": str(log)}
            if h["siguiente"] != "continuar":
                return h["siguiente"], {**h, "log": str(log)}
            sig = estado_signature(root, req)
            if sig and sig == last_sig:
                return "atascado", {"motivo": "dos sesiones seguidas pidieron continuar sin cambiar el REQ", "log": str(log)}
            last_sig = sig
    return "tope", {"motivo": f"se alcanzó el tope de {max_sessions} sesiones", "log": str(log)}


# --- parts -----------------------------------------------------------------------

def _prefix(pat: str) -> str:
    return re.split(r"[*?\[]", pat, 1)[0].rstrip("/")


def overlap(a: "list[str]", b: "list[str]") -> bool:
    for x in map(_prefix, a):
        for y in map(_prefix, b):
            if not x or not y or x == y or x.startswith(y + "/") or y.startswith(x + "/"):
                return True
    return False


def code_dirty(root: Path) -> bool:
    docs = kc.config_docs_root(root).rstrip("/")
    r = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True)
    for line in r.stdout.splitlines():
        path = line[3:].strip().strip('"')
        if path and not (path.startswith(".claude/") or path.startswith(docs + "/") or path.startswith("._")):
            return True
    return r.returncode != 0


def plan_parts(root: Path, parts: "list[str]") -> "tuple[str, str]":
    if len(parts) < 2:
        return "secuencial", "una sola parte"
    decls = {p: _read(directo_dir(root) / f"{p}.json") for p in parts}
    missing = [p for p, d in decls.items() if not d]
    if missing:
        return "secuencial", f"sin declaración: {', '.join(missing)}"
    sin_rutas = [p for p, d in decls.items() if not d.get("rutas")]
    if sin_rutas:
        return "secuencial", f"sin `rutas` declaradas: {', '.join(sin_rutas)}"
    mig = [p for p, d in decls.items() if d.get("migracion")]
    if mig:
        return "secuencial", f"con migración (comparten la cadena de migraciones): {', '.join(mig)}"
    for i, a in enumerate(parts):
        for b in parts[i + 1:]:
            if overlap(decls[a]["rutas"], decls[b]["rutas"]):
                return "secuencial", f"{a} y {b} tocan las mismas rutas"
    if code_dirty(root):
        return "secuencial", "hay código sin commitear: las copias paralelas partirían sin él"
    return "paralelo", "rutas separadas, sin migraciones"


def compose_name(root: Path) -> str:
    for name in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"):
        p = root / name
        if p.is_file():
            m = re.search(r"^name:\s*['\"]?([\w-]+)", p.read_text(encoding="utf-8", errors="ignore"), re.M)
            return m.group(1) if m else re.sub(r"[^a-z0-9_-]", "", root.name.lower())
    return ""


def worktree(root: Path, part: str) -> Path:
    """<root>--<part> on branch <current>--<part>, with the gitignored Kuraka
    state (mounted .claude/, the process docs, .env files) copied in."""
    wt = root.parent / f"{root.name}--{part}"
    if not wt.exists():
        base = subprocess.run(["git", "branch", "--show-current"], cwd=root, capture_output=True, text=True).stdout.strip()
        branch = f"{base or 'relevo'}--{part}"
        r = subprocess.run(["git", "worktree", "add", "-b", branch, str(wt), "HEAD"], cwd=root,
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip())
    ignore = shutil.ignore_patterns("._*", "*.relevo.lock")
    shutil.copytree(root / ".claude", wt / ".claude", dirs_exist_ok=True, ignore=ignore)
    docs = kc.config_docs_root(root).rstrip("/")
    if (root / docs).is_dir():
        shutil.copytree(root / docs, wt / docs, dirs_exist_ok=True, ignore=ignore)
    for f in list(root.glob(".env")) + list(root.glob(".env.*")) + [root / "kuraka.config.yaml"]:
        if f.is_file() and not (wt / f.name).exists():
            shutil.copy2(f, wt / f.name)
    return wt


def run_parts(root: Path, parts: "list[str]", max_sessions: int, model: str) -> int:
    mode, why = plan_parts(root, parts)
    print(f"Partes: {', '.join(parts)} → {mode} ({why})")
    results: dict = {}
    if mode == "secuencial":
        for p in parts:
            state, info = relay(root, p, max_sessions, model, tag=p)
            results[p] = (state, info, root)
            if state not in ("listo", "cerrado"):
                print(f"⏸ {p} se detuvo en «{state}»: las partes siguientes esperan.")
                break
    else:
        cname = compose_name(root)
        extra = {"COMPOSE_PROJECT_NAME": cname} if cname else {}

        def one(p: str) -> None:
            try:
                wt = worktree(root, p)
            except Exception as e:  # noqa: BLE001
                results[p] = ("sin-copia", {"motivo": str(e)}, root)
                return
            state, info = relay(wt, p, max_sessions, model, tag=p, env_extra=extra)
            results[p] = (state, info, wt)

        threads = [threading.Thread(target=one, args=(p,)) for p in parts]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    return report(results, parallel=(mode == "paralelo"))


def report(results: dict, parallel: bool = False) -> int:
    worst = 0
    for p, (state, info, where) in results.items():
        icon = {"listo": "✅", "cerrado": "✅", "usuario": "❓", "revision": "🔎"}.get(state, "⚠️")
        print(f"{icon} {p}: {state}" + (f" — {info.get('motivo')}" if info.get("motivo") else ""))
        if parallel:
            print(f"   copia de trabajo: {where}")
        for q in info.get("pendiente") or []:
            print(f"   · {q}")
        if info.get("log"):
            print(f"   log: {info['log']}")
        if state == "revision":
            print("   la sesión interactiva lanza los revisores, guarda sus informes y vuelve a lanzar el relevo")
        worst = max(worst, 0 if state in ("listo", "cerrado") else 3 if state in ("usuario", "revision") else 1)
    return worst


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(prog="kuraka-relevo", description=__doc__.split("\n\n")[0])
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--req")
    ap.add_argument("--partes", default="", help="REQs separados por coma: una parte por ciclo")
    ap.add_argument("--max-sesiones", type=int, default=8)
    ap.add_argument("--modelo", default="", help="modelo de las sesiones (por defecto workflow.relevo_modelo, o opus)")
    ap.add_argument("--marcar", choices=NEXT, help="lo usa la sesión de relevo al terminar")
    ap.add_argument("--motivo", default="")
    ap.add_argument("--pendiente", action="append", default=[], help="pregunta para el usuario (repetible)")
    ap.add_argument("--permisos", action="store_true", help="listar los permisos que el relevo espera")
    ap.add_argument("--aprobar", metavar="ID", help="aprobar un permiso pendiente (id, «ultimo» o «todos»)")
    ap.add_argument("--siempre", action="store_true",
                    help="con --aprobar: aprender la regla para este proyecto y no volver a preguntar")
    ap.add_argument("--rechazar", metavar="ID", help="rechazar un permiso pendiente")
    ap.add_argument("--nota", default="", help="nota para la sesión al rechazar")
    a = ap.parse_args(argv)
    root = Path(a.root).expanduser().resolve()
    if a.permisos or a.aprobar or a.rechazar:
        if not a.req:
            ap.error("--permisos/--aprobar/--rechazar necesitan --req")
        if a.aprobar:
            return answer(root, a.req, a.aprobar, "aprobar", a.nota, a.siempre)
        if a.rechazar:
            return answer(root, a.req, a.rechazar, "rechazar", a.nota)
        return list_permissions(root, a.req)
    if a.marcar:
        if not a.req:
            ap.error("--marcar necesita --req")
        return marcar(root, a.req, a.marcar, a.motivo, a.pendiente)
    parts = [p.strip() for p in a.partes.split(",") if p.strip()]
    if parts:
        return run_parts(root, parts, a.max_sesiones, relay_model(root, a.modelo))
    if not a.req:
        ap.error("falta --req o --partes")
    state, info = relay(root, a.req, a.max_sesiones, relay_model(root, a.modelo))
    return report({a.req: (state, info, root)})


if __name__ == "__main__":
    sys.exit(main())
