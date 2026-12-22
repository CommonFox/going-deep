/** Cases for the Projection accuracy page's display rules, written before `projectionAccuracy.ts`.
 * Source: the ask for a Stats page measuring each projection source's accuracy by position against
 * actuals in league scoring, from kickoff snapshots (src/gold/projection_accuracy.py).
 */
import { describe, expect, it } from 'vitest'
import {
  accuracyFile,
  biasLabel,
  lowestErrorSources,
  orderedRows,
  sourceLabel,
  weeksLabel,
  type AccuracyRow,
} from './projectionAccuracy'
import type { Manifest } from './manifest'

function row(overrides: Partial<AccuracyRow> = {}): AccuracyRow {
  return {
    league_key: 'sleeper',
    season: 2026,
    as_of_week: 15,
    source: 'sleeper',
    position: 'WR',
    n: 315,
    weeks: '2,3,4,15',
    mae: 3.65,
    rmse: 5.58,
    bias: -0.7,
    rank_corr: 0.68,
    ...overrides,
  }
}

describe('orderedRows', () => {
  it('lists the pooled ALL rows first, then QB, RB, WR, TE, each with Sleeper before ESPN', () => {
    const rows = [
      row({ position: 'TE', source: 'espn' }),
      row({ position: 'ALL', source: 'espn' }),
      row({ position: 'QB', source: 'sleeper' }),
      row({ position: 'ALL', source: 'sleeper' }),
      row({ position: 'QB', source: 'espn' }),
    ]

    expect(orderedRows(rows).map((r) => `${r.position}/${r.source}`)).toEqual([
      'ALL/sleeper',
      'ALL/espn',
      'QB/sleeper',
      'QB/espn',
      'TE/espn',
    ])
  })
})

describe('lowestErrorSources', () => {
  it('names the source with the lowest mean absolute error at each position', () => {
    const rows = [
      row({ position: 'WR', source: 'sleeper', mae: 3.65 }),
      row({ position: 'WR', source: 'espn', mae: 4.25 }),
      row({ position: 'RB', source: 'sleeper', mae: 3.73 }),
      row({ position: 'RB', source: 'espn', mae: 3.65 }),
    ]

    expect(lowestErrorSources(rows)).toEqual({ WR: 'sleeper', RB: 'espn' })
  })

  it('names no source on a tie, because neither is more accurate', () => {
    const rows = [
      row({ position: 'QB', source: 'sleeper', mae: 5.0 }),
      row({ position: 'QB', source: 'espn', mae: 5.0 }),
    ]

    expect(lowestErrorSources(rows)).toEqual({})
  })

  it('names no source when the gap is smaller than the two decimals shown', () => {
    const rows = [
      row({ position: 'ALL', source: 'sleeper', mae: 4.1862 }),
      row({ position: 'ALL', source: 'espn', mae: 4.1876 }),
    ]

    expect(lowestErrorSources(rows)).toEqual({})
  })

  it('names no source for a position only one source was scored at', () => {
    expect(lowestErrorSources([row({ position: 'TE', source: 'espn' })])).toEqual({})
  })
})

describe('biasLabel', () => {
  it('signs bias and reads a positive one as over-projecting', () => {
    expect(biasLabel(0.325)).toBe('+0.33')
    expect(biasLabel(-0.7)).toBe('-0.70')
    expect(biasLabel(0)).toBe('0.00')
  })
})

describe('weeksLabel', () => {
  it('lists the weeks with a plural-aware count', () => {
    expect(weeksLabel('2,3,4,15')).toBe('4 weeks (2, 3, 4, 15)')
    expect(weeksLabel('15')).toBe('1 week (15)')
  })
})

describe('sourceLabel', () => {
  it('names the sources as people know them', () => {
    expect(sourceLabel('sleeper')).toBe('Sleeper')
    expect(sourceLabel('espn')).toBe('ESPN')
  })
})

describe('accuracyFile', () => {
  const manifest: Manifest = {
    built_at: '2026-12-22T00:00:00+00:00',
    schema_version: 1,
    available: [
      { table: 'projection_accuracy', league_key: 'sleeper', season: 2026, week: 4 },
      { table: 'projection_accuracy', league_key: 'sleeper', season: 2026, week: 15 },
      { table: 'projection_accuracy', league_key: 'espn', season: 2026, week: 15 },
      { table: 'matchup_projection', league_key: 'sleeper', season: 2026, week: 16 },
    ],
  }

  it('is the newest file of the selected league', () => {
    expect(accuracyFile(manifest, 'sleeper')).toBe('projection_accuracy/sleeper/2026-15.json')
  })

  it('is null when the league has none', () => {
    expect(accuracyFile(manifest, 'yahoo')).toBeNull()
  })
})
