"""Score a proposed trade for both teams — the second child (trade evaluator) of the trade-tool
epic (#113).

Pure Python, no warehouse and no network: rosters, per-week projections, the league's slots and
`trade_value` per player come in as plain data, so the calculator can be scored on whatever trade
is typed. `frontend/src/lib/tradeEval.ts` is a line-for-line twin (the SPA is static, #111), and
both are held to the hand-typed cases in `tests/fixtures/trade_eval_cases.json`.

For each side, the starting lineup is filled with `lineup_fill.fill_lineup` for every remaining
week, before and after the package. The change is summed over regular-season weeks (through 14)
and playoff weeks (15 to 17) and kept as two numbers: a playoff week is worth more to a contender
than a regular-season one by an amount that is the manager's call, so no weight is invented here.

A player with no projection in a week cannot start that week — a bye, or no source prices him —
the way `optimal_lineup` pulls an unprojected player out of that week's pool instead of scoring him
0. When the cause is neither a bye nor a reported Out/IR week (that week arrives with no number and
no flag: the player seats nowhere and scores nothing), the player is also named in the side's `unprojected`, but only for a week where
his roster's lineup has an open slot he could fill: a bench player behind a full lineup leaves the
total whole.

## Roster limits and drops

After the swap (and a named drop, and a free agent if one is named) a side over its roster limit
drops its lowest-`trade_value` player who is not part of the trade (not received, not the free
agent); ties break on `player_id`. A named drop is honored even when the side is under its limit,
and then no automatic drop happens unless it is still over. A free agent needs an open spot after
the swap and any named drop. `trade_value_change` is the change in the sum over the whole roster,
so a drop's lost value and a free agent's added value are inside it.
"""

from src.gold.lineup_fill import fill_lineup
from src.gold.points_over_replacement import _FLEX_POSITIONS

_LAST_REGULAR_WEEK = 14
_LAST_PLAYOFF_WEEK = 17


def _after_roster(side: dict, received: list[str], players: dict) -> tuple[list[str], list[str]]:
    """The side's roster after the package, and who was dropped to get there."""
    gives, drop, free_agent = side["gives"], side["drop"], side["free_agent"]
    roster = [pid for pid in side["roster"] if pid not in gives]
    unknown = [pid for pid in gives if pid not in side["roster"]]
    if unknown:
        raise ValueError(f"cannot give players not on the roster: {unknown}")
    roster += received
    dropped: list[str] = []
    if drop is not None:
        if drop not in roster:
            raise ValueError(f"named drop {drop} is not on the roster after the trade")
        roster.remove(drop)
        dropped.append(drop)
    if free_agent is not None:
        if len(roster) >= side["limit"]:
            raise ValueError("a free agent needs an open roster spot")
        roster.append(free_agent)
    protected = set(received) | ({free_agent} if free_agent else set())
    while len(roster) > side["limit"]:
        candidates = [pid for pid in roster if pid not in protected]
        if not candidates:
            raise ValueError("over the roster limit with no player left to drop")
        lowest = min(candidates, key=lambda pid: (players[pid]["trade_value"], pid))
        roster.remove(lowest)
        dropped.append(lowest)
    return roster, dropped


def _eligible(slot: str) -> set[str]:
    """The positions a slot label (`"RB1"`, `"FLEX2"`, `"SUPERFLEX1"`) can seat."""
    label = slot.rstrip("0123456789")
    if label == "FLEX":
        return set(_FLEX_POSITIONS)
    if label == "SUPERFLEX":
        return set(_FLEX_POSITIONS) | {"QB"}
    return {label}


def _fill_weeks(
    roster: list[str], players: dict, projections: dict, weeks: list[int],
    slots: dict[str, int], flex: int, superflex: int,
) -> tuple[dict[int, float], dict[int, set[str]]]:
    """Per week, the starting lineup's points and the positions the lineup's open slots could
    still seat (an open slot is one nobody projected can fill)."""
    points: dict[int, float] = {}
    open_positions: dict[int, set[str]] = {}
    for week in weeks:
        pool = [
            (pid, players[pid]["position"], projections[pid][str(week)])
            for pid in roster
            if str(week) in projections.get(pid, {})
        ]
        assignment, points[week] = fill_lineup(pool, slots, flex, superflex)
        open_positions[week] = {
            position for slot, pid in assignment.items() if pid is None for position in _eligible(slot)
        }
    return points, open_positions


def _weekly_points(
    roster: list[str], players: dict, projections: dict, weeks: list[int],
    slots: dict[str, int], flex: int, superflex: int,
) -> dict[int, float]:
    return _fill_weeks(roster, players, projections, weeks, slots, flex, superflex)[0]


def _unprojected(
    rosters: list[tuple[list[str], dict[int, set[str]]]], players: dict, weeks: list[int],
) -> list[dict]:
    """Players who have no projection for a scored week and no reason for it (their
    `unprojected_weeks`, set by the export, leave out byes and a confirmed Out/IR week), in a week
    where their roster's lineup has an open slot they could fill. A bench player behind a filled
    slot is not missing from the total. His week is scored without him, not as a 0, so the page can
    say the total is short."""
    found: dict[str, set[int]] = {}
    for roster, open_positions in rosters:
        for pid in roster:
            for week in players[pid].get("unprojected_weeks", []):
                if week in weeks and players[pid]["position"] in open_positions[week]:
                    found.setdefault(pid, set()).add(week)
    return [{"player_id": pid, "weeks": sorted(found[pid])} for pid in sorted(found)]


def _total_value(roster: list[str], players: dict) -> float:
    return sum(players[pid]["trade_value"] for pid in roster)


def _sum_weeks(change: dict[int, float], first: int, last: int) -> float:
    return sum(value for week, value in change.items() if first <= week <= last)


def evaluate_trade(
    teams: dict, players: dict, projections: dict, weeks: list[int],
    slots: dict[str, int], flex: int, superflex: int, package: dict,
) -> dict[str, dict]:
    """Score `package` for each team in `teams` (`{"a": ..., "b": ...}`).

    `teams[side]` is `{"roster": [player_id], "limit": int}`, where `roster` and `limit` count the
    same players: if the roster holds only active skill players, `limit` is the league's active limit
    minus the kickers, defenses and punters the team keeps; `players[player_id]` is
    `{"position", "trade_value"}` plus an optional `unprojected_weeks` and covers every rostered player and free agent named;
    `projections[player_id]` maps a week (as a string key, the shape JSON carries) to points, with
    a week absent when he cannot play it. `package[side]` is `{"gives": [player_id], "drop":
    player_id | None, "free_agent": player_id | None}`; each side receives what the other gives.
    `weeks` are the remaining weeks, 1-based, up to 17.

    Returns, per side: `before`/`after` (week -> starting-lineup points), `regular_change` (weeks
    through 14), `playoff_change` (weeks 15 to 17), `trade_value_change`, `dropped` and
    `unprojected` (players with a scored week nobody projected, see `_unprojected`).
    """
    if any(week > _LAST_PLAYOFF_WEEK for week in weeks):
        raise ValueError(f"weeks run through {_LAST_PLAYOFF_WEEK}")
    sides = list(teams)
    result: dict[str, dict] = {}
    for side in sides:
        other = next(s for s in sides if s != side)
        received = list(package[other]["gives"])
        spec = {**teams[side], **package[side]}
        roster_after, dropped = _after_roster(spec, received, players)
        before, before_open = _fill_weeks(
            teams[side]["roster"], players, projections, weeks, slots, flex, superflex,
        )
        after, after_open = _fill_weeks(roster_after, players, projections, weeks, slots, flex, superflex)
        change = {week: after[week] - before[week] for week in weeks}
        result[side] = {
            "before": before,
            "after": after,
            "regular_change": _sum_weeks(change, 1, _LAST_REGULAR_WEEK),
            "playoff_change": _sum_weeks(change, _LAST_REGULAR_WEEK + 1, _LAST_PLAYOFF_WEEK),
            "trade_value_change": _total_value(roster_after, players) - _total_value(teams[side]["roster"], players),
            "dropped": dropped,
            "unprojected": _unprojected(
                [(teams[side]["roster"], before_open), (roster_after, after_open)], players, weeks,
            ),
        }
    return result
