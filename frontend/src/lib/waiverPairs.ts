/** Waiver add/drop pairs (GOD-54): which free agent raises a legal starting lineup, and after
 * which drop. The numbers come from the `waiver_pairs` gold table, which runs the lineup filler
 * on the roster with and without the swap; nothing here recomputes them. */

export interface WaiverPairRow {
  league_key: string
  season: number
  week: number
  add_player_id: string
  add_player_name: string
  add_position: string
  drop_player_id: string | null
  drop_player_name: string
  drop_position: string
  drop_points_over_replacement: number | null
  drop_injury_status: string | null
  baseline_lineup_points: number
  swapped_lineup_points: number
  net_lineup_gain: number
  /** 1 is the drop that raises the lineup most for this free agent. */
  drop_rank: number
}

export function groupPairsByAdd(rows: WaiverPairRow[]): Map<string, WaiverPairRow[]> {
  const grouped = new Map<string, WaiverPairRow[]>()
  for (const row of rows) {
    const list = grouped.get(row.add_player_id) ?? []
    list.push(row)
    grouped.set(row.add_player_id, list)
  }
  for (const list of grouped.values()) list.sort((a, b) => a.drop_rank - b.drop_rank)
  return grouped
}

/** Each free agent's best drop, kept only where it raises the lineup, biggest gain first. */
export function topPairs(rows: WaiverPairRow[], limit: number): WaiverPairRow[] {
  return [...groupPairsByAdd(rows).values()]
    .map((list) => list[0])
    .filter((pair) => pair.net_lineup_gain > 0)
    .sort((a, b) => b.net_lineup_gain - a.net_lineup_gain)
    .slice(0, limit)
}

export function bestDropLabel(pair: WaiverPairRow | undefined): string {
  if (!pair) return '—'
  if (pair.net_lineup_gain <= 0) return 'No lineup gain'
  return `Drop ${pair.drop_player_name} (${pair.drop_position}): lineup +${pair.net_lineup_gain.toFixed(2)} pts`
}
