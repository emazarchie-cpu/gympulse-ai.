"""Autopilot: today's messages go out by themselves, only as the owner chose, and nobody gets two."""
import contextlib
import unittest
from datetime import timedelta
from unittest.mock import patch


import gympulse_autopilot as gap
import gympulse_ladder as gl
import gympulse_workspaces as gw

TODAY = gw.today_local()


def prof(mode="approve", hour=10, day=None):
    s = {"autopilot": {"mode": mode, "hour": hour}}
    if day is not None:
        s["autopilot_day"] = {"date": TODAY.isoformat(), **day}
    return {"id": "p1", "business_name": "Demo Gym", "full_name": "Emeka", "settings": s}


def item(mid, name="Ada Obi"):
    return {"member_id": mid, "name": name, "email": f"{mid}@mail.ng", "phone": "", "why": "Quietly slipping",
            "subject": "We've missed you", "body": f"Hi {name}"}


class Profiles:
    """Records profile settings updates."""
    def __init__(self):
        self.saved = []

    def table(self, _):
        return self

    def select(self, *_):
        return self

    def eq(self, *_):
        return self

    def limit(self, _):
        return self

    def update(self, row):
        self.saved.append(row)
        return self

    def execute(self):
        return type("R", (), {"data": []})()


class RuleTests(unittest.TestCase):
    def test_defaults_wait_for_approval(self):
        c = gap.cfg({})
        self.assertEqual((c["mode"], c["hour"]), ("approve", 10))
        self.assertFalse(gap.will_send(c, gap.day_state({})))

    def test_approved_or_auto_sends(self):
        p = prof(day={"approved": True})
        self.assertTrue(gap.will_send(gap.cfg(p), gap.day_state(p)))
        self.assertTrue(gap.will_send(gap.cfg(prof("auto")), gap.day_state(prof("auto"))))

    def test_paused_off_or_already_sent_never_sends(self):
        for p in (prof("auto", day={"paused": True}), prof("off", day={"approved": True}),
                  prof("auto", day={"sent": {"email": 2}})):
            self.assertFalse(gap.will_send(gap.cfg(p), gap.day_state(p)))

    def test_yesterdays_approval_does_not_carry_over(self):
        p = prof()
        p["settings"]["autopilot_day"] = {"date": (TODAY - timedelta(days=1)).isoformat(), "approved": True}
        self.assertFalse(gap.day_state(p)["approved"])

    def test_bad_settings_fall_back(self):
        c = gap.cfg({"settings": {"autopilot": {"mode": "spam", "hour": "x"}}})
        self.assertEqual((c["mode"], c["hour"]), ("approve", 10))

    def test_brief_says_what_will_happen(self):
        c = gap.cfg(prof())
        self.assertIn("Approve", gap.brief_line(c, gap.day_state(prof()), 3, 1))
        self.assertIn("3 messages and 1 bring-back offer", gap.brief_line(c, gap.day_state(prof()), 3, 1))
        self.assertIn("will send", gap.brief_line(gap.cfg(prof("auto")), gap.day_state({}), 2))
        self.assertEqual(gap.brief_line(gap.cfg(prof("off")), gap.day_state({}), 5), "")
        self.assertEqual(gap.brief_line(c, gap.day_state({}), 0), "")

    def test_result_line(self):
        r = {"whatsapp": 2, "email": 1, "call": 1, "failed": 0, "offers": 2}
        self.assertEqual(gap.result_line(r), "Sent 3 messages (2 WhatsApp, 1 email), plus 2 bring-back offers. "
                                             "1 to call (no WhatsApp or email we can use).")


class TodayTests(unittest.TestCase):
    def test_nobody_twice_and_recent_contacts_left_out(self):
        drafts = [item("a"), item("b"), item("a")]
        plays = [item("c"), item("b")]
        with patch("gympulse_brief.drafts", return_value=drafts), \
                patch.object(gap, "recently_contacted", return_value={"b"}), \
                patch.object(gap, "_unsent_plays", side_effect=lambda sc, g, have: [p for p in plays
                                                                                    if p["member_id"] not in have]):
            got = [x["member_id"] for x in gap.todays(None, "g1", b={})]
        self.assertEqual(got, ["a", "c"])


class RunTests(unittest.TestCase):
    def go(self, p, hour=10, items=None):
        entry = {"gym": {"id": "g1"}, "profile": p, "owner": "Emeka", "name": "Demo Gym", "email": "o@gym.ng"}
        sent = []
        sc = Profiles()

        def fake_send(sc_, gid, chosen, **kw):
            sent.extend(chosen)
            return {"whatsapp": 0, "email": len(chosen), "call": 0, "failed": 0, "names": []}
        with patch("gympulse_admin.all_gyms", return_value=[entry]), \
                patch("gympulse_admin.as_gym", lambda e: contextlib.nullcontext()), \
                patch("gympulse_admin._is_banned", return_value=False), \
                patch("gympulse_billing.locked_gyms", return_value=set()), \
                patch.object(gap, "todays", return_value=items or [item("a"), item("b")]), \
                patch.object(gap, "send", side_effect=fake_send), \
                patch.object(gl, "run_auto", return_value=0):
            gap.run(sc, hour=hour, log=lambda *_: None)
        return sent, sc.saved

    def test_waits_for_approval(self):
        self.assertEqual(self.go(prof())[0], [])

    def test_approved_goes_with_skips_and_edits(self):
        p = prof(day={"approved": True, "skip": ["b"], "edits": {"a": "Hello Ada, edited"}})
        sent, saved = self.go(p)
        self.assertEqual([(x["member_id"], x["body"]) for x in sent], [("a", "Hello Ada, edited")])
        self.assertEqual(saved[-1]["settings"]["autopilot_day"]["sent"]["email"], 1)

    def test_not_before_the_chosen_hour(self):
        self.assertEqual(self.go(prof("auto", hour=14), hour=10)[0], [])
        self.assertEqual(len(self.go(prof("auto", hour=14), hour=14)[0]), 2)

    def test_only_once_a_day(self):
        self.assertEqual(self.go(prof("auto", day={"sent": {"email": 2}}))[0], [])


class OneDiscountTests(unittest.TestCase):
    C = {**gl.DEFAULTS, "on": True, "tries": 1, "gap_days": 7, "discount": 15, "discount_type": "percent"}

    def member(self):
        return {"id": "m1", "membership_type": "Yearly", "monthly_fee": 27500,
                "membership_end": (TODAY - timedelta(days=20)).isoformat()}

    def row(self):
        return {"member_id": "m1", "status": "active", "step": "parts", "tries": 1,
                "last_sent": (TODAY - timedelta(days=10)).isoformat()}

    def test_ladder_discount_unless_a_save_offer_was_given(self):
        self.assertEqual(gl.next_step(self.member(), self.row(), self.C, [], TODAY), ("discount", 1))
        self.assertIsNone(gl.next_step(self.member(), self.row(), {**self.C, "_saved": {"m1"}}, [], TODAY))


if __name__ == "__main__":
    unittest.main()
