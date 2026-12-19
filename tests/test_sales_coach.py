"""Sales assistant: the week's calls, logging a call, and next week's follow-ups."""
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import gympulse_sales_coach as coach

WED = date(2026, 12, 16)          # a Wednesday


def pr(i, status="Identified", follow=None, last=None, **kw):
    r = {"id": i, "gym_name": f"Gym {i}", "status": status, "partner_user_id": "sp1",
         "next_follow_up_at": f"{follow.isoformat()}T09:00:00+01:00" if follow else None,
         "last_contacted_at": f"{last.isoformat()}T09:00:00+01:00" if last else None, "updated_at": "2026-12-01"}
    r.update(kw)
    return r


class DB:
    def __init__(self):
        self.updates, self.inserts = [], []

    def table(self, name):
        self.name = name
        return self

    def update(self, row):
        self.updates.append((self.name, row))
        return self

    def insert(self, row):
        self.inserts.append((self.name, row))
        return self

    def eq(self, *_):
        return self

    def execute(self):
        return type("R", (), {"data": []})()


class PlanTests(unittest.TestCase):
    def test_overdue_first_closed_left_out_and_five_a_day(self):
        ps = [pr("won", "Won"), pr("lost", "Lost"), pr("late", "Conversation", follow=WED - timedelta(days=3))]
        ps += [pr(f"n{i}") for i in range(12)]
        plan = coach.plan_week(ps, WED)
        self.assertEqual(list(plan), [WED, WED + timedelta(days=1), WED + timedelta(days=2)])
        self.assertEqual(plan[WED][0][0]["id"], "late")
        self.assertIn("overdue", plan[WED][0][1])
        self.assertTrue(all(len(v) <= coach.PER_DAY for v in plan.values()))
        ids = {p["id"] for v in plan.values() for p, _ in v}
        self.assertFalse(ids & {"won", "lost"})
        self.assertEqual(len(ids), 13)

    def test_follow_up_lands_on_its_day_and_later_weeks_wait(self):
        fri = WED + timedelta(days=2)
        plan = coach.plan_week([pr("a", "Conversation", follow=fri),
                                pr("b", "Conversation", follow=WED + timedelta(days=9))], WED)
        self.assertEqual([p["id"] for p, _ in plan[fri]], ["a"])
        self.assertEqual(sum(len(v) for v in plan.values()), 1)

    def test_recent_conversation_and_fresh_not_now_wait(self):
        plan = coach.plan_week([pr("a", "Conversation", last=WED - timedelta(days=2)),
                                pr("b", "Not now", last=WED - timedelta(days=10)),
                                pr("c", "Not now", last=WED - timedelta(days=60))], WED)
        self.assertEqual([p["id"] for v in plan.values() for p, _ in v], ["c"])

    def test_weekend_plans_next_week(self):
        sat = WED + timedelta(days=3)
        self.assertEqual(coach.week_days(sat)[0], WED + timedelta(days=5))


class LogTests(unittest.TestCase):
    def test_booked_call_moves_stage_and_logs(self):
        db = DB()
        patch_ = coach.record_call(db, "sp1", pr("a", "Contacted", conversation_notes="Old note"), "booked",
                                   "Owner Tunde, 180 members, uses a notebook", WED + timedelta(days=1), WED)
        self.assertEqual(patch_["status"], "Demo booked")
        self.assertTrue(patch_["conversation_notes"].startswith("Old note\n16 Dec: Set-up call booked. Owner Tunde"))
        self.assertTrue(patch_["next_follow_up_at"].startswith("2026-12-17"))
        name, act = db.inserts[0]
        self.assertEqual((name, act["activity_type"], act["partner_user_id"]), ("sales_activities", "demo_booked", "sp1"))

    def test_no_answer_keeps_stage_and_retries_in_two_days(self):
        p = coach.record_call(DB(), None, pr("a", "Contacted"), "no_answer", "", None, WED)
        self.assertNotIn("status", p)
        self.assertTrue(p["next_follow_up_at"].startswith("2026-12-18"))

    def test_not_interested_closes_with_no_follow_up(self):
        p = coach.record_call(DB(), None, pr("a"), "no", "Has software", None, WED)
        self.assertEqual((p["status"], p["next_follow_up_at"]), ("Lost", None))

    def test_trial_is_not_moved_back_to_conversation(self):
        p = coach.record_call(DB(), None, pr("a", "Trial active"), "interested", "", None, WED)
        self.assertNotIn("status", p)


class NextWeekTests(unittest.TestCase):
    calls = [{"prospect_id": "a", "gym": "Gym a", "stage": "Conversation", "outcome": "interested",
              "notes": "Spoke: interested", "date": "2026-12-16"},
             {"prospect_id": "b", "gym": "Gym b", "stage": "Lost", "outcome": "no", "notes": "", "date": "2026-12-16"}]

    def test_without_ai_uses_the_outcomes(self):
        with patch.object(coach, "_ask", return_value=None):
            got = coach.suggest_next_week(self.calls)
        self.assertEqual([g["prospect_id"] for g in got], ["a"])

    def test_ai_suggestions_for_unknown_gyms_are_dropped(self):
        text = '{"followups": [{"prospect_id": "a", "day": "Tuesday", "action": "Book the set-up call", "why": "Keen"},' \
               ' {"prospect_id": "zzz", "day": "Monday", "action": "x", "why": "y"}]}'
        with patch.object(coach, "_ask", return_value=text):
            got = coach.suggest_next_week(self.calls)
        self.assertEqual([(g["prospect_id"], g["day"]) for g in got], [("a", "Tuesday")])

    def test_apply_puts_them_on_next_week(self):
        db = DB()
        n = coach.apply_followups(db, [{"prospect_id": "a", "day": "Tuesday", "action": "Call", "why": ""}],
                                  [pr("a")], WED)
        self.assertEqual(n, 1)
        self.assertTrue(db.updates[0][1]["next_follow_up_at"].startswith("2026-12-22"))

    def test_this_weeks_calls_reads_outcomes_from_the_log(self):
        acts = [{"prospect_id": "a", "activity_date": "2026-12-15", "notes": "Set-up call booked. Keen"},
                {"prospect_id": "a", "activity_date": "2026-12-01", "notes": "No answer"}]
        got = coach.this_weeks_calls(acts, [pr("a")], WED)
        self.assertEqual([(c["outcome"], c["date"]) for c in got], [("booked", "2026-12-15")])


class ScriptTests(unittest.TestCase):
    def test_template_when_no_ai(self):
        with patch.object(coach, "_ask", return_value=None):
            s = coach.call_script(pr("a", pain_points="Members stop coming"), [], coach.DEFAULT_PITCH, "Ada")
        self.assertIn("Gym a", s)
        self.assertIn("Members stop coming", s)
        self.assertIn("Ada", s)


if __name__ == "__main__":
    unittest.main()
