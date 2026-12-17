#!/usr/bin/env python3
"""3분 데모 영상 — 실제 실행 기록을 그대로 화면에 옮겨 만든다.

    python3 build_video.py            # docs/Gatekeeper-demo.mp4
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
OUT = ROOT / "docs" / "Gatekeeper-demo.mp4"

W, H = 1280, 720
FPS = 12
MONO = "/usr/share/fonts/pickle-hwp/NotoSansMonoCJKkr-Regular.ttf"
SANS = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"

BG_DARK = (14, 17, 22)
BG_LIGHT = (247, 249, 252)
INK_LIGHT = (232, 238, 246)
MUTED_DARK = (150, 163, 178)
ACCENT = (99, 160, 255)
GREEN = (126, 217, 160)
RED = (255, 138, 128)
AMBER = (255, 202, 120)
INK = (20, 26, 33)
MUTED = (91, 103, 115)

CREDIT = "Junseong Park · B.B.A. in Digital Management, Korea University (Class of 2026)"


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def text(d: ImageDraw.ImageDraw, xy, s: str, f, fill, spacing=1.35):
    x, y = xy
    for line in s.split("\n"):
        d.text((x, y), line, font=f, fill=fill)
        y += int(f.size * spacing)
    return y


def wrap(s: str, f: ImageFont.FreeTypeFont, width: int) -> str:
    words = s.split(" ")
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if f.getlength(trial) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return "\n".join(lines)


class Scene:
    def __init__(self, name: str, seconds: float):
        self.name = name
        self.seconds = seconds


def load_run(run_id: str) -> dict:
    return json.loads((RUNS / run_id / "record.json").read_text(encoding="utf-8"))


def base_frame(dark: bool) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG_DARK if dark else BG_LIGHT)
    d = ImageDraw.Draw(img)
    return img, d


def footer(d: ImageDraw.ImageDraw, dark: bool, page: str = ""):
    d.text((64, H - 44), CREDIT, font=font(SANS, 15), fill=MUTED_DARK if dark else MUTED)
    if page:
        f = font(SANS, 15)
        d.text((W - 64 - f.getlength(page), H - 44), page, font=f, fill=MUTED_DARK if dark else MUTED)


def terminal(img: Image.Image, d: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, title: str):
    d.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=(20, 24, 31), outline=(42, 50, 62), width=1)
    d.rounded_rectangle([x, y, x + w, y + 44], radius=14, fill=(28, 33, 42))
    d.rectangle([x, y + 30, x + w, y + 44], fill=(28, 33, 42))
    for i, col in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([x + 18 + i * 22, y + 16, x + 32 + i * 22, y + 30], fill=col)
    d.text((x + 96, y + 12), title, font=font(MONO, 16), fill=MUTED_DARK)


def term_lines(d, x, y, lines, width_chars=None):
    fm = font(MONO, 17)
    fk = font(SANS, 17)
    yy = y
    for kind, s in lines:
        f = fm if kind != "ko" else fk
        color = {"cmd": ACCENT, "ok": GREEN, "warn": AMBER, "no": RED, "dim": MUTED_DARK}.get(kind, INK_LIGHT)
        d.text((x, yy), s, font=f, fill=color)
        yy += 27
    return yy


class Video:
    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.frame = 0
        self.manifest = []

    def emit(self, img: Image.Image, seconds: float, caption: str = "", note: str = ""):
        n = max(1, int(round(seconds * FPS)))
        for _ in range(n):
            img.save(self.tmp / f"{self.frame:05d}.png")
            self.frame += 1
        self.manifest.append({"frame": self.frame, "seconds": seconds, "caption": caption, "note": note})

    # ---------- 장면들 ----------
    def title(self):
        img, d = base_frame(False)
        d.rectangle([0, 0, 14, H], fill=(31, 111, 235))
        d.text((90, 200), "2026 LANGCHAIN PERSONAL AGENT HACKATHON", font=font(SANS, 20), fill=ACCENT)
        d.text((90, 244), "Gatekeeper", font=font(SANS, 78), fill=INK)
        d.text((90, 350), "공고를 대신 읽고, 낼 것만 남기는 퍼스널 에이전트", font=font(SANS, 30), fill=(60, 72, 84))
        d.line([90, 420, 620, 420], fill=(215, 222, 230), width=2)
        d.text((90, 442), CREDIT, font=font(SANS, 18), fill=MUTED)
        d.text((90, 476), "Deep Agents · LangGraph 승인 인터레스트 · API 키 없이 재현 (66/66 PASS)",
               font=font(SANS, 18), fill=MUTED)
        footer(d, False, "1 / 10")
        self.emit(img, 6, "표지")

    def problem(self):
        img, d = base_frame(False)
        d.text((90, 80), "문제 — 사람이 매번 원문을 여는 시간", font=font(SANS, 40), fill=INK)
        d.text((90, 150), "공고 10건 중 대부분은 애초에 자격이 없다.", font=font(SANS, 24), fill=(60, 72, 84))
        items = [
            ("재학생 전용", "2026년 8월 졸업 — 해당 없음"),
            ("팀 3~6인 필수", "1인 단독 제출만 한다"),
            ("출품료 2만 원", "무료 공모만 응모"),
            ("이미 낸 대회", "같은 대회에 두 번 낼 수 없음"),
            ("상금 TBD", "확정 전에는 만들지 않는다"),
            ("집계 사이트에만 있는 공고", "허위·오류 이력 5건"),
        ]
        y = 210
        for i, (a, b) in enumerate(items):
            d.rounded_rectangle([90, y, 680, y + 56], radius=10, fill=(255, 255, 255), outline=(222, 229, 237))
            d.text((112, y + 15), a, font=font(SANS, 21), fill=INK)
            d.text((360, y + 16), b, font=font(SANS, 18), fill=MUTED)
            y += 66
        d.rounded_rectangle([740, 210, 1190, 600], radius=14, fill=(237, 243, 251), outline=(206, 220, 238))
        d.text((770, 240), "한 건 확인에 5~10분", font=font(SANS, 26), fill=(20, 60, 120))
        d.text((770, 292), wrap("4개 트랙을 동시에 돌리면 확인할 공고도 4배가 되고, 확인에 쓰는 시간이 실제 제작 시간을 잡아먹는다.", font(SANS, 19), 390),
               font=font(SANS, 19), fill=(40, 60, 90))
        d.text((770, 430), "10건 = 50~100분", font=font(SANS, 32), fill=(20, 60, 120))
        d.text((770, 480), "한 달이면 하루치 작업이 사라진다", font=font(SANS, 18), fill=(60, 80, 110))
        footer(d, False, "2 / 10")
        self.emit(img, 15, "문제")

    def user_card(self):
        img, d = base_frame(True)
        d.text((90, 80), "사용자 — 규칙을 가진 한 사람", font=font(SANS, 38), fill=INK_LIGHT)
        rows = [
            ("상태", "2026년 8월 졸업 · 경남 창원 거주"),
            ("목표", "국제기구 커리어 · 이력서에 남는 수상 · 데이터분석 실전"),
            ("선호", "무료만 · 최소 상금 30만 원 · 팀 불가 · 동시 4슬롯"),
            ("금지", "메일 발송·일정 등록은 승인 없이 하지 않는다"),
        ]
        y = 180
        for k, v in rows:
            d.rounded_rectangle([90, y, 1190, y + 84], radius=12, fill=(21, 26, 34), outline=(44, 52, 64))
            d.text((116, y + 30), k, font=font(SANS, 20), fill=ACCENT)
            d.text((240, y + 28), v, font=font(SANS, 21), fill=INK_LIGHT)
            y += 100
        d.text((90, 600), "이 규칙이 코드가 아니라 data/rules.json에 있다 — 사람이 바뀌면 값만 바꾼다.",
               font=font(SANS, 19), fill=MUTED_DARK)
        footer(d, True, "3 / 10")
        self.emit(img, 10, "사용자")

    def run_scene(self, run_id: str, seconds: float, page: str, caption: str,
                  extra: list[tuple[str, str]] | None = None, cursor: bool = True):
        """실행 기록을 터미널에 한 줄씩 찍는다."""
        rec = load_run(run_id)
        dec = rec["decision"] or {}
        lines: list[tuple[str, str]] = [("dim", f"$ GATEKEEPER_NOW=2026-12-17T11:00:00+09:00 python -m gatekeeper.run --label {run_id}")]
        event = rec["event"].replace("[event] ", "")
        lines.append(("ko", f"[event] {event}"))
        for call in rec["tool_calls"][:9]:
            args = json.dumps(call["args"], ensure_ascii=False)
            if len(args) > 54:
                args = args[:51] + "…"
            lines.append(("", f"  → {call['tool']}({args})"))
        if dec:
            kind = {"ACTION": "ok", "HOLD": "warn", "SILENCE": "dim"}.get(dec.get("decision"), "")
            lines.append((kind, f"decision = {dec.get('decision')}   approval = {rec['approval']}"))
            lines.append(("", wrap(f"reason: {dec.get('reason','')}", font(MONO, 16), 900)))
            if dec.get("evidence_quote"):
                lines.append(("dim", wrap(f"quote: {dec['evidence_quote']}", font(MONO, 16), 900)))
        lines += (extra or [])

        total_chars = sum(len(s) for _, s in lines)
        step = max(0.06, min(0.22, seconds / max(1, total_chars) * 2.2))
        img, d = base_frame(True)
        img2 = img
        terminal(img, d, 60, 130, 1160, 470, f"gatekeeper · {run_id}")
        d.text((90, 78), caption, font=font(SANS, 30), fill=INK_LIGHT)
        footer(d, True, page)
        # 한 줄씩 등장
        shown: list[tuple[str, str]] = []
        target = max(1, int(round(seconds * FPS)))
        per_line = max(1, int(round(0.45 * FPS)))  # 줄당 약 0.45초에 찍고, 남은 시간은 완성 화면으로 유지
        emitted = 0
        idx = 0
        while idx < len(lines):
            img2 = img.copy()
            d2 = ImageDraw.Draw(img2)
            term_lines(d2, 92, 196, shown)
            if idx < len(lines):
                kind, s = lines[idx]
                f = font(MONO, 17) if kind != "ko" else font(SANS, 17)
                color = {"cmd": ACCENT, "ok": GREEN, "warn": AMBER, "no": RED, "dim": MUTED_DARK}.get(kind, INK_LIGHT)
                ystart = 196 + 27 * sum(len(s0.split("\n")) for _, s0 in shown)
                d2.text((92, ystart), s, font=f, fill=color)
                if cursor:
                    cy = ystart + 27 * (len(s.split("\n")) - 1)
                    d2.rectangle([92 + f.getlength(s.split("\n")[-1]) + 4, cy + 3,
                                  92 + f.getlength(s.split("\n")[-1]) + 14, cy + 20], fill=ACCENT)
            for _ in range(per_line):
                img2.save(self.tmp / f"{self.frame:05d}.png")
                self.frame += 1
                emitted += 1
            shown.append(lines[idx])
            idx += 1
        # 마지막 화면을 남은 시간만큼 유지한다
        final_img = img2
        while emitted < target:
            final_img.save(self.tmp / f"{self.frame:05d}.png")
            self.frame += 1
            emitted += 1
        self.manifest.append({"frame": self.frame, "seconds": seconds, "caption": caption, "note": run_id})

    def verify_scene(self):
        img, d = base_frame(False)
        d.text((90, 70), "재현 검증 — 같은 입력이면 같은 판단", font=font(SANS, 36), fill=INK)
        terminal(img, d, 70, 140, 1140, 420, "verify_654.py")
        out = subprocess.run(["python3", "verify_654.py"], cwd=ROOT, capture_output=True, text=True)
        lines = (out.stdout or "").strip().splitlines()
        tail = lines[-3:] if len(lines) >= 3 else lines
        yy = 200
        d.text((100, yy), "$ python3 verify_654.py", font=font(MONO, 18), fill=ACCENT); yy += 34
        for ln in tail:
            color = GREEN if ln.startswith("PASS") else INK_LIGHT
            d.text((100, yy), ln, font=font(MONO, 18), fill=color); yy += 30
        yy += 20
        facts = ["단위·종단 시험 33개", "시나리오 17개 × 5항목", "불변식 4개", "결정성 1개", "API 키 불필요"]
        for i, f_ in enumerate(facts):
            d.rounded_rectangle([100 + (i % 3) * 370, yy + (i // 3) * 70, 100 + (i % 3) * 370 + 330,
                                 yy + (i // 3) * 70 + 50], radius=10, fill=(232, 240, 251))
            d.text((118 + (i % 3) * 370, yy + (i // 3) * 70 + 14), f_, font=font(SANS, 18), fill=(20, 60, 120))
        footer(d, False, "10 / 10")
        self.emit(img, 12, "재현 검증")


def main() -> None:
    base = Path(os.environ.get("GK_VIDEO_TMP", ROOT / ".video-frames"))
    base.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="frames-", dir=base))
    v = Video(tmp)
    v.title()
    v.problem()
    v.user_card()
    v.run_scene("01-arrive-n03-approve", 30, "4 / 10", "정상 작동 — 조건을 통과하면 결과물까지 만든다",
                extra=[("ok", "outputs: 지원서-초안.md · 체크리스트.md · 제출-메일.txt · 일정-제안.json"),
                       ("dim", "(승인 후 complete — 승인 전에는 commit_action이 실행되지 않는다)")])
    v.run_scene("03-arrive-n01-student-only", 16, "5 / 10", "두 번째 순간 ① — 조건이 안 맞으면 아무것도 만들지 않는다",
                extra=[("dim", "outputs: (없음) — 결과물 파일 0개")])
    v.run_scene("04-arrive-n04-duplicate", 15, "6 / 10", "두 번째 순간 ② — 이미 낸 대회는 조용히 넘긴다",
                extra=[("dim", "closest: ZENprep 2027 Global Challenge · score 1.000 · 같은 회차")])
    v.run_scene("05-arrive-n07-prize-tbd", 18, "7 / 10", "세 번째 순간 — 상금이 미정이면 묻고 멈춘다",
                extra=[("warn", "질문: 상금이 확정되면 다시 볼까요?")])
    v.run_scene("06-change-n07-prize-confirmed", 22, "8 / 10", "그리고 공고가 개정되면 — 바뀐 것만 보고 판단을 바꾼다",
                extra=[("warn", "diff: prize  TBD → 대상 50만 원 / 크레딧 $1,000"),
                       ("ok", "material=True → 재판단 → ACTION → 승인 → 발송·일정")])
    v.run_scene("02-arrive-n03-reject", 15, "9 / 10", "승인을 거절하면 — 초안만 남고 아무것도 나가지 않는다",
                extra=[("no", "approval=rejected · committed.json 없음")])
    v.verify_scene()

    OUT.parent.mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-framerate", str(FPS), "-i", str(tmp / "%05d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
                    "-vf", "scale=1280:720", str(OUT)], check=True,
                   capture_output=True)
    (OUT.parent / "demo-scenes.json").write_text(json.dumps(v.manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    dur = v.frame / FPS
    print(f"{OUT} · {dur:.0f}s · {v.frame} frames · {OUT.stat().st_size/1024/1024:.1f} MB")


if __name__ == "__main__":
    main()
