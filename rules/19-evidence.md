---
description: "Evidence rules for every Kuraka agent and the orchestrator: behavior claims cite the executable body; non-existence claims carry a positive control; frozen-artifact edits fix the body first, the summary last."
---

# Rule 19 — Evidence (R-CUERPO · R-CONTROL · R-DERIVA · R-ESPEJO)

Cross-cutting rules for ANY claim an agent or the orchestrator makes about code
or artifacts. Motivated by one cycle (facturacion-honorarios USREMAIL) with six
evidence failures across three agents plus the orchestrator: a REQ built on a
false "no validator exists" premise, a false finding sourced from a comment on a
fully commented-out body, and a freeze whose header rejected a decision its body
still implemented.

## R-CUERPO — behavior claims cite the executable body

A claim about what code DOES must cite the **executable body** with
`file:start-end` and reflect what those lines execute.

- A function/variable **name**, a **comment**, a docstring, a decision table, a
  design doc, or **another agent's report** is NEVER evidence of behavior.
- **Reenvio = afirmacion.** Re-asserting another artifact's claim (a REQ note,
  a freeze line, an agent's report) inside a prompt, gate, or freeze makes it
  YOUR claim: open the body first, or forward it marked
  `[SIN VERIFICAR - origen: <artefacto>]`. A receiving agent treats an unmarked
  forwarded claim as the forwarder's own assertion.
- A commented-out or dead body means the behavior does NOT exist — a comment
  describing it is evidence of nothing.
- If you did not open the body this run, the claim is a hypothesis and must be
  labeled as such.
- **"Still green" is a prediction.** "Test/spec X stays green without editing
  it" is labelled `[PREDICCIÓN]` unless its locators and navigation steps were
  checked against what the change moves or hides. Likewise an oracle ("fits",
  "closes on X") that never asserts its stress condition is present cannot fail
  and is not evidence (editorial C15: H-2 marked VERIFICADO, was false).

## R-CONTROL — non-existence claims carry a positive control

Every "X does not exist / is never called / has no validator" claim requires:

1. A grep for the **operation itself** (the call, the write, the annotation) —
   not for a guessed name of it. Names drift; operations don't.
2. A **positive control** pasted next to the `0 matches`: the same grep pattern
   run against a place where it MUST match (proving the pattern can hit). A
   `0 matches` without a positive control proves only that the grep can fail.

The same discipline covers every ad-hoc instrument, not only greps:

3. **Exit-code provenance** — a nonzero exit is a verdict only with its
   stderr head pasted. `ERR_MODULE_NOT_FOUND`, `ENOENT`, exit 127 /
   "command not found" mean INSTRUMENT-BROKEN — never RED (and never GREEN).
4. **Authored instruments are calibrated** — a verification command written
   to be run later (a frozen grep AC, a gate command) is executed twice at
   authoring: against a planted violation (must HIT) and against the tree it
   will gate (must show the clean state) — and re-calibrated whenever that
   tree diverges from the authoring tree.
5. **The control runs through the identical filter chain.** Output filters
   (`| grep -v`, `| sort -u`, `| head`) are part of the instrument: the positive
   control passes through exactly the same pipeline as the real query, or it
   proves nothing. Exclude files at the source (`--exclude='._*'`), never by
   filtering lines — `grep -v '._'` to drop AppleDouble files also deletes every
   line containing `self._x`, and produced a false "0 callers" (editorial
   F-24/LL-031).
6. **A negative spy assertion has a positive twin on the same target.**
   `not.toHaveBeenCalled()` / `assert_not_called()` stays green when the spy is
   bound to the wrong object (namespace vs default import, the class vs the
   instance). Every negative spy assertion ships with a sibling test in which
   the same spy, on the same target, IS called and the assertion turns
   (kuraka-control LL-001/LL-006, FP-9).
7. **Cardinality claims need the measured universe.** "The only caller", "the
   second one", "N consumers", "all paths" is a non-existence claim about
   everything else: it cites the grep of the **executable operator** over the
   **full universe** (whole repo, every workspace — not the directory you
   suspected) plus a positive control. A count that rests on a comment,
   docstring, or a previous artifact stays `[UNVERIFIED]` (guai FD-2, 6 cycles).
8. **zsh instrument hygiene** (macOS default shell). Quote every glob that is an
   argument (`--include='*.ts'`, `find . -name '*.py'`): unquoted, zsh aborts
   with `no matches found` — that is INSTRUMENT-BROKEN, never a 0-match result.
   Use arrays, not unquoted `$VAR` (zsh does not word-split). Capture a verdict
   with its own exit: `cmd > out.log 2>&1; echo $? > out.exit`
   (possuite LL-001, sie-integraciones FD-2).

## R-DERIVA — a derived artifact proves it conserved its source

When an artifact is DERIVED from a source that enumerates requirements (a
ROADMAP section, a spec, a prototype, a REQ feeding stories), the derivation
ships a **coverage table**: one row per enumerable item of the source, each
with a disposition — `INCLUIDO (line in the derived artifact)` /
`EXCLUIDO (explicit user decision, cited)` / `DIFERIDO (follow-up id)`.

- Dispositions also admit `MECANISMO (mechanism shipped + fixture-tested;
  zero live instances today — names the future instance source and instructs
  downstream instruments not to expect live ones)`.
- **Count check (0 tokens):** rows in the table == enumerated items in the
  cited source section. The orchestrator verifies this mechanically before the
  derived artifact feeds any phase.
- **Coverage audit — a row can lie.** The count check proves no row is
  missing; it cannot detect a false disposition. An `INCLUIDO` whose truth
  depends on the source data having live instances is a behavior claim
  (R-CUERPO applies per row): cite one live instance or reclassify as
  `MECANISMO`. (S9C: two `INCLUIDO` rows for edge labels, zero labeled edges
  — the count check passed both; only the audit caught them.)
- A gate that validates a derived artifact **only against the derivation**
  inherits its losses — at least one check per cycle opens the SOURCE.
- No table, no derivation: the artifact cannot enter Phase 1.

## R-ESPEJO — body first, summary last

When a gate decision changes a frozen artifact (freeze, REQ, story, checkpoint):

1. Grep the artifact for **every occurrence** the decision touches and fix each
   one **in the body FIRST** — including copy-literal blocks and examples.
2. Update the summary / header / decision table **LAST**, after the body agrees.

A header that says "F-5 rejected" over a body that still implements F-5 is worse
than no edit: reviewers read the header and inherit the lie. The mirror order
makes that state impossible.

3. **El barrido cubre TODO artefacto del ciclo**, no solo el que motivo la
   decision: REQ, stories, freeze, ROADMAP, **CHECKPOINT** y —sobre todo— los
   marcadores `[VERIFICADO <cmd>]`. Un `<cmd>` obsoleto dentro de una marca
   VERIFICADO es el peor residuo posible: por T1.1(e) las fases posteriores
   **citan** esa marca sin re-derivarla, asi que un comando que ya no produce
   lo que la tabla afirma se propaga sin friccion.
4. **El control positivo del barrido se PEGA EJECUTADO, con su salida.**
   Declarar "0 residuos" sin pegar el grep es exactamente la afirmacion que
   R-CONTROL prohibe.

Evidencia (REQ-20260901): el checkpoint declaro *"Corregido en S2, S3, el REQ y
el ROADMAP; control positivo: 0 residuos de ':47'"*. Re-ejecutado en la Fase 7,
el grep devolvia **dos** residuos — uno en `REQ:117`, **dentro de un marcador
`[VERIFICADO 2026-09-01: sed -n '47,66p' ...]`** cuya tabla adyacente ya decia
`:82-99`; y otro en la **linea 38 del propio checkpoint que declaraba que no
habia ninguno**. El cuerpo se arreglo bien; el barrido no llego al marcador ni
al checkpoint, y el resumen firmo una limpieza que no se habia hecho entera.


## Scope

These rules bind every agent (analysis, implementation, review, audit) AND the
orchestrator's own artifacts (REQ premises, freeze coherence, checkpoints,
handoffs). Reviewer-specific reinforcements live in `code-reviewer` (re-derive
numbers, scope-fidelity diff) and `rules/17` T9 (reproduce claims, never quote
self-reports); this rule generalizes them to all claims of all agents.
