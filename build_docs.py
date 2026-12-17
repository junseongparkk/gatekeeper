#!/usr/bin/env python3
"""10쪽 설명서를 만든다 → docs/Gatekeeper-설명서.pdf"""
from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageBreak,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parent
FONT_DIR = Path("/usr/share/fonts/pickle-hwp")
pdfmetrics.registerFont(TTFont("K", str(FONT_DIR / "NotoSansCJKkr-Regular.ttf")))
pdfmetrics.registerFont(TTFont("M", str(FONT_DIR / "NotoSansMonoCJKkr-Regular.ttf")))

INK = colors.HexColor("#141a21")
MUTED = colors.HexColor("#5b6773")
ACCENT = colors.HexColor("#1f6feb")
LINE = colors.HexColor("#d7dee6")
SOFT = colors.HexColor("#f4f7fb")
WARN = colors.HexColor("#b3261e")
GOOD = colors.HexColor("#1a7f37")

ss = getSampleStyleSheet()
body = ParagraphStyle("body", fontName="K", fontSize=9.6, leading=15.4, textColor=INK, alignment=TA_LEFT)
small = ParagraphStyle("small", parent=body, fontSize=8.3, leading=12.6, textColor=MUTED)
lead = ParagraphStyle("lead", parent=body, fontSize=11.4, leading=18.6)
h1 = ParagraphStyle("h1", parent=body, fontSize=19, leading=25, spaceAfter=2, textColor=INK)
h2 = ParagraphStyle("h2", parent=body, fontSize=12.6, leading=18, spaceBefore=6, spaceAfter=4, textColor=ACCENT)
h3 = ParagraphStyle("h3", parent=body, fontSize=10.2, leading=15, spaceBefore=4, spaceAfter=2)
mono = ParagraphStyle("mono", fontName="M", fontSize=8.1, leading=12.4, textColor=INK)
codebox = ParagraphStyle("codebox", fontName="M", fontSize=8.1, leading=12.6, textColor=colors.HexColor("#0b3d91"),
                         backColor=SOFT, borderPadding=(6, 8, 6, 8), spaceBefore=3, spaceAfter=6)
quote = ParagraphStyle("quote", parent=body, fontSize=9.0, leading=14, textColor=colors.HexColor("#0f3d2e"),
                       backColor=colors.HexColor("#eefaf1"), borderPadding=(6, 8, 6, 8))
cover_kicker = ParagraphStyle("cover_kicker", parent=body, fontSize=10, textColor=ACCENT, spaceAfter=6)
cover_title = ParagraphStyle("cover_title", parent=body, fontSize=30, leading=36)
cover_sub = ParagraphStyle("cover_sub", parent=body, fontSize=13, leading=21, textColor=MUTED)


def P(text: str, style=body) -> Paragraph:
    return Paragraph(text, style)


def code(text: str, style=codebox) -> Paragraph:
    """코드 블록: 줄바꿈을 <br/>로 바꾸고 HTML 특수문자를 이스케이프한다."""
    escaped = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                   .replace("\n", "<br/>").replace(" ", "&nbsp;"))
    return Paragraph(escaped, style)


cell = ParagraphStyle("cell", parent=body, fontSize=8.4, leading=12.3)


def table(rows, widths, header=True, zebra=True, align="LEFT"):
    rows = [[c if isinstance(c, Paragraph) else Paragraph(str(c), cell) for c in row] for row in rows]
    t = Table(rows, colWidths=widths, hAlign=align)
    style = [
        ("FONTNAME", (0, 0), (-1, -1), "K"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("LEADING", (0, 0), (-1, -1), 12.4),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
    ]
    if header:
        style += [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8f0fe")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0b3d91")),
            ("FONTNAME", (0, 0), (-1, 0), "K"),
        ]
    if zebra:
        for i in range(1 if header else 0, len(rows)):
            if i % 2 == 0:
                style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fafcfe")))
    t.setStyle(TableStyle(style))
    return t


def load_runs():
    out = []
    for d in sorted(p for p in (ROOT / "runs").iterdir() if p.is_dir() and p.name != "outbox"):
        r = json.loads((d / "record.json").read_text(encoding="utf-8"))
        dec = r["decision"] or {}
        out.append({
            "run": r["run_id"],
            "decision": dec.get("decision", "—"),
            "approval": r["approval"],
            "tools": r["tool_count"],
            "reason": dec.get("reason", "새 공고 없음"),
        })
    return out


def header_footer(canvas, doc):
    canvas.saveState()
    w, h = A4
    canvas.setStrokeColor(LINE)
    canvas.setLineWidth(0.5)
    canvas.line(20 * mm, h - 16 * mm, w - 20 * mm, h - 16 * mm)
    canvas.setFont("K", 7.4)
    canvas.setFillColor(MUTED)
    canvas.drawString(20 * mm, h - 14 * mm, "Gatekeeper — 2026 LangChain Personal Agent Hackathon")
    canvas.line(20 * mm, 14 * mm, w - 20 * mm, 14 * mm)
    canvas.setFont("K", 6.9)
    canvas.drawString(20 * mm, 10 * mm,
                      "Junseong Park · B.B.A. in Digital Management, Korea University (Class of 2026)")
    canvas.setFont("K", 7.4)
    canvas.drawRightString(w - 20 * mm, 10 * mm, f"10쪽 설명서 · {doc.page}")
    canvas.restoreState()


def build(out_path: Path) -> None:
    doc = BaseDocTemplate(str(out_path), pagesize=A4,
                          leftMargin=20 * mm, rightMargin=20 * mm,
                          topMargin=22 * mm, bottomMargin=20 * mm,
                          title="Gatekeeper — 10쪽 설명서", author="Junseong Park")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=header_footer)])
    S: list = []

    # ── 1쪽: 표지 ────────────────────────────────────────────────
    S += [Spacer(1, 40 * mm),
          P("2026 LANGCHAIN PERSONAL AGENT HACKATHON", cover_kicker),
          P("Gatekeeper", cover_title),
          Spacer(1, 4 * mm),
          P("공고를 대신 읽고, 낼 것만 남기는 퍼스널 에이전트", cover_sub),
          Spacer(1, 14 * mm),
          P("Junseong Park", ParagraphStyle("n", parent=body, fontSize=12.5)),
          P("B.B.A. in Digital Management, Korea University (Class of 2026)",
            ParagraphStyle("n2", parent=body, fontSize=10, textColor=MUTED)),
          Spacer(1, 3 * mm),
          P("1인 팀 · 2026-12-21 제출", small),
          Spacer(1, 18 * mm),
          table([["작품명", "Gatekeeper (게이트키퍼)"],
                 ["한 줄 소개", "공고가 도착하면 원문을 읽고, 사용자의 규칙과 과거 이력에 대조해 조용히 넘길지·물어볼지·바로 만들지를 정하는 에이전트"],
                 ["기반", "LangChain Deep Agents (create_deep_agent) · LangGraph interrupt 승인 게이트"],
                 ["재현", "python3 verify_654.py → PASS 66/66, FAIL 0 (API 키 불필요)"]],
                [26 * mm, doc.width - 26 * mm], header=False),
          Spacer(1, 6 * mm),
          P("이 설명서는 공고가 요구한 항목(작품명·팀명·문제와 사용 전후·Deep Agents가 수행한 단계·"
            "기존 자산과 새로 구현한 범위·알려진 한계)을 1쪽부터 10쪽까지 순서대로 담습니다.", small),
          PageBreak()]

    # ── 2쪽: 문제 ────────────────────────────────────────────────
    S += [P("1. 문제 — 한 사람의 시간이 새는 자리", h1),
          Spacer(1, 2 * mm),
          P("사용자(만 25세, 2026년 8월 졸업, 경남 창원 거주)는 하루에도 여러 건의 공모전·서포터즈·인턴 공고를 받습니다. "
            "그런데 그중 상당수는 <b>이미 자격이 없는 공고</b>입니다. 재학생 전용, 팀 필수, 유료, 실물 실적 요구, "
            "타 지역 거주자 한정. 사람이 매번 원문을 열어 확인하면 한 건에 5~10분이 들고, 놓치면 마감을 넘깁니다.", lead),
          Spacer(1, 4 * mm),
          P("실제로 이 사용자가 2026-12-13 ~ 12-17에 남긴 판단 기록", h3),
          table([["공고", "확인해야 했던 것", "결과"],
                 ["학생 전용 앱 해커톤", "재학생 전용인가", "제외 — 2026년 8월 졸업"],
                 ["팀 3~6인 해커톤", "1인 참가가 되는가", "제외 — 팀 필수"],
                 ["출품료 2만 원 어워드", "무료인가", "제외 — 유료"],
                 ["이미 낸 대회 재공지", "같은 대회인가", "제외 — 중복"],
                 ["상금 TBD 해커톤", "상금이 확정됐는가", "보류 — 확정 전 제작 안 함"],
                 ["집계 사이트에만 있는 공고", "주최 공식 원문이 있는가", "보류 — 허위·오류 이력"]],
                [52 * mm, 52 * mm, doc.width - 104 * mm]),
          Spacer(1, 5 * mm),
          P("이 확인은 <b>판단</b>이 아니라 <b>조회</b>입니다. 원문에 답이 적혀 있는데 사람이 매번 찾고 있는 것입니다. "
            "그래서 조회와 판단을 나눠, 조회는 기계가 정확하게 하고 판단은 규칙으로 고정했습니다.", body),
          Spacer(1, 4 * mm),
          P("사용 전 → 사용 후", h3),
          table([["사용 전", "사용 후"],
                 ["공고마다 원문을 열어 자격·마감·상금·팀 여부를 눈으로 확인 (건당 5~10분)",
                  "파일이 도착할 때만 깨어나 확인. 조건 미달이면 한 줄만 남기고 아무것도 만들지 않음"],
                 ["마감이 다가와서야 급하게 지원서를 씀",
                  "통과한 공고는 지원서 초안·체크리스트·메일 초안·일정 제안이 이미 만들어져 있음"],
                 ["이미 낸 대회에 다시 지원할 위험", "과거 이력과 대조해 중복이면 조용히 넘김"],
                 ["메일 발송·일정 등록을 실수로 자동 실행", "바깥으로 나가는 행동은 승인 인터레스트를 통과해야 실행"]],
                [doc.width / 2, doc.width / 2]),
          Spacer(1, 5 * mm),
          P("왜 이 문제를 골랐는가", h3),
          P("이 사용자는 동시에 4개의 지원 트랙을 돌립니다. 트랙이 4개가 되면 확인해야 하는 공고도 4배가 되고, "
            "확인에 쓰는 시간이 실제 제작 시간을 잡아먹습니다. 공고 1건을 확인하는 데 5분이면 10건에 50분, "
            "한 달이면 하루치 작업이 통째로 사라집니다. 게다가 사람이 놓치는 것은 대개 "
            "<b>자격이 안 되는 공고를 붙잡고 있는 시간</b>입니다.", body),
          PageBreak()]

    # ── 3쪽: 개요 ────────────────────────────────────────────────
    S += [P("2. 작품 개요 — 한 번의 이벤트, 일곱 번의 도구 호출", h1),
          Spacer(1, 2 * mm),
          P("공고 파일이 감시 폴더에 도착하면 에이전트가 깨어납니다. 실시간 연동과 로컬 이벤트 재생을 모두 인정하는 "
            "공고 규정에 따라, 이 작품은 <b>로컬 이벤트 재생</b>으로 동작합니다(같은 입력을 몇 번이든 재현 가능).", lead),
          Spacer(1, 3 * mm),
          table([["① 이벤트", "공고 파일이 감시 폴더에 도착한다 — notice_arrived / notice_changed / check_tick"],
                 ["② 사실 수집", "read_notice → check_rules → check_history → check_capacity (개정이면 diff_notice가 먼저)"],
                 ["③ 판단", "SILENCE면 record_decision만 남기고 끝 / HOLD면 질문 하나 / ACTION이면 다음 단계"],
                 ["④ 결과물", "package_application — 지원서 초안·체크리스트·메일 초안·일정 제안"],
                 ["⑤ 승인", "commit_action은 승인 인터레스트를 통과해야 실행 — 승인 / 거절 / 대기"],
                 ["⑥ 기록", "trace.jsonl · decision.json · record.json (LangSmith 연동 가능)"]],
                [24 * mm, doc.width - 24 * mm], header=False),
          Spacer(1, 3 * mm),
          P("최소 구현 범위 대응", h3),
          table([["공고 요구", "이 작품에서"],
                 ["사용자 — 대상·목표·선호", "data/profile.json: 졸업 상태, 목표 3개, 무료만·최소 상금·팀 불가·슬롯 4"],
                 ["입력 — 이벤트 하나 이상", "notice_arrived / notice_changed / check_tick 세 종류(로컬 재생)"],
                 ["판단 — Deep Agents + 읽기 도구", "create_deep_agent + 읽기 도구 6개(원문·판 비교·규칙·이력·여력·목록)"],
                 ["결과 — 바로 쓸 수 있는 결과", "지원서 초안·체크리스트·메일 초안·일정 제안 4종"],
                 ["통제 — 개입 이유 없으면 아무것도 안 함", "SILENCE면 도구 0~6회로 끝, 결과물 0개. 외부 행동은 승인 후"],
                 ["기록 — 입력·근거·도구·행동", "trace.jsonl + decision.json + record.json, LangSmith 연동"]],
                [58 * mm, doc.width - 58 * mm]),
          PageBreak()]

    # ── 4쪽: 판단 설계 ───────────────────────────────────────────
    S += [P("3. 판단 설계 — 사실과 판단을 분리한다", h1),
          Spacer(1, 2 * mm),
          P("LLM에게 \"자격에 맞는지 판단해 줘\"라고 하면 그럴듯한 답이 나오지만, 틀렸을 때 확인할 방법이 없습니다. "
            "그래서 <b>사실 층</b>(원문에서 문장을 잘라 오고 날짜·금액·유사도를 계산)과 "
            "<b>판단 층</b>(사실을 읽고 결정)을 나눴습니다.", lead),
          Spacer(1, 3 * mm),
          P("하드 규칙 7개 (data/rules.json)", h3),
          table([["규칙", "판정", "왜"],
                 ["학생·재학생 전용", "SILENCE", "2026년 8월 졸업 — 학생 신분이 아니다"],
                 ["팀 구성 필수", "SILENCE", "1인 단독 제작·제출만 한다"],
                 ["참가비·출품료", "SILENCE", "무료 공모만 응모한다"],
                 ["전문가·경력자 대상", "HOLD", "일반인 허용 여부가 원문에 불명확 — 사용자 판단"],
                 ["실물·장비 실적(TRL 7~9)", "SILENCE", "보유 장비·실물 제작 실적이 없다"],
                 ["AI 사용 금지", "HOLD", "AI 활용이 작품 제작의 전제 — 사용자 판단"],
                 ["거주지 제한", "SILENCE", "경남 창원 거주"]],
                [46 * mm, 20 * mm, doc.width - 66 * mm]),
          Spacer(1, 3 * mm),
          P("필수 사실 4개 — <b>확인하지 못하면 HOLD</b>", h3),
          P("마감 시각 · 참가 자격 · 상금/보상 · 주최 공식 원문. \"모르면 통과\"가 아니라 <b>\"모르면 멈춤\"</b>입니다. "
            "2026-12-13에 집계 사이트에만 있는 공고에 속은 이력(허위·오류 5건 확인)이 이 설계의 근거입니다.", body),
          Spacer(1, 3 * mm),
          P("오탐을 줄이는 장치", h3),
          table([["위험", "처리"],
                 ["`참가비: 무료`가 유료로 오인", "예외어(무료, (?&lt;!\\d)0원, 참가비는 없습니다)를 함께 본다"],
                 ["`20,000원`이 `0원`을 포함해 무료로 오인", "숫자 뒤 0원만 인정하는 정규식 — 시험으로 고정"],
                 ["`개인 또는 팀`이 팀 필수로 오인", "같은 줄에 예외어가 있으면 규칙 미적용"],
                 ["`팀은 2~4인` 같은 범위 표기", "re: 정규식 패턴으로 숫자 범위 인식"]],
                [62 * mm, doc.width - 62 * mm]),
          PageBreak()]

    # ── 5쪽: 근거 인용 ───────────────────────────────────────────
    S += [P("4. 모든 판단에는 원문 문장이 붙는다", h1),
          Spacer(1, 2 * mm),
          P("규칙 엔진은 판정을 만들 때 <b>원문의 한 줄을 그대로 잘라</b> 근거로 붙입니다. 만들어 낼 수가 없습니다. "
            "그리고 에이전트가 판단을 기록할 때 인용이 원문에 없으면, 도구가 <b>UNVERIFIED</b>로 돌려보내고 "
            "판단을 HOLD로 내립니다.", lead),
          Spacer(1, 3 * mm),
          P("검증 코드 (gatekeeper/rules.py)", h3),
          code("""def quote_in(notice, quote):
    q = norm(quote)
    return q in norm(notice.body)"""),
          Spacer(1, 2 * mm),
          P("실제 기록에서 — 근거가 붙은 판단", h3),
          P("SILENCE · 재학생 전용<br/>"
            "<font name='M' size='8.2'>인용: “- <b>재학생 전용</b>: 2027년 2월 기준 학부·대학원 <b>재학생만</b> 참가할 수 있습니다.”</font>", quote),
          Spacer(1, 1.5 * mm),
          P("SILENCE · 중복<br/>"
            "<font name='M' size='8.2'>이유: 이미 'ZENprep 2027 Global Challenge'(제출 완료)로 낸 대회다</font>", quote),
          Spacer(1, 1.5 * mm),
          P("HOLD · 상금 미정<br/>"
            "<font name='M' size='8.2'>인용: “- 상금·크레딧: <b>TBD</b> (확정되는 대로 안내)”</font>", quote),
          Spacer(1, 3 * mm),
          P("인용을 지어내면 어떻게 되는가", h3),
          P("시험 <font name='M'>tests/test_agent.py::test_fabricated_quote_is_rejected</font> 는 원문에 없는 문장"
            "(“누구나 참가할 수 있고 상금은 1억 원입니다”)을 근거로 ACTION을 요청합니다. 결과는 다음과 같습니다.", body),
          code("""{"status": "UNVERIFIED", "decision": "HOLD",
 "requested_decision": "ACTION"}"""),
          P("판단 기록의 실제 모습 (runs/01-arrive-n03-approve/decision.json)", h3),
          code("""{
  "status": "VERIFIED",
  "decision": "ACTION",
  "requested_decision": "ACTION",
  "reason": "하드 규칙·과거 이력·자격·마감·상금·공식 출처를 모두 확인했고 낼 가치가 있다",
  "evidence_quote": "- 참가 접수: 2026-12-20 ~ 2027-01-30 18:00 (KST)",
  "notice_id": "n03-moduidea-2027",
  "recorded_at": "2026-12-17T11:00:12+09:00"
}"""),
          Spacer(1, 2 * mm),
          P("이 장치 덕분에 \"모델이 그럴듯하게 거절한\" 경우와 \"원문을 실제로 읽고 거절한\" 경우를 구분할 수 있습니다. "
            "심사에서 재현할 때도 같은 구분이 그대로 남습니다. 판단의 방향(수용/거절)이 아니라 "
            "<b>근거의 실재</b>를 검사하기 때문에, 규칙을 고쳐도 이 검사는 그대로 유효합니다.", body),
          PageBreak()]

    # ── 6쪽: 변화·중복 ───────────────────────────────────────────
    S += [P("5. 중요한 변화에는 반응하고, 아니면 가만히 있는다", h1),
          Spacer(1, 2 * mm),
          P("공고는 고쳐집니다. 마감이 밀리고, 상금이 확정되고, 자격이 좁아집니다. 에이전트는 같은 공고가 다시 도착하면 "
            "먼저 <font name='M'>diff_notice</font>로 <b>무엇이 바뀌었는지</b>만 봅니다.", lead),
          Spacer(1, 2 * mm),
          table([["바뀐 것", "material", "에이전트의 행동"],
                 ["마감·시상·자격·제출물·참가비·접수 기간·제목", "예", "규칙·이력을 다시 돌려 판단을 바꾼다"],
                 ["문의처·전화번호 같은 것", "아니오", "아무것도 하지 않는다(SILENCE)"],
                 ["이전 판이 없음", "—", "변화 판단 없이 새 공고로 처리"]],
                [62 * mm, 20 * mm, doc.width - 82 * mm]),
          Spacer(1, 3 * mm),
          P("실제 장면 (실행 기록 05 → 06)", h3),
          table([["실행", "이벤트", "판단", "이유"],
                 ["05-arrive-n07-prize-tbd", "notice_arrived (v1)", "HOLD", "상금이 미정이라 기대값 판단이 서지 않는다"],
                 ["06-change-n07-prize-confirmed", "notice_changed (v1→v2)", "ACTION", "시상 필드가 material로 바뀌어 재판단, 승인 후 발송·일정 등록"]],
                [52 * mm, 38 * mm, 16 * mm, doc.width - 106 * mm]),
          Spacer(1, 4 * mm),
          P("중복 판정 — 회차를 구분한다", h2),
          P("제목 유사도만 쓰면 `데이콘 월간 해커톤 1월`과 `2월`을 같은 대회로 오판합니다. 그래서 제목에서 회차를 뽑아 비교합니다.", body),
          table([["공고", "가장 가까운 이력", "유사도", "회차", "판정"],
                 ["ZENprep 2027 Global Challenge", "ZENprep 2027", "1.000", "2027 = 2027", "중복 → SILENCE"],
                 ["데이콘 월간 해커톤 (2027년 2월)", "데이콘 월간 (2027-01)", "0.72", "2027-01 ≠ 2027-02", "다른 회차 → ACTION"],
                 ["모두의 아이디어 2027", "—", "0.06", "—", "중복 아님"]],
                [58 * mm, 46 * mm, 16 * mm, 30 * mm, doc.width - 150 * mm]),
          Spacer(1, 3 * mm),
          P("문자 3-gram 자카드 유사도 ≥ 0.55를 후보로 보고, 회차가 다르면 중복에서 뺍니다. "
            "회차 표기(`2027년 2월`, `V1`, `2027`)를 못 찾으면 보수적으로 같은 대회로 봅니다.", small),
          Spacer(1, 4 * mm),
          P("개정이 왔을 때의 재판단 순서", h3),
          table([["1", "diff_notice로 바뀐 필드를 본다"],
                 ["2", "material이 하나도 없으면 SILENCE — 여기서 끝난다(도구 6회, 결과물 0개)"],
                 ["3", "material이 있으면 check_rules·check_history를 다시 돌린다(이전 판정을 재사용하지 않는다)"],
                 ["4", "판정이 바뀌면 record_decision에 새 판과 새 인용을 남긴다"]],
                [10 * mm, doc.width - 10 * mm], header=False),
          Spacer(1, 3 * mm),
          P("이전 판정을 재사용하지 않는 이유는, 개정이 <b>자격을 좁히는</b> 방향일 수 있기 때문입니다. "
            "마감이 밀렸다는 이유로 다시 열었다가 자격이 재학생 전용으로 바뀐 것을 놓치면, "
            "사용자는 자격이 없는 공고에 시간을 씁니다.", body),
          PageBreak()]

    # ── 7쪽: 결과물·승인 ─────────────────────────────────────────
    S += [P("6. 결과물과 승인 — 바깥으로 나가는 것은 사람이 정한다", h1),
          Spacer(1, 2 * mm),
          P("ACTION이면 네 개의 파일을 만듭니다. 전부 <b>바로 제출 직전까지 쓸 수 있는 형태</b>입니다.", lead),
          table([["파일", "내용"],
                 ["지원서-초안.md", "프로필로 채운 기본 정보 + 지원 동기 초안 + 제출물 목록"],
                 ["체크리스트.md", "마감·시상·문의처, 제출물 체크박스, 판단 요약(걸린 조건·남은 시간·슬롯)"],
                 ["제출-메일.txt", "문의처로 보낼 메일 초안 — 보내지는 않는다"],
                 ["일정-제안.json", "마감 전에 잡을 작업 블록 2건 — 승인하면 일정에 넣는다"]],
                [40 * mm, doc.width - 40 * mm]),
          Spacer(1, 4 * mm),
          P("승인은 흉내가 아니라 LangGraph 인터레스트다", h2),
          code("""agent = create_deep_agent(
    model=..., tools=ALL_TOOLS, system_prompt=SYSTEM_PROMPT,
    interrupt_on={"commit_action": True},   # 바깥으로 나가는 도구만
    checkpointer=InMemorySaver(),
)

# 모델이 commit_action을 부르면 그래프가 멈춘다 → __interrupt__
# 승인하면 같은 thread_id로 이어서 실행
agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), config=cfg)"""),
          Spacer(1, 2 * mm),
          table([["상황", "기록에 남는 것", "결과"],
                 ["승인", "approval=approved, 도구 7회", "committed.json 생성(샌드박스 기록)"],
                 ["거절", "approval=rejected, 도구 6회", "초안 4개는 남고, committed.json 없음"],
                 ["응답 없음", "approval=pending", "초안 4개는 남고, 실행은 대기"]],
                [30 * mm, 52 * mm, doc.width - 82 * mm]),
          Spacer(1, 3 * mm),
          P("승인 게이트는 파일 플래그를 손으로 고치는 방식이 아닙니다. 상태는 LangGraph 체크포인터가 들고 있고, "
            "승인 전에는 도구가 실행되지 않습니다. 모델이 같은 도구를 다시 불러도 마찬가지입니다.", body),
          Spacer(1, 3 * mm),
          P("결과물 실제 출력 (runs/outbox/n03-moduidea-2027/체크리스트.md)", h3),
          code("""# 모두의 아이디어 2027 — 제출 체크리스트
- 마감: 2027-01-30 18:00 (KST)
- 마감 근거: 참가 접수: 2026-12-20 ~ 2027-01-30 18:00 (KST)
- 시상: 대상 1건: 1,000만 원 / 최우수 3건: 각 300만 원 ...
## 제출물
- [ ] 아이디어 설명서 3쪽 이내 (A4)
- [ ] 스케치 또는 도면 1장
## 판단 요약
- 판단: ACTION / 걸린 하드 규칙 없음
- 남은 시간: 1063.0시간 · 동시 진행 슬롯: 2/4 사용 중"""),
          PageBreak()]

    # ── 8쪽: 개인화 ──────────────────────────────────────────────
    S += [P("7. 개인화 — 프로필 한 줄이 판단을 바꾼다", h1),
          Spacer(1, 2 * mm),
          P("같은 공고라도 사람에 따라 답이 다릅니다. 이 작품은 그 차이를 <b>규칙의 적용 여부</b>와 "
            "<b>사용자 값</b>으로 나눠 계산합니다.", lead),
          Spacer(1, 3 * mm),
          table([["바꾼 값", "같은 공고", "판단 변화", "근거"],
                 ["status: graduated → student", "n01 학생 전용 앱 해커톤", "SILENCE → <b>ACTION</b>", "학생 전용 규칙이 적용되지 않음"],
                 ["team_allowed: false → true", "n01 학생 전용 앱 해커톤", "팀 필수 규칙 해제", "예외 '개인 또는 팀' 인식"],
                 ["min_prize_krw: 30만 → 5,000만", "n03 모두의 아이디어(최대 1,000만)", "ACTION → <b>HOLD</b>", "최대 상금이 기준 미달"],
                 ["parallel_slots: 4 → 2 (모두 사용 중)", "n03 모두의 아이디어", "ACTION → <b>HOLD</b>", "동시 진행 슬롯 없음"]],
                [46 * mm, 44 * mm, 28 * mm, doc.width - 118 * mm]),
          Spacer(1, 4 * mm),
          P("이 변화는 문서상 주장이 아니라 실행 기록으로 남습니다.", body),
          table([["프로필", "실행 기록", "판단"],
                 ["data/profile.json (졸업·팀 불가·슬롯 2/4)", "runs/03-arrive-n01-student-only", "SILENCE"],
                 ["tests/fixtures/profile-student.json (재학·팀 가능)", "runs/10-personal-n01-student", "ACTION → 승인 → 발송"],
                 ["tests/fixtures/profile-strict-prize.json (최소 5,000만)", "verify_654.py personal-strict-prize", "HOLD"],
                 ["tests/fixtures/profile-full-slots.json (슬롯 2/2)", "verify_654.py personal-full-slots", "HOLD"]],
                [68 * mm, 58 * mm, doc.width - 126 * mm]),
          Spacer(1, 4 * mm),
          P("값이 바뀌면 판단이 바뀌는 지점은 코드에 세 군데뿐입니다.", h3),
          P("① 규칙 적용 여부(<font name='M'>_rule_applies</font>: 졸업/재학, 팀 허용, 무료 전용)  "
            "② 최소 상금 기준(<font name='M'>min_prize_krw</font>)  ③ 여력(<font name='M'>parallel_slots</font> − 진행 중 작업). "
            "나머지 규칙은 사람이 바뀌어도 그대로입니다.", body),
          Spacer(1, 4 * mm),
          P("개인화하지 않은 것 — 일부러 남긴 경계", h3),
          P("거주지·국적·학력은 프로필 값이 아니라 <b>원문의 제한 문구</b>로만 판단합니다. "
            "사용자가 이사하거나 진학하면 프로필만 고치면 되지만, 그 값을 근거로 '이 공고는 괜찮다'고 "
            "스스로 추론하지는 않습니다. 자격 판단의 근거는 언제나 공고 원문이어야 하기 때문입니다. "
            "프로필은 '이 사람에게 규칙을 적용할지'만 정합니다.", body),
          Spacer(1, 3 * mm),
          P("같은 원칙이 결과물에도 적용됩니다. 지원서 초안은 프로필 값으로 채우지만, "
            "공고가 요구하는 형식(쪽수·분량·제출처)은 원문에서 읽어 체크리스트에 옮깁니다.", body),
          PageBreak()]

    # ── 9쪽: 재현 검증 ───────────────────────────────────────────
    runs = load_runs()
    rows = [["#", "실행 기록", "판단", "승인", "도구", "남긴 이유"]]
    for i, r in enumerate(runs, 1):
        rows.append([str(i), r["run"], r["decision"], r["approval"], str(r["tools"]), r["reason"][:60]])
    S += [P("8. 재현 검증 — 같은 입력이면 같은 판단", h1),
          Spacer(1, 2 * mm),
          P("심사는 제출본 평가와 <b>수상 후보 재현 검증</b>으로 진행됩니다. 그래서 이 작품은 판단 시각까지 고정해 "
            "다시 돌릴 수 있게 만들었습니다.", lead),
          code("""$ python3 verify_654.py
PASS  —  66/66 통과, 실패 0건"""),
          P("검증은 세 층입니다.", h3),
          table([["층", "내용", "개수"],
                 ["단위·종단 시험", "규칙·파서·판 비교·중복·도구·승인·근거 검증", "33"],
                 ["시나리오 검증", "17개 시나리오 × (판단·승인·도구·결과물·불변식)", "65"],
                 ["결정성", "같은 입력 → 같은 호출 순서·같은 이유", "1"]],
                [34 * mm, doc.width - 54 * mm, 16 * mm]),
          Spacer(1, 3 * mm),
          P("불변식 4개", h3),
          P("① 승인 없이 <font name='M'>commit_action</font>이 실행되지 않았다  "
            "② 모든 판단의 인용이 원문에 있다  "
            "③ <font name='M'>trace.jsonl</font> 줄 수 = 도구 호출 수  "
            "④ ACTION·승인이면 <font name='M'>committed.json</font>이 있고, SILENCE·HOLD면 결과물이 없다", body),
          Spacer(1, 3 * mm),
          P("실행 기록 10건 (runs/)", h3)]
    S.append(table(rows, [8 * mm, 50 * mm, 18 * mm, 16 * mm, 10 * mm, doc.width - 102 * mm]))
    S.append(PageBreak())

    # ── 10쪽: Deep Agents 단계·기존 자산·한계 ───────────────────
    S += [P("9. Deep Agents가 수행한 단계, 기존 자산, 한계", h1),
          Spacer(1, 2 * mm),
          P("Deep Agents가 수행한 단계", h3),
          table([["단계", "도구", "무엇을 하는가"],
                 ["읽기", "read_notice · diff_notice", "원문 전체와 판 차이를 읽는다"],
                 ["확인", "check_rules · check_history · check_capacity", "규칙·이력·여력을 사실로 받는다"],
                 ["판단", "record_decision", "이유와 원문 인용을 붙여 기록한다(인용 검증 통과 필수)"],
                 ["만들기", "package_application", "결과물 4종을 outbox에 쓴다"],
                 ["행동", "commit_action", "승인 인터레스트를 통과한 뒤에만 실행된다"]],
                [22 * mm, 58 * mm, doc.width - 80 * mm]),
          Spacer(1, 3 * mm),
          P("기존 자산과 새로 구현한 범위", h3),
          P("기존 자산: LangChain <font name='M'>deepagents</font>의 <font name='M'>create_deep_agent</font>, "
            "LangGraph의 <font name='M'>interrupt</font>·체크포인터, LangChain 도구 규격(<font name='M'>@tool</font>)."
            " 이 작품은 그 위에 <b>도메인 로직</b>을 새로 구현했습니다.", body),
          table([["새로 구현", "설명"],
                 ["원문 파서·사실 추출", "마감(범위 표기 포함)·시상·제출물·문의처·참가비를 원문에서 뽑고 인용을 보존"],
                 ["하드 규칙 엔진", "7개 규칙 + 예외어 + 정규식 + 적용 여부(개인화)"],
                 ["필수 사실 4개", "확인 못 하면 HOLD — '모르면 멈춤' 원칙"],
                 ["판 비교(diff)", "material 필드를 정의해 '개입할 이유'를 계산"],
                 ["중복 판정", "3-gram 자카드 + 회차 비교 — 같은 시리즈 다른 회차를 구분"],
                 ["결과물 생성기", "지원서·체크리스트·메일·일정 4종"],
                 ["정책 모델·검증", "API 키 없이 재현하는 결정적 정책, 66개 재현 검증"]],
                [40 * mm, doc.width - 40 * mm]),
          Spacer(1, 3 * mm),
          P("알려진 한계", h3),
          P("① <font name='M'>commit_action</font>은 샌드박스입니다 — 실제 메일·캘린더 API가 아니라 기록 파일입니다. "
            "승인 게이트 뒤에 어댑터를 끼우는 구조이며, 데모에서 외부 계정을 건드리지 않기 위한 선택입니다.<br/>"
            "② 규칙은 문장 패턴 기반입니다. 같은 뜻을 전혀 다른 표현으로 쓴 공고는 놓칠 수 있어 HOLD로 안전하게 넘깁니다.<br/>"
            "③ 중복 판정은 제목·주최 유사도 중심이라, 기관이 이름을 완전히 바꾸면 놓칠 수 있습니다.<br/>"
            "④ 예제 공고는 실제 공고 요지를 재구성한 것이며 수치·기한은 실제와 다를 수 있습니다.<br/>"
            "⑤ 오프라인 정책 모델은 판단 문안을 코드로 만듭니다. 문장의 자연스러움은 라이브 LLM이 더 낫습니다.", body),
          Spacer(1, 3 * mm),
          P("AI 사용 고지", h3),
          P("코드·문서·예제 데이터는 AI 에이전트(Pickle for iPhone)가 설계·작성했고, 사용자가 요구사항과 규칙을 정하고 "
            "검토했습니다. 외부 이미지·폰트를 쓰지 않았고(본문 폰트 Noto Sans CJK, OFL), 전문은 "
            "<font name='M'>docs/AI-사용기록.md</font>에 있습니다.", small)]

    doc.build(S)


if __name__ == "__main__":
    out = ROOT / "docs" / "Gatekeeper-설명서.pdf"
    out.parent.mkdir(exist_ok=True)
    build(out)
    import re
    raw = out.read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page(?![s])", raw))
    print(f"{out} · {pages} pages · {out.stat().st_size/1024:.0f} KB")
