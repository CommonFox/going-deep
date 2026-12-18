/** The Stats page's data shapes, column catalogue, filters and formatting. The column keys are the
 * ones src/export/stats.py emits; stats.test.ts pins every key here against the shared contract
 * (tests/fixtures/stats_export_columns.json) that the Python tests pin the export to. */

import type { Better } from './heatMap'

/** The earliest season with every source loaded (PFR advanced stats start in 2018). */
export const FIRST_STATS_SEASON = 2018

export type StatFormat = 'int' | 'dec1' | 'dec2' | 'dec3' | 'pct' | 'text' | 'height'

export interface StatColumn {
  key: string
  header: string
  format: StatFormat
  /** Which end of the column is good, for the heat map; null for descriptive columns. */
  better: Better | null
  /** Column whose zero (or null) marks a row with no volume in this stat family; such rows are
   * left out of the column's heat-map scale, since their zeros are absence, not performance. */
  volumeKey?: string
}

export type ScoringBasis = 'std' | 'half' | 'ppr'
export const SCORING_LABELS: Record<ScoringBasis, string> = {
  std: 'Standard',
  half: 'Half-PPR',
  ppr: 'PPR',
}

export interface PlayerStatRow {
  player_id: string
  player_name: string
  position: string
  team: string
  season: number
  games: number
  qualifies: boolean
  [stat: string]: string | number | boolean | null
}
export interface TeamStatRow {
  team: string
  season: number
  games: number
  [stat: string]: string | number | null
}

const col = (
  key: string,
  header: string,
  format: StatFormat,
  better: Better | null = 'high',
): StatColumn => ({ key, header, format, better })

const IDENTITY: StatColumn[] = [
  col('player_name', 'Player', 'text', null),
  col('team', 'Team', 'text', null),
]

export const PLAYER_SUBTABS = [
  { id: 'fantasy', label: 'Fantasy' },
  { id: 'usage', label: 'Usage' },
  { id: 'efficiency', label: 'Efficiency' },
  { id: 'receiving', label: 'Receiving' },
  { id: 'rushing', label: 'Rushing' },
  { id: 'passing', label: 'Passing' },
  { id: 'bio', label: 'Bio' },
] as const
export type PlayerSubtab = (typeof PLAYER_SUBTABS)[number]['id']

const PLAYER_COLUMNS_BASE: Record<PlayerSubtab, StatColumn[]> = {
  fantasy: [
    ...IDENTITY,
    col('games', 'G', 'int', null),
    col('fp_std', 'Pts std', 'dec1'),
    col('fp_half', 'Pts half', 'dec1'),
    col('fp_ppr', 'Pts PPR', 'dec1'),
    col('ppg_std', 'PPG std', 'dec1'),
    col('ppg_half', 'PPG half', 'dec1'),
    col('ppg_ppr', 'PPG PPR', 'dec1'),
    col('total_tds', 'TD', 'int'),
  ],
  usage: [
    ...IDENTITY,
    col('games', 'G', 'int', null),
    col('offense_snaps', 'Snaps', 'int'),
    col('snap_share', 'Snap %', 'pct'),
    col('targets', 'Tgt', 'int'),
    col('carries', 'Car', 'int'),
    col('touches', 'Touches', 'int'),
    col('targets_pg', 'Tgt/G', 'dec1'),
    col('carries_pg', 'Car/G', 'dec1'),
    col('touches_pg', 'Touch/G', 'dec1'),
    col('pass_att_pg', 'Att/G', 'dec1'),
    col('target_share', 'Tgt share', 'pct'),
    col('air_yards_share', 'Air yds share', 'pct'),
    col('wopr', 'WOPR', 'dec3'),
  ],
  efficiency: [
    ...IDENTITY,
    col('games', 'G', 'int', null),
    col('passing_epa', 'Pass EPA', 'dec1'),
    col('rushing_epa', 'Rush EPA', 'dec1'),
    col('receiving_epa', 'Rec EPA', 'dec1'),
    col('cpoe', 'CPOE', 'dec1'),
    col('rush_yoe_per_att', 'Rush YOE/att', 'dec2'),
    col('yac_above_exp', 'YAC over exp', 'dec2'),
    col('separation', 'Separation', 'dec2'),
    col('racr', 'RACR', 'dec2'),
    col('pacr', 'PACR', 'dec2'),
    col('yards_per_target', 'Y/Tgt', 'dec1'),
    col('yards_per_carry', 'Y/Car', 'dec1'),
    col('yards_per_att', 'Y/Att', 'dec1'),
  ],
  receiving: [
    ...IDENTITY,
    col('games', 'G', 'int', null),
    col('targets', 'Tgt', 'int'),
    col('receptions', 'Rec', 'int'),
    col('rec_yards', 'Yds', 'int'),
    col('rec_tds', 'TD', 'int'),
    col('catch_pct', 'Catch %', 'pct'),
    col('yards_per_rec', 'Y/Rec', 'dec1'),
    col('yards_per_target', 'Y/Tgt', 'dec1'),
    col('rec_air_yards', 'Air yds', 'int'),
    col('adot', 'aDOT', 'dec1'),
    col('rec_yac', 'YAC', 'int'),
    col('rec_first_downs', '1D', 'int'),
    col('drops', 'Drops', 'int', 'low'),
    col('rec_broken_tackles', 'Brk tkl', 'int'),
  ],
  rushing: [
    ...IDENTITY,
    col('games', 'G', 'int', null),
    col('carries', 'Car', 'int'),
    col('rush_yards', 'Yds', 'int'),
    col('rush_tds', 'TD', 'int'),
    col('yards_per_carry', 'Y/Car', 'dec1'),
    col('carries_pg', 'Car/G', 'dec1'),
    col('rush_first_downs', '1D', 'int'),
    col('rush_fumbles_lost', 'Fum lost', 'int', 'low'),
    col('rush_broken_tackles', 'Brk tkl', 'int'),
    col('rush_yac_per_att', 'YAC/att', 'dec1'),
    col('rushing_epa', 'EPA', 'dec1'),
  ],
  passing: [
    ...IDENTITY,
    col('games', 'G', 'int', null),
    col('completions', 'Cmp', 'int'),
    col('attempts', 'Att', 'int'),
    col('comp_pct', 'Cmp %', 'pct'),
    col('pass_yards', 'Yds', 'int'),
    col('pass_tds', 'TD', 'int'),
    col('ints', 'INT', 'int', 'low'),
    col('int_pct', 'INT %', 'pct', 'low'),
    col('sacks', 'Sacks', 'int', 'low'),
    col('yards_per_att', 'Y/Att', 'dec1'),
    col('pass_air_yards', 'Air yds', 'int'),
    col('pass_first_downs', '1D', 'int'),
    col('pressure_pct', 'Pressure %', 'dec1', 'low'),
    col('bad_throw_pct', 'Bad throw %', 'dec1', 'low'),
    col('time_to_throw', 'Time to throw', 'dec2', null),
  ],
  bio: [
    ...IDENTITY,
    col('position', 'Pos', 'text', null),
    col('age', 'Age', 'dec1', null),
    col('height', 'Height', 'height', null),
    col('weight', 'Weight', 'int', null),
    col('college', 'College', 'text', null),
    col('draft_year', 'Draft yr', 'int', null),
    col('draft_round', 'Rd', 'int', null),
    col('draft_pick', 'Pick', 'int', null),
    col('experience', 'Yrs exp', 'int', null),
  ],
}

const withVolume = (columns: StatColumn[], volumeKey: string): StatColumn[] =>
  columns.map((c) => (c.better ? { ...c, volumeKey } : c))

export const PLAYER_COLUMNS: Record<PlayerSubtab, StatColumn[]> = {
  ...PLAYER_COLUMNS_BASE,
  receiving: withVolume(PLAYER_COLUMNS_BASE.receiving, 'targets'),
  rushing: withVolume(PLAYER_COLUMNS_BASE.rushing, 'carries'),
  passing: withVolume(PLAYER_COLUMNS_BASE.passing, 'attempts'),
}

/** The values a column's heat map scores, one per row: null where the row had no volume. */
export function heatValues(rows: Record<string, unknown>[], column: StatColumn): (number | null)[] {
  return rows.map((row) => {
    const value = row[column.key]
    if (typeof value !== 'number') return null
    if (column.volumeKey && !row[column.volumeKey]) return null
    return value
  })
}

/** What each player sub-tab sorts by on arrival: its headline volume or rate column. */
export const PLAYER_DEFAULT_SORT: Record<PlayerSubtab, string> = {
  fantasy: 'fp_ppr',
  usage: 'touches',
  efficiency: 'receiving_epa',
  receiving: 'rec_yards',
  rushing: 'rush_yards',
  passing: 'pass_yards',
  bio: 'age',
}

const TEAM_IDENTITY: StatColumn[] = [col('team', 'Team', 'text', null), col('games', 'G', 'int', null)]

export const TEAM_OFFENSE_COLUMNS: StatColumn[] = [
  ...TEAM_IDENTITY,
  col('pass_yards_pg', 'Pass yds/G', 'dec1'),
  col('rush_yards_pg', 'Rush yds/G', 'dec1'),
  col('pass_tds', 'Pass TD', 'int'),
  col('rush_tds', 'Rush TD', 'int'),
  col('pass_rate', 'Pass rate', 'pct', null),
  col('yards_per_att', 'Y/Att', 'dec1'),
  col('yards_per_carry', 'Y/Car', 'dec1'),
  col('pass_epa', 'Pass EPA', 'dec1'),
  col('rush_epa', 'Rush EPA', 'dec1'),
  col('ints', 'INT', 'int', 'low'),
  col('sacks', 'Sacks taken', 'int', 'low'),
  col('ol_grade', 'OL grade', 'dec1'),
  col('pass_block_grade', 'Pass block', 'dec1'),
  col('run_block_grade', 'Run block', 'dec1'),
  col('pressure_rate_allowed', 'Pressure allowed', 'pct', 'low'),
  col('wr_grade', 'WR grade', 'dec1'),
  col('te_grade', 'TE grade', 'dec1'),
  col('rb_grade', 'RB grade', 'dec1'),
]

/** Fewer fantasy points allowed is better for a defense, so points-allowed columns are 'low'. */
export function teamDefenseColumns(basis: ScoringBasis): StatColumn[] {
  return [
    ...TEAM_IDENTITY,
    col(`qb_ppg_${basis}`, 'QB pts/G', 'dec1', 'low'),
    col(`rb_ppg_${basis}`, 'RB pts/G', 'dec1', 'low'),
    col(`wr_ppg_${basis}`, 'WR pts/G', 'dec1', 'low'),
    col(`te_ppg_${basis}`, 'TE pts/G', 'dec1', 'low'),
    col('pass_yards_allowed_pg', 'Pass yds/G', 'dec1', 'low'),
    col('rush_yards_allowed_pg', 'Rush yds/G', 'dec1', 'low'),
    col('pass_tds_allowed', 'Pass TD', 'int', 'low'),
    col('rush_tds_allowed', 'Rush TD', 'int', 'low'),
    col('sacks', 'Sacks', 'dec1'),
    col('qb_hits', 'QB hits', 'int'),
    col('takeaway_ints', 'INT', 'int'),
    col('forced_fumbles', 'FF', 'int'),
    col('passes_defended', 'PD', 'int'),
    col('tackles_for_loss', 'TFL', 'int'),
    col('defensive_tds', 'Def TD', 'int'),
  ]
}

export const POSITION_FILTERS = ['ALL', 'QB', 'RB', 'WR', 'TE'] as const

export interface PlayerFilters {
  position: string
  team: string
  name: string
  qualifyingOnly: boolean
}

export function filterPlayerRows<T extends PlayerStatRow>(rows: T[], filters: PlayerFilters): T[] {
  const needle = filters.name.trim().toLowerCase()
  return rows.filter(
    (row) =>
      (filters.position === 'ALL' || row.position === filters.position) &&
      (filters.team === 'ALL' || row.team === filters.team) &&
      (needle === '' || row.player_name.toLowerCase().includes(needle)) &&
      (!filters.qualifyingOnly || row.qualifies),
  )
}

export function formatStat(value: string | number | boolean | null | undefined, format: StatFormat): string {
  if (value == null || value === '') return '—'
  if (format === 'text') return String(value)
  const n = Number(value)
  switch (format) {
    case 'int':
      return String(Math.round(n))
    case 'dec1':
      return n.toFixed(1)
    case 'dec2':
      return n.toFixed(2)
    case 'dec3':
      return n.toFixed(3)
    case 'pct':
      return `${(n * 100).toFixed(1)}%`
    case 'height':
      return `${Math.floor(n / 12)}'${Math.round(n % 12)}"`
  }
}

/** Seasons the Stats page offers: 2018 on, newest first. */
export function statsSeasons(available: number[]): number[] {
  return available.filter((season) => season >= FIRST_STATS_SEASON).sort((a, b) => b - a)
}
