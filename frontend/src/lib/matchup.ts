/** Display rules for `/matchup`, over `matchup_projection` (src/gold/matchup.py).
 *
 * The export carries two totals, a state and flags — never the opponent's players — and nothing
 * here compares them: no win probability, no margin, no verdict (#114's house style). "Matchup" is
 * the head-to-head pairing, as CONTEXT.md uses it. */

import type { Manifest } from './manifest'

export const MATCHUP_WEEKS = [16, 17] as const

export type MatchupState = 'matchup' | 'bye' | 'eliminated' | 'pending'

export interface MatchupRow {
  league_key: string
  season: number
  week: number
  state: MatchupState
  opponent_name: string | null
  my_total: number | null
  opponent_total: number | null
  my_unprojected: string[]
  my_open_slots: number | null
  opponent_unprojected_count: number | null
  opponent_open_slots: number | null
}

/** The season of the selected league's matchup files, read from the manifest the shell already
 * fetched; null when the league has none. */
export function matchupSeason(manifest: Manifest, leagueKey: string): number | null {
  const entry = manifest.available.find(
    (item) => item.table === 'matchup_projection' && item.league_key === leagueKey,
  )
  return entry ? entry.season : null
}

export function totalLabel(total: number | null): string {
  return total == null ? 'Not projected' : total.toFixed(2)
}

export function stateLine(row: MatchupRow): string {
  switch (row.state) {
    case 'matchup':
      return `Against ${row.opponent_name ?? 'your opponent'}`
    case 'bye':
      return 'Bye — no opponent this week.'
    case 'eliminated':
      return 'Eliminated — out of the championship bracket.'
    case 'pending':
      return 'Opponent not set yet — the league lists it once the round before is decided.'
  }
}

/** One sentence per thing that makes a total short: a starter seated with no projection, or a
 * slot nobody eligible could fill. The opponent's side is counts only. */
export function flagLines(row: MatchupRow): string[] {
  const lines = row.my_unprojected.map(
    (name) => `No projection for your starter ${name} — left out of your total.`,
  )
  const theirs = row.opponent_unprojected_count ?? 0
  if (theirs > 0) {
    lines.push(
      `The opponent has ${theirs} ${theirs === 1 ? 'starter' : 'starters'} with no projection — left out of their total.`,
    )
  }
  const myOpen = row.my_open_slots ?? 0
  if (myOpen > 0) lines.push(`Your lineup has ${myOpen} ${myOpen === 1 ? 'slot' : 'slots'} with no eligible player.`)
  const theirOpen = row.opponent_open_slots ?? 0
  if (theirOpen > 0) {
    lines.push(
      `The opponent’s lineup has ${theirOpen} ${theirOpen === 1 ? 'slot' : 'slots'} with no eligible player.`,
    )
  }
  return lines
}

export function sortedByWeek(rows: MatchupRow[]): MatchupRow[] {
  return rows
    .filter((row) => (MATCHUP_WEEKS as readonly number[]).includes(row.week))
    .sort((a, b) => a.week - b.week)
}
