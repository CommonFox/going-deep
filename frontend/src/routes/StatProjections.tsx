/** Stat Projections — every player's projected passing, rushing and receiving line for the current
 * week, with the team's implied total; sortable, filterable by position, team and name, with Copy
 * and CSV.
 *
 * Reads one export, `weekly_stat_projections`, for the current (league, season, week) from
 * `current_week.json`. The line is Sleeper's projection, identical in both leagues, so the
 * platform toggle only picks which file is read. */

import { useEffect, useMemo, useState } from 'react'
import { useLeague } from '../state/LeagueContext'
import { DataTable, type Column } from '../components/DataTable/DataTable'
import { EmptyState } from '../components/EmptyState/EmptyState'
import { LoadingState } from '../components/LoadingState/LoadingState'
import { ErrorState } from '../components/ErrorState/ErrorState'
import { fetchManifest, isAvailable } from '../lib/manifest'
import { fetchCurrentWeek } from '../lib/currentWeek'
import { fetchExportFile, tableFilePath } from '../lib/exportFetch'
import { getRowKey } from '../lib/rowKey'
import {
  STAT_POSITION_CHIPS,
  filterStatRows,
  statProjectionsCsv,
  teamOptions,
  type StatProjectionRow,
} from '../lib/statProjections'
import styles from './StatProjections.module.css'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; rows: StatProjectionRow[]; season: number; week: number; available: boolean }

const NO_ROWS: StatProjectionRow[] = []

function unknown(text = '—') {
  return <span className="unknown">{text}</span>
}

function stat(read: (row: StatProjectionRow) => number | null, digits: number, key: string, header: string): Column<StatProjectionRow> {
  return {
    key,
    header,
    sortable: true,
    accessor: read,
    render: (row) => {
      const value = read(row)
      return value == null ? unknown() : value.toFixed(digits)
    },
  }
}

const COLUMNS: Column<StatProjectionRow>[] = [
  { key: 'player', header: 'Player', sortable: true, accessor: (r) => r.player_name },
  { key: 'position', header: 'Pos', sortable: true, accessor: (r) => r.position },
  { key: 'team', header: 'Team', sortable: true, accessor: (r) => r.team, render: (r) => r.team ?? unknown() },
  { key: 'opponent', header: 'Opp', sortable: true, accessor: (r) => r.opponent, render: (r) => r.opponent ?? unknown('bye') },
  stat((r) => r.implied_team_total, 1, 'implied', 'Team implied total'),
  stat((r) => r.pass_att, 1, 'pass_att', 'Pass att'),
  stat((r) => r.pass_yd, 1, 'pass_yd', 'Pass yds'),
  stat((r) => r.pass_td, 2, 'pass_td', 'Pass TD'),
  stat((r) => r.pass_int, 2, 'pass_int', 'INT'),
  stat((r) => r.rush_att, 1, 'rush_att', 'Rush att'),
  stat((r) => r.rush_yd, 1, 'rush_yd', 'Rush yds'),
  stat((r) => r.rush_td, 2, 'rush_td', 'Rush TD'),
  stat((r) => r.rec_tgt, 1, 'rec_tgt', 'Targets'),
  stat((r) => r.rec, 1, 'rec', 'Rec'),
  stat((r) => r.rec_yd, 1, 'rec_yd', 'Rec yds'),
  stat((r) => r.rec_td, 2, 'rec_td', 'Rec TD'),
  stat((r) => r.fum_lost, 2, 'fum_lost', 'Fumbles lost'),
]

export function StatProjections() {
  const { leagueKey } = useLeague()
  const [state, setState] = useState<State>({ status: 'loading' })
  const [retryToken, setRetryToken] = useState(0)
  const [position, setPosition] = useState('ALL')
  const [team, setTeam] = useState('ALL')
  const [query, setQuery] = useState('')
  const [copyStatus, setCopyStatus] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false

    async function load() {
      setState({ status: 'loading' })
      try {
        const [manifest, currentWeeks] = await Promise.all([fetchManifest(), fetchCurrentWeek()])
        const current = currentWeeks.find((entry) => entry.league_key === leagueKey)
        if (!current) throw new Error(`no current week published for league "${leagueKey}"`)

        const available = isAvailable(manifest, 'weekly_stat_projections', current)
        const rows = available
          ? await fetchExportFile<StatProjectionRow[]>(tableFilePath('weekly_stat_projections', current))
          : []
        if (!cancelled) setState({ status: 'ready', rows, season: current.season, week: current.week, available })
      } catch (error) {
        if (!cancelled) {
          setState({ status: 'error', message: error instanceof Error ? error.message : String(error) })
        }
      }
    }

    load()
    return () => {
      cancelled = true
    }
  }, [leagueKey, retryToken])

  const rows = state.status === 'ready' ? state.rows : NO_ROWS
  const teams = useMemo(() => teamOptions(rows), [rows])
  const filtered = useMemo(() => filterStatRows(rows, { position, team, query }), [rows, position, team, query])

  if (state.status === 'loading') return <LoadingState label="Loading stat projections…" />
  if (state.status === 'error') {
    return <ErrorState message={state.message} onRetry={() => setRetryToken((token) => token + 1)} />
  }

  const { season, week } = state
  if (rows.length === 0) {
    return <EmptyState message={`No stat projections for week ${week} yet.`} />
  }

  // The same order the table opens in, so a copied or downloaded file matches the first screen.
  const csv = () =>
    statProjectionsCsv(
      filtered.slice().sort(
        (a, b) => (b.implied_team_total ?? -Infinity) - (a.implied_team_total ?? -Infinity)
          || a.player_name.localeCompare(b.player_name),
      ),
    )

  async function copyCsv() {
    try {
      await navigator.clipboard.writeText(csv())
      setCopyStatus(`Copied ${filtered.length} rows`)
    } catch {
      setCopyStatus('Copy failed — use Download CSV')
    }
  }

  function downloadCsv() {
    const url = URL.createObjectURL(new Blob([csv()], { type: 'text/csv' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `stat-projections-${leagueKey}-${season}-w${week}.csv`
    link.click()
    // Revoking right after click() cancels the download in some browsers.
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <div className={styles.page}>
      <h1>Stat Projections</h1>
      <p className="mono caption">
        Week {week} · {season} season · Sleeper projections
      </p>

      <div className={styles.controls}>
        <div className={styles.chips} role="group" aria-label="Position">
          {STAT_POSITION_CHIPS.map((chip) => (
            <button
              key={chip}
              type="button"
              className={`mono ${styles.chip}`}
              aria-pressed={position === chip}
              onClick={() => setPosition(chip)}
            >
              {chip}
            </button>
          ))}
        </div>
        <select className={styles.select} aria-label="Team" value={team} onChange={(event) => setTeam(event.target.value)}>
          <option value="ALL">All teams</option>
          {teams.map((abbr) => (
            <option key={abbr} value={abbr}>{abbr}</option>
          ))}
        </select>
        <input
          type="search"
          className={styles.input}
          placeholder="Filter by name"
          aria-label="Filter players by name"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <div className={styles.actions}>
          <button type="button" className={styles.button} onClick={copyCsv}>Copy</button>
          <button type="button" className={styles.button} onClick={downloadCsv}>Download CSV</button>
          <span className={`mono ${styles.status}`} role="status">{copyStatus}</span>
        </div>
      </div>

      <p className="mono caption">{filtered.length} players</p>

      {filtered.length === 0 ? (
        <EmptyState message="No players match this filter." />
      ) : (
        <div className={styles.tableScroll}>
          <DataTable
            columns={COLUMNS}
            rows={filtered}
            rowKey={(row, index) => getRowKey(row.player_id, row.player_name, row.position, index)}
            defaultSortKey="implied"
            defaultSortDir="desc"
          />
        </div>
      )}
    </div>
  )
}
