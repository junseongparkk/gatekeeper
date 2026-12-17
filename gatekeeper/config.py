"""경로·시간·환경 설정."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("GATEKEEPER_DATA", ROOT / "data"))
RUNS = Path(os.environ.get("GATEKEEPER_RUNS", ROOT / "runs"))
OUTBOX = RUNS / "outbox"

NOTICES = DATA / "notices"


def now() -> datetime:
    """지금 시각. `GATEKEEPER_NOW`로 고정하면 데모·채점에서 같은 판단이 재현된다."""
    fixed = os.environ.get("GATEKEEPER_NOW", "").strip()
    if fixed:
        return datetime.fromisoformat(fixed).astimezone(KST)
    return datetime.now(KST)


def model_id() -> str:
    """라이브 모델 지정. 비어 있으면 오프라인 정책 모델을 쓴다."""
    return os.environ.get("GATEKEEPER_MODEL", "").strip()


def ensure_dirs() -> None:
    RUNS.mkdir(parents=True, exist_ok=True)
    OUTBOX.mkdir(parents=True, exist_ok=True)


def set_runs(path) -> None:
    """실행 기록 위치를 바꾼다(시험·검증에서 임시 폴더를 쓸 때)."""
    global RUNS, OUTBOX
    RUNS = Path(path)
    OUTBOX = RUNS / "outbox"
    ensure_dirs()
