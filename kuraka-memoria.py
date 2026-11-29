#!/usr/bin/env python3
"""kuraka-memoria — the lessons, retros and user adjustments of EVERY project,
searchable; and which lessons are still earning their place (0 tokens).

Three problems it answers (editorialcesarvallejo, 2026-11: 54 lessons, a project
layer of ~49K words, every lesson scoped by AGENT and none by code path):

  1. a lesson is loaded whenever its agent's layer is touched, relevant or not
     -> lessons declare `paths:` / `keywords:` and kuraka-oficio filters by them;
  2. what one project learned reaches another only through a harvest
     -> one full-text index over the whole central store (`buscar`);
  3. nothing ever leaves -> every delivery is recorded, the cycle says which
     lessons helped (`sirvio`), and `caducas` lists the ones that stopped.

Usage:
    kuraka-memoria.py buscar "<texto>" [--proyecto SLUG] [--otros-de SLUG] [--tipo leccion|retro|ajuste] [-n 5] [--json]
    kuraka-memoria.py indexar
    kuraka-memoria.py sirvio <root> --req REQ <LL-id> [<LL-id> ...]
    kuraka-memoria.py caducas <root> [--ciclos 8] [--archivar]
    kuraka-memoria.py sugerir-rutas <root> [--aplicar]

The index is a SQLite FTS5 file inside the store (`projects/.memoria.sqlite`),
rebuilt by itself when a source is newer. No embeddings, no server.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kuraka_common as kc  # noqa: E402

STORE = HERE / "projects"
DB_NAME = ".memoria.sqlite"
USO = "USO.json"
STOP = set("""de la el en y a los las del que un una por con para se su al lo como más mas o es no si ya
sin sobre entre cuando este esta esto the of and to in for on is that with""".split())


# --- lessons: scope ------------------------------------------------------------

LISTS = ("paths", "keywords", "modos")
DIRECT_MODES = {"directo", "ronda"}


def only_delegated(meta: dict) -> bool:
    """`modos: [delegado]` — a lesson about running the delegated pipeline
    (orchestrator prompts, freeze, agent hand-offs). The direct modes never
    receive it, and it is not judged stale for not being delivered there."""
    modes = {m.lower() for m in meta.get("modos") or []}
    return bool(modes) and not (modes & DIRECT_MODES)


def lesson_meta(path: Path) -> dict:
    """id / title / applies_to / paths / keywords / modos of a lesson's frontmatter.
    The three lists accept `[a, b]`, `a, b` or a block list."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}
    meta: dict = {"paths": [], "keywords": [], "modos": [], "applies_to": "", "id": "", "title": ""}
    if not text.startswith("---"):
        return meta
    end = text.find("\n---", 3)
    key = ""
    for raw in text[3:end if end != -1 else 1500].splitlines():
        item = re.match(r"^\s+-\s+(.+)$", raw)
        if item and key in LISTS:
            meta[key].append(item.group(1).strip().strip("\"'"))
            continue
        m = re.match(r"^([A-Za-z_]+):\s*(.*)$", raw)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if key in LISTS:
            meta[key] = [x.strip().strip("\"'") for x in val.strip("[]").split(",") if x.strip().strip("\"'")]
        elif key in meta:
            meta[key] = val.strip("\"'")
    return meta


def _path_hit(pattern: str, files: "list[str]") -> bool:
    pats = {pattern, pattern[3:] if pattern.startswith("**/") else pattern}
    prefix = pattern[:-3].rstrip("/") if pattern.endswith("/**") else ""
    for f in files:
        if prefix and (f == prefix or f.startswith(prefix + "/")):
            return True
        if any(fnmatch.fnmatch(f, p) for p in pats):
            return True
    return False


def scope_match(meta: dict, files: "list[str]", text: str) -> "bool | None":
    """None = the lesson declares no scope (always delivered) · True/False =
    whether the files touched or the requirement text activate it."""
    if not meta.get("paths") and not meta.get("keywords"):
        return None
    low = text.lower()
    return (any(_path_hit(p, files) for p in meta["paths"])
            or any(k.lower() in low for k in meta["keywords"] if k))


# --- usage ledger ----------------------------------------------------------------

def lessons_dir(root: Path, platform: str = ".claude") -> Path:
    return root / platform / "project" / "lessons-learned"


def _load_uso(d: Path) -> dict:
    try:
        data = json.loads((d / USO).read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data.setdefault("ciclos", [])
    data.setdefault("lecciones", {})
    return data


def _save_uso(d: Path, data: dict) -> None:
    (d / USO).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def record_delivery(root: Path, platform: str, req: str, delivered: "list[str]", every: "list[str]") -> None:
    """Called by kuraka-oficio: `req` saw `every` lesson and was handed `delivered`."""
    d = lessons_dir(root, platform)
    if not d.is_dir():
        return
    data = _load_uso(d)
    if req not in data["ciclos"]:
        data["ciclos"].append(req)
    for name in every:
        row = data["lecciones"].setdefault(name, {"desde": req, "entregas": [], "sirvio": []})
        if name in delivered and req not in row["entregas"]:
            row["entregas"].append(req)
    _save_uso(d, data)


def lesson_files(d: Path) -> "list[Path]":
    return [p for p in sorted(d.glob("*.md")) if not p.name.startswith("._") and not p.name.upper().startswith("INDEX")]


def cmd_sirvio(a) -> int:
    d = lessons_dir(Path(a.root).expanduser().resolve(), a.platform)
    data, done = _load_uso(d), []
    for want in a.ids:
        hit = next((p.name for p in lesson_files(d)
                    if p.name.lower().startswith(want.lower()) or lesson_meta(p).get("id", "").lower() == want.lower()), None)
        if not hit:
            print(f"   ✗ no hay lección «{want}»")
            continue
        row = data["lecciones"].setdefault(hit, {"desde": a.req, "entregas": [], "sirvio": []})
        if a.req not in row["sirvio"]:
            row["sirvio"].append(a.req)
        done.append(hit)
    if a.req not in data["ciclos"]:
        data["ciclos"].append(a.req)
    _save_uso(d, data)
    print(f"✅ {len(done)} lección(es) marcadas como útiles en {a.req}")
    return 0 if len(done) == len(a.ids) else 1


def cmd_caducas(a) -> int:
    d = lessons_dir(Path(a.root).expanduser().resolve(), a.platform)
    data = _load_uso(d)
    cycles, n = data["ciclos"], a.ciclos
    stale, checks = [], []
    for p in lesson_files(d):
        row = data["lecciones"].get(p.name)
        if not row or only_delegated(lesson_meta(p)):
            continue
        since = cycles[cycles.index(row["desde"]):] if row["desde"] in cycles else cycles
        window = set(since[-n:])
        delivered = [r for r in row["entregas"] if r in window]
        useful = [r for r in row["sirvio"] if r in window]
        if len(row["sirvio"]) >= 2:
            checks.append((p.name, len(row["sirvio"])))
        if len(since) >= n and not useful and (not delivered or len(delivered) * 2 >= n):
            stale.append((p, len(delivered)))
    print(f"Memoria de {d.parent.parent.parent.name}: {len(lesson_files(d))} lecciones, {len(cycles)} ciclo(s) con registro")
    if checks:
        print("   Sirvieron 2+ veces — convertilas en prueba, chequeo mecánico o hook (memoria que no cuesta tokens):")
        for name, k in checks:
            print(f"      · {name}  ({k} ciclos)")
    if not stale:
        print(f"   Ninguna caduca todavía (criterio: {n} ciclos sin servir)")
        return 0
    print(f"   Sin servir en los últimos {n} ciclos:")
    for p, k in stale:
        print(f"      · {p.name}  (entregada {k} vez/veces, útil 0)")
    if a.archivar:
        (d / "archivo").mkdir(exist_ok=True)
        for p, _ in stale:
            p.rename(d / "archivo" / p.name)
        print(f"✅ {len(stale)} movidas a lessons-learned/archivo/ (no se cargan; siguen en el índice)")
    else:
        print("   (con --archivar se mueven a lessons-learned/archivo/; decidilo vos)")
    return 0


def cmd_sugerir(a) -> int:
    """Propose `paths:` for lessons without scope, from the code paths each
    lesson itself names. Deterministic; nothing is written without --aplicar."""
    root = Path(a.root).expanduser().resolve()
    d = lessons_dir(root, a.platform)
    todo = 0
    for p in lesson_files(d):
        meta = lesson_meta(p)
        if meta.get("paths") or meta.get("keywords"):
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        found: list[str] = []
        for tok in re.findall(r"[A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)+/?", text):
            tok = tok.strip("./").rstrip(".,:;)")
            if tok.startswith((".claude", "docs/process")) or not (root / tok).exists():
                continue
            target = tok if (root / tok).is_dir() else str(Path(tok).parent)
            glob = target.rstrip("/") + "/**"
            if target not in ("", ".") and target.count("/") >= 1 and glob not in found:
                found.append(glob)
        found = [g for g in found if not any(o != g and g.startswith(o[:-2]) for o in found)][:4]
        if not found:
            print(f"   – {p.name}: no nombra rutas del repo (queda sin alcance: se carga siempre)")
            continue
        todo += 1
        print(f"   · {p.name}\n       paths: [{', '.join(found)}]")
        if a.aplicar and text.startswith("---") and "\n---" in text[3:]:
            end = text.find("\n---", 3)
            p.write_text(text[:end] + f"\npaths: [{', '.join(found)}]" + text[end:], encoding="utf-8")
    print(("✅ aplicado a " if a.aplicar else "Propuesta para ") + f"{todo} lección(es)"
          + ("" if a.aplicar else " — revisala y repetí con --aplicar"))
    return 0


# --- index -----------------------------------------------------------------------

def _sources(store: Path):
    for proj in sorted(p for p in store.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
        for kind, pattern in (("leccion", "layer/lessons-learned/*.md"), ("leccion", "layer/lessons-learned/archivo/*.md"),
                              ("retro", "cycles/*/RETRO-*.md"), ("ajuste", "cycles/*/AJUSTES-*.jsonl")):
            for f in sorted(proj.glob(pattern)):
                if not f.name.startswith("._") and not f.name.upper().startswith("INDEX"):
                    yield proj.name, kind, f


def _rows(project: str, kind: str, f: Path):
    text = f.read_text(encoding="utf-8", errors="ignore")
    if kind == "leccion":
        meta = lesson_meta(f)
        yield meta.get("id") or f.stem, meta.get("title") or f.stem, text
    elif kind == "retro":
        cycle = f.parent.name
        for part in re.split(r"\n(?=## )", text):
            head = part.strip().splitlines()[0].lstrip("# ").strip() if part.strip() else ""
            if len(part.split()) >= 12:
                yield cycle, head[:120], part
    else:
        for line in text.splitlines():
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("texto"):
                yield f.parent.name, f"{ev.get('tipo', '')} · debió: {ev.get('debio', '')}", str(ev["texto"])


def build(store: Path) -> int:
    db = store / DB_NAME
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    con.execute("CREATE VIRTUAL TABLE docs USING fts5(project UNINDEXED, kind UNINDEXED, ref UNINDEXED, "
                "path UNINDEXED, title, body, tokenize='unicode61 remove_diacritics 2')")
    n = 0
    for project, kind, f in _sources(store):
        for ref, title, body in _rows(project, kind, f):
            con.execute("INSERT INTO docs VALUES (?,?,?,?,?,?)",
                        (project, kind, ref, str(f.relative_to(store)), title, body))
            n += 1
    con.commit()
    con.close()
    return n


def _fresh(store: Path) -> bool:
    db = store / DB_NAME
    if not db.is_file():
        return False
    stamp = db.stat().st_mtime
    return all(f.stat().st_mtime <= stamp for _, _, f in _sources(store))


def search(query: str, store: Path = STORE, project: str = "", exclude: str = "", kind: str = "", n: int = 5) -> "list[dict]":
    if not store.is_dir():
        return []
    if not _fresh(store):
        build(store)
    words = [w for w in re.findall(r"[^\W_]{3,}", query.lower()) if w not in STOP][:24]
    if not words:
        return []
    sql = ("SELECT project, kind, ref, path, title, snippet(docs, 5, '«', '»', ' … ', 28), bm25(docs, 0,0,0,0, 4.0, 1.0) "
           "FROM docs WHERE docs MATCH ?")
    args: list = [" OR ".join(f'"{w}"*' for w in words)]
    for col, val, op in (("project", project, "="), ("project", exclude, "!="), ("kind", kind, "=")):
        if val:
            sql += f" AND {col} {op} ?"
            args.append(val)
    con = sqlite3.connect(store / DB_NAME)
    try:
        rows = con.execute(sql + " ORDER BY 7 LIMIT ?", args + [n]).fetchall()
    finally:
        con.close()
    return [{"proyecto": r[0], "tipo": r[1], "ref": r[2], "path": f"projects/{r[3]}", "titulo": r[4],
             "extracto": re.sub(r"\s+", " ", r[5]).strip()} for r in rows]


def cmd_buscar(a) -> int:
    hits = search(a.texto, STORE, a.proyecto, a.otros_de, a.tipo, a.n)
    if a.json:
        print(json.dumps(hits, ensure_ascii=False, indent=1))
        return 0
    if not hits:
        print("(nada en la memoria para eso)")
        return 0
    for h in hits:
        print(f"· [{h['proyecto']} · {h['tipo']} · {h['ref']}] {h['titulo']}\n    {h['extracto'][:260]}\n    {HERE / h['path']}")
    return 0


def main(argv: "list[str] | None" = None) -> int:
    kc.force_utf8_io()
    ap = argparse.ArgumentParser(prog="kuraka-memoria", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("buscar")
    b.add_argument("texto")
    b.add_argument("--proyecto", default="")
    b.add_argument("--otros-de", default="", help="excluir este proyecto (lo que aprendieron los demás)")
    b.add_argument("--tipo", default="", choices=["", "leccion", "retro", "ajuste"])
    b.add_argument("-n", type=int, default=5)
    b.add_argument("--json", action="store_true")
    sub.add_parser("indexar")
    for name in ("sirvio", "caducas", "sugerir-rutas"):
        p = sub.add_parser(name)
        p.add_argument("root")
        p.add_argument("--platform", default=".claude")
        if name == "sirvio":
            p.add_argument("--req", required=True)
            p.add_argument("ids", nargs="+")
        elif name == "caducas":
            p.add_argument("--ciclos", type=int, default=8)
            p.add_argument("--archivar", action="store_true")
        else:
            p.add_argument("--aplicar", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "indexar":
        print(f"✅ {build(STORE)} entradas indexadas en projects/{DB_NAME}")
        return 0
    return {"buscar": cmd_buscar, "sirvio": cmd_sirvio, "caducas": cmd_caducas, "sugerir-rutas": cmd_sugerir}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
