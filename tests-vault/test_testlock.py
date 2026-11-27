"""kuraka-testlock — locked acceptance tests (spec first). Vault-only tests."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

VAULT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("testlock", VAULT / "kuraka-testlock.py")
tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)


def _proj(tmp_path: Path) -> Path:
    root = tmp_path / "p"
    (root / "tests").mkdir(parents=True)
    (root / "kuraka.config.yaml").write_text(
        "architecture:\n  paths:\n    docs_process_root: docs/proc/\n", encoding="utf-8")
    (root / "tests" / "test_a.py").write_text("def test_a():\n    assert f() == 3  # AC-1\n")
    (root / "tests" / "test_b.py").write_text("def test_b():\n    assert g() == 'x'  # AC-2\n")
    return root


def test_lock_then_verify_clean(tmp_path, capsys):
    root = _proj(tmp_path)
    assert tl.main(["lock", str(root), "--req", "R1", "tests/test_a.py", "tests/test_b.py"]) == 0
    lock = root / "docs/proc/checkpoints/TESTLOCK-R1.json"
    assert set(json.loads(lock.read_text())["files"]) == {"tests/test_a.py", "tests/test_b.py"}
    assert tl.main(["verify", str(root), "--req", "R1"]) == 0


def test_modified_or_deleted_fails(tmp_path, capsys):
    root = _proj(tmp_path)
    tl.main(["lock", str(root), "--req", "R1", "tests/test_a.py", "tests/test_b.py"])
    (root / "tests/test_a.py").write_text("def test_a():\n    assert f() == 4\n")  # bent to the code
    (root / "tests/test_b.py").unlink()
    capsys.readouterr()
    assert tl.main(["verify", str(root), "--req", "R1"]) == 1
    out = capsys.readouterr().out
    assert "tests/test_a.py — modificado" in out and "tests/test_b.py — borrado" in out


def test_unlock_allows_one_change_and_relock_consumes(tmp_path):
    root = _proj(tmp_path)
    tl.main(["lock", str(root), "--req", "R1", "tests/test_a.py"])
    assert tl.main(["unlock", str(root), "--req", "R1", "--file", "tests/test_a.py",
                    "--motivo", "el plan tenía 3, el contrato dice 4", "--aprobado-por", "user",
                    "--cita", "sí, corrige el test"]) == 0
    (root / "tests/test_a.py").write_text("def test_a():\n    assert f() == 4  # AC-1 v2\n")
    assert tl.main(["verify", str(root), "--req", "R1"]) == 0
    tl.main(["lock", str(root), "--req", "R1", "tests/test_a.py"])  # re-arm
    data = json.loads((root / "docs/proc/checkpoints/TESTLOCK-R1.json").read_text())
    assert data["unlocks"][0].get("consumed")
    (root / "tests/test_a.py").write_text("def test_a():\n    assert True\n")
    assert tl.main(["verify", str(root), "--req", "R1"]) == 1


def test_unlock_requires_locked_file(tmp_path):
    root = _proj(tmp_path)
    assert tl.main(["unlock", str(root), "--req", "R1", "--file", "tests/test_a.py",
                    "--motivo", "x", "--aprobado-por", "user", "--cita", "ok"]) == 1


def test_verify_without_lock_warns_but_passes(tmp_path, capsys):
    root = _proj(tmp_path)
    assert tl.main(["verify", str(root), "--req", "R9"]) == 0
    assert "3.95" in capsys.readouterr().out


def test_verify_all_catches_a_change_to_an_earlier_cycles_lock(tmp_path, capsys):
    """A later cycle reformatting the locked tests of an earlier one passed
    every gate, because each gate only verified its own lock."""
    root = _proj(tmp_path)
    tl.main(["lock", str(root), "--req", "R1", "tests/test_a.py"])
    tl.main(["lock", str(root), "--req", "R2", "tests/test_b.py"])
    (root / "tests/test_a.py").write_text("def test_a():\n    assert f() == 3\n")  # R2 touched R1's test
    capsys.readouterr()
    assert tl.main(["verify", str(root), "--req", "R2"]) == 0          # own lock only: blind
    assert tl.main(["verify", str(root), "--req", "R2", "--all"]) == 1
    out = capsys.readouterr().out
    assert "tests/test_a.py — modificado  [R1]" in out
    assert tl.main(["verify", str(root), "--all"]) == 1                 # no REQ needed


def test_verify_all_does_not_blame_the_cycle_for_inherited_breakage(tmp_path, capsys):
    root = _proj(tmp_path)
    tl.main(["lock", str(root), "--req", "R1", "tests/test_a.py"])
    (root / "tests/test_a.py").write_text("changed long ago\n")
    pre = root / "docs/proc/checkpoints/PREFLIGHT-R2.json"
    pre.write_text(json.dumps({"testlock_baseline": tl.broken_everywhere(root)}))
    tl.main(["lock", str(root), "--req", "R2", "tests/test_b.py"])
    capsys.readouterr()
    assert tl.main(["verify", str(root), "--req", "R2", "--all"]) == 0
    assert "ya estaban rotos al abrir este ciclo" in capsys.readouterr().out
    (root / "tests/test_b.py").write_text("bent\n")                      # its own lock still bites
    assert tl.main(["verify", str(root), "--req", "R2", "--all"]) == 1


def test_only_the_user_can_approve_an_unlock_and_it_carries_their_words(tmp_path, capsys):
    root = _proj(tmp_path)
    tl.main(["lock", str(root), "--req", "R1", "tests/test_a.py"])
    base = ["unlock", str(root), "--req", "R1", "--file", "tests/test_a.py", "--motivo", "x"]
    assert tl.main(base + ["--aprobado-por", "orquestador", "--cita", "ok"]) == 1
    assert tl.main(base + ["--aprobado-por", "user"]) == 1               # no quote
    assert tl.main(base + ["--aprobado-por", "user", "--cita", "sí, cámbialo"]) == 0
    data = json.loads((root / "docs/proc/checkpoints/TESTLOCK-R1.json").read_text())
    assert data["unlocks"][0]["cita"] == "sí, cámbialo"
