/** The export manifest contract settled in docs/export-format-spike.md (#125) and built by
 * src/export/manifest.py (#126): a `built_at` timestamp fetched with `cache: 'no-store'`, a
 * `schema_version` to refuse a mismatch, and `available` so the app never has to probe with a
 * failed fetch to know which (table, league, season, week) combinations exist. */

import { fetchExportFile } from './exportFetch'

export interface AvailableEntry {
  table: string;
  league_key: string;
  season: number;
  week: number;
}

/** The second key shape (schema_version 2): files keyed by season alone, with no league or week —
 * the Stats explorer's `stats_player`, `stats_team_offense` and `stats_team_defense`. */
export interface AvailableSeasonEntry {
  table: string;
  season: number;
}

export interface Manifest {
  built_at: string;
  schema_version: number;
  available: AvailableEntry[];
  available_seasons: AvailableSeasonEntry[];
}

const MAX_AGE_MS = 24 * 60 * 60 * 1000;

/** None if the export is fresh enough, else a message naming when it was built — ported from
 * src/web/warehouse_status.py's `staleness_warning`, same 24h threshold and reasoning (waiver
 * claims and lineup calls both turn on injury/role news that can land at any hour). Pure, so the
 * rule is checkable without a clock. */
export function stalenessWarning(
  builtAt: Date,
  now: Date,
  maxAgeMs: number = MAX_AGE_MS,
): string | null {
  const ageMs = now.getTime() - builtAt.getTime();
  if (ageMs <= maxAgeMs) return null;

  const ageHours = Math.round(ageMs / 3_600_000);
  const maxAgeHours = Math.round(maxAgeMs / 3_600_000);
  const builtAtLabel = builtAt.toISOString().slice(0, 16).replace('T', ' ');
  return (
    `Data last exported ${builtAtLabel}, ${ageHours}h ago — older than the ${maxAgeHours}h this ` +
    'app expects. Numbers may be out of date until the warehouse is rebuilt.'
  );
}

/** Reads a manifest of either schema. A schema-1 export has no `available_seasons`; it becomes an
 * empty list rather than a refusal, so a frontend deployed before the next export publish still
 * loads every league-keyed page and only the Stats page reports that its files are not there yet. */
export function normalizeManifest(
  raw: Omit<Manifest, 'available_seasons'> & { available_seasons?: AvailableSeasonEntry[] },
): Manifest {
  return { ...raw, available_seasons: raw.available_seasons ?? [] };
}

export async function fetchManifest(): Promise<Manifest> {
  return normalizeManifest(await fetchExportFile('manifest.json'));
}

/** Seasons the manifest has a file for in `table`, newest first. */
export function availableSeasons(manifest: Manifest, table: string): number[] {
  return manifest.available_seasons
    .filter((entry) => entry.table === table)
    .map((entry) => entry.season)
    .sort((a, b) => b - a);
}

export function isSeasonAvailable(manifest: Manifest, table: string, season: number): boolean {
  return manifest.available_seasons.some(
    (entry) => entry.table === table && entry.season === season,
  );
}

/** Whether `table`'s file for `key` is in the manifest's `available` list — the check a page makes
 * before fetching, so it never has to probe with a fetch that 404s (see this module's own
 * docstring). One place for the four-field match, rather than each caller re-writing it per table
 * it checks. */
export function isAvailable(
  manifest: Manifest,
  table: string,
  key: { league_key: string; season: number; week: number },
): boolean {
  return manifest.available.some(
    (entry) =>
      entry.table === table &&
      entry.league_key === key.league_key &&
      entry.season === key.season &&
      entry.week === key.week,
  );
}

/** Every distinct `league_key` the manifest has a file for, sorted alphabetically for a
 * deterministic order — what #180's platform toggle offers, replacing the old combined
 * (league, season, week) dropdown. Data-driven off the manifest rather than a hardcoded
 * ESPN/Sleeper pair, same "never a dead end" reasoning `isAvailable` follows. */
export function distinctLeagueKeys(manifest: Manifest): string[] {
  return [...new Set(manifest.available.map((entry) => entry.league_key))].sort();
}
