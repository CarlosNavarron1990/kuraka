"""Directo con revisión: mode contract, write guard, mount shape and the
main-session spend that kuraka-close measures."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

VAULT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VAULT))
import kuraka_common as kc  # noqa: E402

GUARD = VAULT / "hooks" / "orchestrator_guard.py"
SKILL = VAULT / "skills" / "kuraka-directo.md"
CYCLE = "REQ-20261127-GUAI-1-demo"


# --- the mode's contract -------------------------------------------------------

def test_skill_keeps_the_reviewer_and_inherits_the_session_model():
    fm, body = kc.split_frontmatter(SKILL.read_text(encoding="utf-8"))
    assert fm["name"] == "kuraka-directo"
    # the session's model writes the code: no pinned model, and delegation stays
    # available because the independent review is a real subagent
    assert "model" not in fm and "disallowed-tools" not in fm
    assert fm.get("user-invocable") != "false"
    for needle in ("code-reviewer", "kuraka-preflight.py", "kuraka-ajuste.py",
                   "kuraka-close.py", "verify <project-root> --all", ".claude/directo/"):
        assert needle in body, needle
    assert "Do **not** preload `kuraka.md`" in body


def test_only_claude_receives_the_mode():
    assert kc.skill_mounted_on("kuraka-directo", "claude")
    for platform in ("agents", "codex", "cursor"):
        assert not kc.skill_mounted_on("kuraka-directo", platform)


def test_the_kuraka_command_short_circuits_to_directo_before_loading_the_pipeline():
    text = (VAULT / "commands" / "kuraka.md").read_text(encoding="utf-8")
    assert text.index("Directo short-circuit") < text.index(".claude/skills/kuraka.md")
    assert "--modo directo" in text and "kuraka-directo" in text


def test_modes_and_schema_know_the_mode():
    modes = (VAULT / "skills" / "kuraka-modes.md").read_text(encoding="utf-8")
    assert "## Mode: Directo" in modes
    assert (VAULT / "skills" / "kuraka-modes" / "SKILL.md").read_bytes() == modes.encode("utf-8")
    schema = json.loads((VAULT / "kuraka-artifacts" / "config-schema.json").read_text(encoding="utf-8"))
    assert "directo" in schema["properties"]["workflow"]["properties"]["default_mode"]["enum"]
    assert kc.normalize_mode("directo") == "directo" and kc.normalize_mode("Directo con revisión") == "directo"


def test_rule_17_is_scoped_to_the_orchestrator_files():
    """It is orchestrator guidance (≈7K tokens). Unscoped, Claude Code loads it
    into EVERY subagent of every cycle."""
    text = (VAULT / "rules" / "17-kuraka-token-optimizations.md").read_text(encoding="utf-8")
    head = text[:text.index("\n---", 3)]
    assert "\npaths:" in head and ".claude/skills/kuraka.md" in head
    cmd = (VAULT / "commands" / "kuraka.md").read_text(encoding="utf-8")
    assert "Read and apply rule `.claude/rules/17-kuraka-token-optimizations.md`" in cmd


# --- the write guard ----------------------------------------------------------

@pytest.fixture
def project(tmp_path):
    (tmp_path / "kuraka.config.yaml").write_text(
        "architecture:\n  paths:\n    backend_root: backend\n    tests_root: tests\n")
    (tmp_path / "backend").mkdir()
    (tmp_path / ".claude" / "directo").mkdir(parents=True)
    return tmp_path


def declare(project, filename=CYCLE, preflight=True, **overrides):
    state = {"schema_version": 1, "mode": "directo", "cycle_id": CYCLE,
             "status": "active", "objective": "x"}
    state.update(overrides)
    (project / ".claude" / "directo" / f"{filename}.json").write_text(json.dumps(state))
    if preflight:
        cp = project / "docs" / "process" / "checkpoints"
        cp.mkdir(parents=True, exist_ok=True)
        (cp / f"PREFLIGHT-{CYCLE}.json").write_text("{}")


def test_a_declared_cycle_cannot_write_code_before_its_preflight(project):
    """The first Directo cycle ran its preflight 22 minutes into the work."""
    declare(project, preflight=False)
    done = subprocess.run([sys.executable, str(GUARD)], text=True, capture_output=True,
                          input=json.dumps({"session_id": "session-A", "cwd": str(project),
                                            "tool_input": {"file_path": str(project / "backend/a.py")}}),
                          env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)})
    assert done.returncode == 2 and "kuraka-preflight.py" in done.stderr
    assert not (project / ".claude" / "directo" / f"{CYCLE}.owner").exists()
    declare(project)                                   # preflight ran
    assert guard(project, "backend/a.py") == 0


def guard(project, path, session="session-A", **extra):
    payload = {"session_id": session, "cwd": str(project), "tool_name": "Edit",
               "tool_input": {"file_path": str(project / path)}, **extra}
    return subprocess.run([sys.executable, str(GUARD)], input=json.dumps(payload), text=True,
                          capture_output=True,
                          env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)}).returncode


def test_without_a_declared_cycle_the_main_session_still_cannot_write_code(project):
    assert guard(project, "backend/a.py") == 2


def test_active_cycle_lets_its_own_session_write_any_code_file(project):
    declare(project)
    assert guard(project, "backend/a.py") == 0
    assert guard(project, "backend/deep/b.py") == 0 and guard(project, "tests/test_a.py") == 0
    owner = project / ".claude" / "directo" / f"{CYCLE}.owner"
    assert json.loads(owner.read_text())["session_id"] == "session-A"
    assert guard(project, "backend/a.py", session="session-B") == 2   # never inherited


@pytest.mark.parametrize("state", [
    {"status": "closed"}, {"status": "aborted"}, {"mode": "ultra-ahorro"},
    {"cycle_id": "REQ-20261127-OTRO"}, {"cycle_id": "../../x"},
])
def test_an_inactive_or_malformed_declaration_grants_nothing(project, state):
    declare(project, **state)
    assert guard(project, "backend/a.py") == 2


def test_no_session_identity_grants_nothing(project):
    declare(project)
    assert guard(project, "backend/a.py", session="") == 2


def test_a_later_session_continues_the_cycle_once_the_preflight_lists_it(project):
    """A long cycle is cut after its gates; the new session re-runs the preflight."""
    declare(project)
    assert guard(project, "backend/a.py") == 0                       # session-A owns it
    assert guard(project, "backend/a.py", session="session-B") == 2
    (project / "docs/process/checkpoints" / f"PREFLIGHT-{CYCLE}.json").write_text(
        json.dumps({"sessions": ["session-A", "session-B"]}))
    assert guard(project, "backend/a.py", session="session-B") == 0
    assert guard(project, "backend/a.py", session="session-C") == 2


def bash(project, command, session="session-A", cwd=None):
    payload = {"session_id": session, "cwd": str(cwd or project), "tool_name": "Bash",
               "tool_input": {"command": command}}
    return subprocess.run([sys.executable, str(GUARD)], input=json.dumps(payload), text=True,
                          capture_output=True,
                          env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)}).returncode


WRITES = [
    "cat > backend/a.py <<'EOF'\nx = 1\nEOF",
    "echo x >> backend/a.py",
    "cd backend && cat > a.py <<'EOF'\nx\nEOF",
    'cd "$CLAUDE_PROJECT_DIR/backend" && sed -i \'\' \'s/a/b/\' a.py',
    "printf x | tee backend/a.py",
    "cp /tmp/draft.py backend/a.py",
    "python3 - <<'EOF'\nopen('backend/a.py', 'w').write('x')\nEOF",
    "cd backend && python3 - <<'EOF'\np='a.py'\ns=open(p).read()\nopen(p,'w').write(s)\nEOF",
    "python3 - <<'EOF'\nfrom pathlib import Path\nPath('backend/a.py').write_text('x')\nEOF",
]
READS = [
    "pytest backend/tests -q > /tmp/out.log 2>&1; tail -5 /tmp/out.log",
    "grep -rn 'def f() -> None' backend | head",
    "cd backend && make test 2>&1 | tail -20",
    "cat backend/a.py",
    "git diff -- backend > docs/process/diff.patch",
    "python3 - <<'EOF'\nif 3 > 2: print(open('backend/a.py').read())\nEOF",
    "python3 - <<'EOF'\ns=open('backend/a.py').read()\nopen('/tmp/copy.py','w').write(s)\nEOF",
    "ruff check backend && echo ok",
]


@pytest.mark.parametrize("command", WRITES)
def test_a_shell_write_under_a_code_root_is_the_same_write(project, command):
    """One Directo cycle made 70 of its 74 code edits through Bash: the guard saw 4."""
    (project / "backend" / "a.py").write_text("a\n")
    assert bash(project, command) == 2                # no cycle: the orchestrator does not write code
    declare(project, preflight=False)
    assert bash(project, command) == 2                # declared, not opened
    declare(project)
    assert bash(project, command) == 0                # the cycle's own session
    assert bash(project, command, session="session-B") == 2


@pytest.mark.parametrize("command", READS)
def test_a_shell_command_that_only_reads_code_is_never_blocked(project, command):
    (project / "backend" / "a.py").write_text("a\n")
    assert bash(project, command) == 0


def test_a_subagent_shell_write_is_not_the_guards_business(project):
    payload = {"session_id": "s", "cwd": str(project), "tool_name": "Bash", "agent_id": "a1",
               "tool_input": {"command": "echo x > backend/a.py"}}
    assert subprocess.run([sys.executable, str(GUARD)], input=json.dumps(payload), text=True,
                          capture_output=True,
                          env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)}).returncode == 0


def test_the_mount_wires_the_guard_to_bash_too():
    wiring = json.loads((VAULT / "hooks" / "settings-hooks.json").read_text())["hooks"]["PreToolUse"]
    by = {e["matcher"]: " ".join(h["command"] for h in e["hooks"]) for e in wiring}
    assert "orchestrator_guard.py" in by["Bash"] and "orchestrator_guard.py" in by["Write|Edit|MultiEdit|NotebookEdit"]


# --- mount --------------------------------------------------------------------

def test_a_real_claude_mount_registers_the_mode_and_ignores_its_state(tmp_path):
    (tmp_path / ".claude" / "agents").mkdir(parents=True)
    (tmp_path / "kuraka.config.yaml").write_text("project:\n  name: directo-fixture\n")
    done = subprocess.run([sys.executable, str(VAULT / "kuraka-mount.py"), str(tmp_path), "--update"],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (tmp_path / ".claude/skills/kuraka-directo/SKILL.md").is_file()
    assert ".claude/directo/" in (tmp_path / ".gitignore").read_text()
    assert kc.detect_overrides(tmp_path, VAULT, platform="claude") == []


# --- kuraka-close measures the main session -------------------------------------

def test_close_stamps_the_main_sessions_real_spend(tmp_path):
    req = "REQ-20261114-X-demo"
    store = tmp_path / "vault"
    (store / "projects" / "app").mkdir(parents=True)
    shutil.copy2(VAULT / "SUITE-VERSION", store / "SUITE-VERSION")
    shutil.copytree(VAULT / "agents", store / "agents")
    proj = tmp_path / "proj"
    (proj / ".claude" / "agents").mkdir(parents=True)
    (proj / "kuraka.config.yaml").write_text(
        "project:\n  name: app\nstack:\n  backend:\n"
        f"    test_cmd: \"{sys.executable} -c pass\"\n    lint_cmd: \"{sys.executable} -c pass\"\n")
    kc.write_mount_manifest(proj, store, ("agents",), platform="claude")
    (store / "projects" / "app" / "registry.md").write_text(f"---\nname: app\npath: {proj}\n---\n")
    dp = proj / "docs" / "process"
    (dp / "agent-retrospectives").mkdir(parents=True)
    (dp / f"{req}.md").write_text("# req\n")
    (dp / "agent-retrospectives" / f"RETRO-{req}.md").write_text("# retro\n\n## Confidence: HIGH\n")

    cfg = tmp_path / "claude-home"
    tdir = cfg / "projects" / "-some-project"
    tdir.mkdir(parents=True)
    sid = "sess-directo-0001"

    def turn(mid, ts, out):
        return {"timestamp": ts, "type": "assistant",
                "message": {"id": mid, "role": "assistant",
                            "usage": {"input_tokens": 10, "cache_creation_input_tokens": 1000,
                                      "cache_read_input_tokens": 50000, "output_tokens": out}}}
    rows = [turn("old", "2000-01-01T00:00:00.000Z", 999),          # before the cycle opened
            turn("m1", "2099-01-01T00:00:01.000Z", 100),
            turn("m1", "2099-01-01T00:00:02.000Z", 300),            # same message, final usage
            turn("m2", "2099-01-01T00:00:03.000Z", 200)]
    (tdir / f"{sid}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")

    env = {**os.environ, "CLAUDE_CODE_SESSION_ID": sid, "CLAUDE_CONFIG_DIR": str(cfg), "HOME": str(tmp_path)}
    r = subprocess.run([sys.executable, str(VAULT / "kuraka-preflight.py"), str(proj), "--vault", str(store),
                        "--req", req, "--mode", "directo", "--size", "M"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run([sys.executable, str(VAULT / "kuraka-close.py"), str(proj), "--vault", str(store),
                        "--req", req, "--sin-pruebas-bloqueadas", "prueba"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "sesión principal: 2 turno(s)" in r.stdout
    meta = (store / "projects" / "app" / "cycles" / req / "meta.yaml").read_text()
    assert 'mode: "directo"' in meta and "sesion_turnos: 2" in meta
    assert "sesion_salida: 500" in meta and "sesion_cache_lectura: 100000" in meta


# --- the two rules kuraka-close enforces for Directo ---------------------------

def _directo_project(tmp_path, req):
    store = tmp_path / "vault"
    (store / "projects" / "app").mkdir(parents=True)
    shutil.copy2(VAULT / "SUITE-VERSION", store / "SUITE-VERSION")
    shutil.copytree(VAULT / "agents", store / "agents")
    proj = tmp_path / "proj"
    (proj / ".claude" / "agents").mkdir(parents=True)
    (proj / ".claude" / "directo").mkdir()
    (proj / "kuraka.config.yaml").write_text("project:\n  name: app\n")
    kc.write_mount_manifest(proj, store, ("agents",), platform="claude")
    (store / "projects" / "app" / "registry.md").write_text(f"---\nname: app\npath: {proj}\n---\n")
    dp = proj / "docs" / "process"
    for d in ("agent-retrospectives", "reviews", "agent-telemetry", "checkpoints"):
        (dp / d).mkdir(parents=True)
    (dp / f"{req}.md").write_text("# req\n")
    (dp / "agent-retrospectives" / f"RETRO-{req}.md").write_text("# retro\n\n## Confidence: HIGH\n")
    (dp / "checkpoints" / f"PREFLIGHT-{req}.json").write_text(json.dumps(
        {"started_at": "2099-01-01T00:00:00+00:00", "mode": "directo", "size": "M", "sessions": ["s1"]}))
    (dp / "checkpoints" / f"TESTLOCK-{req}.json").write_text(json.dumps({"req": req, "files": {}, "unlocks": []}))
    return store, proj, dp


def _close(proj, store, req, *extra):
    return subprocess.run([sys.executable, str(VAULT / "kuraka-close.py"), str(proj), "--vault", str(store),
                           "--req", req, *extra], capture_output=True, text=True)


def _run_rows(*agents):
    rows = []
    for i, agent in enumerate(agents):
        rows.append({"ts": f"2099-01-01T00:0{i}:00+00:00", "event": "launch", "agent_id": f"a{i}",
                     "agent": agent, "session_id": "s1"})
        rows.append({"ts": f"2099-01-01T00:0{i}:30+00:00", "event": "stop", "agent_id": f"a{i}",
                     "agent": agent, "session_id": "s1", "total_tokens": 1000, "seq": i})
    return "\n".join(json.dumps(r) for r in rows) + "\n"


def test_close_refuses_a_blocking_review_without_a_second_pass(tmp_path):
    req = "REQ-20261127-C18-estructura-academica"
    store, proj, dp = _directo_project(tmp_path, req)
    (proj / ".claude" / "directo" / f"{req}.json").write_text(json.dumps(
        {"mode": "directo", "cycle_id": req, "status": "closed",
         "gates": [{"cmd": "make ci", "exit": 0}]}))
    # named by the REQ head, as the first real cycle did
    (dp / "reviews" / "REQ-20261127-C18-code-reviewer.md").write_text(
        "| # | Sev | Where | What |\n|---|---|---|---|\n| 1 | BLOCKER | tests/x.py:58 | conteo viejo |\n")
    (dp / "reviews" / "REQ-20261127-C18-security-reviewer.md").write_text(
        "**Verdict:** APPROVED (sin CRITICAL ni HIGH)\n| 1 | MEDIUM | a.py | x |\n")
    (dp / "agent-telemetry" / "HOOK-LOG.jsonl").write_text(_run_rows("code-reviewer", "security-reviewer"))
    r = _close(proj, store, req, "--sin-aceptacion", "prueba")
    assert r.returncode == 1 and "no hubo segunda pasada" in r.stdout
    assert "security-reviewer reportó" not in r.stdout          # prose mentioning CRITICAL is not a finding
    r = _close(proj, store, req, "--sin-aceptacion", "prueba", "--sin-segunda-revision", "lo asumo")
    assert r.returncode == 0, r.stdout + r.stderr
    # the reviewer ran twice -> satisfied without the waiver
    (dp / "agent-telemetry" / "HOOK-LOG.jsonl").write_text(
        _run_rows("code-reviewer", "security-reviewer", "code-reviewer"))
    r = _close(proj, store, req, "--sin-aceptacion", "prueba")
    assert r.returncode == 0 and "bloqueante con segunda pasada" in r.stdout


def test_close_reads_the_gates_a_script_measured_not_the_ones_typed(tmp_path):
    req = "REQ-20261128-C19-demo"
    store, proj, dp = _directo_project(tmp_path, req)
    decl = proj / ".claude" / "directo" / f"{req}.json"
    decl.write_text(json.dumps({"mode": "directo", "cycle_id": req, "status": "closed"}))
    r = _close(proj, store, req, "--sin-aceptacion", "prueba")
    assert r.returncode == 0 and "no hay registro de gates" in r.stdout
    # typed by the model: accepted only as a fallback, and said so
    decl.write_text(json.dumps({"mode": "directo", "cycle_id": req, "status": "closed",
                                "gates": [{"cmd": "make ci", "exit": 0}]}))
    assert "declarados a mano" in _close(proj, store, req, "--sin-aceptacion", "prueba").stdout
    # measured by kuraka-gates: red wins over whatever the declaration says
    (dp / "checkpoints" / f"GATES-{req}.json").write_text(json.dumps(
        {"req": req, "ran_at": "2099-01-01T00:00:00+00:00", "green": False,
         "gates": [{"gate": "backend.test_cmd", "cmd": "make t", "exit": 2}]}))
    assert "alguno en ROJO" in _close(proj, store, req, "--sin-aceptacion", "prueba").stdout
    (dp / "checkpoints" / f"GATES-{req}.json").write_text(json.dumps(
        {"req": req, "ran_at": "2099-01-01T00:00:00+00:00", "green": True,
         "gates": [{"gate": "backend.test_cmd", "cmd": "make t", "exit": 0}]}))
    assert "gates medidos en verde (1)" in _close(proj, store, req, "--sin-aceptacion", "prueba").stdout


def test_preflight_warns_when_the_session_is_already_heavy(tmp_path):
    cfg = tmp_path / "claude-home"
    (cfg / "projects" / "-p").mkdir(parents=True)
    sid = "sess-heavy-0001"
    (cfg / "projects" / "-p" / f"{sid}.jsonl").write_text(json.dumps(
        {"timestamp": "2099-01-01T00:00:00Z", "type": "assistant",
         "message": {"id": "m1", "usage": {"input_tokens": 10, "cache_creation_input_tokens": 20000,
                                           "cache_read_input_tokens": 400000, "output_tokens": 5}}}) + "\n")
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "kuraka.config.yaml").write_text(
        "project:\n  name: app\nstack:\n  backend:\n"
        f"    test_cmd: \"{sys.executable} -c pass\"\n    lint_cmd: \"{sys.executable} -c pass\"\n")
    env = {**os.environ, "CLAUDE_CODE_SESSION_ID": sid, "CLAUDE_CONFIG_DIR": str(cfg), "HOME": str(tmp_path)}
    r = subprocess.run([sys.executable, str(VAULT / "kuraka-preflight.py"), str(proj), "--vault", str(tmp_path / "v"),
                        "--req", "REQ-20261128-X", "--mode", "directo"], capture_output=True, text=True, env=env)
    assert "~420K tokens de contexto" in r.stdout and "sesión nueva" in r.stdout


def test_close_demands_the_review_findings_resolved_and_written_in_the_req(tmp_path):
    """guai-azure 3964 closed before the project's reviewer ran and 22 findings were fixed after the close:
    the resolution belongs to the cycle — written in the REQ's table, measured in meta.yaml."""
    req = "REQ-20261204-GUAI-3964"
    store, proj, dp = _directo_project(tmp_path, req)
    (proj / ".claude" / "directo" / f"{req}.json").write_text(json.dumps({"mode": "directo", "cycle_id": req,
                                                                          "status": "active"}))
    (dp / "reviews" / f"{req}-revisor-observaciones.md").write_text(
        "# R\n**IMPORTANT 1 · a**\n**MINOR 2 · b**\n\nVEREDICTO: CON OBSERVACIONES (1 IMPORTANT, 1 MINOR)\n")
    r = _close(proj, store, req, "--no-backup", "--sin-aceptacion", "prueba", "--sin-gates-verdes", "prueba")
    assert r.returncode == 1 and "no las anota en `## Observaciones de la revisión`" in r.stdout, r.stdout
    (dp / f"{req}.md").write_text("# req\n## Observaciones de la revisión\n| revisor | # | sev | obs | estado |\n"
                                  "|---|---|---|---|---|\n| revisor-observaciones | 1 | IMPORTANT | a | abierta |\n"
                                  "| revisor-observaciones | 2 | MINOR | b | aplicado |\n")
    r = _close(proj, store, req, "--no-backup", "--sin-aceptacion", "prueba", "--sin-gates-verdes", "prueba")
    assert r.returncode == 1 and "1 de 2 observación(es) siguen abiertas" in r.stdout, r.stdout
    (dp / f"{req}.md").write_text((dp / f"{req}.md").read_text().replace("| abierta |", "| resuelta (x.py:3) |"))
    r = _close(proj, store, req, "--no-backup", "--sin-aceptacion", "prueba", "--sin-gates-verdes", "prueba")
    assert "revisor-observaciones: 2/2 observación(es) resueltas" in r.stdout, r.stdout
    assert "Observaciones" not in "".join(l for l in r.stdout.splitlines() if "✗" in l)


def test_close_demands_the_projects_extra_reviewer(tmp_path):
    req = "REQ-20261204-GUAI-3965"
    store, proj, dp = _directo_project(tmp_path, req)
    (proj / "kuraka.config.yaml").write_text("project:\n  name: app\nworkflow:\n  revisores_extra: revisor-observaciones\n")
    (proj / ".claude" / "directo" / f"{req}.json").write_text(json.dumps({"mode": "directo", "cycle_id": req,
                                                                          "status": "active"}))
    r = _close(proj, store, req, "--no-backup", "--sin-aceptacion", "prueba", "--sin-gates-verdes", "prueba")
    assert r.returncode == 1 and "`revisor-observaciones` (workflow.revisores_extra) no revisó" in r.stdout, r.stdout


def test_revision_numbers_reach_meta_yaml(tmp_path):
    d = tmp_path / "c"
    d.mkdir()
    (d / "meta.yaml").write_text("req: R\n")
    (d / f"R{kc.TELEMETRY_SUFFIX}").write_text(json.dumps({"source": "hook-derived", "mode": "directo", "runs": [],
                                                           "revision": {"observaciones": 27, "resueltas": 27, "rondas": 2}}))
    kc._attach_metrics(d)
    meta = (d / "meta.yaml").read_text()
    assert "observaciones: 27" in meta and "observaciones_resueltas: 27" in meta and "rondas_revision: 2" in meta
