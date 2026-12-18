/** Cases for the Weekly Rankings page logic in `weeklyRankings.ts`. Every figure
 * is built from `weekly_player_context`-shaped rows only — no new warehouse table.
 *
 * Game strip (`buildGames`):
 * 1. Two teams' players sharing one game produce ONE game, not one per team, however the rows are
 *    ordered; both implied totals come from each team's own rows.
 * 2. Over/under is the sum of the two implied totals; the favorite is the higher total and the
 *    spread is their difference (floating-point noise rounded off: 24.5 vs 21.0 is 3.5, not
 *    3.5000000000000004 or similar).
 * 3. Equal totals: no favorite, spread 0 (a pick 'em).
 * 4. A side with no implied total (null) makes over/under, favorite and spread null — never NaN,
 *    never a guess from one side alone.
 * 5. Games sort by kickoff, then key; kickoff comes from whichever row carries one.
 * 6. Each side carries its gamescript lean and, per position, the dvp_rank its players face.
 * 7. A player with no team or no opponent (free agent without a game, bye week) builds no game.
 *
 * Filtering (`filterRows`):
 * 8. ALL keeps everyone; QB/RB/WR/TE/K/DST/P keep exactly that position; FLEX keeps RB, WR, TE.
 * 9. A game key keeps only the two teams' players; adding a team keeps only that team's.
 * 10. Filters combine (WR chip + a game) rather than the last one winning.
 *
 * Search (`searchPlayers`): 11. case-insensitive substring on the name; blank input finds nothing;
 * results are capped.
 *
 * Compare (`toggleCompare`): 12. adds and removes by id; a fifth add is refused (list unchanged).
 *
 * Rank and tag:
 * 13. `projectionFor` is sleeper_points for both leagues — the basis weekly_position_rank (the
 *     Rank / tier column) and Lineup use — falling back to espn_points when Sleeper has none, null
 *     when neither does.
 * 14. `overallRanks` ranks by that projection descending across the WHOLE pool (not the filtered
 *     one, so a rank never changes when a chip is clicked); ties share a rank; no-projection
 *     players get no rank.
 * 15. `rosterTag`: in my lineup/bench -> mine, even if also on the waiver list; else the waiver
 *     availability (free_agent / on_waivers); else rostered (some other team has them). The waiver
 *     file holds only QB/RB/WR/TE, so a K, DST or P not on my roster is null (unknown), never a
 *     guessed Rostered.
 *
 * CSV (`rankingsCsv`): 16. header row then one line per given row in the given order; a name with
 * a comma or quote is quoted/escaped; null cells are empty, not "null".
 *
 * Compare tones (`buildCompareSections`, in playerDetail.ts):
 * 17. With three players, only the best value on a tone field is tagged good; the others stay
 *     neutral. 18. Two players tied for best: neither is tagged. 19. depth rank favors the LOWEST
 *     number. 20. A null value stays unknown and never wins; a known value with only nulls beside it is untagged. 21. One player alone gets the plain
 *     single-row sections.
 */

import { describe, expect, it } from 'vitest'
import { weeklyPlayerContextFixture } from './fixtures'
import {
  FLEX_POSITIONS,
  buildGames,
  filterRows,
  overallRanks,
  projectionFor,
  rankingsCsv,
  availablePositionChips,
  ROSTER_TAG_LABELS,
  rosterTag,
  searchPlayers,
  toggleCompare,
  type RosterTag,
} from './weeklyRankings'
import { buildCompareSections, buildDetailSections } from './playerDetail'
import type { WeeklyPlayerContextRow } from './fixtures'

function row(overrides: Partial<WeeklyPlayerContextRow>): WeeklyPlayerContextRow {
  return {
    league_key: 'sleeper',
    season: 2026,
    week: 15,
    player_id: '00-0000001',
    player_name: 'Test Player',
    position: 'WR',
    scoring: 'half_ppr',
    team: 'BUF',
    sleeper_points: null,
    espn_points: null,
    fantasypros_rank_ecr: null,
    fantasypros_pos_rank: null,
    num_sources: 0,
    points_gap: null,
    points_gap_pct: null,
    game_opponent: 'MIA',
    game_kickoff: '2026-12-20T18:00:00Z',
    game_implied_team_total: null,
    game_gamescript_lean: null,
    game_roof: null,
    game_temp: null,
    game_wind: null,
    dvp_points_allowed_per_game_season_to_date: null,
    dvp_points_allowed_per_game_last3: null,
    dvp_points_allowed_per_game_last5: null,
    dvp_games_observed: null,
    dvp_league_avg_points_allowed: null,
    dvp_vs_league_avg_ratio: null,
    dvp_vs_league_avg_zscore: null,
    dvp_rank: null,
    role_games_observed: null,
    role_snap_share: null,
    role_snap_share_delta: null,
    role_target_share: null,
    role_target_share_delta: null,
    role_air_yards_share: null,
    role_air_yards_share_delta: null,
    role_wopr: null,
    role_wopr_delta: null,
    role_carries_share: null,
    role_carries_share_delta: null,
    role_depth_rank: null,
    role_depth_rank_delta: null,
    role_is_starter: null,
    role_is_starter_delta: null,
    outcome_games_observed: null,
    outcome_median: null,
    outcome_floor: null,
    outcome_ceiling: null,
    outcome_ceiling_rate: null,
    outcome_floor_rate: null,
    outcome_position_ceiling_threshold: null,
    outcome_position_floor_threshold: null,
    weekly_position_rank: null,
    weekly_position_tier: null,
    ...overrides,
  }
}

const buf = (o: Partial<WeeklyPlayerContextRow>) =>
  row({ team: 'BUF', game_opponent: 'MIA', game_implied_team_total: 24.5, ...o })
const mia = (o: Partial<WeeklyPlayerContextRow>) =>
  row({ team: 'MIA', game_opponent: 'BUF', game_implied_team_total: 21, ...o })

describe('buildGames', () => {
  it('builds one game from both teams rows, in any order (1)', () => {
    const rows = [
      mia({ player_id: 'm1' }),
      buf({ player_id: 'b1' }),
      buf({ player_id: 'b2' }),
    ]
    const games = buildGames(rows)
    expect(games).toHaveLength(1)
    const totals = Object.fromEntries(games[0].sides.map((s) => [s.team, s.impliedTotal]))
    expect(totals).toEqual({ BUF: 24.5, MIA: 21 })
  })

  it('computes over/under as the sum, favorite and spread as the difference (2)', () => {
    const [game] = buildGames([buf({}), mia({ player_id: 'm1' })])
    expect(game.overUnder).toBe(45.5)
    expect(game.favorite).toBe('BUF')
    expect(game.spread).toBe(3.5)
  })

  it('rounds floating point noise out of the spread (2)', () => {
    const [game] = buildGames([
      buf({ game_implied_team_total: 23.7 }),
      mia({ player_id: 'm1', game_implied_team_total: 20.4 }),
    ])
    expect(game.spread).toBe(3.3)
    expect(game.overUnder).toBe(44.1)
  })

  it('gives a positive spread and the right favorite when the second side leads (2)', () => {
    const [game] = buildGames([
      buf({ game_implied_team_total: 17 }),
      mia({ player_id: 'm1', game_implied_team_total: 23.5 }),
    ])
    expect(game.favorite).toBe('MIA')
    expect(game.spread).toBe(6.5)
  })

  it('has no favorite when the totals are equal (3)', () => {
    const [game] = buildGames([
      buf({ game_implied_team_total: 22 }),
      mia({ player_id: 'm1', game_implied_team_total: 22 }),
    ])
    expect(game.favorite).toBeNull()
    expect(game.spread).toBe(0)
  })

  it('leaves over/under, favorite and spread null when a side has no total (4)', () => {
    const [game] = buildGames([buf({}), mia({ player_id: 'm1', game_implied_team_total: null })])
    expect(game.overUnder).toBeNull()
    expect(game.favorite).toBeNull()
    expect(game.spread).toBeNull()
  })

  it('sorts games by kickoff (5)', () => {
    const late = [
      row({ team: 'KC', game_opponent: 'DEN', game_kickoff: '2026-12-20T21:25:00Z', game_implied_team_total: 26 }),
      row({ team: 'DEN', game_opponent: 'KC', game_kickoff: '2026-12-20T21:25:00Z', game_implied_team_total: 20 }),
    ]
    const early = [buf({ game_kickoff: '2026-12-20T18:00:00Z' }), mia({ game_kickoff: '2026-12-20T18:00:00Z' })]
    const games = buildGames([...late, ...early])
    expect(games.map((g) => g.kickoff)).toEqual(['2026-12-20T18:00:00Z', '2026-12-20T21:25:00Z'])
  })

  it('carries each side gamescript lean and the dvp rank its players face per position (6)', () => {
    const [game] = buildGames([
      buf({ player_id: 'b1', position: 'WR', dvp_rank: 5, game_gamescript_lean: 'favorite' }),
      buf({ player_id: 'b2', position: 'RB', dvp_rank: 28, game_gamescript_lean: 'favorite' }),
      mia({ player_id: 'm1', position: 'WR', dvp_rank: null, game_gamescript_lean: 'underdog' }),
    ])
    const bufSide = game.sides.find((s) => s.team === 'BUF')!
    expect(bufSide.gamescriptLean).toBe('favorite')
    expect(bufSide.dvpRanks).toEqual({ WR: 5, RB: 28 })
    const miaSide = game.sides.find((s) => s.team === 'MIA')!
    expect(miaSide.gamescriptLean).toBe('underdog')
    expect(miaSide.dvpRanks).toEqual({ WR: null })
  })

  it('builds no game for a player with no team or no opponent (7)', () => {
    expect(
      buildGames([row({ team: null }), row({ game_opponent: null }), row({ team: 'FA', game_opponent: null })]),
    ).toEqual([])
  })
})

describe('filterRows', () => {
  const rows = [
    buf({ player_id: 'qb', position: 'QB' }),
    buf({ player_id: 'rb', position: 'RB' }),
    buf({ player_id: 'wr', position: 'WR' }),
    mia({ player_id: 'te', position: 'TE' }),
    row({ player_id: 'k', position: 'K', team: 'KC', game_opponent: 'DEN' }),
    row({ player_id: 'dst', position: 'DST', team: 'DEN', game_opponent: 'KC' }),
    row({ player_id: 'p', position: 'P', team: 'KC', game_opponent: 'DEN' }),
  ]
  const none = { position: 'ALL', gameKey: null, team: null }
  const ids = (r: WeeklyPlayerContextRow[]) => r.map((x) => x.player_id)

  it('ALL keeps everyone (8)', () => {
    expect(ids(filterRows(rows, none))).toEqual(['qb', 'rb', 'wr', 'te', 'k', 'dst', 'p'])
  })

  it.each(['QB', 'RB', 'WR', 'TE', 'K', 'DST', 'P'])('%s keeps exactly that position (8)', (position) => {
    expect(ids(filterRows(rows, { ...none, position }))).toEqual([position.toLowerCase()])
  })

  it('FLEX keeps RB, WR and TE (8)', () => {
    expect([...FLEX_POSITIONS].sort()).toEqual(['RB', 'TE', 'WR'])
    expect(ids(filterRows(rows, { ...none, position: 'FLEX' }))).toEqual(['rb', 'wr', 'te'])
  })

  it('a game key keeps only that game, and a team narrows it to one side (9)', () => {
    const [game] = buildGames(rows).filter((g) => g.sides.some((s) => s.team === 'BUF'))
    expect(ids(filterRows(rows, { ...none, gameKey: game.key }))).toEqual(['qb', 'rb', 'wr', 'te'])
    expect(ids(filterRows(rows, { ...none, gameKey: game.key, team: 'MIA' }))).toEqual(['te'])
  })

  it('combines position and game filters (10)', () => {
    const [game] = buildGames(rows).filter((g) => g.sides.some((s) => s.team === 'BUF'))
    expect(ids(filterRows(rows, { ...none, position: 'WR', gameKey: game.key }))).toEqual(['wr'])
    expect(ids(filterRows(rows, { ...none, position: 'K', gameKey: game.key }))).toEqual([])
  })
})

describe('searchPlayers', () => {
  const rows = [
    row({ player_id: '1', player_name: "Ja'Marr Chase" }),
    row({ player_id: '2', player_name: 'Justin Jefferson' }),
    row({ player_id: '3', player_name: 'Chase Brown' }),
  ]
  it('matches a case-insensitive substring of the name (11)', () => {
    expect(searchPlayers(rows, 'chase').map((r) => r.player_id)).toEqual(['1', '3'])
  })
  it('finds nothing for a blank query (11)', () => {
    expect(searchPlayers(rows, '   ')).toEqual([])
  })
  it('caps the number of results (11)', () => {
    expect(searchPlayers(rows, 'a', 2)).toHaveLength(2)
  })
})

describe('toggleCompare', () => {
  it('adds and removes by id (12)', () => {
    expect(toggleCompare(['a'], 'b')).toEqual(['a', 'b'])
    expect(toggleCompare(['a', 'b'], 'a')).toEqual(['b'])
  })
  it('refuses a fifth player (12)', () => {
    const four = ['a', 'b', 'c', 'd']
    expect(toggleCompare(four, 'e')).toEqual(four)
    expect(toggleCompare(four, 'd')).toEqual(['a', 'b', 'c'])
  })
})

describe('projectionFor and overallRanks', () => {
  const p = row({ sleeper_points: 14.2, espn_points: 12.8 })
  it('is the Sleeper projection, falling back to ESPN only when Sleeper has none (13)', () => {
    expect(projectionFor(p)).toBe(14.2)
    expect(projectionFor(row({ espn_points: 7.7 }))).toBe(7.7)
    expect(projectionFor(row({}))).toBeNull()
  })

  it('ranks the whole pool by projection, ties sharing a rank, null unranked (14)', () => {
    const pool = [
      row({ player_id: 'a', sleeper_points: 20 }),
      row({ player_id: 'b', sleeper_points: 18 }),
      row({ player_id: 'c', sleeper_points: 18 }),
      row({ player_id: 'd', sleeper_points: 10 }),
      row({ player_id: 'e' }),
    ]
    const ranks = overallRanks(pool)
    expect(ranks.get('a')).toBe(1)
    expect(ranks.get('b')).toBe(2)
    expect(ranks.get('c')).toBe(2)
    expect(ranks.get('d')).toBe(4)
    expect(ranks.has('e')).toBe(false)
  })

  it('ranks on Sleeper points even where ESPN points order differently (13, 14)', () => {
    const pool = [
      row({ player_id: 'a', sleeper_points: 20, espn_points: 5 }),
      row({ player_id: 'b', sleeper_points: 10, espn_points: 15 }),
    ]
    expect(overallRanks(pool).get('a')).toBe(1)
    expect(overallRanks(pool).get('b')).toBe(2)
  })
})

describe('rosterTag', () => {
  const mine = new Set(['mine1', 'both'])
  const waivers = new Map<string, 'free_agent' | 'on_waivers'>([
    ['fa', 'free_agent'],
    ['ow', 'on_waivers'],
    ['both', 'free_agent'],
  ])
  it('tags by lineup, then waiver availability, else rostered (15)', () => {
    expect(rosterTag('mine1', 'WR', mine, waivers)).toBe('mine')
    expect(rosterTag('both', 'WR', mine, waivers)).toBe('mine')
    expect(rosterTag('fa', 'WR', mine, waivers)).toBe('free_agent')
    expect(rosterTag('ow', 'RB', mine, waivers)).toBe('on_waivers')
    expect(rosterTag('elsewhere', 'TE', mine, waivers)).toBe('rostered')
  })

  it('reads Unknown, not Rostered, for a player outside my lineup when no waiver file exists', () => {
    expect(rosterTag('elsewhere', 'TE', mine, null)).toBe('unknown')
    expect(rosterTag('mine1', 'WR', mine, null)).toBe('mine')
    expect(ROSTER_TAG_LABELS.unknown).toBe('Unknown')
  })

  it('is unknown for a K, DST or P not on my roster, but still Mine when it is (15)', () => {
    for (const position of ['K', 'DST', 'P']) {
      expect(rosterTag('elsewhere', position, mine, waivers)).toBeNull()
      expect(rosterTag('mine1', position, mine, waivers)).toBe('mine')
    }
  })
})

describe('rankingsCsv', () => {
  it('writes Unknown in the Roster column when there is no waiver data', () => {
    const rows = [row({ player_id: 'a', player_name: 'A', position: 'WR' })]
    const tags = new Map([['a', rosterTag('a', 'WR', new Set(), null)]])
    const csv = rankingsCsv(rows, new Map([['a', 1]]), tags)
    expect(csv.split('\n')[1].split(',').at(-1)).toBe('Unknown')
  })

  it('writes a header and one escaped line per row in order, null cells empty (16)', () => {
    const rows = [
      row({
        player_id: 'a',
        player_name: 'Amon-Ra St. Brown',
        position: 'WR',
        team: 'DET',
        game_opponent: 'CHI',
        sleeper_points: 15.25,
        espn_points: null,
        fantasypros_pos_rank: 'WR3',
        weekly_position_rank: 3,
        weekly_position_tier: 1,
        dvp_rank: 12,
      }),
      row({ player_id: 'b', player_name: 'Odd, "Name"', position: 'TE', team: 'KC', game_opponent: 'DEN' }),
    ]
    const tags = new Map<string, RosterTag | null>([['a', 'mine'], ['b', null]])
    const csv = rankingsCsv(rows, new Map([['a', 1]]), tags)
    expect(csv.split('\n')).toEqual([
      'Rank,Player,Team,Pos,Status,Opp,Defense vs. position,Sleeper,ESPN,FantasyPros,Pos rank / tier,Roster',
      '1,Amon-Ra St. Brown,DET,WR,,CHI,12,15.25,,WR3,WR3 · tier 1,Mine',
      ',"Odd, ""Name""",KC,TE,,DEN,,,,,,',
    ])
  })
})

describe('buildCompareSections', () => {
  const field = (sections: ReturnType<typeof buildDetailSections>, title: string, label: string) =>
    sections.find((s) => s.title === title)!.fields.find((f) => f.label === label)!

  const a = row({ player_id: 'a', role_target_share: 0.3, role_depth_rank: 1, game_implied_team_total: 27 })
  const b = row({ player_id: 'b', role_target_share: 0.25, role_depth_rank: 2, game_implied_team_total: 27 })
  const c = row({ player_id: 'c', role_target_share: 0.1, role_depth_rank: 3, game_implied_team_total: 20 })

  it('tags only the best value across three players (17)', () => {
    const tone = (r: WeeklyPlayerContextRow) =>
      field(buildCompareSections(r, [a, b, c]), 'Role trend', 'Target share').tone
    expect(tone(a)).toBe('good')
    expect(tone(b)).toBeUndefined()
    expect(tone(c)).toBeUndefined()
  })

  it('tags neither of two players tied for best (18)', () => {
    const tone = (r: WeeklyPlayerContextRow) =>
      field(buildCompareSections(r, [a, b, c]), 'Game', 'Implied team total').tone
    expect(tone(a)).toBeUndefined()
    expect(tone(b)).toBeUndefined()
  })

  it('favors the lowest depth chart rank (19)', () => {
    const tone = (r: WeeklyPlayerContextRow) =>
      field(buildCompareSections(r, [a, b, c]), 'Role trend', 'Depth chart rank').tone
    expect(tone(a)).toBe('good')
    expect(tone(c)).toBeUndefined()
  })

  it('keeps a null unknown and never lets it win (20)', () => {
    const n = row({ player_id: 'n' })
    const sections = buildCompareSections(n, [a, n])
    expect(field(sections, 'Role trend', 'Target share').tone).toBe('unknown')
    // Nothing to beat: a lone known value is not tagged good against only missing ones.
    expect(field(buildCompareSections(a, [a, n]), 'Role trend', 'Target share').tone).toBeUndefined()
  })

  it('is the plain single-row panel for one player (21)', () => {
    const plain = buildDetailSections(a).map((s) =>
      s.title === 'Matchup & environment' ? { ...s, title: 'Game' } : s,
    )
    expect(buildCompareSections(a, [a])).toEqual(plain)
    expect(buildCompareSections(a, [a]).map((s) => s.title)).not.toContain('Matchup & environment')
  })
})


describe('missing reasons', () => {
  const rows = weeklyPlayerContextFixture

  it('availablePositionChips hides a position the league has no rows for, keeping ALL and FLEX', () => {
    const chips = availablePositionChips(rows.filter((row) => row.position !== 'P'))
    expect(chips).not.toContain('P')
    expect(chips).toContain('ALL')
    expect(chips).toContain('FLEX')
    const punter = { ...rows[0], position: 'P' }
    expect(availablePositionChips([...rows, punter])).toContain('P')
  })

  it('rankingsCsv keeps the projection numeric and puts the status in its own column', () => {
    const injured = { ...rows[0], sleeper_points: null, espn_points: null, injury_status: 'IR' }
    const ranks = new Map<string, number>()
    const [header, line] = rankingsCsv([injured], ranks, new Map()).split('\n')
    const columns = header.split(',')
    const cells = line.split(',')
    expect(columns).toContain('Status')
    expect(cells[columns.indexOf('Status')]).toBe('IR')
    expect(cells[columns.indexOf('Sleeper')]).toBe('')
    expect(cells[columns.indexOf('ESPN')]).toBe('')
    expect(line).not.toContain('Not projected')
  })
})
