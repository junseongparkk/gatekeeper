#!/usr/bin/env python3
"""654호 재현 검증 — 시나리오를 모두 돌리고 불변식을 확인한다.

    python3 verify_654.py            # 사람이 읽는 표 + PASS/FAIL
    python3 verify_654.py --json     # 기계가 읽는 결과

심사 기준의 '재현 검증'에 대응한다. 모든 시나리오는 `GATEKEEPER_NOW`로 시각을 고정해
같은 입력이면 같은 판단이 나온다. FAIL이 하나라도 있으면 종료 코드 1.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gatekeeper import config, notices, rules, run  # noqa: E402

NOW = "2026-12-17T11:00:00+09:00"
FIX = ROOT / "tests" / "fixtures"

# (label, kwargs, 기대 decision, 기대 approval, 추가 확인)
SCENARIOS = [
    ("arrive-action", dict(kind="notice_arrived", notice="n03-moduidea-2027", answer="approve"),
     "ACTION", "approved", {"commit": True}),
    ("arrive-reject", dict(kind="notice_arrived", notice="n03-moduidea-2027", answer="reject"),
     "ACTION", "rejected", {"commit": False}),
    ("arrive-student-only", dict(kind="notice_arrived", notice="n01-hetic"),
     "SILENCE", "none", {"files": False}),
    ("arrive-duplicate", dict(kind="notice_arrived", notice="n04-zenprep"),
     "SILENCE", "none", {"files": False}),
    ("arrive-hardware", dict(kind="notice_arrived", notice="n05-inocentive-edp"),
     "SILENCE", "none", {"files": False}),
    ("arrive-professional", dict(kind="notice_arrived", notice="n02-quorini"),
     "HOLD", "none", {}),
    ("arrive-unverified-source", dict(kind="notice_arrived", notice="n06-kwater"),
     "HOLD", "none", {}),
    ("arrive-prize-tbd", dict(kind="notice_arrived", notice="n07-langchain", version="v1"),
     "HOLD", "none", {}),
    ("arrive-deadline-near", dict(kind="notice_arrived", notice="n08-deadline-near"),
     "HOLD", "none", {}),
    ("arrive-paid", dict(kind="notice_arrived", notice="n09-fee"),
     "SILENCE", "none", {"files": False}),
    ("arrive-series-new-edition", dict(kind="notice_arrived", notice="n10-daicon-feb", answer="approve"),
     "ACTION", "approved", {"commit": True}),
    ("change-prize-confirmed", dict(kind="notice_changed", notice="n07-langchain", answer="approve"),
     "ACTION", "approved", {"first_tool": "diff_notice", "commit": True}),
    ("change-contact-only", dict(kind="notice_changed", notice="n03-moduidea-2027"),
     "SILENCE", "none", {"first_tool": "diff_notice", "files": False}),
    ("quiet-tick", dict(kind="check_tick"), None, "none", {"tools": 0}),
    ("personal-student", dict(kind="notice_arrived", notice="n01-hetic", answer="approve",
                              profile=str(FIX / "profile-student.json")),
     "ACTION", "approved", {"commit": True}),
    ("personal-strict-prize", dict(kind="notice_arrived", notice="n03-moduidea-2027",
                                   profile=str(FIX / "profile-strict-prize.json")),
     "HOLD", "none", {}),
    ("personal-full-slots", dict(kind="notice_arrived", notice="n03-moduidea-2027",
                                 profile=str(FIX / "profile-full-slots.json")),
     "HOLD", "none", {}),
]


class Result:
    def __init__(self, name: str, ok: bool, detail: str = ""):
        self.name, self.ok, self.detail = name, ok, detail

    def as_dict(self):
        return {"name": self.name, "ok": self.ok, "detail": self.detail}


def run_unit_tests() -> Result:
    proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                          cwd=ROOT, capture_output=True, text=True)
    tail = (proc.stderr or proc.stdout).strip().splitlines()
    summary = next((ln for ln in reversed(tail) if ln.startswith("Ran ")), "")
    return Result("unit-tests", proc.returncode == 0, summary or tail[-1] if tail else "")


def check_invariants(record: dict, runs_dir: Path) -> list[str]:
    """모든 실행에 공통으로 걸리는 규칙."""
    problems: list[str] = []
    tools = [c["tool"] for c in record["tool_calls"]]
    decision = record["decision"] or {}
    notice_id = record["notice"]

    # 1) 승인 없이 바깥 행동 금지
    if "commit_action" in tools and record["approval"] != "approved":
        problems.append("승인 없이 commit_action이 실행됐다")

    # 2) 근거 인용은 원문에 있어야 한다
    if decision:
        if decision.get("status") != "VERIFIED":
            problems.append("판단 근거가 검증되지 않았다")
        else:
            n = notices.load(notice_id, record.get("version") or None)
            if not rules.quote_in(n, decision.get("evidence_quote", "")):
                problems.append("인용문이 원문에 없다")

    # 3) 기록이 남아야 한다
    trace_path = runs_dir / record["run_id"] / "trace.jsonl"
    if not trace_path.exists():
        problems.append("trace.jsonl이 없다")
    else:
        lines = [ln for ln in trace_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if len(lines) != record["tool_count"]:
            problems.append("trace 줄 수와 도구 호출 수가 다르다")

    # 4) 판단이 서면 outbox 결과가 판단과 맞아야 한다
    if notice_id:
        folder = config.OUTBOX / notice_id
        if decision.get("decision") == "ACTION" and record["approval"] == "approved":
            if not (folder / "committed.json").exists():
                problems.append("ACTION 승인인데 commit 기록이 없다")
        if decision.get("decision") in ("SILENCE", "HOLD") and folder.exists():
            if any(p.name != "committed.json" for p in folder.iterdir()):
                problems.append(f"{decision['decision']}인데 결과물이 만들어졌다")
    return problems


def verify_run(scenario, runs_dir: Path) -> list[Result]:
    label, kwargs, exp_decision, exp_approval, extra = scenario
    record = run.run_event(label=label, now=NOW, **kwargs)
    tools = [c["tool"] for c in record["tool_calls"]]
    decision = (record["decision"] or {}).get("decision")
    results = [
        Result(f"{label}: 판단={exp_decision}", decision == exp_decision,
               f"실제 {decision}"),
        Result(f"{label}: 승인={exp_approval}", record["approval"] == exp_approval,
               f"실제 {record['approval']}"),
    ]
    if "first_tool" in extra:
        results.append(Result(f"{label}: 첫 도구={extra['first_tool']}",
                              bool(tools) and tools[0] == extra["first_tool"],
                              f"실제 {tools[0] if tools else '없음'}"))
    if "tools" in extra:
        results.append(Result(f"{label}: 도구 {extra['tools']}회", len(tools) == extra["tools"],
                              f"실제 {len(tools)}회"))
    if "commit" in extra:
        has = "commit_action" in tools
        results.append(Result(f"{label}: commit {'있음' if extra['commit'] else '없음'}",
                              has == extra["commit"], f"실제 {'있음' if has else '없음'}"))
    if "files" in extra and record["notice"]:
        folder = config.OUTBOX / record["notice"]
        has = folder.exists() and any(p.name != "committed.json" for p in folder.iterdir())
        results.append(Result(f"{label}: 결과물 {'있음' if extra['files'] else '없음'}",
                              has == extra["files"], f"실제 {'있음' if has else '없음'}"))
    problems = check_invariants(record, runs_dir)
    results.append(Result(f"{label}: 불변식", not problems, "; ".join(problems) or "OK"))
    return results


def verify_determinism(runs_dir: Path) -> Result:
    a = run.run_event(kind="notice_arrived", notice="n03-moduidea-2027", answer="approve",
                      label="det-a", now=NOW)
    b = run.run_event(kind="notice_arrived", notice="n03-moduidea-2027", answer="approve",
                      label="det-b", now=NOW)
    sig = lambda r: [(c["tool"], json.dumps(c["args"], sort_keys=True, ensure_ascii=False)) for c in r["tool_calls"]]  # noqa: E731
    same = sig(a) == sig(b) and a["decision"]["reason"] == b["decision"]["reason"]
    return Result("determinism: 같은 입력 → 같은 호출 순서", same,
                  "일치" if same else "불일치")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="JSON으로 출력")
    ap.add_argument("--runs-dir", default=None, help="실행 기록을 남길 폴더(기본: 임시 폴더)")
    args = ap.parse_args()

    runs_dir = Path(args.runs_dir) if args.runs_dir else Path(tempfile.mkdtemp(prefix="gk-verify-"))
    config.set_runs(runs_dir)
    os.environ["GATEKEEPER_NOW"] = NOW
    os.environ.pop("GATEKEEPER_PROFILE", None)
    os.environ.pop("GATEKEEPER_MODEL", None)

    results: list[Result] = [run_unit_tests()]
    for scenario in SCENARIOS:
        results.extend(verify_run(scenario, runs_dir))
    results.append(verify_determinism(runs_dir))

    failed = [r for r in results if not r.ok]
    summary = {
        "checked": len(results),
        "passed": len(results) - len(failed),
        "failed": len(failed),
        "verdict": "PASS" if not failed else "FAIL",
        "runs_dir": str(runs_dir),
        "results": [r.as_dict() for r in results],
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        width = max(len(r.name) for r in results) + 2
        for r in results:
            print(f"{'PASS' if r.ok else 'FAIL'}  {r.name:<{width}} {r.detail}")
        print()
        print(f"{summary['verdict']}  —  {summary['passed']}/{summary['checked']} 통과, 실패 {summary['failed']}건")
        print(f"실행 기록: {runs_dir}")

    report = Path(runs_dir) / "verification-report.json"
    report.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
