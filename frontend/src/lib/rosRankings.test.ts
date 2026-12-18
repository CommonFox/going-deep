/** Cases for the Rest-of-Season Rankings logic in `rosRankings.ts`, built from `trade_value`-shaped
 * rows only.
 *
 * Rank (`overallRanks`):
 * 1. Rank is by trade_value descending across the whole pool; ties share the better rank
 *    (1, 2, 2, 4); a player with no trade_value gets no rank and never shifts anyone else.
 *
 * Filtering (`filterPlayers`):
 * 2. ALL keeps everyone; QB/RB/WR/TE keep exactly that position; FLEX keeps RB, WR, TE.
 * 3. Search is a case-insensitive substring on name or team; blank search keeps everyone.
 * 4. A chip and a search combine rather than the last one winning.
 *
 * CSV (`rosCsv`):
 * 5. A header, then one line per given row in the given order, using the columns the table shows;
 *    a name with a comma is quoted; nulls are empty cells; values are written as the table shows
 *    them (one decimal).
 *
 * Schedule strength (`scheduleStrengthLookup`, and the SOS column of `rosCsv`):
 * 7. A player's cell is the `ros`-horizon row for his team and position (playoffs rows and other
 *    teams/positions never match); the figure is that row's league rank, 1 = softest remaining
 *    schedule. No file (empty lookup) or no row for the pair -> an empty CSV cell.
 * 8. From the fantasy playoffs on the file holds only `playoffs` rows; then the lookup uses them
 *    (as the Schedule strength page does) and `sosHorizon` names the horizon shown.
 *
 * Latest file (`latestAvailable`):
 * 6. The newest (season, week) entry for the table and league; another league's or table's newer
 *    entries do not count; none -> null.
 */

import { describe, expect, it } from 'vitest'
import { manifestPointer } from './fixtures'
import { filterPlayers, latestAvailable, overallRanks, rosCsv, scheduleStrengthLookup, sosHorizon } from './rosRankings'
import type { ScheduleStrengthRow } from './scheduleStrength'
import type { TradeValueRow } from './fixtures'
import type { Manifest } from './manifest'

function row(id: string, position: string, value: number | null, extra: Partial<TradeValueRow> = {}): TradeValueRow {
  return {
    league_key: 'sleeper', season: 2026, week: 4, player_id: id, player_name: `Player ${id}`, position,
    team: 'KC', ros_points: value == null ? null : value + 100, games_remaining: 10,
    ros_points_per_game: value == null ? null : (value + 100) / 10, position_rank: 1,
    replacement_level_points: 100, starters_at_position: 12, trade_value: value, ...extra,
  }
}

describe('overallRanks', () => {
  it('ranks by trade_value, ties share the better rank, null gets none', () => {
    const rows = [row('a', 'RB', 40), row('b', 'QB', 100), row('c', 'WR', 40), row('d', 'TE', 10), row('e', 'RB', null)]
    const ranks = overallRanks(rows)
    expect(ranks.get('b')).toBe(1)
    expect(ranks.get('a')).toBe(2)
    expect(ranks.get('c')).toBe(2)
    expect(ranks.get('d')).toBe(4)
    expect(ranks.has('e')).toBe(false)
  })
})

describe('filterPlayers', () => {
  const rows = [
    row('a', 'QB', 50, { player_name: 'Pat Mahomes' }),
    row('b', 'RB', 40, { player_name: 'Derrick Henry', team: 'BAL' }),
    row('c', 'WR', 30, { player_name: 'Ja’Marr Chase', team: 'CIN' }),
    row('d', 'TE', 20, { player_name: 'Trey McBride', team: 'ARI' }),
  ]
  const ids = (list: TradeValueRow[]) => list.map((r) => r.player_id)

  it('ALL keeps everyone, a position chip keeps only that position', () => {
    expect(ids(filterPlayers(rows, 'ALL', ''))).toEqual(['a', 'b', 'c', 'd'])
    expect(ids(filterPlayers(rows, 'RB', ''))).toEqual(['b'])
  })
  it('FLEX keeps RB, WR and TE but not QB', () => {
    expect(ids(filterPlayers(rows, 'FLEX', ''))).toEqual(['b', 'c', 'd'])
  })
  it('searches name or team, case-insensitively; blank keeps everyone', () => {
    expect(ids(filterPlayers(rows, 'ALL', 'mcbride'))).toEqual(['d'])
    expect(ids(filterPlayers(rows, 'ALL', 'bal'))).toEqual(['b'])
    expect(ids(filterPlayers(rows, 'ALL', '   '))).toEqual(['a', 'b', 'c', 'd'])
  })
  it('combines a chip with a search', () => {
    expect(ids(filterPlayers(rows, 'WR', 'trey'))).toEqual([])
    expect(ids(filterPlayers(rows, 'FLEX', 'trey'))).toEqual(['d'])
  })
})

describe('rosCsv', () => {
  it('writes the table columns, quotes a comma, leaves nulls empty', () => {
    const rows = [
      row('a', 'QB', 50.04, { player_name: 'Last, First', ros_points: 250.04, ros_points_per_game: 25.004, position_rank: 3 }),
      row('b', 'RB', null, { team: null, position_rank: null }),
    ]
    const ranks = new Map([['a', 1]])
    const tags = new Map<string, 'mine' | null>([['a', 'mine'], ['b', null]])
    expect(rosCsv(rows, ranks, tags, new Map()).split('\n')).toEqual([
      'Rank,Player,Pos,Team,Pos rank,ROS points,Per game,Trade value,SOS rank,Roster',
      '1,"Last, First",QB,KC,3,250.0,25.0,50.0,,Mine',
      ',Player b,RB,,,,,,,',
    ])
  })
  it('writes the schedule-strength rank where the team and position have one', () => {
    const rows = [row('a', 'QB', 50), row('b', 'RB', 40)]
    const sos = scheduleStrengthLookup([sosRow('KC', 'QB', 'ros', 7)])
    const lines = rosCsv(rows, new Map(), new Map(), sos).split('\n')
    expect(lines[1]).toBe(',Player a,QB,KC,1,150.0,15.0,50.0,7,')
    expect(lines[2]).toBe(',Player b,RB,KC,1,140.0,14.0,40.0,,')
  })
})

function sosRow(team: string, position: string, horizon: 'ros' | 'playoffs', rank: number | null): ScheduleStrengthRow {
  return {
    league_key: 'sleeper', season: 2026, week: 4, team, position, horizon, first_week: 5, last_week: 18,
    games: 10, games_rated: 10, avg_points_allowed: 18, vs_league_avg_ratio: 1.02, rank,
  }
}

describe('scheduleStrengthLookup', () => {
  it('keeps only ros rows, keyed by team and position', () => {
    const lookup = scheduleStrengthLookup([
      sosRow('KC', 'QB', 'ros', 7),
      sosRow('KC', 'QB', 'playoffs', 30),
      sosRow('KC', 'RB', 'ros', 12),
      sosRow('BAL', 'QB', 'playoffs', 3),
    ])
    expect(lookup.get('KC|QB')?.rank).toBe(7)
    expect(lookup.get('KC|RB')?.rank).toBe(12)
    expect(lookup.has('BAL|QB')).toBe(false)
    expect(lookup.size).toBe(2)
  })
})

describe('latestAvailable', () => {
  const manifest: Manifest = {
    built_at: 'x', schema_version: 2, ...manifestPointer,
    available: [
      { table: 'trade_value', league_key: 'sleeper', season: 2026, week: 3 },
      { table: 'trade_value', league_key: 'sleeper', season: 2026, week: 5 },
      { table: 'trade_value', league_key: 'espn', season: 2026, week: 9 },
      { table: 'waiver_rankings', league_key: 'sleeper', season: 2026, week: 9 },
    ],
  }
  it('picks the newest entry for that table and league', () => {
    expect(latestAvailable(manifest, 'trade_value', 'sleeper')).toEqual({ league_key: 'sleeper', season: 2026, week: 5 })
  })
  it('is null when the league has none', () => {
    expect(latestAvailable(manifest, 'trade_value', 'yahoo')).toBeNull()
  })
})

describe('schedule strength in the playoffs', () => {
  const playoffsOnly = [sosRow('KC', 'QB', 'playoffs', 30), sosRow('KC', 'RB', 'playoffs', 4)]
  it('falls back to playoffs rows when the file has no ros rows', () => {
    expect(sosHorizon(playoffsOnly)).toBe('playoffs')
    const lookup = scheduleStrengthLookup(playoffsOnly)
    expect(lookup.get('KC|QB')?.rank).toBe(30)
    expect(lookup.get('KC|RB')?.rank).toBe(4)
  })
  it('prefers ros rows when both exist, and reads ros for an empty file', () => {
    const both = [sosRow('KC', 'QB', 'playoffs', 30), sosRow('KC', 'QB', 'ros', 7)]
    expect(sosHorizon(both)).toBe('ros')
    expect(scheduleStrengthLookup(both).get('KC|QB')?.rank).toBe(7)
    expect(sosHorizon([])).toBe('ros')
  })
})
