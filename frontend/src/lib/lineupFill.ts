/** TypeScript twin of `src/gold/lineup_fill.py`'s `fill_lineup`, line for line, because the SPA is
 * static (#111) and the trade calculator scores whatever trade is typed. Greedy fill, narrowest
 * eligibility first: dedicated slots, then FLEX (RB/WR/TE), then SUPERFLEX (leftover flex pool plus
 * leftover QB). Any other position (K, DST, P) is dedicated only. */

export type Player = readonly [id: string, position: string, points: number]

const FLEX_POSITIONS = ['RB', 'WR', 'TE']

/** Best points first; ties break on id so input order never changes the lineup. */
function ranked(players: Player[]): Player[] {
  return [...players].sort((a, b) => b[2] - a[2] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
}

function seat(pool: Player[], label: string, count: number): Record<string, string | null> {
  const out: Record<string, string | null> = {}
  for (let i = 0; i < count; i++) out[`${label}${i + 1}`] = i < pool.length ? pool[i][0] : null
  return out
}

export function fillLineup(
  players: Player[], slots: Record<string, number>, flex: number, superflex: number,
): { assignment: Record<string, string | null>; total: number } {
  const byPosition: Record<string, Player[]> = {}
  for (const player of players) (byPosition[player[1]] ??= []).push(player)

  let assignment: Record<string, string | null> = {}
  const leftover: Record<string, Player[]> = {}
  for (const [position, count] of Object.entries(slots)) {
    const pool = ranked(byPosition[position] ?? [])
    assignment = { ...assignment, ...seat(pool, position, count) }
    leftover[position] = pool.slice(count)
  }

  const flexPool = ranked(FLEX_POSITIONS.flatMap((pos) => leftover[pos] ?? []))
  assignment = { ...assignment, ...seat(flexPool, 'FLEX', flex) }

  if (superflex) {
    const superflexPool = ranked([...flexPool.slice(flex), ...(leftover['QB'] ?? [])])
    assignment = { ...assignment, ...seat(superflexPool, 'SUPERFLEX', superflex) }
  }

  const pointsById = new Map(players.map(([id, , points]) => [id, points]))
  let total = 0
  for (const id of Object.values(assignment)) if (id) total += pointsById.get(id)!
  return { assignment, total }
}
