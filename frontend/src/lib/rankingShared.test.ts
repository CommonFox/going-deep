/** GOD-54 complete-export part: without a waiver file, tags cannot say Rostered. */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fixtureManifest } from './fixtures'
import { fetchRosterTagInputs } from './rankingShared'

const key = { league_key: 'sleeper', season: 2026, week: 2 }

describe('fetchRosterTagInputs', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('returns no waiver map when the manifest lists no waiver file for the week', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => [] })))
    const manifest = { ...fixtureManifest, available: fixtureManifest.available.filter((e) => e.table !== 'waiver_rankings') }

    const { waivers } = await fetchRosterTagInputs(manifest, key)

    expect(waivers).toBeNull()
  })

  it('returns the availability map when the waiver file exists', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
      ok: true,
      status: 200,
      json: async () => (url.includes('waiver_rankings') ? [{ player_id: 'p1', availability: 'on_waivers' }] : []),
    })))

    const { waivers } = await fetchRosterTagInputs(fixtureManifest, key)

    expect(waivers?.get('p1')).toBe('on_waivers')
  })
})
