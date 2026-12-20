#!/usr/bin/env python3
"""`docs/실행기록.md`를 runs/의 실제 기록에서 다시 만든다.

    python3 make_runs.py && python3 make_docs_runs.py

v3에서 더한 것: 각 기록에 **도구 호출 순서**를 그대로 적는다(근거 기록이 결과물보다 먼저라는
순서가 문서에서도 보이도록).
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
OUT = ROOT / "docs" / "실행기록.md"

KIND_LABEL = {"notice_arrived": "새 안내문 도착", "notice_changed": "안내문 개정", "check_tick": "정기 확인"}


def load(run_dir: Path) -> dict:
    return json.loads((run_dir / "record.json").read_text(encoding="utf-8"))


def main() -> int:
    run_dirs = sorted(p for p in RUNS.iterdir() if p.is_dir() and (p / "record.json").exists())
    records = [load(p) for p in run_dirs]
    lines = ["# 실행 기록 — 핵심 10건", "",
             "`runs/<run_id>/`에 원본이 있습니다. 모든 기록은 판단 시각을 `2026-12-17 11:00 (KST)`로 고정해 만들었습니다.",
             "같은 명령을 다시 실행하면 같은 판단이 나옵니다.", "",
             "| # | 실행 | 이벤트 | 판단 | 승인 | 도구 | 남긴 이유 |",
             "|---|---|---|---|---|---|---|"]
    for i, r in enumerate(records, 1):
        d = r.get("decision") or {}
        lines.append(
            f"| {i} | `{r['run_id']}` | `{r['event'].replace('[event] ', '')}` | "
            f"**{d.get('decision') or '—'}** | {r['approval']} | {r['tool_count']} | "
            f"{(d.get('reason') or '새 안내문 없음').replace('|', '/')} |")
    lines += ["", "---", "", "## 각 기록에서 볼 것", ""]
    for r in records:
        d = r.get("decision") or {}
        tools = " → ".join(c["tool"] for c in r["tool_calls"]) or "없음"
        lines += [f"### `{r['run_id']}`", "",
                  f"- 이벤트: `{r['event'].replace('[event] ', '')}` ({KIND_LABEL.get(r['event'].split('kind=')[1].split()[0], '')})",
                  f"- 판단: **{d.get('decision') or '—'}**, 승인: `{r['approval']}`, 도구 {r['tool_count']}회",
                  f"- 도구 순서: `{tools}`"]
        if d.get("evidence_quote"):
            lines.append(f"- 근거 인용: “{d['evidence_quote']}”")
        if d.get("status"):
            lines.append(f"- 근거 검증: `{d['status']}`")
        lines.append(f"- 마지막 메시지: {r['final_message'].strip()}")
        snap = RUNS / r["run_id"] / "outbox"
        if snap.is_dir():
            names = sorted(x.name for x in snap.iterdir() if x.is_file())
            lines.append(f"- 결과물 {len(names)}개 (`runs/{r['run_id']}/outbox/`): " + ", ".join(names))
        lines.append("")
    OUT.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"{OUT} · {len(records)}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
