/** TypeScript twin of `src/gold/trade_eval.py`, line for line; both are held to the hand-typed
 * cases in `tests/fixtures/trade_eval_cases.json`. See the Python module's docstring for the rules
 * (bye weeks, regular vs playoff weeks never weighted, automatic and named drops, free agent).
 * Field names stay snake_case so the shared JSON passes through untouched. */
import { fillLineup, type Player } from './lineupFill'

const LAST_REGULAR_WEEK = 14
const LAST_PLAYOFF_WEEK = 17

/** `unprojected_weeks`: weeks with no projection and no bye or Out/IR reason (see the Python twin). */
export type PlayerInfo = { position: string; trade_value: number; unprojected_weeks?: number[] }
/** `roster` and `limit` count the same players: with a skill-only roster, `limit` is the league's
 * active limit minus the kickers, defenses and punters the team keeps. */
export type Team = { roster: string[]; limit: number }
export type SidePackage = { gives: string[]; drop: string | null; free_agent: string | null }

export type TradeInput = {
  teams: Record<string, Team>
  players: Record<string, PlayerInfo>
  /** player_id -> week -> points; a week is absent when he cannot play it. */
  projections: Record<string, Record<string, number>>
  weeks: number[]
  slots: Record<string, number>
  flex: number
  superflex: number
  package: Record<string, SidePackage>
}

export type SideResult = {
  before: Record<number, number>
  after: Record<number, number>
  regular_change: number
  playoff_change: number
  trade_value_change: number
  dropped: string[]
  unprojected: { player_id: string; weeks: number[] }[]
}

function afterRoster(
  team: Team, pkg: SidePackage, received: string[], players: Record<string, PlayerInfo>,
): { roster: string[]; dropped: string[] } {
  const unknown = pkg.gives.filter((id) => !team.roster.includes(id))
  if (unknown.length) throw new Error(`cannot give players not on the roster: ${unknown}`)
  let roster = team.roster.filter((id) => !pkg.gives.includes(id))
  roster = [...roster, ...received]
  const dropped: string[] = []
  if (pkg.drop !== null) {
    if (!roster.includes(pkg.drop)) throw new Error(`named drop ${pkg.drop} is not on the roster after the trade`)
    roster = roster.filter((id) => id !== pkg.drop)
    dropped.push(pkg.drop)
  }
  if (pkg.free_agent !== null) {
    if (roster.length >= team.limit) throw new Error('a free agent needs an open roster spot')
    roster.push(pkg.free_agent)
  }
  const protectedIds = new Set([...received, ...(pkg.free_agent ? [pkg.free_agent] : [])])
  while (roster.length > team.limit) {
    const candidates = roster.filter((id) => !protectedIds.has(id))
    if (!candidates.length) throw new Error('over the roster limit with no player left to drop')
    // Lowest trade_value; ties break on player_id, as the Python twin does.
    const lowest = candidates.reduce((a, b) => {
      const diff = players[a].trade_value - players[b].trade_value
      return diff < 0 || (diff === 0 && a < b) ? a : b
    })
    roster = roster.filter((id) => id !== lowest)
    dropped.push(lowest)
  }
  return { roster, dropped }
}

const FLEX_POSITIONS = ['RB', 'WR', 'TE']

/** The positions a slot label ("RB1", "FLEX2", "SUPERFLEX1") can seat. */
function eligible(slot: string): string[] {
  const label = slot.replace(/\d+$/, '')
  if (label === 'FLEX') return FLEX_POSITIONS
  if (label === 'SUPERFLEX') return [...FLEX_POSITIONS, 'QB']
  return [label]
}

/** Per week, the lineup's points and the positions its open slots could still seat. */
function fillWeeks(roster: string[], input: TradeInput) {
  const points: Record<number, number> = {}
  const open: Record<number, Set<string>> = {}
  for (const week of input.weeks) {
    const pool: Player[] = roster
      .filter((id) => String(week) in (input.projections[id] ?? {}))
      .map((id) => [id, input.players[id].position, input.projections[id][String(week)]] as const)
    const { assignment, total } = fillLineup(pool, input.slots, input.flex, input.superflex)
    points[week] = total
    open[week] = new Set(
      Object.entries(assignment).filter(([, id]) => id === null).flatMap(([slot]) => eligible(slot)),
    )
  }
  return { points, open }
}

/** Players with an unexplained missing week where their roster's lineup has an open slot they
 * could fill (see the Python twin). */
function unprojected(
  rosters: { roster: string[]; open: Record<number, Set<string>> }[],
  players: Record<string, PlayerInfo>, weeks: number[],
): { player_id: string; weeks: number[] }[] {
  const found = new Map<string, Set<number>>()
  for (const { roster, open } of rosters) {
    for (const id of roster) {
      for (const week of players[id].unprojected_weeks ?? []) {
        if (weeks.includes(week) && open[week].has(players[id].position)) {
          found.set(id, (found.get(id) ?? new Set()).add(week))
        }
      }
    }
  }
  return [...found.keys()].sort().map((id) => ({ player_id: id, weeks: [...found.get(id)!].sort((a, b) => a - b) }))
}

function sumWeeks(change: Record<number, number>, first: number, last: number): number {
  let total = 0
  for (const [week, value] of Object.entries(change)) if (Number(week) >= first && Number(week) <= last) total += value
  return total
}

export function evaluateTrade(input: TradeInput): Record<string, SideResult> {
  if (input.weeks.some((week) => week > LAST_PLAYOFF_WEEK)) throw new Error(`weeks run through ${LAST_PLAYOFF_WEEK}`)
  const sides = Object.keys(input.teams)
  const value = (roster: string[]) => roster.reduce((sum, id) => sum + input.players[id].trade_value, 0)
  const result: Record<string, SideResult> = {}
  for (const side of sides) {
    const other = sides.find((s) => s !== side)!
    const received = [...input.package[other].gives]
    const { roster, dropped } = afterRoster(input.teams[side], input.package[side], received, input.players)
    const { points: before, open: beforeOpen } = fillWeeks(input.teams[side].roster, input)
    const { points: after, open: afterOpen } = fillWeeks(roster, input)
    const change: Record<number, number> = {}
    for (const week of input.weeks) change[week] = after[week] - before[week]
    result[side] = {
      before,
      after,
      regular_change: sumWeeks(change, 1, LAST_REGULAR_WEEK),
      playoff_change: sumWeeks(change, LAST_REGULAR_WEEK + 1, LAST_PLAYOFF_WEEK),
      trade_value_change: value(roster) - value(input.teams[side].roster),
      dropped,
      unprojected: unprojected(
        [{ roster: input.teams[side].roster, open: beforeOpen }, { roster, open: afterOpen }],
        input.players, input.weeks,
      ),
    }
  }
  return result
}
