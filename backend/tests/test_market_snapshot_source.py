"""Where market demand comes from: the newest database snapshot, else the shipped files. No database:
tests/test_demand_snapshot_postgres.py covers reading a real snapshot."""
from datetime import UTC, datetime
import unittest
from unittest.mock import patch

from app.services.skill_gaps import market
from scripts.build_demand_snapshot import _window


class MarketSourceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(market.use_files)

    def test_tests_use_the_shipped_files(self) -> None:
        snapshot, provenance, from_database = market.current_market()
        self.assertFalse(from_database)
        self.assertEqual(2858, snapshot["families"]["software_engineer"]["total_job_count"])
        self.assertFalse(market.get_market_demand("software_engineer")["database_used"])

    def test_an_unreachable_database_falls_back_to_the_files_and_says_why(self) -> None:
        market.use_files(False)
        with patch("app.db.session.SessionLocal", side_effect=ConnectionError("down")), \
                self.assertLogs("app.services.skill_gaps.market", "WARNING") as logs:
            self.assertFalse(market.current_market()[2])
        self.assertIn("ConnectionError", "".join(logs.output))
        self.assertNotIn("down", "".join(logs.output))

    def test_the_answer_is_cached(self) -> None:
        market.use_files(False)
        with patch.object(market, "_newest", return_value=({}, {}, True)) as newest:
            market.current_market()
            market.current_market()
        newest.assert_called_once()


class WindowTests(unittest.TestCase):
    def test_reads_naturally(self) -> None:
        self.assertEqual("first seen Oct 23 – Dec 5, 2026",
                         _window(datetime(2026, 10, 23, tzinfo=UTC), datetime(2026, 12, 5, tzinfo=UTC)))
        self.assertEqual("first seen Dec 20, 2026 – Jan 3, 2027",
                         _window(datetime(2026, 12, 20, tzinfo=UTC), datetime(2027, 1, 3, tzinfo=UTC)))


if __name__ == "__main__":
    unittest.main()
