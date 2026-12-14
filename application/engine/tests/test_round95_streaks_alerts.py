"""Round 95 Bundle B: journal streaks + alert-history filtering."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alert_visibility import format_alert_history_csv, summarize_audit_events
from journal_insights import format_journal_text, summarize

ENGINE = Path(__file__).resolve().parent.parent


def trade(tid, opened, status, pnl):
    return {"id": tid, "symbol": "BTCUSD", "side": "BUY",
            "timeframe": "M15", "pattern": "Breakout", "status": status,
            "pnl_r": pnl, "opened_utc": opened, "closed_utc": opened,
            "entry": 100.0, "sl": 99.0, "tp": 102.0,
            "exit_price": 102.0 if status == "WIN" else 99.0,
            "reason": "sampled", "journal_tags": "", "journal_note": ""}


class StreakTests(unittest.TestCase):
    def test_current_and_longest_decided_only_chronological(self):
        # Input is newest-first (journal order); streaks must read
        # chronologically. OPEN/INCONCLUSIVE neither break nor count.
        trades = [
            trade(6, "2026-12-10T15:00:00+00:00", "WIN", 2.0),
            trade(5, "2026-12-10T14:00:00+00:00", "OPEN", None),
            trade(4, "2026-12-10T13:00:00+00:00", "WIN", 2.0),
            trade(3, "2026-12-10T12:00:00+00:00", "INCONCLUSIVE", None),
            trade(2, "2026-12-10T11:00:00+00:00", "LOSS", -1.0),
            trade(1, "2026-12-10T10:00:00+00:00", "LOSS", -1.0),
        ]
        streaks = summarize(trades)["streaks"]
        self.assertEqual(streaks["current_outcome"], "WIN")
        self.assertEqual(streaks["current_count"], 2)
        self.assertEqual(streaks["longest_win"], 2)
        self.assertEqual(streaks["longest_loss"], 2)
        self.assertEqual(streaks["decided"], 4)

    def test_longest_loss_and_current_loss(self):
        trades = [
            trade(1, "2026-12-10T10:00:00+00:00", "WIN", 2.0),
            trade(2, "2026-12-10T11:00:00+00:00", "LOSS", -1.0),
            trade(3, "2026-12-10T12:00:00+00:00", "LOSS", -1.0),
            trade(4, "2026-12-10T13:00:00+00:00", "LOSS", -1.0),
        ]
        streaks = summarize(trades)["streaks"]
        self.assertEqual(
            (streaks["current_outcome"], streaks["current_count"],
             streaks["longest_win"], streaks["longest_loss"]),
            ("LOSS", 3, 1, 3))

    def test_empty_and_undecided_honest(self):
        for trades in ([], [trade(1, "2026-12-10T10:00:00+00:00",
                                   "OPEN", None)]):
            streaks = summarize(trades)["streaks"]
            self.assertIsNone(streaks["current_outcome"])
            self.assertEqual(streaks["current_count"], 0)
            self.assertEqual(streaks["decided"], 0)
        text = format_journal_text([], summarize([]), {})
        self.assertIn("no decided trades yet", text)

    def test_text_export_streak_line_and_strip(self):
        trades = [trade(1, "2026-12-10T10:00:00+00:00", "WIN", 2.0)]
        text = format_journal_text(trades, summarize(trades), {})
        self.assertIn(
            "Streaks (decided only; open/inconclusive ignored): "
            "current 1 win, longest 1 wins / 0 losses.", text)
        workspace = (ENGINE / "workspace.html").read_text(
            encoding="utf-8")
        self.assertIn("ins.streaks", workspace)
        self.assertIn(
            "Streaks (decided only; open/inconclusive ignored)",
            workspace)


def audit_rows():
    return [
        {"event_type": "signal_decision", "pattern": "Breakout",
         "timeframe": "M15", "side": "BUY", "grade": "A",
         "event_time_utc": "2026-12-11T10:00:00+00:00"},
        {"event_type": "vote_block", "pattern": "Pullback",
         "timeframe": "H1", "signal": "SELL",
         "vote": {"reason": "groups disagree"},
         "event_time_utc": "2026-12-11T11:00:00+00:00"},
        {"event_type": "news_block", "pattern": "Breakout",
         "timeframe": "M15", "side": "BUY", "reason": "CPI",
         "event_time_utc": "2026-12-11T12:00:00+00:00"},
        {"event_type": "news_block", "pattern": "Pullback",
         "timeframe": "H1", "side": "SELL", "reason": "FOMC",
         "event_time_utc": "2026-12-11T13:00:00+00:00"},
    ]


class AlertFilterTests(unittest.TestCase):
    def test_filter_by_event_side_timeframe_before_limit(self):
        rows = audit_rows()
        out = summarize_audit_events(rows, event_type="news_block")
        self.assertEqual([r["reason"] for r in out], ["FOMC", "CPI"])
        out = summarize_audit_events(rows, side="BUY")
        self.assertEqual([r["event_type"] for r in out],
                         ["news_block", "signal_decision"])
        out = summarize_audit_events(rows, timeframe="H1", limit=1)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["event_type"], "news_block")
        out = summarize_audit_events(
            rows, event_type="news_block", side="BUY",
            timeframe="M15")
        self.assertEqual([r["reason"] for r in out], ["CPI"])

    def test_bad_filters_raise(self):
        rows = audit_rows()
        for kwargs in ({"event_type": "health_snapshot"},
                       {"event_type": "evil"}, {"side": "LONG"},
                       {"timeframe": "M2"}):
            with self.assertRaises(ValueError):
                summarize_audit_events(rows, **kwargs)

    def test_csv_states_filters(self):
        csv_text = format_alert_history_csv(
            summarize_audit_events(audit_rows(),
                                   event_type="news_block"),
            verified_rows=4,
            filters={"event_type": "news_block", "side": "",
                     "timeframe": ""})
        self.assertIn("2 alerts from 4 verified audit rows; "
                      "filters: event_type=news_block", csv_text)

    def test_route_filters_and_error_arms(self):
        import server
        from audit_log import AuditLogger
        client = server.app.test_client()
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            logger = AuditLogger(data_dir / "audit_events.jsonl")
            logger.write("news_block", {"pattern": "Breakout",
                                        "side": "BUY",
                                        "timeframe": "M15",
                                        "reason": "CPI"})
            logger.write("vote_block", {"pattern": "Pullback",
                                        "signal": "SELL",
                                        "timeframe": "H1",
                                        "vote": {"reason": "disagree"}})
            with patch.object(server, "DATA_DIR", data_dir):
                ok = client.get(
                    "/api/alerts/history?event_type=news_block")
                side = client.get("/api/alerts/history?side=SELL")
                csv_resp = client.get(
                    "/api/alerts/history?format=csv&side=BUY")
                bad = client.get(
                    "/api/alerts/history?event_type=health_snapshot")
                bad_side = client.get("/api/alerts/history?side=LONG")
                dup = client.get(
                    "/api/alerts/history?side=BUY&side=SELL")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual([a["event_type"] for a in ok.json["alerts"]],
                         ["news_block"])
        self.assertEqual(ok.json["filters"]["event_type"], "news_block")
        self.assertEqual([a["event_type"] for a in side.json["alerts"]],
                         ["vote_block"])
        self.assertIn("filters: side=BUY",
                      csv_resp.get_data(as_text=True))
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad_side.status_code, 400)
        self.assertEqual(dup.status_code, 400)

    def test_workspace_filter_selects_persisted(self):
        text = (ENGINE / "workspace.html").read_text(encoding="utf-8")
        for needle in ('id="alertEventFilter"', 'id="alertSideFilter"',
                       'id="alertTimeframeFilter"',
                       "btcusd_workspace_alert_filters",
                       "restoreAlertFilters()",
                       "alertHistoryQuery(10)",
                       "alertHistoryQuery(200)",
                       '"alertTimeframeFilter"',
                       'timeframe=" + encodeURIComponent(timeframe)'):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
