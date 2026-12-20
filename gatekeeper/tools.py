"""에이전트가 쓸 수 있는 도구.

읽기 도구는 파일에서 사실만 꺼내 온다. 쓰기 도구는 워크스페이스 안(outbox)에만 쓰고,
`commit_action`만이 '바깥으로 나가는 행동'이며 LangGraph의 승인 인터럽트 뒤에서만 실행된다.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from langchain_core.tools import tool

from . import history, notices, package, rules, trace
from .config import DATA, KST, now as now_dt


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


def _record(tool_name: str, args: dict[str, Any], result: str) -> str:
    return trace.current().log(tool_name, args, result, now_dt().isoformat(timespec="seconds"))


def _profile() -> dict[str, Any]:
    return rules.load_profile()


def _load(notice_id: str, version: str = ""):
    """이벤트가 가리킨 판을 읽는다. 판이 지정되지 않았으면 최신 판."""
    return notices.load(notice_id, version or trace.current().notice_version or None)


@tool
def list_notices() -> str:
    """감시 폴더의 안내문 목록(폴더마다 최신 판)을 돌려준다."""
    rows = [n.as_dict() for n in notices.list_notices()]
    return _record("list_notices", {}, _dumps(rows))


@tool
def read_notice(notice_id: str, version: str = "") -> str:
    """안내문 원문을 통째로 읽는다. 판단에 쓰는 문장은 여기서 그대로 인용해야 한다."""
    n = _load(notice_id, version)
    payload = {
        "notice": n.as_dict(),
        "versions": notices.versions(notice_id),
        "body": n.body,
    }
    return _record("read_notice", {"notice_id": notice_id, "version": version}, _dumps(payload))


@tool
def diff_notice(notice_id: str) -> str:
    """같은 안내문의 직전 판과 최신 판을 비교해 바뀐 사실만 돌려준다."""
    vs = notices.versions(notice_id)
    if len(vs) < 2:
        return _record("diff_notice", {"notice_id": notice_id},
                       _dumps({"notice_id": notice_id, "changes": [], "note": "이전 판이 없습니다"}))
    old = notices.load(notice_id, vs[-2])
    new = notices.load(notice_id, vs[-1])
    changes = notices.diff(old, new)
    payload = {
        "notice_id": notice_id,
        "from": old.version,
        "to": new.version,
        "changes": [c.as_dict() for c in changes],
        "material": any(c.material for c in changes),
    }
    return _record("diff_notice", {"notice_id": notice_id}, _dumps(payload))


@tool
def check_rules(notice_id: str) -> str:
    """사용자의 하드 규칙과 필수 사실을 원문에 대조한다. 판정마다 근거 문장이 붙는다."""
    n = _load(notice_id)
    verdict = rules.evaluate(n, profile=_profile(), now=now_dt())
    return _record("check_rules", {"notice_id": notice_id}, _dumps(verdict.as_dict()))


@tool
def check_history(notice_id: str) -> str:
    """과거 신청·진행 이력과 대조해 같은 안내인지 본다."""
    n = _load(notice_id)
    dup = history.find(n)
    payload = {
        "notice_id": notice_id,
        "closest": dup.as_dict() if dup else None,
        "is_duplicate": bool(dup and dup.is_duplicate),
    }
    return _record("check_history", {"notice_id": notice_id}, _dumps(payload))


@tool
def check_capacity(notice_id: str) -> str:
    """마감까지 남은 시간과 그 사이 고정 일정, 동시 진행 슬롯을 확인한다."""
    n = _load(notice_id)
    deadline, deadline_line = notices.find_deadline(n)
    cal = json.loads((DATA / "calendar.json").read_text(encoding="utf-8"))
    current = now_dt()
    window = []
    if deadline:
        for day, items in sorted(cal.get("days", {}).items()):
            d = datetime.fromisoformat(day + "T00:00:00").replace(tzinfo=KST)
            if current.date() <= d.date() <= deadline.date():
                window.extend({"date": day, **item} for item in items)
    profile = _profile()
    cap = profile.get("capacity", {})
    payload = {
        "notice_id": notice_id,
        "now": current.isoformat(timespec="seconds"),
        "deadline": deadline.isoformat(timespec="minutes") if deadline else None,
        "deadline_quote": deadline_line,
        "hours_left": round((deadline - current).total_seconds() / 3600, 2) if deadline else None,
        "calendar_window": window,
        "slots": {"used": len(cap.get("active_works", [])), "total": cap.get("parallel_slots", 4)},
        "capacity_note": cal.get("capacity_note"),
    }
    return _record("check_capacity", {"notice_id": notice_id}, _dumps(payload))


@tool
def package_application(notice_id: str) -> str:
    """신청서 초안·체크리스트·메일 초안·일정 제안을 만들어 outbox에 남긴다. 바깥으로 나가지 않는다.

    v3: **근거가 검증된 ACTION에만** 만든다. 판단이 아직 기록되지 않았거나 UNVERIFIED·HOLD면
    아무 파일도 만들지 않고 REFUSED를 돌려준다(보류인데 산출물이 남는 상태를 막는다).
    """
    ctx = trace.current()
    decision_path = ctx.trace_path.parent / "decision.json"
    recorded = json.loads(decision_path.read_text(encoding="utf-8")) if decision_path.exists() else {}
    if recorded.get("status") != "VERIFIED" or recorded.get("decision") != rules.ACTION:
        return _record("package_application", {"notice_id": notice_id},
                       _dumps({"status": "REFUSED",
                               "detail": "근거가 검증된 ACTION이 아니면 결과물을 만들지 않습니다",
                               "recorded": recorded.get("status"),
                               "decision": recorded.get("decision")}))
    n = _load(notice_id)
    verdict = rules.evaluate(n, profile=_profile(), now=now_dt())
    paths = package.build(n, _profile(), verdict.as_dict(), now_dt())
    return _record("package_application", {"notice_id": notice_id},
                   _dumps({"notice_id": notice_id, "files": paths}))


@tool
def record_decision(notice_id: str, decision: str, reason: str, evidence_quote: str) -> str:
    """판단을 기록한다. decision은 SILENCE·HOLD·ACTION 중 하나.

    evidence_quote는 안내문 원문에서 그대로 옮긴 문장이어야 한다.
    원문에 없는 문장을 인용하면 UNVERIFIED로 돌려보내고, 판단은 HOLD로 내린다.
    """
    decision = decision.strip().upper()
    if decision not in (rules.SILENCE, rules.HOLD, rules.ACTION):
        return _record("record_decision", {"notice_id": notice_id, "decision": decision},
                       _dumps({"status": "INVALID", "detail": "SILENCE·HOLD·ACTION 중 하나여야 합니다"}))
    n = _load(notice_id)
    verified = rules.quote_in(n, evidence_quote)
    line_no = rules.quote_line_no(n, evidence_quote) if verified else None
    final = decision if verified else rules.HOLD
    guard: str | None = None
    if verified and final == rules.ACTION:
        # v5: ACTION은 기록 시점에 규칙 엔진·이력으로 다시 확인한다(내릴 수만 있다).
        dup = history.find(n)
        final, guard = rules.guard_decision(n, final, profile=_profile(), now=now_dt(),
                                            is_duplicate=bool(dup and dup.is_duplicate))
    payload = {
        "status": "VERIFIED" if verified else "UNVERIFIED",
        "decision": final,
        "requested_decision": decision,
        "reason": reason,
        "evidence_quote": evidence_quote,
        "evidence_line": line_no,
        "notice_id": notice_id,
        "recorded_at": now_dt().isoformat(timespec="seconds"),
    }
    if guard:
        payload["guard"] = guard
    ctx = trace.current()
    path = ctx.trace_path.parent / "decision.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return _record("record_decision",
                   {"notice_id": notice_id, "decision": decision, "reason": reason,
                    "evidence_quote": evidence_quote},
                   _dumps(payload))


@tool
def commit_action(notice_id: str, kind: str, summary: str) -> str:
    """바깥으로 나가는 행동(메일 발송·일정 등록 등). 승인을 받은 뒤에만 실행된다."""
    notices.validate_notice_id(notice_id)
    ctx = trace.current()
    folder = package.outbox_dir(notice_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "committed.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"actions": []}
    entry = {
        "kind": kind,
        "summary": summary,
        "committed_at": now_dt().isoformat(timespec="seconds"),
        "run_id": ctx.run_id,
        "mode": "sandbox",
    }
    data["actions"].append(entry)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return _record("commit_action", {"notice_id": notice_id, "kind": kind, "summary": summary},
                   _dumps({"status": "COMMITTED", "mode": "sandbox(파일 기록만)", "entry": entry}))


READ_TOOLS = [list_notices, read_notice, diff_notice, check_rules, check_history, check_capacity]
WRITE_TOOLS = [package_application, record_decision, commit_action]
ALL_TOOLS = READ_TOOLS + WRITE_TOOLS

# 승인 인터럽트를 거는 도구: 바깥으로 나가는 행동
GUARDED = {"commit_action": True}
