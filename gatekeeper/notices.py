"""공고 파일을 읽고, 판(버전)을 비교한다 — v3.

v2와 달라진 점(실제 공고 10건 채점에서 드러난 결함을 고친 것):
1. **날짜 범위의 끝을 마감으로 읽는다.** v2는 `2026년 12월 02일~12월 20일`에서
   첫 날짜(12-02)를 마감으로 잡아 18일 이르게 판단했다.
2. **연도 없는 날짜·2자리 연도를 읽는다.** `~ 20.(일)`, `’26. 12. 28.` 같은 표기가 흔하다.
3. **시각 표기를 읽는다.** `24시`, `18시`, `오후 11시 59분`, `17:59:59`, `24:00`.
4. **마크다운 제목이 없어도 절을 찾는다.** 실제 공고는 `05 시상내역`, `2. 공모 일정`,
   `3. 참가 자격`처럼 쓴다. 제목 줄만 있고 값이 다음 줄에 오는 표도 따라간다.
5. **상금 '미정'을 줄 단위로 판정한다.** 특별상만 미정인 공고를 통째로 미정으로 보지 않는다.
6. **모호하면 모호하다고 돌려준다.** 한 페이지에 공모전이 둘 이상이면 마감을 하나로 단정하지 않는다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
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


# 공고 id는 폴더 이름 하나다 — 경로 구분자·상위 경로(..)가 들어오면 파일시스템 밖을 읽을 수 있다(v5 보안).
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def validate_notice_id(notice_id: str) -> str:
    """공고 id 형식을 확인한다. 경로 순회(`../`)·구분자·빈 값은 거부한다."""
    if not isinstance(notice_id, str) or not _ID_RE.match(notice_id) or ".." in notice_id:
        raise ValueError(f"잘못된 공고 id입니다: {notice_id!r}")
    return notice_id


def versions(notice_id: str) -> list[str]:
    validate_notice_id(notice_id)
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
# 날짜·시각 — 실제 공고 표기를 읽는다
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class DateHit:
    start: int
    end: int
    year: int | None
    month: int
    day: int

    def resolve(self, anchor_year: int) -> "DateHit":
        if self.year is not None:
            return self
        return DateHit(self.start, self.end, anchor_year, self.month, self.day)


_Y4 = r"(20\d{2})"
_Y2 = r"[’'‘`ʼ＇](\d{2})"
_SEP = r"\s*[.\-/]\s*"

_PATTERNS: list[re.Pattern[str]] = [
    # 2026년 12월 20일(일)
    re.compile(rf"{_Y4}\s*년\s*(\d{{1,2}})\s*월\s*(\d{{1,2}})\s*일?"),
    # 2026. 12. 20. / 2026-12-20 / 2026/12/20
    re.compile(rf"{_Y4}{_SEP}(\d{{1,2}}){_SEP}(\d{{1,2}})\s*\.?"),
    # ’26. 12. 28. / '26.12.16
    re.compile(rf"{_Y2}{_SEP}(\d{{1,2}}){_SEP}(\d{{1,2}})\s*\.?"),
    # 12. 20. / 12/20 / 12월 20일  — 연도 없음
    re.compile(r"(?<![\d.’'‘`ʼ＇])(\d{1,2})\s*(?:[.\-/]|월)\s*(\d{1,2})\s*(?:일|\.)?"),
]

# 범위의 끝이 '일'만 있는 표기: `2026. 12. 14.(월) ~ 20.(일)`
_DAY_ONLY = re.compile(r"(?:~|～|-|–|—|부터)\s*(\d{1,2})\s*\.?(?:\s*\([^)]*\))?\s*(?:일|까지)?")


# v5: 전화번호 `02-2204-8075`의 `02-22`가 `2월 22일`로 읽혀 마감 후보가 둘로 갈라졌다(블라인드2 hs-263).
#     날짜를 찾기 전에 전화번호를 같은 길이의 공백으로 덮어 위치는 그대로 두고 오탐만 없앤다.
_PHONE_RE = re.compile(r"(?<!\d)(?:0\d{1,2}[-.\s]?\d{3,4}[-.\s]\d{4}|\d{2,4}-\d{3,4}-\d{4})(?!\d)")


def _mask_phones(line: str) -> str:
    return _PHONE_RE.sub(lambda m: " " * len(m.group(0)), line)


def _dates_in(line: str) -> list[DateHit]:
    """한 줄에서 날짜를 모두 찾아 위치 순으로 돌려준다(겹치는 것은 긴 쪽만 남긴다)."""
    scan = _mask_phones(line)      # 같은 길이 — 위치(start/end)는 원문 기준 그대로
    hits: list[DateHit] = []
    for i, pat in enumerate(_PATTERNS):
        for m in pat.finditer(scan):
            groups = m.groups()
            if i == 0:
                y, mo, da = int(groups[0]), int(groups[1]), int(groups[2])
            elif i in (1, 2):
                y, mo, da = int(groups[0]), int(groups[1]), int(groups[2])
                if i == 2:
                    y += 2000
            else:
                y, mo, da = None, int(groups[0]), int(groups[1])
            if not (1 <= mo <= 12 and 1 <= da <= 31):
                continue
            hits.append(DateHit(m.start(), m.end(), y, mo, da))
    # `~ 20.(일)`처럼 일만 있는 표기는 바로 앞 날짜의 연·월을 물려받는다
    for m in _DAY_ONLY.finditer(scan):
        da = int(m.group(1))
        if not 1 <= da <= 31:
            continue
        prev = [h for h in hits if h.end <= m.start()]
        if not prev:
            continue
        base = max(prev, key=lambda h: h.end)
        if base.day == da:
            continue
        hits.append(DateHit(m.start(1), m.end(1), base.year, base.month, da))

    # 위치가 겹치면 더 긴(연도 있는) 것을 남긴다
    hits.sort(key=lambda h: (h.start, -(h.end - h.start)))
    kept: list[DateHit] = []
    for h in hits:
        if kept and h.start < kept[-1].end:
            if (h.end - h.start) > (kept[-1].end - kept[-1].start):
                kept[-1] = h
            continue
        kept.append(h)
    return kept


_TIME_COLON = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?")
_TIME_MERIDIEM = re.compile(r"(오전|오후|밤|낮)\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?")
_TIME_HOUR = re.compile(r"(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?(?:\s*(?:까지|마감))?")


def _time_in(text: str) -> tuple[int, int, int] | None:
    """줄에서 시각을 읽는다. 24시·24:00은 (0,0,0) + 하루 넘김으로 표현한다."""
    m = _TIME_COLON.search(text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        s = int(m.group(3)) if m.group(3) else 0
        return h, mi, s
    m = _TIME_MERIDIEM.search(text)
    if m:
        mer, h, mi = m.group(1), int(m.group(2)), int(m.group(3) or 0)
        if mer in ("오후", "밤") and h < 12:
            h += 12
        if mer in ("오전", "낮") and h == 12:
            h = 0
        return h, mi, 0
    m = _TIME_HOUR.search(text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if h > 24:
            return None
        return h, mi, 0
    return None


# --------------------------------------------------------------------------
# 절 찾기 — 마크다운 제목이 없어도
# --------------------------------------------------------------------------

SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    # 순서가 중요하다: '시상식'은 일정이고, '시상내역'은 상금이다.
    "schedule": ("공모 일정", "모집 일정", "일정", "접수 기간", "모집기간", "모집 기간", "응모기간",
                 "응모 기간", "공모기간", "공모 기간", "신청기간", "신청 기간", "접수기간",
                 "시상식", "발표"),
    "eligibility": ("참가 자격", "참가자격", "응모 자격", "응모자격", "지원자격", "지원 자격",
                    "참가 대상", "참가대상", "응모 대상", "응모대상", "모집 대상", "모집대상",
                    "참가요건", "참가 요건"),
    "requirements": ("제출물", "제출 서류", "제출서류", "출품 규격", "작품 규격", "영상 양식",
                     "제출 규격", "출품물"),
    "prize": ("시상 내역", "시상내역", "시상", "상금", "시상금", "포상", "수상 혜택"),
}

_BULLET = re.compile(r"^[\s#>*\-•▶■◆▪○●·]+")
_NUMBERING = re.compile(r"^\s*(?:\d{1,2}\s*[.)]|[가-힣]\s*[.)]|\(\s*[가-힣0-9]{1,3}\s*\)|\d{1,2}\s+)")


def _strip_lead(line: str) -> str:
    s = _BULLET.sub("", line.strip())
    s = _NUMBERING.sub("", s).strip()
    return s


def _heading_of(line: str) -> tuple[str, str] | None:
    """제목처럼 생긴 줄이면 (절 이름, 제목 뒤에 붙은 값)을 돌려준다.

    실제 공고는 `05 시상내역`, `2. 공모 일정`, `(지원자격) 2027.1.1. 기준 만 19세 이상`처럼
    제목과 값이 한 줄에 붙어 오기도 한다. 반면 `시상식 : ’27. 02. 10.(수)`처럼 일정 값이
    붙은 줄은 제목이 아니다.
    """
    raw = line.strip()
    if not raw:
        return None
    core = _strip_lead(raw)
    if not core:
        return None
    for section, aliases in SECTION_ALIASES.items():
        for a in aliases:
            key = re.sub(r"[\s·ㆍ]", "", a)
            # 제목 줄의 앞부분에서 시작하는지 본다
            prefix = re.sub(r"[\s·ㆍ()\[\]]", "", core)
            if not prefix.startswith(key):
                continue
            # 별칭 바로 뒤 글자로 값/부제 여부를 가른다
            m = re.match(r"^[\s()\[\]·ㆍ]*" + r"\s*".join(map(re.escape, a)) + r"\s*[)\]】]?[\s:：.\-]*", core)
            tail = core[m.end():].strip() if m else ""
            if tail and len(tail) > 0 and section == "prize" and tail.startswith("식"):
                continue
            if tail and re.search(r"\d", tail) and len(tail) > 60:
                # 값이 너무 길면 제목이 아니라 본문 문장이다
                continue
            return section, tail
    # 별칭이 줄 안쪽에 있고 줄이 짧으면 제목으로 본다(예: `공모전 상세 일정`)
    compact_len = len(re.sub(r"\s", "", core))
    if (compact_len <= 20 and not re.search(r"\d", core) and ":" not in core and "：" not in core
            and not re.search(r"(다|요|습니다|함|음)\.?$", core)):
        for section, aliases in SECTION_ALIASES.items():
            for a in aliases:
                if re.sub(r"[\s·ㆍ]", "", a) in re.sub(r"[\s·ㆍ]", "", core):
                    return section, ""
    return None


def _is_heading(line: str) -> str | None:
    hit = _heading_of(line)
    return hit[0] if hit else None


def _is_any_heading(line: str) -> bool:
    """별칭이 없어도 번호·기호로 시작하는 짧은 줄은 새 절의 시작으로 본다."""
    raw = line.strip()
    if not raw:
        return False
    if _heading_of(raw):
        return True
    if not re.match(r"^\s*(?:\d{1,2}\s*[.)]|[가-힣]\s*[.)]|[▶■◆▪○●])", raw):
        return False
    core = _strip_lead(raw)
    if len(core) > 30 or ":" in core or "：" in core:
        return False
    if re.search(r"\d+\s*(원|만|명|점|팀|작품)", core):
        return False
    return True


def sections(notice: Notice) -> dict[str, list[str]]:
    """절 이름 → 그 절의 줄들. 마크다운 `##`도, 실제 공고의 번호 제목도 모두 인식한다."""
    out: dict[str, list[str]] = {}
    current = "개요"
    for line in notice.lines:
        hit = _heading_of(line)
        if hit:
            current, tail = hit
            out.setdefault(current, [])
            if tail:
                out[current].append(tail)
            continue
        if _is_any_heading(line):
            current = "기타"
            out.setdefault(current, [])
        out.setdefault(current, []).append(line)
    return out


DEADLINE_KEYS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("high", ("마감", "제출 마감", "접수 마감", "마감일")),
    ("mid", ("접수 기간", "접수기간", "모집 기간", "모집기간", "응모 기간", "응모기간",
             "신청 기간", "신청기간", "공모 기간", "공모기간", "제출 기간", "제출기간")),
    ("low", ("접수", "응모", "모집", "공모")),
)


def _anchor_date(notice: Notice) -> datetime | None:
    """기준일 — verified_at(없으면 None). 시간대는 떼어 비교한다."""
    v = (notice.meta.get("verified_at") or "").strip()
    if not v:
        return None
    try:
        return datetime.fromisoformat(v).replace(tzinfo=None)
    except ValueError:
        try:
            return datetime.strptime(v[:10], "%Y-%m-%d")
        except ValueError:
            return None


def _anchor_year(notice: Notice) -> int:
    d = _anchor_date(notice)
    return d.year if d else datetime.now().year


def _resolve_year(hit: DateHit, prev_year: int | None, anchor: int,
                  prev_dt: datetime | None = None,
                  anchor_dt: datetime | None = None) -> int:
    """연도가 없는 날짜의 해를 정한다 (v4).

    v3는 `(anchor-01-01 - candidate).days > 300`이라는 절대 참이 될 수 없는 조건을 써서
    (`anchor` 해의 1월 1일에서 같은 해의 어떤 날짜를 빼도 0~-364일) 12월 공고의 `1. 5.`를
    2026-01-05(이미 지난 날짜)로 읽었다. v4는 실제로 넘기는 두 경우를 처리한다.
      ① 같은 범위 안에서 앞 날짜보다 뒤로 돌아가면 해가 바뀐 것
         — `2026. 12. 20. ~ 1. 5.` → 2027-01-05
      ② 날짜가 하나뿐이고 기준일보다 180일 넘게 이르면 다음 해
         — 12월 공고의 `1. 5.` → 2027-01-05 (단, 12월 공고의 `9. 18.`처럼 가까운 지난 날짜는 그대로)
    """
    if hit.year is not None:
        return hit.year
    base = prev_year if prev_year else anchor
    try:
        candidate = datetime(base, hit.month, hit.day)
    except ValueError:
        return base
    if prev_dt is not None and candidate < prev_dt:
        return base + 1
    if prev_dt is None and prev_year is None and anchor_dt is not None:
        if (anchor_dt - candidate).days > 180:
            return base + 1
    return base


@dataclass
class Deadline:
    at: datetime | None
    line: str | None
    ambiguous: bool = False
    candidates: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.at is not None and not self.ambiguous


def deadline_candidates(notice: Notice) -> list[tuple[str, str, datetime]]:
    """(우선순위, 근거 줄, 마감 후보) 목록."""
    anchor = _anchor_year(notice)
    lines = notice.lines
    found: list[tuple[str, str, datetime]] = []
    for idx, line in enumerate(lines):
        if "출생" in line or "생년월일" in line:
            continue
        scope = line
        ev_line = line.strip()      # 화면·기록에 보여 줄 근거 줄(원문 한 줄)
        # 제목/키워드만 있는 줄이면 다음 두 줄까지 본다(`접수` → 다음 줄에 기간)
        if not _dates_in(scope):
            for nxt in lines[idx + 1: idx + 3]:
                if nxt.strip():
                    scope = line + " " + nxt
                    ev_line = nxt.strip()
                    break
        # 우선순위는 합친 범위 전체에서 다시 매긴다(값이 다음 줄에 있어도 기간 키워드를 잡도록)
        prio, keys = "", ()
        for p_key, k_list in DEADLINE_KEYS:
            if any(k in scope for k in k_list):
                prio, keys = p_key, k_list
                break
        if not prio:
            continue
        # 한 줄에 `모집기간 … ※ 합격자 발표 : …`처럼 값이 붙어 있으면 키워드가 있는 구간만 본다
        segments = re.split(r"※|합격자\s*발표|결과\s*발표|당선\s*발표|수상작\s*발표|심사\s*결과", scope)
        keyed = [sg for sg in segments if any(k in sg for k in keys)]
        scope_use = keyed[0] if keyed else segments[0]
        hits = _dates_in(scope_use)
        if not hits:
            continue
        if ("심사" in line or "발표" in line) and "마감" not in line:
            continue
        scope = scope_use
        prev_year = None
        prev_dt: datetime | None = None
        last: tuple[int, datetime] | None = None
        anchor_dt = _anchor_date(notice)
        for h in hits:
            year = _resolve_year(h, prev_year, anchor, prev_dt, anchor_dt)
            if h.year is not None:
                prev_year = h.year
            try:
                dt = datetime(year, h.month, h.day)
            except ValueError:
                continue
            prev_dt = dt
            last = (h.end, dt)
        if last is None:
            continue
        end_pos, dt = last
        tail = scope[end_pos:]
        # v4: 마감 시각은 **마지막 날짜 뒤**에 적힌 것만 쓴다.
        # v3는 꼬리에 시각이 없으면 줄 전체에서 시각을 찾아, `2026. 12. 7. 09:00 ~ 12. 18.`의
        # 시작 시각 09:00을 마감 시각으로 썼다(15시간 이르게). 날짜가 하나뿐일 때만 앞쪽 시각을 본다.
        coarse = _time_in(tail)
        if coarse is None and len(hits) == 1:
            coarse = _time_in(scope[:hits[0].start])
        hour, minute, second = coarse if coarse else (23, 59, 0)
        if hour == 24:
            dt = dt + timedelta(days=1)
            hour = 0
        try:
            dt = dt.replace(hour=hour, minute=minute, second=second, tzinfo=_kst())
        except ValueError:
            dt = dt.replace(hour=23, minute=59, tzinfo=_kst())
        found.append((prio, ev_line, dt))
    return found


def find_deadline(notice: Notice) -> tuple[datetime | None, str | None]:
    """(마감, 근거 줄) — v2 호환 인터페이스. 모호하면 (None, 근거)."""
    d = resolve_deadline(notice)
    return d.at, d.line


def resolve_deadline(notice: Notice) -> Deadline:
    cands = deadline_candidates(notice)
    if not cands:
        return Deadline(None, None)
    order = {"high": 0, "mid": 1, "low": 2}
    cands.sort(key=lambda c: order[c[0]])
    best_prio = cands[0][0]
    top = [c for c in cands if c[0] == best_prio]
    ends = {c[2] for c in top}
    if len(top) > 1 and len(ends) > 1:
        return Deadline(None, top[0][1], ambiguous=True,
                        candidates=tuple(f"{c[1]} → {c[2].strftime('%Y-%m-%d %H:%M')}" for c in top))
    chosen = max(top, key=lambda c: c[2])
    return Deadline(chosen[2], chosen[1])


OPEN_PHRASES = ("누구나", "제한이 없", "제한 없", "제한없", "누구든지",
                "만 14세 이상", "만 15세 이상", "만 16세 이상", "만 17세 이상",
                "만 18세 이상", "만 19세 이상", "국민 누구나", "일반인")
# `국민 … 참가 가능`처럼 '국민'과 '참가'가 한 줄에 있는 경우도 개방으로 본다
_OPEN_RE = re.compile(r"국민[^。\n]{0,20}(?:참가|응모|지원)")

STUDENT_PHRASES = ("대학생", "대학(원)생", "재학생", "휴학생", "재학 또는 휴학",
                   "재학·휴학", "대학 재학", "대학원생")

PRIZE_UNKNOWN = ("TBD", "tbd", "미정", "추후", "확정되는 대로", "별도 안내", "미공개")

_KRW = re.compile(r"(\d[\d,]*)\s*(억|만)?\s*원")
# 원화가 아닌 상금도 '확정된 보상'으로 본다(해외 공모전이 여기서 HOLD로 죽지 않도록)
_FOREIGN_AMOUNT = re.compile(r"(?:[$€£¥]\s?\d[\d,]*)|(?:\d[\d,]*\s?(?:USD|EUR|GBP|JPY|달러|엔|위안|유로))")


def _krw_values(line: str) -> list[int]:
    out = []
    for num, unit in _KRW.findall(line):
        try:
            value = int(num.replace(",", ""))
        except ValueError:
            continue
        if unit == "억":
            value *= 100_000_000
        elif unit == "만":
            value *= 10_000
        out.append(value)
    return out


def _prize_lines(notice: Notice) -> list[str]:
    sec = sections(notice)
    lines = [ln.strip() for ln in sec.get("prize", []) if ln.strip()]
    if lines:
        return lines
    # 절을 못 찾으면 '시상'·'상금'이 들어간 줄 주변을 쓴다
    out = []
    for ln in notice.lines:
        if any(k in ln for k in ("시상", "상금")):
            out.append(ln.strip())
    return out


def find_prize(notice: Notice) -> tuple[str | None, str | None, bool]:
    """(시상 요약, 근거 줄, 확정 여부). 확정 여부는 '금액이 하나라도 확정'일 때 True."""
    lines = _prize_lines(notice)
    if not lines:
        return None, None, False
    joined = " / ".join(lines)
    has_amount = any(_krw_values(ln) or _FOREIGN_AMOUNT.search(ln) for ln in lines)
    unknown_mark = any(mark in joined for mark in PRIZE_UNKNOWN)
    # 금액이 하나라도 확정돼 있으면 '확정'이다(특별상만 미정인 공고를 통째로 미정으로 보지 않는다).
    known = has_amount and not (unknown_mark and not has_amount)
    return joined, lines[0], known


# v4: `시상 내용 : 8팀, 400만 원`처럼 '몇 팀에게 합계 얼마'를 적은 줄은 개별 상금이 아니라 총액이다.
#     (`(1팀) 120만원`·`각 20만 원`처럼 괄호 안 인원이나 '각'이 붙은 줄은 개별 상금 그대로)
_SUMMARY_COUNT = re.compile(r"\d+\s*(?:팀|명|점)\s*[,·/]?\s*(?:내외|정도)?\s*[^()]{0,20}?[\d,]+\s*(?:억|만)?\s*원")


def _is_total_line(line: str) -> bool:
    if "각" in line or "총" in line or "합계" in line or "총액" in line:
        return True
    if re.search(r"[\(（]\s*\d+\s*(?:팀|명|점|개)", line):
        return False
    return bool(_SUMMARY_COUNT.search(line))


# v5: 표를 줄 단위로 펼친 공고는 `우수상 / 실사 영상 / 4점 / 300만원 / 1,200만원`처럼
#     **점당 시상금**과 **총액**이 나란히 온다. 앞值是 개별, 뒤 값이 앞값 × 인원이면 총액이다.
_COUNT_ONLY = re.compile(r"^\(?\s*(\d{1,2})\s*(?:점|팀|명|개|작품)\s*\)?$")
_AMOUNT_ONLY = re.compile(r"^[\d,]+\s*(?:억|만)?\s*원$")


def prize_amounts(notice: Notice) -> tuple[list[int], list[int]]:
    """(개별 시상 금액들, 총액 표기들) — '총 상금'은 개별 최고액과 섞지 않는다."""
    awards: list[int] = []
    totals: list[int] = []
    lines = _prize_lines(notice)
    after_sum = False
    pending_count: int | None = None
    expected_total: int | None = None
    for ln in lines:
        stripped = ln.strip()
        if stripped in ("계", "소계", "합계"):
            after_sum = True
            pending_count = expected_total = None
            continue
        values = _krw_values(ln)
        if not values:
            # 표의 글자 줄이 나오면 합계 구간이 끝난 것으로 본다
            if after_sum and not re.fullmatch(r"[\d,]+", stripped):
                after_sum = False
            mc = _COUNT_ONLY.match(stripped)
            if mc:
                pending_count = int(mc.group(1))
                expected_total = None
            elif _AMOUNT_ONLY.match(stripped):
                pass
            else:
                expected_total = None       # 다른 글자 줄이 오면 총액 짝짓기 종료
            continue
        if after_sum or _is_total_line(ln):
            totals.extend(values)
            expected_total = None
        elif (_AMOUNT_ONLY.match(stripped) and expected_total is not None
              and len(values) == 1 and values[0] == expected_total):
            # 점당 금액 바로 뒤의 같은 배수 값 = 그 줄의 시상금 총액
            totals.extend(values)
            expected_total = None
        elif _AMOUNT_ONLY.match(stripped) and pending_count is not None and len(values) == 1:
            awards.extend(values)
            expected_total = values[0] * pending_count if pending_count > 0 else None
            pending_count = None
        else:
            awards.extend(values)
            expected_total = None
    return awards, totals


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
    sec = sections(notice)
    out = [ln.strip()[2:].strip() for ln in sec.get("requirements", []) if ln.strip().startswith("-")]
    if out:
        return out
    return [ln.strip() for ln in sec.get("requirements", []) if ln.strip()][:10]


_ELIG_KEYWORDS = ("참가 자격", "참가자격", "참여 대상", "참여대상", "지원 자격", "지원자격",
                  "참가 대상", "참가대상", "응모 대상", "응모대상", "응모 자격", "응모자격")

# v5: `■ 대상: 일반인 & 재학생(개인·팀 모두 가능)`처럼 자격 라벨이 '대상:'인 한 줄(블라인드2 hs-263).
#     '대상'은 상 이름(`대상(1팀) 50만원`)에도 쓰이므로 **콜론이 있고 사람을 가리키는 말이 있을 때만** 자격으로 본다.
_ELIG_TARGET = re.compile(r"^(?:[■□●○▪•▶·\-–*>]+\s*)?대상\s*[:：]\s*(.+)$")
_AUDIENCE_HINT = re.compile(r"일반인|국민|누구나|누구든|대학|대학원|재학|휴학|청년|개인|팀|만\s*\d+\s*세|제한|성인|직장인|시민|거주|소속|지원자")


def eligibility_lines(notice: Notice) -> list[str]:
    sec = sections(notice)
    lines = [ln.strip() for ln in sec.get("eligibility", []) if ln.strip()]
    if lines:
        return lines
    # v4: 절 제목이 없어도 `참여대상: 전 국민 누구나`처럼 한 줄에 붙은 자격 줄을 찾는다.
    #     (블라인드 코퍼스 ycu-386에서 이 한 줄을 못 찾아 'unknown' → HOLD로 죽었다)
    out: list[str] = []
    for i, ln in enumerate(notice.lines):
        s = ln.strip()
        if not s:
            continue
        mt = _ELIG_TARGET.match(s)
        if mt and _AUDIENCE_HINT.search(mt.group(1)):
            out.append(mt.group(1).strip())
            continue
        for kw in _ELIG_KEYWORDS:
            if kw in s:
                tail = s.split(kw, 1)[1]
                tail = re.sub(r"^[\s:：\-–·()\[\]\W_]+", "", tail).strip()
                if tail and not re.fullmatch(r"[()\[\]·ㆍ\s]*", tail):
                    out.append(tail)
                elif i + 1 < len(notice.lines) and notice.lines[i + 1].strip():
                    out.append(notice.lines[i + 1].strip())
                break
    return out


def eligibility_class(notice: Notice) -> tuple[str, str | None]:
    """'open' | 'students_only' | 'unknown' 과 그 근거 줄."""
    lines = eligibility_lines(notice)
    if not lines:
        return "unknown", None
    open_line = next((ln for ln in lines if any(p in ln for p in OPEN_PHRASES) or _OPEN_RE.search(ln)), None)
    student_line = next((ln for ln in lines if any(p in ln for p in STUDENT_PHRASES)), None)
    if open_line and not (student_line and not any(p in open_line for p in ("누구나", "제한 없", "제한이 없"))):
        return "open", open_line
    if open_line:
        return "open", open_line
    if student_line:
        return "students_only", student_line
    return "unknown", lines[0]


def has_open_eligibility(notice: Notice) -> tuple[bool, str | None]:
    cls, line = eligibility_class(notice)
    return cls == "open", line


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
        if ("접수" in line or "공모" in line) and _dates_in(line):
            return line.strip()
    return None


def facts(notice: Notice) -> dict[str, Any]:
    d = resolve_deadline(notice)
    prize, prize_line, prize_known = find_prize(notice)
    elig_class, elig_line = eligibility_class(notice)
    return {
        "title": notice.title,
        "deadline": d.at.isoformat() if d.at else None,
        "deadline_line": d.line,
        "deadline_ambiguous": d.ambiguous,
        "prize": prize,
        "prize_line": prize_line,
        "prize_known": prize_known,
        "eligibility_class": elig_class,
        "eligibility_open": elig_class == "open",
        "eligibility_line": elig_line,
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


def _kst():
    from .config import KST

    return KST
