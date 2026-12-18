/** Cases for the Trades page's Suggested trades and Targets tabs (`tradeSuggestions.ts`), agreed
 * before the code was written. Intent sources: the captain's brief for the page (two lists, at most
 * two rows per player received with the rest behind "more like this", filters for partner, shape,
 * position to upgrade and player to target, a protect toggle, a Targets tab, empty states that say
 * why, Open loading the calculator through its URL) and roadmap #136 (signed numbers, regular
 * season and playoffs never combined into a displayed figure).
 * The finder's scoring is owned by `tests/test_trade_suggestions.py`; a package here is already
 * scored. */

import { describe, expect, it } from 'vitest'
import { parseTrade } from './trades'
import {
  emptyReason, filterOptions, filterRows, groupRows, openTradeSearch, rowsOf, shapeOf, targetRows,
  toggleProtected,
  type Filters, type Package, type PlayerFacts, type SuggestionsFile,
} from './tradeSuggestions'

function side(regular: number, playoff: number, dropped: string[] = []) {
  return { regular_change: regular, playoff_change: playoff, trade_value_change: 0, dropped }
}

function pkg(give: string[], get: string[], mine: [number, number], theirs: [number, number]): Package {
  return { rank: 0, give, get, mine: side(...mine), theirs: side(...theirs) }
}

const players = new Map<string, PlayerFacts>([
  ['my_rb1', { name: 'Mine RB One', position: 'RB', trade_value: 30 }],
  ['my_rb2', { name: 'Mine RB Two', position: 'RB', trade_value: 12 }],
  ['my_wr1', { name: 'Mine WR One', position: 'WR', trade_value: 20 }],
  ['my_qb', { name: 'Mine QB', position: 'QB', trade_value: 40 }],
  ['a_wr', { name: 'Alpha WR', position: 'WR', trade_value: 28 }],
  ['a_te', { name: 'Alpha TE', position: 'TE', trade_value: 15 }],
  ['b_rb', { name: 'Bravo RB', position: 'RB', trade_value: 35 }],
  ['b_qb', { name: 'Bravo QB', position: 'QB', trade_value: null }],
])

// Per-opponent ranks, as the export writes them: rank 1 is each opponent's own best.
const file: SuggestionsFile = {
  league_key: 'sleeper', season: 2026, week: 8, depth: 4,
  opponents: [
    {
      team_id: 2, team_name: 'Alphas', both_gain_total: 3, best_for_me_total: 5,
      both_gain: [
        { ...pkg(['my_rb1'], ['a_wr'], [10, 5], [8, 2]), rank: 1 },
        { ...pkg(['my_rb2'], ['a_wr'], [4, 1], [3, 1]), rank: 2 },
        { ...pkg(['my_wr1'], ['a_wr'], [3, 0], [2, 1]), rank: 3 },
      ],
      best_for_me: [
        { ...pkg(['my_rb1', 'my_rb2'], ['a_wr', 'a_te'], [14, 6], [-1, 0]), rank: 1 },
        { ...pkg(['my_rb1'], ['a_wr'], [10, 5], [8, 2]), rank: 2 },
        { ...pkg(['my_rb2'], ['a_wr'], [4, 1], [3, 1]), rank: 3 },
        { ...pkg(['my_wr1'], ['a_wr'], [3, 0], [2, 1]), rank: 4 },
        { ...pkg(['my_qb'], ['a_te'], [2, 0], [-3, 0]), rank: 5 },
      ],
    },
    {
      team_id: 3, team_name: 'Bravos', both_gain_total: 1, best_for_me_total: 2,
      both_gain: [{ ...pkg(['my_wr1'], ['b_rb'], [6, 6], [1, 0]), rank: 1 }],
      best_for_me: [
        { ...pkg(['my_wr1'], ['b_rb'], [6, 6], [1, 0]), rank: 1 },
        { ...pkg(['my_qb'], ['b_qb'], [-0.5, 2], [2, -1]), rank: 2 },
      ],
    },
  ],
}

const noFilters: Filters = { teamId: null, shape: 'any', position: null, target: null }
const ids = (rows: { pkg: Package }[]) => rows.map((r) => `${r.pkg.give.join('+')}>${r.pkg.get.join('+')}`)

describe('the two lists', () => {
  it('Both gain merges every opponent and orders by the smaller side total, best first', () => {
    // totals: Alpha 15/10 -> 10, Alpha 5/4 -> 4, Alpha 3/3 -> 3, Bravo 12/1 -> 1
    expect(ids(rowsOf(file, 'both_gain'))).toEqual([
      'my_rb1>a_wr', 'my_rb2>a_wr', 'my_wr1>a_wr', 'my_wr1>b_rb',
    ])
  })

  it('Best for me orders by my total, ties by the partner\'s total', () => {
    // my totals: 20, 15, 12, 5, 3, 2, 1.5 — the Bravo wr1 package (12) sits under Alpha's 15
    expect(ids(rowsOf(file, 'best_for_me'))).toEqual([
      'my_rb1+my_rb2>a_wr+a_te', 'my_rb1>a_wr', 'my_wr1>b_rb', 'my_rb2>a_wr', 'my_wr1>a_wr',
      'my_qb>a_te', 'my_qb>b_qb',
    ])
  })

  it('each row names the partner it came from', () => {
    const row = rowsOf(file, 'both_gain').find((r) => r.pkg.get[0] === 'b_rb')
    expect(row).toMatchObject({ teamId: 3, teamName: 'Bravos' })
  })
})

describe('shape', () => {
  it('reads the shape as players you give for players you get', () => {
    expect(shapeOf(pkg(['a'], ['b'], [0, 0], [0, 0]))).toBe('1-1')
    expect(shapeOf(pkg(['a', 'b'], ['c'], [0, 0], [0, 0]))).toBe('2-1')
    expect(shapeOf(pkg(['a'], ['b', 'c'], [0, 0], [0, 0]))).toBe('1-2')
    expect(shapeOf(pkg(['a', 'b'], ['c', 'd'], [0, 0], [0, 0]))).toBe('2-2')
  })
})

describe('filters', () => {
  const both = rowsOf(file, 'best_for_me')

  it('no filter keeps every row', () => {
    expect(filterRows(both, noFilters, players, new Set())).toHaveLength(7)
  })

  it('trade partner keeps only that team\'s rows', () => {
    expect(ids(filterRows(both, { ...noFilters, teamId: 3 }, players, new Set()))).toEqual(['my_wr1>b_rb', 'my_qb>b_qb'])
  })

  it('shape keeps only packages of that shape', () => {
    expect(ids(filterRows(both, { ...noFilters, shape: '2-2' }, players, new Set()))).toEqual(['my_rb1+my_rb2>a_wr+a_te'])
    expect(filterRows(both, { ...noFilters, shape: '2-1' }, players, new Set())).toEqual([])
  })

  it('position to upgrade keeps packages that bring in a player at that position', () => {
    expect(ids(filterRows(both, { ...noFilters, position: 'TE' }, players, new Set()))).toEqual([
      'my_rb1+my_rb2>a_wr+a_te', 'my_qb>a_te',
    ])
  })

  it('player to target keeps packages that bring in that player', () => {
    expect(ids(filterRows(both, { ...noFilters, target: 'b_rb' }, players, new Set()))).toEqual(['my_wr1>b_rb'])
  })

  it('a protected player hides every package that includes him on my side', () => {
    expect(ids(filterRows(both, noFilters, players, new Set(['my_wr1'])))).toEqual([
      'my_rb1+my_rb2>a_wr+a_te', 'my_rb1>a_wr', 'my_rb2>a_wr', 'my_qb>a_te', 'my_qb>b_qb',
    ])
  })

  it('a protected player on the other side does not hide anything', () => {
    expect(filterRows(both, noFilters, players, new Set(['a_wr']))).toHaveLength(7)
  })

  it('filters combine', () => {
    expect(ids(filterRows(both, { ...noFilters, teamId: 2, position: 'WR' }, players, new Set(['my_rb2'])))).toEqual([
      'my_rb1>a_wr', 'my_wr1>a_wr',
    ])
  })

  it('toggling protect adds a player and a second toggle removes him, without changing the input', () => {
    const empty = new Set<string>()
    const one = toggleProtected(empty, 'my_rb1')
    expect([...one]).toEqual(['my_rb1'])
    expect(empty.size).toBe(0)
    expect(toggleProtected(one, 'my_rb1').size).toBe(0)
  })
})

describe('filter choices', () => {
  it('lists the partners, the positions received and the players received, each once', () => {
    expect(filterOptions(file, players)).toEqual({
      teams: [{ team_id: 2, team_name: 'Alphas' }, { team_id: 3, team_name: 'Bravos' }],
      positions: ['QB', 'RB', 'WR', 'TE'],
      targets: [
        { player_id: 'a_te', name: 'Alpha TE' }, { player_id: 'a_wr', name: 'Alpha WR' },
        { player_id: 'b_qb', name: 'Bravo QB' }, { player_id: 'b_rb', name: 'Bravo RB' },
      ],
    })
  })
})

describe('at most two rows per player received', () => {
  it('shows a player\'s first two rows and puts the rest behind the second one', () => {
    const groups = groupRows(rowsOf(file, 'both_gain'))
    // Alpha WR appears in three both-gain rows; the third folds under the second.
    expect(groups.map((g) => ids([g.row])[0])).toEqual(['my_rb1>a_wr', 'my_rb2>a_wr', 'my_wr1>b_rb'])
    expect(groups.map((g) => ids(g.more))).toEqual([[], ['my_wr1>a_wr'], []])
  })

  it('a row is capped when any player it brings in is already shown twice', () => {
    const rows = rowsOf(file, 'best_for_me')
    const groups = groupRows(rows)
    // 'a_wr' is shown in rb1+rb2>a_wr+a_te and rb1>a_wr; later a_wr rows fold; a_te's cap is not reached.
    expect(groups.map((g) => ids([g.row])[0])).toEqual([
      'my_rb1+my_rb2>a_wr+a_te', 'my_rb1>a_wr', 'my_wr1>b_rb', 'my_qb>a_te', 'my_qb>b_qb',
    ])
    expect(groups[1].more.map((r) => r.pkg.give.join())).toEqual(['my_rb2', 'my_wr1'])
  })

  it('every row is either shown or behind another row, none lost', () => {
    const rows = rowsOf(file, 'best_for_me')
    const groups = groupRows(rows)
    expect(groups.reduce((n, g) => n + 1 + g.more.length, 0)).toBe(rows.length)
  })

  it('caps after filtering, so a targeted player still gets two rows', () => {
    const rows = filterRows(rowsOf(file, 'both_gain'), { ...noFilters, target: 'a_wr' }, players, new Set(['my_rb1']))
    const groups = groupRows(rows)
    expect(ids(groups.map((g) => g.row))).toEqual(['my_rb2>a_wr', 'my_wr1>a_wr'])
  })
})

describe('Targets', () => {
  it('has one row per player brought in, ranked by trade value with unpriced players last', () => {
    const rows = targetRows(rowsOf(file, 'best_for_me'), players)
    expect(rows.map((r) => [r.rank, r.player_id])).toEqual([
      [1, 'b_rb'], [2, 'a_wr'], [3, 'a_te'], [4, 'b_qb'],
    ])
  })

  it('carries position, trade value and the owner\'s name', () => {
    const row = targetRows(rowsOf(file, 'best_for_me'), players).find((r) => r.player_id === 'a_wr')
    expect(row).toMatchObject({ name: 'Alpha WR', position: 'WR', trade_value: 28, owner: 'Alphas' })
  })

  it('shows the best lineup change any package gives me, regular season and playoffs apart', () => {
    // Alpha WR comes in four packages; the best for me is rb1+rb2 for wr+te at +14.0 / +6.0.
    const row = targetRows(rowsOf(file, 'best_for_me'), players).find((r) => r.player_id === 'a_wr')
    expect(row).toMatchObject({ regular_change: 14, playoff_change: 6 })
  })

  it('the best change can be negative when every package costs me lineup points', () => {
    const rows = targetRows(rowsOf(file, 'best_for_me'), players)
    expect(rows.find((r) => r.player_id === 'b_qb')).toMatchObject({ regular_change: -0.5, playoff_change: 2 })
  })

  it('counts a package that appears in both lists once', () => {
    const rows = rowsOf(file, 'both_gain').concat(rowsOf(file, 'best_for_me'))
    expect(targetRows(rows, players).find((r) => r.player_id === 'b_rb')).toMatchObject({ regular_change: 6 })
    expect(targetRows(rows, players)).toHaveLength(4)
  })

  it('follows the filters: a protected player\'s packages do not count toward the best change', () => {
    const rows = filterRows(rowsOf(file, 'best_for_me'), noFilters, players, new Set(['my_rb2']))
    expect(targetRows(rows, players).find((r) => r.player_id === 'a_wr')).toMatchObject({ regular_change: 10, playoff_change: 5 })
  })
})

describe('Open in the calculator', () => {
  it('links to the trade page with the partner and both sides in the query', () => {
    const search = openTradeSearch(2, pkg(['my_rb1', 'my_rb2'], ['a_wr'], [0, 0], [0, 0]))
    expect(search).toBe('/trades?with=2&give=my_rb1,my_rb2&get=a_wr')
  })

  it('is read back by the calculator as the same trade', () => {
    const search = openTradeSearch(3, pkg(['my_wr1'], ['b_rb', 'b_qb'], [0, 0], [0, 0]))
    expect(parseTrade(search.slice(search.indexOf('?')))).toMatchObject({
      teamId: 3, give: ['my_wr1'], get: ['b_rb', 'b_qb'], myDrop: null, theirDrop: null,
    })
  })
})

describe('empty states say why', () => {
  const none = { ...file, opponents: file.opponents.map((o) => ({ ...o, both_gain_total: 0, both_gain: [] })) }

  it('no weeks left comes first', () => {
    expect(emptyReason({ weeksLeft: 0, file: none, list: 'both_gain', matching: 0 }))
      .toBe('The season has no weeks left, so no trade can change a lineup.')
  })

  it('no both-gain package at all says no package helps both teams', () => {
    expect(emptyReason({ weeksLeft: 6, file: none, list: 'both_gain', matching: 0 }))
      .toBe('No package helps both teams.')
  })

  it('no package at all for Best for me says none improves my lineup', () => {
    const empty = { ...file, opponents: [] }
    expect(emptyReason({ weeksLeft: 6, file: empty, list: 'best_for_me', matching: 0 }))
      .toBe('No package improves your lineup.')
  })

  it('filters that remove every row say so', () => {
    expect(emptyReason({ weeksLeft: 6, file, list: 'both_gain', matching: 0 }))
      .toBe('No package matches these filters.')
  })

  it('has no reason when rows are showing', () => {
    expect(emptyReason({ weeksLeft: 6, file, list: 'both_gain', matching: 4 })).toBeNull()
  })
})
