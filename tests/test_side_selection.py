from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bms_campaign_binary import TeamInfo, campaign_side_teams, opposing_teams
from bms_campaign_restorer_core import RestoreOptions


def team(who: int, coalition: int, stances: tuple[int, ...]) -> TeamInfo:
    return TeamInfo(who, coalition, (0,) * 8, stances)


class SideSelectionTests(unittest.TestCase):
    def test_default_is_blufor_only(self) -> None:
        self.assertEqual(RestoreOptions().human_sides, ("blufor",))

    def test_sparse_kto_coalitions(self) -> None:
        teams = (
            team(0, 0, (0, 0, 0, 0, 0, 0, 0, 0)),
            team(1, 2, (0, 1, 1, 3, 5, 3, 3, 3)),
            team(2, 2, (0, 1, 1, 3, 5, 3, 3, 3)),
            team(3, 3, (0, 3, 3, 1, 3, 3, 3, 3)),
            team(4, 4, (0, 5, 5, 3, 1, 3, 3, 3)),
        )
        sides = campaign_side_teams(teams)
        self.assertEqual(sides["blufor"], {1, 2})
        self.assertEqual(sides["redfor"], {4})
        self.assertEqual(opposing_teams(teams, sides["blufor"]), {4})
        self.assertEqual(opposing_teams(teams, sides["redfor"]), {1, 2})

    def test_multi_country_coalitions(self) -> None:
        teams = (
            team(1, 2, (3, 1, 1, 1, 5, 5, 5, 3)),
            team(2, 2, (3, 1, 1, 1, 5, 5, 5, 3)),
            team(3, 2, (3, 1, 1, 1, 5, 5, 5, 3)),
            team(4, 6, (3, 5, 5, 5, 1, 1, 1, 3)),
            team(5, 6, (3, 5, 5, 5, 1, 1, 1, 3)),
            team(6, 6, (3, 5, 5, 5, 1, 1, 1, 3)),
        )
        sides = campaign_side_teams(teams)
        self.assertEqual(sides["blufor"], {1, 2, 3})
        self.assertEqual(sides["redfor"], {4, 5, 6})


if __name__ == "__main__":
    unittest.main()
