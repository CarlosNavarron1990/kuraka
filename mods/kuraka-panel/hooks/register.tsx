import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { GateRow, PermRow, RelayRow, ReviewRow, Snap } from '../types'

// Mapa del ciclo Kuraka Directo. Solo LEE lo que los scripts de Kuraka ya
// escriben (declaración, PREFLIGHT, GATES, historial del relevo, REQ, reviews,
// USO.json, ajustes); nunca escribe en el proyecto.

const PANE = 'kuraka'
const POLL_MS = 3000
const SP = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
const MASCOT = [' ▐▛███▜▌ ', '▝▜█████▛▘', '  ▘▘ ▝▝  ']
const CUT = 300_000

const snapAtom = atom({ plugin: 'kuraka-panel', key: 'snap' } as const, null, { shape: 'snap-2' })
const frameAtom = atom({ plugin: 'kuraka-panel', key: 'frame' } as const, 0)

// ---------- lectura ----------

type E = EngineInterface

async function text($: E, p: string): Promise<string> {
  try { return String(await $.fs.read(p)) } catch { return '' }
}
async function json($: E, p: string): Promise<any> {
  const t = await text($, p)
  try { return t ? JSON.parse(t) : null } catch { return null }
}
async function jsonl($: E, p: string): Promise<any[]> {
  return (await text($, p)).split('\n').filter(Boolean).flatMap(l => { try { return [JSON.parse(l)] } catch { return [] } })
}
function section(md: string, title: RegExp): string[] {
  const lines = md.split('\n')
  let start = -1
  lines.forEach((l, k) => { if (/^##\s/.test(l) && title.test(l)) start = k })   // la ÚLTIMA sección con ese título
  if (start < 0) return []
  const out: string[] = []
  for (const l of lines.slice(start + 1)) { if (/^##\s/.test(l)) break; if (l.trim()) out.push(l.trim()) }
  return out
}

async function projectsDir($: E): Promise<string> {
  const info = await $.session.info().catch(() => null)
  if (info?.configRoot) return `${info.configRoot}/projects`
  const tp = String(info?.transcriptPath || '')
  return tp ? tp.split('/').slice(0, -2).join('/') : ''
}
const slugOf = (abs: string) => abs.replace(/\/$/, '').replace(/[^A-Za-z0-9]/g, '-')

// El contexto que carga una sesión = el del último turno de su conversación.
async function lastContext($: E, file: string): Promise<number> {
  const st = await $.fs.stat(file).catch(() => null)
  if (!st) return 0
  const off = Math.max(0, st.size - 262_144)
  const chunk = String(await $.fs.read(file, { offset: off, length: st.size - off }).catch(() => ''))
  const lines = chunk.split('\n')
  for (let k = lines.length - 1; k >= 0; k--) {
    const l = lines[k]
    if (!l || !l.includes('"usage"')) continue
    try {
      const u = JSON.parse(l)?.message?.usage
      if (u) return (u.input_tokens || 0) + (u.cache_creation_input_tokens || 0) + (u.cache_read_input_tokens || 0)
    } catch { /* línea cortada por el rango */ }
  }
  return 0
}

// Una sesión de Claude que lanzó /kuraka-directo en esa carpeta y todavía no
// abrió el ciclo (sin preflight ni declaración): su conversación se escribe,
// los archivos del ciclo no. Se reconoce por el comando al inicio de la conversación.
async function orphanSession($: E, root: string, now: number): Promise<string> {
  const abs = root.startsWith('/') ? root : mem.cwd
  if (!abs.startsWith('/')) return ''
  const projects = await projectsDir($)
  if (!projects) return ''
  const dir = `${projects}/${slugOf(abs)}`
  let files: { name: string; mtimeMs: number }[] = []
  try { files = (await $.fs.list(dir)).filter(e => e.name.endsWith('.jsonl')) } catch { return '' }
  const newest = files.sort((a, b) => b.mtimeMs - a.mtimeMs)[0]
  if (!newest || now - newest.mtimeMs > 15 * 60_000) return ''
  const head = String(await $.fs.read(`${dir}/${newest.name}`, { offset: 0, length: 65536 }).catch(() => ''))
  const m = head.match(/command-name>\/(kuraka[\w-]*)<\/command-name>[\s\S]{0,60}?command-args>([^<]{0,120})/)
  return m ? `/${m[1]} ${m[2] ?? ''}`.trim() : ''
}

async function snapshot($: E, root: string): Promise<Snap | null> {
  const dir = `${root}/.claude/directo`
  let entries: { name: string; mtimeMs: number }[] = []
  try { entries = await $.fs.list(dir) } catch (err) { mem.diag += ` · no pude listar ${dir}: ${String((err as Error)?.message || err).slice(0, 160)}`; return null }
  const decls = entries.filter(e => /^REQ-.*\.json$/.test(e.name) && !e.name.includes('.relevo'))
  mem.diag += ` · ${entries.length} archivos en ${dir}, ${decls.length} ciclos`
  if (!decls.length) return null
  const cfg = await text($, `${root}/kuraka.config.yaml`)
  const docs = `${root}/${(cfg.match(/docs_process_root:\s*["']?([^"'\s#]+)/)?.[1] || 'docs/process').replace(/\/$/, '')}`
  const loaded = await Promise.all(decls.map(async e => ({ e, d: await json($, `${dir}/${e.name}`) })))
  const byTime = [...loaded].sort((a, b) => b.e.mtimeMs - a.e.mtimeMs)
  let active = loaded.filter(x => x.d?.status === 'active').sort((a, b) => b.e.mtimeMs - a.e.mtimeMs)[0]
  let req = active ? String(active.d?.cycle_id || active.e.name.replace(/\.json$/, '')) : ''
  let status = active ? 'active' : ''
  if (!active) {
    // un ciclo recién abierto tiene PREFLIGHT antes que declaración: es el que importa ahora
    let pres: { name: string; mtimeMs: number }[] = []
    try { pres = (await $.fs.list(`${docs}/checkpoints`)).filter(e => /^PREFLIGHT-REQ-.*\.json$/.test(e.name)) } catch { /* sin checkpoints */ }
    const newestPre = pres.sort((a, b) => b.mtimeMs - a.mtimeMs)[0]
    const preReq = newestPre?.name.replace(/^PREFLIGHT-/, '').replace(/\.json$/, '') ?? ''
    const hasDecl = loaded.some(x => (x.d?.cycle_id || x.e.name.replace(/\.json$/, '')) === preReq)
    if (newestPre && !hasDecl) { req = preReq; status = 'abriendo' }
    else if (byTime[0]) { active = byTime[0]; req = String(active.d?.cycle_id || active.e.name.replace(/\.json$/, '')); status = String(active.d?.status || '') }
  }
  if (!req) return null
  const orphan = status === 'active' || status === 'abriendo' ? '' : await orphanSession($, root, await $.clock.now())

  const pre = (await json($, `${docs}/checkpoints/PREFLIGHT-${req}.json`)) || {}
  const g = (await json($, `${docs}/checkpoints/GATES-${req}.json`)) || null
  const hist = await jsonl($, `${dir}/${req}.relevo.jsonl`)
  const hand = await json($, `${dir}/${req}.relevo.json`)
  let relaySince = 0
  const lock = `${dir}/${req}.relevo.lock`
  const relayRunning = await $.fs.exists(lock).catch(() => false)
  if (relayRunning) relaySince = (await $.fs.stat(lock).catch(() => ({ mtimeMs: 0 }))).mtimeMs

  const abs = root.startsWith('/') ? root : mem.cwd
  const pdir = abs.startsWith('/') ? `${await projectsDir($)}/${slugOf(abs)}` : ''
  const ctxOf = async (sid: string, final: boolean) => {
    if (!pdir || !sid) return 0
    if (final && mem.ctx[sid] !== undefined) return mem.ctx[sid] ?? 0
    const k = await lastContext($, `${pdir}/${sid}.jsonl`)
    if (final) mem.ctx[sid] = k
    return k
  }
  const sessions: string[] = Array.isArray(pre.sessions) ? pre.sessions.map(String) : []
  const relaySids = new Set(hist.map(h => String(h.session || '')).filter(Boolean))
  const mainSid = sessions.find(x => !relaySids.has(x)) || ''
  const lastAt = Date.parse(String(hist[hist.length - 1]?.at || ''))
  if (relayRunning && Number.isFinite(lastAt)) relaySince = Math.max(relaySince, lastAt)
  const relay: RelayRow[] = await Promise.all(hist.map(async (h, k) => ({ n: Number(h.n) || k + 1,
    minutes: Math.round((Number(h.seconds) || 0) / 60), cost: typeof h.cost_usd === 'number' ? h.cost_usd : null,
    next: String(h.siguiente || ''), motivo: String(h.motivo || ''), ctx: await ctxOf(String(h.session || ''), true) })))
  let relayCtx = 0
  if (relayRunning && pdir) {
    // la sesión que corre ahora: la conversación más reciente que no es la principal ni una ya terminada
    let files: { name: string; mtimeMs: number }[] = []
    try { files = (await $.fs.list(pdir)).filter(e => e.name.endsWith('.jsonl')) } catch { /* sin conversaciones */ }
    const cur = files.sort((a, b) => b.mtimeMs - a.mtimeMs)
      .find(e => { const sid = e.name.slice(0, -6); return sid !== mainSid && !relaySids.has(sid) && e.mtimeMs >= relaySince - 60_000 })
    if (cur) relayCtx = await ctxOf(cur.name.slice(0, -6), false)
  }
  const mainCtx = await ctxOf(mainSid, false)

  const gates: GateRow[] = (g?.gates || []).map((x: any) => ({ name: String(x.gate || ''), exit: x.exit ?? null,
    seconds: Number(x.seconds) || 0, note: x.deferred ? 'diferida' : x.skipped ? 'no corrió' : '' }))

  const md = await text($, `${docs}/${req}.md`)
  const pending = [...section(md, /Pendiente del usuario/i).filter(l => /^[-*\d]/.test(l)).map(l => l.replace(/^[-*\d.)\s]+/, '')),
    ...((hand?.siguiente === 'usuario' && Array.isArray(hand.pendiente)) ? hand.pendiente : [])]
  const estado = section(md, /^##\s*Estado/i).slice(0, 2)

  const reviews: ReviewRow[] = []
  try {
    for (const e of await $.fs.list(`${docs}/reviews`)) {
      if (!e.name.startsWith(`${req}-`) || !e.name.endsWith('.md') || e.name.startsWith('._')) continue
      const body = (await text($, `${docs}/reviews/${e.name}`)).slice(0, 6000)
      const v = body.match(/\b(APPROVED|CHANGES_REQUIRED|REJECTED|BLOCKED|PARCIAL|PARTIAL)\b/i)?.[1]?.toUpperCase() || '—'
      reviews.push({ agent: e.name.slice(req.length + 1, -3), verdict: v })
    }
  } catch { /* sin reviews todavía */ }

  const uso = (await json($, `${root}/.claude/project/lessons-learned/USO.json`)) || { lecciones: {} }
  const les = Object.entries(uso.lecciones || {}) as [string, any][]
  const lessons = les.filter(([, v]) => (v?.entregas || []).includes(req)).length
  const sirvio = les.filter(([, v]) => (v?.sirvio || []).includes(req)).map(([k]) => k.slice(0, 6))

  const aj = await jsonl($, `${docs}/ajustes/AJUSTES-${req}.jsonl`)

  // permisos que una sesión del relevo espera (kuraka-permisos.py)
  const permDir = `${dir}/${req}.permisos`
  const permisos: PermRow[] = []
  try {
    const names = (await $.fs.list(permDir)).map(e => e.name)
    for (const n of names) {
      if (!n.endsWith('.json') || n.endsWith('.respuesta.json') || n.startsWith('._')) continue
      const r = await json($, `${permDir}/${n}`)
      if (r?.estado === 'pendiente' && !names.includes(`${r.id}.respuesta.json`)) {
        permisos.push({ id: String(r.id), resumen: String(r.resumen || ''), detalle: String(r.detalle || ''), at: String(r.pedido_en || '') })
      }
    }
  } catch { /* sin pedidos */ }

  return {
    root, req, status, objective: String(active?.d?.objective || ''),
    size: String(pre.size || ''), startedAt: String(pre.started_at || ''),
    relayRunning, relaySince, relay, handoffNext: String(hand?.siguiente || ''), handoffMotivo: String(hand?.motivo || ''),
    pending, gates, gatesAt: String(g?.ran_at || ''), gatesGreen: g ? !!g.green : null, gatesPartial: !!g?.partial,
    late: (g?.lecciones_tardias || []).map((x: string) => x.slice(0, 6)), lessons, sirvio, reviews, estado,
    accepted: aj.some(x => x.ev === 'aceptar'), orphan, mainCtx, relayCtx, permisos, permDir,
  }
}

// ---------- presentación ----------

const short = (req: string) => req.replace(/^REQ-\d{8}-/, '')
const mins = (m: number) => (m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')}` : `${m} min`)
const secs = (s: number) => (s >= 90 ? mins(Math.round(s / 60)) : `${Math.round(s)} s`)
const since = (iso: string, now: number) => { const t = Date.parse(iso); return Number.isFinite(t) ? Math.max(0, Math.round((now - t) / 60000)) : 0 }

type Mood = 'bad' | 'warn' | 'ok' | 'run' | 'idle'
function mood(s: Snap): [Mood, string] {
  if (s.permisos.length) return ['bad', `el relevo espera tu permiso · ${s.permisos[0]?.resumen.replace(/\/[^ ]*\/(\.claude\/)/, '$1') ?? ''}`]
  if (s.orphan) return ['warn', `una sesión de Kuraka trabaja sin abrir el ciclo (no corrió el preflight) · ${s.orphan}`]
  if (s.status === 'abriendo') return ['idle', 'abriendo el ciclo · preguntas y escenarios con vos']
  if (s.status !== 'active') return ['ok', 'ciclo cerrado']
  if (s.handoffNext === 'usuario' || (s.pending.length && !s.relayRunning))
    return ['bad', `te necesita · ${s.pending[0] || s.handoffMotivo || 'una decisión'}`]
  if (s.pending.length) return ['warn', `relevo · sesión ${s.relay.length + 1} trabajando · hay algo para vos cuando puedas (no lo frena)`]
  if (s.handoffNext === 'listo') return ['ok', 'listo para validar: recorré los escenarios']
  if (s.relayRunning) return ['run', `relevo · sesión ${s.relay.length + 1} trabajando`]
  if (s.gatesGreen === false) return ['bad', 'gates en rojo']
  return ['idle', s.estado[0]?.replace(/[*`]/g, '').slice(0, 90) || 'tu sesión trabaja el ciclo']
}
const COLOR: Record<Mood, string> = { bad: 'error', warn: 'warning', ok: 'success', run: 'text', idle: 'text' }

// barra de contexto de 0 a 400K con la marca del corte en 300K
function ctxBar(k: number, n: number): { on: string; off: string; tick: boolean; tail: string; color: string } {
  const f = Math.round(Math.min(Math.max(k / 400_000, 0), 1) * n), cut = Math.round(0.75 * n)
  const color = k >= CUT ? 'error' : k >= 220_000 ? 'warning' : 'text'
  if (f > cut) return { on: '█'.repeat(f), off: '░'.repeat(n - f), tick: false, tail: '', color }
  return { on: '█'.repeat(f), off: '░'.repeat(cut - f), tick: true, tail: '░'.repeat(n - cut - 1), color }
}

const mem = { root: '.', cwd: '', diag: '', lastKey: '', lastMood: '', ctx: {} as Record<string, number> }

// La raíz del proyecto: la carpeta con kuraka.config.yaml, subiendo desde donde
// arrancó la sesión. Una ruta relativa no sirve: la sesión hace `cd backend/` y
// el directorio de trabajo la sigue.
async function findRoot($: E, start: string): Promise<string> {
  let dir = start.replace(/\/$/, '')
  for (let k = 0; k < 8 && dir.startsWith('/'); k++) {
    if (await $.fs.exists(`${dir}/kuraka.config.yaml`).catch(() => false)) return dir
    const up = dir.slice(0, dir.lastIndexOf('/'))
    if (!up || up === dir) break
    dir = up
  }
  return ''
}

async function refresh($: E) {
  if (!mem.cwd) mem.cwd = String((await $.env.get('PWD').catch(() => '')) || '')
  const base = await findRoot($, mem.cwd)
  const here = base ? await $.fs.exists(`${base}/.claude/directo`).catch(() => false) : false
  const root = here ? base : mem.root !== '.' ? mem.root : base || '.'
  mem.diag = `carpeta ${root === '.' ? `de la sesión (${mem.cwd || '?'})` : root}`
  const s = await snapshot($, root).catch((err: unknown) => { mem.diag += ` · error: ${String((err as Error)?.message || err).slice(0, 200)}`; return null })
  const key = JSON.stringify(s)
  if (key === mem.lastKey) return
  mem.lastKey = key
  await update($, snapAtom, () => s)
  if (!s) return
  const [m, t] = mood(s)
  const tag = `${m}:${t}`
  if (mem.lastMood && tag !== mem.lastMood && (m === 'bad' || m === 'ok')) {
    $.ui.toast(`Kuraka · ${short(s.req)}: ${t}`)
    void $.ui.open({ id: PANE, title: 'Kuraka' })
  }
  mem.lastMood = tag
}

export const register: Register = (on, options) => {
  mem.root = String(options.proyecto || '').trim().replace(/\/$/, '') || '.'
  const root = mem.root

  on('session.start', async ($, e, next) => {
    mem.cwd = String((e as { cwd?: string }).cwd || '')
    await $.command.register({ name: 'kuraka-panel', description: 'Abre el mapa del ciclo Kuraka Directo' })
    if ((e as { isInteractive?: boolean }).isInteractive === false) return next(e)
    await refresh($)
    $.clock.every(POLL_MS, () => { void refresh($) })
    $.clock.every(400, async () => {
      const s = await read($, snapAtom)
      if (s?.relayRunning) await update($, frameAtom, f => (f + 1) % 1000)
    })
    if (await read($, snapAtom)) void $.ui.open({ id: PANE, title: 'Kuraka' })
    return next(e)
  })

  on('command.run', { command: 'kuraka-panel' }, async $ => {
    await refresh($)
    await $.ui.open({ id: PANE, title: 'Kuraka', focus: true })
    const s = await read($, snapAtom)
    return { text: s ? `Mapa de ${short(s.req)} abierto.` : `No hay ciclo Directo (${mem.diag}).` }
  })

  // ----- la banda: una fila sobre el prompt -----
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const s = await read($, snapAtom)
    if (!s || (s.status !== 'active' && s.status !== 'abriendo' && !s.orphan)) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    const f = await read($, frameAtom)
    const [m, t] = mood(s)
    const g = s.gates.filter(x => x.exit !== null)
    const okG = g.filter(x => x.exit === 0).length
    return (
      <Box flexDirection="row" gap={1}>
        <Text color="claude">✻</Text>
        <Text bold>kuraka</Text>
        <Text dimColor>· {short(s.req)} ·</Text>
        <Text color={COLOR[m]} bold={m === 'bad'} wrap="truncate-end">{m === 'run' ? `${SP[f % 10]} ` : m === 'bad' ? '● ' : ''}{t}</Text>
        {g.length > 0 && <Text dimColor>· gates {okG}/{g.length}</Text>}
        <Text dimColor>· /kuraka-panel</Text>
      </Box>
    )
  })

  // ----- el panel -----
  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const s = await read($, snapAtom)
    if (!s) {
      return (
        <Box flexDirection="column" padding={1}>
          <Text bold>Kuraka</Text>
          <Text dimColor>No hay ciclo Directo.</Text>
          <Text dimColor wrap="wrap">{mem.diag}</Text>
          <Text dimColor>Para seguir otro proyecto, poné su carpeta en /config → kuraka-panel → Proyecto.</Text>
        </Box>
      )
    }
    const f = await read($, frameAtom)
    const now = await $.clock.now()
    const [m, t] = mood(s)
    // el contexto de TU sesión del ciclo, leído de su conversación; si no se encuentra, el de esta sesión
    const usage = s.mainCtx ? null : await $.session.usage().catch(() => null)
    const ctx = s.mainCtx || usage?.context?.tokens || 0

    const boxP = { borderStyle: 'round', borderColor: 'subtle', paddingX: 1, flexDirection: 'column' as const }
    const BAR = 24
    const Bar = ({ k, dim }: { k: number; dim?: boolean }) => {
      const b = ctxBar(k, BAR)
      return (
        <Text>
          <Text color={b.color} dimColor={dim}>{b.on}</Text><Text dimColor>{b.off}</Text>
          {b.tick && <Text color="error">│</Text>}<Text dimColor>{b.tail}</Text>
        </Text>
      )
    }
    const Cell = ({ w, children, ...rest }: { w: number; children?: unknown; [k: string]: unknown }) => (
      <Box width={w} flexShrink={0}><Text wrap="truncate-end" {...rest}>{children as string}</Text></Box>
    )

    const relayRows = s.relay.map(r => (
      <Box flexDirection="row" gap={1} key={`r${r.n}`}>
        <Cell w={9} dimColor>sesión {r.n}</Cell>
        <Box width={BAR} flexShrink={0}><Bar k={r.ctx} dim /></Box>
        <Cell w={5} dimColor>{r.ctx ? `${Math.round(r.ctx / 1000)}K` : ''}</Cell>
        <Cell w={8} dimColor>{mins(r.minutes)}</Cell>
        <Box flexShrink={1}>
          <Text wrap="truncate-end" color={r.next === 'usuario' ? 'error' : r.next === 'listo' ? 'success' : undefined} dimColor={r.next === 'continuar'}>
            {r.next === 'continuar' ? '✂ siguió en otra' : r.next === 'usuario' ? '⏸ te pidió algo' : r.next === 'listo' ? '✓ terminó' : r.next || 'sin marca'}
            {r.cost !== null ? ` · US$ ${r.cost.toFixed(2)}` : ''}
          </Text>
        </Box>
      </Box>
    ))
    if (s.relayRunning) {
      relayRows.push(
        <Box flexDirection="row" gap={1} key="run">
          <Cell w={9} bold>sesión {s.relay.length + 1}</Cell>
          <Box width={BAR} flexShrink={0}><Bar k={s.relayCtx} /></Box>
          <Cell w={5}>{s.relayCtx ? `${Math.round(s.relayCtx / 1000)}K` : '…'}</Cell>
          <Cell w={8}>{mins(Math.round((now - s.relaySince) / 60000))}</Cell>
          <Text>{SP[f % 10]} trabajando</Text>
        </Box>,
      )
    }
    const lastMotivo = [...s.relay].reverse().find(r => r.motivo)?.motivo || ''

    const gateRows = s.gates.map(g => {
      const icon = g.exit === 0 ? '✓' : g.exit === null ? (g.note === 'diferida' ? '↷' : '·') : '✗'
      const col = g.exit === 0 ? 'success' : g.exit === null ? (g.note === 'diferida' ? 'warning' : 'subtle') : 'error'
      return (
        <Box flexDirection="row" gap={1} key={g.name}>
          <Text color={col}>{icon}</Text>
          <Text>{g.name.replace(/^(backend|frontend|workflow)\./, '$1 ').replace('_cmd', '').padEnd(24)}</Text>
          <Text dimColor>{g.exit === null ? g.note || '—' : secs(g.seconds)}</Text>
        </Box>
      )
    })

    return (
      <Box flexDirection="column" gap={1} paddingX={1}>
        <Box flexDirection="row" justifyContent="space-between">
          <Text bold>KURAKA · {short(s.req).toUpperCase()}</Text>
          <Text dimColor>{s.size ? `tamaño ${s.size} · ` : ''}{mins(since(s.startedAt, now))}</Text>
        </Box>
        <Text color={COLOR[m]} bold inverse={m === 'bad'} wrap="truncate-end">{m === 'run' ? SP[f % 10] : '●'} {t}</Text>

        {s.permisos.length > 0 && (
          <Box {...boxP} borderColor="error">
            <Text bold color="error">⏸ EL RELEVO ESPERA TU PERMISO</Text>
            {s.permisos.map((p, k) => (
              <Box flexDirection="column" key={p.id} marginTop={k ? 1 : 0}>
                <Text wrap="wrap">{p.resumen.replace(/\/[^ ]*\/(\.claude\/)/, '$1')}</Text>
                {p.detalle.split('\n').slice(0, 6).map((l, j) => (
                  <Text key={`${p.id}-${j}`} dimColor wrap="truncate-end">{l}</Text>
                ))}
                <Box flexDirection="row" gap={2}>
                  <Button key={`ok-${p.id}`} label="Aprobar" variant="primary" hotkey={k === 0 ? 'a' : undefined}
                    onPress={async () => {
                      await $.fs.write(`${s.permDir}/${p.id}.respuesta.json`, JSON.stringify({ decision: 'aprobar', nota: '', por: 'panel' }))
                      $.ui.toast('Permiso aprobado: el relevo sigue')
                    }} />
                  <Button key={`no-${p.id}`} label="Rechazar" hotkey={k === 0 ? 'r' : undefined}
                    onPress={async () => {
                      await $.fs.write(`${s.permDir}/${p.id}.respuesta.json`, JSON.stringify({ decision: 'rechazar', nota: '', por: 'panel' }))
                      $.ui.toast('Permiso rechazado: el relevo lo deja para el cierre')
                    }} />
                </Box>
              </Box>
            ))}
            <Text dimColor>o desde tu sesión: kuraka relevo --req {s.req} --aprobar ultimo</Text>
          </Box>
        )}

        <Box {...boxP} borderColor={s.relayRunning ? 'subtle' : 'text'}>
          <Box flexDirection="row" gap={2}>
            <Box flexDirection="column">{MASCOT.map(l => <Text color="#D97757" key={l}>{l}</Text>)}</Box>
            <Box flexDirection="column" flexShrink={1}>
              <Text bold>✻ CLAUDE · TU SESIÓN</Text>
              <Text dimColor={s.relayRunning}>{s.relayRunning ? 'esperando al relevo · sin gastar' : 'dirige · reparte · valida'}</Text>
              <Box flexDirection="row" gap={1}>
                <Bar k={ctx} />
                <Text dimColor>{Math.round(ctx / 1000)}K · corte 300K</Text>
              </Box>
            </Box>
          </Box>
        </Box>

        <Box {...boxP} borderColor={s.relayRunning ? 'text' : 'subtle'}>
          <Text bold>RELEVO · SESIONES <Text dimColor>· cada una con contexto limpio</Text></Text>
          {relayRows.length > 0 && (
            <Box flexDirection="row" gap={1}>
              <Cell w={9} dimColor> </Cell>
              <Cell w={BAR} dimColor>contexto · │ = corte</Cell>
              <Cell w={5} dimColor> </Cell>
              <Cell w={8} dimColor>tiempo</Cell>
              <Text dimColor>estado</Text>
            </Box>
          )}
          {relayRows.length ? relayRows : <Text dimColor>todavía no se lanzó</Text>}
          {lastMotivo && <Text dimColor wrap="truncate-end">última nota: {lastMotivo}</Text>}
        </Box>

        <Box {...boxP} borderColor={s.gatesGreen === false ? 'error' : 'subtle'}>
          <Box flexDirection="row" justifyContent="space-between">
            <Text bold>GATES</Text>
            <Text color={s.gatesGreen ? (s.gatesPartial ? 'warning' : 'success') : s.gatesGreen === false ? 'error' : 'subtle'}>
              {s.gatesGreen === null ? 'sin correr' : s.gatesGreen ? (s.gatesPartial ? 'rápidos en verde · suite pendiente' : 'verde') : 'rojo'}
            </Text>
          </Box>
          {gateRows.length ? gateRows : <Text dimColor>todavía no corrieron</Text>}
          <Text dimColor>
            lecciones entregadas {s.lessons}{s.sirvio.length ? ` · sirvieron ${s.sirvio.join(' ')}` : ''}
          </Text>
          {s.late.length > 0 && <Text color="warning">📌 activadas por el código: {s.late.join(' ')}</Text>}
        </Box>

        {s.reviews.length > 0 && (
          <Box {...boxP}>
            <Text bold>REVISIÓN · {s.reviews.length} INFORMES</Text>
            {s.reviews.map(r => (
              <Box flexDirection="row" gap={1} key={r.agent}>
                <Text color={r.verdict === 'APPROVED' ? 'success' : r.verdict === '—' ? 'subtle' : 'warning'}>
                  {r.verdict === 'APPROVED' ? '✓' : '●'}
                </Text>
                <Text>{r.agent.padEnd(22)}</Text>
                <Text dimColor>{r.verdict.toLowerCase().replace('_', ' ')}</Text>
              </Box>
            ))}
          </Box>
        )}

        {s.pending.length > 0 && (
          <Box {...boxP} borderColor={s.relayRunning ? 'warning' : 'error'}>
            <Text bold color={s.relayRunning ? 'warning' : 'error'}>{s.relayRunning ? '● PARA VOS · EL RELEVO SIGUE' : '⏸ TE NECESITA'}</Text>
            {s.pending.slice(0, 4).map(p => <Text key={p} wrap="wrap">› {p}</Text>)}
            <Text dimColor>respondé en la conversación; la respuesta queda textual en el REQ</Text>
          </Box>
        )}

        {s.estado.length > 0 && (
          <Box flexDirection="column">
            <Text dimColor>estado del REQ</Text>
            {s.estado.map(l => <Text dimColor key={l} wrap="truncate-end">{l.replace(/[*`]/g, '')}</Text>)}
          </Box>
        )}
        <Text dimColor>{s.accepted ? 'aceptado por el usuario · ' : ''}se actualiza cada 3 s · {root === '.' ? 'esta carpeta' : root}</Text>
      </Box>
    )
  })
}
