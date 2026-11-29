#!/usr/bin/env python3
"""kuraka-oficio — what to READ before implementing, per layer touched (0 tokens).

In the delegated cycle each developer agent loads its own rules, the project's
additions for that agent and the lessons that name it. A session implementing
directly (Directo) loads none of that by default, so everything the harvest
taught the developers would be lost. This prints the exact reading list for
the layers of the change — read once per cycle, not once per agent.

Usage:
    kuraka-oficio.py <root> [--capas backend,frontend,tests,migraciones] [--req REQ]
                     [--archivos a.py,b/] [--platform .claude] [--json]

Without --capas the layers are inferred from the working-tree changes against
the configured code roots; with nothing changed yet, every layer is listed.

A lesson that declares `paths:` / `keywords:` in its frontmatter is listed only
when the change activates it: a file changed (or given with --archivos, or named
in the REQ document) matches a path, or the REQ text contains a keyword. A
lesson without scope is always listed. With --req the delivery is recorded
(kuraka-memoria `caducas` reads it) and the lessons of OTHER projects closest
to the requirement are suggested from the cross-project index.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kuraka_common as kc  # noqa: E402

LAYER_AGENTS = {
    "backend": ("backend-developer",),
    "frontend": ("frontend-developer",),
    "tests": ("test-engineer",),
    "migraciones": ("migration-reviewer",),
}
ROOT_KEYS = {"backend": "architecture.paths.backend_root", "frontend": "architecture.paths.frontend_root",
             "tests": "architecture.paths.tests_root", "migraciones": "architecture.paths.migrations_root"}


def _cfg(root: Path) -> dict:
    spec = importlib.util.spec_from_file_location("kuraka_preflight_o", HERE / "kuraka-preflight.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        return mod.config_scalars((root / "kuraka.config.yaml").read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return {}


def _memoria():
    spec = importlib.util.spec_from_file_location("kuraka_memoria_o", HERE / "kuraka-memoria.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def changed_files(root: Path) -> list[str]:
    try:
        out = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=root, capture_output=True,
                             text=True, check=False).stdout
    except OSError:
        return []
    return [l[3:].strip().strip('"').split(" -> ")[-1] for l in out.splitlines() if len(l) > 3]


def req_signal(root: Path, req: str) -> "tuple[str, list[str]]":
    """(text of the REQ document, code paths it names) — what the cycle is about
    before any file has changed."""
    if not req:
        return "", []
    try:
        text = (root / kc.config_docs_root(root) / f"{req}.md").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return "", []
    paths = [t.rstrip(".,:;)") for t in re.findall(r"[A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)+", text)]
    return text, [p for p in paths if (root / p).exists()]


def infer_layers(root: Path, cfg: dict) -> list[str]:
    changed = changed_files(root)
    hit = []
    for layer, key in ROOT_KEYS.items():
        r = (cfg.get(key) or "").strip().strip("/")
        if r and r != "." and any(c == r or c.startswith(r + "/") for c in changed):
            hit.append(layer)
    return hit


def applies_to(path: Path) -> str:
    try:
        head = path.read_text(encoding="utf-8", errors="ignore")[:1500]
    except OSError:
        return ""
    m = re.search(r"^applies_to:\s*(.+)$", head, re.M)
    return m.group(1) if m else ""


def reading_list(root: Path, layers: list[str], platform: str, files: "list[str] | None" = None,
                 text: str = "", stats: "dict | None" = None) -> list[dict]:
    base = root / platform
    agents = [a for l in layers for a in LAYER_AGENTS.get(l, ())]
    items: list[dict] = []

    def add(p: Path, why: str) -> None:
        if p.is_file() and not p.name.startswith("._") and all(i["path"] != p for i in items):
            words = len(p.read_text(encoding="utf-8", errors="ignore").split())
            items.append({"path": p, "why": why, "tokens": int(words * 1.4)})

    for a in agents:
        add(base / "agents" / "contexts" / f"{a}-rules.md", f"reglas de oficio de {a}")
        add(base / "project" / "agents" / f"{a}.append.md", f"añadidos del proyecto para {a}")
    conv = base / "project" / "conventions"
    if conv.is_dir():
        for p in sorted(conv.glob("*.md")):
            add(p, "convención del proyecto")
    ll = base / "project" / "lessons-learned"
    mem = _memoria()
    if ll.is_dir():
        for p in sorted(ll.glob("*.md")):
            if p.name.upper().startswith("INDEX"):
                continue
            who = applies_to(p)
            if not any(a in who for a in agents):
                continue
            if stats is not None:
                stats.setdefault("candidatas", []).append(p.name)
            meta = mem.lesson_meta(p)
            hit = mem.scope_match(meta, files or [], text)
            if mem.only_delegated(meta) or (hit is False and (files or text)):
                if stats is not None:
                    stats.setdefault("fuera", []).append(p.name)
                continue
            add(p, "lección que aplica a esta capa" + (" (activada por lo que toca el cambio)" if hit else ""))
            if stats is not None:
                stats.setdefault("entregadas", []).append(p.name)
    checks = base / "project" / "review-checks"
    if checks.is_dir():
        for p in sorted(checks.glob("*.md")):
            add(p, "check que usará el revisor (úsalo en la auto-revisión)")
    return items


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(prog="kuraka-oficio", description=__doc__.split("\n\n")[0])
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--capas", default="")
    ap.add_argument("--req", default="", help="REQ del ciclo: afina el filtro con su documento y registra la entrega")
    ap.add_argument("--archivos", default="", help="rutas que el cambio va a tocar, separadas por comas")
    ap.add_argument("--platform", default=".claude")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).expanduser().resolve()
    cfg = _cfg(root)
    layers = [x.strip() for x in a.capas.split(",") if x.strip() in LAYER_AGENTS]
    if not layers:
        layers = infer_layers(root, cfg) or list(LAYER_AGENTS)
    text, named = req_signal(root, a.req)
    files = changed_files(root) + [x.strip() for x in a.archivos.split(",") if x.strip()] + named
    stats: dict = {}
    items = reading_list(root, layers, a.platform, files, text, stats)
    mem = _memoria()
    if a.req:
        try:
            mem.record_delivery(root, a.platform, a.req, stats.get("entregadas", []), stats.get("candidatas", []))
        except Exception:
            pass
    otros = []
    if a.req and text:
        try:  # what OTHER projects learned about the same thing
            head = " ".join(l for l in text.splitlines()[:12] if l.strip())
            otros = mem.search(head, mem.STORE, exclude=kc.project_slug(root), kind="leccion", n=3)
        except Exception:
            otros = []
    if a.json:
        print(json.dumps({"capas": layers, "fuera_de_alcance": stats.get("fuera", []), "otros_proyectos": otros,
                          "leer": [{"path": str(i["path"].relative_to(root)), "why": i["why"],
                                                     "tokens": i["tokens"]} for i in items]},
                         ensure_ascii=False, indent=1))
        return 0
    print(f"Oficio para las capas: {', '.join(layers)}  ({len(items)} archivo(s), "
          f"~{sum(i['tokens'] for i in items) // 1000}K tokens, se leen UNA vez)")
    for i in items:
        print(f"   · {i['path'].relative_to(root).as_posix()}  — {i['why']}")
    if stats.get("fuera"):
        print(f"   – {len(stats['fuera'])} lección(es) de estas capas NO se listan: su alcance (`paths`/`keywords`) "
              f"no coincide con lo que toca el cambio")
    for h in otros:
        print(f"   ? de {h['proyecto']}: {h['titulo'][:90]} — {HERE / h['path']}")
    if otros:
        print("     (aprendido en otros proyectos; leelas solo si el título viene al caso. "
              "Más: kuraka-memoria.py buscar \"<texto>\")")
    if "frontend" in layers:
        print("   ! frontend: si el pedido referencia un diseño (frame de Pencil, enlace de Figma, "
              "archivo de diseño), ABRILO antes de escribir la pantalla; nunca lo infieras del texto.")
    if not items:
        print("   (este proyecto no tiene reglas de oficio ni capa propia montadas)")
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
    try:
        ctx = kc.session_context(kc.session_transcripts([sid]))[0] if sid else 0
    except Exception:
        ctx = 0
    if a.req and ctx >= 300_000:
        print(f"✂  la sesión YA carga ~{ctx // 1000}K tokens antes de escribir código. Dejá el REQ con sus "
              f"decisiones y escenarios, y construí en una sesión NUEVA: `/kuraka-directo --continuar {a.req}`.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
