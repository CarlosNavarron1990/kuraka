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

## 2. Implement

Edit directly, tests alongside the code. Follow the conventions the codebase
already uses.

- A test of an external contract uses the captured real response when one
  exists — never an invented payload shaped like your own assumption.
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

**Every gate is green before §4**, the full suites included — not only the
tests of what you wrote: a change to shared data (permissions, catalogues,
seeds) breaks tests elsewhere. Record what you ran in the declaration
(`.claude/directo/<REQ>.json`), each with its literal exit code:

```json
"gates": [{"cmd": "make backend-test", "exit": 0}, {"cmd": "make frontend-test", "exit": 0}]
```

A reviewer that reports a failing test as a BLOCKER did a gate's job at a
reviewer's price; `kuraka-close` flags a cycle whose review ran without them.

## 4. Independent review

Launch `code-reviewer` ONCE on the final diff (exact `subagent_type`, no
`model:` override), passing the REQ path, the diff range and the gate results.
Add `security-reviewer` only if the change touches auth/permissions, personal
data, money, crypto or an external provider, and `migration-reviewer` only if
there is a migration — in the same message, so they run in parallel.

Persist each report verbatim as
`${architecture.paths.docs_process_root}/reviews/<REQ>-<agent>.md` (reviewers
have no Write tool; a second pass is `<REQ>-<agent>-r2.md`). Fix every BLOCKER
/ IMPORTANT / CRITICAL / HIGH yourself, re-run the gates, and re-run the
reviewer's reproduction for a CRITICAL/HIGH.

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

Set `status` to `closed` in `.claude/directo/<REQ>.json`, then:

```bash
python3 "${KURAKA_VAULT}/kuraka-close.py" <project-root> --req <REQ>
```

It checks the verdict, the acceptance and the locks, derives the telemetry
from the hook log and the session transcript, and backs the cycle up. No
commit, push or deployment is implied by this mode unless the project's
`workflow.commit_policy` says the orchestrator commits.

## Leaving the mode

One cycle per session; recommend a fresh session for the next requirement.
If the user wants staged gates and separate specialists after all, set
`status` to `aborted` with the reason, keep every edit, and say explicitly
that the delegated cycle (`/kuraka`) is the next step — an escalation the user
did not choose is a cost they did not agree to.
