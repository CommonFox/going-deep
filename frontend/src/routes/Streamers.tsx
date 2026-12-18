/** Streamers — kickers, team defenses and punters for this week and the next two, with an average,
 * a playoff-weeks average while weeks 15-17 remain, and the in-house kicker/punter projection in its
 * own column.
 *
 * Reads `streamer_projections` (src/gold/streamer_projections.py) for the current (league, season,
 * week) plus `optimal_lineup`/`optimal_lineup_bench` for the "Mine" tag. Position chips, roster tag
 * and CSV are Rankings' own (lib/weeklyRankings.ts). A bye shows BYE and a number nobody published
 * shows as unknown, never zero. Sleeper's and the in-house numbers are never blended. */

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
import type { OptimalLineupRow } from '../lib/fixtures'
import type { BenchRow } from '../lib/lineupColumns'
import { ROSTER_TAG_LABELS, rosterTag, type RosterTag } from '../lib/weeklyRankings'
import {
  STREAMER_CHIPS,
  buildStreamers,
  filterStreamers,
  latestStreamerWeek,
  playoffWeeks,
  streamersCsv,
  type StreamerPlayer,
  type StreamerProjectionRow,
  type WeekCell,
} from '../lib/streamers'
import styles from './WeeklyRankings.module.css'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; rows: StreamerProjectionRow[]; mine: Set<string>; season: number; week: number }

const NO_ROWS: StreamerProjectionRow[] = []
const NO_WAIVERS = new Map<string, 'free_agent' | 'on_waivers'>()

function unknown(text = 'unknown') {
  return <span className="unknown">{text}</span>
}

function cellView(cell: WeekCell) {
  if (cell.kind === 'bye') return <span className="mono">BYE</span>
  return cell.kind === 'points' ? cell.points.toFixed(2) : unknown()
}

function cellSort(cell: WeekCell): number | null {
  return cell.kind === 'points' ? cell.points : null
}

export function Streamers() {
  const { leagueKey } = useLeague()
  const [state, setState] = useState<State>({ status: 'loading' })
  const [retryToken, setRetryToken] = useState(0)
  const [position, setPosition] = useState<string>('ALL')
  const [copyStatus, setCopyStatus] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false

    async function load() {
      setState({ status: 'loading' })
      try {
        const [manifest, currentWeeks] = await Promise.all([fetchManifest(), fetchCurrentWeek()])
        const current = currentWeeks.find((entry) => entry.league_key === leagueKey)
        if (!current) throw new Error(`no current week published for league "${leagueKey}"`)

        const fetchIfAvailable = <T,>(table: string, key = current): Promise<T[]> =>
          isAvailable(manifest, table, key)
            ? fetchExportFile<T[]>(tableFilePath(table, key))
            : Promise.resolve([])

        const asOfWeek = latestStreamerWeek(manifest, leagueKey, current.season)
        const streamerKey = { ...current, week: asOfWeek ?? current.week }
        const [rows, lineup, bench] = await Promise.all([
          fetchIfAvailable<StreamerProjectionRow>('streamer_projections', streamerKey),
          fetchIfAvailable<OptimalLineupRow>('optimal_lineup'),
          fetchIfAvailable<BenchRow>('optimal_lineup_bench'),
        ])
        const mine = new Set<string>()
        for (const entry of [...lineup, ...bench]) if (entry.player_id) mine.add(entry.player_id)

        if (!cancelled) setState({ status: 'ready', rows, mine, season: current.season, week: streamerKey.week })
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
  const week = state.status === 'ready' ? state.week : 0
  const players = useMemo(() => buildStreamers(rows, week), [rows, week])
  const filtered = useMemo(() => filterStreamers(players, position), [players, position])
  const tags = useMemo(() => {
    const map = new Map<string, RosterTag | null>()
    if (state.status !== 'ready') return map
    for (const player of players) {
      map.set(player.player_id, rosterTag(player.player_id, player.position, state.mine, NO_WAIVERS))
    }
    return map
  }, [state, players])

  const playoff = playoffWeeks(week)
  const columns = useMemo<Column<StreamerPlayer>[]>(() => {
    const weekColumns: Column<StreamerPlayer>[] = [0, 1, 2].map((index) => ({
      key: `week${index}`,
      header: `Week ${week + index}`,
      sortable: true,
      accessor: (p) => cellSort(p.cells[index].cell),
      render: (p) => (
        <>
          {cellView(p.cells[index].cell)}
          {p.cells[index].opponent && <span className="mono caption"> {p.cells[index].opponent}</span>}
        </>
      ),
    }))
    return [
      { key: 'player', header: 'Player', sortable: true, accessor: (p) => p.player_name },
      { key: 'team', header: 'Team', sortable: true, accessor: (p) => p.team, render: (p) => p.team ?? unknown() },
      { key: 'position', header: 'Pos', sortable: true, accessor: (p) => p.position },
      ...weekColumns,
      {
        key: 'average',
        header: `Average (${week}-${week + 2})`,
        sortable: true,
        accessor: (p) => p.average,
        render: (p) => (p.average == null ? unknown() : p.average.toFixed(2)),
      },
      ...(playoff.length > 0
        ? [{
            key: 'playoff',
            header: `Playoff average (${playoff[0]}-${playoff[playoff.length - 1]})`,
            sortable: true,
            accessor: (p: StreamerPlayer) => p.playoffAverage,
            render: (p: StreamerPlayer) => (p.playoffAverage == null ? unknown() : p.playoffAverage.toFixed(2)),
          }]
        : []),
      {
        key: 'inhouse',
        header: `In-house (${week})`,
        sortable: true,
        accessor: (p) => p.inhouse,
        render: (p) => (p.inhouse == null ? unknown() : p.inhouse.toFixed(2)),
      },
      {
        key: 'roster',
        header: 'Roster',
        render: (p) => {
          const tag = tags.get(p.player_id)
          if (!tag) return unknown()
          return <span className={styles.tag} data-tag={tag}>{ROSTER_TAG_LABELS[tag]}</span>
        },
      },
    ]
  }, [week, playoff, tags])

  if (state.status === 'loading') return <LoadingState label="Loading streamers…" />
  if (state.status === 'error') {
    return <ErrorState message={state.message} onRetry={() => setRetryToken((token) => token + 1)} />
  }

  const { season } = state
  if (rows.length === 0) {
    return <EmptyState message={`No streamer projections for week ${week} yet.`} />
  }

  const csv = () => streamersCsv(filtered, tags, week)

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
    link.download = `streamers-${leagueKey}-${season}-w${week}.csv`
    link.click()
    // Revoking right after click() cancels the download in some browsers.
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <div className={styles.page}>
      <h1>Streamers</h1>
      <p className="mono caption">
        Week {week} · {season} season · Sleeper projections; in-house is the Lineup page's kicker and punter model
      </p>

      <div className={styles.controls}>
        <div className={styles.chips} role="group" aria-label="Position">
          {STREAMER_CHIPS.map((chip) => (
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
            defaultSortKey="average"
            defaultSortDir="desc"
          />
        </div>
      )}
    </div>
  )
}
