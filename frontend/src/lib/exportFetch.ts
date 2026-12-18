/** One fetch shape for every file under `data/export/` (see src/export/build.py) — `cache:
 * 'no-store'` so a CDN's cached copy never answers in place of the real file, matching the
 * manifest's own freshness contract (docs/export-format-spike.md, #125) applied to every export
 * file, not just manifest.json.
 *
 * The URL differs by build (#130). `npm run dev`'s Vite plugin (vite.config.ts) serves
 * `data/export/` straight off disk at the file's own path, so a dev build fetches it directly. A
 * production build has no local warehouse to read — `api/data.ts` proxies to the private Vercel
 * Blob store instead, which is why only that build prefixes the request through it.
 *
 * Only `manifest.json` lives at the store's root. Every table file is published under
 * `generations/<id>/`, so a table file is fetched through `fetchTable`, which takes the manifest
 * and so can only name a path of the generation that manifest points to. */

import type { Manifest } from './manifest'

let onGenerationExpired: (() => void) | null = null

/** The app registers how to recover when a published generation's file is gone, which happens
 * once two newer publishes have deleted it: it re-reads the whole manifest (never one file) so
 * every page moves to one new snapshot together. */
export function setGenerationExpiredHandler(handler: (() => void) | null): void {
  onGenerationExpired = handler
}

export async function fetchExportFile<T>(path: string): Promise<T> {
  const url = import.meta.env.PROD ? `/api/data?pathname=${encodeURIComponent(path)}` : `/${path}`
  const response = await fetch(url, { cache: 'no-store' })
  if (!response.ok) {
    if (response.status === 404 && path.startsWith('generations/')) onGenerationExpired?.()
    throw new Error(`fetch failed for ${path}: ${response.status}`)
  }
  return response.json()
}

/** The `<table>/<league_key>/<season>-<week>.json` key scheme settled in #125 §2, under the
 * manifest's generation when published (`prod`), flat off disk in development, where
 * `data/export/` holds one build, and flat for the last schema-1 export, which has no generation. */
export function exportPath(
  manifest: Manifest,
  table: string,
  key: { league_key: string; season: number; week: number },
  prod: boolean = import.meta.env.PROD,
): string {
  const relative = `${table}/${key.league_key}/${key.season}-${key.week}.json`
  return prod && manifest.generation ? `generations/${manifest.generation}/${relative}` : relative
}

export function fetchTable<T>(
  manifest: Manifest,
  table: string,
  key: { league_key: string; season: number; week: number },
): Promise<T> {
  return fetchExportFile<T>(exportPath(manifest, table, key))
}
