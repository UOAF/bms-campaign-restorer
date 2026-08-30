from pathlib import Path
import struct
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bms_campaign_binary import (
    TeamInfo,
    campaign_side_teams,
    lzss_literals,
    opposing_teams,
    parse_team_names,
)
from bms_campaign_restorer_core import RestoreOptions


def team(who: int, coalition: int, stances: tuple[int, ...]) -> TeamInfo:
    return TeamInfo(who, coalition, (0,) * 8, stances)


class SideSelectionTests(unittest.TestCase):
    def test_default_uses_automatic_blufor_selection(self) -> None:
        self.assertIsNone(RestoreOptions().team_ids)

    def test_exact_team_selection_is_supported(self) -> None:
        self.assertEqual(RestoreOptions(team_ids=(1, 4)).team_ids, (1, 4))

    def test_campaign_team_display_names(self) -> None:
        decoded = bytearray(128 + 8 * 222)
        expected = ("XX", "U.S.", "ROK", "Japan", "CIS", "PRC", "DPRK", "NATO")
        for index, name in enumerate(expected):
            start = 128 + index * 222 + 2
            encoded = name.encode("ascii")
            decoded[start : start + len(encoded)] = encoded
        packed = lzss_literals(bytes(decoded))
        raw = struct.pack("<II", len(packed) + 4, len(decoded)) + packed
        self.assertEqual(parse_team_names(raw, 109), expected)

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
