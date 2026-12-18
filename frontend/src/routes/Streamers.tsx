/** Streamers — kickers, team defenses and punters for this week and the next two, with an average,
 * a playoff-weeks average while weeks 15-17 remain, and the in-house kicker/punter projection in its
 * own column.
 *
 * Reads `streamer_projections` (src/gold/streamer_projections.py) for the newest as-of week the manifest
 * holds for the league's season (the current week when none) plus `optimal_lineup`/`optimal_lineup_bench` and `league_rosters` for the roster tag (Mine,
 * Rostered or Free agent; league_rosters cannot tell On waivers from Free agent). Chips and CSV are
 * Rankings' own. A bye shows BYE and a number nobody published
 * shows as unknown, never zero. Sleeper's and the in-house numbers are never blended. */

import { useEffect, useMemo, useState } from 'react'
import { useLeague } from '../state/LeagueContext'
import { CsvActions, PositionChips } from '../components/RankingControls/RankingControls'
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
import { ROSTER_TAG_LABELS, type RosterTag } from '../lib/weeklyRankings'
import {
  STREAMER_CHIPS,
  buildStreamers,
  filterStreamers,
  latestStreamerWeek,
  latestTableWeek,
  rosteredIds,
  streamerTag,
  type LeagueRosterRow,
  type RosteredIds,
  playoffWeeks,
  shownWeeks,
  streamersCsv,
  type StreamerPlayer,
  type StreamerProjectionRow,
  type WeekCell,
} from '../lib/streamers'
import styles from './WeeklyRankings.module.css'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; rows: StreamerProjectionRow[]; mine: Set<string>; rostered: RosteredIds | null; season: number; week: number }

const NO_ROWS: StreamerProjectionRow[] = []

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
        // Same as-of week as the streamer file when league_rosters has it; a roster is one current
        // snapshot, so the newest file stands in when it was built for another week.
        const rosterWeek = isAvailable(manifest, 'league_rosters', streamerKey)
          ? streamerKey.week
          : latestTableWeek(manifest, 'league_rosters', leagueKey, current.season)
        const [rows, lineup, bench, rosterRows] = await Promise.all([
          fetchIfAvailable<StreamerProjectionRow>('streamer_projections', streamerKey),
          fetchIfAvailable<OptimalLineupRow>('optimal_lineup'),
          fetchIfAvailable<BenchRow>('optimal_lineup_bench'),
          rosterWeek == null
            ? Promise.resolve(null)
            : fetchIfAvailable<LeagueRosterRow>('league_rosters', { ...current, week: rosterWeek }),
        ])
        const mine = new Set<string>()
        for (const entry of [...lineup, ...bench]) if (entry.player_id) mine.add(entry.player_id)

        if (!cancelled) setState({ status: 'ready', rows, mine, rostered: rosterRows ? rosteredIds(rosterRows) : null, season: current.season, week: streamerKey.week })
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
      map.set(player.player_id, streamerTag(player.player_id, state.mine, state.rostered))
    }
    return map
  }, [state, players])

  const shown = useMemo(() => shownWeeks(week), [week])
  const playoff = useMemo(() => playoffWeeks(week), [week])
  const columns = useMemo<Column<StreamerPlayer>[]>(() => {
    const weekColumns: Column<StreamerPlayer>[] = shown.map((shownWeek, index) => ({
      key: `week${index}`,
      header: `Week ${shownWeek}`,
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
        header: shown.length > 0 ? `Average (${shown[0]}-${shown[shown.length - 1]})` : 'Average',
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
  }, [week, shown, playoff, tags])

  if (state.status === 'loading') return <LoadingState label="Loading streamers…" />
  if (state.status === 'error') {
    return <ErrorState message={state.message} onRetry={() => setRetryToken((token) => token + 1)} />
  }

  const { season } = state
  if (rows.length === 0) {
    return <EmptyState message={`No streamer projections for week ${week} yet.`} />
  }

  const csv = () => streamersCsv(filtered, tags, week)

  return (
    <div className={styles.page}>
      <h1>Streamers</h1>
      <p className="mono caption">
        Week {week} · {season} season · Sleeper projections; in-house is the Lineup page's kicker and punter model
      </p>

      <div className={styles.controls}>
        <PositionChips chips={STREAMER_CHIPS} value={position} onChange={setPosition} />
        <CsvActions
          csv={csv}
          rowCount={filtered.length}
          fileName={`streamers-${leagueKey}-${season}-w${week}.csv`}
        />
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
