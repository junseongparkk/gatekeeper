"""v4 회귀 시험 — v4 교차검증에서 실측한 결함 9건 + 블라인드 2건의 재발 방지.

각 시험은 'v3에서는 틀렸고 v4에서는 맞다'를 고정한다. 결함 번호는 ARCHITECTURE.md 13절의 C1~C9와 1:1.
"""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from gatekeeper import config, history, notices, rules, run
from gatekeeper.config import KST
from gatekeeper.policy import PolicyChatModel


def _parse(body: str, verified: str = "2026-12-17T10:00:00+09:00", title: str = "테스트 공고") -> notices.Notice:
    tmp = Path(tempfile.mkdtemp(prefix="gk-v4-"))
    d = tmp / "notices" / "t"
    d.mkdir(parents=True)
    front = {"id": "t", "title": title, "organizer": "주최", "source_url": "https://example.org/n",
             "verified_at": verified, "version": "v1"}
    (d / "v1.md").write_text("---\n" + json.dumps(front, ensure_ascii=False) + "\n---\n" + body, encoding="utf-8")
    return notices.parse(d / "v1.md")


class YearRolloverTest(unittest.TestCase):
    """C1 — 연도가 없는 날짜가 해를 넘어갈 때."""

    def test_range_crossing_year(self):
        n = _parse("## 일정\n- 접수 기간: 2026. 12. 20. ~ 1. 5.\n")
        d, _ = notices.find_deadline(n)
        self.assertEqual(d.date().isoformat(), "2027-01-05")

    def test_single_december_date_in_january(self):
        n = _parse("## 일정\n- 접수 마감: 1. 5. 18:00\n")
        d, _ = notices.find_deadline(n)
        self.assertEqual(d.date().isoformat(), "2027-01-05")

    def test_near_past_date_stays_in_same_year(self):
        n = _parse("## 일정\n- 접수 마감: 9. 18. 17:00\n")
        d, _ = notices.find_deadline(n)
        self.assertEqual(d.date().isoformat(), "2026-09-18")


class DeadlineTimeTest(unittest.TestCase):
    """C2 — 시작 시각이 마감 시각으로 새지 않는다."""

    def test_start_time_does_not_leak(self):
        n = _parse("## 일정\n- 접수 기간: 2026. 12. 7. 09:00 ~ 12. 18.\n")
        d, _ = notices.find_deadline(n)
        self.assertEqual((d.date().isoformat(), d.strftime("%H:%M")), ("2026-12-18", "23:59"))

    def test_single_date_prefix_time_is_used(self):
        n = _parse("## 일정\n- 18:00 마감: 2026-12-30\n")
        d, _ = notices.find_deadline(n)
        self.assertEqual(d.strftime("%H:%M"), "18:00")


class QuoteGateTest(unittest.TestCase):
    """C3 — 한두 글자 부분 문자열은 인용이 아니다."""

    def test_short_substrings_rejected(self):
        n = _parse("## 참가 자격\n- 대한민국 국민 누구나 참가할 수 있습니다.\n## 시상\n- 대상: 100만 원\n"
                   "## 일정\n- 마감: 2026-12-30 18:00\n")
        for q in ["다", "참가", "원", "누구나"]:
            self.assertFalse(rules.quote_in(n, q), q)

    def test_long_substring_accepted(self):
        n = _parse("## 참가 자격\n- 대한민국 국민 누구나 참가할 수 있습니다.\n")
        self.assertTrue(rules.quote_in(n, "대한민국 국민 누구나 참가할 수 있습니다"))

    def test_full_line_short_quote_accepted(self):
        n = _parse("## 참가비\n- 참가비: 무료\n")
        self.assertTrue(rules.quote_in(n, "참가비: 무료"))


class BlockerOrderTest(unittest.TestCase):
    """C4 — SILENCE로 정했으면 이유도 SILENCE 규칙의 것이어야 한다."""

    def test_policy_reason_comes_from_silence_rule(self):
        body = ("## 참가 자격\n- 전문가 대상 공모전입니다.\n- 실물 프로토타입 TRL 7 이상 제출 필수\n- 참가비: 무료\n"
                "## 시상\n- 대상: 500만 원\n## 일정\n- 접수 마감: 2026-12-30 18:00\n")
        n = _parse(body)
        prof = {"name": "t", "status": "graduated",
                "preferences": {"free_only": True, "team_allowed": False, "min_prize_krw": 0},
                "capacity": {"parallel_slots": 4, "active_works": []}}
        v = rules.evaluate(n, profile=prof, now=datetime(2026, 12, 17, 11, 0, tzinfo=KST))
        self.assertEqual(v.decision, rules.SILENCE)
        dec, reason, quote = PolicyChatModel()._decide(
            {"check_rules": {"decision": v.decision, "reasons": [r.as_dict() for r in v.reasons],
                             "facts": v.facts}, "check_history": {}, "check_capacity": {}}, "notice_arrived")
        self.assertEqual(dec, "SILENCE")
        self.assertIn("실물", reason)          # v3는 '일반 성인 허용 여부가…'(HOLD 규칙)를 실었다
        self.assertIn("TRL 7", quote)


class DuplicateMaskTest(unittest.TestCase):
    """C5 — 더 높은 점수의 다른 회차가 같은 회차 중복을 가리지 않는다."""

    def test_same_edition_found_under_higher_other_edition(self):
        h = {"entries": [
            {"id": "x1", "title": "ZENprep 2027 Global Challenge", "organizer": "ZENprep Education",
             "edition": "2027-02", "status": "제출 완료", "aliases": ["ZENprep 2027"]},
            {"id": "x2", "title": "ZENprep 2027 Global Challenge (2027년 2월)", "organizer": "ZENprep Education",
             "edition": "2027-03", "status": "제출 완료", "aliases": []},
        ]}
        n = _parse("## 일정\n- 접수 마감: 2026-12-30 18:00\n", title="ZENprep 2027 Global Challenge (2027년 2월)")
        dup = history.find(n, history=h)
        self.assertTrue(dup.is_duplicate)
        self.assertEqual(dup.entry["id"], "x1")


class RunStateTest(unittest.TestCase):
    """C6·C7 — 같은 label 재실행과 실행별 outbox 스냅숏."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gk-v4-run-"))
        config.set_runs(self.tmp)
        self.now = "2026-12-17T11:00:00+09:00"

    def test_reused_label_does_not_keep_stale_decision(self):
        run.run_event(kind="notice_arrived", notice="n03-moduidea-2027", answer="approve", label="same", now=self.now)
        r2 = run.run_event(kind="check_tick", label="same", now=self.now)
        self.assertIsNone(r2["decision"])

    def test_run_writes_per_run_outbox_snapshot(self):
        rec = run.run_event(kind="notice_arrived", notice="n03-moduidea-2027", answer="approve",
                            label="snap", now=self.now)
        snap = self.tmp / "snap" / "outbox"
        self.assertTrue(snap.is_dir())
        self.assertTrue(any(snap.iterdir()))
        self.assertTrue(rec["outputs"])
        self.assertTrue(all("/snap/outbox/" in o for o in rec["outputs"]))


class BlindFixesTest(unittest.TestCase):
    """C8·C9 — 블라인드 코퍼스에서 v3가 놓친 두 줄."""

    def test_summary_total_line_is_not_an_award(self):
        n = _parse("## 시상\n7. 시상 내용 : 8팀, 400만 원\n대상(1팀)\n120만원\n최우수상(1팀)\n60만원\n"
                   "우수상(2팀)\n각 30만 원\n")
        awards, totals = notices.prize_amounts(n)
        self.assertEqual(max(awards), 1_200_000)     # v3는 4,000,000(총액)을 개별 상금으로 셌다
        self.assertIn(4_000_000, totals)

    def test_inline_eligibility_keyword_is_found(self):
        n = _parse("## 공모 개요\n참여대상: 전 국민 누구나 *1인(팀)당 1작품\n접수기간: 2026. 12. 4. ~ 12. 25.\n")
        cls, line = notices.eligibility_class(n)
        self.assertEqual(cls, "open")
        self.assertIn("누구나", line)


if __name__ == "__main__":
    unittest.main()
