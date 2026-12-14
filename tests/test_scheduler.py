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

    
    def test_reverse_fixture_scoreless_duplicate_is_removed(self):
        day = "2026-11-29T15:00:00+00:00"
        events = [
            {"id": 1, "status": "finished", "event_date": day,
             "home_team_id": 10, "away_team_id": 20,
             "home_score": None, "away_score": None},
            {"id": 2, "status": "finished", "event_date": day,
             "home_team_id": 20, "away_team_id": 10,
             "home_score": 1, "away_score": 3},
        ]
        kept, removed, unresolved = production.prepare_stage_events(events)
        self.assertEqual([e["id"] for e in kept], [2])
        self.assertIn("reverse_fixture_duplicate_of:2", removed["1"])
        self.assertEqual(unresolved, [])

    def test_scoreless_finished_without_replacement_blocks_stage(self):
        events = [{"id": 3, "status": "finished",
                   "event_date": "2026-11-29T15:00:00+00:00",
                   "home_team_id": 10, "away_team_id": 20,
                   "home_score": None, "away_score": None}]
        kept, removed, unresolved = production.prepare_stage_events(events)
        self.assertEqual(kept, events)
        self.assertEqual(removed, {})
        self.assertEqual([e["id"] for e in unresolved], [3])

    def test_zero_zero_is_a_valid_result(self):
        events = [{"id": 4, "status": "finished",
                   "event_date": "2026-11-29T15:00:00+00:00",
                   "home_team_id": 10, "away_team_id": 20,
                   "home_score": 0, "away_score": 0}]
        kept, removed, unresolved = production.prepare_stage_events(events)
        self.assertEqual(kept, events)
        self.assertEqual(removed, {})
        self.assertEqual(unresolved, [])

    def test_two_leg_reverse_fixtures_are_not_collapsed(self):
        day = "2026-11-29T15:00:00+00:00"
        events = [
            {"id": 5, "status": "finished", "event_date": day,
             "home_team_id": 10, "away_team_id": 20,
             "home_score": None, "away_score": None,
             "previous_leg_event_id": 99},
            {"id": 6, "status": "finished", "event_date": day,
             "home_team_id": 20, "away_team_id": 10,
             "home_score": 1, "away_score": 0,
             "previous_leg_event_id": 98},
        ]
        kept, removed, unresolved = production.prepare_stage_events(events)
        self.assertEqual(len(kept), 2)
        self.assertEqual(removed, {})
        self.assertEqual([e["id"] for e in unresolved], [5])

    def test_fingerprint_is_stable(self):
        self.assertEqual(production.digest({"x":1,"y":2}),production.digest({"y":2,"x":1}))
        self.assertNotEqual(production.digest({"x":1}),production.digest({"x":2}))

if __name__=="__main__":
    unittest.main()
