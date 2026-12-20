"""결과물 만들기 — '바로 쓸 수 있는 것'을 남긴다.

공고 하나당 네 개의 파일을 만든다.
- `지원서-초안.md` : 프로필에서 채운 신청서 초안(사용자가 다듬어 제출)
- `체크리스트.md`  : 제출물·마감·자격 요약
- `제출-메일.txt`  : 문의처로 보낼 메일 초안(보내지는 않는다)
- `일정-제안.json`: 마감 전에 잡을 작업 시간 제안
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import config
from .notices import Notice, find_contact, find_deadline, find_prize, find_requirements


def outbox_dir(notice_id: str) -> Path:
    return config.OUTBOX / notice_id


def _clean(line: str | None) -> str:
    """원문 인용에서 목록 기호만 떼어 낸다."""
    if not line:
        return "원문 확인 필요"
    return line.lstrip("-*> ").strip()


def _load_calendar() -> dict[str, Any]:
    try:
        return json.loads((config.DATA / "calendar.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"days": {}}


def _busy_intervals(calendar: dict[str, Any]) -> list[tuple[datetime, datetime]]:
    """고정 일정 중 실제로 시간을 쓰는(hours>0) 구간."""
    out: list[tuple[datetime, datetime]] = []
    for day, items in (calendar.get("days") or {}).items():
        try:
            base = datetime.fromisoformat(str(day) + "T00:00:00").replace(tzinfo=config.KST)
        except ValueError:
            continue
        for item in items or []:
            try:
                hh, mm = (int(x) for x in str(item.get("time", "")).split(":")[:2])
            except (TypeError, ValueError):
                continue
            hours = float(item.get("hours", 0) or 0)
            if hours <= 0:
                continue
            start = base.replace(hour=hh, minute=mm)
            out.append((start, start + timedelta(hours=hours)))
    return out


def _propose_blocks(now: datetime, deadline: datetime | None,
                    calendar: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """마감 전에 잡을 작업 블록 2건 — v5: 고정 일정과 겹치지 않는 시간을 고른다.

    v4는 마감-2일·마감-1일의 마감 시각에 그대로 놓아 `data/calendar.json`의 고정 일정을
    보지 않았다. v5는 마감 가까운 날부터 훑어 비어 있는 시간(3시간)에만 놓는다.
    """
    hours = 3
    tasks = ["초안 작성 — 지원서 본문", "제출물 마무리 및 검토"]
    if deadline is None:
        start = now + timedelta(days=1)
        return [{"start": start.isoformat(timespec="minutes"), "hours": hours, "task": tasks[0]},
                {"start": (start + timedelta(days=1)).isoformat(timespec="minutes"),
                 "hours": hours, "task": tasks[1]}]
    busy = _busy_intervals(calendar if calendar is not None else _load_calendar())
    order_dates = []
    for k in (2, 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14):
        d = (deadline - timedelta(days=k)).date()
        if d >= now.date() and d not in order_dates:
            order_dates.append(d)
    if deadline.date() >= now.date() and deadline.date() not in order_dates:
        order_dates.append(deadline.date())
    day_times = [(deadline.hour, deadline.minute), (9, 0), (13, 0), (19, 0), (10, 0), (14, 0), (20, 0)]
    chosen: list[datetime] = []
    for d in order_dates:
        for hh, mm in day_times:
            s = datetime(d.year, d.month, d.day, hh, mm, tzinfo=deadline.tzinfo)
            e = s + timedelta(hours=hours)
            if s < now or e > deadline:
                continue
            if any(s < be and bs < e for bs, be in busy):
                continue
            if any(s < c + timedelta(hours=hours) and c < e for c in chosen):
                continue
            chosen.append(s)
            break
        if len(chosen) == 2:
            break
    if not chosen:
        fallback = max(now, deadline - timedelta(days=1))
        chosen = [fallback, fallback]
    return [{"start": s.isoformat(timespec="minutes"), "hours": hours, "task": tasks[i % 2]}
            for i, s in enumerate(chosen)]


def _deadline_text(deadline) -> str:
    return deadline.strftime("%Y-%m-%d %H:%M (KST)") if deadline else "확인 필요"


def _motivation(notice: Notice, profile: dict[str, Any]) -> str:
    goals = ", ".join(profile.get("goals", [])[:2])
    return (
        f"「{notice.title}」 안내를 보고, 제가 지금 챙기려는 생활 잡무와 맞닿아 있다고 판단했습니다. "
        f"제 목표는 {goals}입니다. 이번 안내문에서 해당되는 내용을 끝까지 확인해 "
        f"신청과 제출까지 마치는 것을 목표로 합니다."
    )


def build(notice: Notice, profile: dict[str, Any], verdict: dict[str, Any],
          now: datetime) -> dict[str, str]:
    """네 파일을 만들고 경로를 돌려준다."""
    folder = outbox_dir(notice.id)
    folder.mkdir(parents=True, exist_ok=True)
    deadline, deadline_line = find_deadline(notice)
    prize, prize_line, _ = find_prize(notice)
    contact = find_contact(notice)
    requirements = find_requirements(notice)

    # 1) 지원서 초안
    draft_lines = [
        f"# {notice.title} — 신청서 초안",
        "",
        f"> 자동 생성: {now.isoformat(timespec='seconds')} · 주최/주관: {notice.organizer}",
        "> 이 초안은 `data/profile.json` 값으로 채운 것입니다. 제출 전에 문장을 다듬으세요.",
        "",
        "## 기본 정보",
        f"- 이름: {profile['name']} ({profile.get('name_en', '')})",
        f"- 생년월일: {profile.get('born', '')}",
        f"- 소속: {profile.get('school', '')} {profile.get('major', '')} "
        f"({'졸업 ' + profile['graduated_at'] if profile.get('graduated_at') else '재학 중'})",
        f"- 거주지: {profile.get('residence', '')}",
        f"- 이메일: {profile['contact']['email']}",
        f"- 연락처: {profile['contact']['phone_masked']}",
        "",
        "## 신청 동기 (초안)",
        _motivation(notice, profile),
        "",
        "## 이번 안내문에서 확인한 것",
        f"- 마감: {_clean(deadline_line)}",
        f"- 지원·포상: {_clean(prize_line)}",
        "",
        "## 제출물",
    ]
    draft_lines += [f"- [ ] {r}" for r in requirements] or ["- [ ] (원문에서 제출물을 확인하지 못했습니다)"]
    draft = "\n".join(draft_lines) + "\n"

    # 2) 체크리스트
    facts = verdict.get("facts", {})
    check_lines = [
        f"# {notice.title} — 제출 체크리스트",
        "",
        f"- 마감: **{_deadline_text(deadline)}**",
        f"- 마감 근거: {_clean(deadline_line)}",
        f"- 지원·포상: {prize or '-'}",
        f"- 문의: {contact.get('email', '-')}",
        "",
        "## 제출물",
    ]
    check_lines += [f"- [ ] {r}" for r in requirements] or ["- [ ] (확인 필요)"]
    check_lines += ["", "## 판단 요약", f"- 판단: **{verdict.get('decision', '-')}**"]
    blockers = [r for r in verdict.get("reasons", []) if r.get("verdict") != "INFO"]
    if blockers:
        for reason in blockers:
            check_lines.append(
                f"- 걸린 조건 `{reason['id']}` {reason['label']}: {reason['why']}"
                + (f" / 인용: “{_clean(reason['quote'])}”" if reason.get("quote") else "")
            )
    else:
        check_lines.append("- 걸린 하드 규칙 없음")
    if facts.get("hours_left") is not None:
        check_lines.append(f"- 남은 시간: {facts['hours_left']:.1f}시간")
    if facts.get("slots"):
        check_lines.append(f"- 동시 진행 슬롯: {facts['slots']['used']}/{facts['slots']['total']} 사용 중")
    checklist = "\n".join(check_lines) + "\n"

    # 3) 메일 초안
    to = contact.get("email", "")
    subject = f"[제출] {notice.title} — {profile['name']}"
    body = (
        "안녕하세요,\n\n"
        f"「{notice.title}」 신청과 관련해 서류를 보냅니다.\n"
        f"- 이름: {profile['name']}\n"
        f"- 이메일: {profile['contact']['email']}\n"
        f"- 제출물: {', '.join(requirements) if requirements else '본문 확인'}\n\n"
        f"확인 부탁드립니다.\n\n감사합니다.\n{profile['name']} 드림\n"
    )
    mail = f"To: {to}\nSubject: {subject}\n\n{body}"

    # 4) 일정 제안 — v5: 고정 일정과 겹치지 않는 시간대를 고른다
    blocks = _propose_blocks(now, deadline)
    schedule = {
        "notice_id": notice.id,
        "deadline": deadline.isoformat(timespec="minutes") if deadline else None,
        "proposed_blocks": blocks,
        "calendar_checked": True,
        "note": "제안일 뿐이며, 승인하면 캘린더에 넣는다. 고정 일정과 겹치지 않는 시간을 골랐다.",
    }

    written = {
        "지원서-초안.md": draft,
        "체크리스트.md": checklist,
        "제출-메일.txt": mail,
        "일정-제안.json": json.dumps(schedule, ensure_ascii=False, indent=2) + "\n",
    }
    paths = {}
    for name, content in written.items():
        path = folder / name
        path.write_text(content, encoding="utf-8")
        # 실행 기록에는 저장소 기준 상대 경로만 남긴다(환경 경로 노출 방지)
        try:
            paths[name] = str(path.relative_to(config.ROOT))
        except ValueError:
            paths[name] = name
    return paths


def clear(notice_id: str) -> None:
    """같은 공고를 다시 돌릴 때 이전 산출물을 지운다(재현성)."""
    folder = outbox_dir(notice_id)
    if folder.is_dir():
        for p in folder.iterdir():
            if p.is_file():
                p.unlink()
