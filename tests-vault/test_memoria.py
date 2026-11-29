"""Lesson scope in kuraka-oficio, the cross-project index and the usage record."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

VAULT = Path(__file__).resolve().parents[1]
PY = sys.executable


def mem():
    spec = importlib.util.spec_from_file_location("kuraka_memoria_t", VAULT / "kuraka-memoria.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(script, *args):
    return subprocess.run([PY, str(VAULT / script), *args], capture_output=True, text=True)


def lesson(d: Path, name: str, extra: str = "", body: str = "cuerpo") -> Path:
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(f"---\nid: {name[:6]}\ntitle: {name}\napplies_to: [backend-developer]\n{extra}---\n{body}\n")
    return p


def project(tmp_path: Path) -> Path:
    root = tmp_path / "app"
    (root / "backend" / "viewer").mkdir(parents=True)
    (root / "backend" / "viewer" / "render.py").write_text("x\n")
    (root / "docs" / "process").mkdir(parents=True)
    (root / "kuraka.config.yaml").write_text(
        "project:\n  name: app\narchitecture:\n  paths:\n    backend_root: backend\n    docs_process_root: docs/process/\n")
    ll = root / ".claude" / "project" / "lessons-learned"
    lesson(ll, "LL-001-siempre.md")
    lesson(ll, "LL-002-visor.md", "paths: [backend/viewer/**]\n")
    lesson(ll, "LL-003-pillow.md", "keywords:\n  - Pillow\n  - ImageFont\n")
    return root


def listed(root, *args):
    out = json.loads(run("kuraka-oficio.py", str(root), "--capas", "backend", "--json", *args).stdout)
    return sorted(Path(i["path"]).name for i in out["leer"]), out


def test_frontmatter_scope_accepts_inline_and_block_lists(tmp_path):
    m = mem()
    a = m.lesson_meta(lesson(tmp_path, "LL-1.md", "paths: [a/**, \"b/*.py\"]\nkeywords: uno, dos\n"))
    b = m.lesson_meta(lesson(tmp_path, "LL-2.md", "paths:\n  - a/**\n"))
    assert a["paths"] == ["a/**", "b/*.py"] and a["keywords"] == ["uno", "dos"] and b["paths"] == ["a/**"]
    assert m.scope_match({"paths": [], "keywords": []}, ["x"], "y") is None
    assert m.scope_match(a, ["a/deep/f.py"], "") is True and m.scope_match(a, ["c/f.py"], "nada") is False
    assert m.scope_match(a, [], "habla de DOS cosas") is True
    assert m.scope_match({"paths": ["**/*watermark*"], "keywords": []}, ["src/x/watermark_cfg.py"], "") is True


def test_with_no_signal_every_lesson_is_listed_as_before(tmp_path):
    names, _ = listed(project(tmp_path))
    assert names == ["LL-001-siempre.md", "LL-002-visor.md", "LL-003-pillow.md"]


def test_a_scoped_lesson_is_listed_only_when_the_change_activates_it(tmp_path):
    root = project(tmp_path)
    names, out = listed(root, "--archivos", "backend/users/service.py")
    assert names == ["LL-001-siempre.md"] and len(out["fuera_de_alcance"]) == 2
    assert listed(root, "--archivos", "backend/viewer/render.py")[0] == ["LL-001-siempre.md", "LL-002-visor.md"]
    (root / "docs/process/REQ-9.md").write_text("# Marca de agua\nSe dibuja con Pillow en `backend/viewer/render.py`.\n")
    assert listed(root, "--req", "REQ-9")[0] == ["LL-001-siempre.md", "LL-002-visor.md", "LL-003-pillow.md"]


def test_deliveries_are_recorded_and_stale_lessons_are_listed_then_archived(tmp_path):
    root = project(tmp_path)
    ll = root / ".claude/project/lessons-learned"
    for i in range(3):
        (root / f"docs/process/REQ-{i}.md").write_text("# Usuarios\nAlta de usuarios en `backend/kuraka.config.yaml`.\n")
        listed(root, "--req", f"REQ-{i}", "--archivos", "backend/users/x.py")
    uso = json.loads((ll / "USO.json").read_text())
    assert uso["ciclos"] == ["REQ-0", "REQ-1", "REQ-2"]
    assert uso["lecciones"]["LL-001-siempre.md"]["entregas"] == ["REQ-0", "REQ-1", "REQ-2"]
    assert uso["lecciones"]["LL-002-visor.md"]["entregas"] == []
    assert run("kuraka-memoria.py", "sirvio", str(root), "--req", "REQ-2", "LL-001").returncode == 0
    assert run("kuraka-memoria.py", "sirvio", str(root), "--req", "REQ-2", "LL-999").returncode == 1
    out = run("kuraka-memoria.py", "caducas", str(root), "--ciclos", "3").stdout
    assert "LL-002-visor.md" in out and "LL-003-pillow.md" in out and "· LL-001-siempre.md" not in out
    assert (ll / "LL-002-visor.md").is_file()                       # listing never moves anything
    run("kuraka-memoria.py", "caducas", str(root), "--ciclos", "3", "--archivar")
    assert (ll / "archivo" / "LL-002-visor.md").is_file() and not (ll / "LL-002-visor.md").exists()
    assert listed(root, "--archivos", "backend/viewer/render.py")[0] == ["LL-001-siempre.md"]   # archived = not loaded


def test_paths_are_proposed_from_the_code_a_lesson_names_and_written_only_on_request(tmp_path):
    root = project(tmp_path)
    ll = root / ".claude/project/lessons-learned"
    lesson(ll, "LL-004-fuente.md", body="La fuente vive en `backend/viewer/render.py` y no en `no/existe.py`.")
    out = run("kuraka-memoria.py", "sugerir-rutas", str(root)).stdout
    assert "LL-004-fuente.md" in out and "backend/viewer/**" in out and "LL-002" not in out
    assert mem().lesson_meta(ll / "LL-004-fuente.md")["paths"] == []
    run("kuraka-memoria.py", "sugerir-rutas", str(root), "--aplicar")
    assert mem().lesson_meta(ll / "LL-004-fuente.md")["paths"] == ["backend/viewer/**"]


def test_the_index_searches_lessons_retros_and_adjustments_of_every_project(tmp_path):
    m = mem()
    store = tmp_path / "projects"
    lesson(store / "alfa" / "layer" / "lessons-learned", "LL-010-bloqueo.md",
           body="Una migración que toma ACCESS EXCLUSIVE bloquea la tabla hasta el commit.")
    c = store / "beta" / "cycles" / "REQ-1"
    c.mkdir(parents=True)
    (c / "RETRO-REQ-1.md").write_text("# Retro\n\n## Qué falló\n" + "La cuenta semilla no tenía contraseña conocida y nadie pudo recorrer la pantalla. " * 2 + "\n")
    (c / "AJUSTES-REQ-1.jsonl").write_text(json.dumps({"tipo": "falto-preguntar", "debio": "1 preguntas",
                                                       "texto": "faltó avisar al operador por WhatsApp"}) + "\n")
    assert m.build(store) == 3
    hit = m.search("migracion bloqueo de tabla", store)[0]        # accents and plurals do not matter
    assert (hit["proyecto"], hit["tipo"], hit["ref"]) == ("alfa", "leccion", "LL-010")
    assert m.search("contraseña semilla", store, kind="retro")[0]["proyecto"] == "beta"
    assert m.search("whatsapp operador", store)[0]["tipo"] == "ajuste"
    assert m.search("migracion bloqueo", store, exclude="alfa") == []
    lesson(store / "alfa" / "layer" / "lessons-learned", "LL-011-nueva.md", body="Los webhooks se reintentan con idempotencia.")
    import os, time
    os.utime(store / "alfa/layer/lessons-learned/LL-011-nueva.md", (time.time() + 5, time.time() + 5))
    assert m.search("webhooks idempotencia", store)[0]["ref"] == "LL-011"     # rebuilt by itself


def test_a_lesson_about_the_delegated_pipeline_never_reaches_a_direct_cycle(tmp_path):
    root = project(tmp_path)
    ll = root / ".claude" / "project" / "lessons-learned"
    lesson(ll, "LL-005-prompts.md", "modos: [delegado]\n")
    lesson(ll, "LL-006-ambos.md", "modos: [delegado, directo]\n")
    names, out = listed(root)
    assert "LL-005-prompts.md" not in names and "LL-006-ambos.md" in names
    assert "LL-005-prompts.md" in out["fuera_de_alcance"]
    m = mem()
    assert m.only_delegated(m.lesson_meta(ll / "LL-005-prompts.md"))
    assert not m.only_delegated(m.lesson_meta(ll / "LL-001-siempre.md"))
