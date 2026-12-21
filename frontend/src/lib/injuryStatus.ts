/** Why a number is blank, as plain strings the pages share: an injury label's meaning, the
 * "Not projected" text, and the warning for an Out or IR starter. The labels themselves are
 * written by `src/gold/injury_status.py` (`player_injury_status`); `UNAVAILABLE` there is the
 * Python twin of `UNAVAILABLE_STATUSES` here. */

export const UNAVAILABLE_STATUSES: readonly string[] = ['Out', 'IR', 'PUP', 'Suspended']

export const NOT_PROJECTED = 'Not projected'

/** The player will not play: a zero for him is a fact, not a missing number. */
export function isUnavailable(status: string | null | undefined): boolean {
  return status != null && UNAVAILABLE_STATUSES.includes(status)
}

/** A projection to two decimals; a missing one says so instead of leaving a dash. */
export function projectionText(points: number | null | undefined): string {
  return points == null ? NOT_PROJECTED : points.toFixed(2)
}

/** The opponent, or "bye" only when the schedule says the team has no game that week. */
export function opponentText(opponent: string | null | undefined, isBye: boolean | null | undefined): string {
  return opponent ?? (isBye ? 'bye' : '—')
}

interface LineupStarter {
  slot: string
  player_id: string | null
  player_name: string | null
  injury_status?: string | null
}

/** One sentence naming each Out or IR-type player seated in the lineup, or null when there is none. */
export function lineupWarning(starters: LineupStarter[]): string | null {
  const flagged = starters.filter((row) => row.player_id && isUnavailable(row.injury_status))
  if (flagged.length === 0) return null
  return `Out or IR in your lineup: ${flagged
    .map((row) => `${row.player_name} (${row.slot}, ${row.injury_status})`)
    .join(', ')}`
}
