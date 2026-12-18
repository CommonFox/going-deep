/** The export manifest contract settled in docs/export-format-spike.md (#125) and built by
 * src/export/manifest.py (#126): a `built_at` timestamp fetched with `cache: 'no-store'`, a
 * `schema_version` to refuse a mismatch, and `available` so the app never has to probe with a
 * failed fetch to know which (table, league, season, week) combinations exist.
 *
 * It is also the pointer to one complete build: `generation` names the folder every other file
 * is read from, `tables` lists the tables that build was meant to hold, and `current_week` gives
 * each league's week. The app reads it once (App.tsx) and every page builds its paths from that
 * one copy, so no page can pair files of two builds. */

import { fetchExportFile } from './exportFetch'

export interface AvailableEntry {
  table: string;
  league_key: string;
  season: number;
  week: number;
}

export interface CurrentWeekEntry {
  league_key: string;
  season: number;
  week: number;
}

export interface Manifest {
  built_at: string;
  schema_version: number;
  /** null for the last schema-1 export, whose files sit flat at the store root. */
  generation: string | null;
  commit: string;
  tables: string[];
  current_week: CurrentWeekEntry[];
  available: AvailableEntry[];
}

/** The one manifest shape this build of the app can read; src/export/build.py's SCHEMA_VERSION. */
export const SUPPORTED_SCHEMA_VERSION = 2;

const isList = (value: unknown, entry: (item: unknown) => boolean) =>
  Array.isArray(value) && value.every(entry);
const isKey = (item: unknown) =>
  typeof item === 'object' &&
  item !== null &&
  typeof (item as CurrentWeekEntry).league_key === 'string' &&
  typeof (item as CurrentWeekEntry).season === 'number' &&
  typeof (item as CurrentWeekEntry).week === 'number';

/** The league a page should use: `selected` while the manifest still has it, else the first one. */
export function resolveLeague(leagueKeys: string[], selected: string): string {
  return leagueKeys.includes(selected) ? selected : (leagueKeys[0] ?? '');
}

/** Returns `raw` as a Manifest, or throws so the app shows its recoverable error rather than
 * blanks, a crash, or requests for `generations/undefined`: a version mismatch is named, and so is
 * the first pointer field a supported-version manifest lacks. */
export function parseManifest(raw: unknown): Manifest {
  const version = (raw as { schema_version?: unknown } | null)?.schema_version;
  if (version !== SUPPORTED_SCHEMA_VERSION) {
    throw new Error(
      `The published data uses schema version ${String(version)}, but this app reads version ` +
        `${SUPPORTED_SCHEMA_VERSION}. Reload to get the matching app, or publish a matching export.`,
    );
  }
  const manifest = raw as Record<string, unknown>;
  const fields: [string, boolean][] = [
    ['built_at', typeof manifest.built_at === 'string' && !Number.isNaN(Date.parse(manifest.built_at))],
    ['generation', typeof manifest.generation === 'string' && manifest.generation !== ''],
    ['tables', isList(manifest.tables, (item) => typeof item === 'string')],
    ['current_week', isList(manifest.current_week, isKey)],
    ['available', isList(manifest.available, (item) => isKey(item) && typeof (item as { table?: unknown }).table === 'string')],
  ];
  const bad = fields.find(([, valid]) => !valid);
  if (bad) throw new Error(`The published manifest is incomplete: ${bad[0]} is missing or malformed.`);
  return raw as Manifest;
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

/** Reads the pointer once. A schema-1 manifest is the export published before generations existed:
 * it is kept readable (flat paths, its week from `current_week.json`) until a schema-2 publish
 * succeeds, so a failed first publish leaves every page working. Any other version is refused. */
export async function fetchManifest(): Promise<Manifest> {
  const raw = await fetchExportFile<unknown>('manifest.json');
  if ((raw as { schema_version?: unknown } | null)?.schema_version !== 1) return parseManifest(raw);

  const legacy = raw as { built_at?: unknown; available?: unknown };
  if (typeof legacy.built_at !== 'string' || Number.isNaN(Date.parse(legacy.built_at))) {
    throw new Error('The published manifest is incomplete: built_at is missing or malformed.');
  }
  if (!Array.isArray(legacy.available)) {
    throw new Error('The published manifest is incomplete: available is missing or malformed.');
  }
  const available = legacy.available as AvailableEntry[];
  const current_week = await fetchExportFile<unknown>('current_week.json');
  if (!isList(current_week, isKey)) {
    throw new Error('The published manifest is incomplete: current_week is missing or malformed.');
  }
  return {
    built_at: legacy.built_at,
    schema_version: 1,
    generation: null,
    commit: '',
    tables: [...new Set(available.map((entry) => entry.table))],
    current_week: current_week as CurrentWeekEntry[],
    available,
  };
}

/** A league's current week from the manifest, or undefined when the manifest names none. */
export function currentWeekFor(manifest: Manifest, leagueKey: string): CurrentWeekEntry | undefined {
  return manifest.current_week.find((entry) => entry.league_key === leagueKey);
}

/** Whether the build behind `manifest` was meant to hold `table` at all. False means that build
 * predates the table, not that this week's file is missing: a page says so in its own words. */
export function isPublished(manifest: Manifest, table: string): boolean {
  return manifest.tables.includes(table);
}

/** What a page shows in place of itself when the build behind `manifest` never held its main
 * table, or null when the page should render. */
export function unpublishedMessage(manifest: Manifest, table: string, pageLabel: string): string | null {
  return isPublished(manifest, table) ? null : notPublishedMessage(pageLabel);
}

export function notPublishedMessage(pageLabel: string): string {
  return `${pageLabel} has not been published since this page shipped. It appears after the next data publish.`;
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
