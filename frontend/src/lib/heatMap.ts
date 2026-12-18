/** Per-column heat-map tints for the Stats tables: --good / --bad at low opacity.
 *
 * A value is scored by its percentile among the column's non-null values rather than by its
 * distance from the min and max, so one 150-target season does not flatten every other receiver
 * to "average". Ties share an average rank. */

export type Better = 'high' | 'low'
export type Tint = { tone: 'good' | 'bad'; alpha: number }

/** Low enough that the --ink text keeps its contrast on both themes. */
export const MAX_HEAT_ALPHA = 0.3

/** One tint (or null) per input value, in order. `better` null means no direction is meaningful
 * (a team name, a draft pick) and nothing is tinted. */
export function heatTints(values: (number | null)[], better: Better | null): (Tint | null)[] {
  const none = values.map(() => null)
  if (better == null) return none

  const present = values.filter((v): v is number => v != null).sort((a, b) => a - b)
  if (present.length < 2 || present[0] === present[present.length - 1]) return none

  // Average rank of each distinct value, 1-based; ties get the mean of the ranks they span.
  const averageRank = new Map<number, number>()
  for (let start = 0; start < present.length; ) {
    let end = start
    while (end + 1 < present.length && present[end + 1] === present[start]) end++
    averageRank.set(present[start], (start + end) / 2 + 1)
    start = end + 1
  }

  return values.map((value) => {
    if (value == null) return null
    const percentile = ((averageRank.get(value) as number) - 1) / (present.length - 1)
    const strength = Math.abs(percentile - 0.5) * 2
    if (strength === 0) return null
    const high = percentile > 0.5
    const good = better === 'high' ? high : !high
    return { tone: good ? 'good' : 'bad', alpha: strength * MAX_HEAT_ALPHA }
  })
}

/** A color-mix of the theme token, so light and dark themes each tint from their own --good/--bad. */
export function tintBackground(tint: Tint): string {
  return `color-mix(in srgb, var(--${tint.tone}) ${Math.round(tint.alpha * 100)}%, transparent)`
}
