#!/usr/bin/env python3
"""블라인드2(홀드아웃 2차) 코퍼스로 사실 추출기를 채점한다 — v4 vs v5.

v4·v5를 설계할 때 한 번도 쓰지 않은 실제 공고 6건(2026-12-19 수집)의 24항목.
v4의 `corpus_blind`와 같은 항목(마감 날짜·시각, 상금 확정·최대 금액, 자격 개방)을 그대로 적용한다.

    python3 corpus_blind2/score_blind2.py --root .
    python3 corpus_blind2/score_blind2.py --root . --json out.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--json", default=None)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    sys.path.insert(0, str(root))
    from gatekeeper import notices, rules  # noqa: E402

    expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))["notices"]
    rows = []
    totals = {"fields": 0, "pass": 0}
    for nid, exp in expected.items():
        n = notices.parse(HERE / nid / "v1.md")
        deadline, deadline_line = notices.find_deadline(n)
        prize, prize_line, prize_known = notices.find_prize(n)
        prize_max = rules.max_prize_krw(n) if hasattr(rules, "max_prize_krw") else None
        open_ok, elig_line = notices.has_open_eligibility(n)
        elig_class = "open" if open_ok else "other"

        checks = {}

        def add(name, ok, got, want):
            checks[name] = {"ok": bool(ok), "got": got, "want": want}
            totals["fields"] += 1
            totals["pass"] += 1 if ok else 0

        d_date = deadline.date().isoformat() if deadline else None
        d_time = deadline.strftime("%H:%M") if deadline else None
        if exp["deadline_date"] is not None:
            add("deadline_date", d_date == exp["deadline_date"], d_date, exp["deadline_date"])
        if exp.get("deadline_time"):
            add("deadline_time", d_time == exp["deadline_time"], d_time, exp["deadline_time"])
        if exp.get("prize_known") is not None:
            add("prize_known", prize_known == exp["prize_known"], prize_known, exp["prize_known"])
        if exp.get("prize_max_krw") is not None:
            add("prize_max_krw", prize_max == exp["prize_max_krw"], prize_max, exp["prize_max_krw"])
        if exp.get("eligibility") in ("open", "students_only"):
            want_open = exp["eligibility"] == "open"
            add("eligibility_open", open_ok == want_open, elig_class, exp["eligibility"])

        rows.append({
            "notice": nid, "title": n.title,
            "deadline": deadline.isoformat() if deadline else None,
            "deadline_line": deadline_line,
            "prize_known": prize_known, "prize_max_krw": prize_max, "prize_line": prize_line,
            "eligibility_open": open_ok, "eligibility_line": elig_line,
            "checks": checks, "pass": sum(1 for c in checks.values() if c["ok"]), "total": len(checks),
        })

    if not args.quiet:
        print(f"{'공고':14} {'마감(추출)':22} {'상금':>12}  판정")
        for r in rows:
            got = r["deadline"][:19] if r["deadline"] else "—"
            pm = f"{r['prize_max_krw']:,}" if r["prize_max_krw"] else ("미정" if not r["prize_known"] else "—")
            print(f"{r['notice']:14} {got:22} {pm:>12}  {r['pass']}/{r['total']}")
            for name, c in r["checks"].items():
                if not c["ok"]:
                    print(f"    ✗ {name}: got={c['got']} want={c['want']}")
    rate = totals["pass"] / totals["fields"] * 100 if totals["fields"] else 0.0
    print(f"\n총 {totals['pass']}/{totals['fields']} 항목 통과 ({rate:.1f}%)")
    if args.json:
        Path(args.json).write_text(json.dumps(
            {"root": str(root), "totals": totals, "rate": round(rate, 1), "rows": rows},
            ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if totals["pass"] == totals["fields"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
