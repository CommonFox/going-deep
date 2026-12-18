/** Cases for the Stat Projections page logic in `statProjections.ts`, built on rows shaped like the
 * `weekly_stat_projections` export (real archived 2026 week-1 projections).
 *
 * Filtering (`filterStatRows`):
 * 1. Position chip keeps exactly that position; ALL keeps everyone; FLEX keeps RB, WR, TE.
 * 2. Team keeps only that team; ALL teams keeps everyone.
 * 3. Name search is a case-insensitive substring; blank search keeps everyone.
 * 4. Filters combine rather than the last one winning.
 *
 * Teams (`teamOptions`): 5. sorted, distinct, nulls dropped.
 *
 * Order (`orderStatRows`): 9. team implied total descending, teammates (equal totals) by name, null
 * totals last, input untouched — the order the table opens in and the CSV is written in.
 *
 * CSV (`statProjectionsCsv`):
 * 6. Header row, then one line per given row in the given order, columns in the page's order.
 * 7. A name with a comma or quote is quoted and escaped; null cells are empty, never "null".
 * 8. A projected zero stays "0": absent and zero are different (a WR's pass_att is empty).
 */

import { describe, expect, it } from 'vitest'
import {
  filterStatRows,
  orderStatRows,
  statProjectionsCsv,
  teamOptions,
  type StatProjectionRow,
} from './statProjections'

function row(overrides: Partial<StatProjectionRow>): StatProjectionRow {
  return {
    league_key: 'sleeper', season: 2026, week: 1, player_id: '00-0034855',
    player_name: 'Sam Darnold', position: 'QB', team: 'SEA', opponent: 'NE',
    implied_team_total: 23.25,
    pass_att: 32.56, pass_yd: 243.94, pass_td: 1.71, pass_int: 0.9,
    rush_att: 2.92, rush_yd: 9.79, rush_td: 0.1,
    rec_tgt: null, rec: null, rec_yd: null, rec_td: null, fum_lost: 0.19,
    ...overrides,
  }
}

const DARNOLD = row({})
const WR = row({
  player_id: 'w', player_name: 'Jaxon Smith-Njigba', position: 'WR',
  pass_att: null, pass_yd: null, pass_td: null, pass_int: null,
  rush_att: 0, rush_yd: 0, rush_td: 0,
  rec_tgt: 9.4, rec: 6.1, rec_yd: 81.2, rec_td: 0.5,
})
const RB = row({ player_id: 'r', player_name: 'Bijan Robinson', position: 'RB', team: 'ATL', opponent: 'TB' })
const TE = row({ player_id: 't', player_name: 'Trey McBride', position: 'TE', team: 'ARI', opponent: 'LAR' })
const ALL = [DARNOLD, WR, RB, TE]
const NONE = { position: 'ALL', team: 'ALL', query: '' }

describe('filterStatRows', () => {
  it('keeps one position, everyone for ALL, and RB/WR/TE for FLEX', () => {
    expect(filterStatRows(ALL, { ...NONE, position: 'QB' })).toEqual([DARNOLD])
    expect(filterStatRows(ALL, NONE)).toEqual(ALL)
    expect(filterStatRows(ALL, { ...NONE, position: 'FLEX' })).toEqual([WR, RB, TE])
  })

  it('keeps one team', () => {
    expect(filterStatRows(ALL, { ...NONE, team: 'ATL' })).toEqual([RB])
  })

  it('searches names case-insensitively and ignores blank input', () => {
    expect(filterStatRows(ALL, { ...NONE, query: 'smith' })).toEqual([WR])
    expect(filterStatRows(ALL, { ...NONE, query: '   ' })).toEqual(ALL)
  })

  it('combines the filters', () => {
    expect(filterStatRows(ALL, { position: 'FLEX', team: 'SEA', query: 'jaxon' })).toEqual([WR])
    expect(filterStatRows(ALL, { position: 'QB', team: 'ATL', query: '' })).toEqual([])
  })
})

describe('teamOptions', () => {
  it('lists distinct teams sorted, dropping nulls', () => {
    expect(teamOptions([...ALL, row({ team: null }), row({ team: 'SEA' })])).toEqual(['ARI', 'ATL', 'SEA'])
  })
})

describe('statProjectionsCsv', () => {
  it('writes a header then one line per row in the given order', () => {
    const lines = statProjectionsCsv([WR, DARNOLD]).split('\n')
    expect(lines[0]).toBe(
      'Player,Pos,Team,Opp,Team implied total,Pass att,Pass yds,Pass TD,INT,Rush att,Rush yds,Rush TD,Targets,Rec,Rec yds,Rec TD,Fumbles lost',
    )
    expect(lines[1]).toBe('Jaxon Smith-Njigba,WR,SEA,NE,23.25,,,,,0,0,0,9.4,6.1,81.2,0.5,0.19')
    expect(lines[2]).toBe('Sam Darnold,QB,SEA,NE,23.25,32.56,243.94,1.71,0.9,2.92,9.79,0.1,,,,,0.19')
    expect(lines).toHaveLength(3)
  })

  it('quotes names with a comma or quote and leaves nulls empty', () => {
    const csv = statProjectionsCsv([row({ player_name: 'Odell "OBJ" Beckham, Jr.', team: null })])
    expect(csv.split('\n')[1].startsWith('"Odell ""OBJ"" Beckham, Jr.",QB,,NE,')).toBe(true)
    expect(csv).not.toContain('null')
  })
})

describe('orderStatRows', () => {
  it('orders by implied total descending, then name, nulls last, without mutating', () => {
    const input = [
      row({ player_id: '1', player_name: 'Zed', team: 'SEA', implied_team_total: 20 }),
      row({ player_id: '2', player_name: 'Amy', team: 'NE', implied_team_total: null }),
      row({ player_id: '3', player_name: 'Bob', team: 'SEA', implied_team_total: 20 }),
      row({ player_id: '4', player_name: 'Cal', team: 'ATL', implied_team_total: 27 }),
    ]
    const copy = [...input]
    expect(orderStatRows(input).map((r) => r.player_name)).toEqual(['Cal', 'Bob', 'Zed', 'Amy'])
    expect(input).toEqual(copy)
  })
})
