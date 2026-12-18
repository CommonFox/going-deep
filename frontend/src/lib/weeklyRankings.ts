/** Pure logic behind `/weekly-rankings`: everything is derived from `weekly_player_context` rows
 * (plus the optimal_lineup / waiver_rankings ids for the roster tag) already in the static export,
 * so the page adds no warehouse table. The game strip is built client-side from each player's
 * `game_opponent`, `game_kickoff` and `game_implied_team_total` — one entry per real game, the two
 * teams' rows merged by their sorted team pair.
 *
 * Deliberately no "start/sit" verdict anywhere here: rank and tier only (roadmap #136). */

import type { WeeklyPlayerContextRow } from './fixtures'
import { weeklyRankTier } from './playerDetail'
import { csvCell } from './csv'
import { rankByScore } from './rankingShared'

export const POSITION_CHIPS = ['ALL', 'QB', 'RB', 'WR', 'TE', 'FLEX', 'K', 'DST', 'P'] as const
/** The position chips worth showing: ALL and FLEX always, a position only when the league's rows
 * carry one — a position the league does not start is not in its export at all. */
export function availablePositionChips(rows: WeeklyPlayerContextRow[]): string[] {
  const present = new Set(rows.map((row) => row.position))
  return POSITION_CHIPS.filter((chip) => chip === 'ALL' || chip === 'FLEX' || present.has(chip))
}

export const FLEX_POSITIONS: readonly string[] = ['RB', 'WR', 'TE']
export const MAX_COMPARE = 4

export type RosterTag = 'mine' | 'free_agent' | 'on_waivers' | 'rostered' | 'unknown'
export type Availability = 'free_agent' | 'on_waivers'

export interface GameSide {
  team: string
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
    const side = (team: string): GameSide => {
      const teamRows = teams.get(team) ?? []
      const dvpRanks: Record<string, number | null> = {}
      for (const row of teamRows) {
        dvpRanks[row.position] = dvpRanks[row.position] ?? row.dvp_rank
      }
      return {
        team,
        impliedTotal: firstNonNull(teamRows.map((r) => r.game_implied_team_total)),
        gamescriptLean: firstNonNull(teamRows.map((r) => r.game_gamescript_lean)),
        dvpRanks,
      }
    }
    const sides: [GameSide, GameSide] = [side(a), side(b)]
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
}

export function filterRows(rows: WeeklyPlayerContextRow[], filter: RankingFilter): WeeklyPlayerContextRow[] {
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

/** The projection every league is ranked on: Sleeper's, the basis `weekly_position_rank` (the
 * Rank / tier column) and Lineup already use, so the two rank columns agree. ESPN's points stay
 * in their own column; they only stand in here when Sleeper has no projection at all. */
export function projectionFor(row: WeeklyPlayerContextRow): number | null {
  return row.sleeper_points ?? row.espn_points
}

/** Overall rank over the whole week's pool, computed before any chip or game filter so a rank
 * never changes as a filter is clicked. Ties share the better rank (1, 2, 2, 4). */
export function overallRanks(rows: WeeklyPlayerContextRow[]): Map<string, number> {
  return rankByScore(rows, (row) => row.player_id, projectionFor)
}

// waiver_rankings holds only these positions (`_SKILL_POSITIONS`), so absence from it says nothing
// about a kicker, defense or punter.
const WAIVER_POSITIONS: readonly string[] = ['QB', 'RB', 'WR', 'TE']

/** null: a K/DST/P not on my roster, whose availability no export carries. 'unknown': no waiver
 * file was published for the week (`waivers` null), so nothing says whether another team holds
 * the player — guessing Rostered would be wrong for every free agent. */
export function rosterTag(
  playerId: string,
  position: string,
  mine: Set<string>,
  waivers: Map<string, Availability> | null,
): RosterTag | null {
  if (mine.has(playerId)) return 'mine'
  if (!WAIVER_POSITIONS.includes(position)) return null
  if (waivers == null) return 'unknown'
  return waivers.get(playerId) ?? 'rostered'
}

export const ROSTER_TAG_LABELS: Record<RosterTag, string> = {
  mine: 'Mine',
  free_agent: 'Free agent',
  on_waivers: 'On waivers',
  rostered: 'Rostered',
  unknown: 'Unknown',
}

export function rankingsCsv(
  rows: WeeklyPlayerContextRow[],
  ranks: Map<string, number>,
  tags: Map<string, RosterTag | null>,
): string {
  const header = [
    'Rank', 'Player', 'Team', 'Pos', 'Status', 'Opp', 'Defense vs. position', 'Sleeper', 'ESPN', 'FantasyPros',
    'Pos rank / tier', 'Roster',
  ]
  const lines = rows.map((row) => {
    const rankTier = weeklyRankTier(row)
    const tag = tags.get(row.player_id)
    return [
      ranks.get(row.player_id), row.player_name, row.team, row.position, row.injury_status, row.game_opponent,
      row.dvp_rank, row.sleeper_points, row.espn_points, row.fantasypros_pos_rank, rankTier === '—' ? null : rankTier,
      tag ? ROSTER_TAG_LABELS[tag] : null,
    ].map(csvCell).join(',')
  })
  return [header.join(','), ...lines].join('\n')
}
