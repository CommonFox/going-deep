/** Manifest reading for the season-keyed Stats files (second key shape, schema_version 2).
 *
 * 1. `normalizeManifest` keeps `available_seasons` when present and substitutes an empty list for a
 *    schema-1 manifest that lacks it — an older hosted export must not break every page.
 * 2. `availableSeasons` lists a table's seasons newest first and only that table's.
 * 3. `isSeasonAvailable` is true only for a (table, season) the manifest names.
 * 4. `seasonFilePath` is `<table>/<season>.json`, the layout src/export/build.py writes.
 */

import { describe, expect, it } from 'vitest'
import { availableSeasons, isSeasonAvailable, normalizeManifest } from './manifest'
import { seasonFilePath } from './exportFetch'

const BASE = { built_at: '2026-09-13T12:00:00Z', available: [] }

describe('season-keyed manifest entries', () => {
  it('reads available_seasons from a schema-2 manifest', () => {
    const manifest = normalizeManifest({
      ...BASE,
      schema_version: 2,
      available_seasons: [{ table: 'stats_player', season: 2024 }],
    })
    expect(manifest.available_seasons).toEqual([{ table: 'stats_player', season: 2024 }])
  })

  it('gives a schema-1 manifest an empty season list', () => {
    const manifest = normalizeManifest({ ...BASE, schema_version: 1 })
    expect(manifest.available_seasons).toEqual([])
  })

  it('lists one table\'s seasons newest first', () => {
    const manifest = normalizeManifest({
      ...BASE,
      schema_version: 2,
      available_seasons: [
        { table: 'stats_player', season: 2018 },
        { table: 'stats_team_defense', season: 2025 },
        { table: 'stats_player', season: 2025 },
        { table: 'stats_player', season: 2022 },
      ],
    })
    expect(availableSeasons(manifest, 'stats_player')).toEqual([2025, 2022, 2018])
    expect(availableSeasons(manifest, 'stats_team_offense')).toEqual([])
  })

  it('checks a table and season together', () => {
    const manifest = normalizeManifest({
      ...BASE,
      schema_version: 2,
      available_seasons: [{ table: 'stats_player', season: 2024 }],
    })
    expect(isSeasonAvailable(manifest, 'stats_player', 2024)).toBe(true)
    expect(isSeasonAvailable(manifest, 'stats_player', 2023)).toBe(false)
    expect(isSeasonAvailable(manifest, 'stats_team_defense', 2024)).toBe(false)
  })

  it('builds the season file path', () => {
    expect(seasonFilePath('stats_team_offense', 2025)).toBe('stats_team_offense/2025.json')
  })
})
