"""Where market demand comes from: the newest database snapshot, kept when the database can't be read.
No database: tests/test_demand_snapshot_postgres.py covers reading a real snapshot."""
from datetime import UTC, datetime
import unittest
from unittest.mock import patch

from app.services.skill_gaps import market
from scripts.build_demand_snapshot import _window
from tests import FIXTURES  # noqa: F401  (tests/__init__ installs the fixed snapshot)


class MarketSourceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixed = market.current_market()
        self.addCleanup(market.use_snapshot, *self.fixed)
        market.use_snapshot(None)  # read the "database" (patched below)

    def test_the_newest_snapshot_is_cached(self) -> None:
        with patch.object(market, "_newest", return_value=self.fixed) as newest:
            self.assertEqual(self.fixed, market.current_market())
            market.current_market()
        newest.assert_called_once()
        self.assertTrue(market.get_market_demand("software_engineer")["database_used"])

    def test_no_snapshot_yet_is_unavailable(self) -> None:
        with patch("app.db.session.SessionLocal", side_effect=ConnectionError("down")):
            with self.assertRaises(market.MarketDataUnavailable):
                market.current_market()

    def test_a_database_outage_keeps_serving_the_last_snapshot(self) -> None:
        with patch.object(market, "_newest", return_value=self.fixed):
            market.current_market()
        with patch.object(market, "_newest", side_effect=ConnectionError("down")), \
                patch.object(market, "CACHE_SECONDS", 0), \
                self.assertLogs("app.services.skill_gaps.market", "WARNING") as logs:
            self.assertEqual(self.fixed, market.current_market())
        self.assertIn("ConnectionError", "".join(logs.output))
        self.assertNotIn("down", "".join(logs.output))


class WindowTests(unittest.TestCase):
    def test_reads_naturally(self) -> None:
        self.assertEqual("first seen Oct 23 – Dec 5, 2026",
                         _window(datetime(2026, 10, 23, tzinfo=UTC), datetime(2026, 12, 5, tzinfo=UTC)))
        self.assertEqual("first seen Dec 20, 2026 – Jan 3, 2027",
                         _window(datetime(2026, 12, 20, tzinfo=UTC), datetime(2027, 1, 3, tzinfo=UTC)))


if __name__ == "__main__":
    unittest.main()
