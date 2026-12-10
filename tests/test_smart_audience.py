import unittest

import pandas as pd

from gympulse_smart_comms import recommend_audience


class SmartAudienceTests(unittest.TestCase):
    def setUp(self):
        self.roster = pd.DataFrame([
            {"id": "inactive", "full_name": "A", "days_since_last_visit": 20,
             "visits_last_30_days": 0, "visits_previous_30_days": 8, "attendance_change": -8},
            {"id": "declining", "full_name": "B", "days_since_last_visit": 4,
             "visits_last_30_days": 2, "visits_previous_30_days": 8, "attendance_change": -6},
            {"id": "steady", "full_name": "C", "days_since_last_visit": 1,
             "visits_last_30_days": 12, "visits_previous_30_days": 10, "attendance_change": 2,
             "email": "c@example.com"},
            {"id": "improving", "full_name": "D", "days_since_last_visit": 2,
             "visits_last_30_days": 5, "visits_previous_30_days": 1, "attendance_change": 4,
             "email": "d@example.com"},
        ])

    def test_win_back_segments_are_explainable_and_not_double_counted(self):
        segments, audience = recommend_audience(self.roster, "Win-back")
        self.assertEqual([s["name"] for s in segments],
                         ["Inactive for 14+ days", "Declining attendance"])
        self.assertEqual(set(audience["id"]), {"inactive", "declining"})
        self.assertEqual(sum(s["count"] for s in segments), len(audience))

    def test_consistency_recognition_prioritises_attendance_milestone(self):
        segments, audience = recommend_audience(self.roster, "Consistency recognition")
        self.assertEqual([s["name"] for s in segments],
                         ["Attendance milestone", "Improving consistency"])
        self.assertEqual(set(audience["id"]), {"steady", "improving"})

    def test_newsletter_requires_an_email_address_for_recommendation(self):
        segments, audience = recommend_audience(self.roster, "Newsletter")
        self.assertEqual(segments[0]["name"], "Members with an email address")
        self.assertEqual(set(audience["id"]), {"steady", "improving"})

    def test_seasonal_greeting_includes_current_scored_roster(self):
        segments, audience = recommend_audience(self.roster, "Seasonal greeting")
        self.assertEqual(segments[0]["count"], len(self.roster))
        self.assertEqual(set(audience["id"]), set(self.roster["id"]))


if __name__ == "__main__":
    unittest.main()
