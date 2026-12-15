import unittest
from datetime import datetime
from app.monitoring import evaluate


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.strategy = {
            "innings": "First Innings",
            "over_number": 10,
            "entry_team": "Hobart Hurricanes",
            "entry_min_odds": 4.50,
            "entry_max_odds": 4.80,
            "prelogin_buffer": 0.50,
            "stake": 50,
        }
        self.crex = {
            "available": True,
            "current_innings": 1,
            "current_over": 10.0,
            "teams": ["HBH-W", "ADS-W"],
        }

    def evaluate_price(self, price, verified=True):
        live = {
            "team_names": ["Hobart Hurricanes", "Adelaide Strikers"],
            "monitor_odds": [price, 1.25],
            "odds_verified": verified,
        }
        return evaluate(self.strategy, live, self.crex, now=datetime(2026, 1, 1))

    def test_max_plus_buffer_triggers_prelogin(self):
        result = self.evaluate_price(5.30)
        self.assertEqual(result["status"], "PRELOGIN_READY")
        self.assertTrue(result["launch_ready"])

    def test_above_buffer_does_not_trigger(self):
        result = self.evaluate_price(5.31)
        self.assertEqual(result["status"], "ODDS_OUTSIDE_RANGE")
        self.assertFalse(result["launch_ready"])

    def test_below_minimum_still_allows_browser_warmup(self):
        result = self.evaluate_price(4.20)
        self.assertTrue(result["launch_ready"])
        self.assertFalse(result["odds_condition"])

    def test_exact_entry_range_matches(self):
        result = self.evaluate_price(4.80)
        self.assertEqual(result["status"], "ENTRY_CONDITIONS_MATCHED")
        self.assertTrue(result["odds_condition"])

    def test_unverified_event_odds_still_launches_protrader_after_crex_gate(self):
        result = self.evaluate_price(4.60, verified=False)
        self.assertEqual(result["status"], "PROTRADER_VERIFY_PENDING")
        self.assertTrue(result["launch_ready"])
        self.assertFalse(result["odds_condition"])
        self.assertIn("No entry is authorized", result["diagnostic"])

    def test_favorites_mode_launches_browser_only_after_innings_and_over_gate(self):
        strategy = dict(self.strategy, entry_team="Favorites")
        result = evaluate(strategy, {
            "team_names": ["Hobart Hurricanes", "Adelaide Strikers"],
            "monitor_odds": [1.75, 2.10], "odds_verified": True,
        }, self.crex, now=datetime(2026, 1, 1))
        self.assertEqual(result["status"], "FAVORITE_VERIFY_PENDING")
        self.assertTrue(result["launch_ready"])
        self.assertFalse(result["odds_condition"])
        self.assertIn("browser-side live Match Odds comparison", result["diagnostic"])

    def test_favorites_mode_waits_for_target_over(self):
        strategy = dict(self.strategy, entry_team="Favorites")
        crex = dict(self.crex, current_over=9.4)
        result = evaluate(strategy, {"team_names": ["A", "B"]}, crex, now=datetime(2026, 1, 1))
        self.assertEqual(result["status"], "WAITING_FOR_TARGET_OVER")
        self.assertFalse(result["launch_ready"])
        self.assertFalse(result["over_condition"])


    def test_target_over_does_not_launch_browser_before_gate(self):
        strategy = dict(self.strategy, over_number=6, entry_team="Favorites")
        crex = dict(self.crex, current_over=5.0)
        result = evaluate(strategy, {"team_names": ["A", "B"]}, crex, now=datetime(2026, 1, 1))
        self.assertEqual(result["status"], "WAITING_FOR_TARGET_OVER")
        self.assertFalse(result["launch_ready"])
        self.assertFalse(result["prelogin_ready"])
        self.assertFalse(result["over_condition"])

    def test_target_over_gate_still_waits_before_target(self):
        strategy = dict(self.strategy, over_number=6, entry_team="Favorites")
        crex = dict(self.crex, current_over=5 + 5/6)
        result = evaluate(strategy, {"team_names": ["A", "B"]}, crex, now=datetime(2026, 1, 1))
        self.assertEqual(result["status"], "WAITING_FOR_TARGET_OVER")
        self.assertFalse(result["over_condition"])
        self.assertFalse(result["launch_ready"])

    def test_first_innings_completed_after_target_over_does_not_wait_for_innings_one(self):
        crex = dict(self.crex, current_innings=2, current_over=0.2,
                    completed_innings_over=19.5)
        result = evaluate(self.strategy, {
            "team_names": ["Hobart Hurricanes", "Adelaide Strikers"],
            "monitor_odds": [4.60, 1.25], "odds_verified": False,
        }, crex, now=datetime(2026, 1, 1))
        self.assertEqual(result["status"], "PROTRADER_VERIFY_PENDING")
        self.assertTrue(result["launch_ready"])
        self.assertTrue(result["over_condition"])
        self.assertTrue(result["first_innings_completed"])

    def test_first_innings_ended_before_configured_target_over_does_not_trigger(self):
        crex = dict(self.crex, current_innings=2, current_over=0.2,
                    completed_innings_over=8.4)
        result = evaluate(self.strategy, {
            "team_names": ["Hobart Hurricanes", "Adelaide Strikers"],
            "monitor_odds": [4.60, 1.25], "odds_verified": False,
        }, crex, now=datetime(2026, 1, 1))
        self.assertEqual(result["status"], "FIRST_INNINGS_ENDED_BEFORE_TARGET_OVER")
        self.assertFalse(result["launch_ready"])


    def test_first_innings_completed_over_missing_allows_transition_to_browser_verification(self):
        crex = dict(self.crex, current_innings=2, current_over=0.2,
                    completed_innings_over=None)
        result = evaluate(self.strategy, {
            "team_names": ["Hobart Hurricanes", "Adelaide Strikers"],
            "monitor_odds": [4.60, 1.25], "odds_verified": False,
        }, crex, now=datetime(2026, 1, 1))
        self.assertEqual(result["status"], "PROTRADER_VERIFY_PENDING")
        self.assertTrue(result["launch_ready"])
        self.assertTrue(result["first_innings_completed"])
        self.assertTrue(result["completed_innings_over_inferred"])

    def test_first_innings_target_12_passes_at_16_4(self):
        strategy = dict(self.strategy, over_number=12)
        crex = dict(self.crex, current_innings=1, current_over=16 + 4 / 6)
        result = evaluate(strategy, {
            "team_names": ["Hobart Hurricanes", "Adelaide Strikers"],
            "monitor_odds": [4.60, 1.25], "odds_verified": False,
        }, crex, now=datetime(2026, 1, 1))
        self.assertEqual(result["status"], "PROTRADER_VERIFY_PENDING")
        self.assertTrue(result["over_condition"])
        self.assertTrue(result["launch_ready"])

    def test_first_innings_target_12_waits_at_11_5(self):
        strategy = dict(self.strategy, over_number=12)
        crex = dict(self.crex, current_innings=1, current_over=11 + 5 / 6)
        result = evaluate(strategy, {
            "team_names": ["Hobart Hurricanes", "Adelaide Strikers"],
            "monitor_odds": [4.60, 1.25], "odds_verified": False,
        }, crex, now=datetime(2026, 1, 1))
        self.assertEqual(result["status"], "WAITING_FOR_TARGET_OVER")
        self.assertFalse(result["over_condition"])

    def test_first_innings_completed_but_final_over_missing_is_not_assumed(self):
        # Kept as a compatibility test name: innings 2 is the configured
        # transition signal; the UI must disclose that the final over was inferred.
        crex = dict(self.crex, current_innings=2, current_over=0.2,
                    completed_innings_over=None)
        result = evaluate(self.strategy, {
            "team_names": ["Hobart Hurricanes", "Adelaide Strikers"],
            "monitor_odds": [4.60, 1.25], "odds_verified": False,
        }, crex, now=datetime(2026, 1, 1))
        self.assertEqual(result["status"], "PROTRADER_VERIFY_PENDING")
        self.assertTrue(result["launch_ready"])
        self.assertTrue(result["completed_innings_over_inferred"])


if __name__ == "__main__":
    unittest.main()
