/** Projection accuracy — how far each weekly projection source landed from what players actually
 * scored, by position, in the selected league's own scoring.
 *
 * Reads `projection_accuracy` (src/gold/projection_accuracy.py): scored on the snapshot of each
 * source taken before each player's own kickoff, for the weeks that have one, QB/RB/WR/TE who
 * played, both sources on the same player-weeks. The page says which weeks and does not turn the
 * numbers into a verdict beyond marking the lowest error per position. */

import { useEffect, useState } from 'react'
import { useLeague } from '../state/LeagueContext'
import { DataTable, type Column } from '../components/DataTable/DataTable'
import { StatTile } from '../components/StatTile/StatTile'
import { EmptyState } from '../components/EmptyState/EmptyState'
import { LoadingState } from '../components/LoadingState/LoadingState'
import { ErrorState } from '../components/ErrorState/ErrorState'
import { fetchExportFile } from '../lib/exportFetch'
import {
  accuracyFile,
  biasLabel,
  lowestErrorSources,
  orderedRows,
  sourceLabel,
  weeksLabel,
  type AccuracyRow,
} from '../lib/projectionAccuracy'
import styles from './ProjectionAccuracy.module.css'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; rows: AccuracyRow[] }

export function ProjectionAccuracy() {
  const { leagueKey, manifest } = useLeague()
  // Tagged with its league so the toggle never labels one league's rows as another's mid-fetch.
  const [loaded, setLoaded] = useState<{ leagueKey: string; state: State }>({
    leagueKey,
    state: { status: 'loading' },
  })
  const [retryToken, setRetryToken] = useState(0)
  const state: State = loaded.leagueKey === leagueKey ? loaded.state : { status: 'loading' }

  useEffect(() => {
    let cancelled = false
    const finish = (next: State) => {
      if (!cancelled) setLoaded({ leagueKey, state: next })
    }

    async function load() {
      try {
        const path = accuracyFile(manifest, leagueKey)
        if (path == null) return finish({ status: 'ready', rows: [] })
        finish({ status: 'ready', rows: await fetchExportFile<AccuracyRow[]>(path) })
      } catch (error) {
        finish({ status: 'error', message: error instanceof Error ? error.message : String(error) })
      }
    }

    load()
    return () => {
      cancelled = true
    }
  }, [leagueKey, manifest, retryToken])

  const rows = state.status === 'ready' ? orderedRows(state.rows) : []
  const lowest = lowestErrorSources(rows)

  if (state.status === 'loading') return <LoadingState label="Loading projection accuracy…" />
  if (state.status === 'error') {
    return (
      <ErrorState
        message={state.message}
        onRetry={() => {
          setLoaded({ leagueKey, state: { status: 'loading' } })
          setRetryToken((token) => token + 1)
        }}
      />
    )
  }
  if (rows.length === 0) {
    return (
      <div>
        <h1>Projection accuracy</h1>
        <EmptyState message="No projection has been scored yet: a week needs a snapshot taken before kickoff and played games." />
      </div>
    )
  }

  const columns: Column<AccuracyRow>[] = [
    { key: 'position', header: 'Pos', sortable: true, accessor: (r) => r.position },
    {
      key: 'source',
      header: 'Source',
      sortable: true,
      accessor: (r) => sourceLabel(r.source),
      render: (r) => (
        <span className={lowest[r.position] === r.source ? styles.best : undefined}>
          {sourceLabel(r.source)}
          {lowest[r.position] === r.source ? ' · lowest error' : ''}
        </span>
      ),
    },
    { key: 'n', header: 'Player-weeks', sortable: true, accessor: (r) => r.n },
    { key: 'mae', header: 'Avg miss (pts)', sortable: true, accessor: (r) => r.mae, render: (r) => r.mae.toFixed(2) },
    { key: 'rmse', header: 'RMSE', sortable: true, accessor: (r) => r.rmse, render: (r) => r.rmse.toFixed(2) },
    { key: 'bias', header: 'Bias', sortable: true, accessor: (r) => r.bias, render: (r) => biasLabel(r.bias) },
    {
      key: 'rank_corr',
      header: 'Rank corr.',
      sortable: true,
      accessor: (r) => r.rank_corr,
      render: (r) => (r.rank_corr == null ? <span className="unknown">—</span> : r.rank_corr.toFixed(2)),
    },
  ]

  const overall = rows.filter((r) => r.position === 'ALL')
  const first = rows[0]

  return (
    <div>
      <h1>Projection accuracy</h1>
      <p className="mono caption">
        {first.season} season · {weeksLabel(first.weeks)} · scored in this league’s rules
      </p>
      <p className="caption">
        Each projection is the last snapshot of that source taken before the player’s own kickoff,
        compared with what he scored. Only QB, RB, WR and TE who played are counted, and both sources
        are scored on the same player-weeks.
      </p>

      <div className={styles.tiles}>
        {overall.map((r) => (
          <StatTile key={r.source} label={`${sourceLabel(r.source)} avg miss`} value={`${r.mae.toFixed(2)} pts`} />
        ))}
      </div>

      <div className={styles.tableScroll}>
        <DataTable columns={columns} rows={rows} rowKey={(r) => `${r.position}-${r.source}`} />
      </div>

      <ul className={`caption ${styles.notes}`}>
        <li>Avg miss is the mean absolute difference from actual points; lower is better.</li>
        <li>Bias is projected minus actual: positive means the source runs high.</li>
        <li>Rank corr. is how well the source ordered players within each week, from −1 to 1.</li>
        <li>Few weeks are scored because kickoff snapshots exist only for the weeks the feeds were captured.</li>
      </ul>
    </div>
  )
}
