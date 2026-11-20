import tempfile
import unittest
from pathlib import Path

from fib_fvg_tracker import update_zone_tracker


def packet(status="OPEN",inverted=False):
    return {"timeframes":{"H1":{"fair_value_gaps":[{
        "type":"BULLISH","formed_time":"2026-01-01T10:00:00+00:00",
        "low":100,"high":110,"status":status,"fill_pct":50 if status=="PARTIAL" else 0,
        "inverted":inverted,"inversion_direction":"BEARISH" if inverted else None,
        "quality_score":80,"freshness":"FRESH","touch_count":1,
    }]}}}


class TrackerTests(unittest.TestCase):
    def test_emits_only_new_and_changed_zone_events(self):
        with tempfile.TemporaryDirectory() as td:
            state=Path(td)/"state.json";events=Path(td)/"events.json"
            first=update_zone_tracker(packet(),state,events,now=__import__("datetime").datetime(2026,1,1,11,tzinfo=__import__("datetime").timezone.utc))
            second=update_zone_tracker(packet(),state,events,now=__import__("datetime").datetime(2026,1,1,12,tzinfo=__import__("datetime").timezone.utc))
            third=update_zone_tracker(packet("FILLED",True),state,events,now=__import__("datetime").datetime(2026,1,1,13,tzinfo=__import__("datetime").timezone.utc))
            self.assertEqual(first["latest_events"]["events"][0]["event"],"NEW_ZONE")
            self.assertEqual(second["latest_events"]["event_count"],0)
            self.assertIn("TO_INVERTED",third["latest_events"]["events"][0]["event"])

    def test_missing_zone_expires_after_configured_cycles(self):
        with tempfile.TemporaryDirectory() as td:
            state=Path(td)/"state.json";events=Path(td)/"events.json"
            update_zone_tracker(packet(),state,events,expire_after_cycles=2)
            update_zone_tracker({"timeframes":{"H1":{"fair_value_gaps":[]}}},state,events,expire_after_cycles=2)
            result=update_zone_tracker({"timeframes":{"H1":{"fair_value_gaps":[]}}},state,events,expire_after_cycles=2)
            self.assertEqual(result["latest_events"]["events"][0]["state"],"EXPIRED")


if __name__=="__main__":
    unittest.main()