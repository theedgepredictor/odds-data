import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd

from event_odds_runner import get_game_lines
from src.action_games_runner import GameLinesClient
from src.action_props_runner import GamePropsClient, get_player_props
from src.vintage import CAPTURE_COLUMNS, classify


class RunnerCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(
            (Path(__file__).parent / "fixtures" / "action_capture.json").read_text()
        )

    def test_game_lines_capture_preserves_price_and_schedule_before_legacy_projection(self):
        with patch.object(GameLinesClient, "_fetch_payload", return_value=self.payload):
            rows = get_game_lines(season=2026, week=16, season_type="reg")
        self.assertEqual(rows["kickoff"].iloc[0], pd.Timestamp("2040-12-27T18:00:00Z"))
        self.assertEqual(str(rows["observed_at"].dt.tz), "UTC")
        self.assertEqual(rows[["event_id", "book_id", "market_id", "value", "odds"]].values.tolist(),
                         [[42, 68, 13, -3.5, -110]])
        self.assertEqual(classify(rows).tolist(), ["pregame"])
        legacy = rows.drop(columns=CAPTURE_COLUMNS, errors="ignore")
        self.assertNotIn("observed_at", legacy)
        self.assertIsNone(legacy["last_updated"].dt.tz)

    def test_player_props_capture_joins_source_schedule_without_overwriting_player_id(self):
        client = GamePropsClient()
        players = [{"id": 77, "player_id": 77, "team_id": 101, "abbr": "J Doe", "display_text": "J Doe - QB"}]
        parsed = client._props_blob_to_df(self.payload["player_props"], scope="player")
        response = Mock(status_code=200)
        response.json.return_value = self.payload
        with patch("requests.Session.get", return_value=response), patch.object(
            GamePropsClient, "_fetch_one_game", return_value=(parsed, pd.DataFrame(), players)
        ):
            rows = get_player_props(2026, 16, "reg")
        self.assertEqual(rows["kickoff"].iloc[0], pd.Timestamp("2040-12-27T18:00:00Z"))
        self.assertEqual(rows[["event_id", "player_id", "book_id", "market_id", "value", "odds"]].values.tolist(),
                         [[42, 77, 68, 9, 210.5, -120]])
        self.assertEqual(classify(rows).tolist(), ["pregame"])


if __name__ == "__main__":
    unittest.main()
