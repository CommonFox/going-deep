/** Heat-map tints for the Stats tables (--good/--bad at low opacity).
 *
 * 1. Each value is scored by its percentile among the column's non-null values, so one outlier
 *    cannot wash the rest out: in [1,2,3,4,100] the 4 tints at half strength and 100 at full.
 * 2. Higher-is-better: the lowest value is the strongest `bad`, the highest the strongest `good`,
 *    the median untinted. Lower-is-better (interceptions, drops) flips both.
 * 3. Alpha never exceeds MAX_HEAT_ALPHA, and the extremes reach it exactly.
 * 4. Null values carry no tint and do not count toward the percentiles.
 * 5. Ties share a percentile (average rank), so equal values tint equally.
 * 6. A column whose values are all equal, or has fewer than two values, tints nothing.
 * 7. `tintBackground` is a color-mix of the design token at that percentage of transparency, never
 *    a literal color, so light and dark themes both work.
 */

import { describe, expect, it } from 'vitest'
import { MAX_HEAT_ALPHA, heatTints, tintBackground } from './heatMap'

describe('heatTints', () => {
  it('tints the lowest bad and the highest good, strongest at the ends', () => {
    const tints = heatTints([10, 20, 30], 'high')
    expect(tints[0]).toEqual({ tone: 'bad', alpha: MAX_HEAT_ALPHA })
    expect(tints[1]).toBeNull()
    expect(tints[2]).toEqual({ tone: 'good', alpha: MAX_HEAT_ALPHA })
  })

  it('flips tones when lower is better', () => {
    const tints = heatTints([10, 20, 30], 'low')
    expect(tints[0]?.tone).toBe('good')
    expect(tints[2]?.tone).toBe('bad')
  })

  it('scores by percentile so an outlier does not flatten the others', () => {
    const tints = heatTints([1, 2, 3, 4, 100], 'high')
    expect(tints[3]?.alpha).toBeCloseTo(MAX_HEAT_ALPHA * 0.5)
    expect(tints[4]).toEqual({ tone: 'good', alpha: MAX_HEAT_ALPHA })
  })

  it('never exceeds the maximum alpha', () => {
    const tints = heatTints([5, 1, 9, 3, 7, 2, 8], 'high')
    for (const tint of tints) expect(tint?.alpha ?? 0).toBeLessThanOrEqual(MAX_HEAT_ALPHA)
  })

  it('leaves null values untinted and ignores them in the percentiles', () => {
    const tints = heatTints([null, 10, 30, null], 'high')
    expect(tints[0]).toBeNull()
    expect(tints[3]).toBeNull()
    expect(tints[1]).toEqual({ tone: 'bad', alpha: MAX_HEAT_ALPHA })
    expect(tints[2]).toEqual({ tone: 'good', alpha: MAX_HEAT_ALPHA })
  })

  it('gives tied values the same tint', () => {
    const tints = heatTints([1, 1, 5], 'high')
    expect(tints[0]).toEqual(tints[1])
    expect(tints[0]?.tone).toBe('bad')
  })

  it('tints nothing when all values are equal or there is only one', () => {
    expect(heatTints([4, 4, 4], 'high')).toEqual([null, null, null])
    expect(heatTints([4], 'high')).toEqual([null])
    expect(heatTints([null, null], 'high')).toEqual([null, null])
  })

  it('does not tint a column with no direction', () => {
    expect(heatTints([1, 2, 3], null)).toEqual([null, null, null])
  })
})

describe('tintBackground', () => {
  it('mixes the design token with transparency', () => {
    expect(tintBackground({ tone: 'good', alpha: 0.3 })).toBe(
      'color-mix(in srgb, var(--good) 30%, transparent)',
    )
    expect(tintBackground({ tone: 'bad', alpha: 0.15 })).toBe(
      'color-mix(in srgb, var(--bad) 15%, transparent)',
    )
  })
})
