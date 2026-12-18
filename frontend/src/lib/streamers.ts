/** Pure logic behind `/streamers`: grouping the long `streamer_projections` export (one row per
 * player per target week) into one row per kicker, defense or punter, and averaging.
 *
 * Averaging rule, applied to both windows: a bye is left out (the team did not play, so it is not
 * a zero), and a played week with no number makes the whole average unknown rather than quietly
 * averaging what is left. A zero is never invented for a missing number. */

import { csvCell } from './csv'
import type { Manifest } from './manifest'
import { POSITION_CHIPS, ROSTER_TAG_LABELS, type RosterTag } from './weeklyRankings'

export const STREAMER_POSITIONS: readonly string[] = ['K', 'DST', 'P']
export const STREAMER_CHIPS = POSITION_CHIPS.filter(
  (chip) => chip === 'ALL' || STREAMER_POSITIONS.includes(chip),
)
/** Weeks shown ahead: the as-of week and the two after it. */
export const WEEKS_AHEAD = 3
/** Both leagues play their playoffs in weeks 15 to 17. */
export const PLAYOFF_FIRST_WEEK = 15
export const PLAYOFF_LAST_WEEK = 17

export interface StreamerProjectionRow {
  league_key: string
  season: number
  as_of_week: number
  player_id: string
  player_name: string
  position: string
  team: string | null
  target_week: number
  opponent: string | null
  is_bye: boolean
  sleeper_points: number | null
  inhouse_points: number | null
}

export type WeekCell = { kind: 'points'; points: number } | { kind: 'bye' } | { kind: 'unknown' }

export interface StreamerPlayer {
  player_id: string
  player_name: string
  position: string
  team: string | null
  cells: { week: number; opponent: string | null; cell: WeekCell }[]
  average: number | null
  playoffAverage: number | null
  /** kicker_punter_weekly's number for the as-of week; its own column, never averaged in. */
  inhouse: number | null
}

export function weekCell(row: StreamerProjectionRow | undefined): WeekCell {
  if (row == null) return { kind: 'unknown' }
  if (row.is_bye) return { kind: 'bye' }
  if (row.sleeper_points == null) return { kind: 'unknown' }
  return { kind: 'points', points: row.sleeper_points }
}

/** The as-of week and the next two, stopping at week 17: weeks after it are not fantasy weeks and
 * the table holds no rows for them. */
export function shownWeeks(asOfWeek: number): number[] {
  const weeks: number[] = []
  for (let week = asOfWeek; week < asOfWeek + WEEKS_AHEAD && week <= PLAYOFF_LAST_WEEK; week++) weeks.push(week)
  return weeks
}

export function playoffWeeks(asOfWeek: number): number[] {
  const weeks: number[] = []
  for (let week = Math.max(asOfWeek, PLAYOFF_FIRST_WEEK); week <= PLAYOFF_LAST_WEEK; week++) weeks.push(week)
  return weeks
}

function average(cells: WeekCell[]): number | null {
  if (cells.some((cell) => cell.kind === 'unknown')) return null
  const played = cells.filter((cell): cell is { kind: 'points'; points: number } => cell.kind === 'points')
  if (played.length === 0) return null
  return played.reduce((sum, cell) => sum + cell.points, 0) / played.length
}

export function buildStreamers(rows: StreamerProjectionRow[], asOfWeek: number): StreamerPlayer[] {
  const byPlayer = new Map<string, Map<number, StreamerProjectionRow>>()
  for (const row of rows) {
    const weeks = byPlayer.get(row.player_id) ?? new Map<number, StreamerProjectionRow>()
    weeks.set(row.target_week, row)
    byPlayer.set(row.player_id, weeks)
  }

  const shown = shownWeeks(asOfWeek)
  const playoff = playoffWeeks(asOfWeek)
  const players: StreamerPlayer[] = []
  for (const weeks of byPlayer.values()) {
    const any = weeks.values().next().value as StreamerProjectionRow
    const cells = shown.map((week) => ({
      week,
      opponent: weeks.get(week)?.opponent ?? null,
      cell: weekCell(weeks.get(week)),
    }))
    players.push({
      player_id: any.player_id,
      player_name: any.player_name,
      position: any.position,
      team: any.team,
      cells,
      average: average(cells.map((entry) => entry.cell)),
      playoffAverage: playoff.length === 0 ? null : average(playoff.map((week) => weekCell(weeks.get(week)))),
      inhouse: weeks.get(asOfWeek)?.inhouse_points ?? null,
    })
  }
  return players.sort((a, b) => a.player_name.localeCompare(b.player_name))
}

export function filterStreamers(players: StreamerPlayer[], position: string): StreamerPlayer[] {
  return position === 'ALL' ? players : players.filter((player) => player.position === position)
}

function cellText(cell: WeekCell): string {
  if (cell.kind === 'bye') return 'BYE'
  return cell.kind === 'points' ? String(cell.points) : ''
}

export function streamersCsv(
  players: StreamerPlayer[],
  tags: Map<string, RosterTag | null>,
  asOfWeek: number,
): string {
  const shown = shownWeeks(asOfWeek)
  const playoff = playoffWeeks(asOfWeek)
  const header = [
    'Player', 'Team', 'Pos',
    ...shown.map((week) => `Week ${week}`),
    ...(shown.length > 0 ? [`Average (weeks ${shown[0]}-${shown[shown.length - 1]})`] : []),
    ...(playoff.length > 0 ? [`Playoff average (weeks ${playoff[0]}-${playoff[playoff.length - 1]})`] : []),
    `In-house (week ${asOfWeek})`,
    'Roster',
  ]
  const lines = players.map((player) => {
    const tag = tags.get(player.player_id)
    return [
      player.player_name, player.team, player.position,
      ...player.cells.map((entry) => cellText(entry.cell)),
      ...(shown.length > 0 ? [player.average] : []),
      ...(playoff.length > 0 ? [player.playoffAverage] : []),
      player.inhouse,
      tag ? ROSTER_TAG_LABELS[tag] : null,
    ].map(csvCell).join(',')
  })
  return [header.join(','), ...lines].join('\n')
}

/** The newest as-of week the export holds streamer rows for. Not `current_week.json`'s week: that is
 * derived from game dates, while the table is built for Sleeper's own current week, and the two can
 * differ for a day or two around a Monday night game. The table's windows are relative to its own
 * as-of week, so it is the one to label the page with. */
export function latestStreamerWeek(manifest: Manifest, leagueKey: string, season: number): number | null {
  const weeks = manifest.available
    .filter((entry) => entry.table === 'streamer_projections' && entry.league_key === leagueKey && entry.season === season)
    .map((entry) => entry.week)
  return weeks.length === 0 ? null : Math.max(...weeks)
}
