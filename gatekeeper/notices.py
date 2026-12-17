"""공고 파일을 읽고, 판(버전)을 비교한다.

공고 파일은 `data/notices/<id>/vN.md`이고, 첫 `---` 사이가 JSON 메타, 그 아래가 원문이다.
원문은 **한 줄도 손대지 않고** 그대로 들고 다닌다. 판단 근거는 언제나 이 원문의 문장이다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import NOTICES


@dataclass(frozen=True)
class Notice:
    id: str
    title: str
    organizer: str
    meta: dict[str, Any]
    body: str
    path: Path
    version: str

    @property
    def lines(self) -> list[str]:
        return self.body.splitlines()

    def quote(self, needle: str) -> str | None:
        """`needle`이 들어 있는 원문 줄을 그대로 돌려준다(없으면 None)."""
        for line in self.lines:
            if needle in line:
                return line.strip()
        return None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "organizer": self.organizer,
            "version": self.version,
            "source_url": self.meta.get("source_url"),
            "verified_at": self.meta.get("verified_at"),
            "aggregator_only": bool(self.meta.get("aggregator_only", False)),
        }


def parse(path: Path) -> Notice:
    raw = path.read_text(encoding="utf-8")
    if not raw.startswith("---"):
        raise ValueError(f"메타 블록이 없습니다: {path}")
    _, meta_block, body = raw.split("---", 2)
    meta = json.loads(meta_block)
    return Notice(
        id=meta["id"],
        title=meta["title"],
        organizer=meta.get("organizer", ""),
        meta=meta,
        body=body.lstrip("\n"),
        path=path,
        version=meta.get("version", "v1"),
    )


def versions(notice_id: str) -> list[str]:
    folder = NOTICES / notice_id
    if not folder.is_dir():
        return []
    found = []
    for p in sorted(folder.glob("v*.md")):
        m = re.fullmatch(r"v(\d+)", p.stem)
        if m:
            found.append((int(m.group(1)), p.stem))
    return [name for _, name in sorted(found)]


def load(notice_id: str, version: str | None = None) -> Notice:
    """공고 하나를 읽는다. version이 없으면 최신 판."""
    vs = versions(notice_id)
    if not vs:
        raise FileNotFoundError(f"공고가 없습니다: {notice_id}")
    chosen = version or vs[-1]
    if chosen not in vs:
        raise FileNotFoundError(f"{notice_id}에 {chosen} 판이 없습니다 (있는 판: {', '.join(vs)})")
    return parse(NOTICES / notice_id / f"{chosen}.md")


def list_notices() -> list[Notice]:
    """폴더마다 최신 판 하나씩."""
    if not NOTICES.is_dir():
        return []
    out = []
    for folder in sorted(p for p in NOTICES.iterdir() if p.is_dir()):
        vs = versions(folder.name)
        if vs:
            out.append(load(folder.name, vs[-1]))
    return out


# --------------------------------------------------------------------------
# 사실 추출: 판단이 아니라 '원문에서 찾은 것'만 돌려준다.
# --------------------------------------------------------------------------

DATE_RE = re.compile(r"(20\d{2})[-.년]\s*(\d{1,2})[-.월]\s*(\d{1,2})일?")
TIME_RE = re.compile(r"(\d{1,2}):(\d{2})")

SECTION_KEYS = {
    "참가 자격": "eligibility",
    "자격": "eligibility",
    "제출물": "requirements",
    "시상": "prize",
    "일정": "schedule",
}


def _sections(lines: list[str]) -> dict[str, list[str]]:
    """`## 제목` 단위로 원문을 나눈다."""
    sections: dict[str, list[str]] = {}
    current = "개요"
    for line in lines:
        if line.startswith("## "):
            current = line[3:].strip()
            sections.setdefault(current, [])
        else:
            sections.setdefault(current, []).append(line)
    return sections


def find_deadline(notice: Notice) -> tuple[datetime | None, str | None]:
    """마감 시각과 그 근거 줄.

    '마감'이 적힌 줄을 먼저 보고, 없으면 '접수' 일정 줄에서 마지막 날짜를 마감으로 본다
    (예: `참가 접수: 2026-12-20 ~ 2027-01-30 18:00`).
    """
    for key in ("마감", "접수 마감", "접수"):
        for line in notice.lines:
            if key not in line or "발표" in line:
                continue
            dates = list(DATE_RE.finditer(line))
            if not dates:
                continue
            d = dates[-1]
            y, mo, da = (int(x) for x in d.groups())
            t = TIME_RE.search(line[d.end():])
            hour, minute = (int(t.group(1)), int(t.group(2))) if t else (23, 59)
            try:
                return datetime(y, mo, da, hour, minute, tzinfo=_kst()), line.strip()
            except ValueError:
                continue
    return None, None


def _kst():
    from .config import KST

    return KST


OPEN_PHRASES = ("누구나", "제한이 없", "제한 없", "만 19세 이상", "누구든지")

PRIZE_UNKNOWN = ("TBD", "tbd", "미정", "추후", "확정되는 대로", "별도 안내")


def find_prize(notice: Notice) -> tuple[str | None, str | None, bool]:
    """(시상 요약, 근거 줄, 확정 여부). 확정 여부가 False면 상금 미정이다."""
    sections = _sections(notice.lines)
    prize_lines = [ln.strip() for ln in sections.get("시상", []) if ln.strip().startswith("-")]
    if not prize_lines:
        return None, None, False
    joined = " / ".join(prize_lines)
    unknown = any(mark in joined for mark in PRIZE_UNKNOWN)
    return joined, prize_lines[0], not unknown


def find_contact(notice: Notice) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in notice.lines:
        for mail in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", line):
            out.setdefault("email", mail)
        phone = re.search(r"0\d{1,2}-\d{3,4}-\d{4}", line)
        if phone:
            out.setdefault("phone", phone.group(0))
    return out


def find_requirements(notice: Notice) -> list[str]:
    sections = _sections(notice.lines)
    return [ln.strip()[2:].strip() for ln in sections.get("제출물", []) if ln.strip().startswith("-")]


def has_open_eligibility(notice: Notice) -> tuple[bool, str | None]:
    sections = _sections(notice.lines)
    for line in sections.get("참가 자격", []):
        if any(p in line for p in OPEN_PHRASES):
            return True, line.strip()
    return False, None


# --------------------------------------------------------------------------
# 판 비교
# --------------------------------------------------------------------------

MATERIAL_FIELDS = ("title", "deadline", "prize", "eligibility", "requirements", "fee", "period")

FIELD_LABELS = {
    "title": "제목",
    "deadline": "마감",
    "prize": "시상",
    "eligibility": "참가 자격",
    "requirements": "제출물",
    "fee": "참가비",
    "period": "접수 기간",
    "contact": "문의처",
}


def _fee_line(notice: Notice) -> str | None:
    for line in notice.lines:
        if "참가비" in line or "출품료" in line or "응모비" in line:
            return line.strip()
    return None


def _period_line(notice: Notice) -> str | None:
    for line in notice.lines:
        if ("접수" in line or "공고" in line) and DATE_RE.search(line):
            return line.strip()
    return None


def facts(notice: Notice) -> dict[str, Any]:
    deadline, deadline_line = find_deadline(notice)
    prize, prize_line, prize_known = find_prize(notice)
    open_ok, eligibility_line = has_open_eligibility(notice)
    return {
        "title": notice.title,
        "deadline": deadline.isoformat() if deadline else None,
        "deadline_line": deadline_line,
        "prize": prize,
        "prize_line": prize_line,
        "prize_known": prize_known,
        "eligibility_open": open_ok,
        "eligibility_line": eligibility_line,
        "requirements": find_requirements(notice),
        "contact": find_contact(notice),
        "fee": _fee_line(notice),
        "period": _period_line(notice),
    }


@dataclass(frozen=True)
class Change:
    field: str
    before: str | None
    after: str | None
    material: bool
    quote: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "label": FIELD_LABELS.get(self.field, self.field),
            "before": self.before,
            "after": self.after,
            "material": self.material,
            "quote": self.quote,
        }


def diff(old: Notice, new: Notice) -> list[Change]:
    """두 판의 사실 차이. `material`이 False면 사용자가 개입할 이유가 없는 변화다."""
    a, b = facts(old), facts(new)
    out: list[Change] = []
    for field in MATERIAL_FIELDS:
        before, after = a.get(field), b.get(field)
        if field == "requirements":
            before = " · ".join(before or [])
            after = " · ".join(after or [])
            # 순서만 다른 경우는 변화로 보지 않는다.
            if set((before or "").split(" · ")) == set((after or "").split(" · ")):
                continue
        if before == after:
            continue
        quote = b.get(f"{field}_line") if isinstance(b.get(f"{field}_line"), str) else None
        if quote is None and field == "requirements":
            quote = new.quote("제출물")
        if quote is None:
            quote = (after or "")[:120] or None
        out.append(Change(field=field, before=before, after=after,
                          material=field in MATERIAL_FIELDS, quote=quote))
    if a.get("contact") != b.get("contact"):
        out.append(Change(field="contact", before=json.dumps(a.get("contact"), ensure_ascii=False),
                          after=json.dumps(b.get("contact"), ensure_ascii=False),
                          material=False, quote=b.get("contact_line")))
    return out
