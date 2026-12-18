/** Pure logic behind `/ros-rankings`: everything is derived from `trade_value` rows (which carry
 * `ros_points`, see src/gold/trade_value.py) plus the same roster-tag inputs Weekly Rankings uses.
 *
 * Ranked on `trade_value`, the one scale that compares positions; `ros_points` is shown beside it
 * because a raw projection is what a QB and an RB cannot be compared on. Rank only, no verdict
 * (roadmap #136). */

import type { TradeValueRow } from './fixtures'
import type { AvailableEntry, Manifest } from './manifest'
import { FLEX_POSITIONS, ROSTER_TAG_LABELS, type RosterTag } from './weeklyRankings'

// `trade_value` holds only the positions `ros_points` does, so no K/DST/P chips.
export const ROS_POSITION_CHIPS = ['ALL', 'QB', 'RB', 'WR', 'TE', 'FLEX'] as const

/** Rank by trade_value over the whole pool, computed before any chip or search so a rank never
 * changes as a filter is applied. Ties share the better rank (1, 2, 2, 4). */
export function overallRanks(rows: TradeValueRow[]): Map<string, number> {
  const scored = rows
    .filter((row): row is TradeValueRow & { trade_value: number } => row.trade_value != null)
    .sort((a, b) => b.trade_value - a.trade_value)
  const ranks = new Map<string, number>()
  scored.forEach((row, index) => {
    const previous = scored[index - 1]
    ranks.set(
      row.player_id,
      previous && previous.trade_value === row.trade_value ? ranks.get(previous.player_id)! : index + 1,
    )
  })
  return ranks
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

function csvCell(value: string | number | null | undefined): string {
  if (value == null) return ''
  const text = String(value)
  return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

const one = (value: number | null) => (value == null ? null : value.toFixed(1))

export function rosCsv(
  rows: TradeValueRow[],
  ranks: Map<string, number>,
  tags: Map<string, RosterTag | null>,
): string {
  const header = ['Rank', 'Player', 'Pos', 'Team', 'Pos rank', 'ROS points', 'Per game', 'Trade value', 'Roster']
  const lines = rows.map((row) => {
    const tag = tags.get(row.player_id)
    return [
      ranks.get(row.player_id), row.player_name, row.position, row.team, row.position_rank,
      one(row.ros_points), one(row.ros_points_per_game), one(row.trade_value),
      tag ? ROSTER_TAG_LABELS[tag] : null,
    ].map(csvCell).join(',')
  })
  return [header.join(','), ...lines].join('\n')
}

/** The newest (season, week) file the manifest lists for `table` and `leagueKey`. The page reads
 * this rather than `current_week.json` because `trade_value` is cut at `sleeper_nfl_state`'s week,
 * which can differ from the schedule-resolved current week. */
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
