/** Ported from `tests/test_web_warehouse_status.py` when `src/web/` was retired (#130) — same
 * three cases, same boundary, now against `stalenessWarning` instead of Python's
 * `staleness_warning`. Keeps the rule's test coverage from disappearing along with the Streamlit
 * app it used to live next to. */

import { afterEach, describe, expect, it, vi } from 'vitest'
import { fixtureManifest, manifestPointer } from './fixtures'
import { exportPath } from './exportFetch'
import {
  currentWeekFor, distinctLeagueKeys, resolveLeague, parseManifest, fetchManifest, isPublished, notPublishedMessage, stalenessWarning, unpublishedMessage,
} from './manifest'
import type { Manifest } from './manifest'

const NOW = new Date('2026-09-13T12:00:00Z')
const MAX_AGE_MS = 24 * 60 * 60 * 1000

describe('stalenessWarning', () => {
  it('gives no warning for an export built today', () => {
    const builtAt = new Date(NOW.getTime() - 3 * 60 * 60 * 1000)
    expect(stalenessWarning(builtAt, NOW)).toBeNull()
  })

  it('warns and reports when a stale export was built', () => {
    const builtAt = new Date(NOW.getTime() - 6 * 24 * 60 * 60 * 1000)
    const message = stalenessWarning(builtAt, NOW)
    expect(message).not.toBeNull()
    expect(message).toContain(builtAt.toISOString().slice(0, 16).replace('T', ' '))
  })

  it('treats the configured window as still fresh at its exact edge, stale a minute past it', () => {
    expect(stalenessWarning(new Date(NOW.getTime() - MAX_AGE_MS), NOW)).toBeNull()
    expect(stalenessWarning(new Date(NOW.getTime() - MAX_AGE_MS - 60_000), NOW)).not.toBeNull()
  })
})

describe('distinctLeagueKeys', () => {
  it('dedupes league_key across every table/season/week combination', () => {
    const manifest: Manifest = {
      built_at: NOW.toISOString(),
      schema_version: 2,
      ...manifestPointer,
      available: [
        { table: 'optimal_lineup', league_key: 'sleeper', season: 2026, week: 2 },
        { table: 'optimal_lineup', league_key: 'sleeper', season: 2026, week: 3 },
        { table: 'waiver_rankings', league_key: 'sleeper', season: 2026, week: 2 },
        { table: 'optimal_lineup', league_key: 'espn', season: 2026, week: 2 },
      ],
    }
    expect(distinctLeagueKeys(manifest)).toEqual(['espn', 'sleeper'])
  })

  it('sorts alphabetically regardless of the order entries appear in', () => {
    const manifest: Manifest = {
      built_at: NOW.toISOString(),
      schema_version: 2,
      ...manifestPointer,
      available: [
        { table: 'optimal_lineup', league_key: 'sleeper', season: 2026, week: 2 },
        { table: 'optimal_lineup', league_key: 'espn', season: 2026, week: 2 },
      ],
    }
    expect(distinctLeagueKeys(manifest)).toEqual(['espn', 'sleeper'])
  })

  it('returns an empty list when the manifest has no available entries', () => {
    const manifest: Manifest = { built_at: NOW.toISOString(), schema_version: 2, ...manifestPointer, available: [] }
    expect(distinctLeagueKeys(manifest)).toEqual([])
  })
})

/** GOD-54 complete-export part: the manifest is the pointer to one build. */
describe('fetchManifest schema refusal', () => {
  afterEach(() => vi.unstubAllGlobals())

  const serve = (body: unknown) =>
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => body })))

  it('refuses a manifest of a schema version this app does not read', async () => {
    serve({ schema_version: 3, built_at: 'x', available: [] })
    await expect(fetchManifest()).rejects.toThrow(/schema version 3/)
  })

  it('refuses a manifest with no schema version at all', async () => {
    serve({ built_at: 'x', available: [] })
    await expect(fetchManifest()).rejects.toThrow(/schema version undefined/)
  })

  it('reads a manifest of the supported version whole', async () => {
    serve({ ...fixtureManifest })
    await expect(fetchManifest()).resolves.toEqual(fixtureManifest)
  })
})

describe('isPublished', () => {
  it('is true only for a table the build was meant to hold', () => {
    expect(isPublished(fixtureManifest, 'waiver_rankings')).toBe(true)
    expect(isPublished(fixtureManifest, 'streamer_projections')).toBe(false)
  })

  it('is independent of whether this week has a file: a listed table with no entry is not unpublished', () => {
    const noWeekFile: Manifest = { ...fixtureManifest, available: [] }
    expect(isPublished(noWeekFile, 'waiver_rankings')).toBe(true)
  })

  it('has a message that says the page has not been published since it shipped, not an error', () => {
    const message = notPublishedMessage('Streamers')
    expect(message).toMatch(/has not been published since this page shipped/)
    expect(message).not.toMatch(/error|failed/i)
  })
})

describe('currentWeekFor', () => {
  it('reads each league week from the manifest', () => {
    expect(currentWeekFor(fixtureManifest, 'espn')).toEqual({ league_key: 'espn', season: 2026, week: 2 })
    expect(currentWeekFor(fixtureManifest, 'yahoo')).toBeUndefined()
  })
})

describe('unpublishedMessage', () => {
  it('names the page when its main table is not in the manifest, and is null when it is', () => {
    expect(unpublishedMessage(fixtureManifest, 'streamer_projections', 'Streamers')).toBe(
      notPublishedMessage('Streamers'),
    )
    expect(unpublishedMessage(fixtureManifest, 'waiver_rankings', 'Waiver')).toBeNull()
  })
})

describe('parseManifest pointer validation', () => {
  it.each(['generation', 'tables', 'current_week', 'available', 'built_at'])(
    'refuses a supported-version manifest with no %s, so no request names generations/undefined',
    (field) => {
      const broken: Record<string, unknown> = { ...fixtureManifest }
      delete broken[field]
      expect(() => parseManifest(broken)).toThrow(new RegExp(field))
    },
  )

  it('refuses a generation that is not a non-empty string', () => {
    expect(() => parseManifest({ ...fixtureManifest, generation: '' })).toThrow(/generation/)
  })

  it('refuses a built_at that is not a date, which would crash the freshness banner', () => {
    expect(() => parseManifest({ ...fixtureManifest, built_at: 'not a date' })).toThrow(/built_at/)
  })

  it.each([
    ['current_week', [null]],
    ['current_week', [{ league_key: 'sleeper', season: '2026', week: 2 }]],
    ['available', [null]],
    ['available', [{ table: 'optimal_lineup', league_key: 'sleeper', season: 2026 }]],
    ['tables', [1]],
  ])('refuses a malformed entry in %s', (field, value) => {
    expect(() => parseManifest({ ...fixtureManifest, [field]: value })).toThrow(new RegExp(field))
  })

  it('returns a complete manifest unchanged', () => {
    expect(parseManifest(fixtureManifest)).toBe(fixtureManifest)
  })
})

/** GOD-54 complete-export part, a deliberate choice: keep the last schema-1 export readable until a
 * matching schema-2 publish succeeds, so a failed first publish leaves pages working. */
describe('fetchManifest on the last schema-1 export', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.unstubAllEnvs()
  })

  const legacy = {
    schema_version: 1,
    built_at: '2026-12-17T12:00:00+00:00',
    available: [
      { table: 'optimal_lineup', league_key: 'sleeper', season: 2026, week: 15 },
      { table: 'waiver_rankings', league_key: 'sleeper', season: 2026, week: 15 },
    ],
  }
  const weeks = [{ league_key: 'sleeper', season: 2026, week: 15 }]
  const serveLegacy = (manifest: unknown = legacy) =>
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => ({
        ok: true,
        status: 200,
        json: async () => (url.includes('current_week') ? weeks : manifest),
      })),
    )

  it('reads it with its tables taken from the files it lists and its week from current_week.json', async () => {
    serveLegacy()
    const manifest = await fetchManifest()
    expect(manifest.generation).toBeNull()
    expect(manifest.tables.sort()).toEqual(['optimal_lineup', 'waiver_rankings'])
    expect(manifest.current_week).toEqual(weeks)
    expect(manifest.available).toEqual(legacy.available)
  })

  it('keeps reading flat paths from it in a production build', async () => {
    vi.stubEnv('PROD', true)
    serveLegacy()
    const manifest = await fetchManifest()
    expect(exportPath(manifest, 'optimal_lineup', weeks[0])).toBe('optimal_lineup/sleeper/2026-15.json')
  })

  it('refuses a schema-1 manifest with no file list, so a broken old export is still an error', async () => {
    serveLegacy({ schema_version: 1, built_at: legacy.built_at })
    await expect(fetchManifest()).rejects.toThrow(/available/)
  })
})

describe('schema-1 current_week.json validation', () => {
  afterEach(() => vi.unstubAllGlobals())

  it.each([[null], [{}], [[null]], [[{ league_key: 'sleeper', season: 2026 }]]])(
    'refuses %j so no hub renders from it',
    async (weeks) => {
      vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
        ok: true,
        status: 200,
        json: async () => (url.includes('current_week')
          ? weeks
          : { schema_version: 1, built_at: '2026-12-17T12:00:00+00:00', available: [] }),
      })))
      await expect(fetchManifest()).rejects.toThrow(/current_week/)
    },
  )
})

describe('resolveLeague', () => {
  it('keeps a selection that still exists, so a refresh does not reset it', () => {
    expect(resolveLeague(['espn', 'sleeper'], 'sleeper')).toBe('sleeper')
  })

  it('falls back to the first league when the selected one is gone', () => {
    expect(resolveLeague(['espn', 'sleeper'], 'yahoo')).toBe('espn')
  })

  it('is empty when the manifest has no leagues', () => {
    expect(resolveLeague([], 'sleeper')).toBe('')
  })
})
