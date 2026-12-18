/** Stats page logic in `stats.ts`.
 *
 * Column contract:
 * 1. Every column key on every tab exists in the export's emitted columns
 *    (tests/fixtures/stats_export_columns.json, which tests/test_export_stats.py pins against the
 *    Python output), so a renamed export column fails here, not as a blank column in the browser.
 * 2. The player sub-tabs are Fantasy, Usage, Efficiency, Receiving, Rushing, Passing, Bio, in
 *    that order, and each starts with the player's name and team.
 * 3. Bio is descriptive (no heat tint); every numeric stat column declares its better direction
 *    except games played and time to throw, which have no good end (named below);
 *    interceptions, drops, sacks taken and pressure rate are lower-is-better.
 * 4. Team defense columns follow the scoring basis chosen (`qb_ppg_half` for half-PPR), and for
 *    defense a *lower* points-allowed figure is the better one.
 *
 * Filtering (`filterPlayerRows`):
 * 5. Position ALL keeps everyone, otherwise exactly that position.
 * 6. Team keeps that team only; name is a case-insensitive substring, blank keeps all.
 * 7. Qualifying-only keeps rows with `qualifies` true.
 * 8. Filters combine.
 *
 * Formatting (`formatStat`):
 * 9. Null is an em dash; pct shows one decimal and a percent sign of the fraction; decimals fixed;
 *    height is exported as inches and shows as feet and inches (73 -> 6'1").
 *
 * Seasons (`statsSeasons`):
 * 10. Only seasons from 2018 on are offered, newest first, and the latest is the default.
 */

import { describe, expect, it } from 'vitest'
import contractText from '../../../tests/fixtures/stats_export_columns.json?raw'
import {
  FIRST_STATS_SEASON,
  PLAYER_COLUMNS,
  PLAYER_SUBTABS,
  TEAM_OFFENSE_COLUMNS,
  filterPlayerRows,
  formatStat,
  heatValues,
  statsSeasons,
  teamDefenseColumns,
  type PlayerStatRow,
} from './stats'

const CONTRACT = JSON.parse(contractText) as Record<
  'stats_player' | 'stats_team_offense' | 'stats_team_defense',
  string[]
>

function player(overrides: Partial<PlayerStatRow>): PlayerStatRow {
  return {
    player_id: 'p', player_name: 'Player', position: 'WR', team: 'AAA', season: 2024, games: 10,
    qualifies: true, ...overrides,
  } as PlayerStatRow
}

describe('column contract', () => {
  it('only names columns the export emits', () => {
    for (const subtab of PLAYER_SUBTABS) {
      for (const column of PLAYER_COLUMNS[subtab.id]) {
        expect(CONTRACT.stats_player, `${subtab.id}.${column.key}`).toContain(column.key)
      }
    }
    for (const column of TEAM_OFFENSE_COLUMNS) {
      expect(CONTRACT.stats_team_offense, column.key).toContain(column.key)
    }
    for (const basis of ['std', 'half', 'ppr'] as const) {
      for (const column of teamDefenseColumns(basis)) {
        expect(CONTRACT.stats_team_defense, column.key).toContain(column.key)
      }
    }
  })

  it('orders the player sub-tabs as the plan names them', () => {
    expect(PLAYER_SUBTABS.map((tab) => tab.label)).toEqual([
      'Fantasy', 'Usage', 'Efficiency', 'Receiving', 'Rushing', 'Passing', 'Bio',
    ])
    for (const subtab of PLAYER_SUBTABS) {
      expect(PLAYER_COLUMNS[subtab.id].slice(0, 2).map((c) => c.key)).toEqual(['player_name', 'team'])
    }
  })

  it('declares a direction on every stat column except text and Bio', () => {
    for (const subtab of PLAYER_SUBTABS) {
      for (const column of PLAYER_COLUMNS[subtab.id].slice(2)) {
        if (column.format === 'text' || subtab.id === 'bio' || ['games', 'time_to_throw'].includes(column.key)) {
          expect(column.better).toBeNull()
        }
        else expect(column.better, `${subtab.id}.${column.key}`).not.toBeNull()
      }
    }
  })

  it('treats turnovers, drops and pressure as lower-is-better', () => {
    const all = Object.values(PLAYER_COLUMNS).flat()
    for (const key of ['ints', 'int_pct', 'drops', 'sacks', 'pressure_pct', 'rush_fumbles_lost']) {
      const column = all.find((c) => c.key === key)
      expect(column?.better, key).toBe('low')
    }
  })

  it('follows the scoring basis for defense and prefers fewer points allowed', () => {
    const half = teamDefenseColumns('half')
    expect(half.map((c) => c.key)).toContain('qb_ppg_half')
    expect(half.map((c) => c.key)).not.toContain('qb_ppg_ppr')
    expect(half.find((c) => c.key === 'wr_ppg_half')?.better).toBe('low')
    expect(half.find((c) => c.key === 'sacks')?.better).toBe('high')
  })
})

describe('filterPlayerRows', () => {
  const rows = [
    player({ player_id: '1', player_name: 'Justin Jefferson', position: 'WR', team: 'MIN' }),
    player({ player_id: '2', player_name: 'Justin Herbert', position: 'QB', team: 'LAC' }),
    player({ player_id: '3', player_name: 'Backup Back', position: 'RB', team: 'MIN', qualifies: false }),
  ]
  const ALL = { position: 'ALL', team: 'ALL', name: '', qualifyingOnly: false }

  it('keeps everyone with no filter, one position with a chip', () => {
    expect(filterPlayerRows(rows, ALL)).toHaveLength(3)
    expect(filterPlayerRows(rows, { ...ALL, position: 'QB' }).map((r) => r.player_id)).toEqual(['2'])
  })

  it('filters by team and by case-insensitive name substring', () => {
    expect(filterPlayerRows(rows, { ...ALL, team: 'MIN' }).map((r) => r.player_id)).toEqual(['1', '3'])
    expect(filterPlayerRows(rows, { ...ALL, name: 'JUSTIN' }).map((r) => r.player_id)).toEqual(['1', '2'])
    expect(filterPlayerRows(rows, { ...ALL, name: '  ' })).toHaveLength(3)
  })

  it('drops non-qualifying rows when asked', () => {
    expect(filterPlayerRows(rows, { ...ALL, qualifyingOnly: true }).map((r) => r.player_id)).toEqual(['1', '2'])
  })

  it('combines filters', () => {
    const result = filterPlayerRows(rows, { position: 'WR', team: 'MIN', name: 'jeff', qualifyingOnly: true })
    expect(result.map((r) => r.player_id)).toEqual(['1'])
    expect(filterPlayerRows(rows, { ...ALL, position: 'QB', team: 'MIN' })).toEqual([])
  })
})

describe('formatStat', () => {
  it('formats by kind and shows a dash for null', () => {
    expect(formatStat(null, 'dec1')).toBe('—')
    expect(formatStat(0.6667, 'pct')).toBe('66.7%')
    expect(formatStat(12.345, 'dec1')).toBe('12.3')
    expect(formatStat(12.345, 'dec2')).toBe('12.35')
    expect(formatStat(1234, 'int')).toBe('1234')
    expect(formatStat('Ohio State', 'text')).toBe('Ohio State')
    expect(formatStat(73, 'height')).toBe(`6'1"`)
    expect(formatStat(72, 'height')).toBe(`6'0"`)
  })
})

describe('statsSeasons', () => {
  it('offers 2018 on, newest first', () => {
    expect(FIRST_STATS_SEASON).toBe(2018)
    expect(statsSeasons([2017, 2025, 2018, 2022])).toEqual([2025, 2022, 2018])
    expect(statsSeasons([])).toEqual([])
  })
})

describe('heatValues', () => {
  // Bug: on Passing/All with Qualifying only, non-passers' zero INT set the scale, so every
  // quarterback's INT read as bad (e.g. 3 interceptions in 17 games shaded red).
  const rows = [
    player({ player_id: 'a', position: 'QB', attempts: 580, ints: 3 }),
    player({ player_id: 'b', position: 'QB', attempts: 500, ints: 12 }),
    player({ player_id: 'c', position: 'WR', attempts: 0, ints: 0 }),
  ]
  const passingInts = PLAYER_COLUMNS.passing.find((c) => c.key === 'ints')!

  it('leaves out rows with no pass attempts from the passing scale', () => {
    expect(heatValues(rows, passingInts)).toEqual([3, 12, null])
  })

  it('keeps zeros for rows that did have volume', () => {
    expect(heatValues([player({ attempts: 30, ints: 0 })], passingInts)).toEqual([0])
  })

  it('applies carries to Rushing and targets to Receiving', () => {
    const rush = PLAYER_COLUMNS.rushing.find((c) => c.key === 'rush_fumbles_lost')!
    const rec = PLAYER_COLUMNS.receiving.find((c) => c.key === 'drops')!
    expect(heatValues([player({ carries: 0, rush_fumbles_lost: 0 })], rush)).toEqual([null])
    expect(heatValues([player({ targets: 0, drops: 0 })], rec)).toEqual([null])
  })

  it('does not filter Fantasy columns', () => {
    const f = PLAYER_COLUMNS.fantasy.find((c) => c.better)!
    expect(heatValues([player({ [f.key]: 0 })], f)).toEqual([0])
  })
})
