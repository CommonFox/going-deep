"""An error that names the ESPN SWID leaks a login cookie into build logs and bug reports.

The SWID identifies the account behind the session cookies, so a ValueError raised when it matches
no team must say what to check without echoing the value.
"""

import pandas as pd
import pytest

from src.gold.league_rosters import resolve_espn_teams
from src.gold.my_roster import resolve_espn_roster

SWID = "{4F9A2C7E-31B8-4D05-A6E1-0B7C93D2F518}"

TEAMS = pd.DataFrame({"id": [1, 2], "name": ["Alpha", "Bravo"], "owners": [["{OTHER-1}"], None]})
OWNERSHIP = pd.DataFrame({
    "id": [3139477], "onTeamId": [1], "status": ["ONTEAM"],
    "player.fullName": ["Patrick Mahomes"], "player.defaultPositionId": [1],
})
LINEUP_SLOTS = pd.DataFrame(columns=["team_id", "platform_player_id", "lineup_slot_id"])


# 1. my_roster: the SWID owns no team.
def test_my_roster_unowned_swid_error_omits_the_swid():
    with pytest.raises(ValueError) as error:
        resolve_espn_roster(TEAMS, OWNERSHIP, SWID)
    assert "owns no team" in str(error.value)
    assert SWID not in str(error.value)


# 2. my_roster: the SWID owns a team that has no players.
def test_my_roster_empty_team_error_omits_the_swid():
    teams = pd.DataFrame({"id": [2], "name": ["Bravo"], "owners": [[SWID]]})
    with pytest.raises(ValueError) as error:
        resolve_espn_roster(teams, OWNERSHIP, SWID)
    assert "owns no players" in str(error.value)
    assert SWID not in str(error.value)


# 3. league_rosters: the SWID owns no team.
def test_league_rosters_unowned_swid_error_omits_the_swid():
    with pytest.raises(ValueError) as error:
        resolve_espn_teams(TEAMS, OWNERSHIP, LINEUP_SLOTS, SWID)
    assert "owns no team" in str(error.value)
    assert SWID not in str(error.value)


# 4. The live draft's seat lookup carries the same refusal.
def test_draft_seat_unowned_swid_error_omits_the_swid():
    from src.draft.espn_seat import resolve_seat

    league = {"teams": [{"id": 1, "owners": ["{OTHER-1}"]}], "pickOrder": [1]}
    with pytest.raises(ValueError) as error:
        resolve_seat(league, SWID)
    assert SWID not in str(error.value)
