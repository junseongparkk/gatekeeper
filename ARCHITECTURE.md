# 아키텍처 — Gatekeeper v2

> Junseong Park · B.B.A. in Digital Management, Korea University (Class of 2026)
> 2026 LangChain Personal Agent Hackathon

이 문서는 **어떻게 판단하는가**와 **왜 그렇게 만들었는가**를 적는다. 실행 방법은 `README.md`.

---

## 1. 한 장 그림

```
                 ┌──────────────────────────────┐
   공고 파일 도착  │  이벤트 (notice_arrived /     │
   (감시 폴더)     │  notice_changed / check_tick) │
                 └───────────────┬──────────────┘
                                 ▼
                    ┌────────────────────────┐
                    │  Deep Agent (LangGraph)│
                    │  create_deep_agent     │
                    └───────────┬────────────┘
        ┌───────────────────────┼──────────────────────────┐
        ▼                       ▼                          ▼
  읽기 도구 6개            판단              쓰기 도구 3개
  read_notice          ┌──────────┐        package_application
  diff_notice          │ SILENCE  │        record_decision
  check_rules          │ HOLD     │        commit_action ──▶ 승인 인터럽트
  check_history        │ ACTION   │                          (interrupt_on)
  check_capacity       └──────────┘
  list_notices                │
                              ▼
                    runs/<run>/record.json
                    runs/<run>/trace.jsonl
                    runs/<run>/decision.json
                    runs/outbox/<공고>/ 결과물 4종
```

## 2. 왜 '사실'과 '판단'을 나눴는가

LLM에게 "이 공고가 자격에 맞는지 판단해 줘"라고 하면 그럴듯한 답이 나오지만, **틀렸을 때 확인할 방법이 없습니다.**
그래서 이 작품은 두 층으로 나눕니다.

- **사실 층**(`rules.py`·`history.py`·`notices.py`): 원문에서 문장을 잘라 오고, 패턴·날짜·금액·유사도를 계산합니다.
  계산 결과에는 **항상 그 문장이 붙습니다**. 지어낼 수 없습니다.
- **판단 층**(모델): 사실을 읽고 SILENCE / HOLD / ACTION을 고르고, 이유와 인용을 남깁니다.
  인용이 원문에 없으면 `record_decision`이 **UNVERIFIED**로 돌려보내고 판단을 HOLD로 내립니다.

이 구조 덕분에 "모델이 그럴듯하게 거절한" 경우를 잡아낼 수 있습니다.

```python
# rules.quote_in — 인용 검증
q = norm(evidence_quote)
return q in norm(notice.body)
```

```
# 실행 기록에서 (runs/…/decision.json)
"status": "UNVERIFIED"   ← 원문에 없는 문장을 인용하면 이렇게 남는다
"decision": "HOLD"       ← 요청이 ACTION이어도 HOLD로 내려간다
```

## 3. 세 가지 판단

| 판단 | 조건 | 하는 일 |
|---|---|---|
| **SILENCE** | 하드 규칙 위반(재학생 전용·팀 필수·유료·실물 실적·거주지 제한), 이미 낸 대회, 중요하지 않은 변화 | 아무것도 만들지 않는다. 한 문장만 남긴다 |
| **HOLD** | 자격 문구 없음, 상금 미정, 공식 원문 미확인, 마감 48시간 미만, 슬롯 없음, 전문가 대상 | **질문 하나**를 남긴다 |
| **ACTION** | 위를 모두 통과 | 결과물 4종 생성 → 기록 → 승인 요청 → 승인 시 발송·일정 등록 |

판단은 **싼 것부터 싼 대로** 검사합니다. SILENCE가 하나라도 있으면 HOLD를 따지지 않고,
HOLD가 있으면 ACTION으로 가지 않습니다(보수적 우선순위).

## 4. 하드 규칙과 필수 사실

`data/rules.json` — 사용자가 실제로 말한 규칙을 옮긴 것입니다.

| 규칙 | 판정 | 근거가 된 사용자 지시 |
|---|---|---|
| 학생·재학생 전용 | SILENCE | 2026년 8월 졸업 |
| 팀 구성 필수 | SILENCE | 2026-12-15 "팀 필요한거는 ㄴㄴ" |
| 참가비·출품료 | SILENCE | 무료만 응모 |
| 전문가·경력자 대상 | HOLD | 일반인 허용 여부가 불명확 |
| 실물·장비 실적(TRL 7~9) | SILENCE | 보유 장비 없음 |
| AI 사용 금지 | HOLD | 작품 제작 전제가 AI |
| 거주지 제한 | SILENCE | 경남 창원 거주 |

필수 사실 4개(마감·자격·상금·공식 출처)는 **확인하지 못하면 HOLD**입니다.
"모르면 통과"가 아니라 **"모르면 멈춤"**입니다. 2026-12-13에 집계 사이트에만 있는 공고에
속은 이력(허위·오류 5건 확인)이 이 설계의 근거입니다.

### 오탐을 줄이는 장치

- `참가비: 무료`는 유료가 아닙니다. 예외어(`무료`, `(?<!\d)0원`, `참가비는 없습니다`)를 함께 봅니다.
  `20,000원`이 `0원`을 포함해 통과하던 오탐을 시험으로 고정했습니다(`test_zero_won_is_not_a_fee`).
- `개인 또는 팀`은 팀 필수가 아닙니다. 같은 줄에 예외어가 있으면 규칙을 적용하지 않습니다.
- `팀은 2~4인`처럼 숫자 범위는 정규식 패턴(`re:`)으로 잡습니다.

## 5. 오프라인 정책 모델 vs 라이브 LLM

| | 오프라인 정책 모델(`policy.py`) | 라이브 LLM |
|---|---|---|
| 판단 주체 | 코드로 쓴 결정적 정책 | `GATEKEEPER_MODEL`이 지정한 모델 |
| 입력 | 도구가 돌려준 JSON | 같은 JSON + 시스템 프롬프트 |
| 재현성 | 같은 입력 → 같은 출력(검증됨) | 모델·온도에 따라 다를 수 있음 |
| API 키 | 불필요 | 필요 |

**대본 재생이 아닙니다.** 정책 모델은 도구 결과를 읽고 다음 도구를 고르며, 처음 보는 공고에도
같은 방식으로 반응합니다(`verify_654.py`가 17개 시나리오로 확인). 다만 판단 문장은 코드가
만들므로, 창의적 문안 작성은 라이브 모델의 몫입니다.

두 모델은 **같은 도구·같은 승인 게이트·같은 시스템 프롬프트**를 씁니다. 그래서 오프라인으로
재현한 흐름이 라이브에서도 그대로 성립합니다.

## 6. 변화 감지 (`diff_notice`)

공고는 고쳐집니다. 마감이 밀리고, 상금이 확정되고, 자격이 좁아집니다.

`notices.facts()`가 판마다 사실을 뽑고 `diff()`가 비교합니다.

- **material**: 제목·마감·시상·자격·제출물·참가비·접수 기간
- **not material**: 문의처 같은 것

material이 없으면 에이전트는 **아무것도 하지 않습니다**(`runs/07-change-n03-contact-only`).
material이 있으면 규칙·이력을 다시 돌려 판단을 바꿉니다
(`runs/06-change-n07-prize-confirmed`: 상금 TBD → 확정, HOLD → ACTION).

이 장면이 공고의 "두 번째 순간"입니다: *중요한 변화에는 반응하고, 중요하지 않은 변화에는 개입하지 않는다.*

## 7. 중복 판정 — 회차를 구분한다

제목 유사도만 쓰면 `데이콘 월간 해커톤 1월`과 `2월`을 같은 대회로 오판합니다.

- 문자 3-gram 자카드 유사도 ≥ 0.55 → 같은 대회 후보
- 제목에서 회차를 뽑아(`2027년 2월` → `2027-02`, `V1` → `V1`, `2027` → `2027`)
  **회차가 다르면 중복 아님**
- 같은 회차면 SILENCE, 다른 회차면 진행

검증: `runs/04`(같은 대회 → SILENCE), `runs/…`(같은 시리즈 다른 회차 → ACTION).

## 8. 승인 게이트는 진짜 인터럽트다

```python
create_deep_agent(
    model=...,
    tools=ALL_TOOLS,
    system_prompt=SYSTEM_PROMPT,
    interrupt_on={"commit_action": True},   # ← 바깥으로 나가는 도구만
    checkpointer=InMemorySaver(),
)
```

- 모델이 `commit_action`을 호출하면 그래프가 **멈추고** `__interrupt__`에 요청이 실립니다.
- 승인하면 `Command(resume={"decisions": [{"type": "approve"}]})`로 같은 `thread_id`가 이어집니다.
- 거절하면 도구는 **실행되지 않고**, 모델은 거절 메시지를 받습니다(`runs/02`).
- 승인 기록은 `approve`/`reject`/`pending`으로 `record.json`에 남습니다.

파일을 손으로 고쳐 승인을 흉내 내지 않습니다. 상태는 LangGraph 체크포인터가 들고 있습니다.

## 9. 기록 (통제·추적)

실행 하나마다 세 파일이 남습니다.

| 파일 | 내용 |
|---|---|
| `trace.jsonl` | 도구 호출 한 줄씩: 이름·인자·결과·시각 |
| `decision.json` | 판단·이유·인용·검증 상태 |
| `record.json` | 이벤트·도구 전체·판단·승인·결과물 목록 |

`LANGCHAIN_TRACING_V2=true`면 같은 흐름이 LangSmith로 올라갑니다.

## 10. 재현 검증 (`verify_654.py`)

- 단위·종단 시험 33개
- 시나리오 17개 × (판단·승인·도구·결과물·불변식) = 65개 항목 + 결정성 1개 = **66개**
- 불변식 4가지
  1. 승인 없이 `commit_action`이 실행되지 않았다
  2. 모든 판단의 인용이 원문에 있다
  3. `trace.jsonl` 줄 수 = 도구 호출 수
  4. ACTION·승인이면 `committed.json`이 있고, SILENCE·HOLD면 결과물이 없다

```
$ python3 verify_654.py
PASS  —  66/66 통과, 실패 0건
```

## 11. 폴더 지도

```
README.md            이 저장소를 30초에 이해하기
ARCHITECTURE.md      이 문서
verify_654.py        재현 검증
gatekeeper/          파이썬 패키지
data/                프로필·규칙·이력·일정·예제 공고
runs/                데모 실행 기록 10건 + outbox
tests/               시험 33개 + 개인화 프로필 3개
docs/                실행기록 요약, AI 사용기록
```
