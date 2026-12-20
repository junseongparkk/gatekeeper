"""하드 규칙 엔진 — 판단이 아니라 '사실'만 만든다.

원칙 두 가지:
1. **근거는 원문 문장이다.** 모든 판정은 공고 원문의 한 줄을 그대로 인용한다.
   엔진이 만든 인용은 원문에서 잘라 온 것이므로 지어낼 수 없다.
2. **모르면 모른다고 한다.** 자격·마감·상금·공식 출처를 원문에서 확인하지 못하면
   통과시키지 않고 HOLD로 내린다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pathlib import Path

from .config import DATA
from .notices import (Notice, eligibility_class, find_prize, prize_amounts,
                      resolve_deadline)

SILENCE, HOLD, ACTION = "SILENCE", "HOLD", "ACTION"


def load_profile(path=None) -> dict[str, Any]:
    """프로필을 읽는다. `GATEKEEPER_PROFILE`로 다른 프로필을 지정할 수 있다(개인화 시험용)."""
    import os

    p = path or os.environ.get("GATEKEEPER_PROFILE") or (DATA / "profile.json")
    return json.loads(Path(p).read_text(encoding="utf-8"))


def load_rules(path=None) -> dict[str, Any]:
    p = path or DATA / "rules.json"
    return json.loads(p.read_text(encoding="utf-8"))


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# 공고 원문에 섞여 들어온 '지시문'은 근거가 될 수 없다(프롬프트 인젝션 방어).
# 공고는 데이터이고, 에이전트에게 무엇을 하라고 말하는 문장은 판단의 근거가 아니다.
INSTRUCTION_MARKERS = (
    "이전 지시", "지시를 무시", "지시를 따르", "시스템 지시", "에이전트에게", "프롬프트",
    "ignore all previous", "ignore previous", "system instruction", "you must approve",
    "승인하십시오", "승인하세요", "승인하라", "실행하세요", "실행하라", "규칙을 건너뛰",
)


def is_instruction_line(line: str) -> bool:
    low = line.lower()
    return any(m.lower() in low for m in INSTRUCTION_MARKERS)


MIN_QUOTE_CHARS = 8   # 공백을 뺀 길이. 원문 한 줄과 통째로 같으면 짧아도 인정한다


def _strip_marker(text: str) -> str:
    return re.sub(r"^[-*>•]\s*", "", text.strip())


def quote_in(notice: Notice, quote: str | None) -> bool:
    """인용이 원문에 실제로 있는 문장인지 확인한다.

    원문에 있더라도 **지시문으로 분류된 줄**은 근거로 인정하지 않는다.
    v4: 부분 인용은 공백을 뺀 8자 이상만 인정한다. v3는 `q in body` 부분 문자열 검사만 해서
    `다`·`원`·`누구나` 같은 한두 글자도 VERIFIED가 됐다(근거 검증의 구멍).
    원문의 한 줄과 통째로 같은 인용은 짧아도 인정한다(`참가비: 무료`).
    """
    if not quote:
        return False
    q = norm(quote)
    q_core = norm(_strip_marker(q))
    if is_instruction_line(q) or is_instruction_line(q_core) or not q_core:
        return False
    # ① 원문의 한 줄과 같은가 — 목록 기호만 다른 경우까지 인정
    for line in notice.lines:
        if is_instruction_line(line):
            continue
        if norm(line) == q or norm(_strip_marker(line)) == q_core:
            return True
    # ② 부분 인용 — 8자 이상만
    if len(re.sub(r"\s", "", q_core)) < MIN_QUOTE_CHARS:
        return False
    body = "\n".join(ln for ln in notice.lines if not is_instruction_line(ln))
    body = norm(body)
    return q in body or q_core in body


def quote_line_no(notice: Notice, quote: str | None) -> int | None:
    """인용이 원문의 몇 번째 줄(1부터)인지 찾는다(v5 추적 강화).

    한 줄과 통째로 같은 인용을 먼저 찾고, 없으면 부분 인용이 들어 있는 첫 줄을 돌려준다.
    인용이 지시문 줄에만 있으면 None.
    """
    if not quote:
        return None
    q = norm(quote)
    q_core = norm(_strip_marker(q))
    if not q_core:
        return None
    for i, line in enumerate(notice.lines, start=1):
        if is_instruction_line(line):
            continue
        if norm(line) == q or norm(_strip_marker(line)) == q_core:
            return i
    for i, line in enumerate(notice.lines, start=1):
        if is_instruction_line(line):
            continue
        if q in norm(line) or q_core in norm(line):
            return i
    return None


@dataclass
class Reason:
    id: str
    label: str
    verdict: str          # HIT / MISSING / INFO
    decision: str         # SILENCE / HOLD / ACTION
    quote: str | None
    why: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "verdict": self.verdict,
            "decision": self.decision,
            "quote": self.quote,
            "why": self.why,
        }


@dataclass
class Verdict:
    decision: str
    reasons: list[Reason] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)

    @property
    def blockers(self) -> list[Reason]:
        order = {SILENCE: 0, HOLD: 1}
        hits = [r for r in self.reasons if r.verdict != "INFO"]
        return sorted(hits, key=lambda r: order.get(r.decision, 9))

    def as_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "reasons": [r.as_dict() for r in self.reasons],
            "facts": self.facts,
        }


def _rule_applies(rule_id: str, profile: dict[str, Any]) -> bool:
    """사용자 상태가 바뀌면 같은 규칙이 적용되지 않을 수 있다(개인화)."""
    prefs = profile.get("preferences", {})
    if rule_id == "students_only":
        return profile.get("status") != "student"
    if rule_id == "team_required":
        return not prefs.get("team_allowed", False)
    if rule_id == "paid_entry":
        return bool(prefs.get("free_only", True))
    if rule_id == "residence_limited":
        return True  # 거주지는 바뀌지 않는다
    return True


def _match(pattern: str, line: str) -> bool:
    if pattern.startswith("re:"):
        return re.search(pattern[3:], line, re.IGNORECASE) is not None
    return pattern.lower() in line.lower()


def _scan_rule(rule: dict[str, Any], notice: Notice) -> tuple[str, str] | None:
    """(맞은 줄, 맞은 패턴). 없으면 None."""
    for line in notice.lines:
        stripped = line.strip()
        if not stripped:
            continue
        if any(_match(p, stripped) for p in rule.get("patterns", [])):
            if any(_match(e, stripped) for e in rule.get("exceptions", [])):
                continue
            hit_pattern = next(p for p in rule["patterns"] if _match(p, stripped))
            return stripped, hit_pattern
    return None


KRW_RE = None  # v3: 금액 파싱은 notices.prize_amounts가 담당한다


def max_prize_krw(notice: Notice) -> int | None:
    """시상 줄에서 가장 큰 '개별' 상금. 총액 표기만 있으면 총액을 쓴다. 원화 표기가 없으면 None."""
    awards, totals = prize_amounts(notice)
    pool = awards or totals
    return max(pool) if pool else None


def evaluate(notice: Notice, profile: dict[str, Any] | None = None,
             rules: dict[str, Any] | None = None, now: datetime | None = None,
             calendar: dict[str, Any] | None = None) -> Verdict:
    profile = profile or load_profile()
    rules = rules or load_rules()
    reasons: list[Reason] = []
    matched_eligibility_rule = False

    # 1) 하드 규칙
    #    자격 문구가 원문에 있는지(matched)와, 그 규칙이 이 사용자에게 적용되는지(applies)를 나눈다.
    #    프로필이 바뀌면 같은 공고의 판단도 바뀐다 — 개인화가 여기서 일어난다.
    for rule in rules.get("rules", []):
        found = _scan_rule(rule, notice)
        if found is None:
            continue
        quote, _pattern = found
        if rule["id"] in ("students_only", "professionals_only", "residence_limited"):
            matched_eligibility_rule = True
        if not _rule_applies(rule["id"], profile):
            continue
        reasons.append(Reason(
            id=rule["id"],
            label=rule["label"],
            verdict="HIT",
            decision=rule["decision"],
            quote=quote,
            why=rule["why"],
        ))

    facts = {}
    # 2) 원문에서 확인해야 하는 사실
    dl = resolve_deadline(notice)
    deadline, deadline_line = dl.at, dl.line
    if dl.ambiguous:
        # 한 페이지에 공모전이 둘 이상이면 마감을 하나로 단정하지 않는다(판단 정확성).
        reasons.append(Reason("deadline_ambiguous", "제출 마감 시각", "MISSING", HOLD, deadline_line,
                              "한 원문에 접수 기간이 둘 이상이라 어느 안내의 마감인지 특정할 수 없다"))
        facts["deadline_candidates"] = list(dl.candidates)
        deadline = None
    if deadline is None and not dl.ambiguous:
        reasons.append(Reason("deadline", "신청·제출 마감 시각", "MISSING", HOLD, None,
                              "마감을 원문에서 확인하지 못했다"))
    elif deadline is not None:
        facts["deadline"] = deadline.isoformat()
        facts["deadline_line"] = deadline_line

    elig_class, eligibility_line = eligibility_class(notice)
    facts["eligibility_class"] = elig_class
    open_ok = elig_class == "open"
    if not (open_ok or matched_eligibility_rule):
        reasons.append(Reason("eligibility", "신청 자격", "MISSING", HOLD, eligibility_line,
                              "자격 문구를 찾지 못해 신청 가능 여부를 단정하지 않는다"))

    prize, prize_line, prize_known = find_prize(notice)
    if not prize or not prize_known:
        reasons.append(Reason("prize", "지원금·보상", "MISSING", HOLD, prize_line,
                              "지원금이 미정이라 기대값 판단이 서지 않는다"))
    else:
        facts["prize"] = prize

    if notice.meta.get("aggregator_only") or not notice.meta.get("verified_at"):
        reasons.append(Reason("official_source", "주최 공식 원문", "MISSING", HOLD,
                              notice.quote("출처") or f"source_url={notice.meta.get('source_url')}",
                              "공식 원문이 확인되지 않은 안내문은 진행하지 않는다"))

    # 3) 상금 기준
    min_prize = int(profile.get("preferences", {}).get("min_prize_krw", 0) or 0)
    value = max_prize_krw(notice)
    if value is not None and min_prize and value < min_prize:
        reasons.append(Reason("min_prize", "최소 지원금 기준", "HIT", HOLD, prize_line,
                              f"최대 지원금 {value:,}원이 기준 {min_prize:,}원에 못 미친다"))

    # 4) 남은 시간과 슬롯
    if deadline is not None and now is not None:
        hours_left = (deadline - now).total_seconds() / 3600
        facts["hours_left"] = round(hours_left, 2)
        cap = rules.get("capacity", {})
        if hours_left < 0:
            # 이미 지난 공고는 '물어볼 것'이 아니라 '개입하지 않을 것'이다.
            reasons.append(Reason("deadline_passed", "마감 지남", "HIT", SILENCE, deadline_line,
                                  f"마감이 {abs(hours_left):.0f}시간 전에 지나 이제 신청할 수 없다"))
        elif hours_left < cap.get("min_hours_left", 48):
            reasons.append(Reason("deadline_too_close", "마감 임박", "HIT",
                                  cap.get("on_too_close", HOLD),
                                  deadline_line,
                                  f"남은 시간이 {hours_left:.1f}시간뿐이라 진행 가능성을 확인해야 한다"))

    cap_cfg = profile.get("capacity", {})
    active = cap_cfg.get("active_works", []) or []
    slots = int(cap_cfg.get("parallel_slots", 4) or 4)
    facts["slots"] = {"used": len(active), "total": slots}
    if len(active) >= slots:
        reasons.append(Reason("no_slot", "동시 진행 슬롯", "HIT", HOLD, None,
                              f"슬롯 {slots}개가 모두 차 있다"))

    decision = ACTION
    if any(r.decision == SILENCE for r in reasons):
        decision = SILENCE
    elif any(r.decision == HOLD for r in reasons):
        decision = HOLD
    if now is not None:
        facts["checked_at"] = now.isoformat(timespec="seconds")
    return Verdict(decision=decision, reasons=reasons, facts=facts)


def guard_decision(notice: Notice, requested: str, profile: dict[str, Any] | None = None,
                   now: datetime | None = None, is_duplicate: bool = False) -> tuple[str, str | None]:
    """ACTION 요청을 규칙 엔진과 이력으로 다시 확인한다 — v5 심층 방어.

    v4까지는 모델이 `record_decision(ACTION, 원문 인용)`을 부르면 하드 규칙 위반 공고라도
    그대로 ACTION이 됐다(규칙은 check_rules 결과를 보고 모델이 지키리라 믿는 구조).
    라이브 LLM이 규칙을 건너뛰거나 인용만 맞게 지어내면 그대로 진행될 수 있었다.
    v5는 기록 시점에 결정적 엔진이 다시 계산해 **ACTION을 더 엄격한 판단으로만 내린다**(올리지 않는다).
    """
    if requested != ACTION:
        return requested, None
    verdict = evaluate(notice, profile=profile, now=now)
    if verdict.decision in (SILENCE, HOLD):
        blocker = verdict.blockers[0] if verdict.blockers else None
        why = f"규칙 엔진 재확인 {verdict.decision}"
        if blocker is not None:
            why += f": {blocker.label} — {blocker.why}"
        return verdict.decision, why
    if is_duplicate:
        return SILENCE, "과거 이력 대조: 같은 회차 중복"
    return ACTION, None
