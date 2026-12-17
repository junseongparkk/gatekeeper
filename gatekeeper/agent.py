"""Deep Agent 조립 — 도구 묶음, 승인 인터럽트, 체크포인터."""
from __future__ import annotations

from typing import Any

from deepagents import create_deep_agent
from langgraph.checkpoint.memory import InMemorySaver

from .config import model_id
from .policy import PolicyChatModel
from .prompts import SYSTEM_PROMPT
from .tools import ALL_TOOLS, GUARDED


def build_model() -> Any:
    if model_id():
        from langchain.chat_models import init_chat_model

        return init_chat_model(model_id(), temperature=0)
    return PolicyChatModel()


def build_agent(model: Any | None = None):
    """승인 게이트가 걸린 Deep Agent. 같은 thread_id로 재개(resume)한다."""
    return create_deep_agent(
        model=model or build_model(),
        tools=ALL_TOOLS,
        system_prompt=SYSTEM_PROMPT,
        interrupt_on=GUARDED,          # commit_action만 사람 승인을 거친다
        checkpointer=InMemorySaver(),  # 인터럽트 상태를 이어받기 위한 체크포인터
        name="gatekeeper",
    )


def model_label() -> str:
    return model_id() or "offline-policy"
