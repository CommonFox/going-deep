"""Trades that help my lineup, found for me — the trade-finder child of the trade-tool epic (#113).

Pure warehouse-to-warehouse Python/SQL — no fetch step, no network. For my team against each
opponent in both leagues, every 1-for-1, 2-for-1, 1-for-2 and 2-for-2 package of active skill
players (QB/RB/WR/TE) is scored with `trade_eval`'s machinery over every remaining week, from the
as-of week through 17, and each package's lineup change is summed as `trade_eval` defines it: the
regular-season weeks (through 14) and the playoff weeks (15 to 17) kept as two numbers.

## What is kept, marked and ranked

A package is kept when my lineup change summed over the remaining weeks is above zero, and is
marked `both_gain` when the opponent's is too. There is no other value cutoff: a lab run on
September's data scored all 137,445 Sleeper packages at week 5 unpruned in 29 seconds, so no
pruning heuristic stands between a package and the score. `1e-9` of a point stands for zero, so a
lineup that merely re-adds the same starters in a different order does not look like a gain.

`both_gain_rank` orders the both-gain packages by the smaller of the two changes, and
`best_for_me_rank` orders every kept package by my change with the opponent's shown beside it.
Ties break on the other side's change, then the player ids, so a rebuild writes the same rows.
Whether an opponent would accept is out of scope (#113).

## Padded packages collapse

A package with a third or fourth player whose removal leaves both teams' starting-lineup points in
every remaining week exactly as they were is the smaller package plus a bench player. In the lab
run, 6 of the top 8 both-gain packages were one trade padded that way, so the padded package is
dropped and the smaller one stays. The test is lineup points, not rosters: a bench player's
departure can change who is dropped and the roster-total `trade_value`, and that does not keep a
package alive.

## Rosters, limits and drops

Only each team's `active` skill players with a resolved `player_id` can be traded; a reserve
player cannot start, and an unresolved one has no projection. The roster limit is the league's
active slots less every active player who is not tradable (a kicker, a defense, an unresolved
row), but never below the number of tradable players already held, so a team over its limit
because of how the platforms count is not charged a drop it did not cause. A side over its limit
after a package drops its lowest-`trade_value` player outside the trade, as `trade_eval` does. A
player with no `trade_value` is priced 0, the replacement level.

## As-of week

Taken from `league_rosters`, whose own as-of override (`GOING_DEEP_AS_OF_WEEK`) therefore moves
this table too. An offseason `league_rosters` is empty and so is this table.
"""

import time
from itertools import combinations
from pathlib import Path

import duckdb
import pandas as pd

from src import console
from src.export.trade_inputs import espn_limits, scoring_projections, sleeper_limits
from src.gold.draft_board import _scoring_basis
from src.gold.trade_eval import (
    _LAST_REGULAR_WEEK, _after_roster, _sum_weeks, _total_value, _weekly_points,
)
from src.query import q

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

LAST_WEEK = 17
_SKILL_POSITIONS = ("QB", "RB", "WR", "TE")
_ZERO = 1e-9

# (players I give, players I get)
_SHAPES = ((1, 1), (2, 1), (1, 2), (2, 2))

_COLUMNS = [
    "league_key", "season", "week", "opponent_team_id", "opponent_team_name",
    "give_ids", "get_ids",
    "my_regular_change", "my_playoff_change", "my_trade_value_change", "my_dropped",
    "their_regular_change", "their_playoff_change", "their_trade_value_change", "their_dropped",
    "both_gain", "both_gain_rank", "best_for_me_rank",
]
_DDL = """
CREATE OR REPLACE TABLE trade_suggestions (
    league_key VARCHAR, season INTEGER, week INTEGER,
    opponent_team_id INTEGER, opponent_team_name VARCHAR,
    give_ids VARCHAR[], get_ids VARCHAR[],
    my_regular_change DOUBLE, my_playoff_change DOUBLE, my_trade_value_change DOUBLE,
    my_dropped VARCHAR[],
    their_regular_change DOUBLE, their_playoff_change DOUBLE, their_trade_value_change DOUBLE,
    their_dropped VARCHAR[],
    both_gain BOOLEAN, both_gain_rank INTEGER, best_for_me_rank INTEGER
)
"""


def _total(package: dict, side: str) -> float:
    return package[f"{side}_regular_change"] + package[f"{side}_playoff_change"]


def rank_packages(packages: list[dict]) -> list[dict]:
    """Copies of `packages` with `both_gain_rank` (None unless both-gain) and `best_for_me_rank`.

    Each package carries `give`, `get`, `both_gain` and both sides' `*_regular_change` and
    `*_playoff_change`. Both-gain ranks by the smaller of the two totals, best-for-me by mine; ties
    fall to my change, then theirs, then the ids.
    """
    ranked = [{**package, "both_gain_rank": None} for package in packages]
    ids = lambda p: (p["give"], p["get"])  # noqa: E731
    both = sorted(
        (p for p in ranked if p["both_gain"]),
        key=lambda p: (-min(_total(p, "my"), _total(p, "their")), -_total(p, "my"),
                       -_total(p, "their"), ids(p)),
    )
    for rank, package in enumerate(both, 1):
        package["both_gain_rank"] = rank
    best = sorted(
        ranked, key=lambda p: (-_total(p, "my"), -_total(p, "their"), ids(p)),
    )
    for rank, package in enumerate(best, 1):
        package["best_for_me_rank"] = rank
    return best


def _scored_side(team, gives, receives, players, projections, weeks, slots, flex, superflex):
    spec = {**team, "gives": list(gives), "drop": None, "free_agent": None}
    roster_after, dropped = _after_roster(spec, list(receives), players)
    after = _weekly_points(roster_after, players, projections, weeks, slots, flex, superflex)
    return after, dropped, _total_value(roster_after, players)


def _same_lineups(a: tuple, b: tuple) -> bool:
    return all(abs(x - y) <= _ZERO for x, y in zip(a, b))


def scan_opponent(
    mine: dict, theirs: dict, players: dict, projections: dict, weeks: list[int],
    slots: dict[str, int], flex: int, superflex: int,
) -> dict:
    """Score every package between two teams. Arguments are `trade_eval.evaluate_trade`'s.

    Returns `{"packages": [...], "counts": {...}}`. Packages are ranked (see `rank_packages`) and
    carry `give`/`get` (what I give, what I get), `my_*` and `their_*` regular/playoff change,
    `trade_value_change` and `dropped`, and `both_gain`. `counts` has `scored`, `positive`
    (helped my lineup), `collapsed` (positive but padded), `kept`, `both_gain`, `skipped` (a
    package whose roster could not be made legal) and `fill_calls`.
    """
    before = {
        name: _weekly_points(team["roster"], players, projections, weeks, slots, flex, superflex)
        for name, team in (("mine", mine), ("theirs", theirs))
    }
    before_value = {
        name: _total_value(team["roster"], players)
        for name, team in (("mine", mine), ("theirs", theirs))
    }

    scored: dict[tuple[frozenset, frozenset], tuple[tuple, tuple]] = {}
    positive: list[dict] = []
    skipped = 0
    for give_n, get_n in _SHAPES:
        for give in combinations(sorted(mine["roster"]), give_n):
            for get in combinations(sorted(theirs["roster"]), get_n):
                try:
                    my_after, my_dropped, my_value = _scored_side(
                        mine, give, get, players, projections, weeks, slots, flex, superflex)
                    their_after, their_dropped, their_value = _scored_side(
                        theirs, get, give, players, projections, weeks, slots, flex, superflex)
                except ValueError:
                    skipped += 1
                    continue
                scored[frozenset(give), frozenset(get)] = (
                    tuple(my_after[w] for w in weeks), tuple(their_after[w] for w in weeks),
                )
                package = {"give": list(give), "get": list(get), "both_gain": False}
                for side, after, dropped, value in (
                    ("my", my_after, my_dropped, my_value - before_value["mine"]),
                    ("their", their_after, their_dropped, their_value - before_value["theirs"]),
                ):
                    base = before["mine" if side == "my" else "theirs"]
                    change = {w: after[w] - base[w] for w in weeks}
                    package[f"{side}_regular_change"] = _sum_weeks(change, 1, _LAST_REGULAR_WEEK)
                    package[f"{side}_playoff_change"] = _sum_weeks(
                        change, _LAST_REGULAR_WEEK + 1, LAST_WEEK)
                    package[f"{side}_trade_value_change"] = value
                    package[f"{side}_dropped"] = dropped
                if _total(package, "my") > _ZERO:
                    package["both_gain"] = _total(package, "their") > _ZERO
                    positive.append(package)

    kept = [p for p in positive if not _padded(p, scored)]
    scored_count = len(scored) + skipped
    return {
        "packages": rank_packages(kept),
        "counts": {
            "scored": scored_count, "positive": len(positive),
            "collapsed": len(positive) - len(kept), "kept": len(kept),
            "both_gain": sum(1 for p in kept if p["both_gain"]), "skipped": skipped,
            # Two sides, one fill per remaining week, plus each side's own before lineups.
            "fill_calls": 2 * len(weeks) * (scored_count + 1),
        },
    }


def _padded(package: dict, scored: dict) -> bool:
    """True when dropping one player from a 3- or 4-player package leaves both lineups as they were."""
    give, get = package["give"], package["get"]
    mine, theirs = scored[frozenset(give), frozenset(get)]
    smaller = [(frozenset(give) - {x}, frozenset(get)) for x in give if len(give) > 1]
    smaller += [(frozenset(give), frozenset(get) - {x}) for x in get if len(get) > 1]
    for key in smaller:
        if key in scored:
            their_mine, their_theirs = scored[key]
            if _same_lineups(mine, their_mine) and _same_lineups(theirs, their_theirs):
                return True
    return False


def _team(rosters: pd.DataFrame, trade_values: dict, active_slots: int) -> tuple[dict, dict]:
    """`(team, players)` for one team's `league_rosters` rows."""
    active = rosters[rosters["status"] == "active"]
    tradable = active[active["position"].isin(_SKILL_POSITIONS) & active["player_id"].notna()]
    ids = sorted(tradable["player_id"])
    limit = max(active_slots - (len(active) - len(tradable)), len(ids))
    players = {
        row.player_id: {"position": row.position, "trade_value": trade_values.get(row.player_id, 0.0)}
        for row in tradable.itertuples()
    }
    return {"roster": ids, "limit": limit}, players


def suggestions_for_league(
    rosters: pd.DataFrame, projections: pd.DataFrame, trade_values: pd.DataFrame,
    active_slots: int, slots: dict[str, int], flex: int, superflex: int, as_of_week: int,
) -> tuple[pd.DataFrame, dict]:
    """Every kept package between my team and each opponent in one league, and the scan's counts.

    `rosters` is the league's `league_rosters` rows (`team_id`, `team_name`, `is_mine`,
    `player_id`, `position`, `status`), `projections` is `(player_id, week, points)` in the
    league's scoring basis, `trade_values` is `(player_id, trade_value)` and `active_slots` the
    league's active roster size. Columns follow `_COLUMNS` less the league, season and week the
    caller adds. `counts` sums the opponents' counts and adds `seconds`.
    """
    mine_rows = rosters[rosters["is_mine"]]
    if mine_rows.empty:
        raise ValueError("league_rosters has no row for my team (is_mine) in this league")
    my_team_id = int(mine_rows["team_id"].iloc[0])

    weeks = list(range(as_of_week, LAST_WEEK + 1))
    value_of = {
        row.player_id: float(row.trade_value)
        for row in trade_values.itertuples() if pd.notna(row.trade_value)
    }
    points: dict[str, dict[str, float]] = {}
    for row in projections.itertuples():
        if pd.notna(row.points) and as_of_week <= int(row.week) <= LAST_WEEK:
            points.setdefault(row.player_id, {})[str(int(row.week))] = float(row.points)

    mine, my_players = _team(rosters[rosters["team_id"] == my_team_id], value_of, active_slots)
    started = time.perf_counter()
    totals: dict[str, int] = {}
    rows = []
    for team_id, team_rows in rosters[rosters["team_id"] != my_team_id].groupby("team_id", sort=True):
        theirs, their_players = _team(team_rows, value_of, active_slots)
        result = scan_opponent(
            mine, theirs, {**my_players, **their_players}, points, weeks, slots, flex, superflex,
        )
        for key, value in result["counts"].items():
            totals[key] = totals.get(key, 0) + value
        name = team_rows["team_name"].iloc[0]
        for package in result["packages"]:
            rows.append({
                "opponent_team_id": int(team_id), "opponent_team_name": name,
                "give_ids": package["give"], "get_ids": package["get"],
                **{k: package[k] for k in _COLUMNS[7:15]},
                "both_gain": package["both_gain"], "both_gain_rank": package["both_gain_rank"],
                "best_for_me_rank": package["best_for_me_rank"],
            })
    totals["seconds"] = time.perf_counter() - started
    frame = pd.DataFrame(rows, columns=[c for c in _COLUMNS if c not in ("league_key", "season", "week")])
    if not frame.empty:
        frame["both_gain_rank"] = frame["both_gain_rank"].astype("Int64")
    return frame, totals


def _write_table(frame: pd.DataFrame) -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    con.execute(_DDL)
    con.execute("INSERT INTO trade_suggestions SELECT * FROM frame")
    con.close()


def build_trade_suggestions() -> None:
    rosters = q(
        "SELECT league_key, season, week, team_id, team_name, is_mine, player_id, position, status "
        "FROM league_rosters"
    )
    frames = []
    if rosters.empty:
        console.note(
            "trade_suggestions: league_rosters is empty (outside the regular season); writing an "
            "empty table. Set GOING_DEEP_AS_OF_WEEK and rebuild league_rosters to scan."
        )
    settings = q("SELECT * FROM league_settings")
    active_slots = {
        "sleeper": lambda: sleeper_limits(q("SELECT * FROM sleeper_league").iloc[0])["active_slots"],
        "espn": lambda: espn_limits(q("SELECT * FROM espn_league").iloc[0])["active_slots"],
    }
    for _, league in settings.iterrows():
        league_key, season = league["league_key"], int(league["season"])
        league_rosters = rosters[rosters["league_key"] == league_key]
        if league_rosters.empty:
            continue
        week = int(league_rosters["week"].iloc[0])
        projections = q(
            "SELECT player_id, week, sleeper_points AS points FROM weekly_projections "
            "WHERE season = ? AND scoring = ? AND week BETWEEN ? AND ? "
            "AND sleeper_points IS NOT NULL",
            [season, _scoring_basis(league), week, LAST_WEEK],
        ).drop_duplicates(["player_id", "week"])
        # The calculator drops a reported Out/IR player's as-of week; the scan must score the same.
        injuries = q(
            "SELECT player_id, injury_status, reported FROM player_injury_status "
            "WHERE league_key = ? AND season = ? AND week = ?", [league_key, season, week],
        )
        projections = scoring_projections(projections, injuries, week)
        trade_values = q(
            "SELECT player_id, trade_value FROM trade_value WHERE league_key = ? AND season = ?",
            [league_key, season],
        )
        slots = {p: int(league[f"{p.lower()}_slots"]) for p in _SKILL_POSITIONS}
        frame, counts = suggestions_for_league(
            league_rosters, projections, trade_values, active_slots[league_key](), slots,
            int(league["flex_slots"]), int(league["superflex_slots"]), week,
        )
        console.note(
            f"trade_suggestions {league_key}: scored {counts['scored']:,} packages "
            f"({counts['fill_calls']:,} lineup fills) in {counts['seconds']:.1f}s; "
            f"{counts['positive']:,} helped my lineup, {counts['collapsed']:,} collapsed as padded, "
            f"{counts['kept']:,} kept, {counts['both_gain']:,} both-gain"
        )
        frame.insert(0, "week", week)
        frame.insert(0, "season", season)
        frame.insert(0, "league_key", league_key)
        frames.append(frame)

    result = (
        pd.concat(frames, ignore_index=True) if frames
        else pd.DataFrame(columns=_COLUMNS)
    )
    _write_table(result)
    console.table("trade_suggestions", len(result))


if __name__ == "__main__":
    build_trade_suggestions()
