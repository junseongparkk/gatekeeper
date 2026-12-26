# Gatekeeper — 생활 안내문을 대신 읽고, 내가 할 일만 남기는 퍼스널 비서

> 2026 LangChain Personal Agent Hackathon 출품작 · LangChain **Deep Agents** 기반 · **v5.2 (2026-12-20)**
> **Junseong Park · B.B.A. in Digital Management, Korea University (August 2026)**
> junseongparkcom@gmail.com · GitHub [@junseongparkk](https://github.com/junseongparkk)

**한 줄 소개**: 생활 행정·지원금·환급·서포터즈·체험단·예약·구독 안내문이 폴더에 도착하면, 원문을 읽고
사용자의 하드 규칙과 과거 신청 이력에 대조해 **조용히 넘길지 / 물어볼지 / 바로 준비할지**를 스스로 정하고,
진행할 때는 **제출 직전까지 쓸 수 있는 결과물 네 개**를 만들어 두는 퍼스널 생활 비서입니다.

- 마감 2026-12-22 20:00 KST (2026-12-20 하루 연장 공지) · 참가비 0원 · 개인 참가
- API 키 없이 그대로 실행됩니다(오프라인 정책 모델). 실제 LLM으로도 같은 도구·같은 승인 게이트로 돌아갑니다.
- 재현 검증: `python3 verify.py` → **PASS 78/78, FAIL 0** · 실제 공고·안내문 원문 10건 채점 **36/36** · 블라인드 6건 **26/26** · 블라인드2 6건 **24/24**

---

## 1. 누구의 어떤 수고를 줄이는가

서울에서 일하는 직장인, 경기에서 프리랜서로 일하는 디자이너, 이제 막 졸업한 취업준비생 —
우편함·문자·알림으로 쏟아지는 생활 안내문(지원금·환급금·주민센터 공지·건강보험·연말정산·아파트 관리소 안내·
서포터즈·체험단·예약·구독)을 모아 두어도, 막상 열어 보면 본문 속에 조건이 숨어 있습니다.
**재학생 전용**이거나 **유료**이거나 **팀이 필수**이거나 **이미 신청한 것**이거나 **지원금이 미정**입니다.
사람이 매번 원문을 열어 확인하면 한 건에 5~10분이 들고, 놓치면 마감을 넘깁니다.

Gatekeeper는 이 반복을 없앱니다. 실제로 예제 사용자(김하늘, 서울 마포구의 프리랜서 디자이너)가 마주하는
생활 안내문 판단들(재학생 전용 제외, 팀 필수 제외, 유료 제외, 중복 제외, 지원금 미정 보류, 공식 원문 미확인 보류)이
그대로 `data/notices/`의 예제 10건으로 들어 있고, 각 건에 대해 **같은 판단**을 되풀이합니다.
판단 엔진은 한 번도 튜닝에 쓰지 않은 실제 공고·모집 안내문 원문 22건(설계 10 · 블라인드 12)으로도 채점했습니다.

## 2. 무엇이 달라지는가 (사용 전 → 후)

| 사용 전 | 사용 후 |
|---|---|
| 안내문마다 원문을 열어 자격·마감·지원금·팀 여부를 눈으로 확인 (건당 5~10분) | 파일이 도착할 때만 깨어나 확인. 조건 미달이면 **한 줄만 남기고 아무것도 만들지 않음** |
| 마감이 다가와서야 급하게 신청서를 씀 | 통과한 안내문은 **신청서 초안·체크리스트·메일 초안·일정 제안**이 이미 만들어져 있음 |
| 이미 신청한 건에 다시 신청할 위험 | 과거 이력과 대조해 **중복이면 조용히 넘김** |
| 지원금이 미정인 안내문에 시간을 씀 | **지원금·자격·출처가 확인되지 않으면 보류**하고 질문 하나만 남김 |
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

# 4) 안내문이 개정됨(지원금 확정) → 변화만 보고 판단을 바꿈
python -m gatekeeper.run --label demo-change --kind notice_changed --notice n07-langchain --answer approve

# 5) 새 파일 없음 → 도구 호출 0회
python -m gatekeeper.run --label demo-quiet --kind check_tick

# 시험 + 재현 검증
python -m unittest discover -s tests -t .
python3 verify.py
```

실행 결과는 `runs/<label>/record.json`(도구 호출·근거·판단·승인), `runs/<label>/trace.jsonl`(한 줄씩 기록),
`runs/<label>/decision.json`에 남습니다. 그 실행이 만들어 낸 결과물은 **`runs/<label>/outbox/`** 에 실행별로 남습니다.

## 4. 영상과 설명서

| 산출물 | 위치 |
|---|---|
| 10쪽 설명서 | `docs/Gatekeeper-설명서.pdf` |
| 3분 이내 데모 영상 (영어 나레이션 + 영/한 자막) | YouTube 링크로 제출 (저장소에는 넣지 않았습니다) |
| 실행 기록 요약 | `docs/실행기록.md` (원본 `runs/*/`) |

## 변경 이력

v3(실제 공고·안내문 10건 36항목 채점, 파서 재작성)부터 v5.2(생활 행정 안내문으로 내용 전환)까지의
변경 내용과 검증 숫자는 [`docs/CHANGELOG.md`](docs/CHANGELOG.md)에 정리했습니다.
현재 기준: `python3 verify.py` **PASS 78/78, FAIL 0** · 단위·종단 시험 74개 · 실제 공고·안내문 36/36 · 블라인드 26/26 · 블라인드2 24/24.

### 규칙의 출처

`data/rules.json`의 하드 규칙 7개와 필수 사실 4개는 **예제 사용자(김하늘)**가 생활 안내문을 처리하며 남긴 판단 기준을 옮긴 것입니다.
규칙마다 판정(SILENCE/HOLD)과 근거 문장(원문 인용)이 붙고, 프로필의 한 값(`status`·`team_allowed`·`free_only`·`min_prize_krw`·`parallel_slots`)을 바꾸면 같은 안내문의 판단이 달라지는 것을 시험으로 고정했습니다.

## 5. 구조

```
data/                 profile.json · rules.json · history.json · calendar.json · notices/<id>/vN.md
corpus/               실제 공고·안내문 10건 + 정답표 + 채점기 (v3 검증용)
corpus_blind/         블라인드 실제 공고·안내문 6건 + 정답표 + 채점기 + blind_e2e.py (v4)
corpus_blind2/        블라인드2 실제 공고·안내문 6건 + 정답표 + 채점기 + blind2_e2e.py (v5)
gatekeeper/
  notices.py          원문 파서, 마감·지원금·제출물 사실 추출, 판 비교(diff)
  rules.py            하드 규칙 엔진 — 판정마다 원문 인용을 붙인다
  history.py          중복 판정 (3-gram 자카드 + 회차 구분)
  package.py          결과물 4종 생성
  tools.py            LangChain 도구 9개 (읽기 6 · 쓰기 3)
  policy.py           오프라인 정책 모델 (API 키 없이 재현)
  agent.py            create_deep_agent + interrupt_on + checkpointer
  run.py              이벤트 1건 실행·기록 (실행별 outbox 스냅숏)
runs/                 실행 기록 10건 (데모) + 실행별 outbox
tests/                단위·종단 시험 74개(v4 59 + v5 15) + 개인화 프로필 4개
docs/                 설명서 PDF(10쪽) · 실행기록.md · 제작-기록.md · CHANGELOG.md
verify.py             재현 검증 78개 항목 (v5.2)
build_docs.py         설명서 PDF 빌더
```

## 6. Deep Agents가 하는 일

`create_deep_agent(model, tools, system_prompt, interrupt_on={"commit_action": True}, checkpointer=...)`로
그래프를 만들고, **모델이 다음 도구를 고릅니다**.

- 사실 수집: `read_notice` → `check_rules` → `check_history` → `check_capacity`
- 개정 감지: `notice_changed` 이벤트에서는 `diff_notice`가 먼저
- 결과물: `package_application`
- 판단: `record_decision` (근거 인용 필수)
- 바깥 행동: `commit_action` ← **승인 인터럽트**

승인은 흉내가 아니라 **LangGraph의 `interrupt()`**입니다. 승인 전에는 도구가 실행되지 않고(모델이
호출해도 그래프가 멈춤), 승인 후 `Command(resume=...)`로 같은 스레드가 이어집니다.

## 7. 심사 기준 100점 대응

| 항목 | 배점 | 이 작품의 대응 | 확인 방법 |
|---|---|---|---|
| 실제 유용성 | 30 | 예제 사용자(김하늘)의 생활 안내문 10건 판정, 통과 시 신청서·체크리스트·메일·일정 4종 결과물 | `runs/01-arrive-n03-approve/`(+`outbox/`) |
| 판단 정확성 | 25 | 하드 규칙 7 + 필수 사실 4. 중복·해결 건에 개입하지 않음. 모든 판정에 원문 인용 + 줄 번호. 블라인드·블라인드2 실제 공고·안내문 50/50 | `runs/03·04·07·09`, `corpus_blind2/`, `tests/test_v5.py` |
| 작업 완수 | 20 | 자료 조회 → 결과물 생성 → 승인 → 발송·일정 등록까지 한 흐름으로 닫힘 | `runs/01`의 도구 7단계 |
| 개인화 | 15 | 프로필 한 값을 바꾸면 판단이 바뀜(재학생/지원금 기준/슬롯/유료 허용) | `runs/10`, `verify.py` personal-* |
| 통제·추적 | 10 | 승인 인터럽트, 거절 반영, 원문 인용 줄 번호, 기록 시점 규칙 가드, 경로 순회 차단, trace.jsonl + LangSmith 연동 | `runs/02`, `tests/test_v5.py`, `check_invariants` |

## 8. 라이브 모델로 돌리기

```bash
export GATEKEEPER_MODEL=anthropic:claude-sonnet-4-5   # 또는 openai:…, google_genai:…
export ANTHROPIC_API_KEY=...
python -m gatekeeper.run --kind notice_arrived --notice n03-moduidea-2027 --answer approve
```

도구·시스템 프롬프트(`gatekeeper/prompts.py`)·승인 게이트는 그대로이고 판단 주체만 LLM이 됩니다.
오프라인 정책 모델은 **대본 재생이 아니라** 도구 결과를 읽고 다음 행동을 고르는 결정적 정책입니다
(같은 입력 → 같은 판단, 채점 재현용). 자세한 차이는 `ARCHITECTURE.md` 5절.

## 9. LangSmith 추적

```bash
export LANGCHAIN_TRACING_V2=true
export LANGCHAIN_API_KEY=...
export LANGCHAIN_PROJECT=gatekeeper
```

LangChain 표준 환경변수라 도구 호출·판단·승인이 그대로 트레이스로 올라갑니다.
API 키가 없어도 `runs/<label>/trace.jsonl`에 같은 흐름이 남습니다.

## 10. 알려진 한계

- `commit_action`은 **샌드박스**입니다. 실제 메일 발송·캘린더 API가 아니라 `committed.json`에 기록합니다.
  승인 게이트 뒤에 실제 어댑터를 끼우는 구조이며, 데모에서 외부 계정을 건드리지 않기 위한 선택입니다.
- 하드 규칙은 문장 패턴으로 판정합니다. 같은 뜻을 전혀 다른 표현으로 쓴 안내문은 놓칠 수 있습니다
  (그래서 '확인 못 함 → HOLD'로 안전하게 넘깁니다).
- 중복 판정은 제목·주최 유사도 + 회차 비교입니다. 기관이 안내 이름을 완전히 바꾸면 놓칠 수 있습니다.
- 예제 안내문(`data/notices/`)은 가상의 기관명·수치로 재구성한 것이며, 실제 안내문·금액과 다를 수 있습니다
  (`data/notices/README.md`). 검증 코퍼스(`corpus*`)는 실제 공고·모집 안내문 원문입니다.

---

## English summary

**Gatekeeper** is a personal assistant for one person who receives a steady stream of everyday
life-admin notices — benefits and refunds, district-office and health-insurance notices, housing
and utility alerts, supporter programs, tryout and reservation notices. For each notice that
arrives in a watched folder it reads the original text, checks the user's hard rules
(student-only, team-required, paid entry, hardware track record, residence limits), compares
against past applications, and decides to **stay silent**, **ask one question**, or **prepare the
work**. When it proceeds, it produces a ready-to-use package (application draft, checklist, email
draft, schedule proposal) and stops at a LangGraph **human-approval interrupt** before anything
leaves the workspace. The demo user is a fictional person, **Haneul Kim** (a freelance product
designer in Mapo-gu, Seoul); the only real name is the submitter credit.

Everything runs offline with a deterministic policy model (`verify.py`: 78/78 PASS, blind corpora 26/26 + 24/24), and the same
tools and gates run with a real LLM when `GATEKEEPER_MODEL` and a provider key are set.
