/** Schedule Strength page logic: `schedule_strength` rows (src/gold/schedule_strength.py) into the
 * teams-by-positions grid, plus the tint and span helpers. The figure is what each team's remaining
 * opponents have allowed to a position — `defense_vs_position` is display-only (#132), so nothing
 * here turns it into advice. */

export type Horizon = 'ros' | 'playoffs'

export interface ScheduleStrengthRow {
  league_key: string
  season: number
  week: number
  team: string
  position: string
  horizon: Horizon
  first_week: number
  last_week: number
  games: number
  games_rated: number
  avg_points_allowed: number | null
  vs_league_avg_ratio: number | null
  rank: number | null
}

/** D/ST is listed though no row carries it yet: its column reads unavailable rather than vanishing. */
export const POSITIONS = ['QB', 'RB', 'WR', 'TE', 'K', 'DST'] as const

export interface Cell {
  avg: number | null
  rank: number | null
  ratio: number | null
  games: number
  gamesRated: number
}

export interface TeamRow {
  team: string
  games: number
  cells: Record<string, Cell | null>
}

export function buildGrid(rows: ScheduleStrengthRow[], horizon: Horizon): TeamRow[] {
  const byTeam = new Map<string, TeamRow>()
  for (const r of rows) {
    if (r.horizon !== horizon) continue
    let team = byTeam.get(r.team)
    if (!team) {
      team = {
        team: r.team,
        games: r.games,
        cells: Object.fromEntries(POSITIONS.map((position) => [position, null])),
      }
      byTeam.set(r.team, team)
    }
    team.cells[r.position] = {
      avg: r.avg_points_allowed,
      rank: r.rank,
      ratio: r.vs_league_avg_ratio,
      games: r.games,
      gamesRated: r.games_rated,
    }
  }
  return [...byTeam.values()].sort((a, b) => a.team.localeCompare(b.team))
}

export interface Tint {
  tone: 'good' | 'bad'
  strength: number
}

/** Rank 1 is the most allowed — the softest remaining schedule — so it is the good end. Strength is
 * the linear distance from the middle of the field, 0 at the median and 1 at either end. */
export function cellTint(rank: number | null, teamCount: number): Tint | null {
  if (rank == null || teamCount < 2) return null
  const deviation = 1 - (2 * (rank - 1)) / (teamCount - 1)
  if (deviation === 0) return null
  return deviation > 0
    ? { tone: 'good', strength: deviation }
    : { tone: 'bad', strength: -deviation }
}

export function horizonSpan(
  rows: ScheduleStrengthRow[],
  horizon: Horizon,
): { first: number; last: number } | null {
  const match = rows.find((r) => r.horizon === horizon)
  return match ? { first: match.first_week, last: match.last_week } : null
}

export function spanLabel(span: { first: number; last: number }): string {
  return span.first === span.last ? `Week ${span.first}` : `Weeks ${span.first}–${span.last}`
}
