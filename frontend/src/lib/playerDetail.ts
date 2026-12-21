/** `weekly_player_context` (src/gold/weekly_player_context.py), shaped into the four
 * `DetailSection`s #161 asks for — Projections, Matchup & environment, Role trend, Outcome rates —
 * for the `DetailPanel` on the Lineup page's starter and bench rows and, through
 * `buildCompareSections`, the Weekly Rankings compare rail.
 *
 * Every field is built through one of the formatters below rather than inline, so the `== null`
 * check (never truthiness — a real `0` share or a `false` `is_starter` is data, not a miss) and the
 * unknown-tone convention only have to be right once. `row` itself is optional: a player with no
 * `weekly_player_context` row at all — not exported yet, or missing from a join upstream — renders
 * every field unknown rather than the panel erroring or going blank, exactly like a row with some
 * columns null.
 *
 * Field selection follows #161's own Solution section: source figures for Projections, the
 * game- and dvp-prefixed pair CONTEXT.md's **Defense vs. position** entry calls "figures" for
 * Matchup & environment, the CONTEXT.md **Role** entry's own metric list (snap/target/air-yards/
 * WOPR/carries share, each with a delta, plus depth rank and starter) for Role trend, and outcome
 * quantiles/rates for the last section.
 *
 * #162's close-call explanation layers on top rather than growing a second shape: `buildDetailSections`
 * takes an optional `opponent` row, and `toned()` re-tags the exact field set #162's own Solution
 * section named —
 * `game_implied_team_total`, `dvp_vs_league_avg_zscore`, every `role_` share/delta (not
 * `role_depth_rank_delta` — the ticket names the rank itself only) and `role_depth_rank` (inverted:
 * lower is better) — `tone: 'good'` for whichever side's raw value favors it, leaving the other
 * neutral rather than `'bad'`. `outcome_ceiling_rate`/`outcome_floor_rate` are deliberately left out
 * of that set: informational, never a verdict. `starterPairing`/`benchPairing` decide, from
 * `optimal_lineup`'s own `is_close_call`/`bench_player_id`, which two panels pair up and default
 * open together; a non-close-call row gets `opponentPlayerId: null`, so `buildDetailSections` falls
 * back to its #161 single-row shape untouched. */

import type { DetailField, DetailSection } from '../components/DetailPanel/DetailPanel'
import type { OptimalLineupRow, WeeklyPlayerContextRow } from './fixtures'

const UNKNOWN = '—'

function points(value: number | null | undefined, label: string): DetailField {
  return value == null ? { label, value: UNKNOWN, tone: 'unknown' } : { label, value: `${value.toFixed(2)} pts` }
}

function percent(value: number | null | undefined, label: string): DetailField {
  return value == null
    ? { label, value: UNKNOWN, tone: 'unknown' }
    : { label, value: `${Math.round(value * 100)}%` }
}

// A share expressed in percentage points, not percent-of-value — the input is already the
// difference of two shares, so "+3.2pp" reads correctly where "+3.2%" would misstate it as a
// relative change.
function deltaPercentagePoints(value: number | null | undefined, label: string): DetailField {
  if (value == null) return { label, value: UNKNOWN, tone: 'unknown' }
  const formatted = (value * 100).toFixed(1)
  return { label, value: value >= 0 ? `+${formatted}pp` : `${formatted}pp` }
}

function decimal(value: number | null | undefined, label: string): DetailField {
  return value == null ? { label, value: UNKNOWN, tone: 'unknown' } : { label, value: value.toFixed(2) }
}

function rank(value: number | null | undefined, label: string): DetailField {
  return value == null ? { label, value: UNKNOWN, tone: 'unknown' } : { label, value: `#${value}` }
}

function text(value: string | null | undefined, label: string): DetailField {
  return value == null ? { label, value: UNKNOWN, tone: 'unknown' } : { label, value }
}

function bool(value: boolean | null | undefined, label: string): DetailField {
  return value == null ? { label, value: UNKNOWN, tone: 'unknown' } : { label, value: value ? 'Yes' : 'No' }
}

// `game_environment.py`'s five fixed buckets for `gamescript_lean`. A value outside this set (there
// isn't one today, but the CASE that produces it lives in a different module) passes through as-is
// rather than disappearing, so a future bucket shows up as its own raw name instead of going blank.
export const GAMESCRIPT_LABELS: Record<string, string> = {
  big_favorite: 'Big favorite',
  favorite: 'Favorite',
  pick_em: "Pick 'em",
  underdog: 'Underdog',
  big_underdog: 'Big underdog',
}

function gamescriptLean(value: string | null | undefined): DetailField {
  const label = 'Gamescript lean'
  if (value == null) return { label, value: UNKNOWN, tone: 'unknown' }
  return { label, value: GAMESCRIPT_LABELS[value] ?? value }
}

// #163: the Weekly Rankings table and the detail panel read `weekly_position_rank`/`_tier` through
// this one formatter, so they cannot disagree on one player/week. The Lineup page reads the model's
// rank instead: its route rewrites each row with `withLineupRank` (below) before both its tables
// and its panels see it. `weekly_position_rank` is nulled by weekly_player_context.py itself for a
// player with no projection that week — "last place, arbitrarily" isn't a fact worth reporting, so
// that reads as unknown rather than "rank 0".
export function weeklyRankTier(row: WeeklyPlayerContextRow | undefined): string {
  if (row?.weekly_position_rank == null || row?.weekly_position_tier == null) return UNKNOWN
  return `${row.position}${row.weekly_position_rank} · tier ${row.weekly_position_tier}`
}

// The Lineup page ranks a kicker on the in-house model, which Weekly Rankings does not use, so it
// reads its own pair of columns (weekly_player_context.py: `lineup_position_*`). An export built
// before those columns existed lacks them (undefined) and keeps the old rank; an explicit null is a
// kicker the model skipped and stays unknown.
export function lineupRankOf(row: WeeklyPlayerContextRow | undefined): { rank: number | null; tier: number | null } {
  if (row?.lineup_position_rank === undefined) {
    return { rank: row?.weekly_position_rank ?? null, tier: row?.weekly_position_tier ?? null }
  }
  return { rank: row.lineup_position_rank, tier: row.lineup_position_tier ?? null }
}

/** `row` with the Lineup rank in the rank fields, so the Lineup tables and every open detail panel
 * read one rank. */
export function withLineupRank(row: WeeklyPlayerContextRow): WeeklyPlayerContextRow {
  const { rank, tier } = lineupRankOf(row)
  return { ...row, weekly_position_rank: rank, weekly_position_tier: tier }
}

export function lineupRankTier(row: WeeklyPlayerContextRow | undefined): string {
  const { rank, tier } = lineupRankOf(row)
  if (row == null || rank == null || tier == null) return UNKNOWN
  return `${row.position}${rank} · tier ${tier}`
}

function rankTierField(row: WeeklyPlayerContextRow | undefined): DetailField {
  const label = 'Position rank / tier'
  if (row?.weekly_position_rank == null || row?.weekly_position_tier == null) {
    return { label, value: UNKNOWN, tone: 'unknown' }
  }
  return { label, value: weeklyRankTier(row) }
}

// Whether a higher or a lower raw value is the one that favors a player — `role_depth_rank` is the
// one field in #162's list where rank 1 (lowest number) is best, inverted from every share/z-score
// around it.
type ToneDirection = 'higher' | 'lower'

function compareTone(
  value: number | null | undefined,
  opponentValue: number | null | undefined,
  direction: ToneDirection,
): DetailField['tone'] | undefined {
  if (value == null || opponentValue == null || value === opponentValue) return undefined
  const favors = direction === 'higher' ? value > opponentValue : value < opponentValue
  return favors ? 'good' : undefined
}

// Re-tags an already-formatted field against a counterpart's raw value, without disturbing the
// `'unknown'` tone a null value already earned — a close call doesn't make a missing figure less
// missing, and only the favored side ever moves off neutral (#162: never `'bad'`).
function toned(
  field: DetailField,
  value: number | null | undefined,
  opponentValue: number | null | undefined,
  direction: ToneDirection,
): DetailField {
  if (field.tone === 'unknown') return field
  const tone = compareTone(value, opponentValue, direction)
  return tone ? { ...field, tone } : field
}

export function buildDetailSections(
  row: WeeklyPlayerContextRow | undefined,
  opponent?: WeeklyPlayerContextRow,
): DetailSection[] {
  return [
    {
      title: 'Projections',
      fields: [
        points(row?.sleeper_points, 'Sleeper'),
        points(row?.espn_points, 'ESPN'),
        // FantasyPros contributes a positional rank, not a points total, and the export already
        // carries it position-prefixed ("WR12", FantasyPros' own pos_rank), so it shows as given.
        text(row?.fantasypros_pos_rank, 'FantasyPros'),
        points(row?.points_gap, 'Source gap'),
      ],
    },
    {
      title: 'Matchup & environment',
      fields: [
        text(row?.game_opponent, 'Opponent'),
        rankTierField(row),
        toned(
          points(row?.game_implied_team_total, 'Implied team total'),
          row?.game_implied_team_total,
          opponent?.game_implied_team_total,
          'higher',
        ),
        gamescriptLean(row?.game_gamescript_lean),
        row?.game_temp == null ? { label: 'Temperature', value: UNKNOWN, tone: 'unknown' }
          : { label: 'Temperature', value: `${row.game_temp}°F` },
        row?.game_wind == null ? { label: 'Wind', value: UNKNOWN, tone: 'unknown' }
          : { label: 'Wind', value: `${row.game_wind} mph` },
        toned(
          decimal(row?.dvp_vs_league_avg_zscore, 'Defense vs. position (z-score)'),
          row?.dvp_vs_league_avg_zscore,
          opponent?.dvp_vs_league_avg_zscore,
          'higher',
        ),
        rank(row?.dvp_rank, 'Defense rank'),
      ],
    },
    {
      title: 'Role trend (last game)',
      fields: [
        toned(percent(row?.role_snap_share, 'Snap share'), row?.role_snap_share, opponent?.role_snap_share, 'higher'),
        toned(
          deltaPercentagePoints(row?.role_snap_share_delta, 'Snap share Δ'),
          row?.role_snap_share_delta,
          opponent?.role_snap_share_delta,
          'higher',
        ),
        toned(
          percent(row?.role_target_share, 'Target share'),
          row?.role_target_share,
          opponent?.role_target_share,
          'higher',
        ),
        toned(
          deltaPercentagePoints(row?.role_target_share_delta, 'Target share Δ'),
          row?.role_target_share_delta,
          opponent?.role_target_share_delta,
          'higher',
        ),
        toned(
          percent(row?.role_air_yards_share, 'Air yards share'),
          row?.role_air_yards_share,
          opponent?.role_air_yards_share,
          'higher',
        ),
        toned(
          deltaPercentagePoints(row?.role_air_yards_share_delta, 'Air yards share Δ'),
          row?.role_air_yards_share_delta,
          opponent?.role_air_yards_share_delta,
          'higher',
        ),
        toned(decimal(row?.role_wopr, 'WOPR'), row?.role_wopr, opponent?.role_wopr, 'higher'),
        toned(
          decimal(row?.role_wopr_delta, 'WOPR Δ'),
          row?.role_wopr_delta,
          opponent?.role_wopr_delta,
          'higher',
        ),
        toned(
          percent(row?.role_carries_share, 'Carries share'),
          row?.role_carries_share,
          opponent?.role_carries_share,
          'higher',
        ),
        toned(
          deltaPercentagePoints(row?.role_carries_share_delta, 'Carries share Δ'),
          row?.role_carries_share_delta,
          opponent?.role_carries_share_delta,
          'higher',
        ),
        toned(
          rank(row?.role_depth_rank, 'Depth chart rank'),
          row?.role_depth_rank,
          opponent?.role_depth_rank,
          'lower',
        ),
        bool(row?.role_is_starter, 'Starter'),
      ],
    },
    {
      title: 'Outcome rates',
      fields: [
        points(row?.outcome_median, 'Median'),
        points(row?.outcome_floor, 'Floor'),
        points(row?.outcome_ceiling, 'Ceiling'),
        percent(row?.outcome_ceiling_rate, 'Ceiling rate'),
        percent(row?.outcome_floor_rate, 'Floor rate'),
      ],
    },
  ]
}

export interface ClosePairing {
  defaultOpen: boolean
  opponentPlayerId: string | null
}

/** A starting slot's row: whether its panel should default open and, if so, which player's
 * `weekly_player_context` row `buildDetailSections` should compare it against. Only a close call
 * pairs two panels — every other row opens exactly as #161 left it. */
export function starterPairing(row: OptimalLineupRow): ClosePairing {
  if (!row.is_close_call) return { defaultOpen: false, opponentPlayerId: null }
  return { defaultOpen: true, opponentPlayerId: row.bench_player_id }
}

/** The bench-side mirror of `starterPairing`: a bench player's panel opens and tones against
 * whichever close-call starter named them as its `bench_player_id`, if any starter did. One bench
 * player can be the flagged alternative for more than one slot at once (seen live: a single tight
 * end sitting behind both the FLEX and TE close calls in the same lineup) — `DetailField` only
 * carries one tone per field, so this pairs with the first such starter in `starters`' own order
 * rather than inventing a way to blend multiple comparisons into one panel. */
export function benchPairing(benchPlayerId: string, starters: OptimalLineupRow[]): ClosePairing {
  const starter = starters.find((s) => s.is_close_call && s.bench_player_id === benchPlayerId)
  return starter ? { defaultOpen: true, opponentPlayerId: starter.player_id } : { defaultOpen: false, opponentPlayerId: null }
}

/** Which starter's row the Lineup page's single detail slot (#186) shows before any row has been
 * clicked, replacing the old "every row gets its own collapsed-or-open panel" default. A close
 * call already earned the drafter's attention before there was a click to make — #162's panels
 * opened by default — so it wins over array order; otherwise the first row with a real
 * `player_id` keeps the slot from starting empty next to a table that has real rows in it. */
export function defaultSelectedStarterId(starters: OptimalLineupRow[]): string | null {
  const closeCall = starters.find((row) => row.is_close_call && row.player_id)
  if (closeCall) return closeCall.player_id
  return starters.find((row) => row.player_id)?.player_id ?? null
}

/** The bench-side mirror of `defaultSelectedStarterId`: prefers whichever bench player a close-call
 * starter named, provided that player actually made it into `bench` — the bench table's own
 * filtering (e.g. dropping players with no projection this week) can leave a close call's named
 * alternative out entirely, in which case this falls back the same way the starter side does, to
 * the first bench row with a real `player_id`. */
export function defaultSelectedBenchId(
  bench: { player_id: string | null }[],
  starters: OptimalLineupRow[],
): string | null {
  const benchIds = new Set(bench.map((row) => row.player_id))
  const closeCall = starters.find(
    (row) => row.is_close_call && row.bench_player_id && benchIds.has(row.bench_player_id),
  )
  if (closeCall) return closeCall.bench_player_id
  return bench.find((row) => row.player_id)?.player_id ?? null
}

// The fields `buildDetailSections` tones, and which direction favors a player. This is a hand
// copy of its `toned()` calls: a field toned there must be added here too, or the compare rail
// silently never tags it.
const COMPARE_FIELDS: [keyof WeeklyPlayerContextRow, ToneDirection][] = [
  ['game_implied_team_total', 'higher'],
  ['dvp_vs_league_avg_zscore', 'higher'],
  ['role_snap_share', 'higher'],
  ['role_snap_share_delta', 'higher'],
  ['role_target_share', 'higher'],
  ['role_target_share_delta', 'higher'],
  ['role_air_yards_share', 'higher'],
  ['role_air_yards_share_delta', 'higher'],
  ['role_wopr', 'higher'],
  ['role_wopr_delta', 'higher'],
  ['role_carries_share', 'higher'],
  ['role_carries_share_delta', 'higher'],
  ['role_depth_rank', 'lower'],
]

/** One panel's sections for a player in a compare rail of up to four: `buildDetailSections`
 * takes a single opponent, so the others are collapsed into one synthetic row holding, per toned
 * field, the best value any of them has. A player is then tagged good only when strictly ahead of
 * every other checked player — a tie for best tags nobody, and a field every other player is
 * missing is left untagged, since there is nothing to beat. */
export function buildCompareSections(
  row: WeeklyPlayerContextRow,
  checked: WeeklyPlayerContextRow[],
): DetailSection[] {
  const others = checked.filter((other) => other.player_id !== row.player_id)
  if (others.length === 0) return retitled(buildDetailSections(row))

  const bestOfOthers: Record<string, number | null> = {}
  for (const [key, direction] of COMPARE_FIELDS) {
    const values = others
      .map((other) => other[key])
      .filter((value): value is number => typeof value === 'number')
    bestOfOthers[key] =
      values.length === 0 ? null : direction === 'higher' ? Math.max(...values) : Math.min(...values)
  }
  return retitled(buildDetailSections(row, { ...row, ...bestOfOthers }))
}

// 'Matchup' is reserved vocabulary (CONTEXT.md): the compare rail calls that section 'Game'.
// Lineup's own panel keeps the older title.
function retitled(sections: DetailSection[]): DetailSection[] {
  return sections.map((section) =>
    section.title === 'Matchup & environment' ? { ...section, title: 'Game' } : section,
  )
}
