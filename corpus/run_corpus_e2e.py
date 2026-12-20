#!/usr/bin/env python3
"""실제 공고 10건을 에이전트에 그대로 넣어 '판단'까지 확인한다.

    python3 corpus/run_corpus_e2e.py --root .

- 코퍼스 공고를 임시 데이터 폴더로 복사하고, 이력은 비운다(중복 판정이 아니라
  마감·자격·상금 판단을 보는 시험이므로).
- 기준 시각은 2026-12-17 22:30 KST로 고정한다.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORPUS = HERE
NOW = "2026-12-17T22:30:00+09:00"

EXPECT = {
    # 이미 지난 공고 → 개입하지 않는다(SILENCE)
    "kcult-127": "SILENCE",
    "mulga-97": "SILENCE",
    # 마감이 살아 있고 자격·상금이 확인되는 공고 → 진행(ACTION)
    "comon-60": "ACTION",
    "kbghand-78": "HOLD",     # 마감 12-18 18:00 = 20시간 남음 → '마감 임박' 보류
    "dermadry-50": "SILENCE",  # 재학·휴학생 전용 → 졸업자 제외
    # 자격은 열려 있으나 상금이 없는 모집공고 → 보류
    "sejong-15gi": "HOLD",
    # 한 페이지에 공모전이 둘 → 마감을 단정하지 않고 보류
    "scene-56": "HOLD",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    args = ap.parse_args()
    root = Path(args.root).resolve()
    sys.path.insert(0, str(root))

    tmp = Path(tempfile.mkdtemp(prefix="gk-corpus-"))
    data = tmp / "data"
    shutil.copytree(root / "data", data)
    for nid in EXPECT:
        dst = data / "notices" / nid
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy(CORPUS / nid / "v1.md", dst / "v1.md")
    (data / "history.json").write_text(json.dumps({"entries": []}, ensure_ascii=False), encoding="utf-8")
    os.environ["GATEKEEPER_DATA"] = str(data)
    os.environ["GATEKEEPER_RUNS"] = str(tmp / "runs")

    from gatekeeper import run  # noqa: E402

    outdir = HERE / "01-검증" / "코퍼스-실행기록"
    outdir.mkdir(parents=True, exist_ok=True)
    ok_all = True
    summary = []
    print(f"{'공고':14} {'기대':7} {'실제':7} {'남은시간':>8}  근거")
    for nid, want in EXPECT.items():
        rec = run.run_event(kind="notice_arrived", notice=nid, label=f"c-{nid}", now=NOW)
        got = (rec.get("decision") or {}).get("decision")
        hours = None
        for call in rec["tool_calls"]:
            if call["tool"] == "check_capacity":
                try:
                    hours = json.loads(call["result"]).get("hours_left")
                except Exception:
                    pass
        ev = ((rec.get("decision") or {}).get("evidence_quote") or "")[:46]
        ok = got == want
        ok_all &= ok
        summary.append({"notice": nid, "want": want, "got": got, "hours_left": hours,
                        "tools": [c["tool"] for c in rec["tool_calls"]],
                        "final_message": rec.get("final_message"),
                        "outputs": rec.get("outputs"),
                        "ok": ok})
        (outdir / f"{nid}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        h = f"{hours:.1f}" if isinstance(hours, (int, float)) else "—"
        print(f"{nid:14} {want:7} {str(got):7} {h:>8}  {'OK' if ok else '✗ ' + ev}")

    (outdir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n임시 데이터:", data)
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
