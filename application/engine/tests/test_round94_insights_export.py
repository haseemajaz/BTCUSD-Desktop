"""Round 94 Bundle C: journal insights completion + visibility export."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alert_visibility import (append_delivery_entry, format_alert_history_csv,
                              format_delivery_csv, read_delivery_log)
from journal_insights import format_journal_text, session_name, summarize

ENGINE = Path(__file__).resolve().parent.parent


def trade(tid, opened, status="WIN", pnl=2.0, timeframe="M15"):
    return {"id": tid, "symbol": "BTCUSD", "side": "BUY",
            "timeframe": timeframe, "pattern": "Breakout",
            "status": status, "pnl_r": pnl, "opened_utc": opened,
            "closed_utc": opened, "entry": 100.0, "sl": 99.0,
            "tp": 102.0, "exit_price": 102.0, "reason": "sampled",
            "journal_tags": "", "journal_note": ""}


class BySessionTests(unittest.TestCase):
    def test_window_boundaries(self):
        self.assertEqual(session_name("2026-12-10T00:00:00+00:00"),
                         "Asian (00-02 UTC)")
        self.assertEqual(session_name("2026-12-10T01:59:00+00:00"),
                         "Asian (00-02 UTC)")
        self.assertEqual(session_name("2026-12-10T02:00:00+00:00"),
                         "Outside windows (UTC)")
        self.assertEqual(session_name("2026-12-10T07:00:00+00:00"),
                         "London (07-09 UTC)")
        self.assertEqual(session_name("2026-12-10T09:00:00+00:00"),
                         "Outside windows (UTC)")
        self.assertEqual(session_name("2026-12-10T12:30:00+00:00"),
                         "New York (12-14 UTC)")
        self.assertEqual(session_name("2026-12-10T14:00:00+00:00"),
                         "Outside windows (UTC)")
        self.assertEqual(session_name("junk"), "Outside windows (UTC)")
        self.assertEqual(session_name(None), "Outside windows (UTC)")

    def test_by_session_aggregation_order_and_decided(self):
        trades = [
            trade(1, "2026-12-10T08:00:00+00:00", "WIN", 2.0),
            trade(2, "2026-12-10T08:30:00+00:00", "LOSS", -1.0),
            trade(3, "2026-12-10T01:00:00+00:00", "OPEN", None),
            trade(4, "2026-12-10T20:00:00+00:00", "WIN", 1.0),
        ]
        summary = summarize(trades)
        rows = summary["by_session"]
        self.assertEqual([r["name"] for r in rows],
                         ["Asian (00-02 UTC)", "London (07-09 UTC)",
                          "Outside windows (UTC)"])
        london = rows[1]
        self.assertEqual((london["count"], london["decided"]), (2, 2))
        self.assertEqual(london["win_rate"], 50.0)
        self.assertEqual(london["total_r"], 1.0)
        self.assertIsNone(rows[0]["win_rate"])  # OPEN only: no fake 0%
        self.assertEqual(sum(r["count"] for r in rows), len(trades))

    def test_text_export_renders_timeframe_and_session(self):
        trades = [trade(1, "2026-12-10T08:00:00+00:00"),
                  trade(2, "2026-12-10T13:00:00+00:00", "LOSS", -1.0, "H1")]
        text = format_journal_text(trades, summarize(trades), {})
        self.assertIn("By timeframe:", text)
        self.assertIn("M15: n=1", text)
        self.assertIn("By session (opened, UTC):", text)
        self.assertIn("London (07-09 UTC): n=1", text)
        self.assertIn("New York (12-14 UTC): n=1", text)

    def test_workspace_strip_renders_both(self):
        text = (ENGINE / "workspace.html").read_text(encoding="utf-8")
        self.assertIn("ins.by_timeframe", text)
        self.assertIn("ins.by_session", text)
        self.assertIn("By session (opened, UTC):", text)


class VisibilityExportTests(unittest.TestCase):
    def test_delivery_csv_count_and_formula_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "webhook_deliveries.jsonl"
            append_delivery_entry(path, {
                "time_utc": "2026-12-11T10:00:00+00:00", "kind": "alert",
                "outcome": "delivered", "http_status": 204})
            csv_text = format_delivery_csv(read_delivery_log(path))
        self.assertIn("1 entries", csv_text)
        self.assertIn("time_utc,kind,outcome,http_status", csv_text)
        self.assertIn("delivered,204", csv_text)

    def test_alert_csv_formula_neutralised_and_counted(self):
        csv_text = format_alert_history_csv(
            [{"time_utc": "2026-12-11T10:00:00+00:00",
              "event_type": "news_block", "pattern": "=2+2",
              "timeframe": "M15", "side": "BUY", "grade": "A",
              "ranking_score": 80, "reason": "@SUM(A1)"}],
            verified_rows=7)
        self.assertIn("1 alerts from 7 verified audit rows", csv_text)
        self.assertIn("'=2+2", csv_text)
        self.assertIn("'@SUM(A1)", csv_text)

    def test_export_routes_csv_and_bad_format_400(self):
        import server
        from audit_log import AuditLogger
        client = server.app.test_client()
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            append_delivery_entry(data_dir / "webhook_deliveries.jsonl", {
                "time_utc": "2026-12-11T10:00:00+00:00", "kind": "test",
                "outcome": "delivered", "http_status": 200})
            AuditLogger(data_dir / "audit_events.jsonl").write(
                "news_block", {"pattern": "Breakout", "reason": "CPI"})
            with patch.object(server, "DATA_DIR", data_dir):
                hook = client.get("/api/webhook/status?format=csv")
                alerts = client.get("/api/alerts/history?format=csv")
                bad_hook = client.get("/api/webhook/status?format=xml")
                bad_alerts = client.get(
                    "/api/alerts/history?format=csv&format=json")
        self.assertEqual(hook.status_code, 200)
        self.assertIn("text/csv", hook.content_type)
        self.assertIn("1 entries", hook.get_data(as_text=True))
        self.assertEqual(alerts.status_code, 200)
        self.assertIn("1 alerts from 1 verified audit rows",
                      alerts.get_data(as_text=True))
        self.assertEqual(bad_hook.status_code, 400)
        self.assertEqual(bad_alerts.status_code, 400)

    def test_workspace_export_buttons(self):
        text = (ENGINE / "workspace.html").read_text(encoding="utf-8")
        self.assertIn('id="exportAlertsCsv"', text)
        self.assertIn('id="exportWebhookCsv"', text)
        self.assertIn("/api/alerts/history?format=csv", text)
        self.assertIn("/api/webhook/status?format=csv", text)


if __name__ == "__main__":
    unittest.main()
