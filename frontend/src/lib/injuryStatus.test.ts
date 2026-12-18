/** Cases for the missing-reasons helpers in `injuryStatus.ts` (the captain's words: a status badge
 * on Lineup, Waiver, Weekly rankings and Trades; warn when an Out or IR player is in the optimal
 * lineup; a player with no projection reads "Not projected", not a dash).
 *
 * 1. Out, IR, PUP and Suspended are unavailable (the Python twin is `UNAVAILABLE`); Doubtful,
 *    Questionable and no status are not.
 * 2. `lineupWarning` names each unavailable starter with his slot and status, in slot order given,
 *    and is null for a clean lineup or a Questionable starter.
 * 3. An empty slot (no player) never warns, whatever its status field holds.
 * 4. `projectionText` reads "Not projected" for null/undefined, the number to two decimals
 *    otherwise, and a real 0 stays "0.00" — a zero is a projection.
 * 5. `opponentText` shows the opponent, "bye" only when the schedule says bye, else a dash.
 */
import { describe, expect, it } from 'vitest'
import {
  isUnavailable, lineupWarning, opponentText, projectionText, NOT_PROJECTED,
} from './injuryStatus'

describe('isUnavailable', () => {
  it.each(['Out', 'IR', 'PUP', 'Suspended'])('%s will not play', (status) => {
    expect(isUnavailable(status)).toBe(true)
  })
  it.each(['Doubtful', 'Questionable', null, undefined])('%s may play', (status) => {
    expect(isUnavailable(status)).toBe(false)
  })
})

describe('lineupWarning', () => {
  const starter = (slot: string, name: string, status: string | null, id: string | null = name) => ({
    slot, player_id: id, player_name: name, injury_status: status,
  })

  it('names each Out or IR starter with slot and status', () => {
    const rows = [
      starter('QB1', 'Pat', null), starter('WR1', 'Puka Nacua', 'IR'),
      starter('RB1', 'Cam', 'Out'), starter('TE1', 'Tom', 'Questionable'),
    ]
    expect(lineupWarning(rows)).toBe('Out or IR in your lineup: Puka Nacua (WR1, IR), Cam (RB1, Out)')
  })

  it('is null for a clean lineup', () => {
    expect(lineupWarning([starter('QB1', 'Pat', null), starter('TE1', 'Tom', 'Doubtful')])).toBeNull()
  })

  it('ignores an empty slot', () => {
    expect(lineupWarning([starter('P1', 'x', 'Out', null)])).toBeNull()
  })
})

describe('projectionText', () => {
  it('reads Not projected for a missing number, never a dash', () => {
    expect(projectionText(null)).toBe(NOT_PROJECTED)
    expect(projectionText(undefined)).toBe('Not projected')
  })
  it('keeps a real number, including zero', () => {
    expect(projectionText(12.294)).toBe('12.29')
    expect(projectionText(0)).toBe('0.00')
  })
})

describe('opponentText', () => {
  it('says bye only when the schedule does', () => {
    expect(opponentText('CLE', false)).toBe('CLE')
    expect(opponentText(null, true)).toBe('bye')
    expect(opponentText(null, false)).toBe('—')
    expect(opponentText(null, null)).toBe('—')
  })
})
