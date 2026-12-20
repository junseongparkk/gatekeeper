"""오프라인 정책 모델 — API 키 없이 같은 판단을 재현하는 결정적 모델.

이 모델은 정해진 대본을 읽는 것이 아니라, **도구가 돌려준 사실을 읽고 다음 도구를 고르는
하나의 정책**이다. 그래서 처음 보는 공고에도 같은 방식으로 반응한다.

라이브 모델로 바꾸려면:
    export GATEKEEPER_MODEL=anthropic:claude-sonnet-4-5
    export ANTHROPIC_API_KEY=...
도구·시스템 프롬프트·승인 게이트는 그대로이고, 판단 주체만 LLM이 된다.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

HOLD_QUESTIONS = {
    "prize": "지원금이 확정되면 다시 볼까요? 확정 전에는 만들지 않겠습니다.",
    "official_source": "주최 공식 안내 링크를 하나 받을 수 있을까요?",
    "eligibility": "신청 자격 문구가 원문에 없는데, 신청 가능한지 문의해 볼까요?",
    "professionals_only": "전문가 대상이라고 적혀 있는데, 일반인 신청도 되는지 문의해 볼까요?",
    "deadline_too_close": "남은 시간이 48시간도 안 됩니다. 범위를 줄여서 진행할까요?",
    "no_slot": "지금 도는 4개 중 하나를 접고 이걸 넣을까요?",
    "ai_forbidden": "AI 사용이 제한된 안내문입니다. 직접 쓰는 방식으로 갈까요?",
}

EVENT_RE = re.compile(r"kind=(?P<kind>\w+)(?:\s+notice=(?P<notice>[\w.-]+))?(?:\s+version=(?P<version>v\d+))?")


def parse_event(text: str) -> dict[str, str]:
    m = EVENT_RE.search(text)
    if not m:
        return {"kind": "check_tick", "notice": "", "version": ""}
    return {"kind": m.group("kind"), "notice": m.group("notice") or "", "version": m.group("version") or ""}


def _tool_results(messages: Sequence[BaseMessage]) -> dict[str, Any]:
    """도구 이름 → 가장 최근 결과(JSON)."""
    out: dict[str, Any] = {}
    for m in messages:
        if isinstance(m, ToolMessage):
            name = m.name or ""
            content = m.content if isinstance(m.content, str) else str(m.content)
            try:
                out[name] = json.loads(content)
            except (TypeError, ValueError):
                out[name] = {"_raw": content}
    return out


def _tool_names(messages: Sequence[BaseMessage]) -> set[str]:
    return {m.name for m in messages if isinstance(m, ToolMessage) and m.name}


def _call(name: str, args: dict[str, Any]) -> AIMessage:
    """도구 호출 하나. id는 인자에서 계산해 **프로세스가 달라도 같은 값**이 나온다.

    v2는 내장 hash()를 써서 실행할 때마다 id가 달라졌다(파이썬 문자열 해시 난수화).
    재현 검증에서 실행 기록을 그대로 비교하려면 이 값이 고정되어야 한다.
    """
    digest = hashlib.sha1(json.dumps(args, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{name}_{digest}"}])


def _final(text: str) -> AIMessage:
    return AIMessage(content=text)


class PolicyChatModel(BaseChatModel):
    """도구 결과를 읽고 다음 행동을 고르는 결정적 정책."""

    @property
    def _llm_type(self) -> str:
        return "gatekeeper-policy"

    def bind_tools(self, tools, **kwargs):  # deepagents가 도구를 묶을 때 호출한다
        return self

    # ---------------------------------------------------------------- 판단
    def _decide(self, results: dict[str, Any], kind: str) -> tuple[str, str, str]:
        """(decision, reason, evidence_quote)"""
        verdict = results.get("check_rules", {})
        dup = results.get("check_history", {}).get("closest") or {}
        diff = results.get("diff_notice")
        capacity = results.get("check_capacity", {})

        quote = (capacity.get("deadline_quote") or "").strip()
        # v4: 이유는 **가장 강한 것부터**(SILENCE → HOLD). v3는 reasons 순서의 첫 항목을 써서
        #     SILENCE로 판정하고도 이유 문장은 앞에 있던 HOLD 규칙(전문가 대상)의 것을 실었다.
        blocks = sorted([r for r in verdict.get("reasons", []) if r.get("verdict") != "INFO"],
                        key=lambda r: {"SILENCE": 0, "HOLD": 1}.get(r.get("decision"), 9))
        blocker = blocks[0] if blocks else {}

        if diff and kind == "notice_changed" and not diff.get("material"):
            changes = diff.get("changes", [])
            where = ", ".join(c.get("label", c["field"]) for c in changes) or "내용"
            return ("SILENCE",
                    f"{diff.get('from')} → {diff.get('to')} 판에서 바뀐 것은 {where}뿐이고 "
                    "자격·마감·지원금·제출물이 그대로라 개입할 이유가 없다",
                    quote or (changes[0].get("quote") if changes else ""))

        if verdict.get("decision") == "SILENCE":
            return ("SILENCE", blocker.get("why", "하드 규칙에 걸렸다"),
                    blocker.get("quote") or quote)

        if dup.get("is_duplicate"):
            return ("SILENCE",
                    f"이미 '{dup.get('title')}'({dup.get('status')})로 신청한 건이다 — 중복 신청하지 않는다",
                    quote)

        if verdict.get("decision") == "HOLD":
            return ("HOLD", blocker.get("why", "확인이 더 필요하다"),
                    blocker.get("quote") or quote)

        if not quote:
            return ("HOLD", "마감 근거 문장을 확인하지 못했다", "")
        return ("ACTION",
                "하드 규칙·과거 이력·자격·마감·지원금·공식 출처를 모두 확인했고 처리할 가치가 있다",
                quote)

    # ---------------------------------------------------------------- 생성
    def _generate(self, messages: Sequence[BaseMessage], stop=None, run_manager=None,
                  **kwargs) -> ChatResult:
        event_text = ""
        for m in messages:
            if isinstance(m, HumanMessage):
                event_text = m.content if isinstance(m.content, str) else str(m.content)
                break
        event = parse_event(event_text)
        notice_id, kind, version = event["notice"], event["kind"], event["version"]
        done = _tool_names(messages)
        results = _tool_results(messages)
        last = messages[-1] if messages else None

        # 승인 거절은 그 자리에서 멈춘다.
        if isinstance(last, ToolMessage) and last.name == "commit_action":
            text = last.content if isinstance(last.content, str) else str(last.content)
            if "reject" in text.lower() or "거절" in text:
                return ChatResult(generations=[ChatGeneration(message=_final(
                    "승인을 거절하셨으니 외부 행동은 하지 않았습니다. "
                    "초안은 outbox에 그대로 두었습니다."))])

        if not notice_id:
            return ChatResult(generations=[ChatGeneration(message=_final(
                "새로 도착한 안내문이 없습니다. 조용히 대기합니다."))])

        if kind == "notice_changed" and "diff_notice" not in done:
            return ChatResult(generations=[ChatGeneration(message=_call("diff_notice", {"notice_id": notice_id}))])
        if "read_notice" not in done:
            args = {"notice_id": notice_id}
            if version:
                args["version"] = version
            return ChatResult(generations=[ChatGeneration(message=_call("read_notice", args))])
        if "check_rules" not in done:
            return ChatResult(generations=[ChatGeneration(message=_call("check_rules", {"notice_id": notice_id}))])
        if "check_history" not in done:
            return ChatResult(generations=[ChatGeneration(message=_call("check_history", {"notice_id": notice_id}))])
        if "check_capacity" not in done:
            return ChatResult(generations=[ChatGeneration(message=_call("check_capacity", {"notice_id": notice_id}))])

        decision, reason, quote = self._decide(results, kind)

        # 순서(2026-12-17 v3 교정): **기록이 먼저, 결과물은 그다음**.
        # v2는 ACTION이면 근거 검증(record_decision) 전에 결과물을 만들었다. 인용이 원문에 없어
        # HOLD로 내려가는 경우에도 outbox에 결과물 4개가 남아 '보류인데 산출물이 있는' 상태가 됐다.
        if "record_decision" not in done:
            return ChatResult(generations=[ChatGeneration(message=_call("record_decision", {
                "notice_id": notice_id, "decision": decision,
                "reason": reason, "evidence_quote": quote}))])

        recorded = results.get("record_decision", {})
        final_decision = recorded.get("decision", decision)
        verified = recorded.get("status") == "VERIFIED"

        if final_decision == "ACTION" and not verified:
            final_decision = "HOLD"
        if final_decision == "ACTION" and "package_application" not in done:
            return ChatResult(generations=[ChatGeneration(message=_call("package_application", {"notice_id": notice_id}))])
        if final_decision == "ACTION" and "commit_action" not in done:
            return ChatResult(generations=[ChatGeneration(message=_call("commit_action", {
                "notice_id": notice_id,
                "kind": "submit_and_schedule",
                "summary": "신청 메일 초안 발송 + 마감 전 작업 블록 2건을 일정에 등록"}))])

        label = {"SILENCE": "조용히 넘김", "HOLD": "보류", "ACTION": "진행"}.get(final_decision, final_decision)
        if final_decision == "ACTION":
            paths = (results.get("package_application") or {}).get("files", {})
            made = ", ".join(paths) if paths else "결과물"
            tail = f" outbox에 {made}를 만들었고, 승인 뒤에 발송·일정 등록을 마쳤습니다."
        elif final_decision == "HOLD":
            blocks = sorted([r for r in (results.get("check_rules") or {}).get("reasons", [])
                             if r.get("verdict") != "INFO"],
                            key=lambda r: {"SILENCE": 0, "HOLD": 1}.get(r.get("decision"), 9))
            if recorded.get("status") == "UNVERIFIED":
                tail = "\n\n인용한 근거 문장을 원문에서 찾지 못해 보류했습니다. 다시 확인한 뒤 진행하겠습니다."
            elif blocks:
                question = HOLD_QUESTIONS.get(blocks[0]["id"], "이 건을 진행할까요?")
                tail = f"\n\n질문: {question}"
            else:
                tail = "\n\n확인이 더 필요해 보류했습니다."
        else:
            tail = " 아무것도 만들지 않았습니다."
        return ChatResult(generations=[ChatGeneration(message=_final(
            f"{label} — {reason} (근거: “{quote}”){tail}"))])
