/** Helpers shared by the Weekly and Rest-of-Season Rankings pages: tie-sharing ranks, CSV cells,
 * Copy / Download, and the Mine / waiver sets a roster tag reads. */

import { fetchExportFile, tableFilePath } from './exportFetch'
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

export function csvCell(value: string | number | null | undefined): string {
  if (value == null) return ''
  const text = String(value)
  return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

/** Resolves to the message to show beside the Copy button. */
export async function copyText(text: string, rowCount: number): Promise<string> {
  try {
    await navigator.clipboard.writeText(text)
    return `Copied ${rowCount} rows`
  } catch {
    return 'Copy failed — use Download CSV'
  }
}

export function downloadCsv(text: string, filename: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv' }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  // Revoking right after click() cancels the download in some browsers.
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** The player ids on my roster (lineup plus bench) and each waiver-listed player's availability,
 * read at `key`'s (league, season, week). A table with no file at that key reads as empty. */
export async function fetchRosterTagInputs(
  manifest: Manifest,
  key: { league_key: string; season: number; week: number },
): Promise<{ mine: Set<string>; waivers: Map<string, Availability> }> {
  const fetchIfAvailable = <T,>(table: string): Promise<T[]> =>
    isAvailable(manifest, table, key) ? fetchExportFile<T[]>(tableFilePath(table, key)) : Promise.resolve([])
  const [lineup, bench, waiverRows] = await Promise.all([
    fetchIfAvailable<OptimalLineupRow>('optimal_lineup'),
    fetchIfAvailable<BenchRow>('optimal_lineup_bench'),
    fetchIfAvailable<WaiverRankingRow>('waiver_rankings'),
  ])
  const mine = new Set<string>()
  for (const entry of [...lineup, ...bench]) if (entry.player_id) mine.add(entry.player_id)
  const waivers = new Map<string, Availability>()
  for (const entry of waiverRows) if (entry.player_id) waivers.set(entry.player_id, entry.availability)
  return { mine, waivers }
}
