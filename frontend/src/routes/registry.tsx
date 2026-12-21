import type { ComponentType } from 'react'
import type { NavSection, NavTool } from '../lib/navigation'
import { Lineup } from './Lineup'
import { Waiver } from './Waiver'
import { Matchup } from './Matchup'
import { ViewingGuide } from './ViewingGuide'
import { WeeklyRankings } from './WeeklyRankings'
import { ScheduleStrength } from './ScheduleStrength'
import { StatProjections } from './StatProjections'
import { RosRankings } from './RosRankings'
import { Streamers } from './Streamers'
import { Trades } from './Trades'
import { KitchenSink } from './KitchenSink'

export interface RegisteredTool extends NavTool {
  component: ComponentType
  /** The export table the page is built on; a build that never held it shows "not published yet". */
  table?: string
}

/** The four hubs, in nav order. */
export const SECTIONS: NavSection[] = [
  { id: 'my-league', label: 'My league', path: '/my-league', blurb: 'Tools that work from your own rosters, both leagues.' },
  { id: 'this-week', label: 'This week', path: '/this-week', blurb: 'Every player and game for the current week.' },
  { id: 'rest-of-season', label: 'Rest of season', path: '/rest-of-season', blurb: 'Rankings and schedules looking past this week.' },
  { id: 'stats', label: 'Stats', path: '/stats', blurb: 'Season numbers, usage and efficiency.' },
]

/** Adding a page: add one entry here. Its route, hub card, nav highlight and back link follow. */
export const TOOLS: RegisteredTool[] = [
  {
    path: '/lineup',
    title: 'Lineup',
    description: 'The optimal starters for your team, with the bench ranked behind them.',
    section: 'my-league',
    weekly: true,
    component: Lineup,
    table: 'optimal_lineup',
  },
  {
    path: '/waiver',
    title: 'Waiver',
    description: 'Free agents ranked by what they add to your lineup.',
    section: 'my-league',
    weekly: true,
    component: Waiver,
    table: 'waiver_rankings',
  },
  {
    path: '/matchup',
    title: 'Matchup',
    description: 'Your projected lineup total against your opponent\'s in weeks 16 and 17, with bye and elimination states.',
    section: 'my-league',
    weekly: false,
    component: Matchup,
    table: 'matchup_projection',
  },
  {
    path: '/viewing-guide',
    title: 'Viewing guide',
    description: 'Which games to watch, grouped by kickoff window, with your starters in each.',
    section: 'my-league',
    weekly: true,
    component: ViewingGuide,
    table: 'viewing_guide',
  },
  {
    path: '/weekly-rankings',
    title: 'Weekly rankings',
    description: 'Every player this week with game context, compare and CSV export.',
    section: 'this-week',
    weekly: true,
    component: WeeklyRankings,
    table: 'weekly_player_context',
  },
  {
    path: '/schedule-strength',
    title: 'Schedule strength',
    description: 'How much each team\'s remaining opponents have allowed every position, rest of season and playoffs.',
    section: 'rest-of-season',
    weekly: true,
    component: ScheduleStrength,
    table: 'schedule_strength',
  },
  {
    path: '/stat-projections',
    title: 'Stat projections',
    description: "Each player's projected passing, rushing and receiving line, with team implied total.",
    section: 'this-week',
    weekly: true,
    component: StatProjections,
    table: 'weekly_stat_projections',
  },
  {
    path: '/ros-rankings',
    title: 'Rest-of-season rankings',
    description: 'Every QB, RB, WR and TE ranked by value over replacement, with ROS points and CSV export.',
    section: 'rest-of-season',
    weekly: false,
    component: RosRankings,
    table: 'trade_value',
  },
  {
    path: '/streamers',
    title: 'Streamers',
    description: 'Kickers, defenses and punters for the next three weeks, with averages and roster tags.',
    section: 'this-week',
    weekly: true,
    component: Streamers,
    table: 'streamer_projections',
  },
  {
    path: '/trades',
    title: 'Trade calculator',
    description: 'Put players on both sides of a trade and see what it does to each lineup, or browse suggested trades and trade targets.',
    section: 'rest-of-season',
    weekly: true,
    component: Trades,
    table: 'trade_inputs',
  },
  {
    path: '/kitchen-sink',
    title: 'Kitchen sink',
    description: 'The design-system primitives.',
    section: null,
    weekly: false,
    component: KitchenSink,
  },
]
