/** GOD-54 complete-export part: every table path comes from the one manifest a page was given. */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { exportPath, fetchExportFile, fetchTable, setGenerationExpiredHandler } from './exportFetch'
import { fixtureManifest } from './fixtures'

const key = { league_key: 'sleeper', season: 2026, week: 15 }

describe('exportPath', () => {
  it('puts a published file under the generation the manifest names', () => {
    expect(exportPath(fixtureManifest, 'optimal_lineup', key, true)).toBe(
      'generations/20260913T120000Z-abc1234/optimal_lineup/sleeper/2026-15.json',
    )
  })

  it('reads the flat export directory in development, where one build sits on disk', () => {
    expect(exportPath(fixtureManifest, 'optimal_lineup', key, false)).toBe('optimal_lineup/sleeper/2026-15.json')
  })

  it('follows the manifest it is given: a lineup and a bench read from one manifest share a generation', () => {
    const next = { ...fixtureManifest, generation: '20260914T120000Z-def5678' }
    const lineup = exportPath(next, 'optimal_lineup', key, true)
    const bench = exportPath(next, 'optimal_lineup_bench', key, true)
    expect(lineup.split('/')[1]).toBe('20260914T120000Z-def5678')
    expect(bench.split('/')[1]).toBe(lineup.split('/')[1])
  })
})

describe('fetchTable in a production build', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.unstubAllEnvs()
  })

  it('requests the generation path through the data function', async () => {
    vi.stubEnv('PROD', true)
    const fetchMock = vi.fn(async () => ({ ok: true, status: 200, json: async () => [{ slot: 'QB' }] }))
    vi.stubGlobal('fetch', fetchMock)

    const rows = await fetchTable(fixtureManifest, 'optimal_lineup', key)

    expect(rows).toEqual([{ slot: 'QB' }])
    expect(fetchMock).toHaveBeenCalledWith(
      `/api/data?pathname=${encodeURIComponent('generations/20260913T120000Z-abc1234/optimal_lineup/sleeper/2026-15.json')}`,
      { cache: 'no-store' },
    )
  })
})

describe('a generation file that is gone', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.unstubAllEnvs()
    setGenerationExpiredHandler(null)
  })

  const notFound = () => vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 404 })))

  it('tells the app, which re-reads the whole manifest, then still fails this request', async () => {
    vi.stubEnv('PROD', true)
    notFound()
    const handler = vi.fn()
    setGenerationExpiredHandler(handler)

    await expect(fetchTable(fixtureManifest, 'optimal_lineup', key)).rejects.toThrow(/404/)
    expect(handler).toHaveBeenCalledTimes(1)
  })

  it('does not treat a missing pointer as an expired generation', async () => {
    vi.stubEnv('PROD', true)
    notFound()
    const handler = vi.fn()
    setGenerationExpiredHandler(handler)

    await expect(fetchExportFile('manifest.json')).rejects.toThrow(/404/)
    expect(handler).not.toHaveBeenCalled()
  })
})
