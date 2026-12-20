#!/usr/bin/env python3
"""시연용 실행 기록 10건을 v3로 다시 만든다.

    python3 make_runs.py

기준 시각은 2026-12-17 11:00 KST로 고정한다(같은 입력 → 같은 기록).
결과물은 `runs/<label>/`에 남고, 화면·설명서·영상이 이 기록을 읽는다.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gatekeeper import config, run  # noqa: E402

NOW = "2026-12-17T11:00:00+09:00"
FIX = ROOT / "tests" / "fixtures"

RUNS = [
    ("01-arrive-n03-approve", dict(kind="notice_arrived", notice="n03-moduidea-2027", answer="approve")),
    ("02-arrive-n03-reject", dict(kind="notice_arrived", notice="n03-moduidea-2027", answer="reject")),
    ("03-arrive-n01-student-only", dict(kind="notice_arrived", notice="n01-hetic")),
    ("04-arrive-n04-duplicate", dict(kind="notice_arrived", notice="n04-zenprep")),
    ("05-arrive-n07-prize-tbd", dict(kind="notice_arrived", notice="n07-langchain", version="v1")),
    ("06-change-n07-prize-confirmed", dict(kind="notice_changed", notice="n07-langchain", answer="approve")),
    ("07-change-n03-contact-only", dict(kind="notice_changed", notice="n03-moduidea-2027")),
    ("08-tick-quiet", dict(kind="check_tick")),
    ("09-arrive-n06-unverified", dict(kind="notice_arrived", notice="n06-kwater")),
    ("10-personal-n01-student", dict(kind="notice_arrived", notice="n01-hetic", answer="approve",
                                     profile="tests/fixtures/profile-student.json")),
]


def main() -> int:
    outbox = config.OUTBOX
    for name in [d.name for d in config.RUNS.iterdir() if d.is_dir() and d.name != "outbox"]:
        shutil.rmtree(config.RUNS / name)
    if outbox.exists():
        shutil.rmtree(outbox)
    config.ensure_dirs()
    for label, kwargs in RUNS:
        rec = run.run_event(label=label, now=NOW, **kwargs)
        d = rec.get("decision") or {}
        # 그 실행이 남긴 결과물을 **그 실행 폴더에** 복사해 둔다.
        # 공용 outbox는 다음 실행이 지우기 때문에, 실행별 스냅숏이 없으면 증거가 사라진다.
        nid = rec.get("notice")
        if nid:
            src = config.OUTBOX / nid
            dst = config.RUNS / label / "outbox"
            if src.is_dir() and any(src.iterdir()):
                if dst.exists():
                    shutil.rmtree(dst)
                shutil.copytree(src, dst)
        print(f"{label:32} tools={rec['tool_count']:2}  decision={d.get('decision')}  "
              f"approval={rec['approval']}  files={len(rec['outputs'])}")
    # 공용 outbox는 비워 둔다(실행별 스냅숏만 남긴다)
    if config.OUTBOX.exists():
        shutil.rmtree(config.OUTBOX)
        config.ensure_dirs()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
