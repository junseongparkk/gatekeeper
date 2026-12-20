#!/usr/bin/env python3
"""데모 영상(영문판) — 서울 거주 가상 인물로 실행 기록 다시 만들기.

데모 영상에 나오는 사용자 예시를 특정 개인이 아니라 **서울에 사는
가상 인물(김하늘, 마포구 거주 프리랜서 디자이너)** 로 두기 위해, 데모 전용 데이터
(`$GATEKEEPER_VIDEO_DIR/demo-en/data/`, 기본 `./video-out/demo-en/data`)로 6개 장면의 실행 기록을 새로 남긴다.

    python3 make_demo_runs_en.py            # 기록 생성(이미 있으면 지우고 다시)
    python3 make_demo_runs_en.py --check    # 생성된 기록이 기대 판단과 맞는지만 확인

본체의 `data/profile.json`·`runs/`는 건드리지 않는다(제출본 재현성 유지).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT_DIR = Path(os.environ.get("GATEKEEPER_VIDEO_DIR", (ROOT / "video-out").resolve())).resolve()
DEMO = OUT_DIR / "demo-en"
DATA = DEMO / "data"
RUNS = DEMO / "runs"
PROFILE = DATA / "profile.json"
NOW = "2026-12-17T11:00:00+09:00"

# (라벨, kind, notice, version, answer, 기대 decision, 기대 approval)
SCENES = [
    ("01-arrive-n03-approve", "notice_arrived", "n03-moduidea-2027", "", "approve", "ACTION", "approved"),
    ("02-arrive-n03-reject", "notice_arrived", "n03-moduidea-2027", "", "reject", "ACTION", "rejected"),
    ("03-arrive-n01-student-only", "notice_arrived", "n01-hetic", "", None, "SILENCE", "none"),
    ("04-arrive-n04-duplicate", "notice_arrived", "n04-zenprep", "", None, "SILENCE", "none"),
    ("05-arrive-n07-prize-tbd", "notice_arrived", "n07-langchain", "v1", None, "HOLD", "none"),
    ("06-change-n07-prize-confirmed", "notice_changed", "n07-langchain", "", "approve", "ACTION", "approved"),
]


def check() -> int:
    bad = 0
    for label, _kind, notice, _ver, _ans, exp_decision, exp_approval in SCENES:
        path = RUNS / label / "record.json"
        if not path.exists():
            print(f"MISSING  {label}")
            bad += 1
            continue
        rec = json.loads(path.read_text(encoding="utf-8"))
        decision = (rec["decision"] or {}).get("decision")
        ok = decision == exp_decision and rec["approval"] == exp_approval
        prof = rec.get("profile", "")
        print(f"{'PASS' if ok else 'FAIL'}  {label:<32} decision={decision} approval={rec['approval']} "
              f"tools={rec['tool_count']} profile={Path(prof).name}")
        bad += 0 if ok else 1
        if rec["profile"] != str(PROFILE):
            print(f"      ! 프로필 경로가 데모 프로필이 아니다: {prof}")
            bad += 1
    print(f"\n{'PASS' if bad == 0 else 'FAIL'} — 데모 실행 기록 {len(SCENES) - bad if bad == 0 else '?'}/{len(SCENES)}")
    return 0 if bad == 0 else 1


def build() -> int:
    os.environ["GATEKEEPER_DATA"] = str(DATA)
    os.environ["GATEKEEPER_RUNS"] = str(RUNS)
    os.environ["GATEKEEPER_PROFILE"] = str(PROFILE)
    os.environ["GATEKEEPER_NOW"] = NOW
    os.environ.pop("GATEKEEPER_MODEL", None)
    sys.path.insert(0, str(ROOT))

    if RUNS.exists():
        shutil.rmtree(RUNS)
    from gatekeeper import config, run  # noqa: E402  (환경변수를 먼저 세팅해야 한다)

    assert config.DATA == DATA, config.DATA
    assert config.RUNS == RUNS, config.RUNS

    for label, kind, notice, version, answer, _d, _a in SCENES:
        rec = run.run_event(kind=kind, notice=notice, version=version, answer=answer,
                            label=label, now=NOW, profile=str(PROFILE))
        decision = (rec["decision"] or {}).get("decision")
        print(f"[{label}] decision={decision} approval={rec['approval']} "
              f"tools={rec['tool_count']} outputs={len(rec['outputs'])}")
    return check()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="이미 만든 기록만 검사")
    args = ap.parse_args()
    return check() if args.check else build()


if __name__ == "__main__":
    raise SystemExit(main())
