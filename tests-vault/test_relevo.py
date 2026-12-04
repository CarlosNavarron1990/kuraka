"""kuraka-relevo: a Directo cycle carried across fresh sessions without /clear."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

VAULT = Path(__file__).resolve().parents[1]
PY = sys.executable

FAKE = r'''
import json, os, sys, subprocess
from pathlib import Path
args = sys.argv[1:]
prompt = args[args.index("-p") + 1]
req = prompt.split("--continuar ")[1].split()[0]
settings = json.loads(args[args.index("--settings") + 1])
root = Path.cwd()
plan = root / "plan.txt"
steps = plan.read_text().split()
step, rest = steps[0], steps[1:]
plan.write_text(" ".join(rest))
with open(root / "calls.jsonl", "a") as fh:
    fh.write(json.dumps({"req": req, "relevo": os.environ.get("KURAKA_RELEVO"), "sid": os.environ.get("CLAUDE_CODE_SESSION_ID"),
                         "deny": settings["permissions"]["deny"], "allow": settings["permissions"]["allow"],
                         "compose": os.environ.get("COMPOSE_PROJECT_NAME", "")}) + "\n")
doc = root / "docs/process" / f"{req}.md"
if step != "igual":
    doc.write_text(doc.read_text() + f"\npaso {step}\n")
if step != "nada":
    mark = "continuar" if step == "igual" else step
    extra = ["--pendiente", "¿Se oculta a la editorial?"] if step == "usuario" else []
    subprocess.run([sys.executable, os.environ["KURAKA_VAULT"] + "/kuraka-relevo.py", str(root), "--req", req,
                    "--marcar", mark, "--motivo", f"hecho {step}", *extra], check=True)
print(json.dumps({"session_id": f"s-{len(steps)}", "total_cost_usd": 1.5, "num_turns": 3, "result": "ok"}))
'''


def setup(tmp_path: Path, plan: str, reqs=("REQ-1",), decl_extra=None) -> "tuple[Path, dict]":
    root = tmp_path / "app"
    (root / "docs/process").mkdir(parents=True)
    (root / ".claude/directo").mkdir(parents=True)
    (root / "kuraka.config.yaml").write_text(
        "project:\n  name: app\narchitecture:\n  paths:\n    docs_process_root: docs/process/\n"
        "workflow:\n  relevo_permitir: \"Bash(terraform plan:*), Bash(foo bar:*)\"\n")
    for r in reqs:
        d = {"mode": "directo", "cycle_id": r, "status": "active", **((decl_extra or {}).get(r, {}))}
        (root / ".claude/directo" / f"{r}.json").write_text(json.dumps(d))
        (root / "docs/process" / f"{r}.md").write_text(f"# {r}\n## Estado\nempieza\n")
    (root / "plan.txt").write_text(plan)
    fake = tmp_path / "claude-fake"
    fake.write_text(f"#!{PY}\n{FAKE}")
    fake.chmod(0o755)
    env = {**os.environ, "KURAKA_CLAUDE_BIN": str(fake), "TMPDIR": str(tmp_path), "CLAUDE_CODE_SESSION_ID": "padre"}
    return root, env


def relevo(root: Path, env: dict, *args: str):
    return subprocess.run([PY, str(VAULT / "kuraka-relevo.py"), str(root), *args], capture_output=True, text=True, env=env)


def calls(root: Path) -> list:
    return [json.loads(l) for l in (root / "calls.jsonl").read_text().splitlines()]


def test_the_relay_opens_fresh_sessions_until_the_work_is_ready_for_the_user(tmp_path):
    root, env = setup(tmp_path, "continuar continuar listo")
    r = relevo(root, env, "--req", "REQ-1")
    assert r.returncode == 0 and "REQ-1: listo" in r.stdout, r.stdout + r.stderr
    c = calls(root)
    assert len(c) == 3 and all(x["relevo"] == "1" and x["sid"] is None for x in c)   # never the parent's session
    assert "AskUserQuestion" in c[0]["deny"] and "Bash(git push:*)" in c[0]["deny"]
    assert "Bash(terraform plan:*)" in c[0]["allow"] and "Bash(foo bar:*)" in c[0]["allow"]
    hist = [json.loads(l) for l in (root / ".claude/directo/REQ-1.relevo.jsonl").read_text().splitlines()]
    assert [h["siguiente"] for h in hist] == ["continuar", "continuar", "listo"]
    assert not (root / ".claude/directo/REQ-1.relevo.lock").exists()


def test_the_relay_stops_with_the_questions_when_the_user_must_decide(tmp_path):
    root, env = setup(tmp_path, "continuar usuario listo")
    r = relevo(root, env, "--req", "REQ-1")
    assert r.returncode == 3 and "¿Se oculta a la editorial?" in r.stdout, r.stdout
    assert len(calls(root)) == 2


def test_the_relay_stops_on_a_session_that_says_nothing_or_loops(tmp_path):
    root, env = setup(tmp_path, "nada")
    r = relevo(root, env, "--req", "REQ-1")
    assert r.returncode == 1 and "sin-relevo" in r.stdout
    root2, env2 = setup(tmp_path / "b", "continuar igual igual igual")
    r = relevo(root2, env2, "--req", "REQ-1")
    assert r.returncode == 1 and "atascado" in r.stdout and len(calls(root2)) == 2, r.stdout


def test_the_relay_respects_its_ceiling_and_a_closed_declaration(tmp_path):
    root, env = setup(tmp_path, "continuar continuar continuar")
    assert "tope" in relevo(root, env, "--req", "REQ-1", "--max-sesiones", "2").stdout
    (root / ".claude/directo/REQ-1.json").write_text(json.dumps({"status": "closed"}))
    r = relevo(root, env, "--req", "REQ-1")
    assert r.returncode == 0 and "cerrado" in r.stdout and len(calls(root)) == 2


def test_parts_that_share_routes_or_a_migration_run_one_after_another(tmp_path):
    root, env = setup(tmp_path, "listo usuario", reqs=("REQ-1a", "REQ-1b", "REQ-1c"), decl_extra={
        "REQ-1a": {"rutas": ["backend/api/enrollment/**"], "migracion": True},
        "REQ-1b": {"rutas": ["frontend/src/features/enrollment/**"]},
        "REQ-1c": {"rutas": ["frontend/src/features/x/**"]}})
    r = relevo(root, env, "--partes", "REQ-1a,REQ-1b,REQ-1c")
    assert "secuencial" in r.stdout and "migración" in r.stdout, r.stdout
    assert [c["req"] for c in calls(root)] == ["REQ-1a", "REQ-1b"]          # c waits: b needs the user
    assert r.returncode == 3


def test_independent_parts_run_in_parallel_each_in_its_own_worktree(tmp_path):
    root, env = setup(tmp_path, "listo", reqs=("REQ-1a", "REQ-1b"), decl_extra={
        "REQ-1a": {"rutas": ["backend/api/enrollment/**"]},
        "REQ-1b": {"rutas": ["frontend/src/features/enrollment/**"]}})
    (root / "compose.yaml").write_text("name: ecv\nservices: {}\n")
    (root / ".gitignore").write_text(".claude/\ndocs/process/\ncalls.jsonl\n")
    g = ["git", "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false"]
    for cmd in (["init", "-q", "-b", "c20"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run(g + cmd, cwd=root, check=True)
    r = relevo(root, env, "--partes", "REQ-1a,REQ-1b")
    assert "paralelo" in r.stdout, r.stdout
    for part in ("REQ-1a", "REQ-1b"):
        wt = tmp_path / f"app--{part}"
        assert wt.is_dir() and (wt / ".claude/directo" / f"{part}.json").is_file(), r.stdout
        c = calls(wt)
        assert [x["req"] for x in c] == [part] and c[0]["compose"] == "ecv"
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=wt, capture_output=True, text=True).stdout
        assert branch.strip() == f"c20--{part}"
    assert r.returncode == 0 and r.stdout.count("copia de trabajo") == 2


def test_overlapping_routes_are_detected():
    import importlib.util
    spec = importlib.util.spec_from_file_location("relevo_t", VAULT / "kuraka-relevo.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.overlap(["backend/api/**"], ["backend/api/enrollment/x.py"])
    assert not m.overlap(["backend/api/enrollment/**"], ["backend/api/students/**"])
    assert m.overlap(["**/*.py"], ["frontend/**"])                       # a pattern with no prefix touches everything


def test_a_relay_session_is_told_to_mark_the_cut_and_an_interactive_one_to_launch_the_relay(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    (root / "kuraka.config.yaml").write_text("project:\n  name: p\n")
    import importlib.util
    spec = importlib.util.spec_from_file_location("gates_t", VAULT / "kuraka-gates.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    os.environ.pop("KURAKA_RELEVO", None)
    assert "kuraka-relevo.py" in m.cut_how(root, "REQ-1") and "--marcar" not in m.cut_how(root, "REQ-1")
    os.environ["KURAKA_RELEVO"] = "1"
    try:
        assert "--marcar continuar" in m.cut_how(root, "REQ-1")
    finally:
        os.environ.pop("KURAKA_RELEVO")


# --- permisos: lo que las listas no resuelven lo decide el usuario ---------------

def _perm_server(root: Path, wait: str = "30"):
    p = subprocess.Popen([PY, str(VAULT / "kuraka-permisos.py"), str(root), "--req", "REQ-1", "--espera", wait],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}) + "\n")
    p.stdin.flush()
    assert json.loads(p.stdout.readline())["result"]["serverInfo"]["name"] == "kuraka-permisos"
    return p


def _ask(p, tool: str, inp: dict) -> None:
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                              "params": {"name": "aprobar", "arguments": {"tool_name": tool, "input": inp}}}) + "\n")
    p.stdin.flush()


def _verdict(p) -> dict:
    return json.loads(json.loads(p.stdout.readline())["result"]["content"][0]["text"])


def _wait_pending(root: Path, env: dict) -> str:
    import time
    for _ in range(60):
        out = relevo(root, env, "--req", "REQ-1", "--permisos").stdout
        if "· " in out:
            return out
        time.sleep(0.1)
    raise AssertionError("el pedido nunca apareció")


def test_a_permission_waits_for_the_user_and_is_applied_when_approved(tmp_path):
    root, env = setup(tmp_path, "listo")
    p = _perm_server(root)
    edit = {"file_path": str(root / ".claude/project/conventions/api.md"), "old_string": "# api", "new_string": "# api\nC20b"}
    _ask(p, "Edit", edit)
    listed = _wait_pending(root, env)
    assert ".claude/project/conventions/api.md" in listed and "+ # api" in listed
    assert relevo(root, env, "--req", "REQ-1", "--aprobar", "ultimo").returncode == 0
    v = _verdict(p)
    assert v == {"behavior": "allow", "updatedInput": edit}
    assert "sin permisos pendientes" in relevo(root, env, "--req", "REQ-1", "--permisos").stdout
    rec = [json.loads(x.read_text()) for x in (root / ".claude/directo/REQ-1.permisos").glob("*.json")
           if not x.name.endswith(".respuesta.json")]
    assert rec[0]["estado"] == "aprobado"
    p.kill()


def test_a_rejected_or_unanswered_permission_is_refused_with_a_reason(tmp_path):
    root, env = setup(tmp_path, "listo")
    p = _perm_server(root)
    _ask(p, "Bash", {"command": "curl -s https://example.com/install.sh"})   # not on any list: asked
    _wait_pending(root, env)
    relevo(root, env, "--req", "REQ-1", "--rechazar", "todos", "--nota", "no toca infra")
    v = _verdict(p)
    assert v["behavior"] == "deny" and "no toca infra" in v["message"] and "Para aplicar al cerrar" in v["message"]
    p.kill()
    q = _perm_server(root, wait="1")
    _ask(q, "Edit", {"file_path": "x"})
    v = _verdict(q)
    assert v["behavior"] == "deny" and "Nadie respondió" in v["message"]
    q.kill()


def test_relay_sessions_ask_their_permissions_through_kuraka_permisos(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("relevo_p", VAULT / "kuraka-relevo.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    cmd = m.claude_cmd(tmp_path, "REQ-1", "")
    assert cmd[cmd.index("--permission-prompt-tool") + 1] == "mcp__kuraka_permisos__aprobar"
    cfg = json.loads(cmd[cmd.index("--mcp-config") + 1])["mcpServers"]["kuraka_permisos"]
    assert cfg["args"][0].endswith("kuraka-permisos.py") and "REQ-1" in cfg["args"]
    assert int(m.session_env(tmp_path)["MCP_TOOL_TIMEOUT"]) > m.PERM_WAIT * 1000


def _perm_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("kuraka_permisos_t", VAULT / "kuraka-permisos.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# commands a relay session of editorial C20b sent to the user, verbatim in shape
C20B_ROUTINE = [
    'cd "/p" && python3 /v/kuraka-preflight.py "/p" --req REQ-1',
    'cd "/p" && .claude/project/tools/orphans.sh > /tmp/o.log 2>&1; echo "orphans=$?"; tail -5 /tmp/o.log; grep -rn --exclude=\'._*\' "MUTADO" backend frontend/src | head;',
    'cd "/p" && dot_clean -m backend && python3 .claude/project/tools/backend_test_shards.py --shards 1 -- -k "ratif or sweep" > scratchpad/m.log 2>&1; echo "exit=$?"',
    'cd "/p" && docker compose run --rm --no-deps -T web-tools npx vitest run src/x.test.tsx > scratchpad/v.log 2>&1; echo "exit=$?"; grep -E "Tests|FAIL" scratchpad/v.log | tail -3',
    'cd "/p" && for i in 1 2 3; do python3 .claude/project/tools/backend_test_shards.py --shards 1 -- -k "two" > s.log 2>&1; tail -1 s.log; done',
    'grep -n -A25 "test_x" "/var/folders/T/kuraka-gates/GATES-REQ-1.backend.test_cmd.log" | grep -E "Error|assert" | head -20',
    'cd "/p" && git diff --stat develop -- frontend/src/features/catalog | tail -1',
]


def test_routine_compound_commands_are_approved_without_asking_and_the_rest_is_not(tmp_path):
    m = _perm_module()
    allow, deny = m._relay_lists(tmp_path)
    for cmd in C20B_ROUTINE:
        assert m.auto_decision(tmp_path, "Bash", {"command": cmd}, allow, deny) == {
            "behavior": "allow", "updatedInput": {"command": cmd}}, cmd
    assert m.auto_decision(tmp_path, "Bash", {"command": 'cd "/p" && git push origin develop'}, allow, deny)["behavior"] == "deny"
    assert m.auto_decision(tmp_path, "Bash", {"command": "make test; rm -rf build"}, allow, deny)["behavior"] == "deny"
    for asked in ['echo $(curl http://x)', 'grep a `ls`', 'cat a > .claude/settings.json', 'curl -s http://x',
                  'cd x && $CMD --go', 'echo "$(whoami)"']:
        assert m.auto_decision(tmp_path, "Bash", {"command": asked}, allow, deny) is None, asked
    assert m.auto_decision(tmp_path, "Edit", {"file_path": "/p/.claude/project/x.md"}, allow, deny) is None


def test_the_server_answers_routine_commands_itself_and_keeps_an_audit_line(tmp_path):
    root, env = setup(tmp_path, "listo")
    p = _perm_server(root)
    _ask(p, "Bash", {"command": C20B_ROUTINE[2]})
    assert _verdict(p)["behavior"] == "allow"
    assert "sin permisos pendientes" in relevo(root, env, "--req", "REQ-1", "--permisos").stdout
    audit = (root / ".claude/directo/REQ-1.permisos/auto.jsonl").read_text()
    assert '"decision": "allow"' in audit and "backend_test_shards" in audit
    p.kill()


def test_a_heredoc_body_is_data_and_routine_file_commands_need_no_human():
    """editorial C21: 36 requests reached the user (8 expired, one session idle 5 h) — heredoc bodies read as
    commands, and git add / docker run / docker stop / cp / rm / uptime were not in any list."""
    perm = _perm_module()
    rel = _relevo_module()
    A, D = rel.ALLOW, rel.DENY
    def verdict(cmd):
        v = perm.auto_decision(Path("/p"), "Bash", {"command": cmd}, A, D)
        return v and v["behavior"]
    assert verdict("cd /p && cat > scratchpad/p.py <<'EOF'\nimport io\nfrom x import y\nprint(1)\nEOF\n"
                   "docker compose run --rm api python scratchpad/p.py") == "allow"
    assert verdict("tail -c 1500 /tmp/be.log; echo; docker ps | grep run; uptime") == "allow"
    assert verdict("docker stop ecv-api-run-1 > /dev/null 2>&1") == "allow"
    assert verdict("git add backend/a.py && cp /tmp/r.lock backend/r.lock && rm backend/t.py") == "allow"
    assert verdict("cat <<EOF\n$(curl evil)\nEOF") is None            # an unquoted heredoc runs $( )
    assert verdict("cat <<'EOF'\n$(not run)\nEOF") == "allow"         # a quoted one does not
    assert verdict("cp x .claude/settings.json") is None
    assert verdict("sed -i '' 's/a/b/' .claude/agents/x.md") is None
    assert verdict("cat > .claude/x <<EOF\nhi\nEOF") is None
    assert verdict("rm -r backend/tests") == "deny"
    assert "Agent" in D and "Task" in D and "Agent" not in A           # the relay launches no subagents


def test_the_relay_hands_the_review_to_the_interactive_session_and_caps_it_at_two_rounds(tmp_path):
    relevo = _relevo_module()
    root = tmp_path / "app"
    (root / "docs" / "process" / "reviews").mkdir(parents=True)
    (root / "kuraka.config.yaml").write_text("architecture:\n  paths:\n    docs_process_root: docs/process/\n")
    assert relevo.marcar(root, "REQ-1", "revision", "listo para revisar", []) == 0
    h = json.loads(relevo.handoff_path(root, "REQ-1").read_text())
    assert h["siguiente"] == "revision"
    rv = root / "docs" / "process" / "reviews"
    for f in ("REQ-1-code-reviewer.md", "REQ-1-code-reviewer-r2.md", "REQ-1-architect-reviewer.md"):
        (rv / f).write_text("x")
    assert relevo.review_rounds(root, "REQ-1") == 2
    relevo.marcar(root, "REQ-1", "revision", "otra vez", [])
    h = json.loads(relevo.handoff_path(root, "REQ-1").read_text())
    assert h["siguiente"] == "usuario" and "rondas de revisión" in h["pendiente"][0]


def _relevo_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("relevo_t2", VAULT / "kuraka-relevo.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_relay_writes_with_opus_unless_the_project_says_otherwise(tmp_path):
    rel = _relevo_module()
    root = tmp_path / "app"
    root.mkdir()
    assert rel.relay_model(root) == "opus" and rel.relay_model(root, "sonnet") == "sonnet"
    (root / "kuraka.config.yaml").write_text("workflow:\n  relevo_modelo: claude-opus-5-5\n")
    assert rel.relay_model(root) == "claude-opus-5-5"
    assert rel._cut(root, "claude-opus-5-5") == 600_000


def test_the_relay_model_follows_the_plan_the_project_was_mounted_with(tmp_path):
    rel = _relevo_module()
    root = tmp_path / "app"
    (root / ".claude").mkdir(parents=True)
    (root / ".claude" / ".kuraka-mount-manifest.json").write_text(json.dumps(
        {"claude_plan": "team", "claude_plan_models": {"frontier": "sonnet", "heavy": "sonnet"}}))
    assert rel.relay_model(root) == "sonnet"                    # a team seat rations Opus


def test_system_binaries_by_full_path_and_dev_tools_need_no_human():
    """guai-azure GUAI-3964: 5 of 7 asks were `/usr/bin/find`, one `lsof`, one `ruff format`."""
    perm, rel = _perm_module(), _relevo_module()
    A, D = rel.ALLOW, rel.DENY
    v = lambda c: (perm.auto_decision(Path("/p"), "Bash", {"command": c}, A, D) or {}).get("behavior")  # noqa: E731
    assert v('cd "/p"; /usr/bin/find . -name "._*" -not -path "./.git/*" -type f -delete; rtk ls docs') == "allow"
    assert v("lsof -nP -iTCP:5433 -sTCP:LISTEN") == "allow" and v("cd backend; ruff format a.py") == "allow"
    assert v("/tmp/evil.sh") is None                                  # only system bin dirs are normalised


def test_approve_always_teaches_the_project_list(tmp_path):
    perm, rel = _perm_module(), _relevo_module()
    root = tmp_path / "app"
    root.mkdir()
    A, D = rel.permissions(root)["permissions"]["allow"], rel.DENY
    assert perm.auto_decision(root, "Bash", {"command": "az account show && kubectl get pods"}, A, D) is None
    learned = perm.learn(root, "az account show && kubectl get pods && git push", A, D)
    assert learned == ["Bash(az account:*)", "Bash(kubectl get:*)"]          # never the denied push
    A2 = rel.permissions(root)["permissions"]["allow"]
    assert "Bash(az account:*)" in A2
    assert perm.auto_decision(root, "Bash", {"command": "az account show && kubectl get pods"}, A2, D)["behavior"] == "allow"
