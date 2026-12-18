/** Schedule Strength — for every NFL team and position, how much its remaining opponents have
 * allowed that position, rest of season and playoff weeks shown apart.
 *
 * Reads only `schedule_strength` for the current (league, season, week) from `current_week.json`.
 * Display only: `defense_vs_position` was ruled display-only (#132), so the page says what defenses
 * have allowed and never calls a schedule good or bad to start on. Rank 1 is the most allowed. */

import { useEffect, useMemo, useState } from 'react'
import type { CSSProperties } from 'react'
import { useLeague } from '../state/LeagueContext'
import { DataTable, type Column } from '../components/DataTable/DataTable'
import { EmptyState } from '../components/EmptyState/EmptyState'
import { LoadingState } from '../components/LoadingState/LoadingState'
import { ErrorState } from '../components/ErrorState/ErrorState'
import { fetchManifest, isAvailable } from '../lib/manifest'
import { fetchCurrentWeek } from '../lib/currentWeek'
import { fetchExportFile, tableFilePath } from '../lib/exportFetch'
import { platformLabel } from '../lib/platform'
import {
  POSITIONS,
  buildGrid,
  cellTint,
  horizonSpan,
  spanLabel,
  type Horizon,
  type ScheduleStrengthRow,
  type TeamRow,
} from '../lib/scheduleStrength'
import styles from './ScheduleStrength.module.css'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; rows: ScheduleStrengthRow[]; season: number; week: number }

const NO_ROWS: ScheduleStrengthRow[] = []

const HORIZONS: { key: Horizon; label: string }[] = [
  { key: 'ros', label: 'Rest of season' },
  { key: 'playoffs', label: 'Playoffs' },
]

function unknown(text = '—') {
  return <span className="unknown">{text}</span>
}

export function ScheduleStrength() {
  const { leagueKey } = useLeague()
  const [state, setState] = useState<State>({ status: 'loading' })
  const [retryToken, setRetryToken] = useState(0)
  const [chosen, setChosen] = useState<Horizon | null>(null)

  useEffect(() => {
    let cancelled = false

    async function load() {
      setState({ status: 'loading' })
      try {
        const [manifest, currentWeeks] = await Promise.all([fetchManifest(), fetchCurrentWeek()])
        const current = currentWeeks.find((entry) => entry.league_key === leagueKey)
        if (!current) throw new Error(`no current week published for league "${leagueKey}"`)

        const rows = isAvailable(manifest, 'schedule_strength', current)
          ? await fetchExportFile<ScheduleStrengthRow[]>(tableFilePath('schedule_strength', current))
          : []
        if (!cancelled) setState({ status: 'ready', rows, season: current.season, week: current.week })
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
  // Until a button is pressed, open on the stretch that has games: once the playoffs start no
  // rest-of-season weeks are left. A press always takes effect, even into the empty stretch.
  const horizon: Horizon = chosen ?? (rows.some((r) => r.horizon === 'ros') || rows.length === 0 ? 'ros' : 'playoffs')
  const grid = useMemo(() => buildGrid(rows, horizon), [rows, horizon])
  const span = useMemo(() => horizonSpan(rows, horizon), [rows, horizon])
  const teamCounts = useMemo(() => {
    const counts: Record<string, number> = {}
    for (const position of POSITIONS) {
      counts[position] = grid.filter((team) => team.cells[position]?.rank != null).length
    }
    return counts
  }, [grid])

  const columns = useMemo<Column<TeamRow>[]>(
    () => [
      { key: 'team', header: 'Team', sortable: true, accessor: (t) => t.team },
      { key: 'games', header: 'Games', sortable: true, accessor: (t) => t.games },
      ...POSITIONS.map<Column<TeamRow>>((position) => ({
        key: position,
        header: position,
        sortable: true,
        // Sorting a position by its rank puts the softest remaining schedule first on ascending.
        accessor: (t) => t.cells[position]?.rank ?? null,
        render: (t) => {
          const cell = t.cells[position]
          if (cell == null) return unknown(position === 'DST' ? 'not available yet' : '—')
          if (cell.rank == null || cell.avg == null) return unknown()
          const tint = cellTint(cell.rank, teamCounts[position])
          return (
            <span
              className={styles.cell}
              data-tone={tint?.tone}
              style={tint ? ({ '--strength': tint.strength } as CSSProperties) : undefined}
              title={`${cell.gamesRated} of ${cell.games} opponents rated`}
            >
              <span className={styles.rank}>#{cell.rank}</span>
              <span>{cell.avg.toFixed(1)}</span>
            </span>
          )
        },
      })),
    ],
    [teamCounts],
  )

  if (state.status === 'loading') return <LoadingState label="Loading schedule strength…" />
  if (state.status === 'error') {
    return <ErrorState message={state.message} onRetry={() => setRetryToken((token) => token + 1)} />
  }

  const { season, week } = state
  if (rows.length === 0) {
    return <EmptyState message={`No schedule strength for week ${week} yet.`} />
  }

  return (
    <div className={styles.page}>
      <h1>Schedule Strength</h1>
      <p className="mono caption">
        As of week {week} · {season} season · {platformLabel(leagueKey)} scoring
        {span && ` · ${spanLabel(span)}`}
      </p>
      <p className="caption">
        Each cell is the average fantasy points per game that a team's remaining opponents have
        allowed to that position so far this season, and where that ranks. #1 is the most allowed.
        This shows what defenses have allowed; it is not a forecast.
      </p>

      <div className={styles.controls}>
        <div className={styles.toggle} role="group" aria-label="Schedule horizon">
          {HORIZONS.map(({ key, label }) => (
            <button
              key={key}
              type="button"
              className={styles.toggleButton}
              aria-pressed={horizon === key}
              onClick={() => setChosen(key)}
            >
              {label}
            </button>
          ))}
        </div>
        <div className={styles.legend} aria-hidden="true">
          <span>Most allowed</span>
          <span className={styles.swatch} />
          <span>Fewest allowed</span>
        </div>
      </div>

      {grid.length === 0 ? (
        <EmptyState message="No games left in this stretch." />
      ) : (
        <div className={styles.tableScroll}>
          <DataTable
            columns={columns}
            rows={grid}
            rowKey={(t) => t.team}
            defaultSortKey="team"
          />
        </div>
      )}
    </div>
  )
}
