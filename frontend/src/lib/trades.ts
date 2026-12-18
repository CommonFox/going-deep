/** Pure logic behind `/trades`: the trade carried in the URL query, the deadline line, positional
 * strength chips, and the translation from the exports (`trade_inputs`, `league_rosters`,
 * `trade_value`, `optimal_lineup`) into the input `tradeEval.ts` scores.
 *
 * Every number is shown unweighted and signed, with no win or lose label (roadmap #136): the
 * regular-season and playoff changes stay two numbers, and the page never combines them. */

import { fillLineup, type Player } from './lineupFill'
import type { SideResult, TradeInput } from './tradeEval'
import type { WeeklyPlayerContextRow } from './fixtures'

const SKILL_POSITIONS = ['QB', 'RB', 'WR', 'TE']

export interface TradePlayerRow {
  player_id: string | null
  platform_player_id: string | null
  player_name: string
  position: string
  team_id: number | null
  status: string
  points: (number | null)[]
  injury_status?: string | null
  injury_status_source?: string | null
  /** Weeks with no projection that are neither a bye nor an Out/IR zero; the evaluator flags them. */
  unprojected_weeks?: number[]
}

export interface TradeLimits {
  active_slots: number
  reserve_slots: number
  trade_deadline_week: number | null
  trade_deadline_date: string | null
}

export interface TradeInputsFile {
  league_key: string
  season: number
  week: number
  weeks: number[]
  limits: TradeLimits
  players: TradePlayerRow[]
}

export interface LeagueRosterRow {
  team_id: number
  team_name: string
  is_mine: boolean
  position: string
  status: string
  player_id: string | null
}

export interface TeamStrengthRow {
  team_id: number
  position: string
  rank: number
}

export interface TradeSelection {
  teamId: number | null
  give: string[]
  get: string[]
  myDrop: string | null
  theirDrop: string | null
  myFa: string | null
  theirFa: string | null
}

const list = (value: string | null) => (value ?? '').split(',').filter(Boolean)

/** The trade as a query string: `with` (team id), `give`, `get` (comma-separated player ids),
 * `drop` and `fa` for my side, `theirDrop` and `theirFa` for the partner's. */
export function parseTrade(search: string): TradeSelection {
  const params = new URLSearchParams(search)
  const team = Number(params.get('with'))
  return {
    teamId: params.get('with') && Number.isInteger(team) ? team : null,
    give: list(params.get('give')),
    get: list(params.get('get')),
    myDrop: params.get('drop') || null,
    theirDrop: params.get('theirDrop') || null,
    myFa: params.get('fa') || null,
    theirFa: params.get('theirFa') || null,
  }
}

export function tradeSearch(selection: TradeSelection): string {
  const params = new URLSearchParams()
  if (selection.teamId !== null) params.set('with', String(selection.teamId))
  if (selection.give.length) params.set('give', selection.give.join(','))
  if (selection.get.length) params.set('get', selection.get.join(','))
  if (selection.myDrop) params.set('drop', selection.myDrop)
  if (selection.theirDrop) params.set('theirDrop', selection.theirDrop)
  if (selection.myFa) params.set('fa', selection.myFa)
  if (selection.theirFa) params.set('theirFa', selection.theirFa)
  const text = params.toString().replaceAll('%2C', ',')
  return text ? `?${text}` : ''
}

const MINUS = '−'

/** A change with its sign and one decimal; a change that rounds to zero carries no sign. */
export function signed(value: number | null | undefined): string {
  if (value == null) return '—'
  const text = Math.abs(value).toFixed(1)
  if (Number(text) === 0) return '0.0'
  return `${value < 0 ? MINUS : '+'}${text}`
}

/** Top quarter of the league tints good, bottom quarter bad; a league under four teams has no
 * quarter to tint. */
export function rankTint(rank: number, teamCount: number): 'good' | 'bad' | null {
  const quarter = Math.floor(teamCount / 4)
  if (rank <= quarter) return 'good'
  if (rank > teamCount - quarter) return 'bad'
  return null
}

export function strengthChips(rows: TeamStrengthRow[], teamId: number) {
  const teamCount = new Set(rows.map((row) => row.team_id)).size
  return SKILL_POSITIONS.flatMap((position) => {
    const row = rows.find((candidate) => candidate.team_id === teamId && candidate.position === position)
    return row ? [{ position, rank: row.rank, tint: rankTint(row.rank, teamCount) }] : []
  })
}

export function teamsOf(rows: LeagueRosterRow[]) {
  const seen = new Map<number, { team_id: number; team_name: string; is_mine: boolean }>()
  for (const row of rows) {
    if (!seen.has(row.team_id)) seen.set(row.team_id, { team_id: row.team_id, team_name: row.team_name, is_mine: row.is_mine })
  }
  return [...seen.values()].sort((a, b) => a.team_id - b.team_id)
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
}

export function deadlineLine({ weeks, week, limits, today }: {
  weeks: number[]
  week: number
  limits: TradeLimits
  today: Date
}): { text: string; passed: boolean; seasonOver: boolean } {
  if (weeks.length === 0) return { text: 'No weeks are left this season.', passed: false, seasonOver: true }
  const prefix = `Week ${week} · `
  const afterwards = 'The calculator still works for what-ifs.'
  if (limits.trade_deadline_week !== null) {
    const passed = week > limits.trade_deadline_week
    const text = passed
      ? `Trade deadline passed (week ${limits.trade_deadline_week}). ${afterwards}`
      : `Trade deadline: week ${limits.trade_deadline_week}`
    return { text: prefix + text, passed, seasonOver: false }
  }
  if (limits.trade_deadline_date !== null) {
    const passed = today.getTime() > new Date(limits.trade_deadline_date).getTime()
    const date = formatDate(limits.trade_deadline_date)
    const text = passed ? `Trade deadline passed (${date}). ${afterwards}` : `Trade deadline: ${date}`
    return { text: prefix + text, passed, seasonOver: false }
  }
  return { text: `${prefix}No trade deadline set`, passed: false, seasonOver: false }
}

/** The league's skill lineup slots, read off `optimal_lineup`'s slot names (`RB1`, `FLEX1`, ...).
 * The trade export carries roster limits but not slots, and the lineup file is how the SPA already
 * learns them. */
export function slotsFromLineup(rows: { slot: string }[]): { slots: Record<string, number>; flex: number; superflex: number } {
  const slots: Record<string, number> = {}
  let flex = 0
  let superflex = 0
  for (const { slot } of rows) {
    const name = slot.replace(/\d+$/, '')
    if (name === 'FLEX') flex += 1
    else if (name === 'SUPERFLEX') superflex += 1
    else if (SKILL_POSITIONS.includes(name)) slots[name] = (slots[name] ?? 0) + 1
  }
  return { slots, flex, superflex }
}

/** A team's tradeable roster: active skill players with a warehouse id. Reserve players cannot
 * start, so they are neither scored nor tradeable here. */
function teamRoster(file: TradeInputsFile, teamId: number): string[] {
  return file.players
    .filter((p) => p.team_id === teamId && p.status === 'active' && p.player_id !== null)
    .map((p) => p.player_id as string)
}

/** Roster limit in the evaluator's terms: the league's active spots less every active player the
 * evaluator does not carry, namely kickers, defenses and skill players with no id. */
function teamLimit(file: TradeInputsFile, leagueRows: LeagueRosterRow[], teamId: number): number {
  const nonSkill = leagueRows.filter(
    (row) => row.team_id === teamId && row.status === 'active' && !SKILL_POSITIONS.includes(row.position),
  ).length
  const unresolved = file.players.filter((p) => p.team_id === teamId && p.status === 'active' && p.player_id === null).length
  return file.limits.active_slots - nonSkill - unresolved
}

export function buildTradeInput({
  file, leagueRows, values, slots, flex, superflex, mine, other, give, get, myDrop = null, theirDrop = null, myFa = null, theirFa = null,
}: {
  file: TradeInputsFile
  leagueRows: LeagueRosterRow[]
  values: Map<string, number>
  slots: Record<string, number>
  flex: number
  superflex: number
  mine: number
  other: number
  give: string[]
  get: string[]
  myDrop?: string | null
  theirDrop?: string | null
  myFa?: string | null
  theirFa?: string | null
}): TradeInput {
  const players: TradeInput['players'] = {}
  const projections: TradeInput['projections'] = {}
  for (const row of file.players) {
    if (row.player_id === null) continue
    players[row.player_id] = {
      position: row.position,
      trade_value: values.get(row.player_id) ?? 0,
      ...(row.unprojected_weeks?.length ? { unprojected_weeks: row.unprojected_weeks } : {}),
    }
    const byWeek: Record<string, number> = {}
    file.weeks.forEach((week, index) => {
      const points = row.points[index]
      if (points != null) byWeek[String(week)] = points
    })
    projections[row.player_id] = byWeek
  }
  return {
    teams: {
      me: { roster: teamRoster(file, mine), limit: teamLimit(file, leagueRows, mine) },
      them: { roster: teamRoster(file, other), limit: teamLimit(file, leagueRows, other) },
    },
    players,
    projections,
    weeks: file.weeks,
    slots,
    flex,
    superflex,
    package: {
      me: { gives: give, drop: myDrop, free_agent: myFa },
      them: { gives: get, drop: theirDrop, free_agent: theirFa },
    },
  }
}

export function dropChoices(roster: string[], gives: string[]): string[] {
  return roster.filter((id) => !gives.includes(id))
}

export function canAddFreeAgent(
  team: { roster: string[]; limit: number }, gives: string[], received: string[], drop: string | null,
): boolean {
  return team.roster.length - gives.length + received.length - (drop ? 1 : 0) < team.limit
}

export function afterRoster(roster: string[], gives: string[], received: string[], dropped: string[], freeAgent: string | null): string[] {
  const kept = roster.filter((id) => !gives.includes(id) && !dropped.includes(id))
  return [...kept, ...received.filter((id) => !dropped.includes(id)), ...(freeAgent ? [freeAgent] : [])]
}

export function weeklyChanges(side: SideResult): { week: number; change: number }[] {
  return Object.keys(side.after)
    .map(Number)
    .sort((a, b) => a - b)
    .map((week) => ({ week, change: side.after[week] - side.before[week] }))
}

/** Bar height as a fraction of the largest change drawn: signed, so a negative week points down. */
export function barFraction(change: number, largest: number): number {
  return largest === 0 ? 0 : change / largest
}

export function lineupRows(
  input: TradeInput, roster: string[], week: number,
): { slot: string; player_id: string | null; points: number | null }[] {
  const pool: Player[] = roster
    .filter((id) => String(week) in (input.projections[id] ?? {}))
    .map((id) => [id, input.players[id].position, input.projections[id][String(week)]] as const)
  const { assignment } = fillLineup(pool, input.slots, input.flex, input.superflex)
  return Object.entries(assignment).map(([slot, playerId]) => ({
    slot,
    player_id: playerId,
    points: playerId === null ? null : input.projections[playerId][String(week)],
  }))
}

type RoleTrend = Pick<WeeklyPlayerContextRow, 'role_snap_share_delta' | 'role_target_share_delta' | 'role_carries_share_delta'>

function points(value: number | null | undefined): string {
  if (value == null) return '—'
  const text = Math.abs(value * 100).toFixed(1)
  return `${Number(text) === 0 ? '' : value < 0 ? MINUS : '+'}${text}pp`
}

export function roleTrendText(row: Partial<RoleTrend> | undefined): string {
  return `Snaps ${points(row?.role_snap_share_delta)} · Targets ${points(row?.role_target_share_delta)} · Carries ${points(row?.role_carries_share_delta)}`
}

const one = (value: number | null | undefined) => (value == null ? '—' : value.toFixed(1))

export function playerLine(
  row: TradePlayerRow,
  value: { team: string | null; ros_points: number | null; trade_value: number | null } | undefined,
  context: Partial<RoleTrend> | undefined,
) {
  return {
    player_id: row.player_id,
    name: row.player_name,
    position: row.position,
    team: value?.team ?? null,
    rosPoints: one(value?.ros_points),
    tradeValue: one(value?.trade_value),
    injury: row.injury_status ?? null,
    roleTrend: roleTrendText(context),
  }
}

/** The line under a side's totals naming players nobody projected for a scored week, or null. */
export function unprojectedNote(
  entries: { player_id: string; weeks: number[] }[], name: (id: string) => string,
): string | null {
  if (entries.length === 0) return null
  const parts = entries.map(
    (entry) => `${name(entry.player_id)} (${entry.weeks.length === 1 ? 'week' : 'weeks'} ${entry.weeks.join(', ')})`,
  )
  return `Not projected, so missing from these totals (not counted as 0): ${parts.join(', ')}`
}
