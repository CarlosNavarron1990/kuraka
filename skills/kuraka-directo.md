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

`<REQ>` = `REQ-<YYYYMMDD>-<ticket-or-slug>`. The preflight is the FIRST action
of the cycle, before any question or edit — the write guard refuses code edits
until it exists.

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
heavy session: **stop** and ask the user to write `/clear` (or open another
terminal) and repeat it. Going on "as asked" is what the cut exists to prevent
— one cycle was resumed twice that way and grew from 692K to 814K per turn.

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
7. **What is explicitly out.**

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
- **One concern.** If the requirement is several things, propose the split now
  and do the first one. A PR over ~3,000 added lines averages two rounds of
  requested changes; the two worst of one repo were 10K and 18K.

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
re-run a suite to learn which test failed. If it prints a `✂` line, the session is heavy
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
they run in parallel. When §2's concurrency rule applied, tell the reviewer to
try to break the lock order with a second session: automated reviews approved
round after round a PR whose late blockers were all races.

Persist each report verbatim as
`${architecture.paths.docs_process_root}/reviews/<REQ>-<agent>.md` (reviewers
have no Write tool; a second pass is `<REQ>-<agent>-r2.md`). Wait for ALL the
reports before editing. Fix every BLOCKER / IMPORTANT / CRITICAL / HIGH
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

**A first pass with a BLOCKER or CRITICAL gets a second pass** by the same
reviewer, over the hunks that changed since — fixes nobody read are the
unreviewed code of the cycle. `kuraka-close` refuses to close without it
(`--sin-segunda-revision "motivo"` is the user's waiver, not yours). Two rounds
maximum, then the open findings go to the user.

## 5. The user validates

Present the outcome and walk the agreed scenarios with the user. Every
adjustment they ask for is recorded verbatim before code moves:

```bash
python3 "${KURAKA_VAULT}/kuraka-ajuste.py" add <project-root> --req <REQ> --tipo <bug|ux|cambio-alcance|falto-preguntar|falto-hacer|entorno> --debio "<1 preguntas | 2 implementación | 4 revisión>" --texto "<their words>"
```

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
