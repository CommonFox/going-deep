/** Pure logic behind `/ros-rankings`: everything is derived from `trade_value` rows (which carry
 * `ros_points`, see src/gold/trade_value.py) plus the same roster-tag inputs Weekly Rankings uses.
 *
 * Ranked on `trade_value`, the one scale that compares positions. `ros_points` is shown for context
 * but not ranked on, because raw projections do not compare across positions. The schedule-strength
 * column is the rank from `schedule_strength` (1 = softest remaining schedule) for the `ros`
 * horizon, or `playoffs` once the playoffs have started; shown for context only. Rank only, no verdict (roadmap #136). */

import type { TradeValueRow } from './fixtures'
import type { AvailableEntry, Manifest } from './manifest'
import { csvCell } from './csv'
import { rankByScore } from './rankingShared'
import type { Horizon, ScheduleStrengthRow } from './scheduleStrength'
import { FLEX_POSITIONS, ROSTER_TAG_LABELS, type RosterTag } from './weeklyRankings'

// `trade_value` holds only the positions `ros_points` does, so no K/DST/P chips.
export const ROS_POSITION_CHIPS = ['ALL', 'QB', 'RB', 'WR', 'TE', 'FLEX'] as const

/** Rank by trade_value over the whole pool, computed before any chip or search so a rank never
 * changes as a filter is applied. */
export function overallRanks(rows: TradeValueRow[]): Map<string, number> {
  return rankByScore(rows, (row) => row.player_id, (row) => row.trade_value)
}

export function filterPlayers(rows: TradeValueRow[], position: string, query: string): TradeValueRow[] {
  const needle = query.trim().toLowerCase()
  return rows.filter((row) => {
    if (position === 'FLEX') {
      if (!FLEX_POSITIONS.includes(row.position)) return false
    } else if (position !== 'ALL' && row.position !== position) {
      return false
    }
    if (!needle) return true
    return row.player_name.toLowerCase().includes(needle) || (row.team ?? '').toLowerCase().includes(needle)
  })
}

/** The horizon the SOS column shows: `ros`, or `playoffs` once the file has no `ros` rows (from
 * each league's playoff start `schedule_strength` writes only `playoffs` rows). */
export function sosHorizon(rows: ScheduleStrengthRow[]): Horizon {
  return rows.length > 0 && !rows.some((entry) => entry.horizon === 'ros') ? 'playoffs' : 'ros'
}

/** Rows of `sosHorizon(rows)` keyed `TEAM|POS`. */
export function scheduleStrengthLookup(rows: ScheduleStrengthRow[]): Map<string, ScheduleStrengthRow> {
  const horizon = sosHorizon(rows)
  const lookup = new Map<string, ScheduleStrengthRow>()
  for (const entry of rows) if (entry.horizon === horizon) lookup.set(`${entry.team}|${entry.position}`, entry)
  return lookup
}

export function sosRank(lookup: Map<string, ScheduleStrengthRow>, row: TradeValueRow): number | null {
  return lookup.get(`${row.team}|${row.position}`)?.rank ?? null
}

const one = (value: number | null) => (value == null ? null : value.toFixed(1))

export function rosCsv(
  rows: TradeValueRow[],
  ranks: Map<string, number>,
  tags: Map<string, RosterTag | null>,
  sos: Map<string, ScheduleStrengthRow>,
): string {
  const header = ['Rank', 'Player', 'Pos', 'Team', 'Pos rank', 'ROS points', 'Per game', 'Trade value', 'SOS rank', 'Roster']
  const lines = rows.map((row) => {
    const tag = tags.get(row.player_id)
    return [
      ranks.get(row.player_id), row.player_name, row.position, row.team, row.position_rank,
      one(row.ros_points), one(row.ros_points_per_game), one(row.trade_value), sosRank(sos, row),
      tag ? ROSTER_TAG_LABELS[tag] : null,
    ].map(csvCell).join(',')
  })
  return [header.join(','), ...lines].join('\n')
}

/** The newest (season, week) file the manifest lists for `table` and `leagueKey`. The page reads
 * this rather than the manifest's current week because `trade_value` is cut at `sleeper_nfl_state`'s week,
 * which can trail the manifest's current week when the table was not rebuilt. */
export function latestAvailable(
  manifest: Manifest,
  table: string,
  leagueKey: string,
): { league_key: string; season: number; week: number } | null {
  const entries: AvailableEntry[] = manifest.available.filter(
    (entry) => entry.table === table && entry.league_key === leagueKey,
  )
  if (entries.length === 0) return null
  const best = entries.reduce((a, b) => (b.season > a.season || (b.season === a.season && b.week > a.week) ? b : a))
  return { league_key: best.league_key, season: best.season, week: best.week }
}
