/** Trade calculator — the Trades page of the trade-tool epic (#113). Pick a partner, put players
 * on each side, and read what the trade does to both starting lineups for the rest of the season.
 *
 * Reads `trade_inputs` (rosters' weekly projections, limits and injury status), `league_rosters`
 * and `team_positional_strength` (names and rank chips), `trade_value`, `weekly_player_context`
 * and `optimal_lineup` (only for the league's lineup slots), each at the newest file the manifest
 * lists for the platform toggle's league. Scoring is `lib/tradeEval.ts`, run in the browser on
 * whatever is typed, so nothing is precomputed per trade.
 *
 * The trade lives in the URL query (`lib/trades.ts`) so it can be bookmarked and another page can
 * open it. Numbers are signed and unweighted: regular-season and playoff weeks stay two numbers,
 * and nothing here says who won (roadmap #136). */

import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useLeague } from '../state/LeagueContext'
import { DataTable, type Column } from '../components/DataTable/DataTable'
import { StatusBadge } from '../components/StatusBadge/StatusBadge'
import { StatTile } from '../components/StatTile/StatTile'
import { EmptyState } from '../components/EmptyState/EmptyState'
import { LoadingState } from '../components/LoadingState/LoadingState'
import { ErrorState } from '../components/ErrorState/ErrorState'
import { isAvailable } from '../lib/manifest'
import { fetchExportFile, tableFilePath } from '../lib/exportFetch'
import { latestAvailable } from '../lib/rosRankings'
import type { OptimalLineupRow, TradeValueRow, WeeklyPlayerContextRow } from '../lib/fixtures'
import { evaluateTrade } from '../lib/tradeEval'
import {
  afterRoster, barFraction, buildTradeInput, canAddFreeAgent, deadlineLine, dropChoices, lineupRows,
  parseTrade, playerLine, signed, slotsFromLineup, strengthChips, teamsOf, tradeSearch, unprojectedNote, weeklyChanges,
  type LeagueRosterRow, type TeamStrengthRow, type TradeInputsFile, type TradePlayerRow, type TradeSelection,
} from '../lib/trades'
import { initialSuggestionsState, type PlayerFacts, type SuggestionsFile, type SuggestionsState } from '../lib/tradeSuggestions'
import { TradeSuggestions } from './TradeSuggestions'
import styles from './Trades.module.css'

interface Loaded {
  file: TradeInputsFile
  leagueRows: LeagueRosterRow[]
  strength: TeamStrengthRow[]
  values: Map<string, TradeValueRow>
  context: Map<string, WeeklyPlayerContextRow>
  lineup: { slots: Record<string, number>; flex: number; superflex: number }
  suggestions: SuggestionsFile | null
}

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'empty'; message: string }
  | { status: 'ready'; data: Loaded }

const unknown = (text = '—') => <span className="unknown">{text}</span>

async function load(manifest: ReturnType<typeof useLeague>['manifest'], leagueKey: string): Promise<State> {
  const key = latestAvailable(manifest, 'trade_inputs', leagueKey)
  if (!key) return { status: 'empty', message: `No trade data for ${leagueKey} yet.` }
  const fetchIfAvailable = async <T,>(table: string, at = key): Promise<T[]> =>
    isAvailable(manifest, table, at) ? fetchExportFile<T[]>(tableFilePath(table, at)) : []
  const latest = (table: string) => latestAvailable(manifest, table, leagueKey)
  const valueKey = latest('trade_value')
  const contextKey = latest('weekly_player_context')
  const lineupKey = latest('optimal_lineup')
  const suggestionsKey = latest('trade_suggestions')
  const [suggestions, file, leagueRows, strength, values, context, lineup] = await Promise.all([
    suggestionsKey ? fetchExportFile<SuggestionsFile>(tableFilePath('trade_suggestions', suggestionsKey)) : null,
    fetchExportFile<TradeInputsFile>(tableFilePath('trade_inputs', key)),
    fetchIfAvailable<LeagueRosterRow>('league_rosters'),
    fetchIfAvailable<TeamStrengthRow>('team_positional_strength'),
    valueKey ? fetchIfAvailable<TradeValueRow>('trade_value', valueKey) : [],
    contextKey ? fetchIfAvailable<WeeklyPlayerContextRow>('weekly_player_context', contextKey) : [],
    lineupKey ? fetchIfAvailable<OptimalLineupRow>('optimal_lineup', lineupKey) : [],
  ])
  if (leagueRows.length === 0) return { status: 'empty', message: `No league rosters for ${leagueKey} yet.` }
  if (lineup.length === 0) return { status: 'empty', message: `No lineup slots for ${leagueKey} yet.` }
  return {
    status: 'ready',
    data: {
      file,
      leagueRows,
      strength,
      values: new Map(values.map((row) => [row.player_id, row])),
      context: new Map(context.map((row) => [row.player_id, row])),
      lineup: slotsFromLineup(lineup),
      suggestions,
    },
  }
}

function RankChips({ label, chips }: { label: string; chips: ReturnType<typeof strengthChips> }) {
  return (
    <div className={styles.chipRow}>
      <span className={`label ${styles.chipLabel}`}>{label}</span>
      {chips.length === 0 ? unknown() : chips.map((chip) => (
        <span key={chip.position} className={`mono ${styles.rank}`} data-tint={chip.tint ?? undefined} title="Rank of remaining-season starting-lineup points at this position; 1 is most">
          {chip.position} #{chip.rank}
        </span>
      ))}
    </div>
  )
}

export function Trades() {
  const { leagueKey, manifest } = useLeague()
  const [search, setSearch] = useSearchParams()
  const [state, setState] = useState<State>({ status: 'loading' })
  const [retryToken, setRetryToken] = useState(0)
  const [week, setWeek] = useState<number | null>(null)

  useEffect(() => {
    let cancelled = false
    async function run() {
      setState({ status: 'loading' })
      try {
        const next = await load(manifest, leagueKey)
        if (!cancelled) setState(next)
      } catch (error) {
        if (!cancelled) setState({ status: 'error', message: error instanceof Error ? error.message : String(error) })
      }
    }
    run()
    return () => { cancelled = true }
  }, [manifest, leagueKey, retryToken])

  const [suggestionsState, setSuggestionsState] = useState<SuggestionsState>(initialSuggestionsState)
  const tab = search.get('tab') === 'suggested' ? 'suggested' : search.get('tab') === 'targets' ? 'targets' : 'calculator'
  const selection = useMemo(() => parseTrade(search.toString()), [search])
  const update = (patch: Partial<TradeSelection>) =>
    setSearch(tradeSearch({ ...selection, ...patch }).slice(1), { replace: true })

  if (state.status === 'loading') return <LoadingState label="Loading the trade calculator…" />
  if (state.status === 'empty') return <EmptyState message={state.message} />
  if (state.status === 'error') return <ErrorState message={state.message} onRetry={() => setRetryToken((n) => n + 1)} />
  const { data } = state
  return (
    <div className={styles.page}>
      <nav className={styles.tabs} aria-label="Trade tools">
        {[
          { id: 'calculator', label: 'Calculator', to: '/trades' },
          { id: 'suggested', label: 'Suggested trades', to: '/trades?tab=suggested' },
          { id: 'targets', label: 'Targets', to: '/trades?tab=targets' },
        ].map((entry) => (
          <Link
            key={entry.id}
            to={entry.to}
            className={`mono ${styles.button} ${styles.tab}`}
            aria-current={tab === entry.id ? 'page' : undefined}
          >
            {entry.label}
          </Link>
        ))}
      </nav>
      {tab === 'calculator' && data.file.weeks.length === 0 ? (
        <EmptyState message="No weeks are left this season." />
      ) : tab === 'calculator' ? (
        <Calculator data={data} selection={selection} update={update} week={week} setWeek={setWeek} />
      ) : data.suggestions ? (
        <SuggestionsTab data={data} tab={tab} state={suggestionsState} setState={setSuggestionsState} />
      ) : (
        <EmptyState message={`No trade suggestions for ${leagueKey} yet.`} />
      )}
    </div>
  )
}

function SuggestionsTab({ data, tab, state, setState }: {
  data: Loaded
  tab: 'suggested' | 'targets'
  state: SuggestionsState
  setState: (state: SuggestionsState) => void
}) {
  const { file, leagueRows, values, suggestions } = data
  const players = useMemo(() => new Map<string, PlayerFacts>(
    file.players.filter((p) => p.player_id).map((p) => [
      p.player_id as string,
      { name: p.player_name, position: p.position, trade_value: values.get(p.player_id as string)?.trade_value ?? null },
    ]),
  ), [file, values])
  const nflTeams = useMemo(() => new Map([...values].map(([id, row]) => [id, row.team])), [values])
  const mine = teamsOf(leagueRows).find((team) => team.is_mine)
  const myIds = file.players
    .filter((p) => mine && p.team_id === mine.team_id && p.status === 'active' && p.player_id)
    .map((p) => p.player_id as string)
  return (
    <TradeSuggestions
      tab={tab}
      file={suggestions as SuggestionsFile}
      weeksLeft={file.weeks.length}
      players={players}
      nflTeams={nflTeams}
      myIds={myIds}
      state={state}
      setState={setState}
    />
  )
}

function Calculator({ data, selection, update, week, setWeek }: {
  data: Loaded
  selection: TradeSelection
  update: (patch: Partial<TradeSelection>) => void
  week: number | null
  setWeek: (week: number) => void
}) {
  const { file, leagueRows, strength, values, context, lineup } = data
  const teams = teamsOf(leagueRows)
  const mine = teams.find((team) => team.is_mine)
  const partner = teams.find((team) => team.team_id === selection.teamId && !team.is_mine) ?? null
  const byId = useMemo(() => new Map(file.players.filter((p) => p.player_id).map((p) => [p.player_id as string, p])), [file])
  const deadline = deadlineLine({ weeks: file.weeks, week: file.week, limits: file.limits, today: new Date() })

  const rosterOf = (teamId: number) =>
    file.players.filter((p) => p.team_id === teamId && p.status === 'active' && p.player_id !== null)
  const myRoster = mine ? rosterOf(mine.team_id) : []
  const theirRoster = partner ? rosterOf(partner.team_id) : []
  const myIds = new Set(myRoster.map((p) => p.player_id))
  const theirIds = new Set(theirRoster.map((p) => p.player_id))

  // A bookmarked or hand-edited URL can name anyone; only players actually on each roster count.
  const give = selection.give.filter((id) => myIds.has(id))
  const get = selection.get.filter((id) => theirIds.has(id))

  const input = useMemo(() => {
    if (!mine || !partner) return null
    return buildTradeInput({
      file, leagueRows, values: new Map([...values].map(([id, row]) => [id, row.trade_value ?? 0])),
      ...lineup, mine: mine.team_id, other: partner.team_id, give, get,
      myDrop: selection.myDrop, theirDrop: selection.theirDrop, myFa: selection.myFa, theirFa: selection.theirFa,
    })
  }, [file, leagueRows, values, lineup, mine, partner, give.join(), get.join(), selection.myDrop, selection.theirDrop, selection.myFa, selection.theirFa]) // eslint-disable-line

  let outcome: { result: ReturnType<typeof evaluateTrade> } | { error: string } | null = null
  if (input && give.length > 0 && get.length > 0) {
    try {
      outcome = { result: evaluateTrade(input) }
    } catch (error) {
      outcome = { error: error instanceof Error ? error.message : String(error) }
    }
  }
  const result = outcome && 'result' in outcome ? outcome.result : null

  const name = (id: string) => byId.get(id)?.player_name ?? id
  const freeAgents = useMemo(
    () => file.players
      .filter((p) => p.status === 'free_agent' && p.player_id)
      .sort((a, b) => (values.get(b.player_id!)?.trade_value ?? 0) - (values.get(a.player_id!)?.trade_value ?? 0))
      .slice(0, 40),
    [file, values],
  )

  const shownWeek = week !== null && file.weeks.includes(week) ? week : file.weeks[0]

  return (
    <div>
      <h1>Trade calculator</h1>
      <p className="mono caption" role="status">{deadline.text}</p>
      <p className="mono caption">
        {file.season} season · projections for weeks {file.weeks[0]}–{file.weeks[file.weeks.length - 1]} · changes are signed points over those weeks, regular season and playoffs kept apart
      </p>

      <div className={styles.partner}>
        <label className={styles.field}>
          <span className="label">Trade with</span>
          <select
            className={styles.input}
            value={partner?.team_id ?? ''}
            onChange={(event) => update({
              teamId: event.target.value === '' ? null : Number(event.target.value),
              give: [], get: [], myDrop: null, theirDrop: null, myFa: null, theirFa: null,
            })}
          >
            <option value="">Choose a team</option>
            {teams.filter((team) => !team.is_mine).map((team) => (
              <option key={team.team_id} value={team.team_id}>{team.team_name}</option>
            ))}
          </select>
        </label>
        {mine && <RankChips label={mine.team_name} chips={strengthChips(strength, mine.team_id)} />}
        {partner && <RankChips label={partner.team_name} chips={strengthChips(strength, partner.team_id)} />}
      </div>

      {!partner || !mine ? (
        <EmptyState message="Choose a team to trade with." />
      ) : (
        <>
          <div className={styles.sides}>
            <Side
              title="You give"
              roster={myRoster}
              chosen={give}
              onChange={(ids) => update({ give: ids, myDrop: null, theirDrop: null, myFa: null, theirFa: null })}
              values={values}
              context={context}
              byId={byId}
            />
            <Side
              title="You get"
              roster={theirRoster}
              chosen={get}
              onChange={(ids) => update({ get: ids, myDrop: null, theirDrop: null, myFa: null, theirFa: null })}
              values={values}
              context={context}
              byId={byId}
            />
          </div>

          {outcome && 'error' in outcome && <p className={styles.problem} role="alert">{outcome.error}</p>}
          {!outcome && <EmptyState message="Add at least one player to each side to see what the trade does." />}

          {result && input && (
            <>
              {[
                { side: 'me' as const, label: mine.team_name, ids: give, received: get, roster: myRoster, drop: selection.myDrop, fa: selection.myFa, key: ['myDrop', 'myFa'] as const },
                { side: 'them' as const, label: partner.team_name, ids: get, received: give, roster: theirRoster, drop: selection.theirDrop, fa: selection.theirFa, key: ['theirDrop', 'theirFa'] as const },
              ].map(({ side, label, ids, received, roster, drop, fa, key }) => {
                const dropped = result[side].dropped
                const team = input.teams[side]
                const rosterIds = roster.map((p) => p.player_id as string)
                // The free-agent control is offered against the roster as it stands after the
                // named drop only; an automatic drop means the side has no open spot anyway.
                const canFa = dropped.length === (drop ? 1 : 0) && canAddFreeAgent(team, ids, received, drop)
                return (
                  <div key={side} className={styles.sideNotes}>
                    {dropped.length > 0 && (
                      <label className={styles.field}>
                        <span className="label">{label} drops {dropped.map(name).join(', ')}{drop ? '' : ' (lowest trade value)'}</span>
                        <select
                          className={styles.input}
                          aria-label={`Change ${label}'s drop`}
                          value={drop ?? ''}
                          onChange={(event) => update({ [key[0]]: event.target.value || null, [key[1]]: null })}
                        >
                          <option value="">Automatic: lowest trade value</option>
                          {dropChoices(rosterIds, ids).map((id) => <option key={id} value={id}>{name(id)}</option>)}
                        </select>
                      </label>
                    )}
                    {(canFa || fa) && (
                      <label className={styles.field}>
                        <span className="label">{label}: free agent for the open spot</span>
                        <select
                          className={styles.input}
                          value={fa ?? ''}
                          onChange={(event) => update({ [key[1]]: event.target.value || null })}
                        >
                          <option value="">None</option>
                          {freeAgents.map((p) => (
                            <option key={p.player_id} value={p.player_id as string}>{p.player_name} · {p.position}</option>
                          ))}
                        </select>
                      </label>
                    )}
                  </div>
                )
              })}

              <section className={styles.section}>
                <h2>What changes</h2>
                <div className={styles.tiles}>
                  {[{ side: 'me' as const, label: mine.team_name }, { side: 'them' as const, label: partner.team_name }].map(({ side, label }) => (
                    <div key={side} className={styles.tileGroup}>
                      <h3 className="label">{label}</h3>
                      <div className={styles.tileRow}>
                        <StatTile label={`Regular season, wks ${file.weeks[0]}–14`} value={signed(result[side].regular_change)} />
                        <StatTile label="Playoffs, wks 15–17" value={signed(result[side].playoff_change)} />
                        <StatTile label="Roster trade value" value={signed(result[side].trade_value_change)} />
                      </div>
                      {unprojectedNote(result[side].unprojected, name) && (
                        <p className="caption">{unprojectedNote(result[side].unprojected, name)}</p>
                      )}
                    </div>
                  ))}
                </div>
                <WeekStrip
                  mineLabel={mine.team_name}
                  theirLabel={partner.team_name}
                  mine={weeklyChanges(result.me)}
                  theirs={weeklyChanges(result.them)}
                />
              </section>

              <section className={styles.section}>
                <h2>Starting lineups</h2>
                <label className={styles.field}>
                  <span className="label">Week</span>
                  <select className={styles.input} value={shownWeek} onChange={(event) => setWeek(Number(event.target.value))}>
                    {file.weeks.map((w) => <option key={w} value={w}>Week {w}</option>)}
                  </select>
                </label>
                {[
                  { label: mine.team_name, roster: myRoster, ids: give, received: get, side: 'me' as const, fa: selection.myFa },
                  { label: partner.team_name, roster: theirRoster, ids: get, received: give, side: 'them' as const, fa: selection.theirFa },
                ].map(({ label, roster, ids, received, side, fa }) => (
                  <LineupCompare
                    key={side}
                    label={label}
                    week={shownWeek}
                    name={name}
                    before={lineupRows(input, roster.map((p) => p.player_id as string), shownWeek)}
                    after={lineupRows(input, afterRoster(roster.map((p) => p.player_id as string), ids, received, result[side].dropped, fa), shownWeek)}
                  />
                ))}
              </section>
            </>
          )}
        </>
      )}
    </div>
  )
}

function Side({ title, roster, chosen, onChange, values, context, byId }: {
  title: string
  roster: TradePlayerRow[]
  chosen: string[]
  onChange: (ids: string[]) => void
  values: Map<string, TradeValueRow>
  context: Map<string, WeeklyPlayerContextRow>
  byId: Map<string, TradePlayerRow>
}) {
  const [query, setQuery] = useState('')
  const needle = query.trim().toLowerCase()
  const options = roster
    .filter((p) => !chosen.includes(p.player_id as string) && (!needle || p.player_name.toLowerCase().includes(needle)))
    .sort((a, b) => (values.get(b.player_id!)?.trade_value ?? 0) - (values.get(a.player_id!)?.trade_value ?? 0))
    .slice(0, 8)

  const rows = chosen.flatMap((id) => {
    const row = byId.get(id)
    return row ? [{ row, line: playerLine(row, values.get(id), context.get(id)) }] : []
  })
  type Row = (typeof rows)[number]
  const columns: Column<Row>[] = [
    { key: 'player', header: 'Player', accessor: (r) => r.line.name },
    { key: 'pos', header: 'Pos', accessor: (r) => r.line.position },
    { key: 'team', header: 'Team', render: (r) => r.line.team ?? unknown() },
    { key: 'ros', header: 'ROS points', render: (r) => r.line.rosPoints },
    { key: 'value', header: 'Trade value', render: (r) => r.line.tradeValue },
    {
      key: 'injury',
      header: 'Injury',
      render: (r) => (r.line.injury ? <StatusBadge status={r.line.injury} source={r.row.injury_status_source} /> : unknown()),
    },
    { key: 'role', header: 'Role trend', render: (r) => r.line.roleTrend },
    {
      key: 'remove',
      header: '',
      render: (r) => (
        <button type="button" className={styles.button} onClick={() => onChange(chosen.filter((id) => id !== r.line.player_id))}>
          Remove {r.line.name}
        </button>
      ),
    },
  ]

  return (
    <section className={styles.side} aria-label={title}>
      <h2>{title}</h2>
      <input
        type="search"
        className={styles.input}
        placeholder="Search this roster"
        aria-label={`Search players for ${title}`}
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      <div className={styles.options}>
        {options.map((p) => (
          <button key={p.player_id} type="button" className={`mono ${styles.option}`} onClick={() => onChange([...chosen, p.player_id as string])}>
            + {p.player_name} · {p.position}
          </button>
        ))}
        {options.length === 0 && <span className="unknown">No players match</span>}
      </div>
      {rows.length > 0 && (
        <div className={styles.tableScroll}>
          <DataTable columns={columns} rows={rows} rowKey={(r) => r.line.player_id as string} />
        </div>
      )}
    </section>
  )
}

function WeekStrip({ mineLabel, theirLabel, mine, theirs }: {
  mineLabel: string
  theirLabel: string
  mine: { week: number; change: number }[]
  theirs: { week: number; change: number }[]
}) {
  const largest = Math.max(1, ...mine.map((w) => Math.abs(w.change)), ...theirs.map((w) => Math.abs(w.change)))
  return (
    <figure className={styles.strip} aria-label="Change in starting-lineup points per week">
      <figcaption className="label">Change per week</figcaption>
      <div className={styles.legend}>
        <span className={styles.keyMine}>{mineLabel}</span>
        <span className={styles.keyTheirs}>{theirLabel}</span>
      </div>
      <div className={styles.bars}>
        {mine.map((m, index) => {
          const t = theirs[index]
          return (
            <div key={m.week} className={styles.weekColumn}>
              <div className={styles.pair}>
                {[{ value: m.change, cls: styles.barMine, who: mineLabel }, { value: t.change, cls: styles.barTheirs, who: theirLabel }].map(({ value, cls, who }) => {
                  const fraction = barFraction(value, largest)
                  return (
                    <div key={who} className={styles.slot} title={`${who}: ${signed(value)}`}>
                      <div className={styles.half}>
                        {fraction > 0 && <div className={cls} style={{ height: `${fraction * 100}%` }} />}
                      </div>
                      <div className={styles.half}>
                        {fraction < 0 && <div className={cls} style={{ height: `${-fraction * 100}%` }} />}
                      </div>
                    </div>
                  )
                })}
              </div>
              <span className={`mono ${styles.weekNumber}`}>{m.week}</span>
              <span className={`mono ${styles.weekValue}`}>{signed(m.change)}</span>
              <span className={`mono ${styles.weekValue}`}>{signed(t.change)}</span>
            </div>
          )
        })}
      </div>
    </figure>
  )
}

function LineupCompare({ label, week, name, before, after }: {
  label: string
  week: number
  name: (id: string) => string
  before: ReturnType<typeof lineupRows>
  after: ReturnType<typeof lineupRows>
}) {
  type Row = { slot: string; before: (typeof before)[number]; after: (typeof after)[number] }
  const rows: Row[] = before.map((row, index) => ({ slot: row.slot, before: row, after: after[index] }))
  const cell = (entry: Row['before']) => (entry.player_id ? name(entry.player_id) : unknown('empty'))
  const pts = (entry: Row['before']) => (entry.points != null ? `${entry.points.toFixed(1)} pts` : '—')
  const columns: Column<Row>[] = [
    { key: 'slot', header: 'Slot', accessor: (r) => r.slot },
    { key: 'before', header: 'Before', render: (r) => cell(r.before) },
    { key: 'beforePts', header: 'Projected', render: (r) => pts(r.before) },
    { key: 'after', header: 'After', render: (r) => cell(r.after) },
    { key: 'afterPts', header: 'Projected after', render: (r) => pts(r.after) },
  ]
  return (
    <div className={styles.lineup}>
      <h3 className="label">{label} · week {week}</h3>
      <div className={styles.tableScroll}>
        <DataTable columns={columns} rows={rows} rowKey={(r) => r.slot} />
      </div>
    </div>
  )
}
