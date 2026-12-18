/** Stats — season stats in three tabs (Player, Team offense, Team defense), with player sub-tabs,
 * season/position/team/name filters, a qualifying-minimum toggle and per-column heat-map tints.
 *
 * Reads the season-keyed files src/export/stats.py writes (`stats_player`, `stats_team_offense`,
 * `stats_team_defense`), found through the manifest's `available_seasons`. They have no league, so
 * the platform toggle does not apply here. Tints come from `--good`/`--bad` at low opacity, scored
 * within the rows currently shown, so filtering to one position re-scales them. */

import { useEffect, useMemo, useState } from 'react'
import { useLeague } from '../state/LeagueContext'
import { DataTable, type Column } from '../components/DataTable/DataTable'
import { DetailPanel } from '../components/DetailPanel/DetailPanel'
import { EmptyState } from '../components/EmptyState/EmptyState'
import { LoadingState } from '../components/LoadingState/LoadingState'
import { ErrorState } from '../components/ErrorState/ErrorState'
import { StatTile } from '../components/StatTile/StatTile'
import { availableSeasons } from '../lib/manifest'
import { fetchExportFile, seasonFilePath } from '../lib/exportFetch'
import { heatTints, tintBackground, type Tint } from '../lib/heatMap'
import {
  PLAYER_COLUMNS,
  PLAYER_DEFAULT_SORT,
  PLAYER_SUBTABS,
  POSITION_FILTERS,
  SCORING_LABELS,
  TEAM_OFFENSE_COLUMNS,
  filterPlayerRows,
  formatStat,
  statsSeasons,
  teamDefenseColumns,
  type PlayerStatRow,
  type PlayerSubtab,
  type ScoringBasis,
  type StatColumn,
  type TeamStatRow,
} from '../lib/stats'
import styles from './Stats.module.css'

type StatsTab = 'player' | 'offense' | 'defense'
const TABS: { id: StatsTab; label: string; table: string }[] = [
  { id: 'player', label: 'Player', table: 'stats_player' },
  { id: 'offense', label: 'Team offense', table: 'stats_team_offense' },
  { id: 'defense', label: 'Team defense', table: 'stats_team_defense' },
]

type AnyRow = PlayerStatRow | TeamStatRow

// Tagged with the file it answers, so a result for the previous tab or season is never shown
// while the next one loads: loading is derived from the tag not matching, not set from an effect.
type Loaded =
  | { file: string; status: 'error'; message: string }
  | { file: string; status: 'ready'; rows: AnyRow[] }

export function Stats() {
  const { manifest } = useLeague()
  const [tab, setTab] = useState<StatsTab>('player')
  const [subtab, setSubtab] = useState<PlayerSubtab>('fantasy')
  const [basis, setBasis] = useState<ScoringBasis>('half')
  const [position, setPosition] = useState('ALL')
  const [team, setTeam] = useState('ALL')
  const [name, setName] = useState('')
  const [qualifyingOnly, setQualifyingOnly] = useState(true)
  const [heat, setHeat] = useState(true)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [retryToken, setRetryToken] = useState(0)

  const table = TABS.find((t) => t.id === tab)!.table
  // The season list follows the active tab's table, so a tab whose file is missing for the chosen
  // season is never offered as a dead end.
  const seasons = useMemo(() => statsSeasons(availableSeasons(manifest, table)), [manifest, table])
  const [chosenSeason, setSeason] = useState<number | null>(null)
  const season = chosenSeason != null && seasons.includes(chosenSeason) ? chosenSeason : (seasons[0] ?? null)

  const file = season == null ? null : seasonFilePath(table, season)
  const [result, setResult] = useState<Loaded | null>(null)
  useEffect(() => {
    if (file == null) return
    let cancelled = false
    fetchExportFile<AnyRow[]>(file)
      .then((rows) => {
        if (!cancelled) setResult({ file, status: 'ready', rows })
      })
      .catch((error) => {
        if (!cancelled) {
          setResult({ file, status: 'error', message: error instanceof Error ? error.message : String(error) })
        }
      })
    return () => {
      cancelled = true
    }
  }, [file, retryToken])

  const loaded = result?.file === file ? result : null
  const rows = useMemo<AnyRow[]>(() => (loaded?.status === 'ready' ? loaded.rows : []), [loaded])
  const teams = useMemo(() => [...new Set(rows.map((r) => r.team))].sort(), [rows])

  const visible = useMemo<AnyRow[]>(() => {
    if (tab === 'player') {
      return filterPlayerRows(rows as PlayerStatRow[], { position, team, name, qualifyingOnly })
    }
    return (rows as TeamStatRow[]).filter((r) => team === 'ALL' || r.team === team)
  }, [rows, tab, position, team, name, qualifyingOnly])

  const statColumns = useMemo<StatColumn[]>(
    () => (tab === 'player' ? PLAYER_COLUMNS[subtab] : tab === 'offense' ? TEAM_OFFENSE_COLUMNS : teamDefenseColumns(basis)),
    [tab, subtab, basis],
  )

  const tints = useMemo(() => {
    const byColumn = new Map<string, Map<AnyRow, Tint | null>>()
    for (const column of statColumns) {
      const values = visible.map((row) => (typeof row[column.key] === 'number' ? (row[column.key] as number) : null))
      const columnTints = heatTints(values, column.better)
      byColumn.set(column.key, new Map(visible.map((row, i) => [row, columnTints[i]])))
    }
    return byColumn
  }, [visible, statColumns])

  const columns: Column<AnyRow>[] = statColumns.map((column) => ({
    key: column.key,
    header: column.header,
    sortable: true,
    accessor: (row) => {
      const value = row[column.key]
      return typeof value === 'boolean' ? Number(value) : (value ?? null)
    },
    render: (row) => {
      const text = formatStat(row[column.key], column.format)
      if (column.key === 'player_name') {
        return (
          <span>
            {text} <span className={styles.pos}>{(row as PlayerStatRow).position}</span>
          </span>
        )
      }
      return text === '—' ? <span className="unknown">—</span> : text
    },
    cellStyle: (row) => {
      const tint = heat ? tints.get(column.key)?.get(row) : null
      return tint ? { background: tintBackground(tint) } : undefined
    },
  }))

  const selected = tab === 'player' ? ((visible as PlayerStatRow[]).find((r) => r.player_id === selectedId) ?? null) : null
  const sortKey = tab === 'player' ? PLAYER_DEFAULT_SORT[subtab] : tab === 'offense' ? 'pass_yards_pg' : 'wr_ppg_' + basis

  function chooseTab(next: StatsTab) {
    setTab(next)
    setTeam('ALL')
    setSelectedId(null)
  }

  const qualifyingCount = tab === 'player' ? (rows as PlayerStatRow[]).filter((r) => r.qualifies).length : null

  return (
    <div className={styles.page}>
      <h1>Season stats</h1>
      <p className="mono caption">
        {season != null ? `${season} regular season` : 'Season stats'} · from nflverse, Next Gen Stats and Pro Football Reference
      </p>

      <div className={styles.chips} role="tablist" aria-label="Stats view">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            className={`mono ${styles.chip}`}
            aria-selected={tab === t.id}
            aria-pressed={tab === t.id}
            onClick={() => chooseTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'player' && (
        <div className={styles.chips} role="tablist" aria-label="Player stats">
          {PLAYER_SUBTABS.map((s) => (
            <button
              key={s.id}
              type="button"
              role="tab"
              className={`mono ${styles.chip}`}
              aria-selected={subtab === s.id}
              aria-pressed={subtab === s.id}
              onClick={() => setSubtab(s.id)}
            >
              {s.label}
            </button>
          ))}
        </div>
      )}

      {seasons.length === 0 ? (
        <EmptyState message="The stats export has not been published yet. It arrives with the next warehouse export." />
      ) : (
        <>
          <div className={styles.controls}>
            <label className={styles.field}>
              <span className="label">Season</span>
              <select className={styles.input} value={season ?? ''} onChange={(e) => setSeason(Number(e.target.value))}>
                {seasons.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
            </label>
            {tab === 'player' && (
              <div className={styles.chips} role="group" aria-label="Position">
                {POSITION_FILTERS.map((p) => (
                  <button
                    key={p}
                    type="button"
                    className={`mono ${styles.chip}`}
                    aria-pressed={position === p}
                    onClick={() => setPosition(p)}
                  >
                    {p}
                  </button>
                ))}
              </div>
            )}
            <label className={styles.field}>
              <span className="label">Team</span>
              <select className={styles.input} value={team} onChange={(e) => setTeam(e.target.value)}>
                <option value="ALL">All teams</option>
                {teams.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
            </label>
            {tab === 'player' && (
              <label className={styles.field}>
                <span className="label">Name</span>
                <input
                  type="search"
                  className={styles.input}
                  placeholder="Search players"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
            )}
            {tab === 'defense' && (
              <div className={styles.chips} role="group" aria-label="Scoring">
                {(Object.keys(SCORING_LABELS) as ScoringBasis[]).map((b) => (
                  <button
                    key={b}
                    type="button"
                    className={`mono ${styles.chip}`}
                    aria-pressed={basis === b}
                    onClick={() => setBasis(b)}
                  >
                    {SCORING_LABELS[b]}
                  </button>
                ))}
              </div>
            )}
            {tab === 'player' && (
              <label className={styles.check}>
                <input type="checkbox" checked={qualifyingOnly} onChange={(e) => setQualifyingOnly(e.target.checked)} />
                Qualifying only
              </label>
            )}
            <label className={styles.check}>
              <input type="checkbox" checked={heat} onChange={(e) => setHeat(e.target.checked)} />
              Heat map
            </label>
          </div>

          <div className={styles.tiles}>
            <StatTile label={tab === 'player' ? 'Players shown' : 'Teams shown'} value={String(visible.length)} />
            {qualifyingCount != null && <StatTile label="Qualifying" value={String(qualifyingCount)} />}
          </div>
          {tab === 'player' && qualifyingOnly && (
            <p className={`mono ${styles.hint}`}>
              Qualifying: 3+ games and QB 15 pass attempts, RB 8 carries plus targets, WR/TE 3 targets per game.
            </p>
          )}

          {loaded == null && <LoadingState label="Loading stats…" />}
          {loaded?.status === 'error' && (
            <ErrorState message={loaded.message} onRetry={() => setRetryToken((token) => token + 1)} />
          )}
          {loaded?.status === 'ready' &&
            (visible.length === 0 ? (
              <EmptyState message="No rows match these filters." />
            ) : (
              <div className={styles.layout}>
                <div className={styles.tableScroll}>
                  <DataTable
                    key={`${tab}-${subtab}-${basis}`}
                    columns={columns}
                    rows={visible}
                    rowKey={(row) => (tab === 'player' ? (row as PlayerStatRow).player_id : row.team)}
                    defaultSortKey={sortKey}
                    defaultSortDir={tab === 'defense' ? 'asc' : 'desc'}
                    selectedRowKey={selectedId}
                    onRowSelect={
                      tab === 'player' ? (row) => setSelectedId((row as PlayerStatRow).player_id) : undefined
                    }
                  />
                </div>
                {selected && (
                  <aside className={styles.rail} aria-label="Player detail">
                    <DetailPanel
                      title={`${selected.player_name} — ${selected.position} · ${selected.team}`}
                      defaultOpen
                      sections={PLAYER_SUBTABS.filter((s) => s.id !== 'bio').map((s) => ({
                        title: s.label,
                        fields: PLAYER_COLUMNS[s.id].slice(2).filter((c) => c.key !== 'games').map((c) => ({
                          label: c.header,
                          value: formatStat(selected[c.key], c.format),
                          tone: selected[c.key] == null ? ('unknown' as const) : ('neutral' as const),
                        })),
                      }))}
                    />
                  </aside>
                )}
              </div>
            ))}
        </>
      )}
    </div>
  )
}
