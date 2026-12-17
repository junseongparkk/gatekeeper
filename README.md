# Gatekeeper — 공고를 대신 읽고, 낼 것만 남기는 퍼스널 에이전트

> 2026 LangChain Personal Agent Hackathon 출품작 · LangChain **Deep Agents** 기반
> **Junseong Park · B.B.A. in Digital Management, Korea University (Class of 2026)**

**한 줄 소개**: 공모전·지원 공고가 폴더에 도착하면, 원문을 읽고 사용자의 하드 규칙과 과거 이력에
대조해 **조용히 넘길지 / 물어볼지 / 바로 만들지**를 스스로 정하고, 진행할 때는 **제출 직전까지 쓸 수 있는
결과물 네 개**를 만들어 두는 에이전트입니다.

- 마감 2026-12-21 20:00 KST · 참가비 0원 · 개인 참가
- API 키 없이 그대로 실행됩니다(오프라인 정책 모델). 실제 LLM으로도 같은 도구·같은 승인 게이트로 돌아갑니다.
- 재현 검증: `python3 verify_654.py` → **PASS 66/66, FAIL 0**

---

## 1. 누구의 어떤 수고를 줄이는가

사용자(박준성, 만 25세, 2026년 8월 졸업, 경남 창원)는 하루에도 여러 건의 공모전·서포터즈·인턴 공고를 받습니다.
그런데 대부분은 **재학생 전용**이거나 **유료**이거나 **팀이 필수**이거나 **이미 낸 대회**입니다.
사람이 매번 원문을 열어 확인하면 한 건에 5~10분이 들고, 놓치면 마감을 넘깁니다.

Gatekeeper는 이 반복을 없앱니다. 실제로 이 사용자가 2026-12-13 ~ 12-17에 겪은 판단들
(재학생 전용 제외, 팀 필수 제외, 유료 제외, 중복 제외, 상금 미정 보류, 공식 원문 미확인 보류)이
그대로 `data/notices/`의 예제 10건으로 들어 있고, 각 건에 대해 **같은 판단**을 되풀이합니다.

## 2. 무엇이 달라지는가 (사용 전 → 후)

| 사용 전 | 사용 후 |
|---|---|
| 공고마다 원문을 열어 자격·마감·상금·팀 여부를 눈으로 확인 (건당 5~10분) | 파일이 도착할 때만 깨어나 확인. 조건 미달이면 **한 줄만 남기고 아무것도 만들지 않음** |
| 마감이 다가와서야 급하게 지원서를 씀 | 통과한 공고는 **지원서 초안·체크리스트·메일 초안·일정 제안**이 이미 만들어져 있음 |
| 이미 낸 대회에 다시 지원할 위험 | 과거 이력과 대조해 **중복이면 조용히 넘김** |
| 상금이 미정인 공고에 시간을 씀 | **상금·자격·출처가 확인되지 않으면 보류**하고 질문 하나만 남김 |
| 메일 발송·일정 등록을 실수로 자동 실행 | 바깥으로 나가는 행동은 **LangGraph 승인 인터럽트**를 통과해야만 실행 |

## 3. 30초 실행

```bash
pip install -r requirements.txt

# 1) 조건 통과 → 결과물 생성 → 승인 → 발송·일정 등록
python -m gatekeeper.run --label demo-action --kind notice_arrived --notice n03-moduidea-2027 --answer approve

# 2) 승인 거절 → 초안만 남기고 아무것도 보내지 않음
python -m gatekeeper.run --label demo-reject --kind notice_arrived --notice n03-moduidea-2027 --answer reject

# 3) 재학생 전용 → 조용히 넘김
python -m gatekeeper.run --label demo-silence --kind notice_arrived --notice n01-hetic

# 4) 공고가 개정됨(상금 확정) → 변화만 보고 판단을 바꿈
python -m gatekeeper.run --label demo-change --kind notice_changed --notice n07-langchain --answer approve

# 5) 새 파일 없음 → 도구 호출 0회
python -m gatekeeper.run --label demo-quiet --kind check_tick

# 시험 + 재현 검증
python -m unittest discover -s tests -t .
python3 verify_654.py
```

실행 결과는 `runs/<label>/record.json`(도구 호출·근거·판단·승인), `runs/<label>/trace.jsonl`(한 줄씩 기록),
`runs/<label>/decision.json`에 남습니다. 만들어 낸 결과물은 `runs/outbox/<공고>/`에 쌓입니다.

## 4. 구조

```
gatekeeper/
  data/
    profile.json      사용자(졸업 상태·목표·선호·슬롯)
    rules.json        하드 규칙 7개 + 반드시 확인해야 하는 사실 4개
    history.json      과거 제출·제작 6건 (중복 판정 기준)
    calendar.json     고정 일정
    notices/<id>/vN.md 공고 원문 + 메타 (판 단위)
  gatekeeper/
    notices.py        원문 파서, 마감·시상·제출물 사실 추출, 판 비교(diff)
    rules.py          하드 규칙 엔진 — 판정마다 원문 인용을 붙인다
    history.py        중복 판정 (3-gram 자카드 + 회차 구분)
    package.py        결과물 4종 생성
    tools.py          LangChain 도구 9개 (읽기 6 · 쓰기 3)
    policy.py         오프라인 정책 모델 (API 키 없이 재현)
    agent.py          create_deep_agent + interrupt_on + checkpointer
    run.py            이벤트 1건 실행·기록
  runs/               실행 기록 10건 (데모) + outbox
  tests/              단위·종단 시험 33개
verify_654.py         재현 검증 66개 항목
```

## 5. Deep Agents가 하는 일

`create_deep_agent(model, tools, system_prompt, interrupt_on={"commit_action": True}, checkpointer=...)`로
그래프를 만들고, **모델이 다음 도구를 고릅니다**.

- 사실 수집: `read_notice` → `check_rules` → `check_history` → `check_capacity`
- 개정 감지: `notice_changed` 이벤트에서는 `diff_notice`가 먼저
- 결과물: `package_application`
- 판단: `record_decision` (근거 인용 필수)
- 바깥 행동: `commit_action` ← **승인 인터럽트**

승인은 흉내가 아니라 **LangGraph의 `interrupt()`**입니다. 승인 전에는 도구가 실행되지 않고(모델이
호출해도 그래프가 멈춤), 승인 후 `Command(resume=...)`로 같은 스레드가 이어집니다.

## 6. 심사 기준 100점 대응

| 항목 | 배점 | 이 작품의 대응 | 확인 방법 |
|---|---|---|---|
| 실제 유용성 | 30 | 실제 사용자의 공고 10건 판정, 통과 시 지원서·체크리스트·메일·일정 4종 결과물 | `runs/01-arrive-n03-approve/`, `runs/outbox/` |
| 판단 정확성 | 25 | 하드 규칙 7 + 필수 사실 4. 중복·해결 건에 개입하지 않음. 모든 판정에 원문 인용 | `runs/03·04·07·09`, `tests/test_rules.py` |
| 작업 완수 | 20 | 자료 조회 → 결과물 생성 → 승인 → 발송·일정 등록까지 한 흐름으로 닫힘 | `runs/01`의 도구 7단계 |
| 개인화 | 15 | 프로필 한 값을 바꾸면 판단이 바뀜(재학생/상금 기준/슬롯) | `runs/10`, `verify_654.py` personal-* |
| 통제·추적 | 10 | 승인 인터럽트, 거절 반영, trace.jsonl + LangSmith 연동 | `runs/02`, `check_invariants` |

## 7. 라이브 모델로 돌리기

```bash
export GATEKEEPER_MODEL=anthropic:claude-sonnet-4-5   # 또는 openai:…, google_genai:…
export ANTHROPIC_API_KEY=...
python -m gatekeeper.run --kind notice_arrived --notice n03-moduidea-2027 --answer approve
```

도구·시스템 프롬프트(`gatekeeper/prompts.py`)·승인 게이트는 그대로이고 판단 주체만 LLM이 됩니다.
오프라인 정책 모델은 **대본 재생이 아니라** 도구 결과를 읽고 다음 행동을 고르는 결정적 정책입니다
(같은 입력 → 같은 판단, 채점 재현용). 자세한 차이는 `ARCHITECTURE.md` 5절.

## 8. LangSmith 추적

```bash
export LANGCHAIN_TRACING_V2=true
export LANGCHAIN_API_KEY=...
export LANGCHAIN_PROJECT=gatekeeper-654
```

LangChain 표준 환경변수라 도구 호출·판단·승인이 그대로 트레이스로 올라갑니다.
API 키가 없어도 `runs/<label>/trace.jsonl`에 같은 흐름이 남습니다.

## 9. 알려진 한계

- `commit_action`은 **샌드박스**입니다. 실제 메일 발송·캘린더 API가 아니라 `committed.json`에 기록합니다.
  승인 게이트 뒤에 실제 어댑터를 끼우는 구조이며, 데모에서 외부 계정을 건드리지 않기 위한 선택입니다.
- 하드 규칙은 문장 패턴으로 판정합니다. 같은 뜻을 전혀 다른 표현으로 쓴 공고는 놓칠 수 있습니다
  (그래서 '확인 못 함 → HOLD'로 안전하게 넘깁니다).
- 중복 판정은 제목·주최 유사도 + 회차 비교입니다. 기관이 대회 이름을 완전히 바꾸면 놓칠 수 있습니다.
- 예제 공고는 실제 공고 요지를 재구성한 것이며, 수치·기한은 실제 공고와 다를 수 있습니다
  (`data/notices/README.md`).

## 10. AI 사용 고지

이 저장소의 코드·문서·예제 데이터는 AI 에이전트(Pickle for iPhone)가 설계·작성했고,
사용자(박준성)가 요구사항·규칙·방향을 정하고 검토했습니다. 전문은 `docs/AI-사용기록.md`.

---

## English summary

**Gatekeeper** is a personal agent for one person who receives a steady stream of contest and
application notices. For each notice that arrives in a watched folder it reads the original text,
checks the user's hard rules (student-only, team-required, paid entry, hardware track record,
residence limits), compares against past submissions, and decides to **stay silent**, **ask one
question**, or **prepare the work**. When it proceeds, it produces a ready-to-use package
(application draft, checklist, email draft, schedule proposal) and stops at a LangGraph
**human-approval interrupt** before anything leaves the workspace.

Everything runs offline with a deterministic policy model (`verify_654.py`: 66/66 PASS), and the same
tools and gates run with a real LLM when `GATEKEEPER_MODEL` and a provider key are set.
