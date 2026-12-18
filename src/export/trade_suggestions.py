"""The `trade_suggestions` export payload — the trade-finder child of the trade-tool epic (#113).

Pure: the gold `trade_suggestions` rows for one (league_key, season, week) in, a JSON-ready dict
out. `src/export/build.py` is the edge that reads the warehouse and writes the file.

Each opponent carries two lists, `both_gain` (ranked by the smaller of the two changes) and
`best_for_me` (ranked by my change), with `both_gain_total` and `best_for_me_total` counting every
kept package so the page can say how many were left out. Every list is the top-ranked prefix, cut
at one `depth` shared by all lists: the largest depth whose gzipped file fits the export payload
budget. Nothing is cut by value. Changes are rounded to two decimals, which is finer than a
projection is accurate and keeps the file inside the budget at a useful depth.

A package is `give` (what I give) and `get` (what I get) with `mine` and `theirs` holding that
side's `regular_change` (weeks through 14), `playoff_change` (15 to 17), `trade_value_change` (the
roster total, drops included) and the `dropped` player ids.
"""

import json

import pandas as pd

from src.export.trade_inputs import MAX_GZIP_BYTES, check_budget


def _side(row: pd.Series, side: str) -> dict:
    return {
        "regular_change": round(float(row[f"{side}_regular_change"]), 2),
        "playoff_change": round(float(row[f"{side}_playoff_change"]), 2),
        "trade_value_change": round(float(row[f"{side}_trade_value_change"]), 2),
        "dropped": [str(player_id) for player_id in row[f"{side}_dropped"]],
    }


def _package(row: pd.Series, rank: int) -> dict:
    return {
        "rank": rank,
        "give": [str(player_id) for player_id in row["give_ids"]],
        "get": [str(player_id) for player_id in row["get_ids"]],
        "mine": _side(row, "my"),
        "theirs": _side(row, "their"),
    }


def payload_at_depth(league_key: str, season: int, week: int, frame: pd.DataFrame, depth: int) -> dict:
    """The file holding each opponent's top `depth` packages in each list."""
    opponents = []
    for team_id, rows in frame.groupby("opponent_team_id", sort=True):
        both = rows[rows["both_gain_rank"].notna()].sort_values("both_gain_rank")
        best = rows.sort_values("best_for_me_rank")
        opponents.append({
            "team_id": int(team_id),
            "team_name": rows["opponent_team_name"].iloc[0],
            "both_gain_total": len(both),
            "best_for_me_total": len(best),
            "both_gain": [_package(row, int(row["both_gain_rank"])) for _, row in both.head(depth).iterrows()],
            "best_for_me": [_package(row, int(row["best_for_me_rank"])) for _, row in best.head(depth).iterrows()],
        })
    return {
        "league_key": league_key, "season": season, "week": week, "depth": depth,
        "opponents": opponents,
    }


def render(payload: dict) -> str:
    """The file's text; the same one the budget is measured on."""
    return json.dumps(payload, indent=2, sort_keys=True)


def trade_suggestions_payload(
    league_key: str, season: int, week: int, frame: pd.DataFrame,
    max_gzip_bytes: int = MAX_GZIP_BYTES,
) -> dict:
    """The deepest file for (league, season, week) that fits `max_gzip_bytes` gzipped.

    Raises `ValueError` when even one package per list does not fit.
    """
    deepest = int(frame.groupby("opponent_team_id").size().max()) if len(frame) else 0
    fits = lambda depth: _fits(  # noqa: E731
        render(payload_at_depth(league_key, season, week, frame, depth)), max_gzip_bytes
    )
    if deepest and not fits(1):
        raise ValueError(
            f"trade_suggestions {league_key} {season}-{week} does not fit the "
            f"{max_gzip_bytes:,} byte budget even at one package per list"
        )
    low, high = (1, deepest) if deepest else (0, 0)
    while low < high:
        middle = (low + high + 1) // 2
        if fits(middle):
            low = middle
        else:
            high = middle - 1
    return payload_at_depth(league_key, season, week, frame, low)


def _fits(text: str, max_gzip_bytes: int) -> bool:
    try:
        check_budget("trade_suggestions", text, max_gzip_bytes)
    except ValueError:
        return False
    return True
