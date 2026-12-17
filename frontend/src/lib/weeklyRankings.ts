/** Pure logic behind `/weekly-rankings`: everything is derived from `weekly_player_context` rows
 * (plus the optimal_lineup / waiver_rankings ids for the roster tag) already in the static export,
 * so the page adds no warehouse table. The game strip is built client-side from each player's
 * `game_opponent`, `game_kickoff` and `game_implied_team_total` — one entry per real game, the two
 * teams' rows merged by their sorted team pair.
 *
 * Deliberately no "start/sit" verdict anywhere here: rank and tier only (roadmap #136). */

import type { WeeklyPlayerContextRow } from './fixtures'

export const POSITION_CHIPS = ['ALL', 'QB', 'RB', 'WR', 'TE', 'FLEX', 'K', 'DST', 'P'] as const
export const FLEX_POSITIONS: readonly string[] = ['RB', 'WR', 'TE']
export const MAX_COMPARE = 4

export type RosterTag = 'mine' | 'free_agent' | 'on_waivers' | 'rostered'
export type Availability = 'free_agent' | 'on_waivers'

export interface GameSide {
  team: string
  opponent: string
  impliedTotal: number | null
  gamescriptLean: string | null
  /** The dvp_rank this team's players face, per position — the opposing defense's rank. */
  dvpRanks: Record<string, number | null>
}

export interface Game {
  key: string
  kickoff: string | null
  sides: [GameSide, GameSide]
  overUnder: number | null
  favorite: string | null
  spread: number | null
}

// Implied totals are quoted to a half point or so; rounding to one decimal strips the
// floating-point noise of summing or subtracting them without hiding a real decimal.
function round1(value: number): number {
  return Math.round(value * 10) / 10
}

export function gameKey(team: string, opponent: string): string {
  return [team, opponent].sort().join('@')
}

function firstNonNull<T>(values: (T | null | undefined)[]): T | null {
  for (const value of values) if (value != null) return value
  return null
}

export function buildGames(rows: WeeklyPlayerContextRow[]): Game[] {
  const byGame = new Map<string, Map<string, WeeklyPlayerContextRow[]>>()
  for (const row of rows) {
    if (!row.team || !row.game_opponent) continue
    const key = gameKey(row.team, row.game_opponent)
    const teams = byGame.get(key) ?? new Map<string, WeeklyPlayerContextRow[]>()
    const teamRows = teams.get(row.team) ?? []
    teamRows.push(row)
    teams.set(row.team, teamRows)
    byGame.set(key, teams)
  }

  const games: Game[] = []
  for (const [key, teams] of byGame) {
    const [a, b] = key.split('@')
    const side = (team: string, opponent: string): GameSide => {
      const teamRows = teams.get(team) ?? []
      const dvpRanks: Record<string, number | null> = {}
      for (const row of teamRows) {
        dvpRanks[row.position] = dvpRanks[row.position] ?? row.dvp_rank
      }
      return {
        team,
        opponent,
        impliedTotal: firstNonNull(teamRows.map((r) => r.game_implied_team_total)),
        gamescriptLean: firstNonNull(teamRows.map((r) => r.game_gamescript_lean)),
        dvpRanks,
      }
    }
    const sides: [GameSide, GameSide] = [side(a, b), side(b, a)]
    const [first, second] = sides
    const both = first.impliedTotal != null && second.impliedTotal != null
    const kickoff = firstNonNull([...teams.values()].flat().map((r) => r.game_kickoff))
    games.push({
      key,
      kickoff,
      sides,
      overUnder: both ? round1(first.impliedTotal! + second.impliedTotal!) : null,
      favorite: both && first.impliedTotal !== second.impliedTotal
        ? first.impliedTotal! > second.impliedTotal! ? first.team : second.team
        : null,
      spread: both ? round1(Math.abs(first.impliedTotal! - second.impliedTotal!)) : null,
    })
  }

  // Games with no kickoff sort last.
  return games.sort(
    (x, y) =>
      (x.kickoff ?? '9999').localeCompare(y.kickoff ?? '9999') || x.key.localeCompare(y.key),
  )
}

export interface RankingFilter {
  position: string
  gameKey: string | null
  team: string | null
  query: string
}

export function filterRows(rows: WeeklyPlayerContextRow[], filter: RankingFilter): WeeklyPlayerContextRow[] {
  const query = filter.query.trim().toLowerCase()
  return rows.filter((row) => {
    if (filter.position === 'FLEX') {
      if (!FLEX_POSITIONS.includes(row.position)) return false
    } else if (filter.position !== 'ALL' && row.position !== filter.position) {
      return false
    }
    if (filter.gameKey != null) {
      if (!row.team || !row.game_opponent || gameKey(row.team, row.game_opponent) !== filter.gameKey) {
        return false
      }
    }
    if (filter.team != null && row.team !== filter.team) return false
    if (query && !row.player_name.toLowerCase().includes(query)) return false
    return true
  })
}

export function searchPlayers(
  rows: WeeklyPlayerContextRow[],
  query: string,
  limit = 8,
): WeeklyPlayerContextRow[] {
  const needle = query.trim().toLowerCase()
  if (!needle) return []
  return rows.filter((row) => row.player_name.toLowerCase().includes(needle)).slice(0, limit)
}

export function toggleCompare(ids: string[], id: string): string[] {
  if (ids.includes(id)) return ids.filter((existing) => existing !== id)
  if (ids.length >= MAX_COMPARE) return ids
  return [...ids, id]
}

/** The projection the platform toggle ranks on: the league's own source first (ESPN league ->
 * ESPN points), the other as fallback so a player one source missed still ranks. */
export function projectionFor(row: WeeklyPlayerContextRow, leagueKey: string): number | null {
  const [preferred, fallback] =
    leagueKey === 'espn' ? [row.espn_points, row.sleeper_points] : [row.sleeper_points, row.espn_points]
  return preferred ?? fallback
}

/** Overall rank over the whole week's pool, computed before any chip or game filter so a rank
 * never changes as a filter is clicked. Ties share the better rank (1, 2, 2, 4). */
export function overallRanks(rows: WeeklyPlayerContextRow[], leagueKey: string): Map<string, number> {
  const scored = rows
    .map((row) => ({ id: row.player_id, points: projectionFor(row, leagueKey) }))
    .filter((entry): entry is { id: string; points: number } => entry.points != null)
    .sort((a, b) => b.points - a.points)
  const ranks = new Map<string, number>()
  scored.forEach((entry, index) => {
    const previous = scored[index - 1]
    ranks.set(entry.id, previous && previous.points === entry.points ? ranks.get(previous.id)! : index + 1)
  })
  return ranks
}

export function rosterTag(
  playerId: string,
  mine: Set<string>,
  waivers: Map<string, Availability>,
): RosterTag {
  if (mine.has(playerId)) return 'mine'
  return waivers.get(playerId) ?? 'rostered'
}

export const ROSTER_TAG_LABELS: Record<RosterTag, string> = {
  mine: 'Mine',
  free_agent: 'Free agent',
  on_waivers: 'On waivers',
  rostered: 'Rostered',
}

function csvCell(value: string | number | null | undefined): string {
  if (value == null) return ''
  const text = String(value)
  return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

export function rankingsCsv(
  rows: WeeklyPlayerContextRow[],
  ranks: Map<string, number>,
  tags: Map<string, RosterTag>,
): string {
  const header = [
    'Rank', 'Player', 'Team', 'Pos', 'Opp', 'DvP rank', 'Sleeper', 'ESPN', 'FantasyPros',
    'Pos rank / tier', 'Roster',
  ]
  const lines = rows.map((row) => {
    const rankTier =
      row.weekly_position_rank == null || row.weekly_position_tier == null
        ? null
        : `${row.position}${row.weekly_position_rank} · tier ${row.weekly_position_tier}`
    const tag = tags.get(row.player_id)
    return [
      ranks.get(row.player_id), row.player_name, row.team, row.position, row.game_opponent,
      row.dvp_rank, row.sleeper_points, row.espn_points, row.fantasypros_pos_rank, rankTier,
      tag ? ROSTER_TAG_LABELS[tag] : null,
    ].map(csvCell).join(',')
  })
  return [header.join(','), ...lines].join('\n')
}
