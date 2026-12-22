"""Shaping `waiver_pairs` for the Waiver page — GOD-54's waiver add/drop pairs.

Pure: a frame in, a frame out. `waiver_pairs` pairs every roster player with every free agent in a
league, which is far more rows than a browser should download. The page needs, for each free
agent, only the few drops that raise the lineup the most, so that is all this keeps.
"""

import pandas as pd

KEPT_COLUMNS = [
    "league_key", "season", "week",
    "add_player_id", "add_player_name", "add_position",
    "drop_player_id", "drop_player_name", "drop_position",
    "drop_points_over_replacement", "drop_injury_status",
    "baseline_lineup_points", "swapped_lineup_points", "net_lineup_gain",
]


def best_drops(pairs: pd.DataFrame, per_add: int = 3) -> pd.DataFrame:
    """The `per_add` highest-`net_lineup_gain` drops for each (league, free agent), numbered from 1
    in `drop_rank`.

    A pair with no `net_lineup_gain` is dropped: it means the free agent had no weekly points to
    seat, and shipping it would read as a zero gain. Ties go to the more droppable player (lower
    `drop_points_over_replacement`, unpriced last), then to the name, so the output is the same on
    every run.
    """
    simulated = pairs[pairs["net_lineup_gain"].notna()].copy()
    simulated["_por"] = simulated["drop_points_over_replacement"].fillna(float("inf"))
    ordered = simulated.sort_values(
        ["league_key", "season", "week", "add_player_id", "net_lineup_gain", "_por", "drop_player_name"],
        ascending=[True, True, True, True, False, True, True], kind="stable",
    )
    group = ["league_key", "season", "week", "add_player_id"]
    ordered["drop_rank"] = ordered.groupby(group, sort=False).cumcount() + 1
    kept = ordered[ordered["drop_rank"] <= per_add]
    return kept[KEPT_COLUMNS + ["drop_rank"]].reset_index(drop=True)
