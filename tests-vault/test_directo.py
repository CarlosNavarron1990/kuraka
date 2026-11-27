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


def declare(project, filename=CYCLE, **overrides):
    state = {"schema_version": 1, "mode": "directo", "cycle_id": CYCLE,
             "status": "active", "objective": "x"}
    state.update(overrides)
    (project / ".claude" / "directo" / f"{filename}.json").write_text(json.dumps(state))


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
                        "--req", req], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "sesión principal: 2 turno(s)" in r.stdout
    meta = (store / "projects" / "app" / "cycles" / req / "meta.yaml").read_text()
    assert 'mode: "directo"' in meta and "sesion_turnos: 2" in meta
    assert "sesion_salida: 500" in meta and "sesion_cache_lectura: 100000" in meta
