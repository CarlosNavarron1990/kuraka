# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

This is **not** an application codebase. It is the **Kuraka framework vault** — the
source-of-truth for a portable multi-agent system that mounts into any other project via
`mount-kuraka.sh`. The repo contains agent definitions, skill prompts, meta-rules,
two inspection/telemetry scripts, and a pytest-based structural eval harness.

"Kuraka" (Quechua *kuraq* = "el mayor") is the orchestrator skill (`skills/kuraka.md`)
that coordinates 23 subagents across an 8-phase dev lifecycle: 13 pipeline agents,
3 entry agents (`inti`/`arki`/`amauta`), and 7 on-demand agents outside the phase
map (see `skills/kuraka.md` §On-demand agents).

## Commands

```bash
# One-shot initializer (RECOMMENDED entry point). Runs inspect → draft config →
# project skeleton → mount → registry, in one command, from anywhere. The only manual
# step left is restarting Claude Code in the target. Interactive or flag-driven (the
# future control-plane web app wraps this). Never overwrites an existing config/layer.
python3 kuraka-init.py [target_dir]                  # or: --target ... --name ... --yes
python3 kuraka-init.py --target /path --name foo --yes --no-mount
python3 kuraka-init.py --target /path --register-only --yes   # only upsert the registry note

# Discover ALL Kuraka-mounted projects on disk and reconcile the registry (both ways:
# mounted-but-unregistered, and registered-but-not-mounted; it detects a mount on ANY
# platform, not just .claude/). mount-kuraka.sh now also auto-registers, so new mounts
# never drift. Read-only without --register. It ALSO flags a "store partido": one
# directory registered under two slugs — see kuraka-merge-project.py below.
python3 kuraka-discover.py [--register] [--roots ~/Desarrollos,~/work]

# NOTE — slug drift guard: `project_slug` reads kuraka.config.yaml `project.name`, so
# editing that name (or letting `amauta` write a different one) would start a SECOND
# store for the same directory. `kuraka_common.registered_slug_for_path` detects it:
# kuraka-backup and the registry upsert keep the REGISTERED slug and print the merge
# command instead of splitting the history (guai-home-marketplace, 62 ciclos, vs the
# `guaihome-marketplace` its config was given). `--name` still overrides explicitly.

# Fuse two central-store entries of the SAME project. The store is keyed by slug
# (kuraka.config.yaml project.name, else the folder name), so RENAMING a solution
# splits its history across two entries. Target wins on a content conflict; the old
# name is recorded as an `aliases:` entry + a "Historial de nombres" note; INDEX.md
# rows are re-pointed; the source entry is deleted last. Always --dry-run first.
python3 kuraka-merge-project.py <slug-viejo> <slug-actual> [--dry-run] [--yes]

# Mount the vault into a consumer project (copies agents/skills/rules/artifacts into
# .claude/ and updates .gitignore of the target). Always run in the target repo root.
# (kuraka-init.py calls this for you; use directly only for a re-mount.)
# The CANONICAL mount is kuraka-mount.py (pure Python, no rsync — runs on
# macOS/Linux/Windows). mount-kuraka.sh is now a thin bash wrapper that execs it,
# and kuraka-init.py::run_mount invokes it via sys.executable. On Windows the CLI
# is kuraka.cmd → kuraka.py (mirror of the bash `kuraka`); installer is install.ps1.
python3 kuraka-mount.py [target_dir]                  # cross-platform (Windows too)
# On a TTY it shows a banner + a small menu (which categories to mount / status-only)
# and a live MCP-component detection block; piped/agent runs mount everything silently.
# It also (a) snapshots any local agent tuning BEFORE the rsync, (b) re-applies
# project overrides AFTER it (see "Project-specific overrides" below), and (c) drafts
# the ADOPTION ARTIFACTS if they are missing — kuraka.config.yaml + the platform's
# project/ layer skeleton, via `kuraka-init.py --adopt` (never overwrites). Until
# 2026-08 the mount only PRINTED how to create them, so any project adopted straight
# with mount-kuraka ran with no config: the agents lost the canonical docs_process_root
# and scattered their output (guai: retros split across docs/process/retros/ AND
# agent-retrospectives/, 36 duplicated). The draft is a floor — refine it with `amauta`.
bash mount-kuraka.sh [target_dir]            # default target is $PWD

# Draft ONLY the adoption artifacts for an already-mounted project (what the mount
# now calls). Non-interactive, never overwrites, never mounts, never registers.
python3 kuraka-init.py --target /path --adopt [--layer-root .agents/project] --yes

# Health check of a project's Kuraka STATE (not its exit codes): config + slug
# agreement, layer, mount manifest/suite, local agent tuning in sync with the store,
# RETROs archived, telemetry attached, docs/process mirrored. Exit 0 healthy, 1 findings.
# --fix applies only the safe repairs (adopt/register/overrides/backup) and re-checks;
# a missing manifest deliberately requires `--update` (regenerating it from the current
# files would freeze a real project tuning as the baseline) and a slug mismatch is never
# auto-rewritten. Wired into the lifecycle: SessionStart hook, cycle preflight
# (skills/kuraka.md §Prerequisites), Phase 7 gate, and the tail of every mount.
python3 kuraka-doctor.py [project] [--fix]
python3 kuraka-doctor.py --all [--brief]     # every registered project

# Validate frontmatter + registration readiness of a mounted .claude/
bash validate-kuraka.sh [target_dir]         # exit 1 if any agent/skill FM is invalid

# Stack detector (used by the amauta brownfield agent and ad-hoc)
python3 kuraka-inspect.py [target_dir]       # JSON to stdout, summary to stderr

# Aggregated telemetry dashboard across cycles
python3 aggregate-telemetry.py [project_root]  # writes docs/process/agent-telemetry/DASHBOARD.md

# Back up a project's FULL Kuraka state into the vault's unified store. Snapshots
# layer/ (.claude/project), state/docs-process/ (REQ, stories, schemas, checkpoints),
# cycles/<REQ>/ (RETRO + telemetry + meta, branch-tagged) AND overrides/ (agent/skill/
# command files that diverge from the vault baseline — project-specific tuning). Run at
# Phase 7 (the final-auditor calls it). Idempotent. Feeds cross-project pattern-detection
# AND preserves Kuraka work outside the solution's git.
# Cierre de ciclo: desde 2026-09 SALE 1 si el RETRO recién archivado (o el último
# ciclo del store) no tiene su línea `## Confidence:` — el estado se respalda igual,
# lo que no cierra es el CICLO. Vive en el script y no en un hook a propósito: los
# hooks son Claude-only y en Antigravity/Cursor/Codex la prosa sola dejó proyectos
# enteros de ciclos sin veredicto. Telemetría ausente = warning, no bloqueo.
# Excepción deliberada: --allow-incomplete-retro
python3 kuraka-backup.py [project_root]                 # layer+state+cycles+overrides
python3 kuraka-backup.py [project_root] --overrides-only  # only re-snapshot overrides (mount pre-flight)
python3 kuraka-archive.py [project_root]                # cycles-only (backward-compat wrapper)

# Restore a project's Kuraka history from the vault on branch switch / re-mount.
# mount-kuraka.sh calls this and ASKS before pasting layer/state; overrides are ALWAYS
# re-applied (no prompt) so project agent tuning survives every mount.
python3 kuraka-restore.py [project_root]                 # central → project (layer + state + overrides)
python3 kuraka-restore.py [project_root] --overrides-only  # only re-apply overrides (always; used by mount)

# Phase 6.9 — the user's validation of the RUNNING cycle (0 tokens). Every adjustment
# the user asks for while testing is logged verbatim, classified (falto-preguntar /
# falto-hacer / bug / ux / cambio-alcance / entorno) with the phase/agent that should
# have caught it; the cycle closes only with `aceptar` (then Phase 7 runs at once).
# Ledger: <docs_process_root>/ajustes/AJUSTES-<REQ>.{jsonl,md}; archived with the cycle
# (meta.yaml aceptacion/ajustes_*) and read by /kuraka-harvest across projects.
python3 kuraka-ajuste.py add <root> --req REQ --tipo falto-preguntar --debio "1 po-analyst" --texto "..."
python3 kuraka-ajuste.py ronda|resolver|aceptar|cerrar|estado <root> --req REQ [...]

# Phase 0 — environment preflight (0 tokens), run before the first agent. Checks git
# state, that the config's gate commands are real and runnable, .env vs .env.example,
# dependencies, docker + compose ports, alembic heads, and (--tests) the test BASELINE.
# With --req it writes checkpoints/PREFLIGHT-<REQ>.json — the cycle's open marker
# (started_at, mode, size) that kuraka-close uses to window the HOOK-LOG. Exit 1 = blocker.
python3 kuraka-preflight.py <root> --req REQ --mode normal --size M --tests
python3 kuraka-preflight.py <root>                      # ad-hoc, writes nothing

# Close the cycle — ONE gate (Phase 7's last step): RETRO verdict, user acceptance,
# locked tests intact, telemetry reconciled against HOOK-LOG.jsonl (derived from it
# if the curated JSON was never written), then kuraka-backup. A cycle that will not
# be finished is closed too (`verdict: ABANDONED` + reason), never left open.
python3 kuraka-close.py <root> --req REQ [--sin-aceptacion "motivo"]
python3 kuraka-close.py <root> --req REQ --abandonar --motivo "..."
python3 kuraka-close.py <root> --list

# Spec-first tests (Phase 3.95): lock the acceptance tests written RED from the
# plan's oracles; verify fails on any locked test changed without a user unlock.
python3 kuraka-testlock.py lock <root> --req REQ <test files...>
python3 kuraka-testlock.py verify|status <root> --req REQ
python3 kuraka-testlock.py verify <root> --req REQ --all   # + the locks of every earlier cycle (what the gates run)
python3 kuraka-testlock.py unlock <root> --req REQ --file F --motivo "..." --aprobado-por user --cita "<user's words>"

# Directo / Ronda helpers (0 tokens; the skills call them by path)
python3 kuraka-oficio.py <root> [--req REQ] [--capas backend,frontend,tests,migraciones]   # what to read before implementing;
#   a lesson with `paths:`/`keywords:` in its frontmatter is listed only when the change activates it;
#   `modos: [delegado]` = a lesson about the delegated pipeline, never handed to Directo/Ronda
# Cross-project memory: FTS index over every project's lessons, retros and user adjustments
# (projects/.memoria.sqlite, rebuilt by itself), plus the usage record that says which lessons still earn their place.
python3 kuraka-memoria.py buscar "<texto>" [--proyecto S] [--otros-de S] [--tipo leccion|retro|ajuste]
python3 kuraka-memoria.py sirvio <root> --req REQ <LL-id>...     # the lessons that changed what the cycle did
python3 kuraka-memoria.py caducas <root> [--ciclos 8] [--archivar]   # not useful in N cycles -> lessons-learned/archivo/
python3 kuraka-memoria.py sugerir-rutas <root> [--aplicar]       # propose `paths:` from the code each lesson names
python3 kuraka-gates.py <root> --req REQ [--todo]                              # run + RECORD the config gates (GATES-<REQ>.json);
#   cheap gates first, the suites do not start while one is red; on green it says when the session
#   is heavy enough to cut (`/kuraka-directo --continuar REQ` in a new session: re-run the preflight
#   WITHOUT --tests, which adds the session — the write guard accepts every session listed there).
#   `workflow.gate_timeout` (seconds) is the per-gate limit for this and for the preflight baseline;
#   without it the limit is learned (1.5x the slowest gate this project has recorded).
#   Before the suites it names the lessons the DIFF activated that the cycle was never handed (exit 1
#   once; the oficio list is computed before any code exists). Each gate's whole output goes to a log
#   under $TMPDIR/kuraka-gates/ and the failing tests are printed. The record carries `code`, a hash of
#   the code's CONTENT: `kuraka-preflight --tests` takes a green full run over the same code as the
#   baseline instead of measuring it again (`--sin-reusar` forces the run).
#   `--pre-revision` (the run before the review) leaves a SLOW suite (>5 min in the project's own records)
#   for after the review's fixes: one full run per cycle. `workflow.smoke_cmd` = the project's fast test
#   gate, run before the suites. A session over 300K does not start a slow suite (`--sin-corte`), and
#   `kuraka-preflight --req` without --tests fails with `[continuar]` in the same heavy session (`--misma-sesion`).
#   A suite refused as busy (exit 75 / OCUPADO) is retried up to `workflow.busy_wait` s (600) and recorded `busy`,
#   never green. `--solo frontend.test_cmd` re-runs one gate and keeps the rest from the last record over the same
#   code. A suite's duration = median of its last 3 runs. kuraka-close refuses a non-green record (--sin-gates-verdes).
#   Every run records the cycle's size (`lineas_ciclo`, lines added since the preflight baseline) and prints `✂ alcance`
#   over `workflow.max_lineas_ciclo` (2000). kuraka-close, for Directo, also demands acceptance tests locked before the
#   code (--sin-pruebas-bloqueadas), the e2e-tester when screens changed (--sin-e2e) and an architect-reviewer pass on
#   the REQ for an L cycle or one with a migration (--sin-diseno) — the user's waivers, never the session's.
#   It also demands every review finding written and closed in the REQ's `## Observaciones de la revisión` table
#   (--sin-observaciones-resueltas), a report from each `workflow.revisores_extra` agent (--sin-revisor-extra) and gates
#   measured over the code being closed; meta.yaml gets observaciones / observaciones_resueltas / rondas_revision.
#   Work after a close is re-closed: the hook-derived telemetry is re-derived on every run.
#   The context cut is 60% of the session model's window (kuraka_common.model_window: 1M for the current models,
#   200K for Haiku 4.5 and older) unless `workflow.corte_contexto` pins it; relay sessions run on Opus
#   (`workflow.relevo_modelo`). Relay sessions launch NO subagents (denied: a -p
#   session that ends kills them); they mark `revision` and the interactive session runs the review — two rounds max.
# Relay: carry a Directo cycle across FRESH headless sessions (`claude -p "/kuraka-directo --continuar REQ --relevo"`)
# until it needs the user — nobody types /clear. Each session ends with `--marcar continuar|usuario|listo|cerrado`.
# Unattended permissions: edits accepted, Bash limited to the cycle's commands (+ workflow.relevo_permitir),
# push/commit/reset/AskUserQuestion denied; commands with shell variables are refused, so relay sessions write
# literal paths. Parts run in parallel (one git worktree + branch each) only with declared, disjoint `rutas`,
# no migration and committed code; otherwise in sequence. Exit 0 listo · 3 waits for the user · 1 stopped.
python3 kuraka-relevo.py <root> --req REQ | --partes REQ-a,REQ-b [--max-sesiones 8] [--modelo M]
# What the relay's allow/deny lists do not settle (an edit under .claude/, which Claude Code treats as sensitive;
# a command not listed) is not refused: the session's --permission-prompt-tool is kuraka-permisos.py (an MCP
# server) that writes .claude/directo/<REQ>.permisos/<id>.json and WAITS for <id>.respuesta.json (30 min, then
# refused). Answered from the Kuraka panel's buttons or:
python3 kuraka-relevo.py <root> --req REQ --permisos | --aprobar <id|ultimo|todos> [--siempre] | --rechazar <id> [--nota "..."]
# --siempre (or the panel's «Aprobar siempre») teaches the project: the rule goes to .claude/directo/permitir.json,
# which kuraka-relevo.permissions() merges and kuraka-permisos re-reads on every call.
python3 kuraka-prcheck.py <root> [--base B] [--prs] [--descripcion F] [--marcar-revision] [--estricto]
#   before a human review: size, mixed tickets, growth since review, process residue,
#   migration heads, collisions with open PRs

# Structural eval harness (runs from a consumer project that has mounted the artifacts)
cd <target-project> && python3 -m pytest tests/kuraka/ -v
# A single test:
python3 -m pytest tests/kuraka/test_structure.py::test_should_have_valid_frontmatter -v
```

There is no build system, linter, or package manager here. All scripts are POSIX shell
or standalone Python 3 (no dependencies).

### Suite versioning + harvest loop

The framework suite is versioned: `SUITE-VERSION` (single line, semver) +
`SUITE-CHANGELOG.md` (scheme + per-version results). Every mount stamps
`suite_version` into the consumer's `.claude/.kuraka-mount-manifest.json`, and
`archive_cycles` copies it into each archived cycle's `meta.yaml` — so retros can
be grouped per suite version to compare rework across versions. The same
`meta.yaml` carries the numbers to compare BY: `mode`, `size`, `invocaciones`,
`retrabajo`, `tokens_total` (`kuraka_common.cycle_metrics`, derived from the
cycle's telemetry on every backup — never hand-typed), plus `aceptacion` /
`ajustes_*` from Phase 6.9.

`/kuraka-harvest` (vault-only command, `commands/kuraka-harvest.md`, symlinked into
`.claude/commands/` so it's invocable here; in `EXPORT_SKIP`) is the improvement
loop: run it when opening the vault. It collects `projects/*/overrides/<platform>/`, classifies
each divergence (stale vault copy / project tuning / core candidate), detects
custom agents worth adopting, **proposes** integrations (user approves per item —
NEVER auto-apply agent changes), then applies + bumps the version + updates the
changelog. Version bumps happen ONLY through this flow.

`/kuraka-eval` (vault-only, `commands/kuraka-eval.md`, also symlinked) is the
complementary loop: it executes an agent definition in a SANDBOX against a real
registered project (target repo read-only, outputs to scratchpad), verifies the
agent's claims against the real code by spot-check, and collects the
"GAPS DE LA DEFINICIÓN" the agent itself reports — then proposes fixes (per-item
approval, changes recorded under "Sin publicar" in the changelog; the bump still
belongs to harvest). Harvest learns from what projects tuned; eval learns from
running the current definition and seeing where it creaks. First run (2026-08):
`amauta` vs kuraka-control → seed-project-conventions parity + config-schema fixes.

## Architecture — what lives where, and why

### The vault layout mirrors `.claude/` in consumer projects

| Here (vault)              | Mounted to (project)              | Role                                      |
|---------------------------|-----------------------------------|-------------------------------------------|
| `agents/*.md`             | `.claude/agents/`                 | Subagent definitions (16)                 |
| `agents/contexts/*.md`    | `.claude/agents/contexts/`        | Per-agent rule bundles and output schemas |
| `skills/*.md`             | `.claude/skills/<n>/SKILL.md` + flat `.claude/skills/<n>.md` (transition) | Skill prompts (phase-level). Claude Code only registers the DIR form; the flat copy keeps old path references working (retire one suite version after references migrate). Both byte-identical to the vault; `kuraka_common._skill_dir_canonical` maps SKILL.md to the flat baseline for overrides, and restores mirror SKILL.md → flat. Invocability lives in vault frontmatter (`disable-model-invocation`/`user-invocable`/`context: fork`, stripped for non-Claude): phase skills + kuraka core non-invocable (the `/kuraka` COMMAND is the entry point), utilities fork, only facilitate-discovery / diagnose-deploy / seed-project-conventions stay user-invocable. **Collision rule**: a registered skill SHADOWS the same-named slash command, so a skill whose name matches a `commands/*.md` (today only `kuraka`) is mounted ONLY as the flat copy and any stale `<n>/SKILL.md` is deleted — otherwise `/kuraka` resolved to the non-invocable skill ("this skill can only be invoked by Claude") instead of the command entrypoint. |
| `commands/*.md`           | `.claude/commands/` · `.cursor/commands/` · `.agent/workflows/` · `.codex/prompts/` | Slash-command prompts. Claude: copied verbatim. Non-Claude: rendered by `kuraka-export.py::export_commands` (arg-placeholder + role preamble adapted per tool). `EXPORT_SKIP` = clean-cases/lint/run-tests (sie_v2) + sync-from-vault (Claude-only). |
| `rules/16-*.md` … `23-*.md` (`kuraka_common.FRAMEWORK_RULES`) | `.claude/rules/` | Framework meta-rules (only these; until 2026-11 the mount copied only 16–19, so 20–23 never reached projects) |
| `kuraka-artifacts/docs/process/**`    | `docs/process/**`           | lessons-learned + telemetry dashboard template |
| `kuraka-artifacts/tests/kuraka/**`    | `tests/kuraka/**`           | Structural eval harness                   |

Consumer projects pull **from** this vault (read-only for the vault during `mount-kuraka`),
but their `.claude/` may be synced **back** to the vault by the hook in
`scripts/sync-obsidian.sh`. That script has an 80%-of-vault safety guard per category:
if the consumer's `.claude/` is incomplete (e.g. just after `git switch`), it aborts
that category's sync rather than wiping the vault.

### Project-specific overrides (agent/skill/command tuning)

Consumer projects often tune a framework agent to their needs (e.g. editing
`.claude/agents/backend-developer.md`). Those dirs are gitignored **and** overwritten
by the vault rsync on every mount, so the tuning would otherwise be lost. The override
subsystem preserves it, centrally, with zero change to how you tune (keep editing the
files directly):

- **Detect** (`kuraka_common.detect_overrides`): a `<platform>/{agents,skills,commands}/*.md`
  file is an override if it diverges from its vault baseline (or has no baseline =
  custom). `*.append.md` fragments are excluded. **The baseline is the file AS MOUNTED,
  not the vault file**: Claude mounts are byte-identical copies, every other platform
  gets a render (`kuraka_common.render_for_platform` — Claude-only frontmatter subtracted,
  discipline re-expanded, paths projected; plus `render_vault_content` for the Codex
  skill projection). `kuraka-mount.copy_file` and `write_mount_manifest` call the SAME
  function, so `.claude/.kuraka-mount-manifest.json` is a valid baseline on every
  platform. (It used to store the raw vault hash, so on Antigravity/Codex the whole
  mounted suite read as "project tuning" — petsuite 104 files, camisassis 153 — and the
  project froze on an old framework version. Fixed 2026-08-29.)
- **Staleness is NOT an override**: a file that differs from the current vault but
  matches its mount-time baseline was never touched — it is skipped so the next mount
  refreshes it. Legacy mounts without a manifest get a git-history fallback
  (`_matches_vault_history`, which renders each historical version for the platform):
  divergent-but-matching-a-committed-vault-version = stale, skipped. (Without this, a
  stale project pinned itself to an old framework forever: kuraka-control 2026-07 had
  27 June files snapshotted as "overrides".) Mount artifacts that are not copies —
  the Codex command-published-as-skill, the appended `kuraka-codex-entrypoint` block —
  are recognised and skipped too.
- **Snapshot** (`kuraka-backup.py`, also `--overrides-only`): copies divergent files to
  `projects/<slug>/overrides/<platform>/<cat>/<file>` + a `MANIFEST.md`. The store is
  **per platform** (`claude` / `antigravity` / `codex` / `cursor`) because a project can
  be mounted for several at once (PetSuite has `.claude/` AND `.agents/`); a flat store
  let the last snapshot win and let a restore paste one platform's render into another
  platform's mount. A legacy flat store migrates automatically on first touch. If nothing
  diverges the platform's subdir is **cleared**, so a reverted tuning disappears (no
  orphan re-applied later).
- **Re-apply** (`kuraka-restore.py --overrides-only`): overwrites the fresh vault copy
  with the stored overrides of THAT platform — the project override always wins.
  `mount-kuraka.sh` runs this on EVERY mount (TTY or not), and also snapshots pre-rsync
  so an un-backed-up tuning is captured before it's clobbered.
- **Platform resolution** (`kuraka_common.detect_platform`, used by backup and restore):
  `--platform` > `--target` > `$KURAKA_TARGET` > the platform dir with the most recent
  mount manifest > `.claude`. The mount always passes `--target`; never rely on
  autodetection in a multi-platform project.
- `backup.yaml` records `last_backup` (full snapshot, Phase 7) and `last_overrides`
  (the mount pre-flight) separately — a `--overrides-only` run does not fake a full backup.

Trade-off (intentional): an override is a whole-file copy, so that one agent stops
receiving framework updates while the override exists. Delete the override (revert the
file to the vault version, then backup) to opt back into framework updates.

### Wikilinks vs backticks — mostly historical

Historically the vault stored cross-references as Obsidian wikilinks (`[[po-analyst]]`)
and the runtime expects backticks (`` `po-analyst` ``). Today the vault content under
`agents/`, `skills/`, `rules/`, `commands/` is **already backticked** (only a couple of
stray `[[…]]` remain), and **`mount-kuraka.sh` does NOT convert — it is a straight rsync**.
This is what makes override detection a safe byte comparison (no formatting confound).
The reverse conversion still exists for the sync-back path:

- **Project → vault**: `scripts/sync-obsidian.sh` converts `` `name` `` → `[[name]]`
  via a `sed` expression built from the hardcoded `AGENTS=()` and `SKILLS=()` arrays
  near the top of that script.

**When you edit here**: prefer backticks (`` `po-analyst` ``) — that is what the runtime
reads and what the vault already uses. If you do add a wikilink in `agents/`,
`agents/contexts/`, `skills/`, or `rules/` for the graph view, note that mount will copy
it **verbatim** (no conversion), so it reaches the runtime as a literal `[[…]]`.
`commands/*.md` is copied verbatim too — never use wikilinks there; they would break grep
patterns in the executable prompts.

**When you rename or add an agent/skill**: update the `AGENTS=()` / `SKILLS=()` array
in `scripts/sync-obsidian.sh` or the reverse conversion breaks silently.

### Agent frontmatter contract

Every `agents/*.md` must have `name` + `description` + `model` (one of `fable | opus |
sonnet | haiku`), and the frontmatter `name` must equal the filename stem. Every
`skills/*.md` needs `name` + `description`. `validate-kuraka.sh` enforces this (its
`VALID_MODELS`); CI-style usage is to run it in the target project after mounting.

**Model routing is centralized in `MODEL-ROUTING.yaml` — do NOT hand-edit `model:` lines.**
That file is the single source of truth: it maps each agent to a capability **tier**
(`frontier`/`heavy`/`balanced`/`fast`) and each tier to a concrete model **per platform**
(Claude, Antigravity, Cursor, Codex…). `kuraka-apply-models.py` reads it and rewrites
every `agents/*.md` frontmatter `model:` for the Claude column:

```bash
python3 kuraka-apply-models.py           # apply the claude column to frontmatter
python3 kuraka-apply-models.py --check    # validate map↔files + report drift (exit 1 on drift)
```

Current tiers → Claude model (vault frontmatter = the **`max`** plan): **frontier →
`fable`** (the judgment GATES: po-analyst, architect-reviewer, code-reviewer,
security-reviewer, final-auditor), **heavy → `opus`** (architecture/brownfield/pentest/
security-audit agents), **balanced → `sonnet`** (backend/frontend/story/test/pr-writer),
**fast → `haiku`** (mechanical). To re-route an agent, change its tier in
`MODEL-ROUTING.yaml` and run the script — never edit the frontmatter directly (the next
`--check` would flag it as drift).

**Claude account plans (`claude_plans:` in MODEL-ROUTING).** The model column depends on
the user's subscription and is chosen PER MOUNT, not in the vault:
`kuraka-mount.py --plan max|pro|team|max-plus` (or `$KURAKA_CLAUDE_PLAN`, or the plan the project
was last mounted with, or the TTY question; default `max`). `max` = the frontmatter
above (byte-identical copy); `pro` ($20) and `team` (standard seat) = Sonnet ceiling +
Haiku for mechanical work; `max-plus` = Max one tier up for the builders (balanced → Opus,
fast → Sonnet) — instead of copying whole agents to change their `model:` line. **Fable is a separate per-project
choice** (`--fable` / `--sin-fable`, `$KURAKA_FABLE`, the project's last choice, the TTY question; default NO for a
new mount): off, every tier mapped to `fable` renders as `opus`. Recorded as `claude_fable` in the manifest
(a manifest from before the choice counts as Fable-on for the max plans) and honoured by `detect_overrides`
and `validar-pr`. Change it with `kuraka update --sin-fable` / `--fable`.

**The Kuraka panel mod (`mods/kuraka-panel`) is declared per project by the mount**: `.claude/settings.local.json`
gets `extraKnownMarketplaces.kuraka` (directory source `<vault>/mods`) + `enabledPlugins["kuraka-panel@kuraka"]`,
so it loads in any Claude account without an install. `--sin-panel` sets it to false and later mounts keep that. Claude Code runs the panel from a cached copy keyed by its version: **any change to the panel's
code bumps `mods/kuraka-panel/.claude-plugin/plugin.json` version and rewrites `content-hash.json`** (a vault test
enforces it), and the mount updates every account whose cache lacks that version (`refresh_panel_caches`). Non-max plans rewrite only the agent `model:` line, inside
`kuraka_common.render_for_platform` — the same function the mount manifest hashes — and
the plan is recorded in the manifest (`claude_plan`, `claude_plan_models`), so
`detect_overrides` compares against that plan's render and a pro mount never reads as
project overrides. `kuraka-apply-models.py --check` enforces `claude_plans.max ==
platforms.claude`.

Two things worth knowing (verified against code.claude.com/docs model-config):
1. **Tier names are Claude aliases, not pinned IDs** — `opus`/`sonnet`/`haiku`/`fable`
   auto-resolve to the *current* model in that tier, so a model version bump (Opus 5 →
   Opus 6) needs **zero** edits here. You only touch the map to move an agent between
   tiers or add a platform.
2. **Non-Claude platforms don't take a per-subagent model** — the export drops `model:`
   and the tool picks its own model. So the `antigravity`/`cursor`/`codex` columns in the
   map are recommendations, surfaced as a "Model tier" column + legend in the exported
   `AGENTS.md` role table (`kuraka-export.py`), telling the user which roles need their
   strongest model.

**Harness capabilities are centralized in `AGENT-HARNESS.yaml` — do NOT hand-edit
`tools:` / `disallowedTools:` / `maxTurns:` (/ future `skills:` / `memory:`) lines.**
Sibling of MODEL-ROUTING, same governance: change the map, then run
`python3 kuraka-apply-harness.py` (`--check` flags drift; `validate-kuraka.sh` runs
both `--check`s as vault self-checks). These keys are **Claude Code only**: the vault
frontmatter is the Claude-native superset, and non-Claude renders (Antigravity /
Cursor / Codex) subtract them at mount time via
`kuraka_common.strip_claude_frontmatter` (`CLAUDE_ONLY_FRONTMATTER_KEYS`). Claude
mounts stay byte-identical to the vault — required by the override subsystem's byte
comparison, so NEVER inject frontmatter at mount time for the claude target.
Vault-side regression tests for this contract live in `tests-vault/`
(`python3 -m pytest tests-vault/ -v`; not mounted into consumers).

**Ultra Ahorro (`skills/kuraka-ahorro.md`).** User-selected direct-execution
mode: zero subagents, no phases, no gates, no independent review. It is enforced
by the platform, not by prose, and the two platforms enforce it differently —
Claude with skill frontmatter (`model`/`effort`/`disallowed-tools: Task`, since
subagent spawns never reach `PreToolUse`) plus an `orchestrator_guard` exception
scoped to the files declared in `.claude/ultra-ahorro/<cycle>.json` and bound to
the hook payload's `session_id`; Codex with the helper bundled in
`skills/kuraka-ahorro/scripts/`, re-expanded from
`discipline/ultra-ahorro-evidence.md`. Which platform gets the skill (and which
gets its `scripts/` bundle) is declared in `kuraka_common.SKILL_PLATFORMS` /
`SKILL_ASSET_PLATFORMS` — the registry the mount and the manifest both read.
Cursor and Antigravity get neither mechanism, so they do not receive the mode.

**Directo (`skills/kuraka-directo.md`).** User-selected mode, Claude only
(`SKILL_PLATFORMS`): the main session asks its questions in one batch, agrees
the manual test scenarios, implements the whole change itself and hands the
diff to ONE `code-reviewer` run (security/migration reviewers by trigger);
6.9 and `kuraka-close` as usual. It sets no `model:` on purpose — the session's
model writes the code. `orchestrator_guard` allows main-session writes under the
code roots while `.claude/directo/<REQ>.json` declares an `active` cycle bound
to the payload's `session_id` (per session, not per file). It exists to be
compared against the delegated cycle on real tickets: the 2026-11-27 replay
experiment (3 closed cycles re-run from their baselines, blind judge) found
equal quality at equal model and 6–18× less cost, and that the model writing
the code moved quality more than the process did. `kuraka-close` stamps the
main session's real spend (`sesion_*` in `meta.yaml`, read from the session
transcript) for every mode, so the two can be compared on the same numbers.

**Ronda (`skills/kuraka-ronda.md`).** Directo's variant for answering a HUMAN
review of an open PR (same guard, same close; declaration `kind: ronda`). It
exists because of one measurement over 400 PRs of a consumer repo: in the two
PRs with most rounds, 60% of the observations were about code written during
the review. Its rules are the inverse of that: one table agreed once, minimal
fixes, no refactors, no new scope, and a review of the delta every time.

**Telemetry is read at SubagentStop, not at launch.** Claude Code launches
subagents in the background: the `PostToolUse` response is an `async_launched`
ack with NO usage. `telemetry_append.py` therefore writes a `launch` row there
and the cost in a `stop` row at `SubagentStop`, computed from
`agent_transcript_path` (fixtures in `tests-vault/fixtures/` are real captured
payloads — re-capture them if a Claude Code release changes the shape; reading
tokens at launch logged 869/869 null rows across 9 projects and was "fixed"
twice by guessing key names). `kuraka_common.hook_runs` collapses the rows.

**Hooks (`hooks/`, Claude-only) + discipline blocks (`discipline/`).** Seven
deterministic enforcement hooks (telemetry completeness, gate integrity T7,
orchestrator write guard, output validation, the RETRO file's verdict line
`retro_contract.py`, the SessionStart state health check `session_doctor.py`,
and `pr_gate.py`, the `validar-pr` pre-PR gate, inert unless a project adopts it
— see `hooks/README.md`) are mounted
into `.claude/hooks/` and wired into the consumer's `.claude/settings.json` by a
non-destructive merge (`merge_claude_hook_settings`), for the claude target ONLY.
Where a hook replaces manual discipline prose, the vault text keeps a slim
hook-note plus a `<!-- kuraka:discipline:<name> -->` marker; non-Claude renders
re-expand the marker to the full manual prose from `discipline/<name>.md`
(`_expand_discipline` in `kuraka-mount.py`) — no platform loses a rule when
Claude's prompts slim down.

### The orchestrator workflow

`skills/kuraka.md` is the main workflow. `kuraka-modes.md` and `kuraka-policies.md`
are companions — modes (Bootstrap/Brownfield/Normal/Lite/Retroactive/Reduced),
and cross-cutting policies (retry, timeout, token budgets, checkpointing, telemetry).
Per-phase skills live in `skills/<verb>-<object>.md` (`analyze-requirement`,
`implement-story`, etc.).

Token budgets in `aggregate-telemetry.py` (the `BUDGETS` dict) must stay in sync with
`kuraka-policies.md` and `rules/17-kuraka-token-optimizations.md`. These three places
are the only authoritative source of per-agent targets.

**Hard invariant** (enforced in `skills/kuraka.md` §Orchestrator constraint): the
orchestrator never writes to `backend/`, `frontend/`, `tests/`, or `migrations/` in a
consumer project before Phase 4 — all implementation must route through
`backend-developer` or `frontend-developer`. Editing `docs/`, `.claude/agents/`,
`.claude/skills/`, `.claude/rules/` is the only legitimate exception.

## Repo-specific gotchas

### `/docs/` and `/documentacion-backend/` are gitignored mirrors

Both top-level `/docs/` and `/documentacion-backend/` are **gitignored mirrors of
sie_v2 project docs**, not part of the framework. See `.gitignore` comments. Never
edit these assuming they ship with the framework — they don't. The framework's own
docs live inside `kuraka-artifacts/docs/` (note: `kuraka-artifacts/` is tracked).

### `rules/01-*.md` through `rules/15-*.md` are also gitignored

Those are sie_v2 team conventions that live in *that* project's git, not here. Only
`rules/16-agent-backup.md`, `17-kuraka-token-optimizations.md`,
`18-duplication-aware-refactor.md`, `19-evidence.md` and `20`–`23` (the list is
`kuraka_common.FRAMEWORK_RULES`, which the mount reads) are framework rules
tracked by this repo. If you
need to edit a rule in the 01–15 range, you are in the wrong repository.

### Committing vault edits BEFORE propagating them

`detect_overrides` recognises a project file as "stale, not tuned" by matching it
against the current vault or any **committed** vault version
(`_matches_vault_history`). Editing a vault file, mounting it out, and editing it
again without committing produces an intermediate version that matches nothing —
so every project that received it gets it snapshotted as a fake "project
override", and `restore_overrides` then re-applies it on every mount. That is how
13 projects ended up pinned to a stale `run-audit` in 2026-09. Commit vault edits
before running `--update` across projects; if it already happened, break the loop
per file: delete the store entry, delete the project copy, re-mount (the copy is
recreated from the vault), then re-snapshot.

### The `VAULT=` path is hardcoded in three places

`mount-kuraka.sh`, `scripts/sync-obsidian.sh`, and the `00-RESTAURAR-PROYECTO.md`
one-liner all hardcode `/Users/xmn/Documents/Agentes/AgentesTrabajos/kuraka`. If the
vault is ever relocated, update all three (plus the alias block in
`dotfiles/zshrc-alias.md`).

### Branch switch workflow in consumer projects

`01-CAMBIO-DE-RAMA.md` is the canonical procedure. Summary: after `git switch` in the
consumer project, run `mount-kuraka` and then `/exit` + new Claude Code session —
subagents are registered at session start only.

## Docs that matter

- `README.md` — user-facing overview
- `00-RESTAURAR-PROYECTO.md` — legacy one-liner restore (alternative to `mount-kuraka.sh`)
- `01-CAMBIO-DE-RAMA.md` — branch-switch playbook for consumer projects
- `dotfiles/zshrc-alias.md` — alias/function to install in `~/.zshrc`
- `kuraka-artifacts/tests/kuraka/README.md` — what the eval harness does **not** test
  (no LLM invocation, no perf, no dynamic behavior — only structure/contracts)
