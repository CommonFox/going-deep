"""Shaping `weekly_stats` and its companions into the Stats explorer's season files — the
stats-explorer part of the going-deep page plan.

Pure, like the rest of `src/export/` apart from `build.py`: already-queried frames in, one row per
player-season or team-season out. The runnable edge selects, joins the id crosswalk and writes.

## Why season actuals are computed here and not read from `player_weighted_baselines`

That table is a lookback keyed by *target* season with recency weights — what a player is expected
to do next year — so it has no row for "what he did in 2022". Role figures (snap, target and
air-yards share, WOPR) are therefore aggregated from `weekly_stats` and `snap_counts` directly.
Share columns are the mean over the weeks that carry a value, the same rule the baselines use, so
a week the source left blank neither counts as zero nor shrinks the mean.

## Team defense is not read from `defense_vs_position`

That table is walk-forward: each row excludes the game it describes. Its latest row for a season
omits the season's last game, which is wrong for a season total. Points allowed per game is
rebuilt from the opposing offense's `weekly_stats` rows in all three scoring bases.
"""

import pandas as pd

FIRST_SEASON = 2018  # PFR advanced stats start here; earlier seasons would have empty columns.
SKILL_POSITIONS = ("QB", "RB", "WR", "TE")
_POSITION_KEYS = {"QB": "qb", "RB": "rb", "WR": "wr", "TE": "te"}

# Per-game volume that counts as a regular starter at the position, and the games floor that stops
# a one-week cameo from qualifying on a single big day. Rates, not season totals, so the rule
# works the same in week 4 of a live season as after week 18.
_MIN_GAMES = 3
_MIN_QB_ATTEMPTS_PG = 15
_MIN_RB_OPPORTUNITIES_PG = 8  # carries + targets
_MIN_PASS_CATCHER_TARGETS_PG = 3


def qualifies(position: str, games: int, attempts: float, carries: float, targets: float) -> bool:
    """Whether a player-season clears the qualifying minimum. Boundaries are inclusive."""
    if games < _MIN_GAMES:
        return False
    if position == "QB":
        return attempts / games >= _MIN_QB_ATTEMPTS_PG
    if position == "RB":
        return (carries + targets) / games >= _MIN_RB_OPPORTUNITIES_PG
    return targets / games >= _MIN_PASS_CATCHER_TARGETS_PG


def _ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    """Null, never NaN-from-inf or an error, where the denominator is zero."""
    return numerator / denominator.where(denominator != 0)


def _sum(group, column: str) -> pd.Series:
    # min_count=1 so a column that is null for every week (EPA for a tight end who never threw)
    # stays null rather than becoming a misleading 0.
    return group[column].sum(min_count=1)


def _finish(frame: pd.DataFrame) -> pd.DataFrame:
    """Floats rounded to three places: smaller files, and no float noise to break byte-identical
    re-exports."""
    return frame.round(3).reset_index(drop=True)


def player_season_frame(
    weekly: pd.DataFrame,
    snaps: pd.DataFrame,
    ngs: pd.DataFrame,
    pfr: pd.DataFrame,
    bio: pd.DataFrame,
) -> pd.DataFrame:
    """One row per (player_id, season) for QB/RB/WR/TE regular-season play.

    `snaps` has one row per player-game (player_id, season, offense_snaps, offense_pct); `ngs` and
    `pfr` one row per player-season with the columns the edge aliases; `bio` one row per player.
    """
    regular = weekly[
        (weekly["season_type"] == "REG") & weekly["position"].isin(SKILL_POSITIONS)
    ].sort_values(["player_id", "season", "week"])
    group = regular.groupby(["player_id", "season"], sort=True)

    out = pd.DataFrame({
        "player_name": group["player_display_name"].last(),
        "position": group["position"].last(),
        "team": group["team"].last(),
        "games": group.size(),
    })
    for column in (
        "attempts", "completions", "passing_yards", "passing_tds", "passing_interceptions",
        "sacks_suffered", "passing_air_yards", "passing_first_downs", "passing_epa",
        "carries", "rushing_yards", "rushing_tds", "rushing_fumbles_lost", "rushing_first_downs",
        "rushing_epa", "receptions", "targets", "receiving_yards", "receiving_tds",
        "receiving_air_yards", "receiving_yards_after_catch", "receiving_first_downs",
        "receiving_epa", "fantasy_points", "fantasy_points_ppr",
    ):
        out[column] = _sum(group, column)
    for column in ("target_share", "air_yards_share", "wopr"):
        out[column] = group[column].mean()
    out = out.reset_index()

    out["fp_std"] = out["fantasy_points"]
    out["fp_ppr"] = out["fantasy_points_ppr"]
    out["fp_half"] = (out["fp_std"] + out["fp_ppr"]) / 2
    for basis in ("std", "half", "ppr"):
        out[f"ppg_{basis}"] = _ratio(out[f"fp_{basis}"], out["games"])

    out["touches"] = out["carries"] + out["receptions"]
    out["total_tds"] = out["passing_tds"] + out["rushing_tds"] + out["receiving_tds"]
    out["targets_pg"] = _ratio(out["targets"], out["games"])
    out["carries_pg"] = _ratio(out["carries"], out["games"])
    out["touches_pg"] = _ratio(out["touches"], out["games"])
    out["pass_att_pg"] = _ratio(out["attempts"], out["games"])

    out["catch_pct"] = _ratio(out["receptions"], out["targets"])
    out["yards_per_rec"] = _ratio(out["receiving_yards"], out["receptions"])
    out["yards_per_target"] = _ratio(out["receiving_yards"], out["targets"])
    out["adot"] = _ratio(out["receiving_air_yards"], out["targets"])
    out["racr"] = _ratio(out["receiving_yards"], out["receiving_air_yards"])
    out["yards_per_carry"] = _ratio(out["rushing_yards"], out["carries"])
    out["comp_pct"] = _ratio(out["completions"], out["attempts"])
    out["yards_per_att"] = _ratio(out["passing_yards"], out["attempts"])
    out["int_pct"] = _ratio(out["passing_interceptions"], out["attempts"])
    out["pacr"] = _ratio(out["passing_yards"], out["passing_air_yards"])

    snap_totals = snaps.groupby(["player_id", "season"]).agg(
        offense_snaps=("offense_snaps", "sum"), snap_share=("offense_pct", "mean"),
    ).reset_index()
    out = out.merge(snap_totals, on=["player_id", "season"], how="left")
    out = out.merge(ngs.rename(columns={"ngs_cpoe": "cpoe"}), on=["player_id", "season"], how="left")
    out = out.merge(
        pfr.rename(columns={
            "pfr_drops": "drops", "pfr_rec_broken_tackles": "rec_broken_tackles",
            "pfr_rush_broken_tackles": "rush_broken_tackles",
            "pfr_rush_yac_per_att": "rush_yac_per_att", "pfr_pressure_pct": "pressure_pct",
            "pfr_bad_throw_pct": "bad_throw_pct",
        }),
        on=["player_id", "season"], how="left",
    )

    bio = bio.rename(columns={"college_name": "college"})
    out = out.merge(bio, on="player_id", how="left")
    september_first = pd.to_datetime(out["season"].astype(int).astype(str) + "-09-01")
    out["age"] = ((september_first - pd.to_datetime(out["birth_date"], errors="coerce")).dt.days / 365.25).round(1)
    out["experience"] = out["season"] - out["rookie_season"]

    out["qualifies"] = [
        qualifies(row.position, row.games, row.attempts, row.carries, row.targets)
        for row in out.itertuples()
    ]

    out = out.rename(columns={
        "passing_yards": "pass_yards", "passing_tds": "pass_tds", "passing_interceptions": "ints",
        "sacks_suffered": "sacks", "passing_air_yards": "pass_air_yards",
        "passing_first_downs": "pass_first_downs", "rushing_yards": "rush_yards",
        "rushing_tds": "rush_tds", "rushing_first_downs": "rush_first_downs",
        "rushing_fumbles_lost": "rush_fumbles_lost",
        "receiving_yards": "rec_yards", "receiving_tds": "rec_tds",
        "receiving_air_yards": "rec_air_yards", "receiving_yards_after_catch": "rec_yac",
        "receiving_first_downs": "rec_first_downs",
    })
    columns = [
        "player_id", "player_name", "position", "team", "season", "games", "qualifies",
        "fp_std", "fp_half", "fp_ppr", "ppg_std", "ppg_half", "ppg_ppr", "total_tds",
        "offense_snaps", "snap_share", "targets", "carries", "touches", "targets_pg",
        "carries_pg", "touches_pg", "pass_att_pg", "target_share", "air_yards_share", "wopr",
        "passing_epa", "rushing_epa", "receiving_epa", "cpoe", "rush_yoe_per_att",
        "yac_above_exp", "separation", "racr", "pacr",
        "receptions", "rec_yards", "rec_tds", "catch_pct", "yards_per_rec", "yards_per_target",
        "rec_air_yards", "rec_yac", "rec_first_downs", "adot", "drops", "rec_broken_tackles",
        "rush_yards", "rush_tds", "yards_per_carry", "rush_first_downs", "rush_fumbles_lost",
        "rush_broken_tackles", "rush_yac_per_att",
        "completions", "attempts", "comp_pct", "pass_yards", "pass_tds", "ints", "sacks",
        "yards_per_att", "int_pct", "pass_air_yards", "pass_first_downs", "pressure_pct",
        "bad_throw_pct", "time_to_throw",
        "age", "height", "weight", "college", "draft_year", "draft_round", "draft_pick",
        "experience",
    ]
    return _finish(out[columns])


def team_offense_frame(
    weekly: pd.DataFrame, line_grades: pd.DataFrame, skill_grades: pd.DataFrame,
) -> pd.DataFrame:
    """One row per (team, season): offense totals and rates from every player on the team, joined
    with the offensive-line and skill-position grades."""
    regular = weekly[(weekly["season_type"] == "REG") & weekly["team"].notna()]
    group = regular.groupby(["team", "season"], sort=True)
    out = pd.DataFrame({"games": group["week"].nunique()})
    for source, name in (
        ("attempts", "pass_att"), ("passing_yards", "pass_yards"), ("passing_tds", "pass_tds"),
        ("passing_interceptions", "ints"), ("sacks_suffered", "sacks"), ("carries", "rush_att"),
        ("rushing_yards", "rush_yards"), ("rushing_tds", "rush_tds"),
        ("passing_epa", "pass_epa"), ("rushing_epa", "rush_epa"),
    ):
        out[name] = _sum(group, source)
    out = out.reset_index()

    out["pass_rate"] = _ratio(out["pass_att"], out["pass_att"] + out["rush_att"])
    out["yards_per_att"] = _ratio(out["pass_yards"], out["pass_att"])
    out["yards_per_carry"] = _ratio(out["rush_yards"], out["rush_att"])
    for name in ("pass_yards", "rush_yards", "pass_tds", "rush_tds"):
        out[f"{name}_pg"] = _ratio(out[name], out["games"])

    out = out.merge(line_grades, on=["team", "season"], how="left")
    for position, key, columns in (
        ("WR", "wr", {"separation": "wr_separation", "yac_over_expected": "wr_yac_over_exp"}),
        ("TE", "te", {"separation": "te_separation", "yac_over_expected": "te_yac_over_exp"}),
        ("RB", "rb", {"rush_yards_over_expected_per_att": "rb_yoe_per_att"}),
    ):
        picked = skill_grades[skill_grades["position"] == position][
            ["team", "season", "grade", *columns]
        ].rename(columns={"grade": f"{key}_grade", **columns})
        out = out.merge(picked, on=["team", "season"], how="left")

    return _finish(out[[
        "team", "season", "games", "pass_att", "pass_yards", "pass_tds", "ints", "sacks",
        "rush_att", "rush_yards", "rush_tds", "pass_rate", "yards_per_att", "yards_per_carry",
        "pass_epa", "rush_epa", "pass_yards_pg", "rush_yards_pg", "pass_tds_pg", "rush_tds_pg",
        "pass_block_grade", "run_block_grade", "ol_grade", "pressure_rate_allowed",
        "run_block_ybc_per_att", "wr_grade", "te_grade", "rb_grade", "wr_separation",
        "wr_yac_over_exp", "te_separation", "te_yac_over_exp", "rb_yoe_per_att",
    ]])


def team_defense_frame(weekly: pd.DataFrame) -> pd.DataFrame:
    """One row per (defense team, season): fantasy points allowed per game by position in each
    scoring basis, yards and touchdowns allowed, and the defense's own sacks and takeaways."""
    regular = weekly[(weekly["season_type"] == "REG") & weekly["team"].notna()]
    faced = regular[regular["opponent_team"].notna()]
    games = faced.groupby(["opponent_team", "season"])["week"].nunique().rename("games")
    out = games.reset_index().rename(columns={"opponent_team": "team"})

    for position, key in _POSITION_KEYS.items():
        points = (
            faced[faced["position"] == position]
            .groupby(["opponent_team", "season"])[["fantasy_points", "fantasy_points_ppr"]]
            .sum()
            .reset_index()
            .rename(columns={"opponent_team": "team"})
        )
        out = out.merge(points, on=["team", "season"], how="left").fillna(
            {"fantasy_points": 0.0, "fantasy_points_ppr": 0.0}
        )
        out[f"{key}_ppg_std"] = out["fantasy_points"] / out["games"]
        out[f"{key}_ppg_ppr"] = out["fantasy_points_ppr"] / out["games"]
        out[f"{key}_ppg_half"] = (out[f"{key}_ppg_std"] + out[f"{key}_ppg_ppr"]) / 2
        out = out.drop(columns=["fantasy_points", "fantasy_points_ppr"])

    allowed = faced.groupby(["opponent_team", "season"])[
        ["passing_yards", "rushing_yards", "passing_tds", "rushing_tds"]
    ].sum().reset_index().rename(columns={
        "opponent_team": "team", "passing_tds": "pass_tds_allowed",
        "rushing_tds": "rush_tds_allowed",
    })
    out = out.merge(allowed, on=["team", "season"], how="left")
    out["pass_yards_allowed_pg"] = out["passing_yards"] / out["games"]
    out["rush_yards_allowed_pg"] = out["rushing_yards"] / out["games"]

    own = regular.groupby(["team", "season"])[[
        "def_interceptions", "def_sacks", "def_qb_hits", "def_tackles_for_loss",
        "def_fumbles_forced", "def_pass_defended", "def_tds",
    ]].sum().reset_index().rename(columns={
        "def_interceptions": "takeaway_ints", "def_sacks": "sacks", "def_qb_hits": "qb_hits",
        "def_tackles_for_loss": "tackles_for_loss", "def_fumbles_forced": "forced_fumbles",
        "def_pass_defended": "passes_defended", "def_tds": "defensive_tds",
    })
    out = out.merge(own, on=["team", "season"], how="left")

    return _finish(out[[
        "team", "season", "games",
        *[f"{key}_ppg_{basis}" for key in _POSITION_KEYS.values() for basis in ("std", "half", "ppr")],
        "pass_yards_allowed_pg", "rush_yards_allowed_pg", "pass_tds_allowed", "rush_tds_allowed",
        "takeaway_ints", "sacks", "qb_hits", "tackles_for_loss", "forced_fumbles",
        "passes_defended", "defensive_tds",
    ]])
