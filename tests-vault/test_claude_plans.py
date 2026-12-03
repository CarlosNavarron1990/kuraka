"""Claude account plans (MODEL-ROUTING.yaml claude_plans) — vault-only tests.

A non-max plan rewrites ONLY the agent `model:` line at mount time, inside
render_for_platform (the function the mount manifest hashes). These tests pin:
max is the identity render, pro/team downgrade per tier, skills are untouched,
the manifest records the plan, and detect_overrides neither flags the plan
render as a tuning nor hides a real tuning made on top of it.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

VAULT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VAULT))
import kuraka_common as kc  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_plan():
    prev, prev_f = kc._CLAUDE_PLAN, kc._CLAUDE_FABLE
    yield
    kc._CLAUDE_PLAN = prev
    kc._CLAUDE_FABLE = prev_f


def _agent(name: str) -> str:
    return (VAULT / "agents" / f"{name}.md").read_text(encoding="utf-8")


def test_max_plan_equals_vault_frontmatter_column():
    r = kc.load_model_routing(VAULT)
    assert r["claude_plans"]["max"] == r["platforms"]["claude"]
    for plan in kc.CLAUDE_PLANS:
        assert set(r["claude_plans"][plan]) == set(r["tiers"]), plan


def test_max_render_is_byte_identical():
    kc.set_claude_plan("max")
    for p in (VAULT / "agents").glob("*.md"):
        text = p.read_text(encoding="utf-8")
        assert kc.render_for_platform(text, "claude", VAULT) == text, p.name


@pytest.mark.parametrize("plan", ["pro", "team"])
def test_cheap_plans_route_by_tier(plan):
    kc.set_claude_plan(plan)
    r = kc.load_model_routing(VAULT)
    col = r["claude_plans"][plan]
    for name, tier in r["agents"].items():
        out = kc.render_for_platform(_agent(name), "claude", VAULT)
        fm, _ = kc.split_frontmatter(out)
        assert fm["model"] == col[tier], name
        # only the model line changes
        assert [l for l in out.splitlines() if not l.startswith("model:")] == \
               [l for l in _agent(name).splitlines() if not l.startswith("model:")]
    assert col["frontier"] in ("sonnet", "haiku") and col["fast"] == "haiku"


def test_skills_are_not_rewritten_on_cheap_plans():
    kc.set_claude_plan("pro")
    text = (VAULT / "skills" / "kuraka-ahorro.md").read_text(encoding="utf-8")
    assert kc.render_for_platform(text, "claude", VAULT) == text


def test_plan_aliases():
    assert kc.normalize_claude_plan("Pro Max") == "max"
    assert kc.normalize_claude_plan("teams") == "team"
    assert kc.normalize_claude_plan("20") == "pro"
    assert kc.normalize_claude_plan("enterprise") is None


def test_pro_mount_is_not_an_override_but_a_tuning_is(tmp_path):
    proj = tmp_path / "proj"
    agents = proj / ".claude" / "agents"
    agents.mkdir(parents=True)
    kc.set_claude_plan("pro")
    for p in (VAULT / "agents").glob("*.md"):
        (agents / p.name).write_text(
            kc.render_for_platform(p.read_text(encoding="utf-8"), "claude", VAULT),
            encoding="utf-8")
    kc.write_mount_manifest(proj, VAULT, ("agents",), platform=".claude")
    assert kc.manifest_claude_plan(proj) == "pro"
    kc.set_claude_plan("max")  # a different process-wide plan must not matter
    assert kc.detect_overrides(proj, VAULT, "claude") == []
    tuned = agents / "backend-developer.md"
    tuned.write_text(tuned.read_text(encoding="utf-8") + "\nProject tuning line.\n",
                     encoding="utf-8")
    assert [p.as_posix() for p in kc.detect_overrides(proj, VAULT, "claude")] == \
           ["agents/backend-developer.md"]
    shutil.rmtree(proj)


def test_without_fable_the_judgment_gates_run_on_opus_and_it_is_not_an_override(tmp_path):
    """A user ran out of tokens without knowing Fable was configured: it is a mount-time choice now."""
    kc.set_claude_plan("max")
    kc.set_claude_fable(False)
    models = kc.claude_plan_models(VAULT)
    assert "fable" not in models.values() and models["frontier"] == "opus"
    assert "model: opus" in kc.render_for_platform(_agent("code-reviewer"), "claude", VAULT)
    proj = tmp_path / "proj"
    agents = proj / ".claude" / "agents"
    agents.mkdir(parents=True)
    for p in (VAULT / "agents").glob("*.md"):
        (agents / p.name).write_text(kc.render_for_platform(p.read_text(encoding="utf-8"), "claude", VAULT),
                                     encoding="utf-8")
    kc.write_mount_manifest(proj, VAULT, ("agents",), platform=".claude")
    assert kc.manifest_claude_fable(proj) is False
    kc.set_claude_fable(True)                     # a different process-wide choice must not matter
    assert kc.detect_overrides(proj, VAULT, "claude") == []


def test_a_manifest_from_before_the_choice_ran_fable_on_max(tmp_path):
    import json
    m = tmp_path / ".claude" / kc.MOUNT_MANIFEST_NAME
    m.parent.mkdir(parents=True)
    m.write_text(json.dumps({"claude_plan": "max", "claude_plan_models": {"frontier": "fable", "heavy": "opus"}}))
    assert kc.manifest_claude_fable(tmp_path) is True
    m.write_text(json.dumps({"claude_plan": "pro", "claude_plan_models": {"frontier": "sonnet"}}))
    assert kc.manifest_claude_fable(tmp_path) is False
    assert kc.parse_fable("no") is False and kc.parse_fable("sí") is True and kc.parse_fable("") is None


def test_a_first_mount_without_a_terminal_does_not_turn_fable_on(tmp_path):
    import json, os, subprocess
    proj = tmp_path / "app"
    (proj / ".claude" / "agents").mkdir(parents=True)       # --update: refreshes, never registers in the vault store
    (proj / "kuraka.config.yaml").write_text("project:\n  name: app\n")
    env = {k: v for k, v in os.environ.items() if k not in ("KURAKA_FABLE", "KURAKA_CLAUDE_PLAN")}
    r = subprocess.run([sys.executable, str(VAULT / "kuraka-mount.py"), str(proj), "--update", "--target", "claude",
                        "--plan", "max"], capture_output=True, text=True, env={**env, "HOME": str(tmp_path)},
                       stdin=subprocess.DEVNULL, timeout=300)
    man = json.loads((proj / ".claude" / kc.MOUNT_MANIFEST_NAME).read_text())
    assert man["claude_fable"] is False and man["claude_plan_models"]["frontier"] == "opus", r.stdout[-800:]
    assert "model: opus" in (proj / ".claude" / "agents" / "code-reviewer.md").read_text()
    r = subprocess.run([sys.executable, str(VAULT / "kuraka-mount.py"), str(proj), "--update", "--target", "claude", "--fable"],
                       capture_output=True, text=True, env={**env, "HOME": str(tmp_path)}, stdin=subprocess.DEVNULL,
                       timeout=300)
    man = json.loads((proj / ".claude" / kc.MOUNT_MANIFEST_NAME).read_text())
    assert man["claude_fable"] is True and "model: fable" in (proj / ".claude" / "agents" / "code-reviewer.md").read_text()
