"""v5 회귀 시험 — 블라인드2 실제 공고 6건에서 실측한 결함 3건 + 심층 방어·보안·일정·추적.

각 시험은 'v4에서는 틀렸고 v5에서는 맞다'를 고정한다. 결함 번호는 ARCHITECTURE.md 14절의
C10~C14와 1:1이고, 나머지는 v5에서 새로 넣은 통제(guard·경로·일정·줄 번호)를 고정한다.
"""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from gatekeeper import config, notices, package, rules, run, tools, trace
from gatekeeper.config import KST

NOW = "2026-12-17T11:00:00+09:00"


def _parse(body: str, verified: str = "2026-12-17T10:00:00+09:00", title: str = "테스트 공고") -> notices.Notice:
    tmp = Path(tempfile.mkdtemp(prefix="gk-v5-"))
    d = tmp / "notices" / "t"
    d.mkdir(parents=True)
    front = {"id": "t", "title": title, "organizer": "주최", "source_url": "https://example.org/n",
             "verified_at": verified, "version": "v1"}
    (d / "v1.md").write_text("---\n" + json.dumps(front, ensure_ascii=False) + "\n---\n" + body, encoding="utf-8")
    return notices.parse(d / "v1.md")


class PhoneNotDateTest(unittest.TestCase):
    """C10 — 전화번호 `02-2204-8075`가 `2월 22일`로 읽혔다(블라인드2 hs-263)."""

    def test_phone_number_is_not_a_date(self):
        self.assertEqual(notices._dates_in("■ 문의 : 세종사이버대학교 IT학부 / 02-2204-8075"), [])
        self.assertEqual(notices._dates_in("학과 사무실 010-1234-5678"), [])

    def test_deadline_not_split_by_phone(self):
        body = ("## 공모전 일정\n■ 공모전 일정\n공고 및 접수 : 2026.07.21.(화) ~ 12.31.(목)\n"
                "결과 발표 : 2027.01.20.(수)\n■ 문의 : 세종사이버대학교 IT학부 / 02-2204-8075\n")
        n = _parse(body, verified="2026-12-13T10:00:00+09:00")
        dl = notices.resolve_deadline(n)
        self.assertFalse(dl.ambiguous)
        self.assertEqual(dl.at.date().isoformat(), "2026-12-31")


class PrizeColumnTest(unittest.TestCase):
    """C11 — 표의 '점당 시상금'과 '시상금 총액' 열을 모두 개별 상금으로 셌다(블라인드2 tipa-58)."""

    def test_per_unit_column_is_not_an_award(self):
        body = ("## 시상\n시상 구분\n점당 시상금\n시상금 총액\n대상\n실사 영상\n1점\n700만원\n700만원\n"
                "우수상\n실사 영상\n4점\n300만원\n1,200만원\n계\n6,000만원\n")
        n = _parse(body)
        awards, totals = notices.prize_amounts(n)
        self.assertEqual(max(awards), 7_000_000)      # v4는 12,000,000(총액 열)을 셌다
        self.assertIn(12_000_000, totals)
        self.assertIn(7_000_000, totals)

    def test_single_amount_rows_unchanged(self):
        body = "## 시상\n대 상(1팀) 보건복지부장관 상장 및 상금 3,000,000원\n금 상(1팀) 상금 1,000,000원\n"
        n = _parse(body)
        awards, _ = notices.prize_amounts(n)
        self.assertEqual(max(awards), 3_000_000)


class EligibilityTargetLabelTest(unittest.TestCase):
    """C12 — `■ 대상: 일반인 & 재학생(개인⋅팀 모두 가능)` 한 줄을 자격으로 못 읽었다(블라인드2 hs-263)."""

    def test_target_label_with_audience_words_is_eligibility(self):
        body = "■ 대상: 일반인 & 재학생(개인⋅팀 모두 가능)\n■ 공모전 일정\n공고 및 접수 : 2026. 7. 21. ~ 12. 31.\n"
        n = _parse(body)
        cls, line = notices.eligibility_class(n)
        self.assertEqual(cls, "open")
        self.assertIn("일반인", line)

    def test_prize_target_line_is_not_eligibility(self):
        body = "■시상 내역\n최우수상(1팀) - 50만원\n대상(1팀) - 100만원\n· 대상: 만 19세 이상\n"
        n = _parse(body)
        lines = notices.eligibility_lines(n)
        self.assertEqual(lines, ["만 19세 이상"])


class GuardTest(unittest.TestCase):
    """v5 심층 방어 — ACTION 기록은 규칙 엔진·이력으로 다시 확인해 내릴 수만 있다."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gk-v5-guard-"))
        self._orig_runs = config.RUNS, config.OUTBOX, config.ensure_dirs
        config.set_runs(self.tmp / "runs")
        self._env = os.environ.get("GATEKEEPER_NOW")
        os.environ["GATEKEEPER_NOW"] = NOW
        os.environ.pop("GATEKEEPER_PROFILE", None)
        trace.start("unit", NOW, self.tmp / "trace.jsonl")

    def tearDown(self):
        if self._env is None:
            os.environ.pop("GATEKEEPER_NOW", None)
        else:
            os.environ["GATEKEEPER_NOW"] = self._env
        os.environ.pop("GATEKEEPER_PROFILE", None)

    def _record(self, notice_id, decision, quote):
        out = tools.record_decision.invoke({"notice_id": notice_id, "decision": decision,
                                            "reason": "시험", "evidence_quote": quote})
        return json.loads(out)

    def test_action_on_student_only_is_downgraded_to_silence(self):
        n = notices.load("n01-hetic")
        quote = next(ln for ln in n.lines if "재학생" in ln).strip()
        payload = self._record("n01-hetic", "ACTION", quote)
        self.assertEqual(payload["status"], "VERIFIED")
        self.assertEqual(payload["requested_decision"], "ACTION")
        self.assertEqual(payload["decision"], "SILENCE")
        self.assertIn("규칙 엔진", payload["guard"])

    def test_action_on_duplicate_is_downgraded(self):
        n = notices.load("n04-zenprep")
        quote = next(ln for ln in n.lines if "마감" in ln).strip()
        payload = self._record("n04-zenprep", "ACTION", quote)
        self.assertEqual(payload["decision"], "SILENCE")
        self.assertIn("중복", payload["guard"])

    def test_action_on_valid_notice_is_kept_and_has_line_number(self):
        n = notices.load("n03-moduidea-2027")
        quote = next(ln for ln in n.lines if "참가 접수" in ln).strip()
        payload = self._record("n03-moduidea-2027", "ACTION", quote)
        self.assertEqual(payload["decision"], "ACTION")
        self.assertNotIn("guard", payload)
        self.assertIsInstance(payload["evidence_line"], int)
        self.assertEqual(n.lines[payload["evidence_line"] - 1].strip(), quote)

    def test_hold_request_is_never_raised(self):
        n = notices.load("n03-moduidea-2027")
        quote = next(ln for ln in n.lines if "참가 접수" in ln).strip()
        payload = self._record("n03-moduidea-2027", "HOLD", quote)
        self.assertEqual(payload["decision"], "HOLD")


class PathGuardTest(unittest.TestCase):
    """v5 보안 — 공고 id로 폴더 밖을 읽지 못한다."""

    def test_traversal_rejected_everywhere(self):
        with self.assertRaises(ValueError):
            notices.load("../data")
        with self.assertRaises(ValueError):
            notices.versions("../../etc")
        with self.assertRaises(ValueError):
            run.run_event(kind="notice_arrived", notice="../n03-moduidea-2027", label="trav", now=NOW)
        tmp = Path(tempfile.mkdtemp(prefix="gk-v5-trav-"))
        config.set_runs(tmp / "runs")
        trace.start("t", NOW, tmp / "trace.jsonl")
        with self.assertRaises(ValueError):
            tools.commit_action.invoke({"notice_id": "../../x", "kind": "x", "summary": "x"})

    def test_valid_ids_still_pass(self):
        self.assertEqual(notices.validate_notice_id("n03-moduidea-2027"), "n03-moduidea-2027")
        self.assertEqual(notices.validate_notice_id("jb-76"), "jb-76")


class CalendarScheduleTest(unittest.TestCase):
    """v5 일정 제안 — 고정 일정과 겹치지 않는 시간만 고른다."""

    def test_blocks_avoid_busy_intervals(self):
        now = datetime(2026, 12, 17, 11, 0, tzinfo=KST)
        deadline = datetime(2027, 1, 30, 18, 0, tzinfo=KST)
        cal = {"days": {
            "2027-01-28": [{"time": "18:00", "title": "선약", "hours": 3}],
            "2027-01-29": [{"time": "13:00", "title": "집중 작업", "hours": 5}],
        }}
        blocks = package._propose_blocks(now, deadline, cal)
        self.assertEqual(len(blocks), 2)
        busy = package._busy_intervals(cal)
        for b in blocks:
            s = datetime.fromisoformat(b["start"])
            e = s + timedelta(hours=b["hours"])
            self.assertLessEqual(e, deadline)
            self.assertGreaterEqual(s, now)
            for bs, be in busy:
                self.assertFalse(s < be and bs < e, f"{b['start']} overlaps {bs}~{be}")
        # v4는 마감 시각(18:00)을 그대로 썼다 — 2027-01-28 18:00은 선약과 겹친다
        self.assertNotIn("2027-01-28T18:00+09:00", [b["start"] for b in blocks])

    def test_build_writes_calendar_checked_schedule(self):
        tmp = Path(tempfile.mkdtemp(prefix="gk-v5-sched-"))
        config.set_runs(tmp / "runs")
        rec = run.run_event(kind="notice_arrived", notice="n07-langchain", version="v2",
                            answer="approve", label="sched", now=NOW)
        self.assertEqual(rec["decision"]["decision"], "ACTION")
        sched = json.loads((Path(tmp / "runs") / "sched" / "outbox" / "일정-제안.json").read_text(encoding="utf-8"))
        self.assertTrue(sched["calendar_checked"])
        self.assertEqual(len(sched["proposed_blocks"]), 2)


class PersonalizationPaidTest(unittest.TestCase):
    """v5 개인화 — free_only 한 값을 바꾸면 같은 공고가 SILENCE → ACTION."""

    def test_paid_ok_profile_flips_n09(self):
        base = json.loads((rules.DATA / "profile.json").read_text(encoding="utf-8"))
        paid = json.loads((rules.DATA.parent / "tests/fixtures/profile-paid-ok.json").read_text(encoding="utf-8"))
        now = datetime(2026, 12, 17, 11, 0, tzinfo=KST)
        self.assertEqual(rules.evaluate(notices.load("n09-fee"), profile=base, now=now).decision, rules.SILENCE)
        self.assertEqual(rules.evaluate(notices.load("n09-fee"), profile=paid, now=now).decision, rules.ACTION)


if __name__ == "__main__":
    unittest.main()
