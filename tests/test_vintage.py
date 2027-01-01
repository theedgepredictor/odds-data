import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.vintage import attach_capture, classify, coverage, read_rows, replay, write_capture


KICKOFF = "2026-12-27T18:00:00Z"


def quote(observed_at, **changes):
    return {
        "market_kind": "game_lines",
        "provider": "action_network",
        "season": 2026,
        "week": 16,
        "event_id": 42,
        "book_id": 68,
        "market_id": 3,
        "line_type": "spread",
        "side": "home",
        "value": -3.5,
        "odds": -110,
        "observed_at": observed_at,
        "kickoff": KICKOFF,
        **changes,
    }


class VintageTests(unittest.TestCase):
    def test_vintage_requires_explicit_times_and_excludes_live_and_inferred_lines(self):
        rows = pd.DataFrame([
            quote("2026-12-27T12:00:00-05:00"),
            quote("2026-12-27T18:00:00Z"),
            quote(None, last_updated="2026-12-27T16:00:00Z"),
            quote("2026-12-27 16:00:00"),
            quote("2026-12-27T16:00:00Z", kickoff=None),
            quote("2026-12-27T16:00:00Z", is_live=True),
            quote("2026-12-27T16:00:00Z", open_inferred=True),
            quote("2026-12-27T16:00:00Z", event_status="complete"),
        ])
        self.assertEqual(classify(rows).tolist(), [
            "pregame", "at_or_after_kickoff", "unknown", "unknown", "unknown",
            "at_or_after_kickoff", "unknown", "at_or_after_kickoff",
        ])
        with self.assertRaisesRegex(ValueError, "timezone"):
            replay(rows, "2026-12-27 17:00:00")

    def test_replay_uses_only_observed_quotes_and_keeps_distinct_providers(self):
        initial = quote("2026-12-27T15:00:00Z")
        rows = pd.DataFrame([
            initial,
            initial,
            quote("2026-12-27T16:00:00Z", odds=-105),
            quote("2026-12-27T19:00:00Z", value=-10),
            quote("2026-12-27T15:00:00Z", provider="independent_feed", odds=-120),
            quote("2026-12-27T15:00:00Z", market_kind="player_props", value=15.5),
        ])
        cutoff = "2026-12-27T15:30:00Z"
        first = replay(rows, cutoff)
        self.assertEqual(first["odds"].tolist(), [-110, -120, -110])
        pd.testing.assert_frame_equal(first, replay(rows.iloc[[0, 4, 5]], cutoff))
        self.assertEqual(replay(rows, "2026-12-27T17:00:00Z")["odds"].tolist(), [-105, -120, -110])
        self.assertEqual(replay(rows, "2026-12-27T20:00:00Z")["value"].tolist(), [-3.5, -3.5, 15.5])

    def test_rescheduled_capture_keeps_event_and_previous_schedule(self):
        original = quote("2026-12-27T17:00:00Z")
        moved = quote(
            "2026-12-28T17:00:00Z", kickoff="2026-12-28T18:00:00Z", week=17, value=-2.5,
        )
        history = pd.DataFrame([original, moved])
        self.assertEqual(replay(history, KICKOFF)["value"].tolist(), [-3.5])
        self.assertEqual(replay(history, "2026-12-28T18:00:00Z")["value"].tolist(), [-2.5])
        self.assertEqual(history["kickoff"].tolist(), [KICKOFF, "2026-12-28T18:00:00Z"])

    def test_schedule_join_keeps_missing_and_conflicting_events_unknown(self):
        games = pd.DataFrame({
            "id": [42, 42, 43, 43],
            "start_time": [KICKOFF, KICKOFF, KICKOFF, "2026-12-28T18:00:00Z"],
        })
        lines = pd.DataFrame({"event_id": [42, 43, 44], "odds": [-110, -200, -300]})
        tagged = attach_capture(lines, games, pd.Timestamp("2026-12-27T17:00:00Z"))
        self.assertEqual(tagged["event_id"].tolist(), [42, 43, 44])
        self.assertEqual(tagged["odds"].tolist(), [-110, -200, -300])
        self.assertEqual(classify(tagged).tolist(), ["pregame", "unknown", "unknown"])

    def test_archive_round_trip_does_not_modify_legacy_parquet(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            weekly = root / "raw/football/nfl/game_lines/2026/16/game_lines.parquet"
            weekly.parent.mkdir(parents=True)
            legacy = pd.DataFrame({"season": [2026], "event_id": [42], "last_updated": [KICKOFF]})
            legacy.to_parquet(weekly)
            processed = root / "processed/football/nfl/game_lines/2026.parquet"
            processed.parent.mkdir(parents=True)
            legacy.to_parquet(processed)
            write_capture(pd.DataFrame([quote("2026-12-27T17:00:00Z")]), weekly)
            write_capture(pd.DataFrame([quote("2026-12-27T18:00:00Z")]), weekly)
            pd.testing.assert_frame_equal(pd.read_parquet(weekly), legacy)

            history = read_rows(root, 2026)
            self.assertEqual(len(history), 3)
            report = coverage(history)
            self.assertEqual(report.loc[(2026, "game_lines", "legacy", "unknown"), "rows"], 1)
            self.assertEqual(report.loc[(2026, "game_lines", "captured", "pregame"), "total_events"], 1)
            self.assertEqual(report.loc[(2026, "game_lines", "captured", "at_or_after_kickoff"), "rows"], 1)
            self.assertEqual(len(replay(history, KICKOFF)), 1)


if __name__ == "__main__":
    unittest.main()
