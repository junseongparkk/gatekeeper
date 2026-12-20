"""이벤트 하나를 에이전트에 넣고 실행 기록을 남긴다.

    python -m gatekeeper.run --label action --event notice_arrived --notice n03-moduidea-2027 --answer approve
    python -m gatekeeper.run --label quiet --event check_tick
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from . import config, notices as notices_mod, package, trace
from .agent import build_agent, model_label
from .config import ensure_dirs, now as now_dt


def event_text(kind: str, notice: str = "", version: str = "") -> str:
    parts = [f"kind={kind}"]
    if notice:
        parts.append(f"notice={notice}")
        if version:
            parts.append(f"version={version}")
        parts.append(f"path=data/notices/{notice}/{version or 'latest'}.md")
    else:
        parts.append("folder=data/notices")
    return "[event] " + " ".join(parts)


def _last_text(messages: list[Any]) -> str:
    if not messages:
        return ""
    content = getattr(messages[-1], "content", "")
    if isinstance(content, list):
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return str(content)


def run_event(kind: str = "notice_arrived", notice: str = "", version: str = "",
              answer: str | None = None, label: str | None = None,
              now: str | None = None, profile: str | None = None) -> dict[str, Any]:
    """한 번 실행하고 기록을 돌려준다. `answer`는 승인 인터럽트에 대한 응답.

    `profile`을 주면 그 프로필로 판단한다(개인화 시험).
    """
    ensure_dirs()
    if notice:
        # v5: 공고 id는 폴더 이름 하나다 — 경로 순회(`../`)·구분자를 실행 입구에서 거부한다.
        notices_mod.validate_notice_id(notice)
    # v3: 환경변수는 이 실행 안에서만 유효해야 한다. v2는 값을 되돌리지 않아 다음 실행의
    # 기준 시각·프로필이 앞 실행 값으로 남았다(개인화·재현 시험이 서로를 오염시킴).
    saved = {k: os.environ.get(k) for k in ("GATEKEEPER_NOW", "GATEKEEPER_PROFILE")}
    if now:
        os.environ["GATEKEEPER_NOW"] = now
    if profile:
        os.environ["GATEKEEPER_PROFILE"] = str(profile)
    try:
        return _run_event(kind, notice, version, answer, label, profile)
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _run_event(kind: str, notice: str, version: str, answer: str | None,
               label: str | None, profile: str | None) -> dict[str, Any]:
    started = now_dt()
    run_id = label or f"{kind}-{notice or 'tick'}-{started.strftime('%Y%m%dT%H%M%S')}"
    run_dir = config.RUNS / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    # v4: 같은 label로 다시 돌릴 때 이전 decision.json이 남아 check_tick 실행이 앞 판단을
    #     그대로 안고 나왔다. 실행을 시작할 때 지운다.
    stale = run_dir / "decision.json"
    if stale.exists():
        stale.unlink()
    trace.start(run_id, started.isoformat(timespec="seconds"), run_dir / "trace.jsonl",
                notice_version=version)
    if notice:
        package.clear(notice)

    event = event_text(kind, notice, version)
    agent = build_agent()
    agent_config = {"configurable": {"thread_id": run_id}}
    result = agent.invoke({"messages": [HumanMessage(content=event)]}, config=agent_config)

    approval = "none"
    interrupts = result.get("__interrupt__") or []
    approval_requests: list[dict[str, Any]] = []
    answered = False
    while interrupts:
        request = interrupts[0].value
        approval_requests.append(request)
        # v3: 승인은 **한 번만** 쓴다. 두 번째 인터럽트가 나오면 같은 답으로 자동 승인하지 않고
        # 사람에게 다시 묻는다(바깥으로 나가는 행동은 매번 승인을 받는다는 원칙).
        if answer not in ("approve", "reject") or answered:
            approval = "pending"
            break
        decision = {"type": answer}
        if answer == "reject":
            decision["message"] = "지금은 제출하지 않습니다"
        result = agent.invoke(Command(resume={"decisions": [decision]}), config=agent_config)
        answered = True
        approval = "approved" if answer == "approve" else "rejected"
        interrupts = result.get("__interrupt__") or []

    decision_path = run_dir / "decision.json"
    decision = json.loads(decision_path.read_text(encoding="utf-8")) if decision_path.exists() else None
    outputs: list[str] = []
    if notice:
        folder = package.outbox_dir(notice)
        # v4: 결과물을 **그 실행 폴더**(runs/<label>/outbox/)에 스냅숏으로 남긴다.
        #     v3는 이 복사를 make_runs.py가 따로 했고, README의 "실행별로 남습니다"는
        #     직접 실행한 run에서 거짓이었다(공용 outbox는 다음 실행이 비운다).
        snap = run_dir / "outbox"
        if folder.is_dir() and any(p.is_file() for p in folder.iterdir()):
            if snap.exists():
                shutil.rmtree(snap)
            shutil.copytree(folder, snap)
            outputs = sorted(str(p.relative_to(config.RUNS.parent)) for p in snap.iterdir() if p.is_file())
        elif folder.is_dir():
            outputs = sorted(str(p.relative_to(config.RUNS.parent)) for p in folder.iterdir() if p.is_file())

    final_message = _last_text(result.get("messages", []))
    if approval == "pending" and approval_requests:
        req = approval_requests[-1]
        actions = req.get("action_requests", [])
        names = ", ".join(a.get("name", "?") for a in actions)
        final_message = f"(승인 대기) {names} 실행 전에 사람의 승인을 기다립니다."
    record = {
        "run_id": run_id,
        "profile": os.environ.get("GATEKEEPER_PROFILE", "data/profile.json"),
        "event": event,
        "notice": notice or None,
        "version": version or None,
        "started_at": started.isoformat(timespec="seconds"),
        "model": model_label(),
        "tool_calls": trace.current().calls,
        "tool_count": len(trace.current().calls),
        "decision": decision,
        "approval": approval,
        "approval_requests": approval_requests,
        "final_message": final_message,
        "outputs": outputs,
    }
    (run_dir / "record.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


def main() -> None:
    ap = argparse.ArgumentParser(description="Gatekeeper v2 — 이벤트 하나 실행")
    ap.add_argument("--kind", "--event", dest="kind", default="notice_arrived",
                    choices=["notice_arrived", "notice_changed", "check_tick"])
    ap.add_argument("--notice", default="")
    ap.add_argument("--version", default="")
    ap.add_argument("--answer", choices=["approve", "reject"], default=None)
    ap.add_argument("--label", default=None)
    ap.add_argument("--now", default=None, help="판단 기준 시각 고정 (예: 2026-12-17T11:00:00+09:00)")
    ap.add_argument("--profile", default=None, help="다른 프로필 파일(개인화 시험용)")
    args = ap.parse_args()

    record = run_event(args.kind, args.notice, args.version, args.answer, args.label,
                       args.now, args.profile)
    d = record["decision"] or {}
    print(f"[{record['run_id']}] tools={record['tool_count']} "
          f"decision={d.get('decision')} approval={record['approval']}")
    for call in record["tool_calls"]:
        print(f"  - {call['tool']}({json.dumps(call['args'], ensure_ascii=False)})")
    print("final:", record["final_message"])
    if record["outputs"]:
        print("outputs:", ", ".join(record["outputs"]))


if __name__ == "__main__":
    main()
