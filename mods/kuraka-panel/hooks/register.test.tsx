import { expect, test } from 'claude-code/testing'

const REQ = 'REQ-20261130-C20b-traslados'
const NOW = Date.parse('2026-11-30T20:00:00Z')

// Un ciclo a mitad: sesión 1 cortó, sesión 2 trabajando, gates rápidos en verde
// con la suite diferida, dos revisores entregados y una decisión pendiente.
const FILES: Record<string, string> = {
  './kuraka.config.yaml': 'architecture:\n  paths:\n    docs_process_root: docs/process/\n',
  [`./.claude/directo/${REQ}.json`]: JSON.stringify({ mode: 'directo', cycle_id: REQ, status: 'active', objective: 'Traslados' }),
  [`./.claude/directo/${REQ}.relevo.jsonl`]: JSON.stringify({ n: 1, at: '2026-11-30T18:45:00Z', seconds: 3720, cost_usd: 4.2, siguiente: 'continuar', motivo: 'falta la capa 4' }) + '\n',
  [`./docs/process/checkpoints/PREFLIGHT-${REQ}.json`]: JSON.stringify({ size: 'L', started_at: '2026-11-30T17:22:00Z' }),
  [`./docs/process/checkpoints/GATES-${REQ}.json`]: JSON.stringify({
    green: true, partial: true, ran_at: '2026-11-30T19:40:00Z', lecciones_tardias: ['LL-011-registros.md'],
    gates: [{ gate: 'backend.lint_cmd', exit: 0, seconds: 2 }, { gate: 'workflow.smoke_cmd', exit: 0, seconds: 41 },
      { gate: 'backend.test_cmd', exit: null, seconds: 0, deferred: true }],
  }),
  [`./docs/process/${REQ}.md`]: `# ${REQ}\n## Estado\nSesión 2 en la capa 4.\n## Pendiente del usuario\n- ¿El colegio de destino ve el historial de salud?\n`,
  [`./docs/process/reviews/${REQ}-code-reviewer.md`]: '# Code Review\n**Verdict:** CHANGES_REQUIRED\n',
  [`./docs/process/reviews/${REQ}-migration-reviewer.md`]: '# Migration\n**Verdict:** APPROVED_WITH_NOTES (conditional on a roundtrip)\n## Confidence\nMEDIUM. ok\n',
  [`./docs/process/reviews/${REQ}-e2e-tester.md`]: '# e2e\n> El recorrido no corrió.\n> ## Confidence: LOW\n',
  './.claude/project/lessons-learned/USO.json': JSON.stringify({ lecciones: { 'LL-011-registros.md': { entregas: [REQ] } } }),
}
const PERM = { id: '153137-277', req: REQ, estado: 'pendiente', herramienta: 'Edit',
  resumen: 'Edit /x/.claude/project/conventions/api-design.md', detalle: '- C20a\n+ C20a\nC20b: +10 rutas', pedido_en: '2026-11-30T19:59:00Z' }
const DIRS: Record<string, string[]> = {
  './.claude/directo': [`${REQ}.json`, `${REQ}.relevo.jsonl`, `${REQ}.relevo.lock`, `${REQ}.owner`],
  './docs/process/reviews': [`${REQ}-code-reviewer.md`, `${REQ}-migration-reviewer.md`, `${REQ}-e2e-tester.md`],
}

// el motor resuelve las rutas contra la carpeta de la sesión
const hit = (m: Record<string, unknown>, p: string) => Object.keys(m).find(k => p === k || p.endsWith(k.slice(1)))

function engine(on: any, files: Record<string, string> = FILES, dirs: Record<string, string[]> = DIRS) {
  on('command.register', () => ({ value: { command: 'kuraka-panel' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.start', (_: unknown, e: any) => ({ cwd: e.cwd }))
  on('clock.now', () => ({ value: NOW }))
  on('clock.every', () => ({ value: undefined }))
  on('session.usage', () => ({ value: { startedAt: NOW, context: { tokens: 84_000, window: 1_000_000 }, rateLimits: [] } }))
  on('fs.read', (_: unknown, e: any) => (hit(files, e.path) !== undefined ? { value: files[hit(files, e.path)!] } : { deny: `${e.path} failed: ENOENT` }))
  on('fs.list', (_: unknown, e: any) => (hit(dirs, e.path) !== undefined
    ? { value: (dirs[hit(dirs, e.path)!] ?? []).map(name => ({ name, kind: 'file', size: 1, mtimeMs: NOW, isLink: false })) }
    : { deny: `${e.path} failed: ENOENT` }))
  on('fs.exists', (_: unknown, e: any) => ({ value: e.path.endsWith('.relevo.lock') }))
  on('fs.stat', () => ({ value: { kind: 'file', size: 1, mtimeMs: NOW - 14 * 60_000, isLink: false } }))
}

const PANE = {
  plugin: 'kuraka-panel', component: 'Pane', requestId: 'kuraka', surface: 'terminal',
  props: { title: 'Kuraka', isFocused: false, bodyColumns: 96, placement: 'dock', scroll: { offset: 0, bodyRows: 60 }, view: {} },
} as const

test('el panel muestra el relevo, los gates, la revisión y lo que te necesita', async ($, on) => {
  engine(on)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount(PANE as any)

  expect((await ui.find({ type: 'Text', text: /KURAKA · C20B-TRASLADOS/ }))?.text).toContain('C20B')
  // la pregunta no frena al relevo que sigue trabajando: ámbar, no rojo
  expect((await ui.find({ type: 'Text', text: /algo para vos/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /historial de salud/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /siguió en otra/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /trabajando/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /suite pendiente/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /diferida/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /LL-011/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /code-reviewer/ }))).toBeTruthy()
  // C20b: «APPROVED_WITH_NOTES» y un informe con solo «Confidence: LOW» se leían como «—»
  expect((await ui.find({ type: 'Text', text: /aprobado con notas/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /confianza baja/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /pidió cambios/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /registro del ciclo/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /abrió el ciclo/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /siguió en otra: falta la capa 4/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /LECCIONES · 1/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /EL RELEVO TRABAJA/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /te necesitó/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /PARA VOS · EL RELEVO SIGUE/ }))).toBeTruthy()
  await ui.unmount()
})

test('la banda sobre el prompt resume el ciclo en una fila', async ($, on) => {
  engine(on)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'kuraka-panel', component: 'AbovePrompt', surface: 'terminal', props: {} } as any)
  expect((await ui.find({ type: 'Text', text: /algo para vos/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /gates 2\/2/ }))).toBeTruthy()
  await ui.unmount()
})

test('sin ciclo Directo el panel lo dice y la banda no aparece', async ($, on) => {
  on('command.register', () => ({ value: { command: 'kuraka-panel' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.start', (_: unknown, e: any) => ({ cwd: e.cwd }))
  on('clock.every', () => ({ value: undefined }))
  on('fs.read', (_: unknown, e: any) => ({ deny: `${e.path} failed: ENOENT` }))
  on('fs.list', (_: unknown, e: any) => ({ deny: `${e.path} failed: ENOENT` }))
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount(PANE as any)
  expect((await ui.find({ type: 'Text', text: /No hay ciclo Directo/ }))).toBeTruthy()
  await ui.unmount()
})

test('avisa de una sesión de Kuraka que trabaja sin haber abierto el ciclo', async ($, on) => {
  const CLOSED: Record<string, string> = { ...FILES, [`./.claude/directo/${REQ}.json`]: JSON.stringify({ cycle_id: REQ, status: 'closed' }) }
  const TDIR = '/home/u/.claude/projects/-p'
  on('command.register', () => ({ value: { command: 'kuraka-panel' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.start', (_: unknown, e: any) => ({ cwd: e.cwd }))
  on('clock.now', () => ({ value: NOW }))
  on('clock.every', () => ({ value: undefined }))
  on('session.usage', () => ({ value: { startedAt: NOW, context: { tokens: 1000, window: 1_000_000 }, rateLimits: [] } }))
  on('session.info', () => ({ value: { transcriptPath: '/home/u/.claude/projects/-otra/abc.jsonl' } }))
  on('fs.read', (_: unknown, e: any) => (e.path === `${TDIR}/nueva.jsonl`
    ? { value: '{"message":{"content":"<command-message>kuraka-directo</command-message>\\n<command-name>/kuraka-directo</command-name>\\n<command-args>Ratificación c20b</command-args>"}}' }
    : hit(CLOSED, e.path) !== undefined ? { value: CLOSED[hit(CLOSED, e.path)!] ?? "" } : { deny: `${e.path} failed: ENOENT` }))
  on('fs.list', (_: unknown, e: any) => (e.path === TDIR
    ? { value: [{ name: 'nueva.jsonl', kind: 'file', size: 1, mtimeMs: NOW - 60_000, isLink: false }] }
    : hit(DIRS, e.path) !== undefined ? { value: (DIRS[hit(DIRS, e.path)!] ?? []).map(name => ({ name, kind: 'file', size: 1, mtimeMs: NOW, isLink: false })) }
    : { deny: `${e.path} failed: ENOENT` }))
  on('fs.exists', () => ({ value: false }))
  on('fs.stat', () => ({ value: { kind: 'file', size: 1, mtimeMs: NOW, isLink: false } }))
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'kuraka-panel', component: 'AbovePrompt', surface: 'terminal', props: {} } as any)
  expect((await ui.find({ type: 'Text', text: /sin abrir el ciclo/ }))?.text).toContain('Ratificación c20b')
  await ui.unmount()
})

test('un permiso pendiente se ve arriba y se aprueba con un botón', async ($, on) => {
  engine(on, { ...FILES, [`./.claude/directo/${REQ}.permisos/153137-277.json`]: JSON.stringify(PERM) },
    { ...DIRS, [`./.claude/directo/${REQ}.permisos`]: ['153137-277.json'] })
  const written: Record<string, string> = {}
  on('fs.write', (_: unknown, e: any) => { written[e.path] = e.text; return { value: undefined } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount(PANE as any)
  expect((await ui.find({ type: 'Text', text: /espera tu permiso/ }))?.text).toContain('.claude/project/conventions/api-design.md')
  expect((await ui.find({ type: 'Text', text: /C20b: \+10 rutas/ }))).toBeTruthy()
  await ui.press({ key: 'ok-153137-277' })
  const [path, text] = Object.entries(written)[0] ?? ['', '']
  expect(path).toContain(`${REQ}.permisos/153137-277.respuesta.json`)
  expect(JSON.parse(text).decision).toBe('aprobar')
  await ui.unmount()
})

test('cada revisor muestra su ronda, sus observaciones y cuántas van resueltas', async ($, on) => {
  // guai-azure 3964: el veredicto en castellano se leía «sin veredicto», APPROVED_WITH_MINOR salía en ámbar
  // y la tarjeta no decía cuántas observaciones había ni si el ciclo las iba resolviendo.
  const files: Record<string, string> = {
    ...FILES,
    [`./docs/process/${REQ}.md`]: `# ${REQ}\n## Estado\nArreglos.\n## Observaciones de la revisión\n| Revisor | # | Severidad | Observación | Estado |\n|---|---|---|---|---|\n| architect-reviewer | B1 | BLOCKER | orden | resuelta |\n| architect-reviewer | B2 | BLOCKER | textos | resuelta |\n| architect-reviewer | I1 | IMPORTANT | columna | abierta |\n`,
    [`./docs/process/reviews/${REQ}-architect-reviewer.md`]: '# Diseño\n\n**Veredicto: CAMBIOS REQUERIDOS** (2 BLOCKER, 6 IMPORTANT, 4 SUGGESTION).\n## Confianza\nALTA\n',
    [`./docs/process/reviews/${REQ}-code-reviewer.md`]: '# Code Review\n**Verdict:** CHANGES_REQUIRED\n| 1 | BLOCKER | a |\n',
    [`./docs/process/reviews/${REQ}-code-reviewer-r2.md`]: '# Code Review\n**Verdict:** APPROVED_WITH_MINOR\n## Findings\n| # | Sev |\n|---|---|\n| 1 | SUGGESTION (MINOR) | x |\n| 2 | SUGGESTION (MINOR) | y |\n',
  }
  const dirs = { ...DIRS, './docs/process/reviews': [`${REQ}-architect-reviewer.md`, `${REQ}-code-reviewer.md`, `${REQ}-code-reviewer-r2.md`] }
  engine(on, files, dirs)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount(PANE as any)
  expect((await ui.find({ type: 'Text', text: /aprobado con menores · r2/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /2 obs · 2 men/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /^● pidió cambios$/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /12 obs · 2 bloq 6 imp 4 men/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /resueltas 2\/3/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /1 con cambios abiertos/ }))).toBeTruthy()
  await ui.unmount()
})

test('las observaciones resueltas ponen la tarjeta en verde y se cuentan con el formato «IMPORTANT 1 ·»', async ($, on) => {
  // guai-azure 3964: revisor-observaciones numera «**IMPORTANT 1 · …**» y resume al FINAL del informe;
  // el panel contaba 0 y las tarjetas seguían «pidió cambios» con todo resuelto.
  const files: Record<string, string> = {
    ...FILES,
    [`./docs/process/${REQ}.md`]: `# ${REQ}\n## Estado\nok\n## Observaciones de la revisión\n| revisor | # | severidad | observación | estado |\n|---|---|---|---|---|\n| architect-reviewer | B1 | BLOCKER | a | resuelto (x.py:1) |\n| revisor-observaciones | 1 | IMPORTANT | b | resuelto: queda para la #394 por decisión del usuario |\n| revisor-observaciones | 2 | MINOR | c | aplicado |\n`,
    [`./docs/process/reviews/${REQ}-architect-reviewer.md`]: '# Diseño\n**Veredicto: CAMBIOS REQUERIDOS** (1 BLOCKER).\n',
    [`./docs/process/reviews/${REQ}-revisor-observaciones.md`]: '# Revisor\nIntro.\n'.repeat(10) + '## Hallazgos\n**IMPORTANT 1 · uno**\n**MINOR 2 · dos**\n\nVEREDICTO: CON OBSERVACIONES (1 IMPORTANT, 1 MINOR)\n',
  }
  const dirs = { ...DIRS, './docs/process/reviews': [`${REQ}-architect-reviewer.md`, `${REQ}-revisor-observaciones.md`] }
  engine(on, files, dirs)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount(PANE as any)
  expect((await ui.find({ type: 'Text', text: /2 obs · 1 imp 1 men/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /resueltas 2\/2/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /resueltas 1\/1/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /✓ cambios resueltos/ }))).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /en verde · 3\/3 resueltas en el ciclo/ }))).toBeTruthy()
  await ui.unmount()
})
