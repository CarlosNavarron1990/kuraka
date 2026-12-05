---
name: kuraka-directo
description: "Directo con revisión — the main session asks first, implements the whole change itself with full context, and ONE independent reviewer checks the diff before the user validates. Use ONLY when the user selected the mode (`/kuraka-directo`, `/kuraka … --modo directo`) or `workflow.default_mode: directo`; never as a shortcut out of a delegated cycle."
argument-hint: "<requerimiento / ticket / alcance>"
---

# Directo con revisión

One executor with the whole context writes the change; one independent reviewer
reads the diff; the user validates against scenarios agreed BEFORE the code.
No story set, no test-plan document, no schema-freeze document, no developer
subagents, no final-auditor.

Why this shape (replay experiment, 2026-11-27, three closed cycles re-run from
their baselines and judged blind): at equal model the delegated pipeline and a
single executor produced equivalent results, the pipeline costing 6–18× more;
what moved quality was the model that WRITES the code, and what moved rework
was what nobody asked before starting. Small sample — this mode exists to be
compared against the delegated cycle on real tickets, not to replace it.

Entry: `/kuraka-directo <requerimiento>`, `/kuraka <requerimiento> --modo
directo`, or `workflow.default_mode: directo`. A mode the user selected is
never re-confirmed.

**Run it on the strongest model your plan has.** This skill sets no `model:`
on purpose: the session's model writes the code. If the session is on a lower
tier than the plan allows, say so once before §1 and let the user decide.

Do **not** preload `kuraka.md`, `kuraka-modes.md`, `kuraka-policies.md`, the
phase skills or `rules/17`: not paying for them on every turn is half the
point. Project instructions already in context (`CLAUDE.md`, the project's own
rules and conventions) keep applying.

## 0. Open the cycle

**One cycle per session, and the session starts here.** If this session already
did other work (a discovery, an architecture pass, another cycle), say so and
recommend a fresh one before going on: every turn of the cycle would re-read
that context (the preflight measures it and warns).

`<REQ>` = `REQ-<YYYYMMDD>-<ticket-or-slug>`. **The preflight is your FIRST tool
call — before reading a single file of code or docs, before any question or
edit.** Until it runs the cycle does not exist: the write guard refuses code
edits, the cycle's clock and spend are not measured from its start, and the
Kuraka panel shows the user nothing. Name the REQ from the request as given;
understanding the code is §1, after it. (One cycle read code for minutes
before opening it, and the user watched an empty panel.)

```bash
python3 "${KURAKA_VAULT}/kuraka-preflight.py" <project-root> --req <REQ> --mode directo --size <S|M|L> --tests
```

It records the session, the test baseline and the locks already broken. A
blocker (exit 1) is fixed or handed to the user before anything else.

Then declare the cycle so the write guard lets THIS session edit code — write
`.claude/directo/<REQ>.json`:

```json
{"schema_version": 1, "mode": "directo", "cycle_id": "<REQ>", "status": "active",
 "objective": "<one sentence: what the user will be able to do>"}
```

*(Claude Code: this file is the `orchestrator_guard` authorization. The first
write under a code root binds the cycle to this session; another session cannot
use it; any `status` other than `active` revokes it.)*

**Continuing a cycle in a new session** (`/kuraka-directo --continuar <REQ>`):
run `kuraka-preflight.py <project-root> --req <REQ>` (no `--tests`: it adds this
session to the cycle and keeps the measured baseline), read the REQ — its
`## Estado` section says which step is next — and go on from there. Do not
re-read the code you already wrote beyond what the next step needs.
If that preflight fails with `[continuar]`, the command was typed in the SAME
heavy session: do not go on here — launch the relay (§Relevo) in the
background. Going on "as asked" is what the cut exists to prevent — one cycle
was resumed twice that way and grew from 692K to 814K per turn.

A requirement the user PASTED is saved verbatim to
`${architecture.paths.docs_process_root}/sources/<REQ>-fuente.md` first, and
you work from that file, never from your summary of it.

## 1. Understand, then ask ONCE

Read the requirement and trace, in the real code, the flow you are extending:
entry points, the states it moves through, every channel that tells someone
something, the scheduled jobs, the external clients, the admin/config screen,
the project's test or staging module, and how the last similar change was
migrated and tested. Verify in the code every field and contract the
requirement assumes.

Then put **one batch of questions** to the user, before writing code. Build it
from this list — for each NEW or CHANGED state or outcome:

1. **Who is told what, on which channel?** Every actor (end user, operator,
   internal teams) × every channel the project has (app, WhatsApp/SMS, e-mail,
   voice, back-office timeline). A cell that reads "nothing" is a question.
2. **Where in the existing sequence does it happen?** Before or after each
   confirmation the normal flow already requires.
3. **Can the test/staging module reach it**, and do its side effects stay
   inside the test scope?
4. **Unhappy paths:** nobody eligible, the other party refuses, confirms
   incompletely, does nothing until the deadline, the case leaves by another
   path, the external system errors (rejected vs transient vs ambiguous reply).
5. **External contract:** which fields/behaviours are VERIFIED (a captured real
   response, a probe) and which are assumed. An assumed one is either probed
   now, with the user's permission, or listed as UNVERIFIED.
6. **Numbers:** every threshold, deadline and limit — fixed or configurable.
   **A NEW state** (a status, a phase of a flow): one row per existing action
   of each actor — cancel, choose, confirm incompletely, expire, retry — and
   whether the guard that admits states (`_X_STATUSES`, an `in (...)`, a
   `match`) accepts the new one. Grep those lists now; the reviewer greps them
   again (guai-azure 3583: "cannot cancel while POR_CONFIRMAR" and "confirmed
   without a date" surfaced only at the PR).
7. **Which data decides?** When the change applies to SOME cases (a kind of
   customer, of case, of product), name the exact field that tells them apart,
   which system fills it (this one, the ERP, another team's service) and an
   example value from real data — and read the sibling tickets and their PRs
   first: the rule often already lives in another system. Never infer the
   criterion from names or free text (guai-azure 3964: the criterion changed
   three times — damage type, the word «bricos», four ERP trades — because
   this was asked after the code, not in the first batch).
8. **What is explicitly out.**

Ask only what changes a contract, an acceptance check or a test; pick the
conservative default for the rest and list it as an assumption. Together with
the questions, propose the **manual test scenarios** (5–12 lines: the walks
the user will do to accept the change, each with its expected result).

Write ONE document,
`${architecture.paths.docs_process_root}/<REQ>.md` — source path, the user's
answers verbatim, assumptions, UNVERIFIED items, scope out, and the agreed
scenarios. Target ≤ 80 lines. Nothing else is written before the code.

Two things in that document are checked again before the review (§3):

- **Decisions already made.** Every business decision that ALREADY exists — in
  the ticket, its comments, earlier answers — is a row `decisión → dónde se
  cumple`, the second column empty for now. An answer that exists and is not
  followed is the costliest kind of observation (6 of 19 in one first review).
- **One concern.** If the requirement is several things, propose the split now:
  one cycle per part (`<REQ>a`, `<REQ>b`…), each with its own declaration,
  where you add `"rutas": [globs it will touch]` and `"migracion": true|false`.
  The relay runs them in parallel only when the routes do not overlap and none
  has a migration; otherwise one after another. A PR over ~3,000 added lines averages two rounds of
  requested changes; the two worst of one repo were 10K and 18K.
- **Size, estimated before a line exists.** Write `## Tamaño estimado: ~N
  líneas` (code + tests) in the REQ. Over 2,000 lines or over 6 scenarios,
  propose the split to the user NOW — the delegated cycle's analyst cut every
  requirement into stories; Directo had nobody doing it and C20/C20b reached
  4,700 lines, while C20c (860) was the cleanest cycle. `kuraka-gates` measures
  the real size on every run and prints `✂ alcance` past
  `workflow.max_lineas_ciclo` (2000): then close what is complete and propose
  the rest as `<REQ>b`.

**Size L, or a migration: the design is reviewed before the code.** Launch
`architect-reviewer` on the REQ document (no code exists yet): the data model,
the migration and its rollback, the lock order, tenant isolation,
testability. Persist its report as `reviews/<REQ>-architect-reviewer.md`, fix
the plan, and tell the user what changed. One run, minutes — not the
delegated cycle's chain of documents. `kuraka-close` refuses an L or migrating
cycle without it (`--sin-diseno "motivo"` is the user's waiver).

**Size M or L: hand §2–§4 to the relay** once the user has agreed the document
and the preflight is done. This session stays light for what needs the user
(decisions, launching the review, §5); the building, the gates and the
review's fixes run in fresh sessions that cut themselves only at the project's
cut (§Relevo). Size S: implement here.

## 2. Implement

First, the craft of the layers you are about to touch:

```bash
python3 "${KURAKA_VAULT}/kuraka-oficio.py" <project-root> --req <REQ> --capas <backend,frontend,tests,migraciones>
```

With `--req` it reads the REQ document, lists only the lessons whose scope the
change activates, and suggests what OTHER projects learned about the same
thing (`?` lines — read one only if its title is your case). For a risk you
are about to take that nothing listed covers (a locking migration, a new
external client, a scheduled job), ask the memory of every project first:
`python3 "${KURAKA_VAULT}/kuraka-memoria.py" buscar "<texto>"`.

Read what it lists — the developer rules, the project's additions for that
developer, the lessons that name it and the checks the reviewer will apply.
This is what the delegated cycle's developers load on every run and what the
project learned cycle after cycle; here it is read once. If the requirement
references a design (a Pencil frame, a Figma link, a design file), open it
before writing the screen — the design defines how it looks, the requirement
what it does.

**Acceptance tests first, then lock them.** Before any production code, write
one test per agreed scenario that can be automated — in its OWN file(s)
(`test_<feature>_acceptance.py`, `<Feature>.acceptance.test.tsx`), asserting
the business result the scenario states — run them, see them RED for the
right reason (the behaviour is missing, not an import error), make them pass
the project's lint AND formatter in check mode (a lock over an unsorted import
costs an unlock and a fix-run later — estimator-v2 S05/S06A), and lock them:

```bash
python3 "${KURAKA_VAULT}/kuraka-testlock.py" lock <project-root> --req <REQ> <acceptance test files>
```

From then on the oracle is fixed: the code bends to the test, never the
reverse (editing a locked file needs the user's unlock). The tests you add
while building go in other files. The delegated cycle did this with a
separate writer (phase 3.95); no Directo cycle did after C16, so the same
session wrote the code and the tests that judged it. `kuraka-close` refuses a
Directo cycle without the lock (`--sin-pruebas-bloqueadas "motivo"` — the
user's waiver, e.g. a change with no automatable scenario).

Then edit directly, tests alongside the code — with **Edit / Write**, not with
shell redirections or inline scripts: the write guard reads both, and a diff
made of 70 heredocs is 70 tool results nobody can skim.

**While building, run only the tests of what you touched** (the project's
focused runner: one file, one directory, `-k`). The full suites are the gates'
job, never run by hand: a fast suite runs before §4 and after the review's
fixes; a slow one (over 5 minutes) runs **once**, after the fixes. If the preflight's baseline took more than ~10
minutes, say so to the user now: each extra full run is that wait again (one
cycle spent 2 h 40 of 3 h 55 waiting on five runs of a 32-minute suite).

**At the end of each layer** (schema and models · services · endpoints ·
frontend) run the quick gates only — seconds, not the suites:
`python3 "${KURAKA_VAULT}/kuraka-gates.py" <project-root> --req <REQ> --solo lint_cmd,typecheck_cmd`.
It also names the lessons your diff has just activated (read them now, while
the layer is open) and prints `✂` once the session is heavy — a session that
first measured itself at the final gates was already at 690K.

Keep tool output out of the conversation: send long command output to a file
and read its tail; never `cat` a whole file you only need a function of. What
enters the context is re-read on every later turn.

- A test of an external contract uses the captured real response when one
  exists — never an invented payload shaped like your own assumption. Read the
  field the capture shows, not the one the docs name.
- **Concurrency is designed once.** If the change takes a lock, runs in a
  scheduled job, handles a webhook or retries: write in the REQ who claims the
  resource, the order locks are taken, and what happens when an external call
  fails while a lock is held — before coding — and test it with two real
  sessions or connections racing, not a mock that runs in sequence.
- **Nothing from the process goes in the code.** No comment, test name or
  docstring cites a REQ, a plan, a "freeze §", a line number of an internal
  document or a person. The oracle of a test is the business rule, stated.
- Each agreed scenario has at least one automated test, or a line in the REQ
  saying why it can only be walked by hand.
- Formatters and autofixers take the explicit paths of files you changed.
- Never edit a test locked by an earlier cycle (`TESTLOCK-*.json`) without the
  user's approval: `kuraka-testlock.py unlock … --aprobado-por user --cita "…"`.
- If the change turns out to need a decision the user has not made, stop and
  ask — do not build on a guess.

## 3. Gates

Run exactly what the project's CI runs, unpiped — the exit code is the verdict:
`test_cmd`, `lint_cmd`, `typecheck_cmd` for every workspace touched, the
project's `workflow.pre_review_cmd` if declared, migrations up → down → up when
the cycle has one, and

```bash
python3 "${KURAKA_VAULT}/kuraka-testlock.py" verify <project-root> --all
```

Then ONE self-review pass of the complete diff against every point of the REQ
and every scenario; fix what you find and re-run the affected gates.

**The gates are green before §4.** A script runs them and records what it
measured:

```bash
python3 "${KURAKA_VAULT}/kuraka-gates.py" <project-root> --req <REQ> --pre-revision
```

It runs every `lint_cmd` / `typecheck_cmd` of the config, `workflow.pre_review_cmd`,
`workflow.smoke_cmd` (the project's fast test gate: the registries a change to
shared data breaks far from where it was made — permission counts, migration
heads, seeds) and the `test_cmd` suites, and writes `checkpoints/GATES-<REQ>.json`.
Exit 0 is the only way into §4. When the project's suite is slow (over 5
minutes in its own records) this run does NOT start it: the review reads a tree
that passed the fast gates and the tests of what you touched — say so to the
reviewers — and the full suite runs ONCE, after their fixes (§4). A 50-minute
suite before the review and again after it is 50 minutes spent on a tree the
review was about to change. It runs the cheap gates first and does not start the test
suites while one of them is red — or while a lesson your diff activated is
unread (`📌`: read it, apply it, run the script again). On a red suite it prints
the failing tests and the path of the whole output: read THAT file; never
re-run a suite to learn which test failed. It also deletes the macOS
AppleDouble files (`._*`, only those with the AppleDouble header) an external
or exFAT disk leaves next to every file — never prefix your commands with a
`find … -delete` for them (guai-azure 3964: that prefix on every command was
most of the relay's permission asks). If it prints a `✂` line, the session is heavy
enough that the rest of the cycle is cheaper in a new one: write `## Estado` in
the REQ (what is done, what §4 must review, open decisions), tell the user, and
stop — they continue with `/kuraka-directo --continuar <REQ>`. With a size-S/M
cycle and no `✂`, go on. A reviewer that reports a failing test as a BLOCKER did
a gate's job at a reviewer's price; `kuraka-close` reads that file and flags a
cycle whose review ran without it, in red, or on a tree that changed since.

Before §4 also fill the second column of the REQ's decision table
(`decisión → archivo:línea`), and turn every "known limit" you would mention
into either a fix or an explicit `fuera: <ticket>` line the user has seen.

## 4. Independent review

Launch `code-reviewer` ONCE on the final diff (exact `subagent_type`, no
`model:` override), passing the REQ path, the diff range and the gate results.
Add `security-reviewer` only if the change touches auth/permissions, personal
data, money, crypto or an external provider, `migration-reviewer` only if
there is a migration, and `e2e-tester` if the change adds or changes screens
(it walks the agreed scenarios in the running app) — in the same message, so
they run in parallel. The `e2e-tester` is NOT optional when screens changed:
`kuraka-close` refuses the cycle without its report (`--sin-e2e "motivo"` is
the user's waiver). Five of eight Directo acceptances were "delegated" —
nobody but the author looked at the screens. When §2's concurrency rule applied, tell the reviewer to
try to break the lock order with a second session: automated reviews approved
round after round a PR whose late blockers were all races.

**The project's own reviewers go in this same batch.** Every agent listed in
`workflow.revisores_extra` (a pre-PR reviewer, a domain validator) runs here,
in parallel with the others — never after the close: guai-azure 3964 closed
with two reviewers and "0 rework", then ran its pre-PR reviewer and fixed 22
findings that no cycle number saw. `kuraka-close` refuses a cycle without
their report (`--sin-revisor-extra "motivo"` is the user's waiver).

Persist each report verbatim as
`${architecture.paths.docs_process_root}/reviews/<REQ>-<agent>.md` (reviewers
have no Write tool; a second pass is `<REQ>-<agent>-r2.md`). Wait for ALL the
reports before editing. Then write every finding — the architect's design
review included — as one row of `## Observaciones de la revisión` in the REQ:
`| revisor | # | severidad | observación | estado |`, estado `abierta` →
`resuelta (archivo:línea)` / `descartada (motivo)` / `al usuario`, updated as
you fix each one. The Kuraka panel reads that table and each reviewer's report
to show, per reviewer, its round, how many findings it left and how many are
resolved — without it the user sees "pidió cambios" and no progress. Fix every BLOCKER / IMPORTANT / CRITICAL / HIGH
yourself, run the tests of what you changed, re-run the reviewer's reproduction
for a CRITICAL/HIGH, and then run the FULL gates — the cycle's final
measurement, the one `kuraka-close` reads:

```bash
python3 "${KURAKA_VAULT}/kuraka-gates.py" <project-root> --req <REQ>
```

Launch it in the background when the suite is slow and, while it runs, hand the
user the scenarios of §5 so they validate in parallel. If it answers `⏸ … ✂`
instead of running the suite, the session is too heavy to wait an hour in:
write `## Estado`, stop, and let the new session launch it.

**Suites run only through `kuraka-gates.py`** — never a `make …test`, a wait
loop or a load check of your own. To repeat one suite, `--solo
frontend.test_cmd` (the others are kept from the last record over the same
code). A busy machine (exit 75, `OCUPADO`) is retried by the script itself for
up to `workflow.busy_wait` seconds; if it answers `⏳`, repeat that `--solo`,
never a workaround. **Never end your turn waiting on a background command that
has no time limit** — C20c built its own loop, read the load wrong, and the
cycle sat 86 minutes until the user asked what was missing. `kuraka-close`
refuses a record that is not green (`--sin-gates-verdes "motivo"` is the
user's waiver, not yours).

**A first pass with a BLOCKER or CRITICAL gets a second pass** by the same
reviewer, over the hunks that changed since — fixes nobody read are the
unreviewed code of the cycle. `kuraka-close` refuses to close without it
(`--sin-segunda-revision "motivo"` is the user's waiver, not yours). **Two
rounds maximum, then the open findings go to the user** in one
`AskUserQuestion`: fix without another review, another ticket, or a third
round — never a third round on your own (C21 ran three; `kuraka-relevo
--marcar revision` refuses it and `kuraka-close` flags it).

**A HIGH that reappears in the same file in round 2 is a design problem, not
a bug.** Do not patch it a third time: stop, tell the user, and propose
redesigning that component once (what the reviewers attacked, the standard
safe approach for it, its limits set before parsing) — or moving it to its own
ticket. C21's Excel reader got a new HIGH in every round: 1, 2, then 1 more.

**A reviewer that dies on the model's usage limit** (it stops within its first
minute with a limit error) is relaunched ONCE with `model: "opus"` — and the
REQ and the RETRO say so (`revisor en Opus por límite de Fable`). Never a
second relaunch, never a silent downgrade.

## Relevo — the cycle continues by itself

`kuraka-relevo.py` launches headless sessions (`claude -p "/kuraka-directo
--continuar <REQ> --relevo"`) one after another, each with a clean context,
until the cycle needs the user. Nobody types `/clear`.

**In the interactive session** — launch it with the Bash tool IN THE
BACKGROUND and wait for its notification (waiting costs nothing):

```bash
python3 "${KURAKA_VAULT}/kuraka-relevo.py" <project-root> --req <REQ>            # one cycle
python3 "${KURAKA_VAULT}/kuraka-relevo.py" <project-root> --partes <REQ>a,<REQ>b  # a split requirement
```

Tell the user it is running and that they can watch `## Estado` in the REQ. Do
not edit code while it runs. A relay session that needs something its lists do
not cover — an edit under `.claude/`, a command outside the allowed ones —
**waits for the user's approval** instead of failing: the Kuraka panel shows it
with Aprobar / Rechazar, and `kuraka-relevo.py <project-root> --req <REQ>
--permisos` lists it. When the user tells you to approve or reject, run
`--aprobar ultimo` (or `<id>`, or `todos`) / `--rechazar <id> --nota "<their
words>"` — only on their words, never on your own judgement. `--siempre` with
`--aprobar` (the panel's «Aprobar siempre») teaches the project's list so the
same command is not asked again — only when the user says "siempre". When it ends, read the REQ's `## Estado` and act on
the result:
- `listo` → apply what the relay left under `## Para aplicar al cerrar` (edits
  to `.claude/` it could not make; no question to the user); if the change has
  screens, launch `e2e-tester` HERE on the scenarios under `## Para recorrer con
  pantalla` (the relay cannot: see below) and persist its report; then §5.
- `revision` → run §4 HERE: launch the reviewers in one message, wait for ALL
  their reports, persist them (`reviews/<REQ>-<agent>.md`, `-r2.md` for the
  second round), write in `## Estado` which findings the fixes must cover, and
  launch the relay again for the fixes and the final gates.
- `usuario` → ask the pending questions (they are in the output and in the
  REQ) in ONE `AskUserQuestion`, write the answers verbatim in the REQ, and
  launch the relay again.
- anything else (`sin-relevo`, `atascado`, `tope`) → show the user the log
  path and the last state; do not finish the work here unless they ask.

With parts run in parallel, each part lives in its own worktree and branch
(printed at the end); merging them is the user's call.

**In a relay session** (`--relevo` in the arguments, `KURAKA_RELEVO=1`):
nobody is watching. Run the continuation preflight, read `## Estado`, and do
the next steps. Write the vault and project paths the prompt gives you
LITERALLY in every command: unattended permissions refuse any command with a
shell variable (`$VAR`, `${KURAKA_VAULT}`, `$(…)`), so the `${KURAKA_VAULT}` of
this document becomes that path. Never ask the user (the tool is denied); a decision that
belongs to them goes in the REQ under `## Pendiente del usuario` — each
question with its options and your recommendation — and you end with
`usuario`. A command the permissions denied is also `usuario`, naming the
command — with one exception: an action outside your allow list (an edit
under `.claude/`, which Claude Code treats as sensitive; a command not listed)
is ASKED to the user through the relay's permission tool and your call waits
for the answer. Approved, it runs; refused or unanswered (30 min), do not try
another way: write the exact change and its place under `## Para aplicar al
cerrar` in the REQ and keep going — it is not a blocker. Keep `## Estado` current before ending; it is the only thing the next
session knows. The LAST thing you do is mark what comes next:

```bash
python3 "${KURAKA_VAULT}/kuraka-relevo.py" <project-root> --req <REQ> --marcar <continuar|revision|usuario|listo> --motivo "<una línea>" [--pendiente "<pregunta>"]...
```

- `continuar` — the gates printed `✂`: the session is past its cut — 60% of
  its model's window (600K on the 1M models; `workflow.corte_contexto` pins
  it). A turn at 500K costs ~US$ 0.10 on Opus and a new session ~US$ 3–4 to
  re-orient: cutting early is the expensive choice. Cut ONLY at a stage boundary —
  a layer finished, the pre-review gates green, the review's fixes applied —
  never between a review and its fixes, and never "for a clean session" below
  the cut: every new session pays 70–170K to re-orient and loses the why of
  what the previous one decided (editorial C21: 7 sessions, cut at 175–250K).
- `revision` — the pre-review gates are green and the diff is ready for §4.
  The relay session does NOT launch the reviewers (below); it marks this and
  ends. Past two rounds the script turns it into `usuario` by itself.
- `usuario` — a decision, a denied command, or a blocker you cannot settle.
- `listo` — the review's fixes are in and the FINAL gates (full, not
  `--pre-revision`) are green: what is left is §5, which needs the user.

No commit, push or close happens in a relay session.

**No subagents in a relay session** — the relay's permissions deny them. A
headless session ends when its turn ends, and the subagents it launched in the
background die with it: editorial C21 launched three reviewers, ended nine
turns later, and the three reviews were lost and relaunched by hand. The
`e2e-tester` had a second reason (its subagents get no Bash there: C20b walked
0 of 5 scenarios). So: for §4 mark `revision`; for the screens, list the
scenarios under `## Para recorrer con pantalla` and say in the `listo` note
that the walk is pending. The interactive session runs both.

## 5. The user validates

**Only after §4 is finished**: every finding resolved in the REQ's table and the
full gates green over the fixed code. The user walks the tree that will ship;
an acceptance before the fixes walked a different program (`kuraka-close`
warns). If anything reaches the cycle after the close — a late reviewer, a
fix — it is still this cycle: add its rows to the table, re-run the gates and
run `kuraka-close` again; the archive and its numbers are rewritten.

Present the outcome and walk the agreed scenarios with the user. Every
adjustment they ask for is recorded verbatim before code moves:

```bash
python3 "${KURAKA_VAULT}/kuraka-ajuste.py" add <project-root> --req <REQ> --tipo <bug|ux|cambio-alcance|falto-preguntar|falto-hacer|entorno> --debio "<1 preguntas | 2 implementación | 4 revisión>" --texto "<their words>"
```

An adjustment of type `cambio-alcance` that adds deployment, network or
authentication surface (a Dockerfile, a compose service, a published port, a
login) is not closed by a boot test: it gets `security-reviewer` on that delta
(and the deployment check if the project has one) before the re-walk —
estimator-v2 S05 added a compose in validation that published an
unauthenticated API with the real key to the whole LAN, twice.

Resolve, re-walk the same scenario, `resolver`, and close with `aceptar`
(`--delegada "<their words>"` if they hand the validation back without trying
it; `cerrar --motivo` if they stop).

## 6. Close

Write `RETRO-<REQ>.md` under
`${architecture.paths.docs_process_root}/agent-retrospectives/`, ≤ 40 lines:
what changed, each gate with its exit code, what the reviewer found and what
was done, the adjustments of §5 and — for each `falto-*` — the question or
check that would have caught it (that line is the lesson; add it to the
project layer only if it is the second time it happens), what stays
UNVERIFIED, and `## Confidence: HIGH|MEDIUM|LOW` as the final line.

Say which lessons actually changed what you did — that record decides which
ones stay loaded: `python3 "${KURAKA_VAULT}/kuraka-memoria.py" sirvio
<project-root> --req <REQ> <LL-id> …` (none is a valid answer; do not credit a
lesson you merely read). A NEW lesson is written with `paths:` and/or
`keywords:` in its frontmatter — the code that should activate it — or with a
line saying why it applies everywhere.

Set `status` to `closed` in `.claude/directo/<REQ>.json`, then:

```bash
python3 "${KURAKA_VAULT}/kuraka-close.py" <project-root> --req <REQ>
```

It checks the verdict, the acceptance and the locks, derives the telemetry
from the hook log and the session transcript, and backs the cycle up.

**Before a PR is opened** for this work:

```bash
python3 "${KURAKA_VAULT}/kuraka-prcheck.py" <project-root> --prs --descripcion <archivo> --marcar-revision
```

It checks size and mixed tickets, collisions with the other open PRs, the
migration heads and process residue in the added lines and the description,
and stores the state sent to review. From that point the scope is frozen: what
the business asks next is another PR, and a reviewer's observations are
answered with `/kuraka-ronda`, not by reopening this cycle. No
commit, push or deployment is implied by this mode unless the project's
`workflow.commit_policy` says the orchestrator commits.

## Leaving the mode

One cycle per session; recommend a fresh session for the next requirement.
If the user wants staged gates and separate specialists after all, set
`status` to `aborted` with the reason, keep every edit, and say explicitly
that the delegated cycle (`/kuraka`) is the next step — an escalation the user
did not choose is a cost they did not agree to.
