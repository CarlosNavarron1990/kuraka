import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { GateRow, LogRow, PermRow, RelayRow, ReviewRow, Snap } from '../types'

// Mapa del ciclo Kuraka Directo. Solo LEE lo que los scripts de Kuraka ya
// escriben (declaración, PREFLIGHT, GATES, historial del relevo, REQ, reviews,
// USO.json, ajustes); nunca escribe en el proyecto.

const PANE = 'kuraka'
const POLL_MS = 3000
const SP = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
const MASCOT = [' ▐▛███▜▌ ', '▝▜█████▛▘', '  ▘▘ ▝▝  ']
const CUT = 600_000   // = 60% of a 1M window; the session model's window sets it, `workflow.corte_contexto` pins it

// Ventana de contexto de un modelo (igual que kuraka_common.model_window): 1M para Fable/Mythos, los 5.x y los
// Opus/Sonnet 4.6+; 200K para los anteriores (Haiku 4.5 incluido).
function modelWindow(model: string): number {
  const m = /claude-([a-z]+)-(\d+)(?:-(\d+))?/.exec(String(model || '').toLowerCase())
  if (!m) return 1_000_000
  const fam = m[1], major = Number(m[2]), minor = Number(m[3] || 0)
  return fam === 'fable' || fam === 'mythos' || major >= 5 || (major === 4 && minor >= 6 && fam !== 'haiku') ? 1_000_000 : 200_000
}

const snapAtom = atom({ plugin: 'kuraka-panel', key: 'snap' } as const, null, { shape: 'snap-3' })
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
      const msg = JSON.parse(l)?.message
      const u = msg?.usage
      if (msg?.model) mem.model = String(msg.model)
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

// Cuánto suele durar un ciclo en este proyecto: de su preflight a la aceptación,
// mediana de los tres últimos. Se calcula una vez por sesión.
async function typicalCycle($: E, docs: string, req: string): Promise<number> {
  if (mem.typical[docs] !== undefined) return mem.typical[docs] ?? 0
  const runs: { start: number; min: number }[] = []
  try {
    for (const e of await $.fs.list(`${docs}/checkpoints`)) {
      const m = e.name.match(/^PREFLIGHT-(REQ-.*)\.json$/)
      if (!m || m[1] === req) continue
      const pre = await json($, `${docs}/checkpoints/${e.name}`)
      const ok = (await jsonl($, `${docs}/ajustes/AJUSTES-${m[1]}.jsonl`)).find(x => x.ev === 'aceptar')
      const a = Date.parse(String(pre?.started_at || '')), b = Date.parse(String(ok?.ts || ''))
      if (Number.isFinite(a) && Number.isFinite(b) && b > a) runs.push({ start: a, min: Math.round((b - a) / 60000) })
    }
  } catch { /* sin historia */ }
  const last = runs.sort((x, y) => y.start - x.start).slice(0, 3).map(r => r.min).sort((x, y) => x - y)
  mem.typical[docs] = last.length ? last[Math.floor(last.length / 2)] ?? 0 : 0
  return mem.typical[docs] ?? 0
}

// El veredicto como lo escribe cada revisor (`**Verdict:** APPROVED_WITH_NOTES (…)` o, en castellano,
// `**Veredicto: CAMBIOS REQUERIDOS**`) y su confianza (`## Confidence: LOW`, `## Confianza` + línea siguiente).
const ES_VERDICT: [RegExp, string][] = [[/^CAMBIOS/, 'CHANGES_REQUIRED'], [/^APROBADO_CON/, 'APPROVED_WITH_NOTES'],
  [/^APROBADO/, 'APPROVED'], [/^RECHAZ/, 'REJECTED'], [/^BLOQUE/, 'BLOCKED']]
const ES_CONF: Record<string, string> = { ALTA: 'HIGH', MEDIA: 'MEDIUM', BAJA: 'LOW' }
function verdictOf(body: string): { verdict: string; conf: string } {
  let v = (body.match(/(?:Verdict|Veredicto):?\**:?\s*\**\s*([A-ZÁÉÍÓÚ][A-ZÁÉÍÓÚ_ ]{3,})/i)?.[1]
    ?? body.match(/\b(APPROVED_WITH_[A-Z]+|APPROVED|CHANGES_REQUIRED|REJECTED|BLOCKED|PARTIAL|PARCIAL)(?![A-Za-z])/)?.[1] ?? '')
    .trim().toUpperCase().replace(/\s+/g, '_')
  v = ES_VERDICT.find(([re]) => re.test(v))?.[1] ?? v
  const c = (body.match(/(?:Confidence|Confianza):?\**\s*(?:\n\s*)?(HIGH|MEDIUM|LOW|ALTA|MEDIA|BAJA)\b/i)?.[1] ?? '').toUpperCase()
  return { verdict: v, conf: ES_CONF[c] ?? c }
}

// Cuántas observaciones dejó: el resumen del veredicto («2 BLOCKER, 6 IMPORTANT, 4 SUGGESTION»),
// si no las filas de la tabla de hallazgos (`| 1 | SUGGESTION (MINOR) | …`), si no los ítems `**B1.` / `**I2.`.
const SEV = (w: string): 'blocking' | 'important' | 'minor' =>
  /BLOCKER|CRITICAL|BLOQUE/i.test(w) ? 'blocking' : /IMPORTANT|HIGH|MAJOR/i.test(w) ? 'important' : 'minor'
function findingsOf(body: string): { blocking: number; important: number; minor: number } {
  const n = { blocking: 0, important: 0, minor: 0 }
  // el resumen va junto al veredicto, arriba o al final del informe (revisor-observaciones:
  // «VEREDICTO: CON OBSERVACIONES (1 IMPORTANT, 6 MINOR)» en la última línea)
  const vline = body.split('\n').filter(l => /Verdict|Veredicto/i.test(l)).join('\n')
  const head = vline || body.split('\n').slice(0, 15).join('\n')
  const summ = [...head.matchAll(/(\d+)\s*(BLOCKERS?|CRITICAL|IMPORTANTS?|HIGH|MEDIUM|MINOR|SUGGESTIONS?|NITS?|LOW)\b/gi)]
  if (summ.length) { summ.forEach(m => { n[SEV(m[2]!)] += Number(m[1]) }); return n }
  const rows = [...body.matchAll(/^\|\s*\d+\s*\|\s*\**\s*(BLOCKER|CRITICAL|IMPORTANT|HIGH|MEDIUM|MINOR|SUGGESTION|NIT|LOW)/gim)]
  if (rows.length) { rows.forEach(m => { n[SEV(m[1]!)] += 1 }); return n }
  const named = [...body.matchAll(/^\s*[-*]?\s*\*\*(BLOCKER|CRITICAL|IMPORTANT|HIGH|MEDIUM|MINOR|SUGGESTION|NIT|LOW)\s+\d+\b/gim)]
  if (named.length) { named.forEach(m => { n[SEV(m[1]!)] += 1 }); return n }
  for (const m of body.matchAll(/^\s*[-*]?\s*\*\*([BIS])\d+[.:)]/gm)) n[m[1] === 'B' ? 'blocking' : m[1] === 'I' ? 'important' : 'minor'] += 1
  return n
}

function obsText(r: { blocking: number; important: number; minor: number }): string {
  const t = r.blocking + r.important + r.minor
  if (!t) return ''
  const parts = [r.blocking && `${r.blocking} bloq`, r.important && `${r.important} imp`, r.minor && `${r.minor} men`].filter(Boolean)
  return `${t} obs · ${parts.join(' ')}`
}

// La tabla del REQ «## Observaciones de la revisión» (| revisor | # | severidad | observación | estado |):
// por revisor, cuántas lleva resueltas de las que anotó la sesión.
// cerrada = la sesión la arregló, la descartó con motivo o la dejó en manos del usuario / de otro ticket
const DONE = /resuelt|corregid|hecho|aplicad|descartad|fixed|done|✓|✅|al usuario|decisi[oó]n del usuario|queda para|otro ticket|fuera de alcance/i
function trackedOf(md: string, agent: string): { done: number; tracked: number } {
  let done = 0, tracked = 0
  for (const l of section(md, /Observaciones/i)) {
    if (!l.startsWith('|') || /^\|[\s:|-]+\|$/.test(l)) continue
    const cells = l.split('|').slice(1, -1).map(c => c.trim())
    if (cells.length < 2 || !cells[0]!.toLowerCase().includes(agent.replace(/-reviewer$|-tester$/, ''))) continue
    tracked += 1
    if (DONE.test(cells[cells.length - 1]!)) done += 1
  }
  return { done, tracked }
}

async function snapshot($: E, root: string): Promise<Snap | null> {
  const dir = `${root}/.claude/directo`
  let entries: { name: string; mtimeMs: number }[] = []
  try { entries = await $.fs.list(dir) } catch (err) { mem.diag += ` · no pude listar ${dir}: ${String((err as Error)?.message || err).slice(0, 160)}`; return null }
  const decls = entries.filter(e => /^REQ-.*\.json$/.test(e.name) && !e.name.includes('.relevo'))
  mem.diag += ` · ${entries.length} archivos en ${dir}, ${decls.length} ciclos`
  if (!decls.length) return null
  const cfg = await text($, `${root}/kuraka.config.yaml`)
  const cutCfg = cfg.match(/corte_contexto:\s*["']?(\d[\d_]*)/)?.[1]
  mem.cutCfg = cutCfg ? Math.max(100_000, Number(cutCfg.replace(/_/g, ''))) : 0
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
  // numeradas en orden: un relevo relanzado vuelve a contar desde 1
  const relay: RelayRow[] = await Promise.all(hist.map(async (h, k) => ({ n: k + 1,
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
  // el corte: el que fija el proyecto, o el 60% de la ventana del modelo de la sesión que se mira (la última leída)
  mem.window = modelWindow(mem.model)
  mem.cut = mem.cutCfg || Math.round(0.6 * mem.window)

  const gates: GateRow[] = (g?.gates || []).map((x: any) => ({ name: String(x.gate || ''), exit: x.exit ?? null,
    seconds: Number(x.seconds) || 0, note: x.deferred ? 'diferida' : x.skipped ? 'no corrió' : '' }))

  const md = await text($, `${docs}/${req}.md`)
  const pending = [...section(md, /Pendiente del usuario/i).filter(l => /^[-*\d]/.test(l)).map(l => l.replace(/^[-*\d.)\s]+/, '')),
    ...((hand?.siguiente === 'usuario' && Array.isArray(hand.pendiente)) ? hand.pendiente : [])]
  const estado = section(md, /^##\s*Estado/i).slice(0, 2)

  // una fila por revisor: su ronda más reciente (`<REQ>-<agente>-r2.md`) manda
  const reviews: ReviewRow[] = []
  try {
    for (const e of await $.fs.list(`${docs}/reviews`)) {
      if (!e.name.startsWith(`${req}-`) || !e.name.endsWith('.md') || e.name.startsWith('._')) continue
      const stem = e.name.slice(req.length + 1, -3)
      const rm = stem.match(/^(.*?)-r(\d+)$/)
      const agent = rm ? rm[1]! : stem
      const round = rm ? Number(rm[2]) : 1
      const prev = reviews.findIndex(x => x.agent === agent)
      if (prev >= 0 && reviews[prev]!.round >= round) continue
      const body = (await text($, `${docs}/reviews/${e.name}`)).slice(0, 60_000)
      const row = { agent, round, at: e.mtimeMs, ...verdictOf(body), ...findingsOf(body), ...trackedOf(md, agent) }
      if (prev >= 0) reviews[prev] = row
      else reviews.push(row)
    }
  } catch { /* sin reviews todavía */ }

  const uso = (await json($, `${root}/.claude/project/lessons-learned/USO.json`)) || { lecciones: {} }
  const les = Object.entries(uso.lecciones || {}) as [string, any][]
  const lessonList = les.filter(([, v]) => (v?.entregas || []).includes(req)).map(([k]) => k.replace(/\.md$/, ''))
  const lessons = lessonList.length
  const sirvio = les.filter(([, v]) => (v?.sirvio || []).includes(req)).map(([k]) => k.slice(0, 6))

  const aj = await jsonl($, `${docs}/ajustes/AJUSTES-${req}.jsonl`)

  // permisos que una sesión del relevo espera (kuraka-permisos.py)
  const permDir = `${dir}/${req}.permisos`
  const permisos: PermRow[] = []
  const answered: { at: string; estado: string; resumen: string; pedido: string }[] = []
  try {
    const names = (await $.fs.list(permDir)).map(e => e.name)
    for (const n of names) {
      if (!n.endsWith('.json') || n.endsWith('.respuesta.json') || n.startsWith('._')) continue
      const r = await json($, `${permDir}/${n}`)
      if (r?.estado === 'pendiente' && !names.includes(`${r.id}.respuesta.json`) && !mem.answered.has(String(r.id))) {
        permisos.push({ id: String(r.id), resumen: String(r.resumen || ''), detalle: String(r.detalle || ''), at: String(r.pedido_en || '') })
      } else if (r?.respondido_en) {
        answered.push({ at: String(r.respondido_en), estado: String(r.estado), resumen: String(r.resumen || ''), pedido: String(r.pedido_en || '') })
      }
    }
  } catch { /* sin pedidos */ }

  // el registro del ciclo, armado con las horas que ya están en sus archivos
  const ev: LogRow[] = []
  const push = (iso: string | number, who: string, what: string, tone: string) => {
    const t = typeof iso === 'number' ? iso : Date.parse(iso)
    if (Number.isFinite(t) && t > 0) ev.push({ t, who, what, tone })
  }
  push(String(pre.started_at || ''), 'tu sesión', 'abrió el ciclo (preflight)', '')
  hist.forEach((h, k) => push(String(h.at || ''), `relevo s${k + 1}`,
    `${h.siguiente === 'continuar' ? '✂ siguió en otra' : h.siguiente === 'usuario' ? '⏸ te pidió algo' : h.siguiente === 'revision' ? '🔎 lista para revisar' : h.siguiente === 'listo' ? '✓ listo' : h.siguiente}: ${h.motivo || ''}`,
    h.siguiente === 'usuario' ? 'bad' : h.siguiente === 'listo' ? 'ok' : h.siguiente === 'revision' ? 'warn' : ''))
  if (relayRunning) push(relaySince, 'relevo', 'sesión en curso', '')
  answered.forEach(a => {
    push(a.pedido, 'relevo', `pidió permiso: ${a.resumen.replace(/^Bash: /, '').slice(0, 60)}`, 'warn')
    push(a.at, a.estado === 'vencido' ? 'nadie' : 'vos', a.estado === 'aprobado' ? 'aprobaste el permiso' : a.estado === 'vencido' ? 'el permiso venció' : 'rechazaste el permiso', a.estado === 'aprobado' ? 'ok' : 'warn')
  })
  permisos.forEach(p => push(p.at, 'relevo', `espera tu permiso: ${p.resumen.replace(/^Bash: /, '').slice(0, 60)}`, 'bad'))
  if (g?.ran_at) push(String(g.ran_at), 'gates', g.green ? (g.partial ? 'rápidos en verde · suite pendiente' : 'todo en verde') : 'en rojo', g.green ? (g.partial ? 'warn' : 'ok') : 'bad')
  reviews.forEach(r => push(r.at, r.agent, `informe${r.round > 1 ? ` ronda ${r.round}` : ''}: ${(r.verdict || `confianza ${r.conf}`).toLowerCase().replace(/_/g, ' ')}${obsText(r) ? ` · ${obsText(r)}` : ''}`, r.verdict.startsWith('APPROVED') ? 'ok' : 'warn'))
  aj.forEach(a => push(String(a.ts || ''), 'vos', a.ev === 'aceptar' ? `aceptaste${a.delegada ? ' (delegada)' : ''}` : `ajuste: ${String(a.texto || a.ev).slice(0, 60)}`, a.ev === 'aceptar' ? 'ok' : 'warn'))
  ev.sort((a, b) => a.t - b.t)

  const head = (await text($, `${root}/.git/HEAD`)).trim()
  const branch = head.startsWith('ref: refs/heads/') ? head.slice(16) : head.slice(0, 8)
  const touches = answered.filter(a => a.estado !== 'vencido').length + aj.length + hist.filter(h => h.siguiente === 'usuario').length
  const costUsd = hist.reduce((acc, h) => acc + (typeof h.cost_usd === 'number' ? h.cost_usd : 0), 0)
  const typical = await typicalCycle($, docs, req)

  return {
    root, req, status, objective: String(active?.d?.objective || ''),
    size: String(pre.size || ''), startedAt: String(pre.started_at || ''),
    relayRunning, relaySince, relay, handoffNext: String(hand?.siguiente || ''), handoffMotivo: String(hand?.motivo || ''),
    pending, gates, gatesAt: String(g?.ran_at || ''), gatesGreen: g ? !!g.green : null, gatesPartial: !!g?.partial,
    late: (g?.lecciones_tardias || []).map((x: string) => x.slice(0, 6)), lessons, sirvio, reviews, estado,
    accepted: aj.some(x => x.ev === 'aceptar'), orphan, mainCtx, relayCtx, permisos, permDir,
    events: ev.slice(-8), lessonList, branch, touches, costUsd, typical,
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
  if (s.handoffNext === 'revision' && !s.relayRunning) return ['warn', 'lista para revisar: tu sesión lanza los revisores']
  if (s.relayRunning) return ['run', `relevo · sesión ${s.relay.length + 1} trabajando`]
  if (s.gatesGreen === false) return ['bad', 'gates en rojo']
  return ['idle', s.estado[0]?.replace(/[*`]/g, '').slice(0, 90) || 'tu sesión trabaja el ciclo']
}
const COLOR: Record<Mood, string> = { bad: 'error', warn: 'warning', ok: 'success', run: 'text', idle: 'text' }

// barra de contexto: la marca del corte (workflow.corte_contexto, 500K por defecto) a 3/4 del ancho
function ctxBar(k: number, n: number): { on: string; off: string; tick: boolean; tail: string; color: string } {
  const top = mem.cut / 0.75
  const f = Math.round(Math.min(Math.max(k / top, 0), 1) * n), cut = Math.round(0.75 * n)
  const color = k >= mem.cut ? 'error' : k >= mem.cut * 0.75 ? 'warning' : 'text'
  if (f > cut) return { on: '█'.repeat(f), off: '░'.repeat(n - f), tick: false, tail: '', color }
  return { on: '█'.repeat(f), off: '░'.repeat(cut - f), tick: true, tail: '░'.repeat(n - cut - 1), color }
}

const mem = { answered: new Set<string>(), root: '.', cwd: '', diag: '', lastKey: '', lastMood: '', cut: CUT, cutCfg: 0, window: 1_000_000, model: '', ctx: {} as Record<string, number>, typical: {} as Record<string, number> }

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

// Responder un permiso del relevo. guai-azure GUAI-3964: el botón no dejó ni una respuesta (todas las escribió la
// sesión con --aprobar) y fallaba en silencio. Ahora: lo saca de la lista al instante, escribe la respuesta, y si
// el archivo no se puede escribir responde con el mismo script que usa la sesión; siempre dice qué pasó.
async function answerPerm($: E, s: Snap, id: string, decision: 'aprobar' | 'rechazar', siempre: boolean) {
  mem.answered.add(id)
  const abs = (p: string) => (p.startsWith('/') ? p : `${mem.cwd}/${p.replace(/^\.\/?/, '')}`)
  const what = decision === 'aprobar' ? (siempre ? 'aprobado y aprendido para este proyecto' : 'aprobado') : 'rechazado'
  try {
    await $.fs.write(abs(`${s.permDir}/${id}.respuesta.json`),
      JSON.stringify({ decision, nota: '', por: 'panel', at: new Date(await $.clock.now()).toISOString(), ...(siempre ? { siempre: true } : {}) }))
    $.ui.toast(`Permiso ${what}: el relevo sigue`)
  } catch (err) {
    try {
      const vault = `${$.plugin.root}/../..`
      const argv = ['python3', `${vault}/kuraka-relevo.py`, abs(s.root), '--req', s.req,
        decision === 'aprobar' ? '--aprobar' : '--rechazar', id, ...(siempre && decision === 'aprobar' ? ['--siempre'] : [])]
      const r = await $.process.run(argv, { timeoutMs: 20_000 })
      if (r.exitCode !== 0) throw new Error((r.stderr || r.stdout || `exit ${r.exitCode}`).slice(0, 200))
      $.ui.toast(`Permiso ${what} (por kuraka-relevo): el relevo sigue`)
    } catch (err2) {
      mem.answered.delete(id)
      $.ui.toast(`No pude responder el permiso: ${String((err as Error)?.message || err).slice(0, 120)} · ` +
        `${String((err2 as Error)?.message || err2).slice(0, 120)} — usá: kuraka relevo --req ${s.req} --aprobar ${id}`)
    }
  }
  await refresh($)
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
            {r.next === 'continuar' ? '✂ siguió en otra' : r.next === 'usuario' ? '⏸ te pidió algo' : r.next === 'revision' ? '🔎 a revisión' : r.next === 'listo' ? '✓ terminó' : r.next || 'sin marca'}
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

    const hm = (ms: number) => { const d = new Date(ms); return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` }
    const started = Date.parse(s.startedAt)
    const eta = s.typical && s.status === 'active' && Number.isFinite(started) ? started + s.typical * 60_000 : 0
    const active = s.status === 'active' || s.status === 'abriendo'
    const needsYou = s.permisos.length > 0 || s.handoffNext === 'usuario' || (s.pending.length > 0 && !s.relayRunning)
    const pct = Math.round((s.relayRunning ? s.relayCtx : ctx) / mem.cut * 100)
    const TONE: Record<string, string> = { ok: 'success', warn: 'warning', bad: 'error' }
    const Conn = ({ lit }: { lit: boolean }) => (
      <Box flexDirection="row" justifyContent="center">
        <Text color={lit ? 'text' : 'subtle'} dimColor={!lit}>{lit ? (f % 2 ? '┊' : '●') : '┊'}</Text>
      </Box>
    )

    // revisores: los cuatro de siempre, con su informe si existe
    const SLOTS: [string, string][] = [['code-reviewer', 'código'], ['security-reviewer', 'seguridad'],
      ['migration-reviewer', 'migración'], ['e2e-tester', 'recorrido']]
    const extra = s.reviews.filter(r => !SLOTS.some(([a]) => a === r.agent)).map(r => [r.agent, r.agent] as [string, string])
    const cards = [...SLOTS, ...extra].map(([agent, name]) => {
      const r = s.reviews.find(x => x.agent === agent)
      const v = r?.verdict || ''
      const ronda = r && r.round > 1 ? ` · r${r.round}` : ''
      const st = !r ? (s.relayRunning && s.gatesPartial ? ['pendiente', 'subtle'] : ['sin informe', 'subtle'])
        : !v.startsWith('APPROVED') && r.tracked && r.done >= r.tracked ? [`✓ cambios resueltos${ronda}`, 'success']
        : v.startsWith('APPROVED') ? [`✓ ${v === 'APPROVED' ? 'aprobado' : `aprobado con ${v.slice(14).toLowerCase().replace(/_/g, ' ').replace('notes', 'notas').replace('minor', 'menores')}`}${ronda}`, 'success']
        : v === 'CHANGES_REQUIRED' ? [`● pidió cambios${ronda}`, 'warning'] : v ? [`● ${v.toLowerCase().replace(/_/g, ' ')}${ronda}`, 'warning']
        : r.conf === 'LOW' ? ['● confianza baja', 'warning'] : ['● sin veredicto', 'warning']
      // lo que pidió y lo que va resuelto: verde cuando lo bloqueante está todo resuelto
      const total = r ? r.blocking + r.important + r.minor : 0
      const fix = r && r.tracked ? [`resueltas ${r.done}/${r.tracked}`, r.done >= r.tracked ? 'success' : 'warning']
        : r && (r.blocking + r.important) > 0 && !v.startsWith('APPROVED') ? ['sin anotar en el REQ', 'subtle'] : null
      return (
        <Box key={agent} borderStyle="round" borderColor={r && !v.startsWith('APPROVED') && !(r.tracked && r.done >= r.tracked) ? 'warning' : 'subtle'} paddingX={1} flexDirection="column" width={23} flexShrink={0}>
          {MASCOT.map(l => <Text key={`${agent}${l}`} color="#D97757" dimColor={!r}>{l}</Text>)}
          <Text bold dimColor={!r}>{name}</Text>
          <Text dimColor wrap="truncate-end">{agent}</Text>
          <Text color={st[1]} wrap="truncate-end">{st[0]}</Text>
          <Text dimColor={!total} wrap="truncate-end">{r ? (total ? obsText(r) : 'sin observaciones') : ' '}</Text>
          {fix ? <Text color={fix[1]} wrap="truncate-end">{fix[0]}</Text>
            : r?.conf ? <Text dimColor>confianza {r.conf.toLowerCase()}</Text> : <Text dimColor> </Text>}
        </Box>
      )
    })
    const asked = s.reviews.filter(r => !r.verdict.startsWith('APPROVED') && !(r.tracked && r.done >= r.tracked)).length
    const tracked = s.reviews.reduce((a, r) => a + r.tracked, 0)
    const done = s.reviews.reduce((a, r) => a + r.done, 0)

    const band = needsYou
      ? { c: 'error', t: '⏸ TE NECESITA', d: s.permisos.length ? 'aprobá o rechazá el permiso de arriba' : 'respondé la pregunta de arriba' }
      : s.status !== 'active' && s.status !== 'abriendo' ? { c: 'success', t: '■ CICLO CERRADO', d: s.accepted ? 'aceptado y respaldado en el vault' : 'cerrado' }
      : s.handoffNext === 'listo' ? { c: 'success', t: '✔ LISTO PARA VALIDAR', d: 'gates en verde y revisión aplicada: recorré los escenarios' }
      : s.relayRunning ? { c: 'text', t: `${SP[f % 10]} EL RELEVO TRABAJA · SESIÓN ${s.relay.length + 1}`, d: 'no necesitás hacer nada' }
      : { c: 'text', t: '✻ TU SESIÓN TRABAJA EL CICLO', d: s.estado[0]?.replace(/[*`]/g, '').slice(0, 90) || '' }

    return (
      <Box flexDirection="column" paddingX={1}>
        <Box flexDirection="row" justifyContent="space-between">
          <Text bold>KURAKA · {short(s.req).toUpperCase()}</Text>
          <Text>
            <Text color="success">■</Text><Text dimColor> bien  </Text><Text color="warning">■</Text><Text dimColor> atención  </Text>
            <Text color="error">■</Text><Text dimColor> te necesita</Text>
          </Text>
        </Box>
        <Box flexDirection="row" justifyContent="space-between" marginTop={1}>
          <Text color={COLOR[m]} bold inverse={m === 'bad'} wrap="truncate-end">{m === 'run' ? SP[f % 10] : '●'} {t}</Text>
          <Text dimColor>{eta ? `fin ~${hm(eta)} · ` : ''}{s.size ? `tamaño ${s.size} · ` : ''}{mins(since(s.startedAt, now))}</Text>
        </Box>

        {s.permisos.length > 0 && (
          <Box {...boxP} borderColor="error" marginTop={1}>
            <Text bold color="error">⏸ EL RELEVO ESPERA TU PERMISO</Text>
            {s.permisos.map((p, k) => (
              <Box flexDirection="column" key={p.id} marginTop={k ? 1 : 0}>
                <Text wrap="wrap">{p.resumen.replace(/\/[^ ]*\/(\.claude\/)/, '$1')}</Text>
                {p.detalle.split('\n').slice(0, 6).map((l, j) => (
                  <Text key={`${p.id}-${j}`} dimColor wrap="truncate-end">{l}</Text>
                ))}
                <Box flexDirection="row" gap={2}>
                  <Button key={`ok-${p.id}`} label="Aprobar" variant="primary" hotkey={k === 0 ? 'a' : undefined}
                    onPress={() => answerPerm($, s, p.id, 'aprobar', false)} />
                  <Button key={`always-${p.id}`} label="Aprobar siempre" hotkey={k === 0 ? 's' : undefined}
                    onPress={() => answerPerm($, s, p.id, 'aprobar', true)} />
                  <Button key={`no-${p.id}`} label="Rechazar" hotkey={k === 0 ? 'r' : undefined}
                    onPress={() => answerPerm($, s, p.id, 'rechazar', false)} />
                </Box>
              </Box>
            ))}
            <Text dimColor>teclas a / s / r · o desde tu sesión: kuraka relevo --req {s.req} --aprobar ultimo [--siempre]</Text>
          </Box>
        )}

        <Box flexDirection="row" marginTop={1}>
          <Box {...boxP} borderColor={s.relayRunning || !active ? 'subtle' : 'text'} flexGrow={1}>
            <Box flexDirection="row" gap={2}>
              <Box flexDirection="column">{MASCOT.map(l => <Text color="#D97757" key={l}>{l}</Text>)}</Box>
              <Box flexDirection="column" flexShrink={1}>
                <Text bold>✻ CLAUDE · TU SESIÓN</Text>
                <Text dimColor={s.relayRunning}>{s.relayRunning ? 'esperando al relevo · sin gastar' : 'dirige · reparte · valida'}</Text>
                <Box flexDirection="row" gap={1}>
                  <Bar k={ctx} />
                  <Text dimColor>{Math.round(ctx / 1000)}K</Text>
                </Box>
                <Text dimColor>modo directo{s.size ? ` · tamaño ${s.size}` : ''}</Text>
              </Box>
            </Box>
          </Box>
        </Box>

        <Conn lit={s.relayRunning} />
        <Box {...boxP} borderColor={s.relayRunning ? 'text' : 'subtle'}>
          <Box flexDirection="row" justifyContent="space-between">
            <Text bold>RELEVO · SESIONES <Text dimColor>· cada una con contexto limpio</Text></Text>
            <Text dimColor>{s.costUsd ? `US$ ${s.costUsd.toFixed(2)} estimado · cuota del plan` : ''}</Text>
          </Box>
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

        <Conn lit={s.relayRunning && !s.gatesGreen} />
        <Box {...boxP} borderColor={s.gatesGreen === false ? 'error' : 'subtle'}>
          <Box flexDirection="row" justifyContent="space-between">
            <Text bold>GATES</Text>
            <Text color={s.gatesGreen ? (s.gatesPartial ? 'warning' : 'success') : s.gatesGreen === false ? 'error' : 'subtle'}>
              {s.gatesGreen === null ? 'sin correr' : s.gatesGreen ? (s.gatesPartial ? 'rápidos en verde · suite pendiente' : 'verde') : 'rojo'}
            </Text>
          </Box>
          <Box flexDirection="row" gap={3}>
            <Box flexDirection="column" flexGrow={1}>{gateRows.length ? gateRows : <Text dimColor>todavía no corrieron</Text>}</Box>
            <Box flexDirection="column" width={30} flexShrink={0}>
              <Text bold>LECCIONES · {s.lessons}</Text>
              {s.late.map(l => <Text key={`late${l}`} color="warning" inverse> 📌 {l} activada por el código </Text>)}
              {s.lessonList.filter(l => !s.late.some(x => l.startsWith(x))).slice(0, 5).map(l => (
                <Text key={l} dimColor wrap="truncate-end">§ {l.replace(/^(LL-\d+)-/, '$1 ')}</Text>
              ))}
              {s.lessonList.length > 5 + s.late.length && <Text dimColor>… y {s.lessonList.length - 5 - s.late.length} más</Text>}
              {s.sirvio.length > 0 && <Text color="success" wrap="wrap">sirvieron: {s.sirvio.join(' · ')}</Text>}
            </Box>
          </Box>
        </Box>

        <Conn lit={s.relayRunning && s.gatesPartial && s.reviews.length < 4} />
        <Box {...boxP}>
          <Box flexDirection="row" justifyContent="space-between">
            <Text bold>REVISORES · {s.reviews.length ? `${s.reviews.length} entregaron${asked ? ` · ${asked} con cambios abiertos` : ' · en verde'}${tracked ? ` · ${done}/${tracked} resueltas en el ciclo` : ''}` : 'todavía no'}</Text>
            <Text dimColor>en paralelo, sobre el diff</Text>
          </Box>
          <Box flexDirection="row" flexWrap="wrap" gap={1}>{cards}</Box>
        </Box>

        {s.pending.length > 0 && (
          <Box {...boxP} borderColor={s.relayRunning ? 'warning' : 'error'} marginTop={1}>
            <Text bold color={s.relayRunning ? 'warning' : 'error'}>{s.relayRunning ? '● PARA VOS · EL RELEVO SIGUE' : '⏸ TE NECESITA'}</Text>
            {s.pending.slice(0, 4).map(p => <Text key={p} wrap="wrap">› {p}</Text>)}
            <Text dimColor>respondé en la conversación; la respuesta queda textual en el REQ</Text>
          </Box>
        )}

        <Conn lit={needsYou} />
        <Box {...boxP} borderColor={band.c === 'text' ? 'subtle' : band.c}>
          <Text bold color={band.c}>{band.t}</Text>
          {band.d ? <Text dimColor wrap="truncate-end">{band.d}</Text> : null}
        </Box>

        <Box flexDirection="column" marginTop={1}>
          <Text dimColor>registro del ciclo</Text>
          {s.events.map((x, k) => (
            <Box flexDirection="row" gap={1} key={`ev${k}`}>
              <Cell w={5} dimColor>{hm(x.t)}</Cell>
              <Cell w={18} color={x.who === 'vos' ? undefined : undefined} bold={x.who === 'vos'} dimColor={x.who !== 'vos'}>{x.who}</Cell>
              <Box flexShrink={1}><Text wrap="truncate-end" color={TONE[x.tone]}>{x.what}</Text></Box>
            </Box>
          ))}
        </Box>

        <Box flexDirection="row" gap={2} marginTop={1}>
          <Text color="success">{(s.root === '.' ? mem.cwd : s.root).split('/').pop()}</Text>
          {s.branch ? <Text dimColor>{s.branch}</Text> : null}
          <Text>✻ {s.relayRunning ? `relevo s${s.relay.length + 1}` : 'tu sesión'}</Text>
          <Text color={pct >= 100 ? 'error' : pct >= 73 ? 'warning' : undefined} dimColor={pct < 73}>
            contexto {Math.round((s.relayRunning ? s.relayCtx : ctx) / 1000)}K de {Math.round(mem.cut / 1000)}K ({pct}%){mem.model ? ` · ${mem.model.replace(/^claude-/, '')} ${Math.round(mem.window / 1000)}K` : ''}
          </Text>
          <Text dimColor>⏱ {mins(since(s.startedAt, now))}</Text>
          <Text dimColor>te necesitó {s.touches} {s.touches === 1 ? 'vez' : 'veces'}</Text>
        </Box>
      </Box>
    )
  })
}
