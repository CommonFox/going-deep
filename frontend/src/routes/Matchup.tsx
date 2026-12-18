/** Matchup — my projected optimal lineup total against my opponent's, weeks 16 and 17, for the
 * selected league.
 *
 * Reads `matchup_projection` (src/gold/matchup.py), one file per week. Both weeks are fetched
 * whatever the current week is, since the page is about the two weeks that decide the season, not
 * the one in progress. Totals and flags only: the export never holds the opponent's players, and
 * nothing here turns two totals into a verdict or a probability (#114, #136). A week the league has
 * not paired yet reads as pending, a bye and an elimination each read as themselves. */

import { useEffect, useState } from 'react'
import { useLeague } from '../state/LeagueContext'
import { StatTile } from '../components/StatTile/StatTile'
import { EmptyState } from '../components/EmptyState/EmptyState'
import { LoadingState } from '../components/LoadingState/LoadingState'
import { ErrorState } from '../components/ErrorState/ErrorState'
import { fetchManifest, isAvailable } from '../lib/manifest'
import { fetchCurrentWeek } from '../lib/currentWeek'
import { fetchExportFile, tableFilePath } from '../lib/exportFetch'
import {
  MATCHUP_WEEKS,
  flagLines,
  sortedByWeek,
  stateLine,
  totalLabel,
  type MatchupRow,
} from '../lib/matchup'
import styles from './Matchup.module.css'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; rows: MatchupRow[]; season: number }

export function Matchup() {
  const { leagueKey } = useLeague()
  const [state, setState] = useState<State>({ status: 'loading' })
  const [retryToken, setRetryToken] = useState(0)

  useEffect(() => {
    let cancelled = false

    async function load() {
      setState({ status: 'loading' })
      try {
        const [manifest, currentWeeks] = await Promise.all([fetchManifest(), fetchCurrentWeek()])
        const current = currentWeeks.find((entry) => entry.league_key === leagueKey)
        if (!current) throw new Error(`no current week published for league "${leagueKey}"`)

        const files = await Promise.all(
          MATCHUP_WEEKS.filter((week) =>
            isAvailable(manifest, 'matchup_projection', { ...current, week }),
          ).map((week) =>
            fetchExportFile<MatchupRow[]>(tableFilePath('matchup_projection', { ...current, week })),
          ),
        )
        if (!cancelled) setState({ status: 'ready', rows: files.flat(), season: current.season })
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

  if (state.status === 'loading') return <LoadingState label="Loading matchup…" />
  if (state.status === 'error') {
    return <ErrorState message={state.message} onRetry={() => setRetryToken((token) => token + 1)} />
  }

  const rows = sortedByWeek(state.rows)

  return (
    <div>
      <h1>Matchup</h1>
      <p className="mono caption">Weeks 16 and 17 · {state.season} season</p>
      <p className="caption">
        Each total is that team’s best lineup on today’s rosters and projections, kickers and punters
        included. The opponent’s lineup is never shown.
      </p>

      {rows.length === 0 ? (
        <EmptyState message="No matchup data for weeks 16 and 17 yet — the next refresh builds it." />
      ) : (
        <div className={styles.weeks}>
          {rows.map((row) => {
            const flags = flagLines(row)
            return (
              <section key={row.week} className={styles.week}>
                <h2>Week {row.week}</h2>
                <p className={styles.line}>{stateLine(row)}</p>
                <div className={styles.totals}>
                  {row.state !== 'eliminated' && (
                    <StatTile label="My lineup" value={totalLabel(row.my_total)} />
                  )}
                  {row.state === 'matchup' && (
                    <StatTile label={row.opponent_name ?? 'Opponent'} value={totalLabel(row.opponent_total)} />
                  )}
                </div>
                {flags.length > 0 && (
                  <ul className={`caption ${styles.flags}`}>
                    {flags.map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                )}
              </section>
            )
          })}
        </div>
      )}
    </div>
  )
}
