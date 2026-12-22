/** `waiver_rankings` column definitions, shared between the real `/waiver` route (#129) and the
 * kitchen sink's gallery — same "one place" reasoning `lineupColumns.tsx` documents for #128, so
 * the two can't silently drift apart on the next shape change.
 *
 * Ported from `src/web/pages/waiver_board.py`'s `_points_label` and inline replacement-level
 * caption: a null weekly/ROS number reads as "Not projected", an ESPN-sourced weekly number is
 * tagged (ROS is never ESPN-sourced, so it's never tagged), and replacement_level_points is
 * checked for null on its own — not tied to player_id — exactly as the Streamlit page does. */

import type { Column } from '../components/DataTable/DataTable'
import type { WaiverBidHistoryRow, WaiverRankingRow } from './fixtures'
import { bestDropLabel, type WaiverPairRow } from './waiverPairs'
import { bidHistoryKey, bidHistoryLabel } from './bidHistory'
import { StatusBadge } from '../components/StatusBadge/StatusBadge'
import { NOT_PROJECTED } from './injuryStatus'
import styles from './waiverColumns.module.css'

function pointsLabel(points: number | null, source?: string | null) {
  if (points == null) return <span className="unknown">{NOT_PROJECTED}</span>
  const tag = source === 'espn' ? ' (ESPN proj)' : ''
  return `${points.toFixed(2)} pts${tag}`
}

export const waiverColumns: Column<WaiverRankingRow>[] = [
  {
    key: 'player',
    header: 'Player',
    render: (r) => (
      <>
        {r.player_id ? r.player_name : <span className="unknown">{r.player_name}</span>}
        {r.availability === 'on_waivers' && <span className={styles.badge}>on waivers</span>}
        <StatusBadge status={r.injury_status} source={r.injury_status_source} />
      </>
    ),
  },
  { key: 'position', header: 'Pos', accessor: (r) => r.position },
  {
    key: 'weekly',
    header: 'This week',
    sortable: true,
    accessor: (r) => r.weekly_points,
    render: (r) => pointsLabel(r.weekly_points, r.weekly_points_source),
  },
  {
    key: 'ros',
    header: 'Rest of season',
    sortable: true,
    accessor: (r) => r.ros_points,
    render: (r) => pointsLabel(r.ros_points),
  },
  {
    key: 'replacement',
    header: 'Replacement level',
    render: (r) =>
      r.replacement_level_points == null ? (
        <span className="unknown">Player not yet identified — no replacement-level context</span>
      ) : (
        `${r.position}, top ${r.starters_at_position} starters: ` +
        `${r.replacement_level_points.toFixed(2)} pts`
      ),
  },
]

/** The Sleeper-only FAAB column: appended to `waiverColumns` only for a league that published a
 * `waiver_bid_history` file (ESPN uses waiver order, so it has no bids to show). Not sortable — a
 * median and a failed count are two figures, and ranking by either would read as a bid ranking. */
export function withBidHistory(
  bids: Map<string, WaiverBidHistoryRow>,
): Column<WaiverRankingRow>[] {
  return [
    ...waiverColumns,
    {
      key: 'league_bids',
      header: 'League FAAB (similar adds)',
      render: (r) => {
        const label = bidHistoryLabel(bids.get(bidHistoryKey(r.player_id, r.player_name, r.position)))
        return label === '—' ? <span className="unknown">{label}</span> : label
      },
    },
  ]
}

/** Appends each free agent's best drop and what it does to the lineup. Not sortable: the figure
 * is a sentence, and the pairs table above already ranks by gain. */
export function withBestDrop(
  columns: Column<WaiverRankingRow>[],
  pairsByAdd: Map<string, WaiverPairRow[]>,
): Column<WaiverRankingRow>[] {
  return [
    ...columns,
    {
      key: 'best_drop',
      header: 'Best drop',
      render: (r) => {
        const label = bestDropLabel(r.player_id ? pairsByAdd.get(r.player_id)?.[0] : undefined)
        return label === '—' ? <span className="unknown">{label}</span> : label
      },
    },
  ]
}

export const pairColumns: Column<WaiverPairRow>[] = [
  { key: 'add', header: 'Add', render: (r) => `${r.add_player_name} (${r.add_position})` },
  { key: 'drop', header: 'Drop', render: (r) => `${r.drop_player_name} (${r.drop_position})` },
  {
    key: 'gain',
    header: 'Lineup gain',
    sortable: true,
    accessor: (r) => r.net_lineup_gain,
    render: (r) => `+${r.net_lineup_gain.toFixed(2)} pts`,
  },
  {
    key: 'lineup',
    header: 'Lineup total',
    render: (r) =>
      `${r.baseline_lineup_points.toFixed(2)} → ${r.swapped_lineup_points.toFixed(2)} pts`,
  },
]
