import tempfile
import unittest
import math
from datetime import datetime, timezone
from pathlib import Path

from options_context import OptionsContextFeed


class OptionsContextTests(unittest.TestCase):
    def test_latest_point_in_time_row_is_loaded(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "options.csv"
            path.write_text(
                "time_utc,atm_iv_30d_pct,iv_rank_1y_pct,put_call_oi_ratio,"
                "skew_25d_pct,front_expiry_oi_pct,max_pain,source\n"
                "2026-10-02T10:00:00Z,55,40,0.8,-1,20,95000,old\n"
                "2026-10-02T12:00:00Z,70,85,1.4,7,45,90000,new\n",
                encoding="utf-8",
            )
            ctx = OptionsContextFeed(path, max_age_hours=24).latest(
                datetime(2026, 10, 2, 13, tzinfo=timezone.utc)
            )
            self.assertEqual(ctx.source, "new")
            self.assertEqual(ctx.iv_rank_1y_pct, 85)

    def test_stale_or_future_rows_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "options.csv"
            path.write_text(
                "time_utc,atm_iv_30d_pct\n"
                "2026-10-01T00:00:00Z,50\n"
                "2026-10-03T00:00:00Z,60\n",
                encoding="utf-8",
            )
            ctx = OptionsContextFeed(path, max_age_hours=6).latest(
                datetime(2026, 10, 2, 12, tzinfo=timezone.utc)
            )
            self.assertIsNone(ctx)

    def test_invalid_age_and_out_of_range_values_are_rejected(self):
        with self.assertRaises(ValueError):
            OptionsContextFeed("unused.csv", max_age_hours=math.nan)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "options.csv"
            path.write_text(
                "time_utc,atm_iv_30d_pct,iv_rank_1y_pct,put_call_oi_ratio,"
                "front_expiry_oi_pct,max_pain\n"
                "2026-10-02T12:00:00Z,-1,120,-2,101,-100\n",
                encoding="utf-8",
            )
            ctx = OptionsContextFeed(path, 24).latest(
                datetime(2026, 10, 2, 13, tzinfo=timezone.utc)
            )
            self.assertIsNone(ctx.atm_iv_30d_pct)
            self.assertIsNone(ctx.iv_rank_1y_pct)
            self.assertIsNone(ctx.put_call_oi_ratio)
            self.assertIsNone(ctx.front_expiry_oi_pct)
            self.assertIsNone(ctx.max_pain)


if __name__ == "__main__":
    unittest.main()