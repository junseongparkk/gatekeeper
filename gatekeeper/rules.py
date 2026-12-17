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
from .notices import Notice, find_deadline, find_prize, has_open_eligibility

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


def quote_in(notice: Notice, quote: str | None) -> bool:
    """인용이 원문에 실제로 있는 문장인지 확인한다."""
    if not quote:
        return False
    body = norm(notice.body)
    q = norm(quote)
    if q in body:
        return True
    # '- ' 같은 목록 기호만 다른 경우까지 인정한다.
    q2 = norm(re.sub(r"^[-*>]\s*", "", q))
    return bool(q2) and q2 in body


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


KRW_RE = re.compile(r"([\d,]+)\s*(억|만)?\s*원")


def max_prize_krw(notice: Notice) -> int | None:
    """상금 줄에서 가장 큰 원화 금액. 원화 표기가 없으면 None(판단 보류)."""
    prize, _, _ = find_prize(notice)
    if not prize:
        return None
    best = None
    for num, unit in KRW_RE.findall(prize):
        value = int(num.replace(",", ""))
        if unit == "억":
            value *= 100_000_000
        elif unit == "만":
            value *= 10_000
        best = value if best is None else max(best, value)
    return best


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
    deadline, deadline_line = find_deadline(notice)
    if deadline is None:
        reasons.append(Reason("deadline", "제출 마감 시각", "MISSING", HOLD, None,
                              "마감을 원문에서 확인하지 못했다"))
    else:
        facts["deadline"] = deadline.isoformat()
        facts["deadline_line"] = deadline_line

    open_ok, eligibility_line = has_open_eligibility(notice)
    if not (open_ok or matched_eligibility_rule):
        reasons.append(Reason("eligibility", "참가 자격", "MISSING", HOLD, eligibility_line,
                              "자격 문구를 찾지 못해 졸업자 참가 가능 여부를 단정하지 않는다"))

    prize, prize_line, prize_known = find_prize(notice)
    if not prize or not prize_known:
        reasons.append(Reason("prize", "상금·보상", "MISSING", HOLD, prize_line,
                              "상금이 미정이라 기대값 판단이 서지 않는다"))
    else:
        facts["prize"] = prize

    if notice.meta.get("aggregator_only") or not notice.meta.get("verified_at"):
        reasons.append(Reason("official_source", "주최 공식 원문", "MISSING", HOLD,
                              notice.quote("출처") or f"source_url={notice.meta.get('source_url')}",
                              "공식 원문이 확인되지 않은 공고는 제작하지 않는다"))

    # 3) 상금 기준
    min_prize = int(profile.get("preferences", {}).get("min_prize_krw", 0) or 0)
    value = max_prize_krw(notice)
    if value is not None and min_prize and value < min_prize:
        reasons.append(Reason("min_prize", "최소 상금 기준", "HIT", HOLD, prize_line,
                              f"최대 상금 {value:,}원이 기준 {min_prize:,}원에 못 미친다"))

    # 4) 남은 시간과 슬롯
    if deadline is not None and now is not None:
        hours_left = (deadline - now).total_seconds() / 3600
        facts["hours_left"] = round(hours_left, 2)
        cap = rules.get("capacity", {})
        if hours_left < cap.get("min_hours_left", 48):
            reasons.append(Reason("deadline_too_close", "마감 임박", "HIT",
                                  cap.get("on_too_close", HOLD),
                                  deadline_line,
                                  f"남은 시간이 {hours_left:.1f}시간뿐이라 제작 가능성을 확인해야 한다"))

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
