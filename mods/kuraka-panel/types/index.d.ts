export type GateRow = { name: string; exit: number | null; seconds: number; note: string }
export type RelayRow = { n: number; minutes: number; cost: number | null; next: string; motivo: string; ctx: number }
export type ReviewRow = { agent: string; verdict: string; conf: string; at: number; round: number
  blocking: number; important: number; minor: number; done: number; tracked: number }
export type LogRow = { t: number; who: string; what: string; tone: string }
export type PermRow = { id: string; resumen: string; detalle: string; at: string }

export type Snap = {
  root: string
  req: string
  status: string
  objective: string
  size: string
  startedAt: string
  relayRunning: boolean
  relaySince: number
  relay: RelayRow[]
  handoffNext: string
  handoffMotivo: string
  pending: string[]
  gates: GateRow[]
  gatesAt: string
  gatesGreen: boolean | null
  gatesPartial: boolean
  late: string[]
  lessons: number
  sirvio: string[]
  reviews: ReviewRow[]
  estado: string[]
  accepted: boolean
  orphan: string
  mainCtx: number
  relayCtx: number
  permisos: PermRow[]
  permDir: string
  events: LogRow[]
  lessonList: string[]
  branch: string
  touches: number
  costUsd: number
  typical: number
}

declare module 'claude-code' {
  interface PluginState {
    'kuraka-panel': { snap: Shaped<Snap | null>; frame: number }
  }
}
