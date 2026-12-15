import unittest
from app.scraper import parse_crex_over, infer_crex_innings


class CrexInningsDetectionTests(unittest.TestCase):
    def test_cricket_over_notation_16_4(self):
        self.assertAlmostEqual(parse_crex_over('16.4'), 16 + 4 / 6)

    def test_first_innings_when_other_team_row_says_yet_to_bat(self):
        innings, batting = infer_crex_innings(
            ['JKB 72-8 16.4', 'CWR Yet to bat'],
            [True, False], ['16.4', ''], 'JKB 72-8 16.4 CWR Yet to bat'
        )
        self.assertEqual((innings, batting), (1, 0))

    def test_first_innings_fallback_when_yet_to_bat_is_only_on_card_text(self):
        innings, batting = infer_crex_innings(
            ['JKB 72-8 16.4', 'CWR'], [True, False], ['16.4', ''],
            'JKB 72-8 16.4 CWR Yet to bat'
        )
        self.assertEqual((innings, batting), (1, 0))

    def test_second_innings_when_no_yet_to_bat_and_one_active_team(self):
        innings, batting = infer_crex_innings(
            ['JKB 100-10 20.0', 'CWR 40-2 5.3'],
            [False, True], ['20.0', '5.3'], 'JKB 100-10 20.0 CWR 40-2 5.3'
        )
        self.assertEqual((innings, batting), (2, 1))


if __name__ == '__main__':
    unittest.main()
