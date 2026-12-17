"""규칙 엔진 단위 시험 — 근거 인용, 유료/무료 구분, 개인화 적용 여부."""
import json
import unittest
from datetime import datetime

from gatekeeper import notices, rules
from gatekeeper.config import KST

NOW = datetime(2026, 12, 17, 11, 0, tzinfo=KST)


def profile(**over):
    p = json.loads((rules.DATA / "profile.json").read_text(encoding="utf-8"))
    p.update(over)
    return p


class QuoteTest(unittest.TestCase):
    def test_quote_must_be_in_body(self):
        n = notices.load("n03-moduidea-2027")
        self.assertTrue(rules.quote_in(n, "- 참가비: 무료"))
        self.assertFalse(rules.quote_in(n, "재학생만 참가할 수 있습니다"))
        self.assertFalse(rules.quote_in(n, ""))

    def test_list_marker_tolerated(self):
        n = notices.load("n03-moduidea-2027")
        self.assertTrue(rules.quote_in(n, "참가비: 무료"))


class DeadlineTest(unittest.TestCase):
    def test_explicit_deadline_line(self):
        n = notices.load("n09-fee")
        deadline, line = notices.find_deadline(n)
        self.assertEqual(deadline.isoformat(), "2027-02-28T18:00:00+09:00")
        self.assertIn("마감", line)

    def test_range_line_uses_last_date(self):
        n = notices.load("n03-moduidea-2027")
        deadline, line = notices.find_deadline(n)
        self.assertEqual(deadline.date().isoformat(), "2027-01-30")
        self.assertEqual((deadline.hour, deadline.minute), (18, 0))


class PrizeTest(unittest.TestCase):
    def test_tbd_is_unknown(self):
        n = notices.load("n07-langchain", "v1")
        _, _, known = notices.find_prize(n)
        self.assertFalse(known)

    def test_confirmed_prize(self):
        n = notices.load("n07-langchain", "v2")
        _, _, known = notices.find_prize(n)
        self.assertTrue(known)
        self.assertGreaterEqual(rules.max_prize_krw(n), 500_000)


class FeeTest(unittest.TestCase):
    def test_paid_entry_is_silenced(self):
        v = rules.evaluate(notices.load("n09-fee"), profile=profile(), now=NOW)
        self.assertEqual(v.decision, rules.SILENCE)
        self.assertEqual(v.blockers[0].id, "paid_entry")

    def test_zero_won_is_not_a_fee(self):
        """'참가비: 무료'와 '20,000원'을 구분해야 한다(0원 부분 문자열 오탐 방지)."""
        n = notices.load("n03-moduidea-2027")
        self.assertIsNone(rules._scan_rule(
            next(r for r in rules.load_rules()["rules"] if r["id"] == "paid_entry"), n))


class EligibilityTest(unittest.TestCase):
    def test_graduate_cannot_enter_student_only(self):
        v = rules.evaluate(notices.load("n01-hetic"), profile=profile(), now=NOW)
        self.assertEqual(v.decision, rules.SILENCE)
        self.assertEqual(v.blockers[0].id, "students_only")

    def test_same_notice_opens_for_student_profile(self):
        student = json.loads((rules.DATA.parent / "tests/fixtures/profile-student.json").read_text(encoding="utf-8"))
        v = rules.evaluate(notices.load("n01-hetic"), profile=student, now=NOW)
        self.assertEqual(v.decision, rules.ACTION)

    def test_team_rule_skipped_when_team_allowed(self):
        p = profile()
        p["preferences"]["team_allowed"] = True
        v = rules.evaluate(notices.load("n01-hetic"), profile=p, now=NOW)
        ids = [r.id for r in v.blockers]
        self.assertNotIn("team_required", ids)
        self.assertIn("students_only", ids)

    def test_missing_eligibility_holds(self):
        n = notices.load("n06-kwater")
        v = rules.evaluate(n, profile=profile(), now=NOW)
        self.assertEqual(v.decision, rules.HOLD)


class CapacityTest(unittest.TestCase):
    def test_deadline_within_48h_holds(self):
        v = rules.evaluate(notices.load("n08-deadline-near"), profile=profile(), now=NOW)
        self.assertEqual(v.decision, rules.HOLD)
        self.assertIn("deadline_too_close", [r.id for r in v.blockers])

    def test_full_slots_hold(self):
        p = profile()
        p["capacity"] = {"parallel_slots": 2, "active_works": ["a", "b"]}
        v = rules.evaluate(notices.load("n03-moduidea-2027"), profile=p, now=NOW)
        self.assertEqual(v.decision, rules.HOLD)
        self.assertIn("no_slot", [r.id for r in v.blockers])


if __name__ == "__main__":
    unittest.main()
