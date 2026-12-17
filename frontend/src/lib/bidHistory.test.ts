/** Wording for the Sleeper league's past FAAB bids (faab-history, waiver epic #110): facts only,
 * never a suggested amount. Fixtures are hand-built rows shaped like the `waiver_bid_history`
 * export; expected strings are worked out by hand. */
import { describe, expect, it } from 'vitest'
import { bidHistoryLabel, bidHistorySection } from './bidHistory'
import type { WaiverBidHistoryRow } from './fixtures'

const base: WaiverBidHistoryRow = {
  league_key: 'sleeper', season: 2026, week: 2, player_id: '00-1', player_name: 'A', position: 'RB',
  band_low: 75, band_high: 125, won_count: 3, bid_median: 10, bid_min: 4, bid_max: 20, failed_count: 2,
}

describe('bidHistoryLabel', () => {
  // 1. Median first, then the range, then failed claims.
  it('shows median, range and failed count', () => {
    expect(bidHistoryLabel(base)).toBe('$10 median ($4–$20, 3 won) · 2 failed')
  })

  // 2. A half-dollar median is not rounded away: bids 5 and 10 -> $7.50.
  it('keeps a fractional median', () => {
    expect(bidHistoryLabel({ ...base, bid_median: 7.5 })).toContain('$7.50 median')
  })

  // 3. No winning claim in the band: say so, never $0; the failed count is still shown.
  it('says no comparable wins instead of a zero bid', () => {
    const label = bidHistoryLabel({ ...base, won_count: 0, bid_median: null, bid_min: null, bid_max: null })
    expect(label).toBe('No comparable wins · 2 failed')
    expect(label).not.toContain('$0')
  })

  // 4. No history row at all (no ROS number): unknown, not "no wins".
  it('reads a missing row or null counts as unknown', () => {
    expect(bidHistoryLabel(undefined)).toBe('—')
    expect(bidHistoryLabel({ ...base, won_count: null, failed_count: null, bid_median: null })).toBe('—')
  })

  // 5. A real $0 winning bid is displayed as $0.
  it('shows a $0 winning bid', () => {
    expect(bidHistoryLabel({ ...base, bid_median: 0, bid_min: 0, bid_max: 0, won_count: 1 }))
      .toBe('$0 median ($0–$0, 1 won) · 2 failed')
  })

  // 6. Nothing in any label reads as a recommendation.
  it('never reads as advice', () => {
    for (const row of [base, { ...base, won_count: 0, bid_median: null }]) {
      expect(bidHistoryLabel(row)).not.toMatch(/suggest|recommend|should|target/i)
    }
  })
})

describe('bidHistorySection', () => {
  // 7. Detail section names the comparison band so the figures can be checked.
  it('lists band, wins, range and failed claims', () => {
    const section = bidHistorySection(base)
    expect(section.title).toBe('League FAAB history')
    expect(Object.fromEntries(section.fields.map((f) => [f.label, f.value]))).toEqual({
      'Comparable rest-of-season band': '75.00–125.00 pts',
      'Winning bids': '3',
      'Median winning bid': '$10',
      'Lowest–highest winning bid': '$4–$20',
      'Failed bids': '2',
    })
  })

  // 8. No row: every field unknown, section still renders.
  it('renders unknown fields without a row', () => {
    const section = bidHistorySection(undefined)
    expect(section.fields.every((f) => f.tone === 'unknown')).toBe(true)
  })
})
