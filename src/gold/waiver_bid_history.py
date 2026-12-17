"""Build `waiver_bid_history`: what the Sleeper league has paid in FAAB on comparable claims this
season, one row per Sleeper `waiver_rankings` row — the faab-history part of the waiver epic
(#110).

Pure warehouse-to-warehouse — no fetch step, no network. Facts only: the median and range of
winning bids and the number of failed claims, never a suggested amount. The epic scoped bid advice
out and this table keeps that line.

Sleeper only. ESPN's league uses waiver order with no budget, so it has no bids to report and no
rows here (the export therefore has no ESPN file, which the page reads as "not applicable").

## Comparable claim

A claim is comparable to a free agent when it is for a player at the same position whose
rest-of-season points (`ros_points`) fall within `BAND_FRACTION` of its size either side of the free agent's,
ends inclusive. `ros_points` only holds today's figure, not the one at the moment a claim was
processed, so a past claim is placed by what its player is projected to score from now on: an
approximation that drifts as the season goes on, which is why the Sleeper Waiver page says so in
a line above the table.

Winning and failed claims are kept apart on purpose: a failed bid is not a price paid, so it counts
toward `failed_count` and never enters the median or range. A free agent with no winning claim in
his band gets null bid figures (unknown), not 0; a claim or free agent with no `ros_points` cannot
be placed in a band, so a free agent without one gets null counts too rather than a false "0 won".

Claims are `sleeper_transactions` rows with `type = 'waiver'` and a `settings.waiver_bid`; the
claimed player is whichever `adds.<player>` column is set (see `waiver_transaction_activity` for why
those columns are dynamic). Sleeper IDs are resolved to `ros_points` through `draft_board`'s
`sleeper_id` crosswalk, the same one `waiver_rankings` uses.
"""

from pathlib import Path

import duckdb
import pandas as pd

from src import console
from src.gold.waiver_transaction_activity import sleeper_add_drop_column

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

BAND_FRACTION = 0.25

_OUTPUT_COLUMNS = [
    "league_key", "season", "week", "player_id", "player_name", "position",
    "band_low", "band_high", "won_count", "bid_median", "bid_min", "bid_max", "failed_count",
]
_CLAIM_COLUMNS = ["transaction_id", "status", "bid", "platform_player_id"]


def unpivot_sleeper_claims(transactions: pd.DataFrame) -> pd.DataFrame:
    """One row per (waiver claim, player claimed): `transaction_id`, `status` ('complete' or
    'failed'), `bid` and `platform_player_id`. Rows that are not bids — free-agent adds, trades, a
    claim with no recorded bid, any other status — are left out."""
    # json_normalize only creates `settings.waiver_bid` once some transaction carries a settings
    # object, so a season of free-agent adds alone has no such column — no claims, not an error
    # that would abort the rest of the build.
    if "settings.waiver_bid" not in transactions.columns:
        return pd.DataFrame(columns=_CLAIM_COLUMNS)
    claims = transactions[
        (transactions["type"] == "waiver")
        & transactions["status"].isin(["complete", "failed"])
        & transactions["settings.waiver_bid"].notna()
    ]
    rows = []
    for column in claims.columns:
        parsed = sleeper_add_drop_column(column)
        if parsed is None or parsed[0] != "add":
            continue
        for _, claim in claims[claims[column].notna()].iterrows():
            rows.append({
                "transaction_id": claim["transaction_id"],
                "status": claim["status"],
                "bid": claim["settings.waiver_bid"],
                "platform_player_id": parsed[1],
            })
    return pd.DataFrame(rows, columns=_CLAIM_COLUMNS)


def summarize_comparable_bids(
    candidates: pd.DataFrame, claims: pd.DataFrame, band_fraction: float,
) -> pd.DataFrame:
    """`candidates` (needs `position`, `ros_points`) with the band and the bid facts appended.
    `claims` needs `position`, `ros_points`, `status`, `bid` — one row per claim."""
    placed = claims[claims["ros_points"].notna()]
    summaries = []
    for _, candidate in candidates.iterrows():
        ros = candidate["ros_points"]
        if pd.isna(ros):
            summaries.append({column: None for column in _SUMMARY_COLUMNS})
            continue
        # abs(): ros_points is projection minus points scored, so it is negative for a player who
        # has outscored his projection, and ros * (1 - f) would then sit above ros * (1 + f).
        spread = band_fraction * abs(ros)
        low, high = ros - spread, ros + spread
        comparable = placed[
            (placed["position"] == candidate["position"])
            & (placed["ros_points"] >= low) & (placed["ros_points"] <= high)
        ]
        won = comparable.loc[comparable["status"] == "complete", "bid"]
        summaries.append({
            "band_low": low,
            "band_high": high,
            "won_count": len(won),
            "bid_median": won.median() if len(won) else None,
            "bid_min": won.min() if len(won) else None,
            "bid_max": won.max() if len(won) else None,
            "failed_count": int((comparable["status"] == "failed").sum()),
        })
    summary = pd.DataFrame(summaries, columns=_SUMMARY_COLUMNS)
    # Explicit dtypes: an all-null column would otherwise reach DuckDB as untyped objects.
    summary = summary.astype({"won_count": "Int64", "failed_count": "Int64"}).astype(
        {column: "float64" for column in _SUMMARY_COLUMNS if column not in ("won_count", "failed_count")}
    )
    return pd.concat([candidates.reset_index(drop=True), summary], axis=1)


_SUMMARY_COLUMNS = [
    "band_low", "band_high", "won_count", "bid_median", "bid_min", "bid_max", "failed_count",
]


def build_waiver_bid_history() -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))

    claims = unpivot_sleeper_claims(con.execute("SELECT * FROM sleeper_transactions").df())
    placement = con.execute("""
        SELECT si.sleeper_id AS platform_player_id, rp.position, rp.ros_points
        FROM (
            SELECT sleeper_id, ANY_VALUE(player_id) AS player_id
            FROM draft_board WHERE sleeper_id IS NOT NULL GROUP BY sleeper_id
        ) si
        JOIN ros_points rp ON rp.player_id = si.player_id AND rp.league_key = 'sleeper'
    """).df()
    claims = claims.merge(placement, on="platform_player_id", how="left")

    candidates = con.execute("""
        SELECT league_key, season, week, player_id, player_name, position, ros_points
        FROM waiver_rankings WHERE league_key = 'sleeper'
    """).df()

    history = summarize_comparable_bids(candidates, claims, BAND_FRACTION)[_OUTPUT_COLUMNS]
    con.execute("CREATE OR REPLACE TABLE waiver_bid_history AS SELECT * FROM history")
    con.close()
    console.table("waiver_bid_history", len(history))


if __name__ == "__main__":
    build_waiver_bid_history()
