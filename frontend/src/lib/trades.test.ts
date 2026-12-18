/** Cases for the Trades page's pure logic (`trades.ts`), agreed before the code was written.
 * Intent sources: the captain's brief for the page (URL carries the trade, deadline line, rank
 * chips, signed numbers, drop and free-agent rules) and roadmap #136 (no win/lose label).
 * The scoring itself is owned by `tradeEval.test.ts` against `tests/fixtures/trade_eval_cases.json`;
 * the cases here only pin that the page hands `evaluateTrade` the right input. */

import { describe, expect, it } from 'vitest'
import { evaluateTrade } from './tradeEval'
import {
  afterRoster, barFraction, unprojectedNote, buildTradeInput, canAddFreeAgent, deadlineLine, dropChoices, lineupRows,
  parseTrade, playerLine, rankTint, roleTrendText, signed, slotsFromLineup, strengthChips, teamsOf,
  tradeSearch, weeklyChanges,
  type LeagueRosterRow, type TradeInputsFile, type TradePlayerRow,
} from './trades'

// A two-team league: lineup QB, RB, WR, one FLEX; each team has a K on its active roster, so the
// skill limit is the league's 5 active spots minus that kicker.
function player(id: string, position: string, team_id: number | null, points: (number | null)[], extra: Partial<TradePlayerRow> = {}): TradePlayerRow {
  return { player_id: id, platform_player_id: `p-${id}`, player_name: id.toUpperCase(), position, team_id, status: 'active', points, ...extra }
}

const file: TradeInputsFile = {
  league_key: 'sleeper', season: 2026, week: 14, weeks: [14, 15],
  limits: { active_slots: 5, reserve_slots: 1, trade_deadline_week: 11, trade_deadline_date: null },
  players: [
    player('a_qb', 'QB', 1, [20, 20]),
    player('a_rb1', 'RB', 1, [15, 15]),
    player('a_rb2', 'RB', 1, [10, 10]),
    player('a_wr1', 'WR', 1, [12, 12]),
    player('a_ir', 'RB', 1, [30, 30], { status: 'reserve' }),
    player('b_qb', 'QB', 2, [18, 18]),
    player('b_rb', 'RB', 2, [14, 14]),
    player('b_wr1', 'WR', 2, [16, 20]),
    player('b_wr2', 'WR', 2, [11, 11]),
    player('fa_te', 'TE', null, [9, 9], { status: 'free_agent', injury_status: 'Questionable' }),
    player('fa_wr', 'WR', null, [8, 8], { status: 'free_agent' }),
    { ...player('nobody', 'WR', 2, [null, null], { status: 'reserve' }), player_id: null },
  ],
}

const leagueRows: LeagueRosterRow[] = [
  { team_id: 1, team_name: 'Mine', is_mine: true, position: 'K', status: 'active', player_id: 'a_k' },
  { team_id: 1, team_name: 'Mine', is_mine: true, position: 'QB', status: 'active', player_id: 'a_qb' },
  { team_id: 2, team_name: 'Rivals', is_mine: false, position: 'DST', status: 'active', player_id: 'b_dst' },
  { team_id: 2, team_name: 'Rivals', is_mine: false, position: 'WR', status: 'active', player_id: 'b_wr1' },
]

const values = new Map<string, number>([
  ['a_qb', 40], ['a_rb1', 30], ['a_rb2', 12], ['a_wr1', 20], ['a_ir', 5],
  ['b_qb', 35], ['b_rb', 25], ['b_wr1', 28], ['b_wr2', 8], ['fa_te', 6], ['fa_wr', 4],
])

const slots = slotsFromLineup([
  { slot: 'QB1' }, { slot: 'RB1' }, { slot: 'WR1' }, { slot: 'FLEX1' }, { slot: 'K1' }, { slot: 'DST1' },
])

describe('the trade in the URL query', () => {
  it('round-trips every part of a trade through the query string', () => {
    const selection = {
      teamId: 2, give: ['a_rb1', 'a_rb2'], get: ['b_wr1'], myDrop: 'a_wr1', theirDrop: 'b_wr2', myFa: 'fa_te', theirFa: 'fa_wr',
    }
    expect(parseTrade(tradeSearch(selection))).toEqual(selection)
  })

  it('reads a hand-typed query', () => {
    expect(parseTrade('?with=2&give=a_rb1,a_rb2&get=b_wr1&drop=a_wr1')).toEqual({
      teamId: 2, give: ['a_rb1', 'a_rb2'], get: ['b_wr1'], myDrop: 'a_wr1', theirDrop: null, myFa: null, theirFa: null,
    })
  })

  it('an empty query is an empty trade, and an empty trade writes an empty query', () => {
    const empty = { teamId: null, give: [], get: [], myDrop: null, theirDrop: null, myFa: null, theirFa: null }
    expect(parseTrade('')).toEqual(empty)
    expect(tradeSearch(empty)).toBe('')
  })

  it('ignores a non-numeric team and empty list entries', () => {
    expect(parseTrade('?with=abc&give=,a_rb1,,&get=').give).toEqual(['a_rb1'])
    expect(parseTrade('?with=abc').teamId).toBeNull()
  })
})

describe('signed numbers', () => {
  it('always shows a sign, with a real minus, and one decimal', () => {
    expect(signed(4.25)).toBe('+4.3')
    expect(signed(-1.34)).toBe('−1.3')
    expect(signed(0)).toBe('0.0')
    expect(signed(-0.04)).toBe('0.0')
  })

  it('shows a dash for a missing number', () => {
    expect(signed(null)).toBe('—')
  })
})

describe('positional-strength chips', () => {
  it('tints the top quarter good and the bottom quarter bad, the middle not at all', () => {
    // 12 teams: a quarter is 3 ranks; 10 teams: floor(2.5) = 2.
    expect([1, 3, 4, 9, 10, 12].map((rank) => rankTint(rank, 12))).toEqual(['good', 'good', null, null, 'bad', 'bad'])
    expect([1, 2, 3, 8, 9, 10].map((rank) => rankTint(rank, 10))).toEqual(['good', 'good', null, null, 'bad', 'bad'])
  })

  it('a league too small to have a quarter tints nothing', () => {
    expect(rankTint(1, 3)).toBeNull()
    expect(rankTint(3, 3)).toBeNull()
  })

  it('lists a team’s four positions in lineup order with ranks and tints', () => {
    const rows = ['QB', 'RB', 'WR', 'TE'].flatMap((position, i) => [
      { team_id: 1, position, rank: i + 1 }, { team_id: 2, position, rank: 4 - i },
      { team_id: 3, position, rank: 2 }, { team_id: 4, position, rank: 3 },
    ])
    expect(strengthChips(rows, 2)).toEqual([
      { position: 'QB', rank: 4, tint: 'bad' }, { position: 'RB', rank: 3, tint: null },
      { position: 'WR', rank: 2, tint: null }, { position: 'TE', rank: 1, tint: 'good' },
    ])
  })
})

describe('the deadline line', () => {
  const today = new Date('2026-11-20T12:00:00Z')

  it('names the week and a Sleeper deadline that has not passed', () => {
    expect(deadlineLine({ weeks: [9, 10, 11, 12], week: 9, limits: { active_slots: 15, reserve_slots: 1, trade_deadline_week: 11, trade_deadline_date: null }, today }))
      .toEqual({ text: 'Week 9 · Trade deadline: week 11', passed: false, seasonOver: false })
  })

  it('treats the deadline week itself as still open, then says it passed', () => {
    const limits = { active_slots: 15, reserve_slots: 1, trade_deadline_week: 11, trade_deadline_date: null }
    expect(deadlineLine({ weeks: [11, 12], week: 11, limits, today }).passed).toBe(false)
    expect(deadlineLine({ weeks: [12, 13], week: 12, limits, today })).toEqual({
      text: 'Week 12 · Trade deadline passed (week 11). The calculator still works for what-ifs.', passed: true, seasonOver: false,
    })
  })

  it('reads an ESPN deadline as a date, before and after it', () => {
    const limits = { active_slots: 17, reserve_slots: 2, trade_deadline_week: null, trade_deadline_date: '2026-12-02T17:00:00Z' }
    expect(deadlineLine({ weeks: [12], week: 12, limits, today })).toEqual({
      text: 'Week 12 · Trade deadline: Dec 2', passed: false, seasonOver: false,
    })
    expect(deadlineLine({ weeks: [14], week: 14, limits, today: new Date('2026-12-05T00:00:00Z') })).toEqual({
      text: 'Week 14 · Trade deadline passed (Dec 2). The calculator still works for what-ifs.', passed: true, seasonOver: false,
    })
  })

  it('between seasons, there are no weeks left and no deadline to name', () => {
    const limits = { active_slots: 15, reserve_slots: 1, trade_deadline_week: 11, trade_deadline_date: null }
    expect(deadlineLine({ weeks: [], week: 18, limits, today })).toEqual({
      text: 'No weeks are left this season.', passed: false, seasonOver: true,
    })
  })

  it('a league with no deadline says so', () => {
    expect(deadlineLine({ weeks: [5], week: 5, limits: { active_slots: 15, reserve_slots: 1, trade_deadline_week: null, trade_deadline_date: null }, today }).text)
      .toBe('Week 5 · No trade deadline set')
  })
})

describe('lineup slots read off an optimal_lineup file', () => {
  it('counts skill slots, flex and superflex, and ignores kickers and defenses', () => {
    expect(slotsFromLineup([
      { slot: 'QB1' }, { slot: 'RB1' }, { slot: 'RB2' }, { slot: 'WR1' }, { slot: 'WR2' }, { slot: 'TE1' },
      { slot: 'FLEX1' }, { slot: 'SUPERFLEX1' }, { slot: 'K1' }, { slot: 'DST1' },
    ])).toEqual({ slots: { QB: 1, RB: 2, WR: 2, TE: 1 }, flex: 1, superflex: 1 })
  })
})

describe('teams', () => {
  it('lists each team once, with my team flagged, from the roster rows', () => {
    expect(teamsOf(leagueRows)).toEqual([
      { team_id: 1, team_name: 'Mine', is_mine: true }, { team_id: 2, team_name: 'Rivals', is_mine: false },
    ])
  })
})

describe('the evaluator input the page builds', () => {
  const base = { file, leagueRows, values, ...slots }

  it('a one-for-one swap scores, per side, regular and playoff weeks apart', () => {
    // Mine: QB 20 + RB 15 + WR 12 + FLEX 10 = 57 in both weeks. Giving a_rb1 for b_wr1 gives
    // QB 20 + RB 10 + WR 16 + FLEX 12 = 58 in week 14 and, with b_wr1 at 20, 62 in week 15.
    const input = buildTradeInput({ ...base, mine: 1, other: 2, give: ['a_rb1'], get: ['b_wr1'] })
    const result = evaluateTrade(input)
    expect(result.me.regular_change).toBe(1)
    expect(result.me.playoff_change).toBe(5)
    expect(result.me.trade_value_change).toBe(28 - 30)
    expect(result.them.regular_change).toBe(-1)
    expect(result.them.playoff_change).toBe(-5)
    expect(result.them.trade_value_change).toBe(30 - 28)
    expect(result.me.dropped).toEqual([])
  })

  // Lineup QB, RB, WR, FLEX. `unprojected_weeks` is what the export leaves for a week nobody
  // projected that is neither a bye nor a confirmed Out/IR week; a bye or Out player carries none.
  const withWr2 = (points: (number | null)[], unprojected_weeks?: number[]): TradeInputsFile => ({
    ...file,
    players: file.players.map((p) => (p.player_id === 'b_wr2' ? { ...p, points, unprojected_weeks } : p)),
  })

  it('flags a received starter nobody projected for a week, and scores the open slot as empty', () => {
    const flagged = withWr2([11, null], [15])
    const input = buildTradeInput({ ...base, file: flagged, mine: 1, other: 2, give: ['a_rb2'], get: ['b_wr2'] })
    const result = evaluateTrade(input)
    // Mine in week 15: QB 20 + RB 15 + WR 12, FLEX open (b_wr2 missing) = 47, down from 57.
    expect(result.me.before[15]).toBe(57)
    expect(result.me.after[15]).toBe(47)
    expect(result.me.unprojected).toEqual([{ player_id: 'b_wr2', weeks: [15] }])
    // Rivals' own FLEX was b_wr2's, so their before total was short him too: 18 + 14 + 20 = 52.
    expect(result.them.before[15]).toBe(52)
    expect(result.them.unprojected).toEqual([{ player_id: 'b_wr2', weeks: [15] }])
  })

  it('does not flag a missing bench player behind a full lineup', () => {
    const bench = player('a_bn', 'WR', 1, [3, null], { unprojected_weeks: [15] })
    const input = buildTradeInput({
      ...base, file: { ...withWr2([11, 11]), limits: { ...file.limits, active_slots: 6 }, players: [...withWr2([11, 11]).players, bench] },
      mine: 1, other: 2, give: ['a_rb2'], get: ['b_wr2'],
    })
    const result = evaluateTrade(input)
    expect(input.teams.me.roster).toContain('a_bn')
    expect(result.me.after[15]).toBe(58) // 20 + 15 + 12 + 11, every slot filled
    expect(result.me.unprojected).toEqual([])
  })

  it('does not flag a starter missing for a scheduled bye', () => {
    const input = buildTradeInput({ ...base, file: withWr2([11, null]), mine: 1, other: 2, give: ['a_rb2'], get: ['b_wr2'] })
    const result = evaluateTrade(input)
    expect(result.me.after[15]).toBe(47)
    expect(result.me.unprojected).toEqual([])
    expect(result.them.unprojected).toEqual([])
  })

  it('leaves reserve players and players with no id out of the rosters', () => {
    const input = buildTradeInput({ ...base, mine: 1, other: 2, give: ['a_rb1'], get: ['b_wr1'] })
    expect(input.teams.me.roster.sort()).toEqual(['a_qb', 'a_rb1', 'a_rb2', 'a_wr1'])
    expect(input.teams.them.roster.sort()).toEqual(['b_qb', 'b_rb', 'b_wr1', 'b_wr2'])
  })

  it('a roster limit is the league’s active spots less the non-skill players the team keeps', () => {
    const input = buildTradeInput({ ...base, mine: 1, other: 2, give: [], get: [] })
    expect(input.teams.me.limit).toBe(4)
    expect(input.teams.them.limit).toBe(4)
  })

  it('an active player with no warehouse id still takes a spot, so he lowers the limit', () => {
    const unresolved = { ...file, players: [...file.players, { ...player('mystery', 'WR', 2, [null, null]), player_id: null }] }
    expect(buildTradeInput({ ...base, file: unresolved, mine: 1, other: 2, give: [], get: [] }).teams.them.limit).toBe(3)
  })

  it('a two-for-one sends the receiving side over its limit and drops its lowest-value bystander', () => {
    const result = evaluateTrade(buildTradeInput({ ...base, mine: 1, other: 2, give: ['a_rb1', 'a_rb2'], get: ['b_wr1'] }))
    // Rivals hold 4, receive 2, give 1: 5 > 4, so b_wr2 (value 8) goes, not b_rb (25) or b_qb (35).
    expect(result.them.dropped).toEqual(['b_wr2'])
    expect(result.me.dropped).toEqual([])
  })

  it('a named drop replaces the automatic one', () => {
    const result = evaluateTrade(buildTradeInput({ ...base, mine: 1, other: 2, give: ['a_rb1', 'a_rb2'], get: ['b_wr1'], theirDrop: 'b_rb' }))
    expect(result.them.dropped).toEqual(['b_rb'])
  })

  it('a free agent fills the spot a one-for-two opens', () => {
    const result = evaluateTrade(buildTradeInput({ ...base, mine: 1, other: 2, give: ['a_rb1', 'a_rb2'], get: ['b_wr1'], myFa: 'fa_te' }))
    expect(result.me.trade_value_change).toBe(28 + 6 - 30 - 12)
  })

  it('a missing trade value counts as zero rather than blocking the page', () => {
    const noValues = new Map<string, number>()
    const input = buildTradeInput({ ...base, values: noValues, mine: 1, other: 2, give: ['a_rb1'], get: ['b_wr1'] })
    expect(input.players['a_rb1'].trade_value).toBe(0)
  })
})

describe('drops and free agents', () => {
  const input = buildTradeInput({ file, leagueRows, values, ...slots, mine: 1, other: 2, give: ['a_rb1', 'a_rb2'], get: ['b_wr1'] })

  it('a drop can be anyone who stays on the roster', () => {
    expect(dropChoices(input.teams.them.roster, ['b_wr1']).sort()).toEqual(['b_qb', 'b_rb', 'b_wr2'])
  })

  it('a free agent needs an open spot after the swap', () => {
    expect(canAddFreeAgent(input.teams.me, ['a_rb1', 'a_rb2'], ['b_wr1'], null)).toBe(true)
    expect(canAddFreeAgent(input.teams.me, ['a_rb1'], ['b_wr1'], null)).toBe(false)
  })

  it('a named drop opens a spot a full roster does not have, but not one a side is already over by', () => {
    expect(canAddFreeAgent(input.teams.me, ['a_rb1'], ['b_wr1'], 'a_rb2')).toBe(true)
    expect(canAddFreeAgent(input.teams.them, ['b_wr1'], ['a_rb1', 'a_rb2'], 'b_wr2')).toBe(false)
  })
})

describe('what the result is drawn from', () => {
  const input = buildTradeInput({ file, leagueRows, values, ...slots, mine: 1, other: 2, give: ['a_rb1'], get: ['b_wr1'] })
  const result = evaluateTrade(input)

  it('turns a side’s per-week before and after into a signed change per week, in week order', () => {
    expect(weeklyChanges(result.me)).toEqual([{ week: 14, change: 1 }, { week: 15, change: 5 }])
  })

  it('scales a bar to the largest change drawn, positive up and negative down', () => {
    expect(barFraction(5, 10)).toBe(0.5)
    expect(barFraction(-10, 10)).toBe(-1)
    expect(barFraction(3, 0)).toBe(0)
  })

  it('the after roster is the before roster less gives and drops, plus received and the free agent', () => {
    expect(afterRoster(input.teams.me.roster, ['a_rb1'], ['b_wr1'], [], null).sort()).toEqual(['a_qb', 'a_rb2', 'a_wr1', 'b_wr1'])
    expect(afterRoster(['x', 'y'], ['x'], ['z'], ['y'], 'w').sort()).toEqual(['w', 'z'])
  })

  it('lays a week’s lineup out slot by slot, before and after, with the points', () => {
    const before = lineupRows(input, input.teams.me.roster, 15)
    const after = lineupRows(input, afterRoster(input.teams.me.roster, ['a_rb1'], ['b_wr1'], [], null), 15)
    expect(before).toEqual([
      { slot: 'QB1', player_id: 'a_qb', points: 20 }, { slot: 'RB1', player_id: 'a_rb1', points: 15 },
      { slot: 'WR1', player_id: 'a_wr1', points: 12 }, { slot: 'FLEX1', player_id: 'a_rb2', points: 10 },
    ])
    expect(after).toEqual([
      { slot: 'QB1', player_id: 'a_qb', points: 20 }, { slot: 'RB1', player_id: 'a_rb2', points: 10 },
      { slot: 'WR1', player_id: 'b_wr1', points: 20 }, { slot: 'FLEX1', player_id: 'a_wr1', points: 12 },
    ])
  })

  it('an empty slot shows no player and no points', () => {
    const thin = lineupRows(input, ['a_qb'], 14)
    expect(thin[1]).toEqual({ slot: 'RB1', player_id: null, points: null })
  })
})

describe('a player’s line in a panel', () => {
  const rolling = {
    role_snap_share_delta: 0.032, role_target_share_delta: -0.0121, role_carries_share_delta: null,
  }

  it('shows each role trend delta in percentage points, signed, and a dash for a missing one', () => {
    expect(roleTrendText(rolling)).toBe('Snaps +3.2pp · Targets −1.2pp · Carries —')
  })

  it('shows a dash when there is no context row at all', () => {
    expect(roleTrendText(undefined)).toBe('Snaps — · Targets — · Carries —')
  })

  it('carries position, NFL team, ROS points, trade value, injury and role trend, each missing one as null', () => {
    const line = playerLine(
      file.players[9],
      { team: 'DAL', ros_points: 88.44, trade_value: 6.04 },
      rolling,
    )
    expect(line).toEqual({
      player_id: 'fa_te', name: 'FA_TE', position: 'TE', team: 'DAL', rosPoints: '88.4', tradeValue: '6.0',
      injury: 'Questionable', roleTrend: 'Snaps +3.2pp · Targets −1.2pp · Carries —',
    })
    expect(playerLine(file.players[0], undefined, undefined)).toMatchObject({
      team: null, rosPoints: '—', tradeValue: '—', injury: null,
    })
  })
})


describe('the unprojected note', () => {
  const name = (id: string) => id.toUpperCase()

  it('is null when every player has a projection', () => {
    expect(unprojectedNote([], name)).toBeNull()
  })

  it('names each player with the weeks nobody projected, saying the totals leave them out', () => {
    expect(unprojectedNote([{ player_id: 'a', weeks: [15] }, { player_id: 'b', weeks: [15, 16, 17] }], name))
      .toBe('Not projected, so missing from these totals (not counted as 0): A (week 15), B (weeks 15, 16, 17)')
  })
})
