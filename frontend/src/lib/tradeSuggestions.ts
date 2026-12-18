/** Pure logic behind the Trades page's Suggested trades and Targets tabs: the `trade_suggestions`
 * export's two lists merged across partners, the filters, the two-rows-per-player cap with the
 * rest folded under "more like this", the Targets table and the link that opens a package in the
 * calculator. Every change stays two signed numbers, regular season and playoffs, as in
 * `trades.ts` (roadmap #136). */

import { tradeSearch } from './trades'

export interface SuggestionSide {
  regular_change: number
  playoff_change: number
  trade_value_change: number
  dropped: string[]
}

export interface Package {
  rank: number
  give: string[]
  get: string[]
  mine: SuggestionSide
  theirs: SuggestionSide
}

export interface SuggestionOpponent {
  team_id: number
  team_name: string
  both_gain_total: number
  best_for_me_total: number
  both_gain: Package[]
  best_for_me: Package[]
}

export interface SuggestionsFile {
  league_key: string
  season: number
  week: number
  depth: number
  opponents: SuggestionOpponent[]
}

export type ListKey = 'both_gain' | 'best_for_me'
export type Shape = 'any' | '1-1' | '2-1' | '1-2' | '2-2'

export interface PlayerFacts {
  name: string
  position: string
  trade_value: number | null
}

export interface Row {
  teamId: number
  teamName: string
  pkg: Package
}

export interface Filters {
  teamId: number | null
  shape: Shape
  position: string | null
  target: string | null
}

export interface SuggestionsState {
  filters: Filters
  protectedIds: Set<string>
}

export const initialSuggestionsState: SuggestionsState = {
  filters: { teamId: null, shape: 'any', position: null, target: null },
  protectedIds: new Set(),
}

/** Most rows shown per player received; further rows for the same player fold under one of them. */
export const ROWS_PER_PLAYER = 2

const POSITIONS = ['QB', 'RB', 'WR', 'TE']

const total = (side: SuggestionSide) => side.regular_change + side.playoff_change

/** The ordering the export ranks by (see `rank_packages` in `src/gold/trade_suggestions.py`), used
 * to merge lists whose ranks are per partner: the smaller of the two totals for Both gain, my
 * total for Best for me. Ties fall to the other side's total. */
function sortKey(list: ListKey, pkg: Package): [number, number] {
  const mine = total(pkg.mine)
  const theirs = total(pkg.theirs)
  return list === 'both_gain' ? [Math.min(mine, theirs), mine] : [mine, theirs]
}

export function rowsOf(file: SuggestionsFile, list: ListKey): Row[] {
  const rows = file.opponents.flatMap((opponent) =>
    opponent[list].map((pkg) => ({ teamId: opponent.team_id, teamName: opponent.team_name, pkg })),
  )
  return rows.sort((a, b) => {
    const [a1, a2] = sortKey(list, a.pkg)
    const [b1, b2] = sortKey(list, b.pkg)
    return b1 - a1 || b2 - a2 || a.teamId - b.teamId || a.pkg.rank - b.pkg.rank
  })
}

export function shapeOf(pkg: Package): Exclude<Shape, 'any'> {
  return `${Math.min(pkg.give.length, 2)}-${Math.min(pkg.get.length, 2)}` as Exclude<Shape, 'any'>
}

export function filterRows(
  rows: Row[],
  filters: Filters,
  players: Map<string, PlayerFacts>,
  protectedIds: ReadonlySet<string>,
): Row[] {
  return rows.filter(({ teamId, pkg }) =>
    (filters.teamId === null || teamId === filters.teamId)
    && (filters.shape === 'any' || shapeOf(pkg) === filters.shape)
    && (filters.position === null || pkg.get.some((id) => players.get(id)?.position === filters.position))
    && (filters.target === null || pkg.get.includes(filters.target))
    && !pkg.give.some((id) => protectedIds.has(id)),
  )
}

export function toggleProtected(current: ReadonlySet<string>, id: string): Set<string> {
  const next = new Set(current)
  if (!next.delete(id)) next.add(id)
  return next
}

export function filterOptions(file: SuggestionsFile, players: Map<string, PlayerFacts>) {
  const received = new Set(
    file.opponents.flatMap((o) => [...o.both_gain, ...o.best_for_me].flatMap((pkg) => pkg.get)),
  )
  const positions = new Set([...received].map((id) => players.get(id)?.position))
  return {
    teams: file.opponents.map((o) => ({ team_id: o.team_id, team_name: o.team_name })).sort((a, b) => a.team_id - b.team_id),
    positions: POSITIONS.filter((position) => positions.has(position)),
    targets: [...received]
      .map((player_id) => ({ player_id, name: players.get(player_id)?.name ?? player_id }))
      .sort((a, b) => a.name.localeCompare(b.name) || a.player_id.localeCompare(b.player_id)),
  }
}

export interface Group {
  row: Row
  more: Row[]
}

/** Shows a row unless a player it brings in is already in `ROWS_PER_PLAYER` shown rows, as
 * thefantasyfootballadvice.com caps repeats; a held-back row folds under the latest shown row
 * that brings in the player that capped it. Order is kept. */
export function groupRows(rows: Row[]): Group[] {
  const groups: Group[] = []
  const shownFor = new Map<string, Group[]>()
  for (const row of rows) {
    const capping = row.pkg.get.find((id) => (shownFor.get(id)?.length ?? 0) >= ROWS_PER_PLAYER)
    if (capping === undefined) {
      const group = { row, more: [] }
      groups.push(group)
      for (const id of row.pkg.get) shownFor.set(id, [...(shownFor.get(id) ?? []), group])
    } else {
      const holders = shownFor.get(capping) as Group[]
      holders[holders.length - 1].more.push(row)
    }
  }
  return groups
}

export interface TargetRow {
  rank: number
  player_id: string
  name: string
  position: string
  trade_value: number | null
  owner: string
  regular_change: number
  playoff_change: number
}

/** One row per player brought in by any of `rows`, ranked by trade value (unpriced last). The
 * change is the package bringing him in with the best total for my lineup; that package's two
 * numbers are shown apart, never summed for display. */
export function targetRows(rows: Row[], players: Map<string, PlayerFacts>): TargetRow[] {
  const best = new Map<string, { row: Row; total: number }>()
  for (const row of rows) {
    const mine = total(row.pkg.mine)
    for (const id of row.pkg.get) {
      const held = best.get(id)
      if (!held || mine > held.total) best.set(id, { row, total: mine })
    }
  }
  const unranked = [...best].map(([player_id, { row }]) => {
    const facts = players.get(player_id)
    return {
      player_id,
      name: facts?.name ?? player_id,
      position: facts?.position ?? '—',
      trade_value: facts?.trade_value ?? null,
      owner: row.teamName,
      regular_change: row.pkg.mine.regular_change,
      playoff_change: row.pkg.mine.playoff_change,
    }
  })
  unranked.sort((a, b) =>
    (b.trade_value ?? -Infinity) - (a.trade_value ?? -Infinity)
    || a.name.localeCompare(b.name) || a.player_id.localeCompare(b.player_id),
  )
  return unranked.map((row, index) => ({ rank: index + 1, ...row }))
}

/** The calculator's address for a package. The drop is left automatic: the finder scored the same
 * rule, so the calculator names the same player. */
export function openTradeSearch(teamId: number, pkg: Package): string {
  return `/trades${tradeSearch({
    teamId, give: pkg.give, get: pkg.get, myDrop: null, theirDrop: null, myFa: null, theirFa: null,
  })}`
}

export function emptyReason({ weeksLeft, file, list, matching }: {
  weeksLeft: number
  file: SuggestionsFile
  list: ListKey
  matching: number
}): string | null {
  if (weeksLeft === 0) return 'The season has no weeks left, so no trade can change a lineup.'
  const packages = file.opponents.reduce((sum, o) => sum + o[`${list}_total`], 0)
  if (packages === 0) {
    return list === 'both_gain' ? 'No package helps both teams.' : 'No package improves your lineup.'
  }
  return matching === 0 ? 'No package matches these filters.' : null
}
