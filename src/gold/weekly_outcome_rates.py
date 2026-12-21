"""Build `weekly_outcome_rates`: how wide a player's weekly scoring distribution actually is, not
just its middle — issue #122, under the weekly player context epic (#108).

Pure warehouse-to-warehouse Python/SQL — no fetch step, no network. Scored game history comes from
`weekly_stats` and `league_settings` through `league_scoring`'s `league_points`. Scheduled target
weeks come from `weekly_projections`, `draft_board` and `game_environment`; played historical games
remain available too. One row per (league_key, player_id, season, week) for QB/RB/WR/TE — the same scope
`defense_vs_position` and `points_over_replacement` settle on for the same reason: `league_settings`
prices no kicking, and DST has no per-player row to describe.

`league_settings` carries one row per league (its *current* season's rules), not one per historical
season, so — exactly as `defense_vs_position` already does — every league rescoring here applies
today's coefficients to every season of `weekly_stats`, rather than each league only rescoring the
seasons it has actually run.

## Two different things, two different columns, per CONTEXT.md's Ceiling rate / Floor entries

- **`ceiling_rate` / `floor_rate`**: how often a player's own score cleared or missed a *positional*
  threshold — a fact about him relative to his position's population that week. Never named "boom
  rate" / "bust rate"; those are spoken for by `boom_bust.py`'s season-scale, draft-price-relative
  buckets, which is the reason #119 carved this pair of terms out separately.
- **`median` / `floor` / `ceiling`**: the player's *own* 50th/10th/90th percentile, read directly
  from his own game log — the weekly-grain sibling of `inhouse_projections`' `ppg_p10`/`ppg_p90`,
  fit there under the pinball loss; empirical here, because a season's worth of weekly rows is too
  thin a sample to fit a model against.

## Thresholds are derived, never hardcoded, and as-of-week on both sides

`position_ceiling_threshold` / `position_floor_threshold` are the `_CEILING_PERCENTILE` /
`_FLOOR_PERCENTILE` points of every QB/RB/WR/TE's own per-game score at that position, in that
league's scoring, pooled across every team — not one fixed point total, which `boom_bust.py`'s
`finish_tier` already makes the same argument against doing with a hardcoded round number. 80/20 is
a round split roughly matching the "top-fifth / bottom-fifth" shape fantasy commentary usually means
by boom/bust, not a value tuned to either league.

The threshold for each target week pools only earlier games. Each played game's clear/miss indicator
uses that game's own earlier threshold, and a target uses only indicators and scores from earlier
games. Both calculations reset at a season boundary.

## No cross-season blending, on purpose

The ticket flags that a weekly-grain table with no evidence in September is a real limitation, and
that blending in a prior season is the natural fix, citing `player_baselines.py`'s recency-weighted
multi-year average as the house precedent. This table doesn't do that. `player_role_trend` and
`defense_vs_position` — the two other as-of-week weekly tables in this same epic — face the
identical problem (a season-opening row with `games_observed = 0`) and both made the same call:
ship the sparse row, expose the count, and leave shrinkage or blending to #114 to justify once the
raw signal is shown to matter. Blending here specifically would also have to cross a threshold
population that resets every season, comparing a player's multi-season quantile band against a
single-season population cutoff — a mismatch a future ticket should resolve deliberately, once #114
says the table is worth widening, rather than one this build should absorb silently now.

## First game of a season still ships

A player's first game has no prior game to compare, the same case `defense_vs_position` and
`player_role_trend` both keep rather than drop: `games_observed` is 0 and every rate/quantile is
null, but the row exists — otherwise a season-opening game and a bye week become indistinguishable
to a consumer doing a plain join.

## Left out on purpose

- Projecting a distribution forward. This measures the distribution a player has already produced.
- Using this to pick a lineup or price a drop. That's gated on #114 showing it helps.
- Shrinking or blending the early-season rows toward anything. See above.
"""

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src import console
from src.gold.league_scoring import STAT_COLUMNS, league_points

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

_SKILL_POSITIONS = ("QB", "RB", "WR", "TE")

# The population percentile a game must clear/miss to count as a ceiling/floor game — a round
# top-fifth/bottom-fifth split, not a value tuned to either league. See the module docstring.
_CEILING_PERCENTILE = 0.80
_FLOOR_PERCENTILE = 0.20

_OUTPUT_COLUMNS = [
    "league_key", "player_id", "player_name", "position", "team", "season", "week",
    "games_observed", "median", "floor", "ceiling",
    "ceiling_rate", "floor_rate", "position_ceiling_threshold", "position_floor_threshold",
]

# The player's own outcome quantile band, alongside `ceiling_rate`/`floor_rate` above — kept as one
# dict and looped rather than three near-identical lines, the same shape
# `defense_vs_position._RECENCY_WINDOWS` is looped for its own recency windows.
_QUANTILE_BAND = {"median": 0.5, "floor": 0.1, "ceiling": 0.9}


def _as_of_week_indicator(cleared: pd.Series, threshold: pd.Series) -> np.ndarray:
    """A 0.0/1.0/null indicator for one game against its own as-of-week threshold — null wherever
    the threshold itself hadn't formed yet, rather than treating a still-forming pool as a miss."""
    return np.where(threshold.notna(), cleared.astype(float), np.nan)


def _score_games(stats: pd.DataFrame, league: pd.Series) -> pd.DataFrame:
    """Each `weekly_stats` row scored under one league's own coefficients.

    Unlike `defense_vs_position._points_allowed_by_game`, no grouping is needed first: `weekly_stats`
    is already one row per player per game, so `league_points` scores each row directly.
    """
    scored = stats[["player_id", "player_name", "position", "team", "season", "week"]].copy()
    scored["points"] = league_points(stats, league)
    return scored


def _position_thresholds(scored: pd.DataFrame, ceiling_pct: float, floor_pct: float) -> pd.DataFrame:
    """One row per (season, position, week) present in `scored`: the `ceiling_pct`/`floor_pct`
    points of every player at that position's games in strictly earlier weeks of the same season.

    Before a position's first week of evidence that season, both thresholds are null — there is no
    pool yet. The pool spans every player at the position regardless of team, and never crosses a
    season boundary, the same reset `defense_vs_position._walk_forward` applies to its own
    per-defense series.

    A plain Python loop rather than `defense_vs_position`/`player_role_trend`'s vectorized
    `groupby(...).transform(shift/expanding)`: those walk one series per entity forward against
    itself. This threshold is a single population — every player at the position that week — walked
    forward against *all* of them at once, which `expanding()` has no way to express; the loop's
    `pool` is that population, growing one week at a time.
    """
    rows = []
    for (season, position), group in scored.groupby(["season", "position"]):
        weeks = sorted(group["week"].unique())
        pool: list[float] = []
        for week in weeks:
            if pool:
                ceiling = float(np.percentile(pool, ceiling_pct * 100))
                floor = float(np.percentile(pool, floor_pct * 100))
            else:
                ceiling = np.nan
                floor = np.nan
            rows.append({
                "season": season, "position": position, "week": week,
                "position_ceiling_threshold": ceiling, "position_floor_threshold": floor,
            })
            pool.extend(group.loc[group["week"] == week, "points"].tolist())
    return pd.DataFrame(rows)


def _walk_forward_player(scored: pd.DataFrame) -> pd.DataFrame:
    """Attach each player's own as-of-week `games_observed`, ceiling/floor rate, and outcome
    quantile band, computed strictly from that player's own games before the row's own week.

    Each game's own clear/miss against `position_ceiling_threshold`/`position_floor_threshold` is
    computed first, from that game's own (already as-of-that-week) threshold, producing a per-game
    0.0/1.0/null indicator — null wherever the threshold itself was still null (the position's first
    week of evidence that season). The walk-forward step then averages a player's own indicators
    over his strictly prior games via `shift(1)` + `expanding()`, the same technique
    `defense_vs_position._walk_forward` and `player_role_trend._walk_forward` already use;
    `expanding().mean()` skips a null indicator rather than treating it as a miss, so it doesn't
    pull a rate down just because the league-wide pool hadn't formed yet that week.
    """
    out = scored.sort_values(["player_id", "season", "week"]).reset_index(drop=True)

    out["_cleared_ceiling"] = _as_of_week_indicator(
        out["points"] >= out["position_ceiling_threshold"], out["position_ceiling_threshold"]
    )
    out["_under_floor"] = _as_of_week_indicator(
        out["points"] <= out["position_floor_threshold"], out["position_floor_threshold"]
    )

    groups = out.groupby(["player_id", "season"])
    out["games_observed"] = groups["week"].transform(lambda w: w.shift(1).expanding().count())
    out["ceiling_rate"] = groups["_cleared_ceiling"].transform(lambda s: s.shift(1).expanding().mean())
    out["floor_rate"] = groups["_under_floor"].transform(lambda s: s.shift(1).expanding().mean())
    for name, q in _QUANTILE_BAND.items():
        out[name] = groups["points"].transform(lambda s, q=q: s.shift(1).expanding().quantile(q))

    return out.drop(columns=["_cleared_ceiling", "_under_floor"])


def _scheduled_player_outcomes(scored: pd.DataFrame, targets: pd.DataFrame) -> pd.DataFrame:
    scored = scored.copy()
    targets = targets.copy()
    for column in ("season", "week"):
        scored[column] = scored[column].astype("int64")
        targets[column] = targets[column].astype("int64")
    weeks = pd.concat([scored[["season", "position", "week"]],
                       targets[["season", "position", "week"]]]).drop_duplicates()
    thresholds = []
    for row in weeks.itertuples(index=False):
        prior = scored[(scored.season == row.season) & (scored.position == row.position)
                       & (scored.week < row.week)]["points"]
        thresholds.append({"season": row.season, "position": row.position, "week": row.week,
                           "position_ceiling_threshold": prior.quantile(_CEILING_PERCENTILE),
                           "position_floor_threshold": prior.quantile(_FLOOR_PERCENTILE)})
    thresholds = pd.DataFrame(thresholds)
    history = scored.merge(thresholds, on=["season", "position", "week"], how="left")
    history = history.sort_values(["player_id", "season", "week"])
    history["_cleared_ceiling"] = _as_of_week_indicator(
        history.points >= history.position_ceiling_threshold, history.position_ceiling_threshold)
    history["_under_floor"] = _as_of_week_indicator(
        history.points <= history.position_floor_threshold, history.position_floor_threshold)
    groups = history.groupby(["player_id", "season"])
    history["games_observed"] = groups.cumcount() + 1
    history["ceiling_rate"] = groups["_cleared_ceiling"].transform(lambda s: s.expanding().mean())
    history["floor_rate"] = groups["_under_floor"].transform(lambda s: s.expanding().mean())
    for name, q in _QUANTILE_BAND.items():
        history[name] = groups["points"].transform(lambda s: s.expanding().quantile(q))
    metrics = ["player_id", "season", "week", "games_observed", "ceiling_rate", "floor_rate",
               *_QUANTILE_BAND]
    out = pd.merge_asof(targets.sort_values("week"), history[metrics].sort_values("week"),
                        on="week", by=["player_id", "season"], direction="backward",
                        allow_exact_matches=False)
    out["games_observed"] = out["games_observed"].fillna(0)
    return out.merge(thresholds, on=["season", "position", "week"], how="left")


def build_weekly_outcome_rates() -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    stats = con.sql(f"""
        SELECT player_id, player_name, position, team, season, week, {", ".join(STAT_COLUMNS)}
        FROM weekly_stats
        WHERE season_type = 'REG' AND position IN {_SKILL_POSITIONS}
    """).df()
    leagues = con.sql("SELECT * FROM league_settings").df()
    targets = con.sql(f"""
        SELECT DISTINCT wp.player_id, wp.player_name, wp.position,
               COALESCE(wp.team, identity.team) AS team, wp.season, wp.week, db.league_key
        FROM weekly_projections wp
        JOIN (SELECT DISTINCT league_key, scoring FROM draft_board) db ON db.scoring = wp.scoring
        LEFT JOIN draft_board identity ON identity.league_key = db.league_key
            AND identity.player_id = wp.player_id
        JOIN game_environment ge ON ge.season = wp.season AND ge.week = wp.week
            AND ge.team = COALESCE(wp.team, identity.team)
        WHERE wp.position IN {_SKILL_POSITIONS}
    """).df()

    frames = []
    for _, league in leagues.iterrows():
        scored = _score_games(stats, league)
        target = targets[targets.league_key == league["league_key"]].drop(columns="league_key")
        target = pd.concat([scored.drop(columns="points"), target], ignore_index=True).drop_duplicates(
            subset=["player_id", "season", "week"], keep="last")
        walked = _scheduled_player_outcomes(scored, target)
        walked["league_key"] = league["league_key"]
        frames.append(walked)

    result = pd.concat(frames, ignore_index=True)[_OUTPUT_COLUMNS]

    con.execute("CREATE OR REPLACE TABLE weekly_outcome_rates AS SELECT * FROM result")
    (count,) = con.execute("SELECT COUNT(*) FROM weekly_outcome_rates").fetchone()
    con.close()

    console.table("weekly_outcome_rates", count)


if __name__ == "__main__":
    build_weekly_outcome_rates()
