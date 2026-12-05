"""kuraka-gates, kuraka-oficio, kuraka-prcheck and the review-round mode."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

VAULT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VAULT))
import kuraka_common as kc  # noqa: E402

PY = sys.executable


def run(script: str, *args: str, cwd=None):
    return subprocess.run([PY, str(VAULT / script), *args], capture_output=True, text=True, cwd=cwd)


def git(root: Path, *args: str) -> str:
    r = subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false", *args],
                       cwd=root, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def project(tmp_path: Path, test="-c pass", lint="-c pass", extra="") -> Path:
    root = tmp_path / "app"
    root.mkdir()
    (root / "kuraka.config.yaml").write_text(
        "project:\n  name: app\nstack:\n  backend:\n"
        f"    test_cmd: \"{PY} {test}\"\n    lint_cmd: \"{PY} {lint}\"\n"
        "  database:\n    migration_tool: alembic\n"
        "architecture:\n  paths:\n    backend_root: backend\n    frontend_root: frontend\n"
        "    migrations_root: backend/migrations\n    docs_process_root: docs/process/\n" + extra)
    return root


# --- kuraka-gates ---------------------------------------------------------------

def test_gates_runs_every_command_and_records_the_exit_codes(tmp_path):
    root = project(tmp_path, extra="workflow:\n  pre_review_cmd: \"" + PY + " -c pass\"\n")
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1")
    assert r.returncode == 0, r.stdout + r.stderr
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert rec["green"] and [g["gate"] for g in rec["gates"]] == [
        "backend.lint_cmd", "workflow.pre_review_cmd", "backend.test_cmd"]   # cheap gates first
    assert all(g["exit"] == 0 for g in rec["gates"])


def test_gates_a_red_gate_is_exit_1_and_is_written_down(tmp_path):
    red = tmp_path / "red.py"
    red.write_text("import sys\nprint('3 failed')\nsys.exit(3)\n")
    root = project(tmp_path, test=str(red))
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1")
    assert r.returncode == 1 and "ROJO" in r.stdout
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    test = next(g for g in rec["gates"] if g["gate"] == "backend.test_cmd")
    assert not rec["green"] and test["exit"] == 3 and "3 failed" in " ".join(test["tail"])


def test_gates_do_not_start_the_suite_while_a_cheap_gate_is_red(tmp_path):
    """A 32-minute suite launched with lint in red is 32 minutes for a known verdict."""
    red = tmp_path / "red.py"
    red.write_text("import sys\nsys.exit(1)\n")
    marker = tmp_path / "suite-ran"
    suite = tmp_path / "suite.py"
    suite.write_text(f"open({str(marker)!r}, 'w').close()\n")
    root = project(tmp_path, test=str(suite), extra="workflow:\n  pre_review_cmd: \"" + PY + " " + str(red) + "\"\n")
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1")
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert r.returncode == 1 and not rec["green"] and not marker.exists()
    assert next(g for g in rec["gates"] if g["gate"] == "backend.test_cmd")["exit"] is None
    assert run("kuraka-gates.py", str(root), "--req", "REQ-1", "--todo").returncode == 1 and marker.exists()


def test_gates_say_when_the_session_is_heavy_enough_to_cut(tmp_path):
    import os
    home = tmp_path / "claude-home"
    (home / "projects" / "-p").mkdir(parents=True)
    (home / "projects" / "-p" / "sess-heavy-0002.jsonl").write_text(json.dumps(
        {"type": "assistant", "message": {"id": "m1", "usage": {
            "input_tokens": 1, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 650000,
            "output_tokens": 1}}}) + "\n")
    root = project(tmp_path)
    env = {**os.environ, "CLAUDE_CODE_SESSION_ID": "sess-heavy-0002", "CLAUDE_CONFIG_DIR": str(home), "HOME": str(tmp_path)}
    r = subprocess.run([PY, str(VAULT / "kuraka-gates.py"), str(root), "--req", "REQ-1"],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0 and "kuraka-relevo.py" in r.stdout
    assert json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())["context_tokens"] == 650001


def test_the_gate_timeout_comes_from_the_config(tmp_path):
    slow = tmp_path / "slow.py"
    slow.write_text("import time\ntime.sleep(3)\n")
    root = project(tmp_path, test=str(slow), extra="workflow:\n  gate_timeout: 1\n")
    r = run("kuraka-preflight.py", str(root), "--vault", str(tmp_path / "v"), "--tests")
    assert r.returncode == 1 and "workflow.gate_timeout" in r.stdout and "SIN veredicto" in r.stdout


# --- kuraka-oficio --------------------------------------------------------------

def test_oficio_lists_the_craft_of_the_layers_touched(tmp_path):
    root = project(tmp_path)
    c = root / ".claude"
    (c / "agents" / "contexts").mkdir(parents=True)
    (c / "project" / "agents").mkdir(parents=True)
    (c / "project" / "lessons-learned").mkdir()
    (c / "project" / "conventions").mkdir()
    for name in ("backend-developer", "frontend-developer", "test-engineer"):
        (c / "agents" / "contexts" / f"{name}-rules.md").write_text("reglas\n")
    (c / "project" / "agents" / "backend-developer.append.md").write_text("añadido\n")
    (c / "project" / "conventions" / "naming.md").write_text("nombres\n")
    (c / "project" / "lessons-learned" / "LL-001-x.md").write_text(
        "---\nid: LL-001\napplies_to: backend-developer, test-engineer\n---\nlección\n")
    (c / "project" / "lessons-learned" / "LL-002-y.md").write_text(
        "---\nid: LL-002\napplies_to: frontend-developer\n---\nlección\n")
    out = json.loads(run("kuraka-oficio.py", str(root), "--capas", "backend", "--json").stdout)
    paths = [i["path"] for i in out["leer"]]
    assert ".claude/agents/contexts/backend-developer-rules.md" in paths
    assert ".claude/project/agents/backend-developer.append.md" in paths
    assert ".claude/project/lessons-learned/LL-001-x.md" in paths
    assert ".claude/project/conventions/naming.md" in paths
    assert not any("frontend" in p or "LL-002" in p for p in paths)
    text = run("kuraka-oficio.py", str(root), "--capas", "frontend").stdout
    assert "LL-002-y.md" in text and "ABRILO antes de escribir la pantalla" in text


# --- kuraka-prcheck -------------------------------------------------------------

def repo(tmp_path: Path) -> Path:
    root = project(tmp_path)
    git(root, "init", "-q", "-b", "develop")
    (root / "backend").mkdir()
    (root / "backend" / "a.py").write_text("x = 1\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "switch", "-q", "-c", "feature/ABC-1-demo")
    return root


def test_prcheck_passes_a_small_clean_branch(tmp_path):
    root = repo(tmp_path)
    (root / "backend" / "b.py").write_text("y = 2\n")
    r = run("kuraka-prcheck.py", str(root), "--base", "develop")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "lista para pedir revisión" in r.stdout


def test_prcheck_fails_on_process_residue_in_added_lines_and_description(tmp_path):
    root = repo(tmp_path)
    (root / "backend" / "b.py").write_text("# Oráculo: TEST-PLAN-ABC-1 §E + SCHEMA-FROZEN §1\ny = 2\n")
    (root / "docs" / "process").mkdir(parents=True)
    (root / "docs" / "process" / "REQ-20261128-ABC-1.md").write_text("REQ-20261128-ABC-1 se permite aquí\n")
    desc = tmp_path / "desc.md"
    desc.write_text("Arreglo.\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)\n")
    r = run("kuraka-prcheck.py", str(root), "--base", "develop", "--descripcion", str(desc))
    assert r.returncode == 1 and "[restos]" in r.stdout
    assert "backend/b.py" in r.stdout and "descripción:3" in r.stdout
    assert "REQ-20261128-ABC-1.md" not in r.stdout


def test_prcheck_warns_on_size_mixed_tickets_and_growth_after_review(tmp_path):
    root = repo(tmp_path)
    (root / "backend" / "b.py").write_text("y = 2\n" * 40)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "feat: ABC-1 y de paso XYZ-9")
    r = run("kuraka-prcheck.py", str(root), "--base", "develop", "--max-lineas", "20", "--marcar-revision")
    assert r.returncode == 0 and "supera el tope de 20" in r.stdout and "mezcla 2 tickets" in r.stdout
    assert run("kuraka-prcheck.py", str(root), "--base", "develop", "--max-lineas", "20",
               "--estricto").returncode == 1
    (root / "backend" / "c.py").write_text("z = 3\n" * 30)          # scope added with the PR open
    r = run("kuraka-prcheck.py", str(root), "--base", "develop")
    assert "[crecimiento]" in r.stdout and "+30 líneas" in r.stdout


def test_prcheck_fails_on_two_migration_heads(tmp_path):
    root = repo(tmp_path)
    mig = root / "backend" / "migrations"
    mig.mkdir()
    (mig / "0001_a.py").write_text('revision = "a1"\ndown_revision = None\n')
    (mig / "0002_b.py").write_text('revision = "b2"\ndown_revision = "a1"\n')
    assert run("kuraka-prcheck.py", str(root), "--base", "develop").returncode == 0
    (mig / "0002_c.py").write_text('revision = "c3"\ndown_revision = "a1"\n')
    r = run("kuraka-prcheck.py", str(root), "--base", "develop")
    assert r.returncode == 1 and "[migraciones]" in r.stdout and "2 heads" in r.stdout


# --- the review-round mode --------------------------------------------------------

def test_ronda_skill_is_claude_only_and_carries_its_rules():
    text = (VAULT / "skills" / "kuraka-ronda.md").read_text(encoding="utf-8")
    fm, body = kc.split_frontmatter(text)
    assert fm["name"] == "kuraka-ronda" and "model" not in fm
    assert kc.skill_mounted_on("kuraka-ronda", "claude") and not kc.skill_mounted_on("kuraka-ronda", "codex")
    for needle in ("kuraka-gates.py", "kuraka-prcheck.py", "kuraka-oficio.py", "code-reviewer",
                   "No new scope", "No refactor to satisfy a checker", "Red first", '"mode": "directo"'):
        assert needle in body, needle
    assert kc.normalize_mode("ronda") == "ronda"
    assert "kuraka-ronda" in (VAULT / "commands" / "kuraka.md").read_text(encoding="utf-8")


def test_directo_skill_uses_the_scripts_instead_of_self_reported_steps():
    body = (VAULT / "skills" / "kuraka-directo.md").read_text(encoding="utf-8")
    for needle in ("kuraka-oficio.py", "kuraka-gates.py", "kuraka-prcheck.py", "e2e-tester",
                   "Concurrency is designed once", "/kuraka-ronda", "kuraka-testlock.py\" lock",
                   "architect-reviewer", "Tamaño estimado", "--sin-e2e"):
        assert needle in body, needle
    assert '"gates": [{"cmd"' not in body      # the model no longer types its own gate results


# --- gates: late lessons, failing tests, reusable baseline ------------------------

def _lesson(root: Path, name: str, extra: str) -> None:
    d = root / ".claude" / "project" / "lessons-learned"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(f"---\nid: {name[:6]}\ntitle: registro de {name[:6]}\napplies_to: [backend-developer]\n{extra}---\ncuerpo\n")


def test_gates_stop_before_the_suite_on_a_lesson_the_diff_activated_and_pass_the_next_time(tmp_path):
    root = project(tmp_path, test="-c \"open('suite-ran','w').write('x')\"")
    _lesson(root, "LL-011-registro.md", "paths: [backend/alembic/**]\n")
    _lesson(root, "LL-012-otra.md", "paths: [frontend/**]\n")
    _lesson(root, "LL-013-delegada.md", "paths: [backend/**]\nmodos: [delegado]\n")
    (root / "backend" / "alembic").mkdir(parents=True)
    (root / "backend" / "alembic" / "0002.py").write_text("x\n")
    git(root, "init", "-q")
    first = run("kuraka-gates.py", str(root), "--req", "REQ-1")
    assert first.returncode == 1 and "LL-011-registro.md" in first.stdout, first.stdout
    assert "LL-012" not in first.stdout and "LL-013" not in first.stdout
    assert not (root / "suite-ran").exists()
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert rec["green"] is False and rec["lecciones_tardias"] == ["LL-011-registro.md"]
    second = run("kuraka-gates.py", str(root), "--req", "REQ-1")
    assert second.returncode == 0 and "📌" not in second.stdout, second.stdout


def test_a_red_suite_names_its_failing_tests_and_keeps_the_whole_output(tmp_path):
    noise = "; ".join(f"print('ruido {i}')" for i in range(3))
    root = project(tmp_path, test=f"-c \"{noise}; print('FAILED tests/test_a.py::test_x - assert 1 == 2'); "
                                  f"[print('linea', i) for i in range(40)]; raise SystemExit(1)\"")
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1")
    assert r.returncode == 1 and "FAILED tests/test_a.py::test_x" in r.stdout, r.stdout
    gate = [g for g in json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())["gates"]
            if g["exit"] == 1][0]
    assert gate["failed"] == ["FAILED tests/test_a.py::test_x - assert 1 == 2"]
    assert "ruido 0" in Path(gate["log"]).read_text()


def test_the_baseline_is_taken_from_a_green_gates_run_over_the_same_code(tmp_path):
    root = project(tmp_path, test="-c \"open('runs','a').write('x')\"")
    git(root, "init", "-q"), git(root, "add", "-A"), git(root, "commit", "-qm", "base")
    assert run("kuraka-gates.py", str(root), "--req", "REQ-0").returncode == 0
    runs = len((root / "runs").read_text())
    git(root, "add", "-A"), git(root, "commit", "-qm", "cierre del ciclo anterior")   # a commit changes no code
    r = run("kuraka-preflight.py", str(root), "--req", "REQ-1", "--mode", "directo", "--size", "S", "--tests")
    pre = json.loads((root / "docs/process/checkpoints/PREFLIGHT-REQ-1.json").read_text())
    assert "GATES-REQ-0.json" in r.stdout + r.stderr, r.stdout + r.stderr
    assert pre["baseline"] and pre["baseline"][0]["reused_from"] == "GATES-REQ-0.json"
    assert len((root / "runs").read_text()) == runs
    (root / "backend").mkdir(exist_ok=True)
    (root / "backend" / "nuevo.py").write_text("x = 1\n")                             # the code moved: measure again
    run("kuraka-preflight.py", str(root), "--req", "REQ-2", "--mode", "directo", "--size", "S", "--tests")
    assert len((root / "runs").read_text()) == runs + 1


# --- gates: fast test gate, one slow suite per cycle, the cut that cannot be skipped ----

def _slow_history(root: Path, seconds: float = 2900.0) -> None:
    d = root / "docs" / "process" / "checkpoints"
    d.mkdir(parents=True, exist_ok=True)
    (d / "GATES-REQ-0.json").write_text(json.dumps({
        "req": "REQ-0", "ran_at": "2026-01-01T00:00:00+00:00", "green": True, "partial": False,
        "gates": [{"gate": "backend.test_cmd", "exit": 0, "seconds": seconds}]}))


def _heavy_env(tmp_path: Path, sid: str, tokens: int = 650000) -> dict:
    import os
    home = tmp_path / "claude-home"
    (home / "projects" / "-p").mkdir(parents=True, exist_ok=True)
    (home / "projects" / "-p" / f"{sid}.jsonl").write_text(json.dumps(
        {"type": "assistant", "message": {"id": "m1", "usage": {
            "input_tokens": 1, "cache_creation_input_tokens": 0, "cache_read_input_tokens": tokens,
            "output_tokens": 1}}}) + "\n")
    return {**os.environ, "CLAUDE_CODE_SESSION_ID": sid, "CLAUDE_CONFIG_DIR": str(home), "HOME": str(tmp_path)}


def test_the_fast_test_gate_runs_before_the_suite_and_a_red_one_stops_it(tmp_path):
    red = tmp_path / "red.py"
    red.write_text("import sys\nprint('FAILED tests/test_registry.py::test_count')\nsys.exit(1)\n")
    root = project(tmp_path, test="-c \"open('suite-ran','w').write('x')\"",
                   extra=f"workflow:\n  smoke_cmd: \"{PY} {red}\"\n")
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1")
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert [g["gate"] for g in rec["gates"]] == ["backend.lint_cmd", "workflow.smoke_cmd", "backend.test_cmd"]
    assert r.returncode == 1 and "test_registry.py::test_count" in r.stdout and not (root / "suite-ran").exists()


def test_a_slow_suite_is_left_for_after_the_review_and_runs_in_the_final_gates(tmp_path):
    root = project(tmp_path, test="-c \"open('suite-ran','w').write('x')\"")
    _slow_history(root)
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1", "--pre-revision")
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert r.returncode == 0 and "lanzar la revisión" in r.stdout, r.stdout
    assert rec["green"] and rec["partial"] and rec["stage"] == "pre-revision"
    assert rec["deferred"] == ["backend.test_cmd"] and not (root / "suite-ran").exists()
    (root / ".claude" / "directo").mkdir(parents=True)
    (root / ".claude" / "directo" / "REQ-1.json").write_text('{"mode": "directo", "cycle_id": "REQ-1", "status": "closed"}')
    close = run("kuraka-close.py", str(root), "--req", "REQ-1", "--no-backup")
    assert "PREVIO a la revisión" in close.stdout + close.stderr
    assert run("kuraka-gates.py", str(root), "--req", "REQ-1").returncode == 0 and (root / "suite-ran").exists()
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert rec["green"] and not rec["partial"] and "deferred" not in rec


def test_a_fast_suite_still_runs_before_the_review(tmp_path):
    root = project(tmp_path, test="-c \"open('suite-ran','w').write('x')\"")
    assert run("kuraka-gates.py", str(root), "--req", "REQ-1", "--pre-revision").returncode == 0
    assert (root / "suite-ran").exists()


def test_a_heavy_session_does_not_start_a_slow_suite(tmp_path):
    root = project(tmp_path, test="-c \"open('suite-ran','w').write('x')\"")
    _slow_history(root)
    env = _heavy_env(tmp_path, "sess-heavy-0003")
    r = subprocess.run([PY, str(VAULT / "kuraka-gates.py"), str(root), "--req", "REQ-1"],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 1 and "kuraka-relevo.py" in r.stdout and "no es un rojo" in r.stdout, r.stdout
    assert not (root / "suite-ran").exists()
    r = subprocess.run([PY, str(VAULT / "kuraka-gates.py"), str(root), "--req", "REQ-1", "--sin-corte"],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0 and (root / "suite-ran").exists()


def test_continuing_in_the_same_heavy_session_is_refused(tmp_path):
    root = project(tmp_path)
    git(root, "init", "-q"), git(root, "add", "-A"), git(root, "commit", "-qm", "base")
    env = _heavy_env(tmp_path, "sess-heavy-0004", tokens=1000)
    args = [PY, str(VAULT / "kuraka-preflight.py"), str(root), "--vault", str(tmp_path / "v"), "--req", "REQ-1"]
    opened = subprocess.run(args + ["--mode", "directo", "--size", "S"], capture_output=True, text=True, env=env)
    assert "[continuar]" not in opened.stdout
    env = _heavy_env(tmp_path, "sess-heavy-0004")                       # the same session, now heavy
    again = subprocess.run(args, capture_output=True, text=True, env=env)
    assert again.returncode == 1 and "[continuar]" in again.stdout and "kuraka-relevo.py" in again.stdout, again.stdout
    assert subprocess.run(args + ["--misma-sesion"], capture_output=True, text=True, env=env).stdout.count("❌ [continuar]") == 0
    other = subprocess.run(args, capture_output=True, text=True, env=_heavy_env(tmp_path, "sess-new-0005", tokens=1000))
    assert "[continuar]" not in other.stdout
    pre = json.loads((root / "docs/process/checkpoints/PREFLIGHT-REQ-1.json").read_text())
    assert pre["sessions"] == ["sess-heavy-0004", "sess-new-0005"]


def test_a_deferred_suite_is_not_a_red_and_does_not_block_the_next_one(tmp_path):
    """C20b: the slow backend suite was deferred and the 45-second frontend suite skipped as 'a quick gate is red'."""
    root = tmp_path / "app"
    root.mkdir()
    for side in ("backend", "frontend"):
        (tmp_path / f"{side}.py").write_text(f"open({str(root / (side + '-ran'))!r}, 'w').write('x')\n")
    (root / "kuraka.config.yaml").write_text(
        "project:\n  name: app\nstack:\n  backend:\n"
        f"    test_cmd: \"{PY} {tmp_path / 'backend.py'}\"\n    lint_cmd: \"{PY} -c pass\"\n"
        f"  frontend:\n    test_cmd: \"{PY} {tmp_path / 'frontend.py'}\"\n"
        "architecture:\n  paths:\n    docs_process_root: docs/process/\n")
    d = root / "docs" / "process" / "checkpoints"
    d.mkdir(parents=True)
    (d / "GATES-REQ-0.json").write_text(json.dumps({"req": "REQ-0", "ran_at": "2026-01-01T00:00:00+00:00", "green": True,
        "partial": False, "gates": [{"gate": "backend.test_cmd", "exit": 0, "seconds": 3500},
                                    {"gate": "frontend.test_cmd", "exit": 0, "seconds": 45}]}))
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1", "--pre-revision")
    rec = json.loads((d / "GATES-REQ-1.json").read_text())
    assert r.returncode == 0 and rec["green"] and rec["deferred"] == ["backend.test_cmd"], r.stdout
    assert not (root / "backend-ran").exists() and (root / "frontend-ran").exists()


def _two_suites(tmp_path: Path, backend: str, frontend: str, extra: str = "") -> Path:
    root = tmp_path / "app"
    root.mkdir()
    (tmp_path / "backend.py").write_text(backend)
    (tmp_path / "frontend.py").write_text(frontend)
    (root / "kuraka.config.yaml").write_text(
        "project:\n  name: app\nstack:\n  backend:\n"
        f"    test_cmd: \"{PY} {tmp_path / 'backend.py'}\"\n"
        f"  frontend:\n    test_cmd: \"{PY} {tmp_path / 'frontend.py'}\"\n"
        "architecture:\n  paths:\n    docs_process_root: docs/process/\n" + extra)
    return root


def test_a_suite_is_as_slow_as_its_recent_runs_not_its_worst_ever(tmp_path):
    """C20c: the backend suite went from 58 to 10 minutes and the 58 kept deferring it."""
    root = project(tmp_path, test="-c \"open('suite-ran','w').write('x')\"")
    d = root / "docs" / "process" / "checkpoints"
    d.mkdir(parents=True)
    for i, secs in enumerate([3500, 40, 45, 50]):
        (d / f"GATES-REQ-{i}.json").write_text(json.dumps({
            "req": f"REQ-{i}", "ran_at": f"2026-01-0{i + 1}T00:00:00+00:00", "green": True,
            "gates": [{"gate": "backend.test_cmd", "exit": 0, "seconds": secs}]}))
    r = run("kuraka-gates.py", str(root), "--req", "REQ-9", "--pre-revision")
    assert r.returncode == 0 and (root / "suite-ran").exists(), r.stdout


def test_a_busy_machine_is_waited_for_and_never_recorded_as_a_pass(tmp_path):
    """C20c: the project refused the suite (exit 75) and the session's own wait loop never ended."""
    busy_once = ("import pathlib, sys\np = pathlib.Path(__file__).with_suffix('.n')\n"
                 "n = int(p.read_text()) if p.exists() else 0\np.write_text(str(n + 1))\n"
                 "if n == 0:\n    print('OCUPADO (exit 75): carga alta'); sys.exit(2)\n")
    root = _two_suites(tmp_path, "pass\n", busy_once, "workflow:\n  busy_wait: 5\n")
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1")
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert r.returncode == 0 and rec["green"] and "ocupado" in r.stdout, r.stdout
    fe = [g for g in rec["gates"] if g["gate"] == "frontend.test_cmd"][0]
    assert fe["exit"] == 0 and fe["busy_wait_s"] >= 1 and "busy" not in fe
    # always busy: not green, said so, and the close refuses it
    (tmp_path / "frontend.py").write_text("import sys\nprint('OCUPADO (exit 75)'); sys.exit(2)\n")
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1")
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert r.returncode == 1 and not rec["green"] and rec["busy"] == ["frontend.test_cmd"]
    assert "No es un rojo" in r.stdout and "--solo frontend.test_cmd" in r.stdout, r.stdout
    (root / ".claude" / "directo").mkdir(parents=True)
    (root / ".claude" / "directo" / "REQ-1.json").write_text('{"mode": "directo", "cycle_id": "REQ-1", "status": "closed"}')
    close = run("kuraka-close.py", str(root), "--req", "REQ-1", "--no-backup", "--sin-aceptacion", "prueba")
    assert close.returncode == 1 and "✗ Directo: frontend.test_cmd no corrió (equipo ocupado)" in close.stdout
    close = run("kuraka-close.py", str(root), "--req", "REQ-1", "--no-backup", "--sin-aceptacion", "prueba",
                "--sin-gates-verdes", "la corrí aparte", "--sin-pruebas-bloqueadas", "prueba")
    assert "⚠ Directo: frontend.test_cmd" in close.stdout and "aceptado: la corrí aparte" in close.stdout
    assert "✗ Directo" not in close.stdout, close.stdout


def test_solo_one_suite_keeps_the_others_from_the_last_record_over_the_same_code(tmp_path):
    """C20c: `--solo test_cmd` re-ran the 10-minute backend suite to repeat the frontend one."""
    count = "import pathlib\np = pathlib.Path(__file__).with_suffix('.n')\np.write_text(str(int(p.read_text()) + 1 if p.exists() else 1))\n"
    root = _two_suites(tmp_path, count, "import sys\nsys.exit(1)\n")
    git(root, "init", "-q")
    assert run("kuraka-gates.py", str(root), "--req", "REQ-1").returncode == 1
    (tmp_path / "frontend.py").write_text("pass\n")
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1", "--solo", "frontend.test_cmd")
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert r.returncode == 0 and rec["green"] and not rec["partial"], r.stdout
    assert (tmp_path / "backend.n").read_text() == "1"                      # the backend suite did not run again
    assert [g["gate"] for g in rec["gates"]] == ["backend.test_cmd", "frontend.test_cmd"]
    assert rec["gates"][0].get("kept_from") and "conservados" in r.stdout
    assert run("kuraka-gates.py", str(root), "--req", "REQ-1", "--solo", "nada").returncode == 2


def _directo_cycle(tmp_path: Path, size: str = "M") -> Path:
    """A git project with a Directo cycle opened at a baseline commit."""
    root = tmp_path / "app"
    root.mkdir()
    (root / "kuraka.config.yaml").write_text(
        "project:\n  name: app\nstack:\n  backend:\n    lint_cmd: \"" + PY + " -c pass\"\n"
        "architecture:\n  paths:\n    frontend_root: web/\n    migrations_root: api/migrations/\n"
        "    docs_process_root: docs/process/\n")
    (root / "README").write_text("x\n")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    head = git(root, "rev-parse", "HEAD").strip()
    d = root / "docs" / "process"
    for sub in ("checkpoints", "agent-retrospectives", "reviews"):
        (d / sub).mkdir(parents=True)
    (d / "checkpoints" / "PREFLIGHT-REQ-1.json").write_text(json.dumps(
        {"started_at": "2099-01-01T00:00:00+00:00", "mode": "directo", "size": size, "baseline_git_head": head}))
    (d / "agent-retrospectives" / "RETRO-REQ-1.md").write_text("# r\n\n## Confidence: HIGH\n")
    (root / ".claude" / "directo").mkdir(parents=True)
    (root / ".claude" / "directo" / "REQ-1.json").write_text('{"mode": "directo", "cycle_id": "REQ-1", "status": "closed"}')
    return root


def _close_directo(root: Path, *extra: str):
    return run("kuraka-close.py", str(root), "--req", "REQ-1", "--no-backup", "--sin-aceptacion", "prueba", *extra)


def test_directo_closes_only_with_acceptance_tests_locked_before_the_code(tmp_path):
    """The delegated cycle locked its acceptance tests (3.95); no Directo cycle did after C16."""
    root = _directo_cycle(tmp_path)
    r = _close_directo(root)
    assert r.returncode == 1 and "sin pruebas de aceptación bloqueadas" in r.stdout, r.stdout
    assert "aceptado: sin escenarios" in _close_directo(root, "--sin-pruebas-bloqueadas", "sin escenarios").stdout
    (root / "tests").mkdir()
    (root / "tests" / "test_acc.py").write_text("def test_a():\n    assert False\n")
    assert run("kuraka-testlock.py", "lock", str(root), "--req", "REQ-1", "tests/test_acc.py").returncode == 0
    r = _close_directo(root)
    assert r.returncode == 0 and "pruebas de aceptación bloqueadas antes del código" in r.stdout, r.stdout


def test_directo_screens_need_the_e2e_tester_and_a_big_or_migrating_cycle_a_design_review(tmp_path):
    root = _directo_cycle(tmp_path, size="L")
    (root / "docs/process/checkpoints/TESTLOCK-REQ-1.json").write_text('{"req": "REQ-1", "files": {}, "unlocks": []}')
    (root / "web" / "src").mkdir(parents=True)
    (root / "web" / "src" / "Page.tsx").write_text("export const P = 1\n")
    (root / "web" / "src" / "Page.test.tsx").write_text("test\n")
    r = _close_directo(root)
    assert r.returncode == 1 and "Page.tsx" in r.stdout and "e2e-tester no recorrió" in r.stdout, r.stdout
    assert "Page.test.tsx" not in r.stdout
    assert "tamaño L sin revisión de diseño" in r.stdout
    for agent in ("e2e-tester", "architect-reviewer"):
        (root / "docs/process/reviews" / f"REQ-1-{agent}.md").write_text("# ok\n")
    r = _close_directo(root)
    assert r.returncode == 0 and "pantallas recorridas" in r.stdout and "diseño revisado" in r.stdout, r.stdout
    # an M cycle with a migration needs the design review too
    (tmp_path / "b").mkdir()
    root2 = _directo_cycle(tmp_path / "b", size="M")
    (root2 / "docs/process/checkpoints/TESTLOCK-REQ-1.json").write_text('{"req": "REQ-1", "files": {}, "unlocks": []}')
    (root2 / "api" / "migrations").mkdir(parents=True)
    (root2 / "api" / "migrations" / "0002_x.py").write_text("x = 1\n")
    r = _close_directo(root2)
    assert r.returncode == 1 and "migración (api/migrations/0002_x.py)" in r.stdout, r.stdout


def test_gates_measure_the_cycle_size_and_say_when_to_cut(tmp_path):
    root = _directo_cycle(tmp_path)
    (root / "api").mkdir()
    (root / "api" / "big.py").write_text("x = 1\n" * 2100)
    (root / "docs/process/huge.md").write_text("y\n" * 5000)        # process docs do not count
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1", "--solo", "lint_cmd")
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert rec["lineas_ciclo"] == 2100 and "✂  alcance" in r.stdout, r.stdout
    (root / "api" / "big.py").write_text("x = 1\n" * 10)
    r = run("kuraka-gates.py", str(root), "--req", "REQ-1", "--solo", "lint_cmd")
    assert "📏 tamaño del ciclo: 10 líneas" in r.stdout, r.stdout


def test_the_cut_follows_the_window_by_default_and_the_project_can_move_it(tmp_path):
    """editorial C21: a 300K cut split one cycle into 7 relay sessions, each paying to re-orient."""
    import os
    root = project(tmp_path)
    env = {**os.environ, **_heavy_env(tmp_path, "sess-mid-0006", tokens=400000)}
    r = subprocess.run([PY, str(VAULT / "kuraka-gates.py"), str(root), "--req", "REQ-1"], capture_output=True, text=True, env=env)
    assert r.returncode == 0 and "✂" not in r.stdout, r.stdout
    (root / "kuraka.config.yaml").write_text((root / "kuraka.config.yaml").read_text() + "workflow:\n  corte_contexto: 300000\n")
    r = subprocess.run([PY, str(VAULT / "kuraka-gates.py"), str(root), "--req", "REQ-1"], capture_output=True, text=True, env=env)
    assert "✂" in r.stdout and "kuraka-relevo.py" in r.stdout, r.stdout


def test_each_model_has_its_window_and_the_cut_is_60_percent_of_it(tmp_path):
    """The four current models have 1M; Haiku 4.5 and older, 200K — a fixed 300K cut ignored both."""
    pre = _pre_module()
    assert kc.model_window("claude-opus-5-5") == kc.model_window("claude-fable-5-2") == 1_000_000
    assert kc.model_window("claude-sonnet-5-5") == kc.model_window("claude-haiku-5-5") == 1_000_000
    assert kc.model_window("claude-opus-4-7") == 1_000_000 and kc.model_window("claude-haiku-4-5") == 200_000
    root = project(tmp_path)
    assert pre.cut_tokens(root, "claude-opus-5-5") == 600_000
    assert pre.cut_tokens(root, "claude-haiku-4-5") == 120_000
    (root / "kuraka.config.yaml").write_text((root / "kuraka.config.yaml").read_text() + "workflow:\n  corte_contexto: 300000\n")
    assert pre.cut_tokens(root, "claude-opus-5-5") == 300_000          # the project pins it


def test_a_session_on_a_small_window_model_is_cut_earlier(tmp_path):
    import os
    home = tmp_path / "claude-home"
    (home / "projects" / "-p").mkdir(parents=True)
    (home / "projects" / "-p" / "sess-haiku-0007.jsonl").write_text(json.dumps(
        {"type": "assistant", "message": {"id": "m1", "role": "assistant", "model": "claude-haiku-4-5", "usage": {
            "input_tokens": 1, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 150000,
            "output_tokens": 1}}}) + "\n")
    root = project(tmp_path)
    env = {**os.environ, "CLAUDE_CODE_SESSION_ID": "sess-haiku-0007", "CLAUDE_CONFIG_DIR": str(home), "HOME": str(tmp_path)}
    r = subprocess.run([PY, str(VAULT / "kuraka-gates.py"), str(root), "--req", "REQ-1"], capture_output=True, text=True, env=env)
    rec = json.loads((root / "docs/process/checkpoints/GATES-REQ-1.json").read_text())
    assert "✂" in r.stdout and "corte 120K" in r.stdout, r.stdout
    assert rec["context_cut"] == 120_000 and rec["session_model"] == "claude-haiku-4-5"


def _pre_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("pre_t", VAULT / "kuraka-preflight.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_gates_delete_only_real_appledouble_files_and_skip_node_modules(tmp_path):
    """guai-azure 3964: an external disk leaves `._*` next to every file; the relay prefixed each
    command with `find -delete` and that prefix was most of its permission asks."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("gates_ad", VAULT / "kuraka-gates.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    ad = b"\x00\x05\x16\x07" + b"\x00" * 20
    (tmp_path / "backend" / "tests").mkdir(parents=True)
    (tmp_path / ".git" / "refs").mkdir(parents=True)
    (tmp_path / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "backend" / "tests" / "._test_a.py").write_bytes(ad)
    (tmp_path / ".git" / "refs" / "._main").write_bytes(ad)
    (tmp_path / "node_modules" / "x" / "._i.js").write_bytes(ad)
    (tmp_path / "backend" / "._real.txt").write_text("not appledouble")
    assert m.clean_appledouble(tmp_path) == 2
    assert not (tmp_path / "backend" / "tests" / "._test_a.py").exists()
    assert not (tmp_path / ".git" / "refs" / "._main").exists()
    assert (tmp_path / "node_modules" / "x" / "._i.js").exists()
    assert (tmp_path / "backend" / "._real.txt").exists()


def test_directo_asks_which_data_decides_in_the_first_batch():
    text = (VAULT / "skills" / "kuraka-directo.md").read_text(encoding="utf-8")
    assert "**Which data decides?**" in text and "sibling tickets" in text
    assert "never prefix your commands" in text


def test_panel_version_moves_with_its_code():
    """Claude Code runs the panel from a cached copy keyed by version: a code change without a version bump never
    reaches the user (0.1.0 stayed cached through three fixes). Changed the code? Bump plugin.json `version` and
    rewrite content-hash.json (version + sha256 of hooks/* and types/*)."""
    import hashlib
    m = VAULT / "mods" / "kuraka-panel"
    h = hashlib.sha256()
    for f in sorted([*m.glob("hooks/*"), *m.glob("types/*")]):
        if f.name.startswith("._"):
            continue
        h.update(f.name.encode())
        h.update(f.read_bytes())
    version = json.loads((m / ".claude-plugin" / "plugin.json").read_text())["version"]
    rec = json.loads((m / ".claude-plugin" / "content-hash.json").read_text())
    if rec["sha256"] != h.hexdigest():
        assert rec["version"] != version, (
            "el código del panel cambió sin subir la versión: subí plugin.json version y regenerá content-hash.json")
        raise AssertionError("regenerá content-hash.json con la versión nueva")
    assert rec["version"] == version
