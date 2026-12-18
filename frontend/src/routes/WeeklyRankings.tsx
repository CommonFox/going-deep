/** Weekly Rankings — a game strip, position chips, player search into a compare rail, Copy/CSV, and one
 * sortable table of every player projected this week.
 *
 * Reads only exports that already exist: `weekly_player_context` for the current (league, season,
 * week) from `current_week.json`, plus `optimal_lineup`/`optimal_lineup_bench` ("Mine") and
 * `waiver_rankings` ("Free agent"/"On waivers") for the roster tag. The platform toggle picks the
 * league's data; every league ranks on Sleeper's projection, like Lineup. No format buttons here. Rank and tier only: no start/sit verdict (roadmap
 * #136), and "defense vs. position", never "matchup" (CONTEXT.md). */

import { useEffect, useMemo, useState } from 'react'
import { useLeague } from '../state/LeagueContext'
import { DataTable, type Column } from '../components/DataTable/DataTable'
import { DetailPanel } from '../components/DetailPanel/DetailPanel'
import { EmptyState } from '../components/EmptyState/EmptyState'
import { LoadingState } from '../components/LoadingState/LoadingState'
import { ErrorState } from '../components/ErrorState/ErrorState'
import { fetchManifest, isAvailable } from '../lib/manifest'
import { fetchCurrentWeek } from '../lib/currentWeek'
import { fetchExportFile, tableFilePath } from '../lib/exportFetch'
import { getRowKey } from '../lib/rowKey'
import { GAMESCRIPT_LABELS, buildCompareSections, weeklyRankTier } from '../lib/playerDetail'
import type { OptimalLineupRow, WaiverRankingRow, WeeklyPlayerContextRow } from '../lib/fixtures'
import type { BenchRow } from '../lib/lineupColumns'
import {
  MAX_COMPARE,
  POSITION_CHIPS,
  ROSTER_TAG_LABELS,
  buildGames,
  filterRows,
  overallRanks,
  rankingsCsv,
  rosterTag,
  searchPlayers,
  toggleCompare,
  type Availability,
  type Game,
  type RosterTag,
} from '../lib/weeklyRankings'
import styles from './WeeklyRankings.module.css'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | {
      status: 'ready'
      rows: WeeklyPlayerContextRow[]
      mine: Set<string>
      waivers: Map<string, Availability>
      season: number
      week: number
    }

const NO_ROWS: WeeklyPlayerContextRow[] = []
const DVP_POSITIONS = ['QB', 'RB', 'WR', 'TE']

function unknown(text = '—') {
  return <span className="unknown">{text}</span>
}

function points(value: number | null) {
  return value == null ? unknown() : value.toFixed(2)
}

// `game_kickoff` is exported as a naive US Eastern wall-clock time (no offset). It is read as UTC
// and formatted in UTC only so the viewer's own zone never shifts it, then labelled ET.
function kickoffLabel(kickoff: string | null): string {
  if (!kickoff) return 'Kickoff TBD'
  const date = new Date(`${kickoff.replace(/Z$/, '')}Z`)
  if (Number.isNaN(date.getTime())) return 'Kickoff TBD'
  const label = date.toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'UTC' })
  return `${label} ET`
}

function GameCard({ game, selected, onSelect }: { game: Game; selected: boolean; onSelect: () => void }) {
  const [a, b] = game.sides
  return (
    <button type="button" className={styles.gameCard} aria-pressed={selected} onClick={onSelect}>
      <span className={styles.gameTime}>{kickoffLabel(game.kickoff)}</span>
      <span className={`mono ${styles.gameTeams}`}>
        <span>{a.team}</span>
        <span>{a.impliedTotal == null ? unknown() : a.impliedTotal.toFixed(1)}</span>
        <span>{b.team}</span>
        <span>{b.impliedTotal == null ? unknown() : b.impliedTotal.toFixed(1)}</span>
      </span>
      <span className={`mono ${styles.gameMeta}`}>
        O/U {game.overUnder == null ? unknown() : game.overUnder.toFixed(1)} ·{' '}
        {game.favorite == null || game.spread == null ? (
          game.spread === 0 ? "Pick 'em" : unknown('no line')
        ) : (
          `${game.favorite} -${game.spread.toFixed(1)}`
        )}
      </span>
    </button>
  )
}

export function WeeklyRankings() {
  const { leagueKey } = useLeague()
  const [state, setState] = useState<State>({ status: 'loading' })
  const [retryToken, setRetryToken] = useState(0)
  const [position, setPosition] = useState<string>('ALL')
  const [selectedGame, setSelectedGame] = useState<string | null>(null)
  const [onlyTeam, setOnlyTeam] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [compare, setCompare] = useState<string[]>([])
  const [copyStatus, setCopyStatus] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false

    async function load() {
      setState({ status: 'loading' })
      try {
        const [manifest, currentWeeks] = await Promise.all([fetchManifest(), fetchCurrentWeek()])
        const current = currentWeeks.find((entry) => entry.league_key === leagueKey)
        if (!current) throw new Error(`no current week published for league "${leagueKey}"`)

        const fetchIfAvailable = <T,>(table: string): Promise<T[]> =>
          isAvailable(manifest, table, current)
            ? fetchExportFile<T[]>(tableFilePath(table, current))
            : Promise.resolve([])

        const [rows, lineup, bench, waiverRows] = await Promise.all([
          fetchIfAvailable<WeeklyPlayerContextRow>('weekly_player_context'),
          fetchIfAvailable<OptimalLineupRow>('optimal_lineup'),
          fetchIfAvailable<BenchRow>('optimal_lineup_bench'),
          fetchIfAvailable<WaiverRankingRow>('waiver_rankings'),
        ])

        const mine = new Set<string>()
        for (const entry of [...lineup, ...bench]) if (entry.player_id) mine.add(entry.player_id)
        const waivers = new Map<string, Availability>()
        for (const entry of waiverRows) if (entry.player_id) waivers.set(entry.player_id, entry.availability)

        if (!cancelled) {
          setState({ status: 'ready', rows, mine, waivers, season: current.season, week: current.week })
        }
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
  const games = useMemo(() => buildGames(rows), [rows])
  const ranks = useMemo(() => overallRanks(rows), [rows])
  const tags = useMemo(() => {
    const map = new Map<string, RosterTag | null>()
    if (state.status !== 'ready') return map
    for (const row of rows) map.set(row.player_id, rosterTag(row.player_id, row.position, state.mine, state.waivers))
    return map
  }, [state, rows])
  const filtered = useMemo(
    () => filterRows(rows, { position, gameKey: selectedGame, team: onlyTeam }),
    [rows, position, selectedGame, onlyTeam],
  )
  const searchResults = useMemo(
    () => searchPlayers(rows, query).filter((row) => !compare.includes(row.player_id)),
    [rows, query, compare],
  )

  const columns = useMemo<Column<WeeklyPlayerContextRow>[]>(
    () => [
      {
        key: 'rank',
        header: 'Rank',
        sortable: true,
        accessor: (r) => ranks.get(r.player_id) ?? null,
        render: (r) => (ranks.has(r.player_id) ? ranks.get(r.player_id) : unknown()),
      },
      {
        key: 'compare',
        header: 'Compare',
        render: (r) => (
          <input
            type="checkbox"
            aria-label={`Compare ${r.player_name}`}
            checked={compare.includes(r.player_id)}
            disabled={!compare.includes(r.player_id) && compare.length >= MAX_COMPARE}
            onChange={() => setCompare((ids) => toggleCompare(ids, r.player_id))}
          />
        ),
      },
      { key: 'player', header: 'Player', sortable: true, accessor: (r) => r.player_name },
      { key: 'team', header: 'Team', sortable: true, accessor: (r) => r.team, render: (r) => r.team ?? unknown() },
      { key: 'position', header: 'Pos', sortable: true, accessor: (r) => r.position },
      {
        key: 'opponent',
        header: 'Opp',
        sortable: true,
        accessor: (r) => r.game_opponent,
        render: (r) => r.game_opponent ?? unknown('bye'),
      },
      {
        key: 'dvp',
        header: 'Defense vs. position',
        sortable: true,
        accessor: (r) => r.dvp_rank,
        render: (r) => (r.dvp_rank == null ? unknown() : `#${r.dvp_rank}`),
      },
      { key: 'sleeper', header: 'Sleeper', sortable: true, accessor: (r) => r.sleeper_points, render: (r) => points(r.sleeper_points) },
      { key: 'espn', header: 'ESPN', sortable: true, accessor: (r) => r.espn_points, render: (r) => points(r.espn_points) },
      {
        key: 'fantasypros',
        header: 'FantasyPros',
        sortable: true,
        accessor: (r) => r.fantasypros_rank_ecr,
        render: (r) => r.fantasypros_pos_rank ?? unknown(),
      },
      {
        key: 'rankTier',
        header: 'Rank / tier',
        sortable: true,
        accessor: (r) => r.weekly_position_rank,
        render: (r) => {
          const text = weeklyRankTier(r)
          return text === '—' ? unknown() : text
        },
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
    [ranks, tags, compare],
  )

  if (state.status === 'loading') return <LoadingState label="Loading weekly rankings…" />
  if (state.status === 'error') {
    return <ErrorState message={state.message} onRetry={() => setRetryToken((token) => token + 1)} />
  }

  const { season, week } = state
  if (rows.length === 0) {
    return <EmptyState message={`No player projections for week ${week} yet.`} />
  }

  const activeGame = games.find((game) => game.key === selectedGame) ?? null
  const compareRows = compare
    .map((id) => rows.find((row) => row.player_id === id))
    .filter((row): row is WeeklyPlayerContextRow => row != null)

  function chooseGame(key: string) {
    setOnlyTeam(null)
    setSelectedGame((current) => (current === key ? null : key))
  }

  const csv = () => rankingsCsv(filtered.slice().sort((a, b) => (ranks.get(a.player_id) ?? Infinity) - (ranks.get(b.player_id) ?? Infinity)), ranks, tags)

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
    link.download = `weekly-rankings-${leagueKey}-${season}-w${week}.csv`
    link.click()
    // Revoking right after click() cancels the download in some browsers.
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <div className={styles.page}>
      <h1>Weekly Rankings</h1>
      <p className="mono caption">
        Week {week} · {season} season · ranked on Sleeper projections
      </p>

      {games.length > 0 && (
        <section aria-label="Games" className={styles.section}>
          <div className={styles.strip}>
            {games.map((game) => (
              <GameCard
                key={game.key}
                game={game}
                selected={game.key === selectedGame}
                onSelect={() => chooseGame(game.key)}
              />
            ))}
          </div>
          {activeGame && (
            <div className={styles.gamePanel}>
              {activeGame.sides.map((side) => (
                <div key={side.team} className={styles.teamPanel}>
                  <h2>{side.team}</h2>
                  <dl className={styles.teamFacts}>
                    <dt>Implied total</dt>
                    <dd className="mono">{side.impliedTotal == null ? unknown() : side.impliedTotal.toFixed(1)}</dd>
                    <dt>Gamescript lean</dt>
                    <dd>
                      {side.gamescriptLean == null
                        ? unknown()
                        : (GAMESCRIPT_LABELS[side.gamescriptLean] ?? side.gamescriptLean)}
                    </dd>
                    {DVP_POSITIONS.map((pos) => (
                      <div key={pos} className={styles.dvpRow}>
                        <dt>Faces defense vs. {pos}</dt>
                        <dd className="mono">
                          {side.dvpRanks[pos] == null ? unknown() : `#${side.dvpRanks[pos]}`}
                        </dd>
                      </div>
                    ))}
                  </dl>
                  <button
                    type="button"
                    className={styles.button}
                    aria-pressed={onlyTeam === side.team}
                    onClick={() => setOnlyTeam((current) => (current === side.team ? null : side.team))}
                  >
                    Show only {side.team}
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      <div className={styles.controls}>
        <div className={styles.chips} role="group" aria-label="Position">
          {POSITION_CHIPS.map((chip) => (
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
            placeholder="Add player to compare"
            aria-label="Search players to compare"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          {searchResults.length > 0 && (
            <ul className={styles.results}>
              {searchResults.map((row) => (
                <li key={row.player_id}>
                  <button
                    type="button"
                    className={styles.result}
                    disabled={compare.length >= MAX_COMPARE}
                    onClick={() => {
                      setCompare((ids) => toggleCompare(ids, row.player_id))
                      setQuery('')
                    }}
                  >
                    {row.player_name} <span className="mono">{row.position} · {row.team ?? 'FA'}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className={styles.actions}>
          <button type="button" className={styles.button} onClick={copyCsv}>Copy</button>
          <button type="button" className={styles.button} onClick={downloadCsv}>Download CSV</button>
          <span className={`mono ${styles.status}`} role="status">{copyStatus}</span>
        </div>
      </div>

      <p className="mono caption">
        {filtered.length} players
        {activeGame && ` · ${activeGame.sides[0].team} vs ${activeGame.sides[1].team}`}
        {onlyTeam && ` · ${onlyTeam} only`}
      </p>

      <div className={styles.layout}>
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
        <aside className={styles.rail} aria-label="Compare">
          <h2>Compare ({compareRows.length}/{MAX_COMPARE})</h2>
          {compareRows.length === 0 ? (
            <p className={styles.hint}>Check players in the table, or search above, to compare them side by side.</p>
          ) : (
            <>
              <div className={styles.removeList}>
                {compareRows.map((row) => (
                  <button
                    key={row.player_id}
                    type="button"
                    className={styles.button}
                    aria-label={`Remove ${row.player_name} from compare`}
                    onClick={() => setCompare((ids) => toggleCompare(ids, row.player_id))}
                  >
                    {row.player_name} ✕
                  </button>
                ))}
              </div>
              {compareRows.map((row) => (
                <DetailPanel
                  key={row.player_id}
                  title={`${row.player_name} — ${row.position}`}
                  defaultOpen
                  sections={buildCompareSections(row, compareRows)}
                />
              ))}
            </>
          )}
        </aside>
      </div>
    </div>
  )
}
