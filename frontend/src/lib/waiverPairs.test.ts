/** Wording and ordering for waiver add/drop pairs (GOD-54). Fixtures are hand-built rows shaped
 * like the `waiver_pairs` export; expected values are worked out by hand. */
import { describe, expect, it } from 'vitest'
import { bestDropLabel, groupPairsByAdd, topPairs, type WaiverPairRow } from './waiverPairs'

const pair = (add: string, drop: string, gain: number, rank: number): WaiverPairRow => ({
  league_key: 'sleeper', season: 2026, week: 15,
  add_player_id: add, add_player_name: `Add ${add}`, add_position: 'WR',
  drop_player_id: drop, drop_player_name: `Drop ${drop}`, drop_position: 'RB',
  drop_points_over_replacement: -1, drop_injury_status: null,
  baseline_lineup_points: 100, swapped_lineup_points: 100 + gain, net_lineup_gain: gain,
  drop_rank: rank,
})

describe('groupPairsByAdd', () => {
  // 1. Drops for one free agent stay together, best (lowest rank) first even if the file is not.
  it('groups by free agent and orders by rank', () => {
    const grouped = groupPairsByAdd([pair('a', 'y', 1, 2), pair('b', 'x', 3, 1), pair('a', 'z', 2, 1)])
    expect(grouped.get('a')!.map((p) => p.drop_player_id)).toEqual(['z', 'y'])
    expect(grouped.get('b')!.length).toBe(1)
  })
})

describe('topPairs', () => {
  // 2. Only each free agent's best drop, only if it raises the lineup, biggest gain first.
  it('keeps positive best pairs, biggest first', () => {
    const rows = [
      pair('a', 'x', 1.5, 1), pair('a', 'y', 1.0, 2),
      pair('b', 'x', 3.0, 1), pair('c', 'x', 0, 1), pair('d', 'x', -2, 1),
    ]
    expect(topPairs(rows, 10).map((p) => p.add_player_id)).toEqual(['b', 'a'])
  })

  // 3. The limit applies after sorting.
  it('limits the count', () => {
    const rows = [pair('a', 'x', 1, 1), pair('b', 'x', 2, 1), pair('c', 'x', 3, 1)]
    expect(topPairs(rows, 2).map((p) => p.add_player_id)).toEqual(['c', 'b'])
  })

  // 4. Each pair is an independent what-if, so two adds sharing a drop both appear.
  it('lists each add independently even if they share a drop', () => {
    expect(topPairs([pair('a', 'x', 1, 1), pair('b', 'x', 2, 1)], 5)).toHaveLength(2)
  })
})

describe('bestDropLabel', () => {
  // 5. A gain names the drop and the points, to two decimals.
  it('names the drop and the lineup gain', () => {
    expect(bestDropLabel(pair('a', 'x', 2.5, 1))).toBe('Drop Drop x (RB): lineup +2.50 pts')
  })

  // 6. A tiny gain still shows its real number rather than rounding to nothing.
  it('shows a small gain', () => {
    expect(bestDropLabel(pair('a', 'x', 0.04, 1))).toBe('Drop Drop x (RB): lineup +0.04 pts')
  })

  // 7. No gain: say the lineup does not improve, never a zero or negative "gain".
  it('says no lineup change when nothing improves', () => {
    expect(bestDropLabel(pair('a', 'x', 0, 1))).toBe('No lineup gain')
    expect(bestDropLabel(pair('a', 'x', -1, 1))).toBe('No lineup gain')
  })

  // 8. No pair at all (no weekly points, nothing simulated): unknown.
  it('reads a missing pair as unknown', () => {
    expect(bestDropLabel(undefined)).toBe('—')
  })
})
