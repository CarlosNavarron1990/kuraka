---
name: kuraka-ronda
description: "Ronda de respuesta — answer a HUMAN review of an open PR: one minimal fix per observation, no new scope, no refactors, and an independent review of the delta before it is pushed. Use ONLY when the user selected it (`/kuraka-ronda`, `/kuraka … --modo ronda`); never to implement a new requirement."
argument-hint: "<PR # o texto de la revisión>"
---

# Ronda de respuesta a una revisión

A reviewer left observations on an open PR. This mode answers them and nothing
else.

Why it exists (400 PRs of one repo, 2026-11): in the two PRs with most rounds
(12 and 8), **60% of the observations were about code written DURING the
review** — fixes that created new problems, refactors forced in mid-review,
scope added with the PR open — and only 17% about the code the PR opened with.
An automated "approvable" stamp preceded almost every one of those rounds. More
care per fix and less code per round is what cuts rounds.

Like Directo, the main session does the work with the whole context, on the
strongest model the plan has. Do **not** preload `kuraka.md`, `kuraka-modes.md`,
`kuraka-policies.md` or `rules/17`.

## 0. Open the round

`<REQ>` = `REQ-<YYYYMMDD>-<ticket>-R<n>` (n = the round you are answering).

```bash
python3 "${KURAKA_VAULT}/kuraka-preflight.py" <project-root> --req <REQ> --mode ronda --size <S|M> --tests
```

Then declare it so the write guard lets this session edit code —
`.claude/directo/<REQ>.json`:

```json
{"schema_version": 1, "mode": "directo", "kind": "ronda", "cycle_id": "<REQ>", "status": "active",
 "objective": "Responder la ronda <n> de la PR #<num>"}
```

Read the review itself (`gh pr view <num> --json reviews,comments`, or the text
the user pasted) and save it verbatim to
`${architecture.paths.docs_process_root}/sources/<REQ>-revision.md`. Work from
that file. Read the reading list for the layers involved:
`python3 "${KURAKA_VAULT}/kuraka-oficio.py" <project-root> --req <REQ> --capas <…>`.

## 1. One table, agreed once

Split the review into its individual observations and write
`${architecture.paths.docs_process_root}/<REQ>.md` with ONE table:

| # | Observación (literal, corta) | Decisión | Cambio mínimo | Test que lo prueba |
|---|---|---|---|---|

`Decisión` is exactly one of:

- **arreglar** — the reviewer is right; state the smallest change that settles it.
- **contestar** — you disagree or it is already so; the answer cites file:line
  or an executed command, never an opinion.
- **otra PR** — it asks for something beyond this PR, or it is a pre-existing
  problem. Name the ticket/PR it goes to.
- **preguntar** — it depends on a business decision nobody has made. This is a
  question for the user, asked now, in the same batch as the rest.

Before showing the table, check every row against what the round ALREADY said:
an observation repeated from an earlier round is marked `repetida` and gets the
reason the earlier fix did not close it.

Show the table to the user and get one confirmation. Then it is frozen.

## 2. The rules of a fix

- **Minimal.** The diff of a fix touches what the observation names. If a fix
  needs a new module, a moved file or a changed signature elsewhere, stop: that
  is a design change — say so and let the user decide whether it belongs here.
- **No refactor to satisfy a checker.** If the project's mechanical checker
  objects to code this round did not write (a file already over the size limit,
  an old function over the line limit), note it for a cleanup PR. Moving code to
  pass a checker puts unreviewed lines in front of the reviewer (it produced
  half the observations of one round).
- **No new scope.** A request from the business that arrives while the PR is
  open is a new PR. Say it explicitly; do not fold it in.
- **Red first.** Each `arreglar` row gets a test that fails before the change
  and passes after — or the row says why it can only be shown by hand.
- **Known limits are not left behind.** Anything you would write as "límite
  conocido" or "fuera de esta PR" in the reply goes in the table as `otra PR`
  with its ticket, and the user sees it before the reply is sent — reviewers
  turned five such notes of one PR into blockers.
- **Concurrency is designed, not patched.** If the observation is a race, a
  lock, a retry or a timeout — or the fix adds one — write, in the REQ, who
  claims the resource, in what order locks are taken, and what happens when the
  external call fails while the lock is held, BEFORE editing. Then prove it
  with two real sessions or connections racing, not with a mock that runs in
  sequence. A lock held across an external HTTP call needs a stated reason.

## 3. Gates

```bash
python3 "${KURAKA_VAULT}/kuraka-gates.py" <project-root> --req <REQ>
python3 "${KURAKA_VAULT}/kuraka-testlock.py" verify <project-root> --all
```

Both exit 0 before §4. The gates script records what it measured; nothing you
type replaces it.

## 4. Review the delta — always

Launch `code-reviewer` on **the diff of this round only** (exact
`subagent_type`, no `model:` override), with the table and the instruction to
look for what the fixes BROKE: behaviour that worked before the round, the
paths that reach the changed lines, and — when §2's concurrency rule applied —
to try to break the lock order with a second session. Add `security-reviewer`
or `migration-reviewer` by the same triggers as Directo.

Persist the report as `reviews/<REQ>-<agent>.md`. Fix what it finds ON THE
LINES THIS ROUND CHANGED and re-run §3. A finding on code the human review
never mentioned is NOT fixed in the same breath: show it to the user by zone
(`file:line`, what would change) and they choose — fix now, or `otra PR`. One
such extra in guai-azure opened three more rounds and ~600K tokens; it is the
"code written during the review" this mode exists to avoid. A BLOCKER or CRITICAL gets a second pass over the changed hunks
(`<REQ>-<agent>-r2.md`); `kuraka-close` refuses to close without it.

## 5. Before pushing

```bash
python3 "${KURAKA_VAULT}/kuraka-prcheck.py" <project-root> --prs --descripcion <archivo de la respuesta>
```

It measures how much the PR grew since the review was requested, looks for
collisions with the other open PRs and for process residue in the added lines
and in your reply. A `✗` is fixed before the push; a growth warning is shown to
the user with the table, so the decision to keep the scope is theirs.

The reply to the reviewer is the table — observation, what was done, where
(file:line or commit), and the test — plus the `otra PR` rows with their
tickets. No narrative, no claims of approval by a tool, no process references.

## 6. Close

The user confirms the reply (and pushes, or tells you to, per
`workflow.commit_policy`). Record it and close:

```bash
python3 "${KURAKA_VAULT}/kuraka-ajuste.py" aceptar <project-root> --req <REQ> --nota "<their words>"
python3 "${KURAKA_VAULT}/kuraka-close.py" <project-root> --req <REQ>
```

with a `RETRO-<REQ>.md` of ≤ 25 lines: the table's totals by `Decisión`, how
many observations were about code written in an EARLIER round (that number is
the one this mode exists to lower), each gate's exit, what the delta review
found, and `## Confidence: HIGH|MEDIUM|LOW`. Set `status` to `closed` in the
declaration first.
