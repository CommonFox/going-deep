/** Cases for the Schedule Strength page logic in `scheduleStrength.ts`, agreed before the code.
 * Rows are `schedule_strength`-shaped (src/gold/schedule_strength.py); the figure is what each
 * team's remaining opponents have allowed, never a forecast.
 *
 * Grid (`buildGrid`):
 * 1. One row per team, one cell per position, from the rows of the asked horizon only — the other
 *    horizon's figures never leak into a cell.
 * 2. A position with no rows (D/ST, not built yet) is a null cell for every team, so the page can
 *    draw it as unavailable rather than dropping the column.
 * 3. A cell carries the figure, rank, games and games rated exactly as exported; a null figure
 *    stays null (never 0).
 * 4. Teams come back alphabetically.
 * 5. A team's `games` is read off its cells (they all share one count).
 *
 * Tint (`cellTint`):
 * 6. Rank 1 (most allowed, softest schedule) is full-strength good; last rank is full-strength bad.
 * 7. The middle of the field has no tint.
 * 8. In between is linear: rank 8 of 32 is 17/31 good.
 * 9. No rank (null) or a single team has no tint.
 *
 * Span (`horizonSpan` / `spanLabel`):
 * 10. The span is the first and last week the horizon covers, read from its rows; none when the
 *     horizon has no rows.
 * 11. The label reads "Weeks 4–14", "Week 17" for a one-week span.
 */
import { describe, expect, it } from 'vitest'
import {
  buildGrid,
  cellTint,
  horizonSpan,
  spanLabel,
  type ScheduleStrengthRow,
} from './scheduleStrength'

function row(over: Partial<ScheduleStrengthRow>): ScheduleStrengthRow {
  return {
    league_key: 'sleeper',
    season: 2026,
    week: 4,
    team: 'NE',
    position: 'QB',
    horizon: 'ros',
    first_week: 4,
    last_week: 14,
    games: 10,
    games_rated: 10,
    avg_points_allowed: 18.5,
    vs_league_avg_ratio: 1.02,
    rank: 12,
    ...over,
  }
}

describe('buildGrid', () => {
  it('pivots one horizon into one row per team with a cell per position', () => {
    const rows = [
      row({ team: 'NE', position: 'QB', avg_points_allowed: 20, rank: 3 }),
      row({ team: 'NE', position: 'RB', avg_points_allowed: 12, rank: 9 }),
      row({ team: 'NE', position: 'QB', horizon: 'playoffs', avg_points_allowed: 99, rank: 1 }),
    ]

    const [ne] = buildGrid(rows, 'ros')

    expect(ne.cells.QB).toMatchObject({ avg: 20, rank: 3 })
    expect(ne.cells.RB).toMatchObject({ avg: 12, rank: 9 })
  })

  it('leaves a position with no rows null for every team', () => {
    const grid = buildGrid([row({ team: 'NE' }), row({ team: 'PIT' })], 'ros')

    expect(grid.map((team) => team.cells.DST)).toEqual([null, null])
  })

  it('keeps figures, ranks and counts as exported and a null figure null', () => {
    const [ne] = buildGrid(
      [row({ position: 'K', avg_points_allowed: null, rank: null, games: 3, games_rated: 0 })],
      'ros',
    )

    expect(ne.cells.K).toEqual({ avg: null, rank: null, ratio: 1.02, games: 3, gamesRated: 0 })
  })

  it('returns teams alphabetically and exposes each team game count', () => {
    const grid = buildGrid(
      [row({ team: 'PIT', games: 9 }), row({ team: 'ARI', games: 10 })],
      'ros',
    )

    expect(grid.map((team) => [team.team, team.games])).toEqual([
      ['ARI', 10],
      ['PIT', 9],
    ])
  })
})

describe('cellTint', () => {
  it('is full good for the softest schedule and full bad for the toughest', () => {
    expect(cellTint(1, 32)).toEqual({ tone: 'good', strength: 1 })
    expect(cellTint(32, 32)).toEqual({ tone: 'bad', strength: 1 })
  })

  it('has no tint at the middle of the field', () => {
    expect(cellTint(16, 31)).toBeNull()
  })

  it('is linear between the ends', () => {
    const tint = cellTint(8, 32)
    expect(tint?.tone).toBe('good')
    expect(tint?.strength).toBeCloseTo(17 / 31, 10)
  })

  it('has no tint without a rank or with one team', () => {
    expect(cellTint(null, 32)).toBeNull()
    expect(cellTint(1, 1)).toBeNull()
  })
})

describe('horizonSpan', () => {
  it('reads the first and last week of the horizon from its rows', () => {
    const rows = [
      row({}),
      row({ horizon: 'playoffs', first_week: 15, last_week: 17 }),
    ]

    expect(horizonSpan(rows, 'playoffs')).toEqual({ first: 15, last: 17 })
    expect(horizonSpan([], 'ros')).toBeNull()
  })

  it('labels a range and a single week', () => {
    expect(spanLabel({ first: 4, last: 14 })).toBe('Weeks 4–14')
    expect(spanLabel({ first: 17, last: 17 })).toBe('Week 17')
  })
})
