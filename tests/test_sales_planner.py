"""Weekly to-do: reading a pasted list, carrying over, and planning around holidays."""
import unittest
from datetime import date
from unittest.mock import patch

import gympulse_sales_planner as planner

SAMPLE = """GymPulse AI — Weekly To-Do List
MONDAY — New Partnerships & Outreach
\t•\t✅ Identify and call 5 new gyms in Nigeria.
\t•\t☐ Follow up with interested prospects.
WEDNESDAY — Gym Prospect Follow-ups
\t•\t✅Follow up with Zoozitti Fitness.( ms grace Said she will Check the Mail and get back to me
💔Call Giant grapes Mr Emmanuel ( he will call me back
Thu 17: the Monday call for Tuesday's gyms
\t•\tChase your Hikvision rep about RoboFitness.
"""


class ParseTests(unittest.TestCase):
    def test_days_marks_and_notes(self):
        t = planner.parse_list(SAMPLE)
        self.assertEqual([x["day"] for x in t], ["Monday", "Monday", "Wednesday", "Wednesday", "Thursday"])
        self.assertEqual([x["status"] for x in t], ["Done", "To do", "Done", "Missed", "To do"])
        self.assertEqual(t[2]["task"], "Follow up with Zoozitti Fitness.")
        self.assertIn("ms grace", t[2]["notes"])
        self.assertEqual(t[3]["notes"], "he will call me back")
        self.assertFalse(any("Weekly To-Do" in x["task"] and x["day"] != "Monday" for x in t))

    def test_add_tasks_skips_duplicates(self):
        a = [{"day": "Monday", "task": "Call EXERT", "status": "Done", "notes": ""}]
        b = [{"day": "Monday", "task": "call exert", "status": "To do", "notes": ""},
             {"day": "Tuesday", "task": "Call EXERT", "status": "To do", "notes": ""}]
        self.assertEqual(len(planner.add_tasks(a, b)), 2)


class PlanTests(unittest.TestCase):
    def test_christmas_week_has_no_friday_or_saturday(self):
        self.assertEqual(planner._open_days(date(2026, 12, 21)), ["Monday", "Tuesday", "Wednesday", "Thursday"])
        self.assertEqual(len(planner._open_days(date(2027, 1, 4))), 6)

    def test_rule_plan_carries_over_and_moves_off_holidays(self):
        this = [{"day": "Monday", "task": "Done thing", "status": "Done", "notes": ""},
                {"day": "Friday", "task": "Call Favour", "status": "Missed", "notes": "will call back"}]
        prospects = [{"gym_name": "Example Gym", "status": "Not now", "next_follow_up_at": "2026-12-22T09:00:00+01:00",
                      "next_action": "Book January"},
                     {"gym_name": "Closed", "status": "Lost", "next_follow_up_at": "2026-12-22"}]
        plan = planner.rule_plan(this, prospects, date(2026, 12, 21))
        self.assertEqual([(p["day"], p["task"]) for p in plan],
                         [("Thursday", "Call Favour"), ("Tuesday", "Example Gym: Book January")])
        self.assertTrue(plan[0]["notes"].startswith("Carried over"))

    def test_plan_falls_back_without_assistant(self):
        with patch.object(planner.coach, "_ask", return_value=None):
            plan, by_ai = planner.plan_next_week(
                [{"day": "Monday", "task": "Call X", "status": "To do", "notes": ""}], "", [], date(2026, 12, 21))
        self.assertFalse(by_ai)
        self.assertEqual(plan[0]["task"], "Call X")


if __name__ == "__main__":
    unittest.main()
