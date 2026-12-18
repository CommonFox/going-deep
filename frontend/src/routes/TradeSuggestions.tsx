/** The Suggested trades and Targets tabs of the Trades page (#113): the trade finder's results
 * from the `trade_suggestions` export, two lists (Both gain, Best for me) and a Targets table, with
 * filters and a protect toggle kept in this component's state only — leaving the page forgets
 * them. Open hands a package to the calculator through its URL. Logic is `lib/tradeSuggestions.ts`. */

import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { DataTable, type Column } from '../components/DataTable/DataTable'
import { EmptyState } from '../components/EmptyState/EmptyState'
import { signed } from '../lib/trades'
import {
  emptyReason, filterOptions, filterRows, groupRows, openTradeSearch, rowsOf, targetRows, toggleProtected,
  type Filters, type ListKey, type SuggestionsState, type PlayerFacts, type Row, type Shape, type SuggestionsFile,
} from '../lib/tradeSuggestions'
import styles from './Trades.module.css'

const SHAPES: { value: Shape; label: string }[] = [
  { value: 'any', label: 'Any shape' },
  { value: '1-1', label: '1 for 1' },
  { value: '2-1', label: '2 for 1' },
  { value: '1-2', label: '1 for 2' },
  { value: '2-2', label: '2 for 2' },
]

const LISTS: { key: ListKey; label: string }[] = [
  { key: 'both_gain', label: 'Both gain' },
  { key: 'best_for_me', label: 'Best for me' },
]

const PAGE = 25

const unknown = (text = '—') => <span className="unknown">{text}</span>

function Filter({ label, value, onChange, children }: {
  label: string
  value: string
  onChange: (value: string) => void
  children: React.ReactNode
}) {
  return (
    <label className={styles.field}>
      <span className="label">{label}</span>
      <select className={styles.input} value={value} onChange={(event) => onChange(event.target.value)}>{children}</select>
    </label>
  )
}

export function TradeSuggestions({ tab, file, weeksLeft, players, nflTeams, myIds, state, setState }: {
  tab: 'suggested' | 'targets'
  file: SuggestionsFile
  weeksLeft: number
  players: Map<string, PlayerFacts>
  nflTeams: Map<string, string | null>
  myIds: string[]
  state: SuggestionsState
  setState: (state: SuggestionsState) => void
}) {
  const { filters, protectedIds } = state
  const [list, setList] = useState<ListKey>('both_gain')
  const [pages, setPages] = useState(1)
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const options = useMemo(() => filterOptions(file, players), [file, players])
  const name = (id: string) => players.get(id)?.name ?? id
  const setFilters = (patch: Partial<Filters>) => {
    setPages(1)
    setState({ ...state, filters: { ...filters, ...patch } })
  }

  // Targets read the packages from both lists, so the best change is over every package found.
  const all = useMemo(() => [...rowsOf(file, 'both_gain'), ...rowsOf(file, 'best_for_me')], [file])
  const listRows = useMemo(() => rowsOf(file, list), [file, list])
  const matching = filterRows(tab === 'targets' ? all : listRows, filters, players, protectedIds)

  // Only players who appear on my side of some package can be protected usefully.
  const protectable = useMemo(() => {
    const given = new Set(all.flatMap((row) => row.pkg.give))
    return myIds.filter((id) => given.has(id)).sort((a, b) => name(a).localeCompare(name(b)))
  }, [all, myIds, players]) // eslint-disable-line

  const reason = emptyReason({ weeksLeft, file, list: tab === 'targets' ? 'best_for_me' : list, matching: matching.length })

  const controls = (
    <div className={styles.filters}>
      <Filter label="Trade partner" value={filters.teamId === null ? '' : String(filters.teamId)} onChange={(v) => setFilters({ teamId: v === '' ? null : Number(v) })}>
        <option value="">All teams</option>
        {options.teams.map((team) => <option key={team.team_id} value={team.team_id}>{team.team_name}</option>)}
      </Filter>
      <Filter label="Shape" value={filters.shape} onChange={(v) => setFilters({ shape: v as Shape })}>
        {SHAPES.map((shape) => <option key={shape.value} value={shape.value}>{shape.label}</option>)}
      </Filter>
      <Filter label="Position to upgrade" value={filters.position ?? ''} onChange={(v) => setFilters({ position: v || null })}>
        <option value="">Any position</option>
        {options.positions.map((position) => <option key={position} value={position}>{position}</option>)}
      </Filter>
      <Filter label="Player to target" value={filters.target ?? ''} onChange={(v) => setFilters({ target: v || null })}>
        <option value="">Any player</option>
        {options.targets.map((target) => <option key={target.player_id} value={target.player_id}>{target.name}</option>)}
      </Filter>
    </div>
  )

  const protect = protectable.length > 0 && (
    <div className={styles.protect} role="group" aria-label="Protect players">
      <span className="label">Protect a player to hide packages that give the player away (forgotten when you leave this page)</span>
      <div className={styles.options}>
        {protectable.map((id) => (
          <button
            key={id}
            type="button"
            className={`mono ${styles.option}`}
            aria-pressed={protectedIds.has(id)}
            onClick={() => { setPages(1); setState({ ...state, protectedIds: toggleProtected(protectedIds, id) }) }}
          >
            {protectedIds.has(id) ? 'Protected: ' : 'Protect '}{name(id)}
          </button>
        ))}
      </div>
    </div>
  )

  const heading = (
    <p className="mono caption">
      Packages found from week {file.week} on; each one improves your lineup. Changes are signed points, regular season and playoffs kept apart; nothing here says whether the other team would accept.
    </p>
  )

  if (tab === 'targets') {
    const rows = targetRows(matching, players)
    type T = (typeof rows)[number]
    const columns: Column<T>[] = [
      { key: 'rank', header: 'Rank', accessor: (r) => r.rank },
      { key: 'player', header: 'Player', accessor: (r) => r.name },
      { key: 'team', header: 'Team', accessor: (r) => nflTeams.get(r.player_id) ?? null, render: (r) => nflTeams.get(r.player_id) ?? unknown() },
      { key: 'pos', header: 'Pos', accessor: (r) => r.position },
      { key: 'value', header: 'ROS value', accessor: (r) => r.trade_value, render: (r) => (r.trade_value == null ? unknown() : r.trade_value.toFixed(1)) },
      { key: 'owner', header: 'Owner', accessor: (r) => r.owner },
      { key: 'regular', header: 'Best change, regular season', accessor: (r) => r.regular_change, render: (r) => signed(r.regular_change) },
      { key: 'playoff', header: 'Best change, playoffs', accessor: (r) => r.playoff_change, render: (r) => signed(r.playoff_change) },
    ]
    return (
      <section className={styles.section}>
        <h2>Trade targets</h2>
        {heading}
        {controls}
        {protect}
        {reason ? <EmptyState message={reason} /> : (
          <div className={styles.tableScroll}>
            <DataTable columns={columns} rows={rows} rowKey={(r) => r.player_id} defaultSortKey="rank" />
          </div>
        )}
      </section>
    )
  }

  const groups = groupRows(matching)
  const shown = groups.slice(0, pages * PAGE)
  type Display = { row: Row; folded: boolean; moreCount: number; key: string }
  const keyOf = (row: Row) => `${row.teamId}:${row.pkg.give.join('+')}>${row.pkg.get.join('+')}`
  const display: Display[] = shown.flatMap((group) => {
    const key = keyOf(group.row)
    const head = { row: group.row, folded: false, moreCount: group.more.length, key }
    return expanded.has(key) ? [head, ...group.more.map((row) => ({ row, folded: true, moreCount: 0, key: keyOf(row) }))] : [head]
  })
  const names = (ids: string[]) => ids.map(name).join(', ')
  const change = (side: Row['pkg']['mine']) => `${signed(side.regular_change)} reg · ${signed(side.playoff_change)} playoffs`
  const columns: Column<Display>[] = [
    { key: 'partner', header: 'Trade partner', render: (d) => d.row.teamName },
    { key: 'give', header: 'You give', render: (d) => names(d.row.pkg.give) },
    { key: 'get', header: 'You get', render: (d) => names(d.row.pkg.get) },
    { key: 'mine', header: 'Your lineup', render: (d) => change(d.row.pkg.mine) },
    { key: 'theirs', header: 'Their lineup', render: (d) => change(d.row.pkg.theirs) },
    {
      key: 'actions',
      header: '',
      render: (d) => (
        <span className={styles.rowActions}>
          <Link className={styles.button} to={openTradeSearch(d.row.teamId, d.row.pkg)}>Open</Link>
          {d.moreCount > 0 && (
            <button
              type="button"
              className={styles.button}
              aria-expanded={expanded.has(d.key)}
              onClick={() => {
                const next = new Set(expanded)
                if (!next.delete(d.key)) next.add(d.key)
                setExpanded(next)
              }}
            >
              {expanded.has(d.key) ? 'Hide' : 'More like this'} ({d.moreCount})
            </button>
          )}
          {d.folded && <span className="label">more like this</span>}
        </span>
      ),
    },
  ]
  return (
    <section className={styles.section}>
      <h2>Suggested trades</h2>
      {heading}
      <div className={styles.chips} role="group" aria-label="List">
        {LISTS.map((entry) => (
          <button
            key={entry.key}
            type="button"
            className={`mono ${styles.option}`}
            aria-pressed={list === entry.key}
            onClick={() => { setList(entry.key); setPages(1); setExpanded(new Set()) }}
          >
            {entry.label} ({file.opponents.reduce((sum, o) => sum + o[`${entry.key}_total`], 0)})
          </button>
        ))}
      </div>
      {list === 'both_gain'
        ? <p className="mono caption">Ranked by the smaller of the two teams' gains.</p>
        : <p className="mono caption">Ranked by your gain; the other team may lose.</p>}
      {controls}
      {protect}
      {reason ? <EmptyState message={reason} /> : (
        <>
          <div className={styles.tableScroll}>
            <DataTable columns={columns} rows={display} rowKey={(d) => d.key} />
          </div>
          {shown.length < groups.length && (
            <button type="button" className={styles.button} onClick={() => setPages(pages + 1)}>
              Show more ({groups.length - shown.length} left)
            </button>
          )}
        </>
      )}
    </section>
  )
}
