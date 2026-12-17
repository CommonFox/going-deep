/** Wording for what the Sleeper league has paid in FAAB on comparable claims (faab-history, under
 * the waiver epic #110). Facts only — the median and range of winning bids and how many bids failed
 * — never a suggested amount; that line was drawn by the epic and these strings keep it. */

import type { DetailSection } from '../components/DetailPanel/DetailPanel'
import type { WaiverBidHistoryRow } from './fixtures'

const UNKNOWN = '—'

// Whole dollars read as "$10", a fractional median (even count of winning bids) as "$7.50".
function dollars(value: number): string {
  return Number.isInteger(value) ? `$${value}` : `$${value.toFixed(2)}`
}

// A null count means the free agent has no ROS number, so no band to compare in — unknown, which is
// not the same statement as "0 comparable claims".
function hasHistory(row: WaiverBidHistoryRow | undefined): row is WaiverBidHistoryRow {
  return row != null && row.won_count != null && row.failed_count != null
}

export function bidHistoryKey(playerId: string | null, name: string, position: string): string {
  return playerId ?? `${name}|${position}`
}

export function bidHistoryLabel(row: WaiverBidHistoryRow | undefined): string {
  if (!hasHistory(row)) return UNKNOWN
  const failed = `${row.failed_count} failed`
  if (row.won_count === 0 || row.bid_median == null || row.bid_min == null || row.bid_max == null) {
    return `No comparable wins · ${failed}`
  }
  const range = `${dollars(row.bid_min)}–${dollars(row.bid_max)}`
  return `${dollars(row.bid_median)} median (${range}, ${row.won_count} won) · ${failed}`
}

export function bidHistorySection(row: WaiverBidHistoryRow | undefined): DetailSection {
  const title = 'League FAAB history'
  const unknown = (label: string) => ({ label, value: UNKNOWN, tone: 'unknown' as const })
  if (!hasHistory(row)) {
    return {
      title,
      fields: [
        unknown('Comparable rest-of-season band'),
        unknown('Winning bids'),
        unknown('Median winning bid'),
        unknown('Lowest–highest winning bid'),
        unknown('Failed bids'),
      ],
    }
  }
  const priced =
    row.won_count! > 0 && row.bid_median != null && row.bid_min != null && row.bid_max != null
  return {
    title,
    fields: [
      row.band_low != null && row.band_high != null
        ? {
            label: 'Comparable rest-of-season band',
            value: `${row.band_low.toFixed(2)}–${row.band_high.toFixed(2)} pts`,
          }
        : unknown('Comparable rest-of-season band'),
      { label: 'Winning bids', value: String(row.won_count) },
      priced
        ? { label: 'Median winning bid', value: dollars(row.bid_median!) }
        : unknown('Median winning bid'),
      priced
        ? {
            label: 'Lowest–highest winning bid',
            value: `${dollars(row.bid_min!)}–${dollars(row.bid_max!)}`,
          }
        : unknown('Lowest–highest winning bid'),
      { label: 'Failed bids', value: String(row.failed_count) },
    ],
  }
}
