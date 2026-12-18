"""Every team's roster in both leagues, resolved from warehouse tables alone — the
opponent-rosters child of the trade-tool epic (#113).

Fixtures are small hand-written frames shaped like `sleeper_users`/`sleeper_rosters`/
`sleeper_players` and `espn_teams`/`espn_player_ownership`/`espn_rosters`. Nothing touches the
warehouse. Expected values are typed from the fixture, never computed by the code under test.
"""

import pandas as pd
import pytest

from src.gold.league_rosters import (
    as_of_week,
    attach_player_ids,
    empty_tables,
    espn_lineup_slots,
    resolve_espn_teams,
    resolve_sleeper_teams,
)
from src.gold.my_roster import resolve_espn_roster, resolve_sleeper_roster

MY_SWID = "{3F67B74A-22B5-4D5C-BBF3-125E8E543948}"
OTHER_SWID = "{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}"
THIRD_SWID = "{CCCCCCCC-BBBB-CCCC-DDDD-EEEEEEEEEEEE}"


def users(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(
        rows, columns=["user_id", "display_name", "metadata.team_name"]
    )


def rosters(*rows: dict) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=["roster_id", "owner_id", "co_owners", "players", "reserve"])
    return frame


def players(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "full_name", "position"])


def espn_teams(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["id", "name", "owners"])


def ownership(*rows: dict) -> pd.DataFrame:
    defaults = {"onTeamId": 0, "status": "FREEAGENT"}
    return pd.DataFrame(
        [{**defaults, **row} for row in rows],
        columns=["id", "onTeamId", "status", "player.fullName", "player.defaultPositionId"],
    )


def slots(*rows: tuple[int, str, int]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["team_id", "platform_player_id", "lineup_slot_id"])


SLEEPER_USERS = users(
    {"user_id": "u1", "display_name": "commonfox", "metadata.team_name": "Fox Den"},
    {"user_id": "u2", "display_name": "rival", "metadata.team_name": None},
)
SLEEPER_PLAYERS = players(
    {"player_id": "100", "full_name": "A Back", "position": "RB"},
    {"player_id": "200", "full_name": "A Receiver", "position": "WR"},
    {"player_id": "300", "full_name": "Hurt Back", "position": "RB"},
    {"player_id": "HOU", "full_name": None, "position": "DEF"},
)
SLEEPER_ROSTERS = rosters(
    {"roster_id": 1, "owner_id": "u1", "co_owners": None,
     "players": ["100", "200", "300"], "reserve": ["300"]},
    {"roster_id": 2, "owner_id": "u2", "co_owners": None,
     "players": ["HOU"], "reserve": None},
)


# 1. Every roster is a team: one row per (team, player), with the team's own roster_id as its id.
def test_sleeper_every_roster_is_a_team():
    teams = resolve_sleeper_teams(SLEEPER_USERS, SLEEPER_ROSTERS, SLEEPER_PLAYERS, "commonfox")

    assert sorted(zip(teams["team_id"], teams["platform_player_id"])) == [
        (1, "100"), (1, "200"), (1, "300"), (2, "HOU"),
    ]
    assert set(teams["league_key"]) == {"sleeper"}


# 2. Team name is the owner's team_name, falling back to display_name, and an unowned roster is
#    named by its id rather than dropped.
def test_sleeper_team_names_fall_back_in_order():
    rosters_with_orphan = pd.concat(
        [SLEEPER_ROSTERS, rosters(
            {"roster_id": 3, "owner_id": None, "co_owners": None, "players": ["100"],
             "reserve": None},
        )],
        ignore_index=True,
    )
    teams = resolve_sleeper_teams(SLEEPER_USERS, rosters_with_orphan, SLEEPER_PLAYERS, "commonfox")

    names = dict(zip(teams["team_id"], teams["team_name"]))
    assert names == {1: "Fox Den", 2: "rival", 3: "Team 3"}


# 3. Reserve (IR) players are status reserve; everyone else on the roster is active.
def test_sleeper_reserve_players_are_reserve():
    teams = resolve_sleeper_teams(SLEEPER_USERS, SLEEPER_ROSTERS, SLEEPER_PLAYERS, "commonfox")

    status = dict(zip(teams["platform_player_id"], teams["status"]))
    assert status == {"100": "active", "200": "active", "300": "reserve", "HOU": "active"}


# 4. Sleeper's raw DEF label is DST here, as waiver_pairs normalizes it; a defense without a
#    full_name is named by its own abbreviation.
def test_sleeper_defense_is_dst_and_named_by_abbreviation():
    teams = resolve_sleeper_teams(SLEEPER_USERS, SLEEPER_ROSTERS, SLEEPER_PLAYERS, "commonfox")

    defense = teams[teams["platform_player_id"] == "HOU"].iloc[0]
    assert defense["position"] == "DST"
    assert defense["player_name"] == "HOU"


# 5. Exactly the configured user's team is mine; co_owners are not matched, as in my_roster.
def test_sleeper_only_the_configured_owner_is_mine():
    with_coowner = rosters(
        {"roster_id": 1, "owner_id": "u1", "co_owners": None, "players": ["100"], "reserve": None},
        {"roster_id": 2, "owner_id": "u2", "co_owners": ["u1"], "players": ["200"],
         "reserve": None},
    )
    teams = resolve_sleeper_teams(SLEEPER_USERS, with_coowner, SLEEPER_PLAYERS, "commonfox")

    assert sorted(teams.loc[teams["is_mine"], "team_id"].unique()) == [1]


# 6. A username matching nobody refuses rather than returning a league with no team of mine.
def test_sleeper_unknown_username_refuses():
    with pytest.raises(ValueError, match="nobody"):
        resolve_sleeper_teams(SLEEPER_USERS, SLEEPER_ROSTERS, SLEEPER_PLAYERS, "nobody")


# 7. A league where no team holds a player is a wrong league or a pre-draft build, not an empty
#    result; one team with no players inside an otherwise full league is just an empty team.
def test_sleeper_league_with_no_players_refuses_but_one_empty_team_does_not():
    with pytest.raises(ValueError, match="no players"):
        resolve_sleeper_teams(
            SLEEPER_USERS,
            rosters({"roster_id": 1, "owner_id": "u1", "co_owners": None, "players": [],
                     "reserve": None}),
            SLEEPER_PLAYERS, "commonfox",
        )

    one_empty = rosters(
        {"roster_id": 1, "owner_id": "u1", "co_owners": None, "players": ["100"], "reserve": None},
        {"roster_id": 2, "owner_id": "u2", "co_owners": None, "players": None, "reserve": None},
    )
    teams = resolve_sleeper_teams(SLEEPER_USERS, one_empty, SLEEPER_PLAYERS, "commonfox")
    assert teams["team_id"].unique().tolist() == [1]


ESPN_TEAMS = espn_teams(
    {"id": 1, "name": "Gridiron Gang", "owners": [MY_SWID]},
    {"id": 2, "name": "The Rivals", "owners": [OTHER_SWID, THIRD_SWID]},
)
ESPN_OWNERSHIP = ownership(
    {"id": 300, "onTeamId": 1, "status": "ONTEAM", "player.fullName": "A Back",
     "player.defaultPositionId": 2},
    {"id": 301, "onTeamId": 1, "status": "ONTEAM", "player.fullName": "Injured Wideout",
     "player.defaultPositionId": 3},
    {"id": 400, "onTeamId": 2, "status": "ONTEAM", "player.fullName": "Their Defense",
     "player.defaultPositionId": 16},
    {"id": 401, "onTeamId": 2, "status": "WAIVERS", "player.fullName": "Just Dropped",
     "player.defaultPositionId": 4},
    {"id": 500, "onTeamId": 0, "status": "FREEAGENT", "player.fullName": "Free Guy",
     "player.defaultPositionId": 2},
)
ESPN_SLOTS = slots((1, "300", 2), (1, "301", 21), (2, "400", 23))


# 8. ESPN: rostered means status ONTEAM; waiver and free-agent rows are not on any team.
def test_espn_only_onteam_rows_are_rostered():
    teams = resolve_espn_teams(ESPN_TEAMS, ESPN_OWNERSHIP, ESPN_SLOTS, MY_SWID)

    assert sorted(zip(teams["team_id"], teams["platform_player_id"])) == [
        (1, "300"), (1, "301"), (2, "400"),
    ]
    assert dict(zip(teams["platform_player_id"], teams["position"])) == {
        "300": "RB", "301": "WR", "400": "DST",
    }
    assert dict(zip(teams["team_id"], teams["team_name"])) == {
        1: "Gridiron Gang", 2: "The Rivals",
    }


# 9. ESPN IR slot 21 is reserve; any other slot, and a player missing from the roster entries, is
#    active.
def test_espn_ir_slot_is_reserve():
    no_entry = slots((1, "300", 2), (1, "301", 21))
    teams = resolve_espn_teams(ESPN_TEAMS, ESPN_OWNERSHIP, no_entry, MY_SWID)

    status = dict(zip(teams["platform_player_id"], teams["status"]))
    assert status == {"300": "active", "301": "reserve", "400": "active"}


# 10. Mine is the team whose owners list holds the SWID, even among co-owners; a SWID owning no
#     team refuses.
def test_espn_mine_by_swid_among_co_owners():
    teams = resolve_espn_teams(ESPN_TEAMS, ESPN_OWNERSHIP, ESPN_SLOTS, THIRD_SWID)
    assert teams.loc[teams["is_mine"], "team_id"].unique().tolist() == [2]

    with pytest.raises(ValueError, match="owns no team"):
        resolve_espn_teams(ESPN_TEAMS, ESPN_OWNERSHIP, ESPN_SLOTS, "{NOBODY}")


# 11. A league with no ONTEAM rows at all refuses, the pre-draft case.
def test_espn_league_with_no_rostered_players_refuses():
    with pytest.raises(ValueError, match="no players"):
        resolve_espn_teams(
            ESPN_TEAMS, ownership({"id": 500, "player.fullName": "Free Guy",
                                   "player.defaultPositionId": 2}),
            slots(), MY_SWID,
        )


# 12. ESPN stores a roster's entries as a Python-repr string in espn_rosters; the lineup slot per
#     player is read from it.
def test_espn_lineup_slots_read_from_entries_text():
    entries = str([
        {"playerId": 300, "lineupSlotId": 2, "injuryStatus": "NORMAL"},
        {"playerId": 301, "lineupSlotId": 21, "injuryStatus": "OUT"},
    ])
    frame = pd.DataFrame({"id": [1], "roster.entries": [entries]})

    got = espn_lineup_slots(frame)

    assert got.to_dict("records") == [
        {"team_id": 1, "platform_player_id": "300", "lineup_slot_id": 2},
        {"team_id": 1, "platform_player_id": "301", "lineup_slot_id": 21},
    ]


# 13. The one fact this module owns about my_roster: my team's rows are my_roster's rows. Position
#     differs only by DEF -> DST, the normalization this table makes and my_roster does not.
def test_my_team_rows_equal_my_roster_in_both_leagues():
    sleeper_mine = resolve_sleeper_roster(
        SLEEPER_USERS[["user_id", "display_name"]], SLEEPER_ROSTERS[["owner_id", "players"]],
        SLEEPER_PLAYERS, "commonfox",
    )
    espn_mine = resolve_espn_roster(ESPN_TEAMS[["id", "owners"]], ESPN_OWNERSHIP, MY_SWID)
    expected = pd.concat([sleeper_mine, espn_mine], ignore_index=True)
    expected["position"] = expected["position"].replace({"DEF": "DST"})

    league = pd.concat(
        [
            resolve_sleeper_teams(SLEEPER_USERS, SLEEPER_ROSTERS, SLEEPER_PLAYERS, "commonfox"),
            resolve_espn_teams(ESPN_TEAMS, ESPN_OWNERSHIP, ESPN_SLOTS, MY_SWID),
        ],
        ignore_index=True,
    )
    mine = league[league["is_mine"]][["league_key", "platform_player_id", "player_name", "position"]]

    key = ["league_key", "platform_player_id"]
    pd.testing.assert_frame_equal(
        mine.sort_values(key).reset_index(drop=True),
        expected.sort_values(key).reset_index(drop=True),
    )


# 14. The crosswalk resolves each platform's own id to the warehouse player_id; an id it has never
#     seen keeps its row with a null player_id.
def test_player_ids_resolve_per_platform_and_unresolved_rows_stay():
    frame = pd.DataFrame({
        "league_key": ["sleeper", "sleeper", "espn", "espn"],
        "platform_player_id": ["100", "999", "300", "888"],
    })
    sleeper_ids = pd.DataFrame({"sleeper_id": ["100", "300"], "player_id": ["00-A", "00-WRONG"]})
    espn_ids = pd.DataFrame({"espn_id": ["300"], "player_id": ["00-B"]})

    got = attach_player_ids(frame, sleeper_ids, espn_ids)

    assert got["player_id"].tolist() == ["00-A", None, "00-B", None]
    assert len(got) == 4


# 15. The as-of week is the warehouse's current week unless overridden; an override outside the
#     regular season (1-17) refuses rather than silently clamping.
def test_as_of_week_override():
    assert as_of_week(4, None) == 4
    assert as_of_week(4, "10") == 10
    with pytest.raises(ValueError, match="18"):
        as_of_week(4, "18")
    with pytest.raises(ValueError, match="0"):
        as_of_week(18, "0")
    with pytest.raises(ValueError, match="week"):
        as_of_week(4, "ten")


# 16. Outside the regular season (week 18 in January, or the offseason) with no override there is
#     nothing remaining to read: no week, not a refusal, so the weekly build and its export carry on.
def test_no_week_outside_the_season_without_an_override():
    assert as_of_week(18, None) is None
    assert as_of_week(0, "") is None


# 17. That build still writes both tables, empty, in the columns a populated build writes, so the
#     export's `SELECT *` over them keeps working on a freshly rebuilt warehouse.
def test_empty_tables_carry_the_populated_columns():
    rosters, strength = empty_tables()

    assert rosters.empty and strength.empty
    assert rosters.columns.tolist() == [
        "league_key", "season", "week", "team_id", "team_name", "is_mine",
        "platform_player_id", "player_name", "position", "status", "player_id",
    ]
    assert strength.columns.tolist() == [
        "league_key", "season", "week", "team_id", "team_name", "is_mine", "position",
        "points", "rank",
    ]
