#!/usr/bin/env python3
"""kuraka-mount.py — mount the Kuraka vault into a consumer project.

Cross-platform (macOS / Linux / Windows) canonical implementation of the mount.
Replaces the old rsync/bash `mount-kuraka.sh` (which is now a thin wrapper around
this). No external dependencies — pure Python 3 + git. Sibling scripts are invoked
via `sys.executable` so it never assumes a `python3` on PATH (key on Windows).

What it does:
  1. banner + (TTY) interactive menu of categories / status-only + MCP detection
  2. pre-flight snapshot of local overrides, then copy the vault categories in
  3. re-apply project overrides on top, update .gitignore, register, offer restore
  4. auto-seed a migration-example layer, adoption check, command catalog + guide

Usage:  python3 kuraka-mount.py [target_dir] [--target claude|antigravity|cursor|codex]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path

import kuraka_common as kc

# Emit UTF-8 regardless of the console code page (Windows cp1252/cp850 would
# otherwise crash with UnicodeEncodeError on our emoji/box-drawing output).
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError, OSError):
        pass

DEFAULT_VAULT = "/Users/xmn/Documents/Agentes/AgentesTrabajos/kuraka"


def _self_dir() -> Path:
    return Path(__file__).resolve().parent


VAULT = Path(os.environ.get("KURAKA_VAULT", "") or _self_dir()).expanduser().resolve()


# --------------------------------------------------------------------------- io

def _enable_windows_ansi() -> None:
    """Best-effort enable of ANSI/VT sequences on the Windows console."""
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetConsoleMode(k.GetStdHandle(-11), 7)
    except Exception:
        pass


def color_ok() -> bool:
    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def run_py(script: str, *args: str, quiet: bool = False, check_env: bool = True):
    """Invoke a sibling vault script with the current interpreter."""
    import subprocess
    path = VAULT / script
    if not path.exists():
        return None
    env = dict(os.environ, KURAKA_VAULT=str(VAULT), PYTHONIOENCODING="utf-8") if check_env else None
    try:
        if quiet:
            r = subprocess.run([sys.executable, str(path), *args],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            r = subprocess.run([sys.executable, str(path), *args], env=env)
        return r.returncode
    except OSError:
        return None


def capture_py(script: str, *args: str) -> str:
    import subprocess
    path = VAULT / script
    if not path.exists():
        return ""
    try:
        r = subprocess.run([sys.executable, str(path), *args],
                           env=dict(os.environ, KURAKA_VAULT=str(VAULT), PYTHONIOENCODING="utf-8"),
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        return r.stdout
    except OSError:
        return ""


# ------------------------------------------------------------------------ banner

def banner() -> None:
    d = "\033[38;5;242m" if color_ok() else ""
    reset = "\033[0m" if color_ok() else ""
    ans = VAULT / "assets" / "kuraka-banner.ans"
    txt = VAULT / "assets" / "kuraka-banner.txt"
    print("")
    if color_ok() and ans.exists():
        sys.stdout.write(ans.read_text(encoding="utf-8", errors="ignore"))
    elif txt.exists():
        sys.stdout.write(d + txt.read_text(encoding="utf-8", errors="ignore") + reset)
    else:
        c = "\033[38;5;214m" if color_ok() else ""
        for line in (
            "   ██╗  ██╗██╗   ██╗██████╗  █████╗ ██╗  ██╗ █████╗ ",
            "   █████╔╝ ██║   ██║██████╔╝███████║█████╔╝ ███████║",
            "   ╚═╝  ╚═╝ ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝",
        ):
            print(f"{c}{line}{reset}")
    print(f"{d}        🪢  KURAKA · «el mayor» · framework multi-agente{reset}")
    print("")


# ---------------------------------------------------------------- file copying

def count_top(dstdir: Path) -> int:
    """Top-level .md/.sh files."""
    if not dstdir.is_dir():
        return 0
    return sum(1 for p in dstdir.iterdir() if p.is_file() and p.suffix in (".md", ".sh"))


def count_codex_skills(dstdir: Path) -> int:
    """Number of discoverable project-local Codex skills."""
    if not dstdir.is_dir():
        return 0
    return sum(1 for p in dstdir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())


def count_codex_agents(dstdir: Path) -> int:
    """Number of native Codex custom agent definitions."""
    if not dstdir.is_dir():
        return 0
    return sum(1 for p in dstdir.glob("*.toml") if p.is_file())


# Never mounted, whatever the category: interpreter caches and macOS
# AppleDouble metadata (the vault lives on an external volume).
ALWAYS_EXCLUDED = ("__pycache__", "*.pyc", "._*", ".DS_Store")


def _excluded(rel: Path, exclude: tuple[str, ...]) -> bool:
    pats = exclude + ALWAYS_EXCLUDED
    return any(fnmatch(part, pat) for part in rel.parts for pat in pats)


def sync_tree(src: Path, dst: Path, exclude: tuple[str, ...] = (), target_env: str = "claude") -> None:
    """Mirror src→dst. The vault is the source of truth; `copy_file` skips the
    write when the content already matches, so the mirror is idempotent.

    It deliberately does NOT keep the old `rsync --update` mtime guard
    ("skip if the destination is newer"). `restore_overrides` re-applies stored
    overrides with a fresh mtime, so any file that was ever an override became
    permanently NEWER than the vault and the mount silently stopped refreshing
    it — pinned to an old framework version even after the override was gone
    (2026-09: 13 projects frozen on a stale `run-audit`, each mount reporting
    success). Local tuning is preserved by the override subsystem, which is the
    mechanism designed for it — never by refusing to copy."""
    if not src.is_dir():
        return
    for root, _dirs, files in os.walk(src):
        for f in files:
            sp = Path(root) / f
            rel = sp.relative_to(src)
            if _excluded(rel, exclude):
                continue
            copy_file(sp, dst / rel, target_env=target_env)


def _expand_discipline(text: str) -> str:
    """Back-compat alias — the canonical implementation lives in kuraka_common
    so that write_mount_manifest() can reproduce a mount byte-for-byte."""
    from kuraka_common import expand_discipline
    return expand_discipline(text, VAULT)


def _shadowed(src_skills: Path, d: Path) -> tuple:
    """`("SKILL.md",)` when the flat vault skill of the same name exists and
    therefore owns that file; empty otherwise."""
    return ("SKILL.md",) if (src_skills / f"{d.name}.md").is_file() else ()


def _plan_rendered(target_env: str) -> bool:
    """Claude target on a non-max plan: agent model: lines are rendered."""
    return target_env == "claude" and not kc.claude_plan_is_identity(VAULT)


# --- Coexistence: never touch what the project versions in git -------------
# Filled by _init_ownership(target) at the start of main(). A destination the
# project TRACKS is project-owned: copy_file never overwrites it (unless it is
# already byte-identical), the mount never deletes it, and the run ends with the
# list of what was left alone. Non-git targets track nothing → old behavior.
_OWN: dict = {"target": None, "tracked": set(), "skipped": []}


def _init_ownership(target: Path) -> None:
    _OWN.clear()
    _OWN["target"] = target
    _OWN["tracked"] = kc.git_tracked_files(target)
    _OWN["skipped"] = []


def _tracked_rel(dst: Path) -> "str | None":
    """Posix path of dst relative to the target when the project tracks it."""
    t = _OWN["target"]
    if t is None or not _OWN["tracked"]:
        return None
    try:
        rel = dst.resolve().relative_to(t).as_posix() if dst.exists() else \
            (dst.parent.resolve() / dst.name).relative_to(t).as_posix()
    except (ValueError, OSError):
        return None
    return rel if rel in _OWN["tracked"] else None


def _skip_owned(label: str) -> None:
    if label not in _OWN["skipped"]:
        _OWN["skipped"].append(label)


def _owned_skills(dst_skills: Path) -> "set[str]":
    t = _OWN["target"]
    if t is None:
        return set()
    try:
        p_name = dst_skills.parent.resolve().relative_to(t).as_posix()
    except (ValueError, OSError):
        return set()
    return kc.project_owned_skills(_OWN["tracked"], p_name)


def _rendered_bytes(src: Path, target_env: str) -> bytes:
    """Exactly what copy_file would write for this source and platform."""
    if src.suffix == ".md" and (target_env != "claude" or _plan_rendered(target_env)):
        from kuraka_common import render_for_platform
        return render_for_platform(
            src.read_text(encoding="utf-8", errors="ignore"),
            target_env, VAULT).encode("utf-8")
    return src.read_bytes()


def copy_file(src: Path, dst: Path, target_env: str = "claude") -> None:
    """Write what the mount owes this path, unless it is already exactly that.

    Content-addressed rather than mtime-addressed: skipping identical files
    keeps the mount idempotent (no gratuitous mtime churn) without ever letting
    a newer-but-stale destination survive a refresh."""
    import shutil
    if not src.is_file():
        return
    if dst.is_file() and dst.read_bytes() == _rendered_bytes(src, target_env):
        return
    owned = _tracked_rel(dst)
    if owned:
        _skip_owned(owned)  # versioned by the project: its copy wins
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix == ".md" and (target_env != "claude" or _plan_rendered(target_env)):
        # Non-Claude renders SUBTRACT from the Claude-native vault superset:
        # drop Claude-only harness frontmatter (tools/maxTurns/...), re-expand
        # the manual discipline prose the Claude hooks replace, then apply the
        # platform's path projection. The claude target below stays a
        # byte-identical copy — required by detect_overrides().
        # The transform itself lives in kuraka_common.render_for_platform: the
        # mount manifest hashes the output of that SAME function, which is what
        # keeps a non-Claude mount from reading as one giant override.
        from kuraka_common import render_for_platform
        text = render_for_platform(
            src.read_text(encoding="utf-8", errors="ignore"), target_env, VAULT)
        # newline="\n": the manifest baseline is hashed as UTF-8 LF, so the
        # mount must not let Windows translate line endings on write.
        # (open(...) rather than Path.write_text(newline=…) — 3.9 compat.)
        with open(dst, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    else:
        shutil.copy2(src, dst)


PANEL_MARKETPLACE = "kuraka"
PANEL_PLUGIN = "kuraka-panel@kuraka"


def wire_kuraka_panel(platform_dir: Path, want: "bool | None" = None):
    """Declare the vault's mods marketplace and enable the Kuraka panel in the project's PERSONAL settings
    (.claude/settings.local.json, never versioned). A relative-path plugin of a local directory marketplace
    loads at session start with no install, under ANY account / CLAUDE_CONFIG_DIR, once the folder is trusted
    (code.claude.com/docs/en/plugins/loading.md) — a user with two Claude accounts did not find the panel
    in the account where it was never installed. `want`: True/False from --panel/--sin-panel; None keeps a
    previous explicit `false` (the user turned it off) and otherwise enables it. Returns True if the file
    changed, False if not, or an error string."""
    mods = VAULT / "mods"
    if not (mods / ".claude-plugin" / "marketplace.json").is_file():
        return False
    sfile = platform_dir / "settings.local.json"
    settings: dict = {}
    if sfile.is_file():
        try:
            settings = json.loads(sfile.read_text(encoding="utf-8"))
        except Exception:
            return "settings.local.json no es JSON válido — arreglalo y volvé a montar"
    before = json.dumps(settings, sort_keys=True)
    enabled = settings.setdefault("enabledPlugins", {})
    on = want if want is not None else enabled.get(PANEL_PLUGIN) is not False
    markets = settings.setdefault("extraKnownMarketplaces", {})
    if on:
        markets[PANEL_MARKETPLACE] = {"source": {"source": "directory", "path": str(mods)}}
        enabled[PANEL_PLUGIN] = True
    else:
        markets.pop(PANEL_MARKETPLACE, None)
        enabled[PANEL_PLUGIN] = False          # remembered: the next mount does not turn it back on
    for k in ("extraKnownMarketplaces", "enabledPlugins"):
        if not settings[k]:
            settings.pop(k)
    if json.dumps(settings, sort_keys=True) == before:
        return False
    sfile.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _OWN["panel"] = on
    return True


def refresh_panel_caches() -> "list[str]":
    """Claude Code runs an installed plugin from a COPY under <config>/plugins/cache/<market>/<plugin>/<version>/
    and only re-copies it when the version changes. The panel stayed on 0.1.0 in both of a user's accounts while
    three fixes (the Aprobar button, the reviewer counts) sat in the vault: /reload-plugins re-read the stale copy.
    For every account that has the panel cached without the vault's version, run the marketplace + plugin update.
    Returns one line per account touched. Never under pytest (it would touch the real home)."""
    if os.environ.get("PYTEST_CURRENT_TEST") or not shutil.which("claude"):
        return []
    try:
        version = json.loads((VAULT / "mods" / "kuraka-panel" / ".claude-plugin" / "plugin.json").read_text())["version"]
    except Exception:
        return []
    homes = {Path(os.environ["CLAUDE_CONFIG_DIR"]).expanduser()} if os.environ.get("CLAUDE_CONFIG_DIR") else set()
    homes |= {Path.home() / ".claude", *Path.home().glob(".claude-*")}
    out = []
    for home in sorted(homes):
        cache = home / "plugins" / "cache" / PANEL_MARKETPLACE / "kuraka-panel"
        if not cache.is_dir() or (cache / version).is_dir():
            continue
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(home)}
        try:
            subprocess.run(["claude", "plugin", "marketplace", "update", PANEL_MARKETPLACE], env=env,
                           capture_output=True, timeout=60)
            r = subprocess.run(["claude", "plugin", "update", PANEL_PLUGIN], env=env, capture_output=True,
                               text=True, timeout=60)
            ok = r.returncode == 0 and (cache / version).is_dir()
        except Exception:
            ok = False
        out.append(f"{'✓' if ok else '⚠'} panel {version} en {home.name}"
                   + ("" if ok else f" — corré: CLAUDE_CONFIG_DIR={home} claude plugin update {PANEL_PLUGIN}"))
    return out


def merge_claude_hook_settings(platform_dir: Path):
    """Merge the vault's hooks/settings-hooks.json wiring into the consumer's
    .claude/settings.json (claude target only). Non-destructive and idempotent:
    entries whose command path contains `.claude/hooks/` are kuraka-owned and
    replaced; every user-added hook entry is preserved. Returns True if the
    file changed, False if already up to date, or an error string (the mount
    never clobbers a settings.json it cannot parse)."""
    tmpl = VAULT / "hooks" / "settings-hooks.json"
    if not tmpl.is_file():
        return False
    try:
        desired = json.loads(tmpl.read_text(encoding="utf-8")).get("hooks", {})
    except Exception as e:
        return f"unreadable template: {e}"
    def _is_kuraka(entry: dict) -> bool:
        return any(".claude/hooks/" in h.get("command", "")
                   for h in entry.get("hooks", []) if isinstance(h, dict))

    # A settings.json the team VERSIONS is theirs (azure keeps its validar-pr
    # hooks there): Kuraka wires into settings.local.json instead — Claude Code
    # loads and merges both — and never edits the tracked file.
    shared = platform_dir / "settings.json"
    sfile = shared
    if _tracked_rel(shared):
        try:
            old = json.loads(shared.read_text(encoding="utf-8")).get("hooks", {})
            committed = sum(1 for es in old.values() for e in es if _is_kuraka(e))
        except Exception:
            committed = 0
        # A tracked settings.json that ALREADY carries Kuraka hook entries was
        # committed with them on purpose (editorialcesarvallejo): the project
        # opted into Kuraka managing them there. Keep updating in place —
        # writing settings.local.json too would wire every hook TWICE (Claude
        # Code merges both files). Only a tracked file with NO Kuraka entries
        # is the team's alone, and then Kuraka goes to settings.local.json.
        if committed:
            _OWN["hook_file_inplace"] = True
        else:
            sfile = platform_dir / "settings.local.json"
            _OWN.setdefault("hook_file", sfile.name)
    settings = {}
    if sfile.is_file():
        try:
            settings = json.loads(sfile.read_text(encoding="utf-8"))
        except Exception:
            return f"existing {sfile.name} is not valid JSON — fix it and re-mount"
    hooks = settings.setdefault("hooks", {})

    changed = False
    for event, entries in desired.items():
        current = hooks.get(event, [])
        # Per HOOK, not per group: a project hook wired in the same matcher group
        # as a Kuraka one (editorial's block_rewriters beside gate_integrity under
        # "Bash") was dropped with the whole group on every mount.
        kept = []
        for e in current:
            if not _is_kuraka(e):
                kept.append(e)
                continue
            own = [h for h in e.get("hooks", []) if isinstance(h, dict) and ".claude/hooks/" not in h.get("command", "")]
            if own:
                kept.append({**e, "hooks": own})
        new = kept + entries
        if new != current:
            hooks[event] = new
            changed = True
    if changed:
        sfile.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    return changed


def sync_claude_skills(src_skills: Path, dst_skills: Path) -> int:
    """Claude-native skills: each vault skills/<n>.md lands BOTH as the
    registered directory form .claude/skills/<n>/SKILL.md (what current Claude
    Code discovers — flat .md files in skills/ are NOT registered) and as the
    legacy flat .claude/skills/<n>.md (transition compat: agent prompts still
    Read the flat path; retire the flat copy one suite version after all
    references move). Both copies are byte-identical to the vault — required by
    the override subsystem's byte comparison (kuraka_common canonicalizes
    skills/<n>/SKILL.md to the skills/<n>.md baseline). Subdirectories are
    synced as-is.

    EXCEPTION — name collision with a slash command: a registered skill SHADOWS
    a same-named `.claude/commands/<n>.md`, so mounting `skills/kuraka/SKILL.md`
    made `/kuraka` resolve to the (non-invocable) skill instead of the command
    entrypoint. For any skill whose name matches a command, only the flat copy
    is mounted (the orchestrator and the command read it by path anyway) and any
    previously mounted directory form is removed."""
    dst_skills.mkdir(parents=True, exist_ok=True)
    command_names = {c.stem for c in (VAULT / "commands").glob("*.md")}
    owned = _owned_skills(dst_skills)
    count = 0
    for p in sorted(src_skills.glob("*.md")):
        if not kc.skill_mounted_on(p.stem, "claude"):
            continue
        if p.stem in owned:
            # The project versions its own skill of this name (azure: validar-pr,
            # security-audit) — it is the one Claude must register.
            _skip_owned(f"{dst_skills.name}/{p.stem}/ (skill del proyecto)")
            continue
        skill_dir = dst_skills / p.stem
        if p.stem in command_names:
            # Never register a skill that would shadow the /<n> command.
            legacy = skill_dir / "SKILL.md"
            if legacy.is_file() and not _tracked_rel(legacy):
                legacy.unlink()
                if not any(skill_dir.iterdir()):
                    skill_dir.rmdir()
            copy_file(p, dst_skills / p.name, target_env="claude")
            count += 1
            continue
        skill_dir.mkdir(parents=True, exist_ok=True)
        copy_file(p, skill_dir / "SKILL.md", target_env="claude")
        copy_file(p, dst_skills / p.name, target_env="claude")
        count += 1
    # A vault skill DIRECTORY may shadow the flat skill of the same name. The
    # flat `skills/<n>.md` is the canonical source (it is what gets rendered into
    # `<n>/SKILL.md` just above), so the directory contributes its extra files
    # (rules/, references/) but never its own SKILL.md — otherwise a stale copy
    # inside the vault silently overwrites the fresh render. Until the mtime
    # guard was removed this was masked by luck: the just-written file happened
    # to be newer, so the overwrite was skipped.
    for d in src_skills.iterdir():
        if d.is_dir() and kc.skill_mounted_on(d.name, "claude") and d.name not in owned:
            sync_tree(d, dst_skills / d.name,
                      exclude=_shadowed(src_skills, d)
                      + kc.skill_asset_excludes(d.name, "claude"),
                      target_env="claude")
    return count


def ensure_claude_md_block(target: Path) -> bool:
    """Guarantee the consumer's CLAUDE.md carries the kuraka managed block
    (claude target only): a native @import of the always-on evidence rule, so
    rule 19 binds EVERY session — not only the ones entered through /kuraka.
    Idempotent; content between the markers is owned and rewritten by the
    mount, everything else in the file is untouched."""
    begin, end = "<!-- kuraka:managed:begin -->", "<!-- kuraka:managed:end -->"
    block = (
        f"{begin}\n"
        "<!-- Managed by kuraka-mount — do not edit inside the markers. -->\n"
        "@.claude/rules/19-evidence.md\n"
        f"{end}"
    )
    cm = target / "CLAUDE.md"
    committed_block = cm.is_file() and begin in cm.read_text(encoding="utf-8", errors="ignore")
    if _tracked_rel(cm) and not committed_block:
        # The team versions CLAUDE.md: keep the managed block in the per-user
        # CLAUDE.local.md (loaded by Claude Code, excluded locally) instead.
        cm = target / "CLAUDE.local.md"
        _OWN["claude_md"] = cm.name
    if cm.is_file():
        text = cm.read_text(encoding="utf-8", errors="ignore")
        if begin in text and end in text:
            head, _, rest = text.partition(begin)
            _, _, tail = rest.partition(end)
            new = head + block + tail
        else:
            new = text.rstrip("\n") + "\n\n" + block + "\n"
    else:
        new = ("# Project instructions\n\n" + block + "\n")
    if cm.is_file() and new == cm.read_text(encoding="utf-8", errors="ignore"):
        return False
    cm.write_text(new, encoding="utf-8")
    return True


def sync_antigravity_skills(src_skills: Path, dst_skills: Path) -> int:
    """Sync vault skills to .agents/skills/ in Antigravity native skill structure:
    each skill is a directory .agents/skills/<skill_name>/SKILL.md, plus preserving
    subdirectories like evals/ and sentry-triage/."""
    dst_skills.mkdir(parents=True, exist_ok=True)
    owned = _owned_skills(dst_skills)
    count = 0
    for p in src_skills.glob("*.md"):
        if not kc.skill_mounted_on(p.stem, "agents"):
            continue
        if p.stem in owned:
            _skip_owned(f"{dst_skills.name}/{p.stem}/ (skill del proyecto)")
            continue
        skill_name = p.stem
        skill_dir = dst_skills / skill_name
        skill_dir.mkdir(parents=True, exist_ok=True)
        copy_file(p, skill_dir / "SKILL.md", target_env="antigravity")
        copy_file(p, dst_skills / p.name, target_env="antigravity")
        count += 1
    # A vault skill DIRECTORY may shadow the flat skill of the same name. The
    # flat `skills/<n>.md` is the canonical source (it is what gets rendered into
    # `<n>/SKILL.md` just above), so the directory contributes its extra files
    # (rules/, references/) but never its own SKILL.md — otherwise a stale copy
    # inside the vault silently overwrites the fresh render. Until the mtime
    # guard was removed this was masked by luck: the just-written file happened
    # to be newer, so the overwrite was skipped.
    for d in src_skills.iterdir():
        if d.is_dir() and kc.skill_mounted_on(d.name, "agents") and d.name not in owned:
            sync_tree(d, dst_skills / d.name,
                      exclude=_shadowed(src_skills, d)
                      + kc.skill_asset_excludes(d.name, "agents"))
    return count


def _codex_skill_text(name: str, description: str, body: str, source_kind: str,
                      vault: Path | None = None) -> str:
    """Back-compat alias — canonical implementation in kuraka_common, so the
    mount manifest baseline for .codex/skills/<n>/SKILL.md matches what this
    writes (that projection is NOT a plain copy_file render)."""
    from kuraka_common import codex_skill_text
    return codex_skill_text(name, description, body, source_kind, vault)

def _frontmatter_and_body(path: Path) -> tuple[dict[str, str], str]:
    from kuraka_common import split_frontmatter
    return split_frontmatter(path.read_text(encoding="utf-8", errors="ignore"))

def adapt_codex_paths(text: str) -> str:
    """Translate Claude paths and command mentions to the Codex projection.

    Back-compat alias — the canonical implementation lives in kuraka_common so
    the mount and the mount-manifest baseline can never drift apart."""
    from kuraka_common import adapt_codex_paths as _impl
    return _impl(text)

def sync_codex_skills(src_skills: Path, dst_skills: Path) -> int:
    """Sync only reusable Kuraka skills as Codex-native project skills.

    Agent roles are rendered separately to `.codex/agents/*.toml`; publishing
    them as skills duplicates the catalog and prevents native delegation.
    """
    dst_skills.mkdir(parents=True, exist_ok=True)
    count = 0

    if src_skills.is_dir():
        for p in sorted(src_skills.glob("*.md")):
            if p.name.endswith(".append.md"):
                continue
            fm, body = _frontmatter_and_body(p)
            name = fm.get("name") or p.stem
            desc = fm.get("description") or f"Kuraka workflow skill: {name}"
            skill_dir = dst_skills / name
            skill_dir.mkdir(parents=True, exist_ok=True)
            # newline="\n": keep the bytes identical to the manifest baseline
            # (which hashes this same projection) on Windows too.
            with open(skill_dir / "SKILL.md", "w", encoding="utf-8", newline="\n") as fh:
                fh.write(_codex_skill_text(name, desc, body, "skill",
                                           src_skills.parent))
            if name == "kuraka":
                reference = skill_dir / "references" / "workflow.md"
                reference.parent.mkdir(parents=True, exist_ok=True)
                reference.write_text(
                    kc.render_for_platform(body, "codex", src_skills.parent),
                    encoding="utf-8",
                )
            count += 1
        # same rule as the Claude mount: the flat skill owns SKILL.md (here it
        # is rebuilt as a Codex-native projection), the directory only adds its
        # extra files.
        for d in src_skills.iterdir():
            if d.is_dir():
                sync_tree(d, dst_skills / d.name, exclude=_shadowed(src_skills, d),
                          target_env="codex")

    return count


CODEX_REASONING_EFFORT = {
    "frontier": "high",
    "heavy": "high",
    "balanced": "medium",
    "fast": "low",
}

CODEX_READ_ONLY_AGENTS = {
    "architect-reviewer",
    "code-reviewer",
    "security-reviewer",
    "final-auditor",
    "migration-reviewer",
    "pattern-detector",
}


def read_codex_agent_settings(vault: Path) -> dict[str, tuple[str | None, str]]:
    """Resolve Codex model settings from MODEL-ROUTING.yaml without PyYAML.

    A placeholder such as `<most-capable available>` intentionally omits the
    `model` key so the custom agent inherits the user's valid Codex model.
    """
    routing = vault / "MODEL-ROUTING.yaml"
    if not routing.is_file():
        return {}
    agent_tiers: dict[str, str] = {}
    codex_models: dict[str, str] = {}
    section = ""
    platform = ""
    for raw in routing.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip().split(" #", 1)[0].strip()
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if indent == 0:
            section = key
            platform = ""
        elif section == "agents":
            agent_tiers[key] = value
        elif section == "platforms" and indent == 2:
            platform = key
        elif section == "platforms" and platform == "codex" and indent >= 4:
            codex_models[key] = value

    settings: dict[str, tuple[str | None, str]] = {}
    for name, tier in agent_tiers.items():
        model = codex_models.get(tier)
        if model and (model.startswith("<") or model == "inherit"):
            model = None
        settings[name] = (model, CODEX_REASONING_EFFORT.get(tier, "medium"))
    return settings


def _toml_multiline_literal(text: str) -> str:
    """Encode instructions as a TOML multiline literal string."""
    if "'''" in text:
        raise ValueError("Codex agent source contains unsupported TOML literal delimiter")
    return "'''\n" + text.rstrip() + "\n'''"


def render_codex_agent_toml(name: str, description: str, body: str,
                             model: str | None, reasoning_effort: str,
                             sandbox_mode: str) -> str:
    """Render a native Codex custom agent from a Claude-source agent body."""
    instructions = f"""# Kuraka Codex Agent Contract

You are the `{name}` subagent in a gated Kuraka workflow. Work only on the
phase and inputs supplied by the orchestrator. Do not advance phases, invoke
other Kuraka agents, or request approval from the user directly.

Load the referenced skills, project layer, stack profile, rules, and output
schema before acting. Preserve evidence with file paths and run only the
validation appropriate to this phase.

Return exactly one handoff status:
- `DONE`: list produced or inspected artifacts and validation evidence.
- `CLARIFY`: state the blocking question and why it prevents a valid output.
- `BLOCKED`: state the missing dependency or failed precondition.
- `VALIDATION_FAILED`: state the failed check and affected artifacts.

The orchestrator owns checkpoints, telemetry, phase gates, user interaction,
and final decisions. Never invent unavailable usage metrics; report them as
`unknown` when requested.

--- Source role instructions ---

{adapt_codex_paths(body)}
"""
    lines = [
        f"name = {json.dumps(name)}",
        f"description = {json.dumps(adapt_codex_paths(description))}",
    ]
    if model:
        lines.append(f"model = {json.dumps(model)}")
    lines.extend([
        f"model_reasoning_effort = {json.dumps(reasoning_effort)}",
        f"sandbox_mode = {json.dumps(sandbox_mode)}",
        f"developer_instructions = {_toml_multiline_literal(instructions)}",
        "",
    ])
    return "\n".join(lines)


def sync_codex_agents(src_agents: Path, dst_agents: Path, vault: Path) -> int:
    """Compile Claude-source Markdown agents to native Codex TOML agents."""
    dst_agents.mkdir(parents=True, exist_ok=True)
    settings = read_codex_agent_settings(vault)
    count = 0
    for source in sorted(src_agents.glob("*.md")):
        fm, body = _frontmatter_and_body(source)
        name = fm.get("name") or source.stem
        description = fm.get("description") or f"Kuraka specialist agent: {name}."
        model, effort = settings.get(name, (None, "medium"))
        sandbox = "read-only" if name in CODEX_READ_ONLY_AGENTS else "workspace-write"
        rendered = render_codex_agent_toml(name, description, body, model, effort, sandbox)
        (dst_agents / f"{name}.toml").write_text(rendered, encoding="utf-8")
        count += 1
    return count


def ensure_codex_agent_config(config_path: Path) -> bool:
    """Add Kuraka's safe concurrency default without replacing user config."""
    key = "max_concurrent_threads_per_session"
    default = f"{key} = 4"
    if not config_path.exists():
        config_path.write_text("[agents]\n" + default + "\n", encoding="utf-8")
        return True

    lines = config_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    section_start = None
    section_end = len(lines)
    for index, line in enumerate(lines):
        if line.strip() == "[agents]":
            section_start = index
            continue
        if section_start is not None and line.strip().startswith("["):
            section_end = index
            break
    if section_start is None:
        suffix = "\n" if lines else ""
        config_path.write_text("\n".join(lines) + suffix + "\n[agents]\n" + default + "\n", encoding="utf-8")
        return True
    if any(line.strip().startswith(key + " =") for line in lines[section_start + 1:section_end]):
        return False
    lines.insert(section_end, default)
    config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


# ------------------------------------------------------------------------- main

_EXCLUDE_BEGIN = "# >>> kuraka (gestionado por kuraka-mount — local, no se versiona) >>>"
_EXCLUDE_END = "# <<< kuraka <<<"


def write_local_excludes(target: Path, gitignore: Path, patterns: list) -> str:
    """Write Kuraka's ignore patterns to the repo's LOCAL exclude file
    (`git rev-parse --git-path info/exclude`, worktree-safe), never to the
    project's .gitignore. An uncommitted .gitignore edit is exactly what GitHub
    Desktop stashes on a branch switch — and once it is stashed, .claude/agents,
    kuraka.config.yaml and docs/ stop being ignored and get stashed too (azure:
    5 stashes 2026-11-05..13 carried the whole Kuraka state away). Idempotent
    marker block. Non-git targets fall back to .gitignore (nothing to stash)."""
    import subprocess as _sp
    body = [p for p in patterns if p and not p.startswith("#")]
    try:
        r = _sp.run(["git", "-C", str(target), "rev-parse", "--git-path", "info/exclude"],
                    capture_output=True, text=True, check=False)
    except OSError:
        r = None
    if r is None or r.returncode != 0 or not r.stdout.strip():
        existing = gitignore.read_text(encoding="utf-8", errors="ignore").splitlines() \
            if gitignore.exists() else []
        to_add = [p for p in patterns if p not in existing]
        if to_add:
            with gitignore.open("a", encoding="utf-8") as fh:
                for p in to_add:
                    fh.write(p + "\n")
            return f"   + {len(to_add)} entradas añadidas a .gitignore (sin git)"
        return "   ✓ .gitignore al día (sin git)"
    excl = Path(r.stdout.strip())
    if not excl.is_absolute():
        excl = (target / excl).resolve()
    block = "\n".join([_EXCLUDE_BEGIN, *body, _EXCLUDE_END])
    text = excl.read_text(encoding="utf-8", errors="ignore") if excl.is_file() else ""
    if _EXCLUDE_BEGIN in text and _EXCLUDE_END in text:
        head, _, rest = text.partition(_EXCLUDE_BEGIN)
        _, _, tail = rest.partition(_EXCLUDE_END)
        new = head + block + tail
    else:
        new = (text.rstrip("\n") + "\n\n" if text.strip() else "") + block + "\n"
    msg = "   ✓ ignores de Kuraka en .git/info/exclude (local: no se versiona ni se va en un stash)"
    if new != text:
        excl.parent.mkdir(parents=True, exist_ok=True)
        excl.write_text(new, encoding="utf-8")
        msg = "   + ignores de Kuraka escritos en .git/info/exclude (local: no se versiona ni se va en un stash)"
    # A Kuraka block left UNCOMMITTED in .gitignore by an older mount is the
    # stash hazard itself: say so, never edit the team's file.
    try:
        d = _sp.run(["git", "-C", str(target), "diff", "HEAD", "--", ".gitignore"],
                    capture_output=True, text=True, check=False).stdout
        untracked = ".gitignore" not in kc.git_tracked_files(target) and gitignore.exists()
    except OSError:
        d, untracked = "", False
    old_marker = "# Kuraka framework files"
    if old_marker in "\n".join(l for l in d.splitlines() if l.startswith("+")) or \
            (untracked and old_marker in gitignore.read_text(encoding="utf-8", errors="ignore")):
        msg += ("\n   ⚠ .gitignore tiene un bloque Kuraka SIN commitear de un mount anterior: "
                "descartalo (`git checkout -- .gitignore` o quitá esas líneas) — un stash se lo "
                "lleva y con él todo el estado Kuraka; ahora vive en .git/info/exclude")
    return msg


def main() -> int:
    _enable_windows_ansi()

    # argument parsing for target directory and target platform
    target_dir_arg = None
    target_env = "claude"

    args_list = sys.argv[1:]
    if any(arg in ("-h", "--help") for arg in args_list):
        print("Usage: python3 kuraka-mount.py [target_dir] [--target claude|antigravity|cursor|codex] [--plan max|pro|team|max-plus] [--update]")
        print("Mount Kuraka framework artifacts into a consumer project.")
        print("")
        print("  --update / -u / update   Framework-only refresh: updates agents, skills,")
        print("                           commands, rules, hooks, contexts, stack-profiles,")
        print("                           templates and tests/kuraka from the vault, re-applies")
        print("                           your overrides, and NEVER touches project history")
        print("                           (docs/process/**, checkpoints, .claude/project/,")
        print("                           kuraka.config.yaml). Non-interactive.")
        print("                           PLATFORM-AWARE: without --target it auto-detects the")
        print("                           platform(s) already mounted in the project (.claude /")
        print("                           .agents / .codex / .cursor) and refreshes EACH with")
        print("                           its own render — it never first-mounts a platform.")
        print("                           Restart the session afterwards to re-register")
        print("                           agents/skills/hooks.")
        print("")
        print("  --plan max|pro|team|max-plus  Claude account plan (claude target only). Picks the")
        print("                           model column of MODEL-ROUTING.yaml claude_plans:")
        print("                             max  = Claude Max: Fable gates, Opus judgment")
        print("                             pro  = Claude Pro ($20): Sonnet ceiling, Haiku fast")
        print("                             team = Claude Team standard seat (= pro)")
        print("                             max-plus = Claude Max, one tier up: Opus builds, Sonnet fast")
        print("                           Precedence: --plan > $KURAKA_CLAUDE_PLAN > the plan")
        print("                           this project was last mounted with > TTY question > max.")
        print("                           Recorded in .claude/.kuraka-mount-manifest.json.")
        print("")
        print("  --panel | --sin-panel    Declare (default) or remove the Kuraka panel mod in the project's")
        print("                           .claude/settings.local.json: loads in any Claude account, no install.")
        print("  --fable | --sin-fable    Use Fable (the most expensive model, 2x Opus) for the judgment")
        print("                           gates, or Opus in its place. Precedence: flag > $KURAKA_FABLE >")
        print("                           this project's last choice > TTY question > no Fable.")
        return 0
    update_mode = False
    target_env_explicit = False
    plan_arg = None
    fable_arg: "bool | None" = None
    panel_arg: "bool | None" = None
    i = 0
    while i < len(args_list):
        a = args_list[i]
        if a in ("--target", "-t"):
            if i + 1 < len(args_list):
                target_env = args_list[i + 1]
                target_env_explicit = True
                i += 2
            else:
                i += 1
        elif a.startswith("--target="):
            target_env = a.split("=", 1)[1]
            target_env_explicit = True
            i += 1
        elif a in ("--update", "-u", "update"):
            update_mode = True
            i += 1
        elif a == "--plan":
            plan_arg = args_list[i + 1] if i + 1 < len(args_list) else None
            i += 2
        elif a.startswith("--plan="):
            plan_arg = a.split("=", 1)[1]
            i += 1
        elif a in ("--fable", "--con-fable"):
            fable_arg = True
            i += 1
        elif a in ("--sin-fable", "--no-fable"):
            fable_arg = False
            i += 1
        elif a.startswith("--fable="):
            fable_arg = kc.parse_fable(a.split("=", 1)[1])
            i += 1
        elif a == "--panel":
            panel_arg = True
            i += 1
        elif a in ("--sin-panel", "--no-panel"):
            panel_arg = False
            i += 1
        else:
            if not target_dir_arg:
                target_dir_arg = a
            i += 1

    target = Path(target_dir_arg or os.getcwd()).expanduser().resolve()

    if not VAULT.is_dir():
        print(f"❌ ERROR: vault no encontrado en {VAULT}", file=sys.stderr)
        return 1
    if not target.is_dir():
        print(f"❌ ERROR: target no existe: {target}", file=sys.stderr)
        return 1

    # --update is PLATFORM-AWARE: it refreshes what is already mounted, with
    # that platform's own render — mounting Claude-only material into an
    # Antigravity/Codex/Cursor project (or vice versa) is exactly the failure
    # mode this block prevents. An update never first-mounts a platform.
    ENV_DIRS = {"claude": ".claude", "antigravity": ".agents",
                "codex": ".codex", "cursor": ".cursor"}

    def _mounted_for(env: str) -> bool:
        return (target / ENV_DIRS[env] / "agents").is_dir()

    if update_mode:
        if target_env_explicit:
            if target_env not in ENV_DIRS:
                print(f"❌ ERROR: target desconocido '{target_env}'", file=sys.stderr)
                return 1
            if not _mounted_for(target_env):
                print(f"❌ ERROR: este proyecto NO está montado para '{target_env}' "
                      f"(no existe {ENV_DIRS[target_env]}/agents/).", file=sys.stderr)
                print("   --update solo refresca plataformas ya montadas; para estrenar una,",
                      file=sys.stderr)
                print(f"   corre el mount completo: kuraka-mount.py {target} --target {target_env}",
                      file=sys.stderr)
                return 1
        else:
            detected = [e for e in ("claude", "antigravity", "codex", "cursor")
                        if _mounted_for(e)]
            if not detected:
                print("❌ ERROR: ninguna plataforma Kuraka montada en este proyecto "
                      "(.claude/.agents/.codex/.cursor sin agents/).", file=sys.stderr)
                print("   Corre primero el mount completo: kuraka-mount.py <target> "
                      "[--target <plataforma>]", file=sys.stderr)
                return 1
            if len(detected) == 1:
                target_env = detected[0]
                print(f"🪢 kuraka update — plataforma detectada: {target_env}")
            else:
                import subprocess as _sp
                print(f"🪢 kuraka update — plataformas montadas detectadas: {', '.join(detected)}")
                print("   → actualizando cada una con su propio render…")
                print("")
                rc = 0
                for env in detected:
                    r = _sp.run([sys.executable, str(Path(__file__).resolve()),
                                 str(target), "--update", "--target", env]
                                + (["--plan", plan_arg] if plan_arg else [])
                                + ([] if fable_arg is None else ["--fable" if fable_arg else "--sin-fable"])
                                + ([] if panel_arg is None else ["--panel" if panel_arg else "--sin-panel"]))
                    rc = max(rc, r.returncode)
                return rc

    banner()
    print(f"   vault:    {VAULT}")
    print(f"   target:   {target}")
    print(f"   entorno:  {target_env}")
    if update_mode:
        print("   modo:     UPDATE — solo framework; historial del proyecto intacto")
        print("             (docs/process/**, checkpoints, .claude/project/ y")
        print("             kuraka.config.yaml no se tocan; overrides se preservan)")
    print("")

    # Determine platform customization directory
    if target_env == "antigravity":
        platform_dir = target / ".agents"
    elif target_env == "cursor":
        platform_dir = target / ".cursor"
    elif target_env == "codex":
        platform_dir = target / ".codex"
    else:
        platform_dir = target / ".claude"

    platform_dir.mkdir(parents=True, exist_ok=True)
    _init_ownership(target)
    if target_env == "codex" and ensure_codex_agent_config(platform_dir / "config.toml"):
        print("   ✓ .codex/config.toml: límite de 4 subagentes concurrentes")

    selected = {"agents", "skills", "commands", "rules", "artifacts"}
    menu_mode = "all"
    tty = sys.stdin.isatty() and not update_mode  # update mode is non-interactive

    if tty:
        if (platform_dir / "agents").is_dir():
            print(f"ℹ️  Kuraka YA está montado en este proyecto ({platform_dir.name}) → esto es un re-mount (update).")
        else:
            print(f"🆕 Primer montaje de Kuraka en este proyecto ({platform_dir.name}).")
        hist = capture_py("kuraka-restore.py", str(target), "--check")
        for line in hist.splitlines():
            if "historia en central" in line:
                print(f"   📦 El vault guarda historia de este proyecto: {line.split('central:',1)[1].strip()}")
                print("      → al terminar el montaje se te preguntará si restaurarla para continuar el trabajo.")
                break
        print("")
        print("¿Qué querés montar?")
        print("   [Enter] todo   ·   c) elegir categorías   ·   s) solo ver estado (sin montar)")
        try:
            choice = input("   > ").strip()
        except EOFError:
            choice = ""
        if choice.lower() == "c":
            print("   Categorías: agents  skills  commands  rules  artifacts")
            try:
                sel = input("   Ingresá las que querés (separadas por espacio) [todo]: ").strip()
            except EOFError:
                sel = ""
            if sel:
                selected = set(sel.split())
            print("")
        elif choice.lower() == "s":
            menu_mode = "status"

    # Claude account plan -> model column (MODEL-ROUTING.yaml claude_plans).
    if target_env == "claude":
        if plan_arg and not kc.normalize_claude_plan(plan_arg):
            print(f"❌ ERROR: --plan desconocido '{plan_arg}' (usa max | pro | team | max-plus)", file=sys.stderr)
            return 1
        prev_plan = kc.manifest_claude_plan(target)
        plan = (kc.normalize_claude_plan(plan_arg)
                or kc.normalize_claude_plan(os.environ.get("KURAKA_CLAUDE_PLAN")))
        if not plan and tty and menu_mode != "status":
            default = prev_plan or kc.DEFAULT_CLAUDE_PLAN
            print("")
            print("¿Qué cuenta de Claude usa este equipo? (define el modelo de cada agente)")
            print("   1) max   — Claude Max: Fable en los gates, Opus en juicio/arquitectura")
            print("   2) pro   — Claude Pro ($20): Sonnet como techo, Haiku en lo mecánico")
            print("   3) team  — Claude Team (asiento estándar): igual que pro")
            print("   4) max-plus — Claude Max con margen: Opus escribe el código, Sonnet lo mecánico")
            try:
                ans = input(f"   [Enter = {default}] > ").strip().lower()
            except EOFError:
                ans = ""
            plan = kc.normalize_claude_plan({"1": "max", "2": "pro", "3": "team", "4": "max-plus"}.get(ans, ans))
            if ans and not plan:
                print(f"   ⚠ opción '{ans}' no reconocida → {default}")
            plan = plan or default
        plan = kc.set_claude_plan(plan or prev_plan)
        # Fable: chosen apart from the plan, because it is the expensive one (a user found out it was configured
        # when the tokens ran out). Only asked when the plan's column uses it.
        kc.set_claude_fable(None)
        if "fable" in kc.claude_plan_models(VAULT).values():
            prev_fable = kc.manifest_claude_fable(target)
            fable = fable_arg if fable_arg is not None else kc.parse_fable(os.environ.get("KURAKA_FABLE"))
            if fable is None and tty and menu_mode != "status":
                default = prev_fable if prev_fable is not None else False
                print("¿Usar Fable en las revisiones de juicio (código, seguridad, arquitectura, auditoría)?")
                print("   Fable es el modelo más capaz y el más caro: el doble que Opus por token.")
                print("   Sin Fable, esas revisiones corren en Opus.")
                try:
                    ans = input(f"   [s/n, Enter = {'s' if default else 'n'}] > ").strip().lower()
                except EOFError:
                    ans = ""
                fable = kc.parse_fable(ans) if ans else default
                if fable is None:
                    print(f"   ⚠ respuesta '{ans}' no reconocida → {'con' if default else 'sin'} Fable")
                    fable = default
            if fable is None:
                fable = prev_fable if prev_fable is not None else False
            kc.set_claude_fable(fable)
            if prev_fable is not None and prev_fable != fable:
                print(f"   Fable: {'activado' if fable else 'desactivado'} (antes: {'sí' if prev_fable else 'no'})")
        models = kc.claude_plan_models(VAULT)
        changed = f"  (antes: {prev_plan})" if prev_plan and prev_plan != plan else ""
        print(f"   plan Claude: {plan} → frontier={models.get('frontier')} heavy={models.get('heavy')} "
              f"balanced={models.get('balanced')} fast={models.get('fast')}{changed}")
        print("")

    if tty:
        run_py("kuraka-init.py", "--recommend-only", "--target", str(target))

    if menu_mode == "status":
        print("ℹ️  Modo 'solo estado' — no se montó nada.")
        return 0

    def want(cat: str) -> bool:
        return cat in selected

    # pre-flight: snapshot local overrides BEFORE the copy overwrites them.
    # --target is REQUIRED here: without it the backup autodetects the platform
    # and, in a project mounted for several platforms, snapshots the wrong one
    # (a .claude mount of a project that also has .agents/ used to snapshot the
    # Antigravity render and clobber the Claude override store).
    if target_env != "codex" and (platform_dir / "agents").is_dir():
        if run_py("kuraka-backup.py", str(target), "--overrides-only",
                  "--target", target_env, quiet=True) == 0:
            print("   ✓ overrides locales respaldados al store central (pre-mount)")
            print("")

    # --- sync personal categories ---
    synced_agents = False
    for category in ("agents", "skills", "commands", "hooks"):
        wcat = "agents" if category == "hooks" else category
        if not want(wcat):
            continue
        if category == "hooks" and target_env != "claude":
            # Hooks are CLAUDE-ONLY harness enforcement. Other platforms keep
            # the full manual discipline prose via _expand_discipline instead.
            continue
        src = VAULT / category
        dst = platform_dir / category
        if src.is_dir():
            if target_env == "codex" and category == "commands":
                # kuraka-export.py compiles command entrypoints to project-local
                # Codex skills. Current Codex does not discover .codex/commands
                # or .codex/prompts as custom slash commands.
                print("   → commands/  (se compilarán como skills Codex)")
                continue
            dst.mkdir(parents=True, exist_ok=True)
            if target_env == "codex" and category == "agents":
                before = count_codex_agents(dst)
            elif target_env == "codex" and category == "skills":
                before = count_codex_skills(dst)
            else:
                before = count_top(dst)
            if category == "skills" and target_env == "claude":
                sync_claude_skills(src, dst)
            elif category == "skills" and target_env == "antigravity":
                sync_antigravity_skills(src, dst)
            elif category == "skills" and target_env == "codex":
                sync_codex_skills(src, dst)
            elif category == "agents" and target_env == "codex":
                sync_codex_agents(src, dst, VAULT)
            else:
                excluded = ("*.append.md",)
                if category == "skills":
                    unmounted = [n for n in kc.SKILL_PLATFORMS
                                 if not kc.skill_mounted_on(n, target_env)]
                    excluded += tuple(unmounted) + tuple(f"{n}.md" for n in unmounted)
                sync_tree(src, dst, exclude=excluded, target_env=target_env)
            if target_env == "codex" and category == "agents":
                after = count_codex_agents(dst)
            elif target_env == "codex" and category == "skills":
                after = count_codex_skills(dst)
            else:
                after = count_top(dst)
            delta = after - before
            if delta > 0:
                print(f"   + {category}/  ({delta} new, {after} total)")
                if category == "agents":
                    synced_agents = True
            else:
                print(f"   ✓ {category}/  (up to date, {after} total)")

    # Claude hook wiring: merge the vault's hook config into settings.json
    if target_env == "claude" and want("agents"):
        merged = merge_claude_hook_settings(platform_dir)
        hook_file = _OWN.get("hook_file", "settings.json")
        if merged is True:
            print(f"   ✓ hooks/  cableados en .claude/{hook_file}")
        if _OWN.get("hook_file_inplace"):
            print("   ℹ .claude/settings.json está versionado y ya trae los hooks kuraka commiteados:"
                  " se actualizan ahí (commiteá el cambio)")
        if isinstance(merged, str):
            print(f"   ⚠ hooks NO cableados: {merged}")
        panel = wire_kuraka_panel(platform_dir, panel_arg)
        if panel is True:
            print("   ✓ panel Kuraka " + ("declarado en .claude/settings.local.json: se carga solo en cualquier cuenta "
                                        "de Claude (/kuraka-panel; --sin-panel lo quita)" if _OWN.get("panel")
                                        else "quitado de .claude/settings.local.json (--panel lo vuelve a poner)"))
        elif isinstance(panel, str):
            print(f"   ⚠ panel no declarado: {panel}")
        try:
            panel_on = json.loads((platform_dir / "settings.local.json").read_text(encoding="utf-8")) \
                .get("enabledPlugins", {}).get(PANEL_PLUGIN) is True
        except Exception:
            panel_on = False
        if panel_on:
            for line in refresh_panel_caches():
                print(f"   {line} (reiniciá Claude Code para cargarlo)")

    # Claude managed CLAUDE.md block: always-on evidence rule via @import
    if target_env == "claude" and want("rules"):
        if ensure_claude_md_block(target):
            print(f"   ✓ {_OWN.get('claude_md', 'CLAUDE.md')} — bloque gestionado kuraka (regla 19 siempre activa)")

    # contexts sub-directory
    if want("agents") and (VAULT / "agents" / "contexts").is_dir():
        sync_tree(VAULT / "agents" / "contexts", platform_dir / "agents" / "contexts", target_env=target_env)
        print("   ✓ agents/contexts/")

    # personal rules (meta-rules of the agent system)
    if want("rules"):
        for rule in sorted(kc.FRAMEWORK_RULES):
            src = VAULT / "rules" / rule
            if src.is_file():
                copy_file(src, platform_dir / "rules" / rule, target_env=target_env)
                print(f"   ✓ rules/{rule}")

    # framework-level artifacts outside platform_dir
    artifacts = VAULT / "kuraka-artifacts"
    if want("artifacts") and artifacts.is_dir():
        print("")
        print("[kuraka-mount] restoring Kuraka artifacts...")
        # docs/process templates are SEEDS: only copied when the project doesn't
        # have the file yet. A project's accumulated lessons-learned / dashboard
        # is implementation HISTORY and must never be clobbered by a re-mount.
        # (Skipped entirely in --update mode.)
        ll = artifacts / "docs" / "process" / "lessons-learned.md"
        ll_dst = target / "docs" / "process" / "lessons-learned.md"
        if ll.is_file() and not update_mode and not ll_dst.exists():
            copy_file(ll, ll_dst)
            print("   ✓ docs/process/lessons-learned.md (sembrado — no existía)")
        dash = artifacts / "docs" / "process" / "agent-telemetry" / "DASHBOARD.md"
        dash_dst = target / "docs" / "process" / "agent-telemetry" / "DASHBOARD.md"
        if dash.is_file() and not update_mode and not dash_dst.exists():
            copy_file(dash, dash_dst)
            print("   ✓ docs/process/agent-telemetry/DASHBOARD.md (sembrado — no existía)")
        if (artifacts / "tests" / "kuraka").is_dir():
            sync_tree(artifacts / "tests" / "kuraka", target / "tests" / "kuraka",
                      exclude=(".pytest_cache", "__pycache__"))
            print("   ✓ tests/kuraka/")
        if (artifacts / "stack-profiles").is_dir():
            sync_tree(artifacts / "stack-profiles", platform_dir / "stack-profiles", target_env=target_env)
            if target_env == "antigravity":
                sync_tree(artifacts / "stack-profiles", target / ".claude" / "stack-profiles")
            print("   ✓ stack-profiles/")
        if (artifacts / "templates").is_dir():
            sync_tree(artifacts / "templates", platform_dir / "templates", target_env=target_env)
            if target_env == "antigravity":
                sync_tree(artifacts / "templates", target / ".claude" / "templates")
            print("   ✓ templates/")

    # Export AGENTS.md + slash commands / workflows for target platform
    if target_env in ("antigravity", "cursor", "codex"):
        run_py("kuraka-export.py", str(target), "--target", target_env)

    # record mount manifest
    try:
        import kuraka_common as _kc
        mounted_cats = tuple(c for c in _kc.OVERRIDE_CATEGORIES if want(c))
        if mounted_cats:
            n = _kc.write_mount_manifest(target, VAULT, mounted_cats, platform=platform_dir.name)
            print(f"   ✓ mount manifest ({n} vault baselines → {platform_dir.name}/{_kc.MOUNT_MANIFEST_NAME})")
    except ImportError:
        print("   ⚠ kuraka_common.py not found — mount manifest skipped")

    # re-apply project-specific overrides
    if target_env != "codex":
        run_py("kuraka-restore.py", str(target), "--overrides-only", "--target", target_env)

    # --- ensure .gitignore excludes personal content ---
    gitignore = target / ".gitignore"
    if target_env == "antigravity":
        patterns = [
            "# Kuraka framework files (versioned externally; not source of this repo)",
            ".agents/agents/",
            ".agents/skills/",
            ".agents/commands/",
            ".agents/rules/16-agent-backup.md",
            ".agents/rules/17-kuraka-token-optimizations.md",
            ".agents/rules/18-duplication-aware-refactor.md",
            ".agents/rules/19-evidence.md",
            ".agents/rules/20-esquema-real-en-tests.md",
            ".agents/rules/21-gates-vivos.md",
            ".agents/rules/22-el-error-viaja-entero.md",
            ".agents/rules/23-mutaciones-con-registro.md",
            ".agents/.kuraka-mount-manifest.json",
            ".agent/workflows/",
            "# Per-cycle telemetry JSONs (noise; the consolidated DASHBOARD.md is tracked)",
            "docs/process/agent-telemetry/*.json",
            "# Tool scratch dirs (never track)",
            ".playwright-mcp/",
            ".pytest_cache/",
        ]
    elif target_env == "codex":
        patterns = [
            "# Kuraka framework files (versioned externally; not source of this repo)",
            ".codex/agents/",
            ".codex/skills/",
            ".codex/commands/",
            ".codex/prompts/",
            ".codex/rules/16-agent-backup.md",
            ".codex/rules/17-kuraka-token-optimizations.md",
            ".codex/rules/18-duplication-aware-refactor.md",
            ".codex/rules/19-evidence.md",
            ".codex/rules/20-esquema-real-en-tests.md",
            ".codex/rules/21-gates-vivos.md",
            ".codex/rules/22-el-error-viaja-entero.md",
            ".codex/rules/23-mutaciones-con-registro.md",
            ".codex/.kuraka-mount-manifest.json",
            "# Ultra Ahorro per-cycle scope/baseline state (ephemeral, per session)",
            ".codex/ultra-ahorro/",
            "# Per-cycle telemetry JSONs (noise; the consolidated DASHBOARD.md is tracked)",
            "docs/process/agent-telemetry/*.json",
            "# Tool scratch dirs (never track)",
            ".playwright-mcp/",
            ".pytest_cache/",
        ]
    else:
        patterns = [
            "# Kuraka framework files (versioned externally; not source of this repo)",
            ".claude/agents/",
            ".claude/skills/",
            ".claude/commands/",
            ".claude/hooks/",
            ".claude/rules/16-agent-backup.md",
            ".claude/rules/17-kuraka-token-optimizations.md",
            ".claude/rules/18-duplication-aware-refactor.md",
            ".claude/rules/19-evidence.md",
            ".claude/rules/20-esquema-real-en-tests.md",
            ".claude/rules/21-gates-vivos.md",
            ".claude/rules/22-el-error-viaja-entero.md",
            ".claude/rules/23-mutaciones-con-registro.md",
            ".claude/.kuraka-mount-manifest.json",
            "# Ultra Ahorro per-cycle scope/baseline state (ephemeral, per session)",
            ".claude/ultra-ahorro/",
            "# Directo per-cycle declaration + session binding (ephemeral)",
            ".claude/directo/",
            "# Per-cycle telemetry JSONs (noise; the consolidated DASHBOARD.md is tracked)",
            "docs/process/agent-telemetry/*.json",
            "# Tool scratch dirs (never track)",
            ".playwright-mcp/",
            ".pytest_cache/",
        ]

    extra = [".claude/.kuraka-state-backup.stamp"] if target_env == "claude" else []
    if _OWN.get("hook_file") == "settings.local.json" or (target_env == "claude" and (platform_dir / "settings.local.json").is_file()):
        extra.append(".claude/settings.local.json")      # personal: hooks moved here, the panel's marketplace
    if _OWN.get("claude_md") == "CLAUDE.local.md":
        extra.append("CLAUDE.local.md")
    print("")
    print(write_local_excludes(target, gitignore, patterns + extra))

    if _OWN["skipped"]:
        xs = _OWN["skipped"]
        print("")
        print(f"   ↷ propio del proyecto (versionado) — no se toca: {len(xs)} ruta(s)")
        for x in xs[:12]:
            print(f"      · {x}")
        if len(xs) > 12:
            print(f"      … y {len(xs) - 12} más")
        print("     (Kuraka convive: lo que el proyecto versiona manda; el vault no lo pisa ni lo")
        print("      respalda como override. Para adoptar la versión del vault, quitalo del git del proyecto.)")

    print("")
    if update_mode:
        print(f"✅ Framework Kuraka ACTUALIZADO en {target}/{platform_dir.name}/ — historial intacto.")
        print("   → Reiniciá Claude Code en el proyecto (/exit + sesión nueva) para")
        print("     re-registrar agentes, skills y hooks.")
        print("")
        return 0
    print(f"✅ Kuraka montado en {target}/{platform_dir.name}/")
    print("")

    # auto-register in the vault registry
    if run_py("kuraka-init.py", "--target", str(target), "--register-only", "--yes", quiet=True) == 0:
        print("   ✓ registrado en el registro del vault (projects/)")
        print("")

    # offer to restore Kuraka history
    if (VAULT / "kuraka-restore.py").exists():
        restore_layer_args = (("--layer-root", ".codex/project", "--skip-overrides")
                              if target_env == "codex" else ())
        if tty:
            run_py("kuraka-restore.py", str(target), *restore_layer_args)
        else:
            run_py("kuraka-restore.py", str(target), "--check")
            print("   ℹ️  Para restaurar la historia (si la hay):")
            layer_hint = (' --layer-root .codex/project --skip-overrides'
                          if target_env == "codex" else '')
            print(f'      python3 "{VAULT / "kuraka-restore.py"}" "{target}"{layer_hint}   # pregunta antes de pegar')
        print("")

    # auto-seed from a pre-populated migration-example layer
    seed_src = artifacts / "migration-examples" / f"{target.name}-project-layer"
    if seed_src.is_dir():
        seeded = False
        if not (target / "kuraka.config.yaml").exists() and (seed_src / "kuraka.config.yaml").is_file():
            copy_file(seed_src / "kuraka.config.yaml", target / "kuraka.config.yaml")
            print(f"   ✓ kuraka.config.yaml sembrado (migration-examples/{target.name}-project-layer → raíz)")
            seeded = True

        proj_dst = platform_dir / "project"
        if not proj_dst.is_dir():
            sync_tree(seed_src, proj_dst, exclude=("kuraka.config.yaml", "README.md"))
            if target_env == "antigravity":
                sync_tree(seed_src, target / ".claude" / "project", exclude=("kuraka.config.yaml", "README.md"))
            print(f"   ✓ {platform_dir.name}/project/ sembrado (migration-examples/{target.name}-project-layer)")
            seeded = True
        if seeded:
            print("")

    # No config yet? Draft one AUTOMATICALLY (kuraka-init --config-only never
    # overwrites). Until 2026-08 the mount only PRINTED how to create it, so any
    # project adopted straight with mount-kuraka (the documented branch-switch
    # flow) ran without a config: the agents lost the canonical docs/process
    # mapping and scattered their output — guai-home-marketplace ended with its
    # retros split across docs/process/retros/ AND agent-retrospectives/, 36 of
    # them duplicated. The draft is a floor, not a substitute for `amauta`.
    layer_root = f"{platform_dir.name}/project"
    if not (target / "kuraka.config.yaml").exists() or not (target / layer_root).is_dir():
        if run_py("kuraka-init.py", "--target", str(target), "--adopt",
                  "--layer-root", layer_root, "--yes") == 0:
            print("")

    # adoption check
    has_config = (target / "kuraka.config.yaml").exists()
    has_project = (platform_dir / "project").is_dir() or (target / ".claude" / "project").is_dir()
    layer_src = seed_src
    if not has_config or not has_project:
        print("⚠️  ATENCIÓN — ADOPCIÓN INCOMPLETA")
        print("")
        if not has_config:
            print("   ❌ kuraka.config.yaml NO existe en el proyecto.")
        if not has_project:
            print(f"   ❌ {platform_dir.name}/project/ NO existe en el proyecto.")
        print("")
        print("   Los agentes refactorizados (v0.3+) leen kuraka.config.yaml para")
        print(f"   paths y comandos, y {platform_dir.name}/project/ para convenciones y lecciones.")
        print("   Sin esos dos artefactos, los agentes van a fallar o degradar a")
        print("   guidance genérico.")
        print("")
        print("   Para completar la adopción:")
        print("")
        print(f'     export KURAKA_VAULT="{VAULT}"')
        if layer_src.is_dir():
            print(f'     SRC="$KURAKA_VAULT/kuraka-artifacts/migration-examples/{target.name}-project-layer"')
            if not has_config:
                print('     cp "$SRC/kuraka.config.yaml" ./kuraka.config.yaml   # config pre-rellenado → RAÍZ del repo')
            if not has_project:
                print(f"     mkdir -p {platform_dir.name}/project")
                print(f'     cp -R "$SRC/." {platform_dir.name}/project/   # (excepto kuraka.config.yaml y README.md)')
        else:
            if not has_config:
                print('     cp "$KURAKA_VAULT/kuraka-artifacts/config-schema.yaml" ./kuraka.config.yaml')
                print("     # editá kuraka.config.yaml con los valores reales del proyecto")
            if not has_project:
                print(f"     mkdir -p {platform_dir.name}/project")
                print("     # creá los archivos del layer a medida (ver kuraka-artifacts/migration-examples/README.md)")
        print("")

    # command catalog + start guide
    if target_env == "antigravity":
        cmd_dir = target / ".agent" / "workflows"
    elif target_env == "cursor":
        cmd_dir = target / ".cursor" / "commands"
    elif target_env == "codex":
        cmd_dir = target / ".codex" / "skills"
    else:
        cmd_dir = target / ".claude" / "commands"

    run_py("kuraka-export.py", "--catalog", str(cmd_dir), "--env", target_env, str(target))

    print("📋 NOTAS DEL MONTAJE:")
    print("")
    print("  • Unstage cualquier fichero personal ya indexado en git:")
    if target_env == "codex":
        print("     git restore --staged .codex/agents/ .codex/skills/ 2>/dev/null || true")
        print("     git restore --staged .codex/rules/16-agent-backup.md .codex/rules/17-kuraka-token-optimizations.md 2>/dev/null || true")
    else:
        print(f"     git restore --staged {platform_dir.name}/agents/ {platform_dir.name}/skills/ {platform_dir.name}/commands/ 2>/dev/null || true")
        print(f"     git restore --staged {platform_dir.name}/rules/16-agent-backup.md {platform_dir.name}/rules/17-kuraka-token-optimizations.md 2>/dev/null || true")
    print("")
    if synced_agents:
        print(f"  • Agentes sincronizados en {platform_dir.name}/.")
    else:
        print("  • Agentes ya presentes y sincronizados.")
    print("")
    print("  • (Recomendado) Componentes que potencian Kuraka:")
    print(f"     {VAULT}/RECOMMENDED-COMPONENTS.md")
    print("     → RTK (ahorro 70-90% de tokens), ui-ux-pro-max, Playwright MCP...")
    print("")

    # Health check: a mount that exits 0 proves nothing about the RESULT — every
    # defect found auditing the store in 2026-08 was silent. Report only.
    print("  • Estado del proyecto (kuraka-doctor):")
    if run_py("kuraka-doctor.py", str(target)) not in (0, None):
        print("     → arreglo automático de lo seguro: "
              f'python3 "{VAULT / "kuraka-doctor.py"}" "{target}" --fix')
    print("")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
