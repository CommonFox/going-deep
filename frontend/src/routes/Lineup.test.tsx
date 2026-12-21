/** Intent: the captain's per-page kicker rank choice — Lineup keeps the in-house model's rank while
 * Weekly Rankings keeps the vendor order — must reach both the Lineup table and the open detail
 * panel. This renders the real loaded page (`LineupReady`) on a kicker whose model and vendor
 * ranks are reversed. */
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { weeklyPlayerContextFixture, type OptimalLineupRow, type WeeklyPlayerContextRow } from '../lib/fixtures'
import { LineupReady } from './Lineup'

const KICKER_CONTEXT: WeeklyPlayerContextRow = {
  ...weeklyPlayerContextFixture[1],
  player_id: '00-K', player_name: 'Reversed Kicker', position: 'K',
  weekly_position_rank: 2, weekly_position_tier: 1, lineup_position_rank: 1, lineup_position_tier: 1,
}

const STARTER: OptimalLineupRow = {
  league_key: 'sleeper', season: 2026, week: 15, slot: 'K1',
  player_id: '00-K', player_name: 'Reversed Kicker', projected_points: 8,
  is_close_call: false, bench_player_id: null, bench_player_name: null, bench_projected_points: null,
}

describe('Lineup page rank', () => {
  it('shows the model rank in the table and in the open panel, not the vendor rank', () => {
    const html = renderToStaticMarkup(
      <LineupReady lineup={[STARTER]} bench={[]} contextRows={[KICKER_CONTEXT]} season={2026} week={15} />,
    )
    // One in the table's Rank / tier cell, one in the default-open panel's Position rank field.
    expect(html.match(/K1 · tier 1/g)).toHaveLength(2)
    expect(html).not.toContain('K2 · tier 1')
  })
})
