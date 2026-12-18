"""Build `player_injury_status`: one injury label per (league_key, season, week, player_id), so
a blank number on any page can say why — Out, IR, Questionable — instead of showing a dash.

Pure warehouse-to-warehouse SQL — no fetch step, no network. Built from `sleeper_players`
(Sleeper's own `injury_status`), `espn_player_ownership` (ESPN's `player.injuryStatus`) and
`injuries` (the nflverse weekly report), with `draft_board`/`ids` as the identity crosswalk.

## Which source wins

Each league reads its own platform first (the Sleeper league: Sleeper, then ESPN; the ESPN league:
ESPN, then Sleeper), then the nflverse report for the current week. Both platforms report the same
real-world status, so a player only one of them labels is still labelled in both leagues. The
nflverse report is only a fallback: it is a once-a-week practice report, where the platforms
update daily (ESPN labelled 5 of 144 rostered players through nflverse alone).

## Weeks

Sleeper and ESPN know only *now*. Their status therefore covers the current week through week 17;
a week before the current one reads that week's own nflverse report, the latest `date_modified`
winning (a Wednesday DNP and a Friday full practice are separate rows). A week outside both has no
row, which a consumer reads as "no status", never as an Out player. `reported` is true only where
the label is a report for that very week (the current week, and past weeks' own reports): later
weeks carry it as a badge, but scoring must not read it as news about them.

## Labels

One set across every source: `Out`, `IR`, `PUP`, `Suspended`, `Doubtful`, `Questionable`.
INJURY_RESERVE becomes IR, SUSPENSION and Sus become Suspended, and COV becomes Out. ESPN's
`ACTIVE` and Sleeper's `NA` (non-active roster slot, not an injury) are no status at all, so they
never mask a real report from the next source. `UNAVAILABLE` below is the subset that means the
player will not play; the frontend twin is `frontend/src/lib/injuryStatus.tsx`.

## Identity

A Sleeper player resolves through `draft_board.sleeper_id`, then his own `gsis_id`, then the `ids`
crosswalk; an ESPN player through `draft_board.espn_id`, then `ids`. A player resolving nowhere has
no row — a free agent nobody ever priced, for whom there is no `player_id` to attach a label to.
"""

from pathlib import Path

import duckdb

from src import console

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

LAST_WEEK = 17

# The labels meaning the player will not play: a zero for them is a fact, not a missing number.
UNAVAILABLE = ("Out", "IR", "PUP", "Suspended")


def _label(expression: str) -> str:
    return f"""CASE UPPER(TRIM({expression}))
        WHEN 'OUT' THEN 'Out' WHEN 'COV' THEN 'Out'
        WHEN 'IR' THEN 'IR' WHEN 'INJURY_RESERVE' THEN 'IR'
        WHEN 'PUP' THEN 'PUP'
        WHEN 'SUS' THEN 'Suspended' WHEN 'SUSPENSION' THEN 'Suspended'
        WHEN 'DOUBTFUL' THEN 'Doubtful'
        WHEN 'QUESTIONABLE' THEN 'Questionable'
    END"""


_BUILD_SQL = f"""
CREATE OR REPLACE TABLE player_injury_status AS
WITH current_week AS (
    SELECT CAST(season AS BIGINT) AS season, CAST(week AS BIGINT) AS week FROM sleeper_nfl_state
),
leagues AS (
    SELECT DISTINCT league_key FROM league_settings
),
board_sleeper AS (
    SELECT sleeper_id, ANY_VALUE(player_id) AS player_id
    FROM draft_board WHERE sleeper_id IS NOT NULL GROUP BY sleeper_id
),
board_espn AS (
    SELECT espn_id, ANY_VALUE(player_id) AS player_id
    FROM draft_board WHERE espn_id IS NOT NULL GROUP BY espn_id
),
ids_sleeper AS (
    SELECT CAST(CAST(sleeper_id AS BIGINT) AS VARCHAR) AS sleeper_id, ANY_VALUE(gsis_id) AS player_id
    FROM ids WHERE sleeper_id IS NOT NULL AND gsis_id IS NOT NULL GROUP BY 1
),
ids_espn AS (
    SELECT CAST(CAST(espn_id AS BIGINT) AS VARCHAR) AS espn_id, ANY_VALUE(gsis_id) AS player_id
    FROM ids WHERE espn_id IS NOT NULL AND gsis_id IS NOT NULL GROUP BY 1
),
sleeper_live AS (
    SELECT
        COALESCE(bs.player_id, sp.gsis_id, i.player_id) AS player_id,
        {_label("sp.injury_status")} AS status, 'sleeper' AS source
    FROM sleeper_players sp
    LEFT JOIN board_sleeper bs ON bs.sleeper_id = sp.player_id
    LEFT JOIN ids_sleeper i ON i.sleeper_id = sp.player_id
),
espn_live AS (
    SELECT
        COALESCE(be.player_id, i.player_id) AS player_id,
        {_label('eo."player.injuryStatus"')} AS status, 'espn' AS source
    FROM espn_player_ownership eo
    LEFT JOIN board_espn be ON be.espn_id = CAST(eo.id AS VARCHAR)
    LEFT JOIN ids_espn i ON i.espn_id = CAST(eo.id AS VARCHAR)
),
nflverse AS (
    SELECT season, week, player_id, status FROM (
        SELECT
            CAST(season AS BIGINT) AS season, CAST(week AS BIGINT) AS week,
            gsis_id AS player_id, {_label("report_status")} AS status
        FROM injuries
        QUALIFY ROW_NUMBER() OVER (
            PARTITION BY season, week, gsis_id ORDER BY date_modified DESC
        ) = 1
    ) WHERE status IS NOT NULL AND player_id IS NOT NULL
),
live_candidates AS (
    SELECT l.league_key, s.player_id, s.status, s.source,
           CASE WHEN l.league_key = 'sleeper' THEN 1 ELSE 2 END AS priority
    FROM sleeper_live s CROSS JOIN leagues l
    UNION ALL
    SELECT l.league_key, e.player_id, e.status, e.source,
           CASE WHEN l.league_key = 'espn' THEN 1 ELSE 2 END
    FROM espn_live e CROSS JOIN leagues l
    UNION ALL
    SELECT l.league_key, n.player_id, n.status, 'nflverse', 3
    FROM nflverse n JOIN current_week cw ON n.season = cw.season AND n.week = cw.week
    CROSS JOIN leagues l
),
live AS (
    SELECT league_key, player_id, status, source
    FROM live_candidates
    WHERE status IS NOT NULL AND player_id IS NOT NULL
    QUALIFY ROW_NUMBER() OVER (PARTITION BY league_key, player_id ORDER BY priority) = 1
)
SELECT live.league_key, cw.season, w.week, live.player_id,
       live.status AS injury_status, live.source AS injury_status_source,
       w.week = cw.week AS reported
FROM live
CROSS JOIN current_week cw
CROSS JOIN generate_series(1, {LAST_WEEK}) AS w(week)
WHERE w.week >= cw.week
UNION ALL
SELECT l.league_key, n.season, n.week, n.player_id, n.status, 'nflverse', TRUE
FROM nflverse n
JOIN current_week cw ON n.season = cw.season AND n.week < cw.week
CROSS JOIN leagues l
"""


def _build_sql() -> str:
    return _BUILD_SQL


def build_player_injury_status() -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    con.execute(_build_sql())
    (count,) = con.execute("SELECT COUNT(*) FROM player_injury_status").fetchone()
    con.close()
    console.table("player_injury_status", count)


if __name__ == "__main__":
    build_player_injury_status()
