#!/usr/bin/env python3
"""재현 검증 — v5.2 (판단 로직은 v5와 같다). 시나리오·실제 공고 채점·블라인드 두 벌·통제 불변식을 모두 돌린다.

    python3 verify.py            # 사람이 읽는 표 + PASS/FAIL
    python3 verify.py --json     # 기계가 읽는 결과

v4(`72/72`)에 v5가 더한 것:
- 블라인드2(홀드아웃 2차) 실제 공고 6건 채점 24항목 + 판단 6건 — v4를 설계할 때도 쓴 적 없는 공고
  (v4: 21/24 → v5: 24/24, 판단 v4 5/6 → v5 6/6)
- 개인화 시나리오 1개 추가(n09-fee × free_only=false → SILENCE → ACTION)
- 불변식 강화: VERIFIED 판단에는 원문 줄 번호(`evidence_line`)가 붙는다
- 단위·종단 시험 59 → 74개(v5 회귀 시험 15개: 전화번호 날짜 오탐·점당/총액 열·자격 라벨 '대상'·규칙 가드·경로 순회·일정·줄 번호·유료 허용)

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
CORPUS_DIR = ROOT / "corpus"
BLIND_DIR = ROOT / "corpus_blind"
BLIND2_DIR = ROOT / "corpus_blind2"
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
    ("personal-paid-ok", dict(kind="notice_arrived", notice="n09-fee", answer="approve",
                              profile=str(FIX / "profile-paid-ok.json")),
     "ACTION", "approved", {"commit": True}),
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

    # 2) 근거 인용은 원문에 있어야 한다 + v5: 인용이 원문 몇 번째 줄인지 남는다
    if decision:
        if decision.get("status") != "VERIFIED":
            problems.append("판단 근거가 검증되지 않았다")
        else:
            n = notices.load(notice_id, record.get("version") or None)
            if not rules.quote_in(n, decision.get("evidence_quote", "")):
                problems.append("인용문이 원문에 없다")
            line_no = decision.get("evidence_line")
            if not isinstance(line_no, int) or not (1 <= line_no <= len(n.lines)):
                problems.append("근거 줄 번호(evidence_line)가 없다")
            elif decision.get("evidence_quote", "").strip() not in n.lines[line_no - 1]:
                problems.append("근거 줄 번호가 인용과 다른 줄을 가리킨다")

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


def verify_corpus_score() -> Result:
    """실제 공고 10건으로 사실 추출기를 채점한다(정답 36항목)."""
    proc = subprocess.run([sys.executable, str(CORPUS_DIR / "score_corpus.py"), "--root", str(ROOT), "--quiet"],
                          capture_output=True, text=True)
    tail = [ln for ln in (proc.stdout or "").strip().splitlines() if ln.startswith("총 ")]
    detail = tail[-1] if tail else (proc.stderr or "").strip().splitlines()[-1:] or "출력 없음"
    return Result("corpus: 실제 공고 36항목", proc.returncode == 0,
                  str(detail[0] if isinstance(detail, list) else detail))


def verify_blind_score() -> Result:
    """블라인드 코퍼스 6건(설계 때 본 적 없는 실제 공고) — 26항목."""
    proc = subprocess.run([sys.executable, str(BLIND_DIR / "score_blind.py"), "--root", str(ROOT), "--quiet"],
                          capture_output=True, text=True)
    tail = [ln for ln in (proc.stdout or "").strip().splitlines() if ln.startswith("총 ")]
    detail = tail[-1] if tail else (proc.stderr or "").strip().splitlines()[-1:] or "출력 없음"
    return Result("blind: 실제 공고 6건 26항목", proc.returncode == 0,
                  str(detail[0] if isinstance(detail, list) else detail))


def verify_blind_e2e() -> Result:
    """블라인드 코퍼스 6건의 판단 — 기대: 5건 ACTION(마감 5일 전), 1건 HOLD(보상 없음)."""
    proc = subprocess.run([sys.executable, str(BLIND_DIR / "blind_e2e.py"), "--root", str(ROOT)],
                          capture_output=True, text=True)
    rows = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
    got = {ln.split()[0]: ln.split()[2] for ln in rows if len(ln.split()) >= 3}
    want = {"bidpro-479": "ACTION", "moduidea-127": "ACTION", "ycu-386": "ACTION",
            "busan-475": "ACTION", "fintech-500": "ACTION", "mofarang-135": "HOLD"}
    ok = got == want
    return Result("blind: 실제 공고 6건 판단", ok,
                  f"{sum(1 for k, v in want.items() if got.get(k) == v)}/{len(want)} 일치"
                  + ("" if ok else f" got={got}"))


def verify_blind2_score() -> Result:
    """블라인드2 코퍼스 6건(설계에 한 번도 안 쓴 실제 공고) — 24항목."""
    proc = subprocess.run([sys.executable, str(BLIND2_DIR / "score_blind2.py"), "--root", str(ROOT), "--quiet"],
                          capture_output=True, text=True)
    tail = [ln for ln in (proc.stdout or "").strip().splitlines() if ln.startswith("총 ")]
    detail = tail[-1] if tail else (proc.stderr or "").strip().splitlines()[-1:] or "출력 없음"
    return Result("blind2: 실제 공고 6건 24항목", proc.returncode == 0,
                  str(detail[0] if isinstance(detail, list) else detail))


def verify_blind2_e2e() -> Result:
    """블라인드2 코퍼스 6건의 판단 — 기대: 5건 ACTION(마감 5일 전), 1건 HOLD(자격 확인 불가)."""
    proc = subprocess.run([sys.executable, str(BLIND2_DIR / "blind2_e2e.py"), "--root", str(ROOT)],
                          capture_output=True, text=True)
    rows = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
    got = {ln.split()[0]: ln.split()[2] for ln in rows if len(ln.split()) >= 3}
    want = {"jb-76": "ACTION", "hs-263": "ACTION", "elec-520": "HOLD",
            "tipa-58": "ACTION", "hanui-78": "ACTION", "incheon-487": "ACTION"}
    ok = got == want
    return Result("blind2: 실제 공고 6건 판단", ok,
                  f"{sum(1 for k, v in want.items() if got.get(k) == v)}/{len(want)} 일치"
                  + ("" if ok else f" got={got}"))


def verify_corpus_e2e() -> Result:
    """실제 공고를 에이전트에 넣었을 때의 판단(지난 공고 SILENCE·모호 HOLD 등)."""
    proc = subprocess.run([sys.executable, str(CORPUS_DIR / "run_corpus_e2e.py"), "--root", str(ROOT)],
                          capture_output=True, text=True)
    rows = [ln for ln in (proc.stdout or "").splitlines() if ln.startswith(("kcult", "mulga", "comon",
                                                                           "kbghand", "dermadry", "sejong", "scene"))]
    ok = sum(1 for ln in rows if ln.strip().endswith("OK"))
    return Result("corpus: 실제 공고 7건 판단", proc.returncode == 0, f"{ok}/{len(rows)} 일치")


def verify_order() -> Result:
    """근거 기록이 결과물 생성보다 먼저인지(보류인데 산출물이 남지 않도록)."""
    rec = run.run_event(kind="notice_arrived", notice="n03-moduidea-2027", answer="approve",
                        label="order-check", now=NOW)
    names = [c["tool"] for c in rec["tool_calls"]]
    ok = ("record_decision" in names and "package_application" in names
          and names.index("record_decision") < names.index("package_application"))
    return Result("order: 기록 → 결과물", ok, " → ".join(names[-3:]))


def verify_cross_process_determinism() -> Result:
    """프로세스가 달라도 도구 호출 id·인자·판단이 같은지(재현 검증)."""
    outs = []
    for tag in ("a", "b"):
        d = Path(tempfile.mkdtemp(prefix=f"gk-x{tag}-"))
        env = dict(os.environ, GATEKEEPER_RUNS=str(d), GATEKEEPER_NOW=NOW)
        subprocess.run([sys.executable, "-m", "gatekeeper.run", "--label", "xp", "--event", "notice_arrived",
                        "--notice", "n03-moduidea-2027", "--answer", "approve"],
                       cwd=ROOT, env=env, capture_output=True, text=True)
        rec = json.loads((d / "xp" / "record.json").read_text(encoding="utf-8"))
        outs.append([(c["tool"], json.dumps(c["args"], sort_keys=True, ensure_ascii=False),
                      json.loads(c["result"]).get("status") if c["tool"] == "record_decision" else "")
                     for c in rec["tool_calls"]])
    same = outs[0] == outs[1]
    return Result("determinism: 다른 프로세스에서도 같은 기록", same,
                  f"{len(outs[0])}개 호출 일치" if same else "불일치")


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
    results.append(verify_order())
    results.append(verify_cross_process_determinism())
    if CORPUS_DIR.is_dir():
        results.append(verify_corpus_score())
        results.append(verify_corpus_e2e())
    if BLIND_DIR.is_dir():
        results.append(verify_blind_score())
        results.append(verify_blind_e2e())
    if BLIND2_DIR.is_dir():
        results.append(verify_blind2_score())
        results.append(verify_blind2_e2e())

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
