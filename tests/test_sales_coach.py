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
        self.assertEqual(list(plan), [WED + timedelta(days=i) for i in range(4)])   # Wed to Sat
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

    def test_week_runs_monday_to_saturday_and_sunday_plans_next_week(self):
        sat, sun = WED + timedelta(days=3), WED + timedelta(days=4)
        self.assertEqual(coach.week_days(sat)[-1], sat)
        self.assertEqual(len(coach.week_days(sat)), 6)
        self.assertEqual(coach.week_days(sun)[0], WED + timedelta(days=5))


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


class NotesTests(unittest.TestCase):
    def test_work_day_skips_sunday_and_holidays(self):
        self.assertEqual(coach.work_day(date(2026, 12, 25)), date(2026, 12, 28))   # Fri Xmas, Sat Boxing Day, Sun
        self.assertEqual(coach.work_day(date(2027, 1, 1)), date(2027, 1, 2))       # New Year's Day to Saturday
        self.assertEqual(coach.work_day(WED), WED)

    def test_clean_item_checks_id_outcome_and_date(self):
        ids = {"p1"}
        it = coach._clean_notes_item({"prospect_id": "made-up", "gym_name": "Iron Den", "outcome": "??",
                                      "follow_up_date": "2026-12-10", "channel": "Fax", "message": "Hi"}, ids, WED)
        self.assertEqual(it["prospect_id"], "")
        self.assertEqual(it["outcome"], "interested")
        self.assertEqual(it["follow_up"], WED + timedelta(days=1))                  # past date moved forward
        self.assertEqual(it["channel"], "WhatsApp")
        no = coach._clean_notes_item({"prospect_id": "p1", "outcome": "no", "follow_up_date": "2027-01-05",
                                      "message": "x"}, ids, WED)
        self.assertEqual((no["prospect_id"], no["follow_up"], no["message"]), ("p1", None, ""))

    def test_save_updates_known_adds_new_and_keeps_message(self):
        db = DB()
        known = pr("p1", "Contacted")
        items = [{"prospect_id": "p1", "outcome": "not_now", "summary": "Busy till January",
                  "follow_up": date(2027, 1, 4), "next_action": "Call Ini", "message": "Hi Ini, happy holidays."},
                 {"prospect_id": "", "gym_name": "Iron Den", "city": "Calabar", "contact_name": "", "phone": "",
                  "outcome": "no_answer", "summary": "", "follow_up": None, "next_action": "", "message": ""}]
        with patch.object(DB, "execute", lambda self: type("R", (), {"data": [pr("new1")]})()):
            up, add = coach.save_notes(db, "sp1", items, [known], WED)
        self.assertEqual((up, add), (1, 1))
        new_rows = [r for t, r in db.inserts if t == "sales_prospects"]
        self.assertEqual(new_rows[0]["gym_name"], "Iron Den")
        p1 = [r for t, r in db.updates if t == "sales_prospects"][0]
        self.assertEqual((p1["status"], p1["next_action"]), ("Not now", "Call Ini"))
        self.assertTrue(p1["next_follow_up_at"].startswith("2027-01-04"))
        acts = [r for t, r in db.inserts if t == "sales_activities"]
        self.assertEqual(coach.last_message([acts[0]]), "Hi Ini, happy holidays.")
        self.assertIsNone(coach.last_message([acts[1]]))

    def test_new_gym_without_owner_is_skipped(self):
        db = DB()
        up, add = coach.save_notes(db, None, [{"prospect_id": "", "gym_name": "X", "outcome": "no_answer"}], [], WED)
        self.assertEqual((up, add, db.inserts), (0, 0, []))

    def test_read_notes_without_assistant_returns_none(self):
        with patch.object(coach, "_ask", return_value=None):
            self.assertIsNone(coach.read_notes("called Iron Den", [], WED))
