"""에이전트 종단 시험 — 도구 순서, 승인 인터럽트, 산출물, 근거 검증."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from gatekeeper import config, run, tools, trace

NOW = "2026-12-17T11:00:00+09:00"


class AgentTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        config.set_runs(Path(self.tmp.name) / "runs")
        os.environ["GATEKEEPER_NOW"] = NOW
        os.environ.pop("GATEKEEPER_PROFILE", None)
        os.environ.pop("GATEKEEPER_MODEL", None)

    def tearDown(self):
        os.environ.pop("GATEKEEPER_NOW", None)
        os.environ.pop("GATEKEEPER_PROFILE", None)
        self.tmp.cleanup()

    def run_notice(self, notice, **kw):
        label = f"t-{notice}-{kw.get('answer') or kw.get('kind') or 'x'}"
        return run.run_event(notice=notice, label=label, now=NOW, **kw)


class ActionFlowTest(AgentTestBase):
    def test_action_needs_approval_then_commits(self):
        rec = self.run_notice("n03-moduidea-2027", answer="approve")
        self.assertEqual(rec["decision"]["decision"], "ACTION")
        self.assertEqual(rec["decision"]["status"], "VERIFIED")
        self.assertEqual(rec["approval"], "approved")
        self.assertEqual(len(rec["approval_requests"]), 1)
        names = [c["tool"] for c in rec["tool_calls"]]
        self.assertEqual(names[:4], ["read_notice", "check_rules", "check_history", "check_capacity"])
        self.assertIn("package_application", names)
        # v3: 근거 기록이 먼저, 결과물은 검증된 ACTION 다음
        self.assertLess(names.index("record_decision"), names.index("package_application"))
        self.assertEqual(names[-1], "commit_action")
        self.assertTrue((config.OUTBOX / "n03-moduidea-2027" / "committed.json").exists())

    def test_rejection_leaves_no_commit(self):
        rec = self.run_notice("n03-moduidea-2027", answer="reject")
        self.assertEqual(rec["approval"], "rejected")
        self.assertNotIn("commit_action", [c["tool"] for c in rec["tool_calls"]])
        folder = config.OUTBOX / "n03-moduidea-2027"
        self.assertTrue((folder / "지원서-초안.md").exists(), "초안은 남아야 한다")
        self.assertFalse((folder / "committed.json").exists(), "승인 없이는 외부 행동 없음")

    def test_pending_when_no_answer(self):
        rec = self.run_notice("n03-moduidea-2027")
        self.assertEqual(rec["approval"], "pending")
        self.assertEqual(rec["decision"]["decision"], "ACTION")
        self.assertFalse((config.OUTBOX / "n03-moduidea-2027" / "committed.json").exists())


class SilenceTest(AgentTestBase):
    def test_ineligible_makes_nothing(self):
        rec = self.run_notice("n01-hetic")
        self.assertEqual(rec["decision"]["decision"], "SILENCE")
        self.assertEqual(rec["approval"], "none")
        self.assertFalse((config.OUTBOX / "n01-hetic").exists())

    def test_duplicate_makes_nothing(self):
        rec = self.run_notice("n04-zenprep")
        self.assertEqual(rec["decision"]["decision"], "SILENCE")
        self.assertIn("중복", rec["decision"]["reason"])
        self.assertFalse((config.OUTBOX / "n04-zenprep").exists())

    def test_quiet_tick_calls_no_tool(self):
        rec = run.run_event(kind="check_tick", label="t-quiet", now=NOW)
        self.assertEqual(rec["tool_count"], 0)
        self.assertIsNone(rec["decision"])


class ChangeTest(AgentTestBase):
    def test_immaterial_change_is_silent(self):
        rec = run.run_event(kind="notice_changed", notice="n03-moduidea-2027", label="t-chg-a", now=NOW)
        self.assertEqual([c["tool"] for c in rec["tool_calls"]][0], "diff_notice")
        self.assertEqual(rec["decision"]["decision"], "SILENCE")

    def test_prize_confirmation_turns_hold_into_action(self):
        old = run.run_event(notice="n07-langchain", version="v1", label="t-lc-v1", now=NOW)
        self.assertEqual(old["decision"]["decision"], "HOLD")
        new = run.run_event(kind="notice_changed", notice="n07-langchain", label="t-lc-chg",
                            now=NOW, answer="approve")
        self.assertEqual(new["decision"]["decision"], "ACTION")
        diff_result = json.loads(new["tool_calls"][0]["result"])
        self.assertTrue(diff_result["material"])
        self.assertIn("prize", [c["field"] for c in diff_result["changes"]])


class EvidenceTest(AgentTestBase):
    def test_fabricated_quote_is_rejected(self):
        trace.start("unit", NOW, Path(self.tmp.name) / "trace.jsonl")
        out = tools.record_decision.invoke({
            "notice_id": "n03-moduidea-2027",
            "decision": "ACTION",
            "reason": "좋아 보인다",
            "evidence_quote": "누구나 참가할 수 있고 상금은 1억 원입니다",  # 원문에 없는 문장
        })
        payload = json.loads(out)
        self.assertEqual(payload["status"], "UNVERIFIED")
        self.assertEqual(payload["decision"], "HOLD")

    def test_real_quote_is_accepted(self):
        trace.start("unit2", NOW, Path(self.tmp.name) / "trace2.jsonl")
        out = tools.record_decision.invoke({
            "notice_id": "n03-moduidea-2027",
            "decision": "ACTION",
            "reason": "요건 충족",
            "evidence_quote": "- 참가 접수: 2026-12-20 ~ 2027-01-30 18:00 (KST)",
        })
        payload = json.loads(out)
        self.assertEqual(payload["status"], "VERIFIED")


if __name__ == "__main__":
    unittest.main()
