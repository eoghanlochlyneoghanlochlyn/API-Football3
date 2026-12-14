import unittest
from datetime import date
from unittest.mock import patch
import production

class ProductionSchedulingTests(unittest.TestCase):
    def test_status_normalization_and_terminal_states(self):
        self.assertEqual(production.status_of({"status":"FINISHED"}),"finished")
        self.assertTrue(production.terminal({"status":"finished"}))
        self.assertTrue(production.terminal({"status":"cancelled"}))
        self.assertTrue(production.terminal({"status":"canceled"}))
        self.assertFalse(production.terminal({"status":"live"}))
        self.assertFalse(production.terminal({"status":"postponed"}))
        self.assertTrue(production.terminal({"status":"postponed","replaced_by":44}))

    def test_event_datetime_uses_tehran_calendar_date(self):
        value=production.event_datetime({"event_date":"2026-12-14T20:45:00+00:00"})
        self.assertEqual(value.date(),date(2026,12,15))

    def test_resolves_season_covering_today(self):
        payload={"seasons":[
            {"id":1,"name":"2025/26","start_date":"2025-07-01","end_date":"2026-06-30"},
            {"id":2,"name":"2026/27","start_date":"2026-07-01","end_date":"2027-06-30"}]}
        with patch.object(production.core,"api_get",return_value=payload):
            result=production.resolve_current_season({"id":8,"name":"League"},date(2026,12,14))
        self.assertEqual(result["id"],2)

    def test_fingerprint_is_stable(self):
        self.assertEqual(production.digest({"x":1,"y":2}),production.digest({"y":2,"x":1}))
        self.assertNotEqual(production.digest({"x":1}),production.digest({"x":2}))

if __name__=="__main__":
    unittest.main()
