/** Helpers shared by the Weekly and Rest-of-Season Rankings pages: tie-sharing ranks and the Mine / waiver sets a roster tag reads. */

import { fetchTable } from './exportFetch'
import { isAvailable, type Manifest } from './manifest'
import type { OptimalLineupRow, WaiverRankingRow } from './fixtures'
import type { BenchRow } from './lineupColumns'
import type { Availability } from './weeklyRankings'

/** Rank by `score` descending, ties sharing the better rank (1, 2, 2, 4); an item with a null
 * score gets no rank. */
export function rankByScore<T>(
  items: T[],
  id: (item: T) => string,
  score: (item: T) => number | null,
): Map<string, number> {
  const scored = items
    .map((item) => ({ id: id(item), score: score(item) }))
    .filter((entry): entry is { id: string; score: number } => entry.score != null)
    .sort((a, b) => b.score - a.score)
  const ranks = new Map<string, number>()
  scored.forEach((entry, index) => {
    const previous = scored[index - 1]
    ranks.set(entry.id, previous && previous.score === entry.score ? ranks.get(previous.id)! : index + 1)
  })
  return ranks
}

/** The player ids on my roster (lineup plus bench) and each waiver-listed player's availability,
 * read at `key`'s (league, season, week). `waivers` is null when no waiver file is listed for
 * that key, which a roster tag reads as Unknown; lineup and bench with no file read as empty. */
export async function fetchRosterTagInputs(
  manifest: Manifest,
  key: { league_key: string; season: number; week: number },
): Promise<{ mine: Set<string>; waivers: Map<string, Availability> | null }> {
  const fetchIfAvailable = <T,>(table: string): Promise<T[]> =>
    isAvailable(manifest, table, key) ? fetchTable<T[]>(manifest, table, key) : Promise.resolve([])
  const hasWaivers = isAvailable(manifest, 'waiver_rankings', key)
  const [lineup, bench, waiverRows] = await Promise.all([
    fetchIfAvailable<OptimalLineupRow>('optimal_lineup'),
    fetchIfAvailable<BenchRow>('optimal_lineup_bench'),
    fetchIfAvailable<WaiverRankingRow>('waiver_rankings'),
  ])
  const mine = new Set<string>()
  for (const entry of [...lineup, ...bench]) if (entry.player_id) mine.add(entry.player_id)
  if (!hasWaivers) return { mine, waivers: null }
  const waivers = new Map<string, Availability>()
  for (const entry of waiverRows) if (entry.player_id) waivers.set(entry.player_id, entry.availability)
  return { mine, waivers }
}
