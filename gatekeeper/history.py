"""중복 판정 — 같은 대회에 두 번 쓰지 않기 위한 것.

문자 3-gram 자카드 유사도로 제목을 비교하고, 회차(edition)가 다르면 중복으로 보지 않는다.
'데이콘 월간 해커톤 1월'과 '2월'은 같은 시리즈지만 다른 대회이기 때문이다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from .config import DATA
from .notices import Notice

THRESHOLD = 0.55


def load_history(path=None) -> dict[str, Any]:
    p = path or DATA / "history.json"
    return json.loads(p.read_text(encoding="utf-8"))


def norm(text: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]+", " ", (text or "").lower()).strip()


def trigrams(text: str) -> set[str]:
    t = norm(text).replace(" ", "")
    if len(t) < 3:
        return {t} if t else set()
    return {t[i:i + 3] for i in range(len(t) - 2)}


def similarity(a: str, b: str) -> float:
    ga, gb = trigrams(a), trigrams(b)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


EDITIONS = (
    (re.compile(r"(20\d{2})\s*년\s*(\d{1,2})\s*월"), lambda m: f"{m.group(1)}-{int(m.group(2)):02d}"),
    (re.compile(r"\bV(\d+)\b"), lambda m: f"V{m.group(1)}"),
    (re.compile(r"(20\d{2})"), lambda m: m.group(1)),
)


def edition_of(text: str) -> str | None:
    """제목에서 회차를 뽑는다. '2027년 2월' → 2027-02, 'V1' → V1, '2027' → 2027."""
    for pattern, fmt in EDITIONS:
        m = pattern.search(text or "")
        if m:
            return fmt(m)
    return None


@dataclass
class Duplicate:
    entry: dict[str, Any]
    score: float
    same_edition: bool
    note: str

    @property
    def is_duplicate(self) -> bool:
        return self.score >= THRESHOLD and self.same_edition

    def as_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry.get("id"),
            "title": self.entry.get("title"),
            "status": self.entry.get("status"),
            "score": round(self.score, 3),
            "same_edition": self.same_edition,
            "is_duplicate": self.is_duplicate,
            "note": self.note,
        }


def find(notice: Notice, history: dict[str, Any] | None = None) -> Duplicate | None:
    """가장 비슷한 이력 하나. 없으면 None."""
    history = history or load_history()
    best: Duplicate | None = None
    for entry in history.get("entries", []):
        titles = [entry.get("title", "")] + list(entry.get("aliases", []))
        score = max(similarity(notice.title, t) for t in titles if t)
        score = max(score, 0.9 * similarity(f"{notice.title} {notice.organizer}",
                                            f"{entry.get('title','')} {entry.get('organizer','')}"))
        if best is None or score > best.score:
            n_ed = edition_of(notice.title)
            e_ed = entry.get("edition") or edition_of(entry.get("title", ""))
            same = True
            if n_ed and e_ed:
                same = n_ed == e_ed
            note = "같은 회차" if same else f"같은 시리즈의 다른 회차 ({e_ed} → {n_ed})"
            best = Duplicate(entry=entry, score=score, same_edition=same, note=note)
    return best
