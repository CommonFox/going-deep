/** Cases for the Matchup page's display rules, written before `matchup.ts`. Source: the ask for a
 * Matchup page in My league for weeks 16 and 17 — bye and eliminated states, a flag on starters with
 * no projection on either side, totals only (roadmap #136), no win probability or verdict (#114).
 */
import { describe, expect, it } from 'vitest'
import { manifestPointer } from './fixtures'
import { MATCHUP_WEEKS, flagLines, matchupSeason, sortedByWeek, stateLine, totalLabel, type MatchupRow } from './matchup'

function row(overrides: Partial<MatchupRow> = {}): MatchupRow {
  return {
    league_key: 'sleeper',
    season: 2026,
    week: 16,
    state: 'matchup',
    opponent_name: 'Rivals',
    my_total: 141.5,
    opponent_total: 133.25,
    my_unprojected: [],
    my_open_slots: 0,
    opponent_unprojected_count: 0,
    opponent_open_slots: 0,
    ...overrides,
  }
}

describe('MATCHUP_WEEKS', () => {
  it('is weeks 16 and 17', () => {
    expect(MATCHUP_WEEKS).toEqual([16, 17])
  })
})

describe('totalLabel', () => {
  it('shows two decimals', () => {
    expect(totalLabel(141.5)).toBe('141.50')
  })
  it('shows a real zero as 0.00 and a missing total as not projected, never zero', () => {
    expect(totalLabel(0)).toBe('0.00')
    expect(totalLabel(null)).toBe('Not projected')
  })
})

describe('stateLine', () => {
  it('names the opponent in a matchup and states no verdict', () => {
    const line = stateLine(row())
    expect(line).toBe('Against Rivals')
    expect(line).not.toMatch(/win|lose|favou?r|chance|%/i)
  })
  it('says a pending week has no opponent listed yet', () => {
    expect(stateLine(row({ state: 'pending', opponent_name: null, opponent_total: null }))).toBe(
      'Opponent not set yet — the league lists it once the round before is decided.',
    )
  })
  it('says a bye is a bye', () => {
    expect(stateLine(row({ state: 'bye', opponent_name: null, opponent_total: null }))).toBe(
      'Bye — no opponent this week.',
    )
  })
  it('says an eliminated team is out', () => {
    expect(stateLine(row({ state: 'eliminated', opponent_name: null, my_total: null }))).toBe(
      'Eliminated — out of the championship bracket.',
    )
  })
})

describe('flagLines', () => {
  it('is empty when every starter has a projection and every slot is filled', () => {
    expect(flagLines(row())).toEqual([])
  })
  it('names my unprojected starters', () => {
    expect(flagLines(row({ my_unprojected: ['Michael Dickson'] }))).toEqual([
      'No projection for your starter Michael Dickson — left out of your total.',
    ])
  })
  it('counts the opponent’s unprojected starters without naming them', () => {
    expect(flagLines(row({ opponent_unprojected_count: 2 }))).toEqual([
      'The opponent has 2 starters with no projection — left out of their total.',
    ])
    expect(flagLines(row({ opponent_unprojected_count: 1 }))).toEqual([
      'The opponent has 1 starter with no projection — left out of their total.',
    ])
  })
  it('flags open slots on either side', () => {
    expect(flagLines(row({ my_open_slots: 1, opponent_open_slots: 2 }))).toEqual([
      'Your lineup has 1 slot with no eligible player.',
      'The opponent’s lineup has 2 slots with no eligible player.',
    ])
  })
})

describe('matchupSeason', () => {
  const entry = (league_key: string, season: number, week: number, table = 'matchup_projection') => ({
    table, league_key, season, week,
  })
  it('reads the season off the selected league’s own matchup files in the manifest', () => {
    const manifest = {
      ...manifestPointer, built_at: '', schema_version: 2,
      available: [entry('espn', 2025, 16), entry('sleeper', 2026, 16), entry('sleeper', 2026, 15, 'optimal_lineup')],
    }
    expect(matchupSeason(manifest, 'sleeper')).toBe(2026)
    expect(matchupSeason(manifest, 'espn')).toBe(2025)
    expect(matchupSeason(manifest, 'yahoo')).toBeNull()
  })
})

describe('sortedByWeek', () => {
  it('orders rows by week and keeps only the matchup weeks', () => {
    const rows = [row({ week: 17 }), row({ week: 15 }), row({ week: 16 })]
    expect(sortedByWeek(rows).map((r) => r.week)).toEqual([16, 17])
  })
})
