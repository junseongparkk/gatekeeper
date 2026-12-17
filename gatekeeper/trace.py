"""실행 기록 — 입력·근거·도구 호출·최종 행동을 한 줄씩 남긴다.

LangSmith를 붙이면 같은 흐름이 그대로 트레이스로 올라간다(`LANGCHAIN_TRACING_V2=true`).
이 파일은 API 키 없이도 남는 **로컬 기록**이다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class RunContext:
    run_id: str
    started_at: str
    trace_path: Path
    notice_version: str = ""     # 이벤트가 가리킨 판. 비어 있으면 최신 판을 본다
    calls: list[dict[str, Any]] = field(default_factory=list)

    def log(self, tool: str, args: dict[str, Any], result: str, at: str) -> str:
        entry = {
            "seq": len(self.calls) + 1,
            "tool": tool,
            "args": args,
            "result": result if len(result) <= 4000 else result[:4000] + "…",
            "at": at,
        }
        self.calls.append(entry)
        with self.trace_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return result

    @property
    def tool_names(self) -> list[str]:
        return [c["tool"] for c in self.calls]


CTX: RunContext | None = None


def start(run_id: str, started_at: str, trace_path: Path,
          notice_version: str = "") -> RunContext:
    global CTX
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    trace_path.write_text("", encoding="utf-8")
    CTX = RunContext(run_id=run_id, started_at=started_at, trace_path=trace_path,
                     notice_version=notice_version)
    return CTX


def current() -> RunContext:
    if CTX is None:
        raise RuntimeError("실행 컨텍스트가 없습니다. gatekeeper.run으로 실행하세요.")
    return CTX
