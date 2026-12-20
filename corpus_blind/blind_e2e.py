#!/usr/bin/env python3
"""블라인드 코퍼스 6건을 에이전트에 넣어 '판단'까지 본다 — v3 vs v4.

각 공고의 마감 5일 전을 기준 시각으로 고정한다(마감 임박 48시간 밖, 미래).
기대: 자격 개방·상금 확정·공식 원문·마감이 모두 확인되면 ACTION(승인 대기), 아니면 HOLD/SILENCE.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))["notices"]
BLIND = list(EXPECTED)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    root = Path(args.root).resolve()
    sys.path.insert(0, str(root))

    tmp = Path(tempfile.mkdtemp(prefix="gk-blind-"))
    data = tmp / "data"
    shutil.copytree(root / "data", data)
    for nid in BLIND:
        dst = data / "notices" / nid
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy(HERE / nid / "v1.md", dst / "v1.md")
    (data / "history.json").write_text(json.dumps({"entries": []}, ensure_ascii=False), encoding="utf-8")
    os.environ["GATEKEEPER_DATA"] = str(data)
    os.environ["GATEKEEPER_RUNS"] = str(tmp / "runs")

    from gatekeeper import run  # noqa: E402

    rows = []
    for nid in BLIND:
        d = datetime.fromisoformat(EXPECTED[nid]["deadline_date"] + "T12:00:00+09:00")
        now = (d - timedelta(days=5)).isoformat(timespec="seconds")
        rec = run.run_event(kind="notice_arrived", notice=nid, label=f"b-{nid}", now=now)
        dec = (rec.get("decision") or {}).get("decision")
        quote = ((rec.get("decision") or {}).get("evidence_quote") or "")[:70]
        rows.append({"notice": nid, "now": now, "decision": dec, "quote": quote,
                     "tools": [c["tool"] for c in rec["tool_calls"]],
                     "final_message": rec.get("final_message")})
        print(f"{nid:14} {now[:16]}  {dec:8}  {quote}")
    if args.json:
        Path(args.json).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
