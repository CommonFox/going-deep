/** Display rules for `/projection-accuracy`, over `projection_accuracy`
 * (src/gold/projection_accuracy.py): one row per (source, position) plus a pooled ALL row per
 * source, scored on kickoff snapshots in the league's own scoring. */

import type { Manifest } from './manifest'

export interface AccuracyRow {
  league_key: string
  season: number
  as_of_week: number
  source: string
  position: string
  n: number
  /** Comma-separated weeks that had a kickoff snapshot, e.g. "2,3,4,15". */
  weeks: string
  mae: number
  rmse: number
  /** Projected minus actual: positive over-projects. */
  bias: number
  /** Within-week Spearman, averaged; null when no week had enough players. */
  rank_corr: number | null
}

const POSITION_ORDER = ['ALL', 'QB', 'RB', 'WR', 'TE']
const SOURCE_ORDER = ['sleeper', 'espn']

const SOURCE_LABELS: Record<string, string> = { sleeper: 'Sleeper', espn: 'ESPN' }

export function sourceLabel(source: string): string {
  return SOURCE_LABELS[source] ?? source
}

function rank(order: string[], value: string): number {
  const index = order.indexOf(value)
  return index === -1 ? order.length : index
}

export function orderedRows(rows: AccuracyRow[]): AccuracyRow[] {
  return [...rows].sort(
    (a, b) =>
      rank(POSITION_ORDER, a.position) - rank(POSITION_ORDER, b.position) ||
      rank(SOURCE_ORDER, a.source) - rank(SOURCE_ORDER, b.source),
  )
}

/** position -> the source with the strictly lowest mean absolute error there, compared at the two
 * decimals the page shows so a gap invisible in the table is never called a win. Positions with one
 * source scored, or a tie, are absent. */
export function lowestErrorSources(rows: AccuracyRow[]): Record<string, string> {
  const byPosition = new Map<string, AccuracyRow[]>()
  for (const item of rows) byPosition.set(item.position, [...(byPosition.get(item.position) ?? []), item])

  const lowest: Record<string, string> = {}
  for (const [position, group] of byPosition) {
    if (group.length < 2) continue
    const sorted = [...group].sort((a, b) => a.mae - b.mae)
    if (sorted[0].mae.toFixed(2) < sorted[1].mae.toFixed(2)) lowest[position] = sorted[0].source
  }
  return lowest
}

export function biasLabel(bias: number): string {
  const text = bias.toFixed(2)
  return bias > 0 ? `+${text}` : text.replace(/^-0\.00$/, '0.00')
}

export function weeksLabel(weeks: string): string {
  const list = weeks.split(',')
  return `${list.length} ${list.length === 1 ? 'week' : 'weeks'} (${list.join(', ')})`
}

/** The newest `projection_accuracy` file the manifest lists for the league, or null. */
export function accuracyFile(manifest: Manifest, leagueKey: string): string | null {
  const entries = manifest.available.filter(
    (entry) => entry.table === 'projection_accuracy' && entry.league_key === leagueKey,
  )
  if (entries.length === 0) return null
  const newest = entries.reduce((a, b) => (b.week > a.week ? b : a))
  return `projection_accuracy/${newest.league_key}/${newest.season}-${newest.week}.json`
}
