# AI 사용 기록

> 2026 LangChain Personal Agent Hackathon 제출물 · Junseong Park · B.B.A. in Digital Management, Korea University (Class of 2026)

## 누가 무엇을 했는가

| 단계 | 사람(박준성) | AI 에이전트(Pickle for iPhone) |
|---|---|---|
| 문제 정의 | 실제로 겪은 문제를 말함: 하루에도 여러 공고가 오고, 대부분은 재학생 전용·유료·팀 필수·이미 낸 대회 | 그 진술을 규칙과 판단 흐름으로 옮김 |
| 규칙 | 2026-12-15 "팀 필요한거는 ㄴㄴ", 무료만, 졸업자 기준, 상금 기준 등 | 규칙 7개 + 필수 사실 4개로 구조화 |
| 설계 | "일감찾아서 트랙 풀가동", "슬롯 4개", "제출해줘" 등 운영 방식 | 게이트 3단(SILENCE·HOLD·ACTION), 승인 인터레스트 구조 설계 |
| 구현 | 방향 승인·검토 | 코드·시험·문서·예제 데이터 작성 |
| 제출 | 본인 계정으로 AIFactory·Luma 등록, 영상 업로드 | 초안·패키징까지 |

## AI가 작성한 범위

- `gatekeeper/` 패키지 전체(파서·규칙 엔진·중복 판정·결과물 생성·도구·정책 모델·에이전트·실행기)
- `tests/`, `verify_654.py`
- `data/` 예제 데이터(실제 공고 요지를 재구성)
- README·ARCHITECTURE·설명서·영상 자막

## 사람이 확인한 것

- 규칙이 본인의 실제 기준과 맞는지
- 공고 판단 결과가 납득 가능한지(10건 실행 기록)
- 저작권·초상권 문제가 없는지(외부 이미지·폰트 미사용, 폰트는 OFL)

## 사용 도구

- LangChain `deepagents` 0.7.49, `langchain` 1.6.0, `langgraph` 1.3.3
- Python 3.12, 표준 라이브러리 `unittest`
- 문서: `reportlab`(OFL 폰트 Noto Sans CJK), 영상: `ffmpeg` + `Pillow`

## 정직하게 밝히는 것

- `commit_action`은 **샌드박스**입니다. 실제 메일·캘린더에 쓰지 않고 `committed.json`에 기록합니다.
- 예제 공고의 수치·기한은 데모 재현을 위해 고정한 값이며 실제 공고와 다를 수 있습니다.
- 오프라인 정책 모델은 판단 문장을 코드로 만듭니다. 문안의 자연스러움은 라이브 LLM이 더 낫습니다.
