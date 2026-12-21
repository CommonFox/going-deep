"""Build `weekly_player_context`: one row per (league_key, season, week, player) — issue #124, the
last table in the weekly player context epic (#108).

Pure warehouse-to-warehouse SQL — no fetch step, no network. Every input is already a gold table:
`weekly_projections`, `game_environment`, `defense_vs_position`, `player_role_trend` and
`weekly_outcome_rates`, plus `draft_board`/`league_settings` for identity and league shape. This
table adds no new fact of its own beyond `weekly_position_rank`/`weekly_position_tier`, derived here
because nothing upstream already ranks a week's projections within a league.

## Per-`league_key`, following `draft_board`'s shape, not `weekly_projections`' shared one

`weekly_projections` stays one shared table because it doesn't resolve "per league" itself — see
its own docstring. This table has to: two of its five inputs (`defense_vs_position`,
`weekly_outcome_rates`) are already keyed by `league_key`, because they rescore `weekly_stats`
under each league's own coefficients, and `weekly_position_tier` needs a league's own `team_count`.
So a `weekly_projections` row fans out to exactly one league here, picked by matching its own
`scoring` column against `league_scoring_basis` (`SELECT DISTINCT league_key, scoring FROM
draft_board`) — the identical lookup `waiver_rankings.py` already uses to go from a league to the
scoring basis its board was priced in, rather than re-deriving `rec_pts -> scoring` a third time.

## Flat and unblended, every column traceable to the table it came from

No composite score, no weighting, no recommendation — the whole design point of #108, so that #114
can promote one input later as a change to a consumer rather than a rebuild of this table. Every
joined column keeps the source table's own name, prefixed with a short tag naming where it came
from (`game_`, `dvp_`, `role_`, `outcome_`) precisely so a column is traceable back to its table by
name alone, which is also what keeps three same-named columns — `games_observed` means a different
thing in `defense_vs_position`, `player_role_trend` and `weekly_outcome_rates` — from colliding into
one. `dvp_` and not `matchup_`: CONTEXT.md reserves **Matchup** for a head-to-head fantasy pairing
and carves out **Defense vs. position** specifically to stop the drift onto it, while allowing "DvP"
as code shorthand.

## Identity and team: the week's own team, the draft board only as a last resort

`game_environment` is keyed on (season, week, team) and needs one to join on. `weekly_projections`
carries it per player-week, taken from that week's Sleeper projection (normalized), then
`sleeper_players`, then the preseason `draft_board`, so a player who changed teams after the draft
joins the game his new team plays. The draft board's team is read here only for a row
`weekly_projections` left without one — it is the preseason team, and the table's own docstring
says why that is the wrong one to prefer.

## The five joins, each on the key its own table is actually built around

- `game_environment` — on (season, week, team): the player's own team's game that week. Carries
  `implied_team_total`, `gamescript_lean`, `kickoff` and conditions (`roof`/`temp`/`wind`), plus
  `opponent`, which the next join needs and which is otherwise the only way to know who a defense
  figure is even about.
- `defense_vs_position` — on (league_key, season, week, defense_team, position), where
  `defense_team` is the opponent read off `game_environment` above, not a second schedule lookup.
  A QB and a WR facing the same defense the same week get that defense's QB-specific and
  WR-specific figures, never each other's.
- `player_role_trend` — the most recent game strictly before the target week in the same season.
  Its actual levels remain on the source table; this table exposes those levels as pregame context
  and recomputes deltas using only games before the target. Role is not rescored by league.
- `weekly_outcome_rates` — on (league_key, player_id, season, week): the two leagues can and do
  differ here, since a player's own scoring history is rescored under each league's coefficients.
- `draft_board` — on (league_key, player_id), for `team` alone, and only when `weekly_projections`
  has none for the row.

Every one of the five is a LEFT JOIN. Missing inputs are the normal case here, not an error, for
the same reasons those tables' own docstrings give — a defense's own season opener, a player not
yet on a depth chart, a position with no `weekly_outcome_rates` coverage at all (K, DST). A miss
leaves that table's columns null while every other column on the row stays intact, so "no game
lined up yet" stays distinguishable from "the game happened and every source measured him" the way
CONTEXT.md's whole weekly-context section insists on.

## `weekly_position_rank` / `weekly_position_tier`

Where this player's own weekly projection sits among his position, in this league, this week —
ranked on `sleeper_points`, the primary points number `weekly_projections` itself carries (its own
docstring: FantasyPros contributes a rank, not a points total, so it isn't a second candidate to
rank on). `lineup_position_rank`/`lineup_position_tier` are the same ranking for the Lineup page,
except a kicker in a week `kicker_punter_weekly` covers ranks on that model's number (null if the
model skipped him, as Lineup leaves him out); Weekly Rankings never uses them. `RANK()` orders those points `DESC NULLS LAST` within (league_key, season, week,
position), so a tie shares the lower rank number the same way `defense_vs_position.rank` does
(`method="min"`), and putting nulls last keeps a missing projection from displacing the real ranks
upward — the real values still land at 1..N exactly as if the null rows weren't there. The rank
itself is then nulled back out for exactly those rows: "last place, arbitrarily" is not a fact worth
reporting, only "unranked" is.

`weekly_position_tier` buckets that rank into groups of the league's own `team_count` —
`CEIL(rank / team_count)` — the identical shape `boom_bust.finish_tier` already uses for a season
finish, so a 12-team league's QB13 lands in tier 2 the same way a season-long QB13 finish would.

## One rank basis

`rank_points` is `sleeper_points`, else `espn_points` (the overall rank the Weekly rankings page
computes in the browser), so a player with an overall rank always has a position rank too, on the
same number, kickers included. Only the Lineup page's `lineup_position_rank` differs, for kickers.

## Injury status and positions a league does not start

`injury_status`/`injury_status_source` come from `player_injury_status`, on (league_key, player_id,
season, week); no row means no report. Rows for a position the league starts no slots at (punters
in the Sleeper league) are left out, so those leagues' pages never list them. `game_is_bye` is true
only in the validated bye week (`draft_board.bye_week`) of the team the row carries; an unknown
team or a schedule miss is not a bye.

## Row count is the correctness check

Acceptance for this table is that its row count matches `weekly_projections`' own, less the rows
of a position its league starts no slot for (see above): every
`weekly_projections` row's `scoring` matches exactly one of the two current leagues, so the fan-out
into `league_key` is one-to-one, and everything after that is a LEFT JOIN, which can drop nothing
and duplicate a row only if one of the five tables above stopped being unique on the key this joins
it by. `build_weekly_player_context` checks the two counts and notes a mismatch rather than
silently shipping a table that gained or lost rows on a join.

## Out of scope

No column here is a blend of two others, and nothing here is weighted or scored — #114 decides
which of these inputs earns a coefficient, and this table's whole point is to let that happen as a
change to a consumer rather than a rebuild. Displaying any of it is #109/#110.
"""

from pathlib import Path

import duckdb

from src import console
from src.silver.teams import ABBR_ALIASES

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

_TEAM_ALIASES = " ".join(f"WHEN '{alias}' THEN '{team}'" for alias, team in ABBR_ALIASES.items())

_BUILD_SQL = f"""
CREATE OR REPLACE TABLE weekly_player_context AS
WITH league_scoring_basis AS (
    SELECT DISTINCT league_key, scoring FROM draft_board
),
identity AS (
    SELECT league_key, player_id, team FROM draft_board
),
-- The validated bye week of each team (draft_board's, read from a schedule that gives every team
-- exactly one), looked up by whichever team a row carries.
team_byes AS (
    SELECT team, ANY_VALUE(bye_week) AS bye_week FROM draft_board
    WHERE team IS NOT NULL AND bye_week IS NOT NULL GROUP BY team
),
base AS (
    SELECT lsb.league_key, wp.*
    FROM weekly_projections wp
    JOIN league_scoring_basis lsb ON lsb.scoring = wp.scoring
),
with_team AS (
    SELECT base.* EXCLUDE (team), COALESCE(base.team, identity.team) AS team, team_byes.bye_week
    FROM base
    LEFT JOIN identity
        ON identity.league_key = base.league_key AND identity.player_id = base.player_id
    LEFT JOIN team_byes ON team_byes.team = COALESCE(base.team, identity.team)
),
with_game AS (
    SELECT
        wt.* EXCLUDE (bye_week),
        ge.opponent AS game_opponent,
        ge.kickoff AS game_kickoff,
        ge.implied_team_total AS game_implied_team_total,
        ge.gamescript_lean AS game_gamescript_lean,
        ge.roof AS game_roof,
        ge.temp AS game_temp,
        ge.wind AS game_wind,
        -- A bye is the warehouse's validated bye week (draft_board.bye_week, read from a schedule
        -- that gives every team exactly one), never a missing game_environment row: a team the
        -- schedule does not match, or an unknown team, stays not-a-bye.
        COALESCE(wt.week = wt.bye_week, FALSE) AS game_is_bye
    FROM with_team wt
    LEFT JOIN game_environment ge
        ON ge.season = wt.season AND ge.week = wt.week AND ge.team = wt.team
),
with_dvp AS (
    SELECT
        wg.*,
        dvp.points_allowed_per_game_season_to_date AS dvp_points_allowed_per_game_season_to_date,
        dvp.points_allowed_per_game_last3 AS dvp_points_allowed_per_game_last3,
        dvp.points_allowed_per_game_last5 AS dvp_points_allowed_per_game_last5,
        dvp.games_observed AS dvp_games_observed,
        dvp.league_avg_points_allowed AS dvp_league_avg_points_allowed,
        dvp.vs_league_avg_ratio AS dvp_vs_league_avg_ratio,
        dvp.vs_league_avg_zscore AS dvp_vs_league_avg_zscore,
        dvp.rank AS dvp_rank
    FROM with_game wg
    LEFT JOIN defense_vs_position dvp
        ON dvp.league_key = wg.league_key AND dvp.season = wg.season AND dvp.week = wg.week
        AND dvp.defense_team = CASE UPPER(wg.game_opponent) {_TEAM_ALIASES}
            ELSE UPPER(wg.game_opponent) END AND dvp.position = wg.position
),
role_history AS (
    SELECT *,
        ROW_NUMBER() OVER (PARTITION BY player_id, season ORDER BY week) AS history_games,
        CASE WHEN COUNT(snap_share) OVER recent_games = 3 THEN
            AVG(snap_share) OVER recent_games - AVG(snap_share) OVER season_games END AS pregame_snap_share_delta,
        CASE WHEN COUNT(target_share) OVER recent_games = 3 THEN
            AVG(target_share) OVER recent_games - AVG(target_share) OVER season_games END AS pregame_target_share_delta,
        CASE WHEN COUNT(air_yards_share) OVER recent_games = 3 THEN
            AVG(air_yards_share) OVER recent_games - AVG(air_yards_share) OVER season_games END AS pregame_air_yards_share_delta,
        CASE WHEN COUNT(wopr) OVER recent_games = 3 THEN
            AVG(wopr) OVER recent_games - AVG(wopr) OVER season_games END AS pregame_wopr_delta,
        CASE WHEN COUNT(carries_share) OVER recent_games = 3 THEN
            AVG(carries_share) OVER recent_games - AVG(carries_share) OVER season_games END AS pregame_carries_share_delta,
        CASE WHEN COUNT(depth_rank) OVER recent_games = 3 THEN
            AVG(depth_rank) OVER recent_games - AVG(depth_rank) OVER season_games END AS pregame_depth_rank_delta,
        CASE WHEN COUNT(is_starter) OVER recent_games = 3 THEN
            AVG(CAST(is_starter AS DOUBLE)) OVER recent_games - AVG(CAST(is_starter AS DOUBLE)) OVER season_games END AS pregame_is_starter_delta
    FROM player_role_trend
    WINDOW season_games AS (PARTITION BY player_id, season ORDER BY week ROWS UNBOUNDED PRECEDING),
           recent_games AS (PARTITION BY player_id, season ORDER BY week ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
),
with_role AS (
    SELECT
        wd.*,
        rt.history_games AS role_games_observed,
        rt.snap_share AS role_snap_share,
        rt.pregame_snap_share_delta AS role_snap_share_delta,
        rt.target_share AS role_target_share,
        rt.pregame_target_share_delta AS role_target_share_delta,
        rt.air_yards_share AS role_air_yards_share,
        rt.pregame_air_yards_share_delta AS role_air_yards_share_delta,
        rt.wopr AS role_wopr,
        rt.pregame_wopr_delta AS role_wopr_delta,
        rt.carries_share AS role_carries_share,
        rt.pregame_carries_share_delta AS role_carries_share_delta,
        rt.depth_rank AS role_depth_rank,
        rt.pregame_depth_rank_delta AS role_depth_rank_delta,
        rt.is_starter AS role_is_starter,
        rt.pregame_is_starter_delta AS role_is_starter_delta
    FROM with_dvp wd
    LEFT JOIN LATERAL (
        SELECT * FROM role_history rt
        WHERE wd.game_opponent IS NOT NULL AND rt.player_id = wd.player_id
          AND rt.season = wd.season AND rt.week < wd.week
        ORDER BY rt.week DESC LIMIT 1
    ) rt ON TRUE
),
with_outcome AS (
    SELECT
        wr.*,
        o.games_observed AS outcome_games_observed,
        o.median AS outcome_median,
        o.floor AS outcome_floor,
        o.ceiling AS outcome_ceiling,
        o.ceiling_rate AS outcome_ceiling_rate,
        o.floor_rate AS outcome_floor_rate,
        o.position_ceiling_threshold AS outcome_position_ceiling_threshold,
        o.position_floor_threshold AS outcome_position_floor_threshold
    FROM with_role wr
    LEFT JOIN weekly_outcome_rates o
        ON wr.game_opponent IS NOT NULL AND o.league_key = wr.league_key
        AND o.player_id = wr.player_id AND o.season = wr.season AND o.week = wr.week
),
model_weeks AS (
    SELECT DISTINCT league_key, season, week FROM kicker_punter_weekly
),
with_rank_points AS (
    SELECT
        wo.*,
        COALESCE(wo.sleeper_points, wo.espn_points) AS rank_points,
        -- The Lineup page ranks a kicker on the in-house model in a week it covers and leaves out
        -- one the model skipped; every other player, and every other week, ranks as Weekly
        -- Rankings does.
        CASE WHEN wo.position = 'K' AND mw.week IS NOT NULL THEN kp.projected_points
             ELSE COALESCE(wo.sleeper_points, wo.espn_points) END AS lineup_points
    FROM with_outcome wo
    LEFT JOIN model_weeks mw
        ON mw.league_key = wo.league_key AND mw.season = wo.season AND mw.week = wo.week
    LEFT JOIN kicker_punter_weekly kp
        ON kp.league_key = wo.league_key AND kp.player_id = wo.player_id
        AND kp.season = wo.season AND kp.week = wo.week
),
with_injury AS (
    SELECT rp.*, pis.injury_status, pis.injury_status_source
    FROM with_rank_points rp
    LEFT JOIN player_injury_status pis
        ON pis.league_key = rp.league_key AND pis.player_id = rp.player_id
        AND pis.season = rp.season AND pis.week = rp.week
),
ranked AS (
    SELECT
        * EXCLUDE (rank_points, lineup_points),
        CASE WHEN rank_points IS NOT NULL THEN
            RANK() OVER (
                PARTITION BY league_key, season, week, position
                ORDER BY rank_points DESC NULLS LAST
            )
        END AS weekly_position_rank,
        CASE WHEN lineup_points IS NOT NULL THEN
            RANK() OVER (
                PARTITION BY league_key, season, week, position
                ORDER BY lineup_points DESC NULLS LAST
            )
        END AS lineup_position_rank
    FROM with_injury
)
SELECT
    ranked.*,
    CASE WHEN ranked.weekly_position_rank IS NOT NULL THEN
        CAST(CEIL(ranked.weekly_position_rank * 1.0 / ls.team_count) AS BIGINT)
    END AS weekly_position_tier,
    CASE WHEN ranked.lineup_position_rank IS NOT NULL THEN
        CAST(CEIL(ranked.lineup_position_rank * 1.0 / ls.team_count) AS BIGINT)
    END AS lineup_position_tier
FROM ranked
JOIN league_settings ls ON ls.league_key = ranked.league_key
-- A position the league does not start has no place on its pages (no punters in the Sleeper
-- league); QB/RB/WR/TE are always started.
WHERE CASE ranked.position
    WHEN 'K' THEN ls.k_slots WHEN 'P' THEN ls.p_slots WHEN 'DST' THEN ls.dst_slots ELSE 1
END > 0
"""


def _build_sql() -> str:
    return _BUILD_SQL


def build_weekly_player_context() -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    con.execute(_build_sql())

    (count,) = con.execute("SELECT COUNT(*) FROM weekly_player_context").fetchone()
    (base_count,) = con.execute(
        "SELECT COUNT(*) FROM weekly_projections wp "
        "JOIN (SELECT DISTINCT league_key, scoring FROM draft_board) lsb ON lsb.scoring = wp.scoring "
        "JOIN league_settings ls ON ls.league_key = lsb.league_key "
        "WHERE CASE wp.position WHEN 'K' THEN ls.k_slots WHEN 'P' THEN ls.p_slots "
        "WHEN 'DST' THEN ls.dst_slots ELSE 1 END > 0"
    ).fetchone()
    if count != base_count:
        console.note(
            f"weekly_player_context: {count:,} rows against weekly_projections' {base_count:,} — "
            "a join above is fanning out or dropping rows instead of matching one-to-one (positions the league does not start excluded)"
        )

    con.close()
    console.table("weekly_player_context", count)


if __name__ == "__main__":
    build_weekly_player_context()
