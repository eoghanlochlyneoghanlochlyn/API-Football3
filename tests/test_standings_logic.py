import unittest
from unittest.mock import patch

import test_bzzoiro
from standings_renderer import _draw_score, _event_score, _rtl_team_positions, _zone_color
from translations import competition_fa, stage_fa


class StandingsLogicTests(unittest.TestCase):
    def test_competition_names_are_persian(self):
        self.assertEqual(competition_fa("England FA Cup"), "جام حذفی انگلیس")
        self.assertEqual(competition_fa("Champions League"), "لیگ قهرمانان اروپا")

    def test_round_names_are_persian(self):
        self.assertEqual(stage_fa("Quarterfinals"), "یک‌چهارم نهایی")
        self.assertEqual(stage_fa("Round 2"), "دور دوم")
        self.assertEqual(stage_fa("Knockout phase play-offs"), "پلی‌آف حذفی")
        self.assertEqual(stage_fa("Knockout playoff round"), "پلی‌آف حذفی")
        self.assertEqual(stage_fa("League phase", "League phase · Matchday 3"), "هفته ۳ مرحله لیگ")

    def test_early_domestic_cup_rounds_are_skipped(self):
        self.assertTrue(test_bzzoiro.skip_stage({"stage": "preliminary", "stage_name": "Preliminary"}, "domestic-cup"))
        self.assertTrue(test_bzzoiro.skip_stage({"stage": "round-1", "stage_name": "Round 1"}, "domestic-cup"))
        self.assertFalse(test_bzzoiro.skip_stage({"stage": "round-2", "stage_name": "Round 2"}, "domestic-cup"))

    def test_only_pre_league_uefa_stages_are_skipped(self):
        season = {"stages": [
            {"stage": "qualification-round-2", "stage_name": "Qualification round 2"},
            {"stage": "playoff-round", "stage_name": "Pre-league qualifying playoff"},
            {"stage": "league-phase", "stage_name": "League phase"},
            {"stage": "knockout-playoff-round", "stage_name": "Knockout playoff round"},
            {"stage": "round-of-16", "stage_name": "Round of 16"},
        ]}
        self.assertTrue(test_bzzoiro.skip_stage(season["stages"][0], "uefa", season))
        self.assertTrue(test_bzzoiro.skip_stage(season["stages"][1], "uefa", season))
        self.assertTrue(test_bzzoiro.skip_stage(season["stages"][2], "uefa", season))
        self.assertFalse(test_bzzoiro.skip_stage(season["stages"][3], "uefa", season))
        self.assertFalse(test_bzzoiro.skip_stage(season["stages"][4], "uefa", season))

    def test_zone_colors_use_api_color_or_promotion_types(self):
        self.assertEqual(_zone_color({"zone": {"type": "promotion"}}), "#2878B5")
        self.assertEqual(_zone_color({"zone": {"type": "playoff"}}), "#B9852D")
        self.assertEqual(_zone_color({"zone": {"type": "promotion", "color": "#123456"}}), "#123456")

    def test_home_team_is_on_right_for_rtl_reading(self):
        home_logo_x, away_logo_x, home_text_x, away_text_x = _rtl_team_positions()
        self.assertGreater(home_logo_x, away_logo_x)
        self.assertGreater(home_text_x, away_text_x)

    def test_score_is_rendered_away_left_home_right(self):
        captured = {}
        with patch(
            "standings_renderer._draw",
            side_effect=lambda *args, **kwargs: captured.update({"args": args, "kwargs": kwargs}),
        ):
            _draw_score(object(), (800, 300), {"home_score": 2, "away_score": 1})
        # The LTR-rendered string puts away on the left and home on the right.
        self.assertEqual(captured["args"][2], "۱ : ۲")
        self.assertEqual(captured["kwargs"].get("direction"), "ltr")

    def test_score_display_matches_rtl_team_order(self):
        self.assertEqual(_event_score({"home_score": 2, "away_score": 1}), "۱ : ۲")

    def test_penalties_and_aggregate_are_displayed(self):
        result = _event_score({
            "home_score": 1,
            "away_score": 1,
            "penalty_shootout": {"home": 4, "away": 3},
            "_aggregate": {"home": 3, "away": 2},
        })
        self.assertIn("پنالتی ۳ - ۴", result)
        self.assertIn("مجموع ۲ - ۳", result)

    def test_extra_time_is_added_to_regulation_score(self):
        self.assertEqual(
            test_bzzoiro.score_pair({
                "home_score": 1,
                "away_score": 1,
                "extra_time_score": {"home": 1, "away": 0},
            }),
            (2, 1),
        )

    def test_two_leg_aggregate_respects_team_identity(self):
        first = {
            "id": 101, "home_team_id": 10, "away_team_id": 20,
            "home_score": 1, "away_score": 0,
        }
        second = {
            "id": 102, "home_team_id": 20, "away_team_id": 10,
            "home_score": 1, "away_score": 1, "previous_leg_event_id": 101,
        }
        details = {101: first, 102: second}
        with patch.object(test_bzzoiro, "api_get", side_effect=lambda path: details[int(path.strip("/").split("/")[-1])]):
            enriched = test_bzzoiro.enrich_knockout_events(
                {"id": 1}, {"stage": "semifinals"}, [first, second]
            )
        self.assertEqual(enriched[0]["_leg_label"], "بازی رفت")
        self.assertEqual(enriched[1]["_leg_label"], "بازی برگشت")
        self.assertEqual(enriched[1]["_aggregate"], {"home": 1, "away": 2})


if __name__ == "__main__":
    unittest.main()
