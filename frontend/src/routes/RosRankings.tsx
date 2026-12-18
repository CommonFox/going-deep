/** Rest-of-Season Rankings — every QB/RB/WR/TE ranked by `trade_value` (rest-of-season points over
 * the position's replacement level, the one scale that compares positions), with ROS points,
 * points per remaining game, position chips, search, sort, Copy/CSV and the Mine / Free agent /
 * Rostered tag.
 *
 * Reads `trade_value` (the newest file the manifest lists for the league) plus the same
 * `optimal_lineup`/`optimal_lineup_bench`/`waiver_rankings` exports Weekly Rankings tags from. The
 * platform toggle picks the league. Rank only: no verdict (roadmap #136). */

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
import type { OptimalLineupRow, TradeValueRow, WaiverRankingRow } from '../lib/fixtures'
import type { BenchRow } from '../lib/lineupColumns'
import { ROSTER_TAG_LABELS, rosterTag, type Availability, type RosterTag } from '../lib/weeklyRankings'
import { ROS_POSITION_CHIPS, filterPlayers, latestAvailable, overallRanks, rosCsv } from '../lib/rosRankings'
import styles from './RosRankings.module.css'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | {
      status: 'ready'
      rows: TradeValueRow[]
      mine: Set<string>
      waivers: Map<string, Availability>
      season: number
      week: number
    }

const NO_ROWS: TradeValueRow[] = []

function unknown(text = '—') {
  return <span className="unknown">{text}</span>
}

function one(value: number | null) {
  return value == null ? unknown() : value.toFixed(1)
}

export function RosRankings() {
  const { leagueKey } = useLeague()
  const [state, setState] = useState<State>({ status: 'loading' })
  const [retryToken, setRetryToken] = useState(0)
  const [position, setPosition] = useState<string>('ALL')
  const [query, setQuery] = useState('')
  const [copyStatus, setCopyStatus] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false

    async function load() {
      setState({ status: 'loading' })
      try {
        const [manifest, currentWeeks] = await Promise.all([fetchManifest(), fetchCurrentWeek()])
        const key = latestAvailable(manifest, 'trade_value', leagueKey)
        if (!key) throw new Error(`no rest-of-season values published for league "${leagueKey}"`)
        const rows = await fetchExportFile<TradeValueRow[]>(tableFilePath('trade_value', key))

        // The roster tag reads the schedule's current week, which can be a later week than
        // trade_value's; with no file for it the tag degrades to "Rostered"/unknown, not an error.
        const current = currentWeeks.find((entry) => entry.league_key === leagueKey)
        const fetchIfAvailable = <T,>(table: string): Promise<T[]> =>
          current && isAvailable(manifest, table, current)
            ? fetchExportFile<T[]>(tableFilePath(table, current))
            : Promise.resolve([])
        const [lineup, bench, waiverRows] = await Promise.all([
          fetchIfAvailable<OptimalLineupRow>('optimal_lineup'),
          fetchIfAvailable<BenchRow>('optimal_lineup_bench'),
          fetchIfAvailable<WaiverRankingRow>('waiver_rankings'),
        ])

        const mine = new Set<string>()
        for (const entry of [...lineup, ...bench]) if (entry.player_id) mine.add(entry.player_id)
        const waivers = new Map<string, Availability>()
        for (const entry of waiverRows) if (entry.player_id) waivers.set(entry.player_id, entry.availability)

        if (!cancelled) setState({ status: 'ready', rows, mine, waivers, season: key.season, week: key.week })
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
  const ranks = useMemo(() => overallRanks(rows), [rows])
  const tags = useMemo(() => {
    const map = new Map<string, RosterTag | null>()
    if (state.status !== 'ready') return map
    for (const row of rows) map.set(row.player_id, rosterTag(row.player_id, row.position, state.mine, state.waivers))
    return map
  }, [state, rows])
  const filtered = useMemo(() => filterPlayers(rows, position, query), [rows, position, query])

  const columns = useMemo<Column<TradeValueRow>[]>(
    () => [
      {
        key: 'rank',
        header: 'Rank',
        sortable: true,
        accessor: (r) => ranks.get(r.player_id) ?? null,
        render: (r) => (ranks.has(r.player_id) ? ranks.get(r.player_id) : unknown()),
      },
      { key: 'player', header: 'Player', sortable: true, accessor: (r) => r.player_name },
      { key: 'position', header: 'Pos', sortable: true, accessor: (r) => r.position },
      { key: 'team', header: 'Team', sortable: true, accessor: (r) => r.team, render: (r) => r.team ?? unknown() },
      {
        key: 'posRank',
        header: 'Pos rank',
        sortable: true,
        accessor: (r) => r.position_rank,
        render: (r) => (r.position_rank == null ? unknown() : `${r.position}${r.position_rank}`),
      },
      { key: 'ros', header: 'ROS points', sortable: true, accessor: (r) => r.ros_points, render: (r) => one(r.ros_points) },
      {
        key: 'perGame',
        header: 'Per game',
        sortable: true,
        accessor: (r) => r.ros_points_per_game,
        render: (r) => one(r.ros_points_per_game),
      },
      { key: 'value', header: 'Trade value', sortable: true, accessor: (r) => r.trade_value, render: (r) => one(r.trade_value) },
      {
        key: 'roster',
        header: 'Roster',
        render: (r) => {
          const tag = tags.get(r.player_id)
          if (!tag) return unknown()
          return <span className={styles.tag} data-tag={tag}>{ROSTER_TAG_LABELS[tag]}</span>
        },
      },
    ],
    [ranks, tags],
  )

  if (state.status === 'loading') return <LoadingState label="Loading rest-of-season rankings…" />
  if (state.status === 'error') {
    return <ErrorState message={state.message} onRetry={() => setRetryToken((token) => token + 1)} />
  }

  const { season, week } = state
  if (rows.length === 0) return <EmptyState message={`No rest-of-season projections as of week ${week} yet.`} />

  const csv = () =>
    rosCsv(
      filtered.slice().sort((a, b) => (ranks.get(a.player_id) ?? Infinity) - (ranks.get(b.player_id) ?? Infinity)),
      ranks,
      tags,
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
    link.download = `ros-rankings-${leagueKey}-${season}-w${week}.csv`
    link.click()
    // Revoking right after click() cancels the download in some browsers.
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <div className={styles.page}>
      <h1>Rest-of-Season Rankings</h1>
      <p className="mono caption">
        As of week {week} · {season} season · ranked on trade value: ROS points over the position's replacement level
      </p>

      <div className={styles.controls}>
        <div className={styles.chips} role="group" aria-label="Position">
          {ROS_POSITION_CHIPS.map((chip) => (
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
        <div className={styles.search}>
          <input
            type="search"
            className={styles.input}
            placeholder="Search player or team"
            aria-label="Search players"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </div>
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
            columns={columns}
            rows={filtered}
            rowKey={(row, index) => getRowKey(row.player_id, row.player_name, row.position, index)}
            defaultSortKey="rank"
          />
        </div>
      )}
    </div>
  )
}
