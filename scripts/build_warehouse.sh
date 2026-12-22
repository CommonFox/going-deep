#!/usr/bin/env bash
# Fetch and load every data source into data/warehouse.duckdb, in sequence.
#
# Run this after cloning the repo onto a new machine (with .venv activated and
# requirements installed) to rebuild the full warehouse from scratch. ESPN
# requires a .env file with ESPN_S2 and SWID if the league is private — see
# .env.example.
#
# Usage: build_warehouse.sh [-v|--verbose]
#
# The job here is to refresh the data and report where the build got to, so each
# module prints one line per table and nothing else. The gold layer's model
# reports — backtest folds, quantile calibration, archetype edges, the live
# draft board — are suppressed via GOING_DEEP_QUIET; pass --verbose to see them,
# or run the one module you care about directly (python -m src.gold.draft_value),
# which always prints in full.
set -euo pipefail
cd "$(dirname "$0")/.."

export GOING_DEEP_QUIET=1
for arg in "$@"; do
    case "$arg" in
        -v|--verbose) unset GOING_DEEP_QUIET ;;
        *) echo "usage: $0 [-v|--verbose]" >&2; exit 2 ;;
    esac
done

BUILD_START=$SECONDS
# Names this build in data/raw/fetch_log.jsonl, so the coverage gate can tell a feed fetched now from
# one that only has an old archive.
export GOING_DEEP_BUILD_ID="$(date -u +%Y%m%dT%H%M%S)-$$"

# Print a step's name, run it, then report how long it took. Timing is the other
# half of "where we're at": nfl_data takes minutes and the gold layer seconds, so
# a step running long is the first sign something is stuck rather than slow.
run() {
    local module=$1
    local start=$SECONDS
    echo "$module"
    python -m "$module"
    printf '  %s\n\n' "└─ $((SECONDS - start))s"
}

echo "── silver ────────────────────────────────────────────────"
run src.silver.nfl_data
# Reads `schedules` to know which games to ask about, so it follows nfl_data.
run src.silver.weather
run src.silver.sleeper
run src.silver.espn
run src.silver.fantasypros
run src.silver.fantasyfootballcalculator
run src.silver.fftoday
run src.silver.cbs

echo "── gold ──────────────────────────────────────────────────"
# First tier — pure transforms of a silver table, depending on nothing else in gold:
run src.gold.offensive_line
run src.gold.skill_position_grades
run src.gold.player_baselines
run src.gold.depth_charts
run src.gold.adp_consensus
run src.gold.league_settings
run src.gold.game_environment
# free_agents and my_roster each need only silver tables (sleeper_users/sleeper_rosters/
# sleeper_players, espn_teams/espn_player_ownership) — neither has a gold dependency, but both
# live in gold as derived views rather than a raw load.
run src.gold.free_agents
run src.gold.my_roster

# Second tier — inhouse_projections needs every first-tier table except league_settings
# (player_weighted_baselines, the two grade tables, player_depth_chart, and adp_consensus as its
# backtest benchmark); points_over_replacement needs league_settings for per-league scoring, and
# punters needs it for the punt scoring no other league prices. defense_vs_position also needs
# schedules to create target games. player_role_trend needs
# weekly_stats/snap_counts/ids (silver) plus player_depth_chart, so it has to run after depth_charts
# but is otherwise independent of every other second-tier table.
run src.gold.inhouse_projections
run src.gold.points_over_replacement
run src.gold.defense_vs_position
run src.gold.player_role_trend
run src.gold.punters
run src.gold.punt_environment

# Third tier — consensus blends every external source plus inhouse_projections; boom_bust and
# breakout_candidates each read a second-tier table alongside adp_consensus.
run src.gold.consensus
run src.gold.boom_bust
run src.gold.breakout_candidates
# draft_strategy simulates drafts off adp_consensus and scores them with points_over_replacement,
# so it needs nothing from the fourth tier — it prices a roster plan, not a player.
run src.gold.draft_strategy

# Fourth tier — draft_value prices points_over_replacement against adp_consensus using
# inhouse_projections for its forward-looking half; player_archetypes then reads boom_bust for the
# elite-finish history and outcome buckets and draft_value for the ADP-adjusted edge, so it has to
# come last.
run src.gold.draft_value
run src.gold.player_archetypes

# Fifth tier — the draft-night tables. draft_board reprices consensus_projections in each league's
# own scoring and slots for the season about to be played; draft_plan then reads that board to work
# out who survives to each seat's picks and what opening plan is worth from there. weekly_projections
# needs draft_board's sleeper_id map to resolve identity, so it runs right after. ros_points needs
# draft_board's projected_points_adjusted and sleeper_nfl_state's current week to net out points
# already scored. waiver_rankings joins free_agents onto weekly_projections/ros_points through
# draft_board's identity crosswalk; drop_candidates (#171) is the other half of that same board,
# joining my_roster through the identical crosswalk onto ros_points, draft_board's replacement
# level and player_role_trend (second tier) instead; its injury status comes from player_injury_status,
# built right after draft_board. optimal_lineup needs
# my_roster, weekly_projections and that same crosswalk, so it runs after both exist. waiver_pairs
# (#172) is the third leg on the same stool: it pairs every drop_candidates row with every
# waiver_rankings row in its league and reruns lineup_fill's fill_lineup on the swap, so it needs
# league_settings (first tier) plus weekly_projections, waiver_rankings and drop_candidates, all
# already built above.
run src.gold.draft_board
# player_injury_status (missing-reasons) labels each player Out/IR/Questionable from Sleeper's and
# ESPN's own statuses, with the nflverse report as fallback; it resolves identity through
# draft_board and ids, and every table below that shows a status reads it.
run src.gold.injury_status
run src.gold.draft_plan
run src.gold.weekly_projections
# Scheduled outcome targets use the resolved player-week team and game_environment.
run src.gold.weekly_outcome_rates
# Needs sleeper_projection_stats (silver), weekly_projections (identity and each week's team) and
# game_environment.
run src.gold.weekly_stat_projections
# Needs league_settings, game_environment and weekly_projections (each kicker's team that
# week); weekly_player_context and optimal_lineup both rank kickers on it.
run src.gold.kicker_punter_weekly
# schedule_strength reads weekly_stats and schedules (silver), league_settings (first tier) and
# sleeper_league/espn_league (silver, for each league's playoff start), and scores kickers with
# kicker_punter_weekly's own kicker_points, so it needs only that module's code.
run src.gold.schedule_strength
run src.gold.ros_points
# trade_value (trade epic #113, first child) prices ros_points over each position's replacement
# level, so it needs ros_points, draft_board (team) and game_environment (games left).
run src.gold.trade_value
run src.gold.waiver_rankings
# waiver_bid_history (faab-history, #110) reads waiver_rankings for the players to price and
# ros_points/draft_board for placing past claims, so it runs right after waiver_rankings.
run src.gold.waiver_bid_history
run src.gold.drop_candidates
run src.gold.waiver_pairs
# league_rosters (trade epic #113) resolves every team's roster through the same draft_board
# crosswalk as drop_candidates and runs lineup_fill over weekly_projections for each remaining
# week, so it needs draft_board, weekly_projections and league_settings, all built above. Set
# GOING_DEEP_AS_OF_WEEK to build it as of another week (e.g. 10 in the offseason).
run src.gold.league_rosters
# trade_suggestions (trade epic #113, trade finder) scores every 1-for-1 to 2-for-2 package of my
# team against each opponent over the remaining weeks, so it needs league_rosters (rosters and the
# as-of week), trade_value (the drop rule and roster totals), weekly_projections and
# league_settings, all built above, plus the raw sleeper_league/espn_league for roster limits.
run src.gold.trade_suggestions
run src.gold.optimal_lineup
# matchup_projection (Matchup page) reads my side from the finished optimal_lineup table, so it
# must run after it; only the opponent is reseated, through the same lineup rule, over
# league_rosters, weekly_projections and kicker_punter_weekly. It also reads sleeper_winners_bracket
# and sleeper_league, and espn_matchups, espn_teams and espn_league, all loaded above.
run src.gold.matchup

# waiver_transaction_activity (#174) only needs draft_board (fifth tier, for identity) plus the
# sleeper_transactions/espn_transactions/espn_player_ownership/sleeper_players silver tables
# already loaded in the first block — nothing from waiver_rankings or free_agents, so it runs
# alongside the rest of the fifth tier rather than after it.
run src.gold.waiver_transaction_activity

# Sixth tier — weekly_player_context (#124) joins together every table the in-season epic (#108)
# built: game_environment from the first tier, defense_vs_position and player_role_trend from the
# second, plus draft_board, weekly_projections and weekly_outcome_rates from the fifth.
run src.gold.weekly_player_context

# streamer_projections (Streamers page) reads weekly_projections and kicker_punter_weekly (fifth
# tier), draft_board for identity and schedules from the first, so it can run any time after them.
run src.gold.streamer_projections

# projection_accuracy (Projection accuracy page) scores the weekly feeds' kickoff snapshots against
# weekly_stats and schedules from the first tier and the ids crosswalk, so it can run any time after
# them.
run src.gold.projection_accuracy

# Seventh tier — viewing_guide (#168) needs optimal_lineup (fifth tier), weekly_player_context
# (sixth tier, for a starter's current-week team) and game_environment (first tier), so it runs
# last among the gold tables.
run src.gold.viewing_guide

echo "── export ────────────────────────────────────────────────"
# The export stamps a fresh built_at on whatever the warehouse holds, so a build whose current week
# lacks projections or rosters, or whose weekly feeds were not fetched just now, stops here and the
# site keeps its last complete release.
run src.export.gate
# Reads the warehouse this build just finished writing and writes the JSON the SPA (#111) fetches
# statically. Runs last among the data-producing steps so the export can never drift from a
# gold table that hadn't landed yet.
run src.export.build

echo "── warehouse ─────────────────────────────────────────────"
# Brief: every table was named as it was written. `python -m src.summary` lists them all.
python -m src.summary --brief
printf '\nbuilt in %dm%02ds\n' $(((SECONDS - BUILD_START) / 60)) $(((SECONDS - BUILD_START) % 60))
