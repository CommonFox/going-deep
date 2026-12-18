"""Build `weekly_projections`: one row per (player, season, week) with a single week's expected
points, as distinct from every other projection table in this warehouse, which is season-total.
This is the number both the waiver board (#83) and the lineup optimizer (#89, separate epic) rank
on.

Pure warehouse-to-warehouse SQL — no fetch step, no network. Built from `sleeper_projections`,
`fantasypros_weekly_rankings_<qb|rb|wr|te|k|dst>` and `draft_board`, all already loaded.

## Two signals, kept apart, because they are not the same unit

Only two real weekly signals exist in the warehouse, and one is points while the other is a rank —
this is **not** a blended composite the way `consensus.py` averages five point-projections into
one number:

- **`sleeper_points`** — Sleeper's own weekly projection, the primary points number. Sleeper hands
  back std/half-PPR/PPR side by side (see `sleeper.load_projections`), not one canonical number, so
  this is Sleeper's *canned* bucket closest to a league's scoring rather than any given league's
  exact per-yard/per-TD coefficients — an approximation: `sleeper_projection_stats` keeps the projected
  counting stats, but they are not rescored here the way `points_over_replacement.py` rescores
  actuals per league.
- **`fantasypros_rank_ecr`** / **`fantasypros_pos_rank`** — FantasyPros' weekly consensus expert
  rank, a corroborating signal kept in its own columns and never averaged into `sleeper_points`.

## `scoring`, for the same reason `consensus_projections` carries it

The two leagues in this warehouse score receptions differently (`league_settings.rec_pts`: 0.5 for
the Sleeper league, 1.0 for ESPN's), and Sleeper's weekly projection is not one number to convert
between the two — it is three numbers already, published side by side. So this table carries a
`scoring` column (`'ppr'` / `'half_ppr'`), one row per (player, season, week) *per scoring basis*,
exactly mirroring `consensus_projections`' own axis for the identical reason. `waiver_rankings`
(#83) picks a row's basis the way `draft_board._scoring_basis` already does for the season-total
board — this table doesn't resolve "per league" itself, so it stays one shared table rather than
`draft_board`'s per-`league_key` shape.

## Identity and team: `draft_board`, then the crosswalk, then the week's own team

`sleeper_projections.sleeper_id` is joined onto `draft_board.sleeper_id` (resolved by the
draft-assistant epic's crosswalk work — see `sleeper_ids.py`) to reach `player_id`/`player_name`/
`position`. A Sleeper id the preseason board never mapped is resolved through nflverse's `ids`
crosswalk instead, or the exact-ID `WEEKLY_SLEEPER_ID_OVERRIDES` where the crosswalk has no Sleeper
id (Charlie Smyth) — only for ids Sleeper gives points to and only at fantasy positions. Nothing is
matched by name. A projected fantasy-position id that still resolves to nobody is reported with
`console.note` and has no row. The table carries `sleeper_id`, so every weekly consumer can reuse
this identity rather than the preseason board's.

`team` is that week's own: the Sleeper projection's team, then `sleeper_players.team`, then the
draft board's, normalized through `normalize_team`. The board's team is the preseason one, so it
is the last resort. One row per (player, season, week, scoring): a player resolved under two
Sleeper ids keeps the newest, and a FantasyPros name matching two crosswalk rows keeps the best
rank.

FantasyPros carries no platform ID here (its `player_id` is FantasyPros' own), so it is matched by
name through `players.merge_name`, exactly the approach `adp_consensus.py` uses for
`fantasypros_adp` — except for defenses, which FantasyPros publishes on a team abbreviation
(`player_team_id`, e.g. `"JAC"`) that already matches `draft_board`'s own team-keyed identity for
DST once normalized, so no name matching happens for that position at all (its `player_name` is a
full team name like "Jacksonville Jaguars", not the abbreviation identity is keyed on).

The `flex` table (`fantasypros_weekly_rankings_flex`) is deliberately unused: it is RB/WR/TE
unioned again under one cross-position rank, so every player in it already has a row in his own
position's table, and folding it in would either duplicate him or overwrite his position-scoped
`fantasypros_pos_rank` (e.g. `"RB1"`) with a flex-wide one.

## Why a player can be missing his FantasyPros columns

`fantasypros_weekly_rankings_*` now accumulates one row set per week it was ever archived for
(#117: `fantasypros.py` archives a new snapshot per (position, week) rather than overwriting the
last one, and materializes this table as each week's most recently captured snapshot). This table
deliberately doesn't read that history yet — the join in `_scoring_arm` pins both sides to
`sleeper_nfl_state`'s current week, so `fantasypros_rank_ecr`/`fantasypros_pos_rank` are still only
ever populated for the current week's rows, exactly as before; every other week's rows carry
Sleeper's points with those two columns null, same as a deep bench player FantasyPros doesn't rank
at all this week — both are the same "no signal for this row" case, not a bug. Reading the
now-available history to backfill past weeks' columns is #114, not this table.

## `espn_points`, and the disagreement columns

`espn_weekly_projections` (`src/silver/espn.py`) is a second weekly *points* source, joined through
`draft_board.espn_id` the same way `sleeper_points` joins through `draft_board.sleeper_id` — the
`espn_ids.py` crosswalk already resolved it. `sleeper_points` stays the primary number and the two
are never blended, for the same reason `sleeper_points` and `fantasypros_rank_ecr` are kept apart: a
second opinion is worth more sitting next to the first one than folded into it.

That second opinion is what makes disagreement visible, which is the actual point of adding it:
- `num_sources` — how many of {`sleeper_points`, `espn_points`} have a number for this row, 0-2.
  ESPN's 0 is missing, not a source: it stands for "no projection", so `espn_points` is null there
  and the row neither counts it nor reads a gap against Sleeper's number.
  Row identity is anchored on `sleeper_projections` (see the `sleeper` CTE), but that table itself
  leaves `pts_ppr`/`pts_half_ppr` null for roughly 40% of player-weeks across every week in the
  season, present and future alike — Sleeper's own projection coverage gap, not something this
  table controls or can fill in. So `sleeper_points` being null is common, not an edge case, and
  `num_sources = 0` is a real, frequent value here rather than a should-never-happen one.
- `points_gap` — `ABS(sleeper_points - espn_points)`, null unless both sources have a number.
- `points_gap_pct` — that gap relative to the two sources' average
  (`points_gap / ((sleeper_points + espn_points) / 2)`), so a 2-point gap on a 4-point kicker and a
  2-point gap on a 24-point WR1 don't read as the same disagreement. Null under the same conditions
  as `points_gap`, plus when the average is exactly zero.

`espn_weekly_projections` carries one number per (player, week) — ESPN does not publish it split by
scoring the way Sleeper does — so `espn_points` (and the three columns above) repeat identically
across a player-week's `ppr` and `half_ppr` rows, exactly like `fantasypros_rank_ecr` already does
for the same reason.

`espn_weekly_projections` is itself now a snapshot archive (#117): it materializes as just each
key's most recently captured snapshot, with the full history alongside it in
`espn_weekly_projections_snapshots`. This table joins the materialized name, deliberately not the
history — it surfaces ESPN's current number, not a backfill of past weeks; reading the snapshot
history to backfill is #114's job, not this table's, the same division `fantasypros_resolved`
already draws above. The archive began capturing in week 2 of 2026, so `espn_points` is populated
for week 2 onward and null for week 1 and for any future week ESPN hasn't published a number for
yet — the same "no signal for this row yet" case described above for FantasyPros, not a bug: it
fills in as more weeks get captured, the same way the FantasyPros columns will once #114 reads that
history back in.
"""

from pathlib import Path

import duckdb

from src import console
from src.gold.sleeper_ids import WEEKLY_SLEEPER_ID_OVERRIDES
from src.silver.players import merge_name
from src.silver.teams import normalize_team

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

# gold's `scoring` <- which of Sleeper's own buckets becomes `sleeper_points`. Mirrors
# consensus_projections'/draft_board's `_SCORINGS`/`_SCORING_BASES` axis for the same reason.
_SCORINGS = {"ppr": "pts_ppr", "half_ppr": "pts_half_ppr"}

# The position-scoped FantasyPros weekly tables, excluding `flex` (see module docstring).
_FANTASYPROS_POSITIONS = {"qb": "QB", "rb": "RB", "wr": "WR", "te": "TE", "k": "K", "dst": "DST"}


def _fantasypros_union() -> str:
    """Every position-scoped FantasyPros weekly table, tagged with the position it covers.

    `fantasypros_weekly_rankings_*` now accumulates one row set per week it was ever archived for
    (#117), rather than holding only whatever week was last fetched — so `week` has to come along
    for `_scoring_arm`'s join to still pick out only the current week's ranking, not every week a
    player has ever been ranked in.
    """
    arms = [
        f"""
        SELECT player_name, player_team_id, week, '{position}' AS position,
               rank_ecr AS fantasypros_rank_ecr, pos_rank AS fantasypros_pos_rank
        FROM fantasypros_weekly_rankings_{table}
        """
        for table, position in _FANTASYPROS_POSITIONS.items()
    ]
    return "\n    UNION ALL\n".join(arms)


def _scoring_arm(scoring: str, points_column: str) -> str:
    """One scoring basis' rows: Sleeper's matching points bucket, joined to this week's FantasyPros
    rank if the row's week is the one FantasyPros' snapshot currently represents, and to ESPN's
    weekly number for whichever weeks `espn_weekly_projections` currently holds.

    The FantasyPros join pins both sides to `current_week` explicitly (`fp.week` and `sleeper.week`
    must each equal it, not just each other) so that FantasyPros' now-multi-week table still only
    ever contributes the current week's ranking here — reading its history is #114, not this table.
    The ESPN join has no such pin: `espn_resolved` is matched on the row's own (player, season,
    week), not `current_week`, so it picks up every week ESPN has a number for, not just the
    current one — there is just only ever one such week today (see module docstring).
    """
    return f"""
    SELECT
        sleeper.player_id, sleeper.player_name, sleeper.position, sleeper.sleeper_id, sleeper.team,
        sleeper.season, sleeper.week,
        '{scoring}' AS scoring, sleeper.{points_column} AS sleeper_points,
        espn.espn_points,
        fp.fantasypros_rank_ecr, fp.fantasypros_pos_rank
    FROM sleeper
    LEFT JOIN fantasypros_resolved fp
        ON fp.player_id = sleeper.player_id
        AND fp.week = sleeper.current_week
        AND sleeper.week = sleeper.current_week
    LEFT JOIN espn_resolved espn
        ON espn.player_id = sleeper.player_id
        AND espn.season = sleeper.season
        AND espn.week = sleeper.week
    """


def _override_rows(overrides: dict[str, tuple[str, str]]) -> str:
    """The overrides as a derived table `o(sleeper_id, player_id, player_name)`.

    An empty list is a table with no rows: DuckDB rejects `VALUES` with nothing in it, and the
    overrides are meant to be pruned to nothing once the crosswalk catches up.
    """
    if not overrides:
        return (
            "(SELECT CAST(NULL AS VARCHAR), CAST(NULL AS VARCHAR), CAST(NULL AS VARCHAR) "
            "WHERE false) AS o(sleeper_id, player_id, player_name)"
        )
    values = ", ".join(
        "('{}', '{}', '{}')".format(
            sleeper_id.replace("'", "''"), gsis_id.replace("'", "''"), name.replace("'", "''")
        )
        for gsis_id, (sleeper_id, name) in overrides.items()
    )
    return f"(VALUES {values}) AS o(sleeper_id, player_id, player_name)"


def _identity_sql(overrides: dict[str, tuple[str, str]]) -> str:
    return f"""
board_identity AS (
    -- One row per Sleeper ID, even though draft_board holds one per (league_key x player): every
    -- league resolves the same player to the same sleeper_id (see sleeper_ids.py), so this is a
    -- dedup, not a choice between disagreeing sources.
    SELECT sleeper_id, ANY_VALUE(player_id) AS player_id, ANY_VALUE(player_name) AS player_name,
           ANY_VALUE(position) AS position, ANY_VALUE(team) AS team
    FROM draft_board
    WHERE sleeper_id IS NOT NULL
    GROUP BY sleeper_id
),
-- A Sleeper ID the preseason board never mapped, through nflverse's crosswalk or an exact-ID
-- override. Fantasy positions only, so the ~750 defensive players Sleeper projects stay out; `ids`
-- spells kickers `PK` and punters `PN`, the board `K` and `P`. Only an ID Sleeper gives points to:
-- the crosswalk lists ~1,300 more players Sleeper projects nothing for, which would triple the
-- table with empty rows. A player the board already carries under another Sleeper ID is left out,
-- and so is a second unboarded ID for one player (the newest wins), or one player would get a row
-- for each ID Sleeper has projected him under.
crosswalk_candidates AS (
    SELECT CAST(CAST(sleeper_id AS BIGINT) AS VARCHAR) AS sleeper_id, gsis_id AS player_id,
           name AS player_name,
           CASE position WHEN 'PK' THEN 'K' WHEN 'PN' THEN 'P' ELSE position END AS position,
           db_season AS rank
    FROM ids
    WHERE sleeper_id IS NOT NULL AND gsis_id IS NOT NULL
      AND position IN ('QB', 'RB', 'WR', 'TE', 'PK', 'PN')
    UNION ALL
    SELECT o.sleeper_id, o.player_id, o.player_name,
           (SELECT ANY_VALUE(position) FROM sleeper_projections p WHERE p.sleeper_id = o.sleeper_id),
           9999 AS rank
    FROM {_override_rows(overrides)}
),
crosswalk_by_id AS (
    SELECT sleeper_id, ARG_MAX(player_id, rank) AS player_id,
           ARG_MAX(player_name, rank) AS player_name, ARG_MAX(position, rank) AS position
    FROM crosswalk_candidates
    WHERE sleeper_id NOT IN (SELECT sleeper_id FROM board_identity)
      AND player_id NOT IN (SELECT player_id FROM board_identity)
      AND sleeper_id IN (
          SELECT sleeper_id FROM sleeper_projections
          WHERE pts_ppr IS NOT NULL OR pts_half_ppr IS NOT NULL
      )
    GROUP BY sleeper_id
),
crosswalk_identity AS (
    SELECT ARG_MAX(sleeper_id, CAST(sleeper_id AS BIGINT)) AS sleeper_id, player_id,
           ANY_VALUE(player_name) AS player_name, ANY_VALUE(position) AS position,
           CAST(NULL AS VARCHAR) AS team
    FROM crosswalk_by_id
    GROUP BY player_id
),
identity AS (
    SELECT * FROM board_identity
    UNION ALL
    SELECT * FROM crosswalk_identity
),
"""

def _build_sql(overrides: dict[str, tuple[str, str]] = WEEKLY_SLEEPER_ID_OVERRIDES) -> str:
    return f"""
CREATE OR REPLACE TABLE weekly_projections AS
WITH {_identity_sql(overrides)}
current_week AS (
    SELECT week FROM sleeper_nfl_state
),
ids_normalized AS (
    SELECT gsis_id, merge_name, CASE WHEN position = 'PK' THEN 'K' ELSE position END AS position
    FROM ids
),
fantasypros_players AS (
{_fantasypros_union()}
),
fantasypros_resolved AS (
    -- Unique on (player_id, week): `ids` can list one merge_name twice, and two players can share
    -- one, so the best rank wins rather than the join fanning a current-week row out.
    SELECT ids.gsis_id AS player_id, fp.week, MIN(fp.fantasypros_rank_ecr) AS fantasypros_rank_ecr,
           ARG_MIN(fp.fantasypros_pos_rank, fp.fantasypros_rank_ecr) AS fantasypros_pos_rank
    FROM fantasypros_players fp
    JOIN ids_normalized ids
        ON ids.merge_name = to_merge_name(fp.player_name) AND ids.position = fp.position
    WHERE fp.position != 'DST'
    GROUP BY ids.gsis_id, fp.week

    UNION ALL

    SELECT normalize_team(fp.player_team_id) AS player_id, fp.week,
           fp.fantasypros_rank_ecr, fp.fantasypros_pos_rank
    FROM fantasypros_players fp
    WHERE fp.position = 'DST'
),
-- One row per ESPN ID, mirroring `identity` above for the same reason (see that CTE's comment).
espn_identity AS (
    SELECT espn_id, ANY_VALUE(player_id) AS player_id
    FROM draft_board
    WHERE espn_id IS NOT NULL
    GROUP BY espn_id
),
espn_resolved AS (
    -- ESPN publishes 0 for a player it has not priced (Out, IR, no role), not a projection: NULLIF
    -- keeps that 0 from counting toward num_sources or reading as a gap against Sleeper's number.
    SELECT ei.player_id, ewp.season, ewp.week, NULLIF(ewp.projected_points, 0) AS espn_points
    FROM espn_weekly_projections ewp
    JOIN espn_identity ei ON ei.espn_id = CAST(ewp.espn_id AS VARCHAR)
),
sleeper AS (
    SELECT
        identity.player_id, identity.player_name, identity.position, identity.sleeper_id,
        normalize_team(COALESCE(NULLIF(TRIM(s.team), ''), NULLIF(TRIM(sp.team), ''), identity.team))
            AS team,
        CAST(s.season AS BIGINT) AS season, s.week, s.pts_ppr, s.pts_half_ppr,
        current_week.week AS current_week
    FROM sleeper_projections s
    JOIN identity ON identity.sleeper_id = s.sleeper_id
    LEFT JOIN sleeper_players sp ON sp.player_id = s.sleeper_id
    CROSS JOIN current_week
)
SELECT
    *,
    CASE WHEN points_gap IS NOT NULL AND (sleeper_points + espn_points) != 0
         THEN points_gap / ((sleeper_points + espn_points) / 2.0) END AS points_gap_pct
FROM (
    SELECT
        *,
        (CASE WHEN sleeper_points IS NOT NULL THEN 1 ELSE 0 END)
            + (CASE WHEN espn_points IS NOT NULL THEN 1 ELSE 0 END) AS num_sources,
        CASE WHEN sleeper_points IS NOT NULL AND espn_points IS NOT NULL
             THEN ABS(sleeper_points - espn_points) END AS points_gap
    FROM (
{"    UNION ALL".join(_scoring_arm(scoring, column) for scoring, column in _SCORINGS.items())}
    )
)
"""


def register_functions(con: duckdb.DuckDBPyConnection) -> None:
    con.create_function("to_merge_name", merge_name, ["VARCHAR"], "VARCHAR")
    con.create_function("normalize_team", normalize_team, ["VARCHAR"], "VARCHAR")


_FANTASY_POSITIONS = ("QB", "RB", "WR", "TE", "K", "P", "DEF", "DST")


def unresolved_projections(con: duckdb.DuckDBPyConnection):
    """Sleeper ids with a points projection that neither the board nor the crosswalk resolved.

    Fantasy positions only: Sleeper projects every defensive player too, and a note for each would
    bury the few a lineup can actually miss.
    """
    return con.execute(
        f"""
        WITH {_identity_sql(WEEKLY_SLEEPER_ID_OVERRIDES).rstrip().rstrip(",")}
        SELECT s.sleeper_id, ANY_VALUE(s.player_name) AS player_name,
               ANY_VALUE(s.position) AS position, ANY_VALUE(s.team) AS team
        FROM sleeper_projections s
        WHERE (s.pts_ppr IS NOT NULL OR s.pts_half_ppr IS NOT NULL)
          AND s.position IN {_FANTASY_POSITIONS}
          AND s.sleeper_id NOT IN (SELECT sleeper_id FROM identity)
          AND s.sleeper_id NOT IN (SELECT sleeper_id FROM crosswalk_by_id)
        GROUP BY s.sleeper_id ORDER BY s.sleeper_id
        """
    ).df()


def report_unresolved(con: duckdb.DuckDBPyConnection) -> None:
    for row in unresolved_projections(con).itertuples():
        console.note(
            f"weekly_projections: no player for Sleeper id {row.sleeper_id} "
            f"({row.player_name}, {row.position}, {row.team}) — dropped, so he has no weekly row"
        )


def build_weekly_projections() -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    register_functions(con)

    con.execute(_build_sql())
    (count,) = con.execute("SELECT COUNT(*) FROM weekly_projections").fetchone()
    (rows,) = con.execute(
        "SELECT COUNT(*) FROM (SELECT DISTINCT player_id, season, week, scoring FROM weekly_projections)"
    ).fetchone()
    if rows != count:
        raise ValueError(
            f"weekly_projections has {count - rows:,} duplicate (player, season, week, scoring) rows; "
            "an identity or FantasyPros join fanned out"
        )
    report_unresolved(con)

    espn_total, espn_matched = con.execute("""
        SELECT
            COUNT(DISTINCT ewp.espn_id),
            COUNT(DISTINCT ewp.espn_id) FILTER (WHERE db.espn_id IS NOT NULL)
        FROM espn_weekly_projections ewp
        LEFT JOIN (SELECT DISTINCT espn_id FROM draft_board WHERE espn_id IS NOT NULL) db
            ON db.espn_id = CAST(ewp.espn_id AS VARCHAR)
    """).fetchone()
    if espn_matched < espn_total:
        console.note(
            f"weekly_projections: espn_id join coverage {espn_matched}/{espn_total} "
            f"({espn_matched / espn_total:.0%}) of espn_weekly_projections resolved to a player"
        )

    con.close()

    console.table("weekly_projections", count)


if __name__ == "__main__":
    build_weekly_projections()
