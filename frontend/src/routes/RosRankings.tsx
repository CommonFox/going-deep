/** Rest-of-Season Rankings — every QB/RB/WR/TE ranked by `trade_value` (rest-of-season points over
 * the position's replacement level, the one scale that compares positions), with ROS points,
 * points per remaining game, a schedule-strength rank, position chips, search, sort, Copy/CSV and
 * the Mine / Free agent / Rostered tag.
 *
 * Reads `trade_value` (the newest file the manifest lists for the league), `schedule_strength` at
 * the same key when the manifest lists it (its `ros` horizon, or `playoffs` once the file has no
 * `ros` rows, named in the caption; joined on team and position; a dash
 * when absent), plus the same
 * `optimal_lineup`/`optimal_lineup_bench`/`waiver_rankings` exports Weekly Rankings tags from. The
 * platform toggle picks the league. Rank only: no verdict (roadmap #136). */

import { useEffect, useMemo, useState } from 'react'
import { useLeague } from '../state/LeagueContext'
import { DataTable, type Column } from '../components/DataTable/DataTable'
import { EmptyState } from '../components/EmptyState/EmptyState'
import { LoadingState } from '../components/LoadingState/LoadingState'
import { ErrorState } from '../components/ErrorState/ErrorState'
import { fetchManifest, isAvailable } from '../lib/manifest'
import { fetchExportFile, tableFilePath } from '../lib/exportFetch'
import { copyText, downloadCsv } from '../lib/csv'
import { fetchRosterTagInputs } from '../lib/rankingShared'
import { getRowKey } from '../lib/rowKey'
import type { TradeValueRow } from '../lib/fixtures'
import { ROSTER_TAG_LABELS, rosterTag, type Availability, type RosterTag } from '../lib/weeklyRankings'
import {
  ROS_POSITION_CHIPS, filterPlayers, latestAvailable, overallRanks, rosCsv, scheduleStrengthLookup, sosHorizon, sosRank,
} from '../lib/rosRankings'
import type { ScheduleStrengthRow } from '../lib/scheduleStrength'
import styles from './RosRankings.module.css'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'empty'; leagueKey: string }
  | {
      status: 'ready'
      rows: TradeValueRow[]
      sos: Map<string, ScheduleStrengthRow>
      sosLabel: string
      mine: Set<string>
      waivers: Map<string, Availability>
      season: number
      week: number
    }

const NO_ROWS: TradeValueRow[] = []
const NO_SOS = new Map<string, ScheduleStrengthRow>()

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
        const manifest = await fetchManifest()
        const key = latestAvailable(manifest, 'trade_value', leagueKey)
        if (!key) {
          if (!cancelled) setState({ status: 'empty', leagueKey })
          return
        }
        const rows = await fetchExportFile<TradeValueRow[]>(tableFilePath('trade_value', key))
        // Tag files are read at trade_value's own week: waiver_rankings is built at that week, so
        // reading the schedule's current week instead would tag every free agent as rostered.
        const { mine, waivers } = await fetchRosterTagInputs(manifest, key)
        const sosRows = isAvailable(manifest, 'schedule_strength', key)
          ? await fetchExportFile<ScheduleStrengthRow[]>(tableFilePath('schedule_strength', key))
          : []
        const sos = scheduleStrengthLookup(sosRows)
        const sosLabel = sosHorizon(sosRows) === 'playoffs' ? 'fantasy playoff weeks' : 'rest of season'

        if (!cancelled) setState({ status: 'ready', rows, sos, sosLabel, mine, waivers, season: key.season, week: key.week })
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
  const sos = state.status === 'ready' ? state.sos : NO_SOS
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
        key: 'sos',
        header: 'SOS',
        sortable: true,
        accessor: (r) => sosRank(sos, r),
        render: (r) => sosRank(sos, r) ?? unknown(),
      },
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
    [ranks, tags, sos],
  )

  if (state.status === 'loading') return <LoadingState label="Loading rest-of-season rankings…" />
  if (state.status === 'empty') {
    return <EmptyState message={`No rest-of-season values for ${state.leagueKey} yet.`} />
  }
  if (state.status === 'error') {
    return <ErrorState message={state.message} onRetry={() => setRetryToken((token) => token + 1)} />
  }

  const { season, week, sosLabel } = state
  if (rows.length === 0) return <EmptyState message={`No rest-of-season projections as of week ${week} yet.`} />

  const csv = () =>
    rosCsv(
      filtered.slice().sort((a, b) => (ranks.get(a.player_id) ?? Infinity) - (ranks.get(b.player_id) ?? Infinity)),
      ranks,
      tags,
      sos,
    )

  const copyCsv = async () => setCopyStatus(await copyText(csv(), filtered.length))
  const download = () => downloadCsv(csv(), `ros-rankings-${leagueKey}-${season}-w${week}.csv`)

  return (
    <div className={styles.page}>
      <h1>Rest-of-Season Rankings</h1>
      <p className="mono caption">
        As of week {week} · {season} season · ranked on trade value: ROS points over the position's replacement level · SOS: rank of {sosLabel} opponents' points allowed, 1 = softest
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
          <button type="button" className={styles.button} onClick={download}>Download CSV</button>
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
