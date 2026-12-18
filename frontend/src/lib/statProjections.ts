import { csvCell } from './csv'

/** Pure logic behind `/stat-projections`: filtering and CSV over `weekly_stat_projections` rows. */

export interface StatProjectionRow {
  league_key: string
  season: number
  week: number
  player_id: string
  player_name: string
  position: string
  team: string | null
  opponent: string | null
  is_bye?: boolean | null
  implied_team_total: number | null
  pass_att: number | null
  pass_yd: number | null
  pass_td: number | null
  pass_int: number | null
  rush_att: number | null
  rush_yd: number | null
  rush_td: number | null
  rec_tgt: number | null
  rec: number | null
  rec_yd: number | null
  rec_td: number | null
  fum_lost: number | null
}

export const STAT_POSITION_CHIPS = ['ALL', 'QB', 'RB', 'WR', 'TE', 'FLEX'] as const
const FLEX_POSITIONS: readonly string[] = ['RB', 'WR', 'TE']

export interface StatFilter {
  position: string
  /** 'ALL' or a team abbreviation. */
  team: string
  query: string
}

export function filterStatRows(rows: StatProjectionRow[], filter: StatFilter): StatProjectionRow[] {
  const needle = filter.query.trim().toLowerCase()
  return rows.filter((row) => {
    if (filter.position === 'FLEX') {
      if (!FLEX_POSITIONS.includes(row.position)) return false
    } else if (filter.position !== 'ALL' && row.position !== filter.position) {
      return false
    }
    if (filter.team !== 'ALL' && row.team !== filter.team) return false
    return !needle || row.player_name.toLowerCase().includes(needle)
  })
}

export function teamOptions(rows: StatProjectionRow[]): string[] {
  return [...new Set(rows.map((row) => row.team).filter((team): team is string => team != null))].sort()
}

/** The order the table opens in and the CSV is written in: teams with the biggest implied total
 * first, teammates (who share one total) alphabetically, no line last. */
export function orderStatRows(rows: StatProjectionRow[]): StatProjectionRow[] {
  return [...rows].sort(
    (a, b) =>
      (b.implied_team_total ?? -Infinity) - (a.implied_team_total ?? -Infinity)
      || a.player_name.localeCompare(b.player_name),
  )
}

export function statProjectionsCsv(rows: StatProjectionRow[]): string {
  const header = [
    'Player', 'Pos', 'Team', 'Opp', 'Team implied total',
    'Pass att', 'Pass yds', 'Pass TD', 'INT',
    'Rush att', 'Rush yds', 'Rush TD',
    'Targets', 'Rec', 'Rec yds', 'Rec TD', 'Fumbles lost',
  ]
  const lines = rows.map((r) =>
    [
      r.player_name, r.position, r.team, r.opponent, r.implied_team_total,
      r.pass_att, r.pass_yd, r.pass_td, r.pass_int,
      r.rush_att, r.rush_yd, r.rush_td,
      r.rec_tgt, r.rec, r.rec_yd, r.rec_td, r.fum_lost,
    ].map(csvCell).join(','),
  )
  return [header.join(','), ...lines].join('\n')
}
