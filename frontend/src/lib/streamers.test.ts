import { describe, expect, it } from 'vitest'
import { manifestPointer } from './fixtures'
import {
  STREAMER_CHIPS,
  buildStreamers,
  filterStreamers,
  latestStreamerWeek,
  latestTableWeek,
  streamerTag,
  rosteredIds,
  playoffWeeks,
  shownWeeks,
  streamersCsv,
  weekCell,
  type StreamerProjectionRow,
} from './streamers'

// A week's row for one player; the as-of week is 5 throughout, so the three shown weeks are 5, 6, 7.
function row(overrides: Partial<StreamerProjectionRow> & { target_week: number }): StreamerProjectionRow {
  return {
    league_key: 'sleeper',
    season: 2026,
    as_of_week: 5,
    player_id: 'K1',
    player_name: 'Kay Icker',
    position: 'K',
    team: 'KC',
    opponent: 'SF',
    is_bye: false,
    sleeper_points: null,
    inhouse_points: null,
    ...overrides,
  }
}

function weeks(points: Record<number, number | null>, extra: Partial<StreamerProjectionRow> = {}) {
  return Object.entries(points).map(([week, sleeper_points]) =>
    row({ target_week: Number(week), sleeper_points, ...extra }),
  )
}

describe('weekCell', () => {
  it('is BYE on a bye week, whatever number came with it', () => {
    expect(weekCell(row({ target_week: 6, is_bye: true, sleeper_points: 0 }))).toEqual({ kind: 'bye' })
  })
  it('is unknown, not zero, when Sleeper has no number', () => {
    expect(weekCell(row({ target_week: 6, sleeper_points: null }))).toEqual({ kind: 'unknown' })
  })
  it('keeps a real zero as a number', () => {
    expect(weekCell(row({ target_week: 6, sleeper_points: 0 }))).toEqual({ kind: 'points', points: 0 })
  })
  it('is unknown for a week with no row at all', () => {
    expect(weekCell(undefined)).toEqual({ kind: 'unknown' })
  })
})

describe('playoffWeeks', () => {
  it('is weeks 15 to 17 while the season is before them', () => {
    expect(playoffWeeks(5)).toEqual([15, 16, 17])
    expect(playoffWeeks(15)).toEqual([15, 16, 17])
  })
  it('is only the weeks still to come once they have started', () => {
    expect(playoffWeeks(16)).toEqual([16, 17])
  })
  it('is empty once the playoff weeks are over, so the column is not shown', () => {
    expect(playoffWeeks(18)).toEqual([])
  })
})

describe('buildStreamers', () => {
  it('shows this week and the next two, and their average', () => {
    const [player] = buildStreamers(weeks({ 5: 8, 6: 7, 7: 9, 8: 1 }), 5)
    expect(player.cells.map((c) => c.week)).toEqual([5, 6, 7])
    expect(player.average).toBe(8)
  })

  it('leaves a bye out of the average instead of counting it as zero', () => {
    const rows = [
      row({ target_week: 5, sleeper_points: 8 }),
      row({ target_week: 6, is_bye: true, opponent: null }),
      row({ target_week: 7, sleeper_points: 10 }),
    ]
    const [player] = buildStreamers(rows, 5)
    expect(player.cells[1].cell).toEqual({ kind: 'bye' })
    expect(player.average).toBe(9)
  })

  it('has no average when a played week has no number', () => {
    const [player] = buildStreamers(weeks({ 5: 8, 6: null, 7: 10 }), 5)
    expect(player.average).toBeNull()
  })

  it('has no average when all three weeks are byes', () => {
    const rows = [5, 6, 7].map((w) => row({ target_week: w, is_bye: true }))
    expect(buildStreamers(rows, 5)[0].average).toBeNull()
  })

  it('averages the playoff weeks left, bye excluded', () => {
    const rows = [
      ...weeks({ 5: 8, 6: 8, 7: 8, 15: 6, 17: 10 }),
      row({ target_week: 16, is_bye: true }),
    ]
    const [player] = buildStreamers(rows, 5)
    expect(player.playoffAverage).toBe(8)
  })

  it('has no playoff average when a playoff week a team plays has no number', () => {
    const [player] = buildStreamers(weeks({ 5: 8, 6: 8, 7: 8, 15: 6, 16: null, 17: 10 }), 5)
    expect(player.playoffAverage).toBeNull()
  })

  it('has no playoff average once no playoff weeks remain', () => {
    const [player] = buildStreamers(weeks({ 18: 5 }, { as_of_week: 18 }), 18)
    expect(player.playoffAverage).toBeNull()
  })

  it('carries the in-house number on the as-of week only, beside Sleeper and never mixed in', () => {
    const rows = [
      row({ target_week: 5, sleeper_points: 8, inhouse_points: 6 }),
      row({ target_week: 6, sleeper_points: 7 }),
      row({ target_week: 7, sleeper_points: 9 }),
    ]
    const [player] = buildStreamers(rows, 5)
    expect(player.inhouse).toBe(6)
    expect(player.average).toBe(8)
  })

  it('has unknown in-house points for a defense or a kicker the model skipped', () => {
    const [player] = buildStreamers(weeks({ 5: 8, 6: 7, 7: 9 }), 5)
    expect(player.inhouse).toBeNull()
  })

  it('groups rows by player, keeping one entry per player', () => {
    const rows = [
      ...weeks({ 5: 8, 6: 7, 7: 9 }),
      ...weeks({ 5: 4, 6: 4, 7: 4 }, { player_id: 'P1', player_name: 'Pat Unter', position: 'P' }),
    ]
    expect(buildStreamers(rows, 5).map((p) => p.player_id).sort()).toEqual(['K1', 'P1'])
  })
})

describe('position chips and filtering', () => {
  it('offers only the three positions the page covers, plus ALL', () => {
    expect(STREAMER_CHIPS).toEqual(['ALL', 'K', 'DST', 'P'])
  })
  it('filters to one position, or to everyone for ALL', () => {
    const rows = [
      ...weeks({ 5: 8, 6: 7, 7: 9 }),
      ...weeks({ 5: 4, 6: 4, 7: 4 }, { player_id: 'D1', player_name: 'Defense', position: 'DST' }),
    ]
    const built = buildStreamers(rows, 5)
    expect(filterStreamers(built, 'DST').map((p) => p.player_id)).toEqual(['D1'])
    expect(filterStreamers(built, 'ALL')).toHaveLength(2)
  })
})

describe('streamersCsv', () => {
  it('writes BYE for a bye, leaves unknown blank and never writes a zero for either', () => {
    const rows = [
      row({ target_week: 5, sleeper_points: 8.5, inhouse_points: 7 }),
      row({ target_week: 6, is_bye: true, opponent: null }),
      row({ target_week: 7, sleeper_points: null }),
    ]
    const built = buildStreamers(rows, 5)
    const tags = new Map([['K1', 'mine' as const]])
    const lines = streamersCsv(built, tags, 5).split('\n')
    expect(lines[0]).toBe(
      'Player,Team,Pos,Week 5,Week 6,Week 7,Average (weeks 5-7),Playoff average (weeks 15-17),In-house (week 5),Roster',
    )
    expect(lines[1]).toBe('Kay Icker,KC,K,8.5,BYE,,,,7,Mine')
  })

  it('drops the playoff column once no playoff weeks remain', () => {
    const built = buildStreamers(weeks({ 18: 5 }, { as_of_week: 18 }), 18)
    expect(streamersCsv(built, new Map(), 18).split('\n')[0]).not.toContain('Playoff')
  })
})

describe('latestStreamerWeek', () => {
  const entry = (league_key: string, week: number, table = 'streamer_projections') => ({
    table, league_key, season: 2026, week,
  })
  it('is the newest as-of week built for that league, so the page still renders when the current week in the manifest is a week ahead of the table', () => {
    const manifest = { built_at: '', schema_version: 2, ...manifestPointer, available: [entry('sleeper', 4), entry('sleeper', 5), entry('espn', 9)] }
    expect(latestStreamerWeek(manifest, 'sleeper', 2026)).toBe(5)
  })
  it('ignores other tables and other seasons', () => {
    const manifest = {
      built_at: '', schema_version: 2, ...manifestPointer,
      available: [entry('sleeper', 8, 'waiver_rankings'), { ...entry('sleeper', 12), season: 2025 }],
    }
    expect(latestStreamerWeek(manifest, 'sleeper', 2026)).toBeNull()
  })
})

describe('the window near the end of the season', () => {
  it('stops at week 17 instead of showing weeks 18 and 19', () => {
    expect(shownWeeks(5)).toEqual([5, 6, 7])
    expect(shownWeeks(16)).toEqual([16, 17])
    expect(shownWeeks(17)).toEqual([17])
    expect(shownWeeks(18)).toEqual([])
  })

  it('averages only the weeks that exist, so as-of week 16 still has an average', () => {
    const rows = weeks({ 16: 6, 17: 10 }, { as_of_week: 16 })
    const [player] = buildStreamers(rows, 16)
    expect(player.cells.map((c) => c.week)).toEqual([16, 17])
    expect(player.average).toBe(8)
    expect(player.playoffAverage).toBe(8)
  })

  it('writes a CSV header with only the weeks that exist', () => {
    const built = buildStreamers(weeks({ 16: 6, 17: 10 }, { as_of_week: 16 }), 16)
    expect(streamersCsv(built, new Map(), 16).split('\n')[0]).toBe(
      'Player,Team,Pos,Week 16,Week 17,Average (weeks 16-17),Playoff average (weeks 16-17),In-house (week 16),Roster',
    )
  })
})

describe('latestTableWeek', () => {
  it('finds the newest week of any table for one league and season', () => {
    const entry = (table: string, week: number) => ({ table, league_key: 'espn', season: 2026, week })
    const manifest = { built_at: '', schema_version: 2, ...manifestPointer, available: [entry('league_rosters', 4), entry('league_rosters', 6), entry('optimal_lineup', 9)] }
    expect(latestTableWeek(manifest, 'league_rosters', 'espn', 2026)).toBe(6)
    expect(latestTableWeek(manifest, 'league_rosters', 'sleeper', 2026)).toBeNull()
  })
})

describe('streamerTag', () => {
  const rostered = rosteredIds([
    { player_id: 'K2', is_mine: false },
    { player_id: 'SF', is_mine: false },
    { player_id: null, is_mine: false },
  ])
  it('is Mine for a player on my own roster, whatever the league rosters say', () => {
    expect(streamerTag('K1', new Set(['K1']), rostered)).toBe('mine')
  })
  it('is Mine for my team in league_rosters too', () => {
    const mineRostered = rosteredIds([{ player_id: 'K5', is_mine: true }])
    expect(streamerTag('K5', new Set(), mineRostered)).toBe('mine')
  })
  it('is Rostered for a kicker or defense another team holds', () => {
    expect(streamerTag('K2', new Set(), rostered)).toBe('rostered')
    expect(streamerTag('SF', new Set(), rostered)).toBe('rostered')
  })
  it('is Free agent for one no team holds', () => {
    expect(streamerTag('K3', new Set(), rostered)).toBe('free_agent')
  })
  it('is unknown when no league_rosters file exists, not Free agent', () => {
    expect(streamerTag('K3', new Set(), null)).toBeNull()
  })
})
