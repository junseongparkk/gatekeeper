#!/usr/bin/env python3
"""Gatekeeper 데모 영상 — Apple 제품 소개 영상 스타일 재제작본.

스타일 메모: 슬라이드 틀을 걷어내고 애플 제품 소개 영상 톤으로 정리,
영어 자막(위)·한국어 자막(아래), 여성 영어 나레이션.

기존 세 편(`Gatekeeper-demo.mp4`, `-narrated.mp4`, `-en-bilingual.mp4`)은 그대로 두고
새 파일 `Gatekeeper-demo-apple.mp4` 만 만든다. 나레이션은 `demo-en/`의 영어 음성
(`Kore`, 26조각)을 그대로 쓰므로 길이·발화 시각이 기존 영문판과 같다.

화면 규칙
  · 슬라이드 틀 없음 — 번호 바, 고정 바닥글, 카드·표 박스 전부 제거. 캔버스는 거의 검정.
  · 큰 타이포 키노트 컷 + 실제 로그가 한 줄씩 타이핑되는 화면 + 느린 줌/패닝.
  · 결정 순간(ACTION / SILENCE / HOLD)만 포인트 컬러 바·밑줄·푸시인으로 강조.
  · 자막은 화면 하단 중앙의 반투명 다크 글래스 필 위에 영어(위·흰색) / 한국어(아래·회색).
  · 자막은 음성 조각이 시작하는 프레임에서 정확히 바뀐다.

    python3 build_video_apple.py                 # → $GATEKEEPER_VIDEO_DIR/Gatekeeper-demo-apple.mp4 (기본 ./video-out)
    python3 build_video_apple.py --sheet         # 접촉판 미리보기 PNG
    python3 build_video_apple.py --preview 6 60  # 특정 시각 프레임을 PNG로
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
OUT_DIR = Path(os.environ.get("GATEKEEPER_VIDEO_DIR", (ROOT / "video-out").resolve())).resolve()
DEMO = OUT_DIR / "demo-en"
RUNS = DEMO / "runs"
NARR = OUT_DIR / "narration-en"
SCENES_PATH = DEMO / "scenes-en.json"
OUT = OUT_DIR / "Gatekeeper-demo-apple.mp4"
APPLE = OUT_DIR / "demo-apple"
SHEET = OUT_DIR / "애플스타일-미리보기.png"

W, H = 1280, 720
FPS = 30
SR = 48000
SPF = SR // FPS  # 1600 샘플 = 1프레임

FONT_DIR = ROOT.parent / "fonts"


def _font(*names: str) -> str:
    for n in names:
        p = FONT_DIR / n
        if p.exists():
            return str(p)
    raise SystemExit(f"글꼴을 찾을 수 없다: {names}")


LAT = _font("IBMPlexSans-Regular.ttf")
LAT_SB = _font("IBMPlexSans-SemiBold.ttf")
LAT_BD = _font("IBMPlexSans-Bold.ttf")
MONO = _font("IBMPlexMono-Regular.ttf")
MONO_SB = _font("IBMPlexMono-SemiBold.ttf")
MONO_KR = _font("NotoSansMonoCJKkr-Regular.ttf")
MONO_KR_SB = _font("NotoSansCJKkr-Bold.ttf")
KR = _font("NotoSansCJKkr-Regular.ttf")
KR_BD = _font("NotoSansCJKkr-Bold.ttf")

WHITE = (247, 249, 252)
SOFT = (176, 184, 197)
GRAY = (150, 158, 171)
GRAY_D = (116, 124, 137)
DIM = (96, 104, 117)
BLUE = (86, 148, 255)
GREEN = (54, 204, 128)
AMBER = (255, 190, 92)
SILVER = (158, 168, 182)
REDS = (240, 124, 112)

CREDIT = "Junseong Park · B.B.A. in Digital Management, Korea University (Class of 2026)"
REPO = "github.com/junseongparkk/gatekeeper"

KO = re.compile(r"[가-힣]")
_fcache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    key = (path, int(size))
    if key not in _fcache:
        _fcache[key] = ImageFont.truetype(path, int(size))
    return _fcache[key]


def clamp(x: float, a: float = 0.0, b: float = 1.0) -> float:
    return a if x < a else (b if x > b else x)


def ramp(t: float, t0: float, t1: float) -> float:
    if t1 <= t0:
        return 1.0 if t >= t1 else 0.0
    return clamp((t - t0) / (t1 - t0))


def ease_out(x: float) -> float:
    x = clamp(x)
    return 1 - (1 - x) ** 3


def smooth(x: float) -> float:
    x = clamp(x)
    return x * x * (3 - 2 * x)


def mix(a, b, k):
    return tuple(int(round(a[i] + (b[i] - a[i]) * k)) for i in range(3))


# ------------------------------------------------------------------ 배경

def make_bg() -> Image.Image:
    """아주 어두운 캔버스 + 위쪽의 옅은 빛무리 + 비네트. 밴딩 방지용 미세 노이즈."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = W * 0.5, H * 0.10
    r = np.sqrt(((xx - cx) / (W * 0.78)) ** 2 + ((yy - cy) / (H * 0.95)) ** 2)
    glow = np.clip(1.0 - r, 0, 1) ** 2.4
    base = np.array((5, 6, 10), np.float32)
    top = np.array((26, 30, 42), np.float32)
    img = base[None, None, :] + (top - base)[None, None, :] * (glow * 0.85)[..., None]
    # 비네트
    dx = (xx - W / 2) / (W / 2)
    dy = (yy - H / 2) / (H / 2)
    vig = np.clip(np.sqrt(dx * dx + dy * dy) / 1.25, 0, 1) ** 2.2
    img = img * (1 - 0.55 * vig)[..., None]
    rng = np.random.default_rng(20261217)
    img = img + rng.normal(0, 1.1, img.shape).astype(np.float32)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


BG = make_bg()
BLACK = Image.new("RGB", (W, H), (0, 0, 0))


# ------------------------------------------------------------------ 그리기 도구

class Pen:
    """좌표·글꼴 크기에 줌을 곱해 그리는 도구. (z=1이면 화면 고정)"""

    def __init__(self, img: Image.Image, z: float = 1.0, cx: float = 640.0, cy: float = 360.0):
        self.img = img
        self.d = ImageDraw.Draw(img, "RGBA")
        self.z = z
        self.cx, self.cy = cx, cy

    def xy(self, x: float, y: float):
        return (self.cx + (x - self.cx) * self.z, self.cy + (y - self.cy) * self.z)

    def f(self, path: str, size: float) -> ImageFont.FreeTypeFont:
        return font(path, max(6, int(round(size * self.z))))

    def text(self, x, y, s, path, size, fill, alpha: float = 255, anchor="la", tracking: float = 0.0) -> float:
        a = int(clamp(alpha, 0, 255))
        f = self.f(path, size)
        if tracking:
            widths = [f.getlength(ch) for ch in s]
            total = (sum(widths) + tracking * self.z * max(0, (len(s) - 1))) / self.z
            if anchor[0] in ("c", "m"):
                x -= total / 2
            elif anchor[0] == "r":
                x -= total
            px, py = self.xy(x, y)
            if a:
                for ch, w in zip(s, widths):
                    self.d.text((px, py), ch, font=f, fill=(*fill[:3], a), anchor="l" + anchor[1])
                    px += w + tracking * self.z
            return total
        if a:
            self.d.text(self.xy(x, y), s, font=f, fill=(*fill[:3], a), anchor=anchor)
        return f.getlength(s) / self.z

    def width(self, s, path, size, tracking: float = 0.0) -> float:
        f = self.f(path, size)
        return (sum(f.getlength(ch) for ch in s) + tracking * self.z * max(0, len(s) - 1)) / self.z

    def line(self, x0, y0, x1, y1, fill, alpha: float = 255, width: float = 1.0):
        a = int(clamp(alpha, 0, 255))
        if not a:
            return
        x0, y0 = self.xy(x0, y0)
        x1, y1 = self.xy(x1, y1)
        self.d.line([x0, y0, x1, y1], fill=(*fill[:3], a), width=max(1, int(round(width * self.z))))

    def wrap(self, s, path, size, width) -> list[str]:
        f = self.f(path, size)
        lines, cur = [], ""
        for w in s.split(" "):
            trial = (cur + " " + w).strip()
            if not cur or f.getlength(trial) / self.z <= width:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines


# 반투명 다크 글래스 필(뒤 배경을 블러·감광해서 붙인다)
_mask_cache: dict[tuple, Image.Image] = {}


def glass_mask(w: int, h: int, radius: int) -> Image.Image:
    key = (w, h, radius)
    m = _mask_cache.get(key)
    if m is None:
        ss = 3
        big = Image.new("L", (w * ss, h * ss), 0)
        ImageDraw.Draw(big).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=radius * ss, fill=255)
        m = big.resize((w, h), Image.LANCZOS)
        _mask_cache[key] = m
    return m


def glass_pill(img: Image.Image, box, radius: int = 16, tint=(86, 94, 110), strength=0.30, blur=10):
    """뒤 화면을 블러해 살짝 들어올린 반투명 다크 글래스 판."""
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    w, h = x1 - x0, y1 - y0
    if w <= 2 or h <= 2:
        return
    region = img.crop((x0, y0, x1, y1)).convert("RGB")
    region = region.filter(ImageFilter.GaussianBlur(blur))
    region = Image.blend(region, Image.new("RGB", (w, h), tint), strength)
    # 위에서 아래로 아주 옅게 어두워지는 유리 결
    sheen = np.linspace(14, -8, h, dtype=np.float32)[:, None, None]
    arr = np.clip(np.asarray(region, np.float32) + sheen, 0, 255).astype(np.uint8)
    region = Image.fromarray(arr, "RGB")
    img.paste(region, (x0, y0), glass_mask(w, h, radius))


# ------------------------------------------------------------------ 자막

CAP_MAX = 1080
CAP_BOTTOM = 672
CAP_PAD_X = 32
CAP_PAD_T = 15
CAP_PAD_B = 14
CAP_GAP = 5
EN_LH = 27
KO_LH = 21


def balanced_wrap(pen: Pen, s: str, path: str, size: int, width: float, max_lines: int = 2) -> list[str]:
    """두 줄이면 마침표(다음 쉼표) 뒤에서 끊되, 두 줄 길이가 크게 차이나지 않게."""
    f = pen.f(path, size)
    if f.getlength(s) / pen.z <= width:
        return [s]
    words = s.split()
    cands = []
    for k in range(1, len(words)):
        a, b = " ".join(words[:k]), " ".join(words[k:])
        wa, wb = f.getlength(a) / pen.z, f.getlength(b) / pen.z
        if wa <= width and wb <= width:
            cands.append((k, wa, wb))
    if not cands:
        return pen.wrap(s, path, size, width)[:max_lines]

    def balanced(pool):
        return min(pool, key=lambda c: abs(c[1] - c[2]))

    def ok(c):
        return min(c[1], c[2]) >= 0.58 * max(c[1], c[2])

    for marks in ((".", "?", "!"), (",", ";", ":", "—")):
        pool = [c for c in cands if words[c[0] - 1].endswith(marks) and ok(c)]
        if pool:
            k = balanced(pool)[0]
            return [" ".join(words[:k]), " ".join(words[k:])]
    k = balanced(cands)[0]
    return [" ".join(words[:k]), " ".join(words[k:])]


def caption_block(en: str, ko: str):
    pen = Pen(BG, 1.0)
    es = 21
    for size in (21, 20, 19, 18, 17):
        es = size
        en_lines = balanced_wrap(pen, en, LAT, size, CAP_MAX - 2 * CAP_PAD_X)
        if len(en_lines) <= 2:
            break
    ks = 15
    for size in (15, 14, 13):
        ks = size
        ko_lines = balanced_wrap(pen, ko, KR, size, CAP_MAX - 2 * CAP_PAD_X)
        if len(ko_lines) <= 2:
            break
    en_lines, ko_lines = en_lines[:2], ko_lines[:2]
    en_w = max(pen.width(l, LAT, es) for l in en_lines)
    ko_w = max(pen.width(l, KR, ks) for l in ko_lines)
    w = clamp(max(en_w, ko_w) + 2 * CAP_PAD_X, 320, CAP_MAX)
    h = CAP_PAD_T + len(en_lines) * EN_LH + CAP_GAP + len(ko_lines) * KO_LH + CAP_PAD_B
    return en_lines, ko_lines, es, ks, w, h


def draw_caption(img: Image.Image, en: str, ko: str, alpha: float = 255, rise: float = 0.0):
    if alpha <= 1:
        return
    en_lines, ko_lines, es, ks, w, h = caption_block(en, ko)
    x0 = (W - w) / 2
    y0 = CAP_BOTTOM - h + rise
    glass_pill(img, (x0, y0, x0 + w, y0 + h), radius=16, strength=0.30)
    p = Pen(img, 1.0)
    y = y0 + CAP_PAD_T
    for ln in en_lines:
        p.text(W / 2, y, ln, LAT, es, WHITE, alpha, anchor="ma")
        y += EN_LH
    y += CAP_GAP
    for ln in ko_lines:
        p.text(W / 2, y, ln, KR, ks, (184, 188, 196), alpha * 0.92, anchor="ma")


# ------------------------------------------------------------------ 기록

def load_record(run_id: str) -> dict:
    return json.loads((RUNS / run_id / "record.json").read_text(encoding="utf-8"))


def clean(s: str | None) -> str:
    return (s or "").lstrip("-*> ").replace("**", "").strip()


def run_lines(rec: dict, extras) -> list[tuple[str, str]]:
    now = rec["started_at"]
    out: list[tuple[str, str]] = [
        ("cmd", f"$ GATEKEEPER_NOW={now} python -m gatekeeper.run --label {rec['run_id']}"),
    ]
    for call in rec["tool_calls"]:
        args = json.dumps(call["args"], ensure_ascii=False)
        args = re.sub(r'"(notice_id|version)": "([^"]*)"', r"\1=\2", args)
        if len(args) > 62:
            args = args[:59] + "…"
        out.append(("call", f"  -> {call['tool']}({args})"))
    dec = rec["decision"] or {}
    kind = {"ACTION": "ok", "HOLD": "hold", "SILENCE": "silence"}.get(dec.get("decision"), "call")
    out.append((kind, f"decision = {dec.get('decision')}     approval = {rec['approval']}"))
    if dec.get("reason"):
        out.append(("reason", f"reason: {dec['reason']}"))
    if dec.get("evidence_quote"):
        out.append(("quote", f"quote: {clean(dec['evidence_quote'])}"))
    for k, s in extras:
        out.append((k, s))
    return out


def kind_color(kind: str):
    return {"cmd": BLUE, "call": (193, 201, 214), "ok": GREEN, "warn": AMBER, "hold": AMBER,
            "no": REDS, "silence": SILVER, "reason": GRAY, "quote": GRAY_D, "dim": DIM,
            "evidence": SOFT}.get(kind, SOFT)


def log_face(text: str, bold: bool = False) -> str:
    """한글이 섞인 줄은 한글 모노 글꼴로(IBM Plex Mono에는 한글이 없다)."""
    if KO.search(text):
        return MONO_KR_SB if bold else MONO_KR
    return MONO_SB if bold else MONO


# ------------------------------------------------------------------ 장면 1 · 표지

def s_title(img, t, total, sc, tl):
    z = 1.0 + 0.05 * (t / total)
    p = Pen(img, z, 640, 320)
    p.text(640, 188, sc["kicker"], MONO, 11, GRAY_D, 255 * ramp(t, 0.35, 1.15), anchor="mm", tracking=4.2)

    a = ramp(t, 0.85, 1.95)
    p.text(640, 286 + (1 - ease_out(a)) * 20, "Gatekeeper", LAT_SB, 122, WHITE, 255 * a, anchor="mm", tracking=-2.0)

    a = ramp(t, 2.05, 3.15)
    p.text(640, 424 + (1 - ease_out(a)) * 12, "Reads every everyday notice.", LAT, 25, SOFT, 255 * a, anchor="mm")
    p.text(640, 458 + (1 - ease_out(a)) * 12, "Keeps only what you need to do.", LAT, 25, SOFT, 255 * a, anchor="mm")

    a = ramp(t, 3.30, 4.40)
    p.text(640, 546, CREDIT, LAT, 11.5, DIM, 190 * a, anchor="mm")


# ------------------------------------------------------------------ 장면 2 · 문제

def s_problem(img, t, total, sc, tl):
    c1, c2 = tl[1]["start"], tl[2]["start"]
    z = 1.0 + 0.042 * (t / total)
    p = Pen(img, z, 640, 340)

    # beat A — 큰 문장
    a = ramp(t, 0.36, 1.40) * (1 - ramp(t, c1 - 0.55, c1 - 0.05))
    if a > 0:
        p.text(640, 286 + (1 - ease_out(ramp(t, 0.36, 1.40))) * 14, "Most of what arrives",
               LAT_SB, 44, WHITE, 255 * a, anchor="mm")
        p.text(640, 344 + (1 - ease_out(ramp(t, 0.36, 1.40))) * 14, "was never yours to enter.",
               LAT_SB, 44, WHITE, 255 * a, anchor="mm")

    # beat B — 규칙 목록이 하나씩 쌓인다
    rows = ["Students only.", "A team required.", "An entry fee.", "Already applied.", "A benefit undecided."]
    out = 1 - ramp(t, c2 - 0.55, c2 - 0.05)
    for i, row in enumerate(rows):
        t0 = c1 + 0.15 + 1.22 * i
        ai = ramp(t, t0, t0 + 0.5)
        if ai <= 0 or out <= 0:
            continue
        older = 1 - 0.55 * ramp(t, t0 + 1.22, t0 + 1.72)
        p.text(302, 228 + 58 * i + (1 - ease_out(ai)) * 10, row, LAT_SB, 33,
               WHITE, 255 * ai * older * out)

    # beat C — 숫자
    a = ramp(t, c2 + 0.15, c2 + 1.05)
    if a > 0:
        r = ease_out(ramp(t, c2 + 0.15, c2 + 1.05))
        y = 250 + (1 - r) * 16
        w5 = p.width("5–10", LAT_SB, 112)
        wm = p.width("min", LAT, 32)
        x0 = 640 - (w5 + 14 + wm) / 2
        p.text(x0, y, "5–10", LAT_SB, 112, WHITE, 255 * a, tracking=-3)
        p.text(x0 + w5 + 14, y + 62, "min", LAT, 32, GRAY, 255 * a)
        p.text(640, y + 138, "to read a single notice", LAT, 19, GRAY, 255 * a, anchor="ma")
        b = ramp(t, c2 + 1.9, c2 + 2.8)
        if b > 0:
            p.text(640, y + 204, "× ten notices a week", LAT_SB, 30, AMBER, 255 * b, anchor="ma")
        b2 = ramp(t, c2 + 2.6, c2 + 3.5)
        if b2 > 0:
            p.text(640, y + 250, "= the hours you need for everything else", LAT, 19, GRAY, 255 * b2, anchor="ma")


# ------------------------------------------------------------------ 장면 3 · 사용자

def s_user(img, t, total, sc, tl):
    c1, c2 = tl[1]["start"], tl[2]["start"]
    z = 1.0 + 0.038 * (t / total)
    p = Pen(img, z, 640, 340)

    a = ramp(t, 0.36, 1.30) * (1 - ramp(t, c1 - 0.55, c1 - 0.05))
    if a > 0:
        p.text(640, 250, "One person.", LAT_SB, 60, WHITE, 255 * a, anchor="mm", tracking=-1.5)
        p.text(640, 320, "A set of rules.", LAT_SB, 60, SILVER, 255 * a, anchor="mm", tracking=-1.5)
        b = ramp(t, 2.4, 3.4) * a
        p.text(640, 424, "Haneul Kim — freelance product designer, Mapo-gu, Seoul",
               LAT, 18.5, GRAY, 255 * b, anchor="mm")

    rows = ["Free applications only.", "Solo applications only.", "A minimum benefit.", "Up to four at once."]
    out = 1 - ramp(t, c2 - 0.55, c2 - 0.05)
    for i, row in enumerate(rows):
        t0 = c1 + 0.25 + 1.35 * i
        ai = ramp(t, t0, t0 + 0.55)
        if ai <= 0 or out <= 0:
            continue
        older = 1 - 0.5 * ramp(t, t0 + 1.35, t0 + 1.85)
        p.text(320, 214 + 74 * i + (1 - ease_out(ai)) * 12, row, LAT_SB, 40, WHITE, 255 * ai * older * out)

    a = ramp(t, c2 + 0.2, c2 + 1.2)
    if a > 0:
        p.text(640, 300, "Nothing leaves without approval.", LAT_SB, 42, WHITE, 255 * a, anchor="mm", tracking=-1.2)
        b = ramp(t, c2 + 2.4, c2 + 3.4) * a
        p.text(640, 388, "The rules live in a data file, not in code.", LAT, 19, GRAY, 255 * b, anchor="mm")


# ------------------------------------------------------------------ 장면 4~9 · 실행 기록

LOG_X = 96
LOG_SIZE = 15
LOG_LH = 26


def s_run(img, t, total, sc, tl):
    rec = load_record(sc["run_id"])
    lines = run_lines(rec, [tuple(e) for e in sc.get("extras", [])])
    n = len(lines)
    cmd = lines[0][1]

    # 타이핑 · 줄 공개 시각
    type_start = 0.65
    type_rate = 46.0
    type_end = type_start + len(cmd) / type_rate
    t0 = type_end + 0.42
    step = clamp((total * 0.60 - t0) / max(1, n - 1), 0.34, 1.02)
    starts = [t0 + step * (i - 1) for i in range(1, n)]

    dec_i = next((i for i, (k, _) in enumerate(lines) if k in ("ok", "hold", "silence")), None)
    td = starts[dec_i - 1] if dec_i else 1e9
    dec_kind = lines[dec_i][0] if dec_i is not None else "call"
    dec_color = kind_color(dec_kind)

    z = 1.018 + 0.030 * (t / total)
    if t >= td:
        bump = 0.048 * ease_out(ramp(t, td, td + 0.85)) * (1 - 0.5 * smooth(ramp(t, td + 1.5, td + 3.2)))
        z += bump
    p = Pen(img, z, 640, 382 - 34 * (t / total))

    # 장면 라벨(작게, 바 없음)
    p.text(96, 74, sc["kicker"], MONO, 10, GRAY_D, 170, tracking=3.0)

    top = 350 - n * LOG_LH / 2

    # 결정 순간: 왼쪽 포인트 바 + 밑줄 + 카메라 푸시인(절제된 강조)
    if dec_i is not None and t >= td:
        y = top + dec_i * LOG_LH
        grow = ease_out(ramp(t, td, td + 0.35))
        x0, y0 = p.xy(LOG_X - 22, y + 3)
        p.d.rectangle([x0, y0, x0 + 3 * p.z, y0 + 17 * p.z * grow], fill=(*dec_color, 235))

    for i, (kind, text) in enumerate(lines):
        if i == 0:
            # 명령줄은 타이핑된다
            k = int(clamp(int((t - type_start) * type_rate), 0, len(cmd)))
            if k <= 0:
                continue
            shown = cmd[:k]
            a = 255
            is_dec = False
        else:
            st = starts[i - 1]
            a = ramp(t, st, st + 0.22) * 255
            if a <= 1:
                continue
            shown = text
            is_dec = (i == dec_i)
        col = dec_color if is_dec else kind_color(kind)
        face = log_face(shown, is_dec)
        size = LOG_SIZE
        wmax = 1092
        if p.width(shown, face, size) > wmax:
            size = max(10, size * wmax / p.width(shown, face, size))
        y = top + i * LOG_LH + (1 - ease_out(a / 255)) * 5
        p.text(LOG_X, y, shown, face, size, col, a)

    # 결정 줄 밑줄
    if dec_i is not None and t >= td:
        y = top + dec_i * LOG_LH + 21
        w = min(1092, p.width(lines[dec_i][1], log_face(lines[dec_i][1], True), LOG_SIZE))
        ul = w * ease_out(ramp(t, td + 0.05, td + 0.7))
        if ul > 1:
            p.line(LOG_X, y, LOG_X + ul, y, dec_color, 210 * ramp(t, td + 0.05, td + 0.3), 1.6)

    # 커서 — 타이핑 중이거나 줄이 아직 차오르는 동안
    last_reveal = starts[n - 2] if n > 1 else type_end
    if t < last_reveal + 0.45 and t >= type_start:
        if t < type_end:
            cur_line, cur_text = 0, cmd[:int(clamp(int((t - type_start) * type_rate), 0, len(cmd)))]
        else:
            cur_line = 0
            for j in range(1, n):
                if t + 1e-9 >= starts[j - 1]:
                    cur_line = j
            cur_text = lines[cur_line][1]
        cx = LOG_X + p.width(cur_text, log_face(cur_text), LOG_SIZE) + 3
        cy = top + cur_line * LOG_LH + 3
        if math.sin(t * 2 * math.pi * 1.3) > -0.35:
            x0, y0 = p.xy(cx, cy)
            p.d.rectangle([x0, y0, x0 + 8 * p.z, y0 + 17 * p.z], fill=(*BLUE, 210))


# ------------------------------------------------------------------ 장면 10 · 재현 검증

def s_verify(img, t, total, sc, tl):
    c1 = tl[1]["start"]
    z = 1.0 + 0.03 * (t / total)
    p = Pen(img, z, 640, 344 - 10 * (t / total))
    p.text(96, 74, sc["kicker"], MONO, 10, GRAY_D, 170, tracking=3.0)

    rows = [
        ("cmd", "$ python3 verify.py"),
        ("ok", "unit tests        74 · OK"),
        ("ok", "scenarios         18 · expected decision"),
        ("ok", "blind notices     12 · 50 / 50 facts"),
        ("ok", "invariants        5 · determinism 2"),
        ("verdict", "PASS · 78 / 78 · 0 failures"),
    ]
    out = 1 - ramp(t, c1 - 0.5, c1 - 0.05)
    y = 186
    for i, (kind, text) in enumerate(rows):
        t0 = 0.62 + 0.34 * i
        a = ramp(t, t0, t0 + 0.3) * out
        if a > 0:
            col = BLUE if kind == "cmd" else (GREEN if kind in ("ok", "verdict") else SOFT)
            p.text(LOG_X, y + (1 - ease_out(a)) * 6, text, MONO, 15, col, 255 * a)
        y += 36

    # 78 / 78 — 빠르게 차오르고, 엔딩 카드 전에 자리에서 빠진다
    end = ramp(t, total - 5.6, total - 4.6)
    hold = 1 - end
    a = ramp(t, c1 + 0.05, c1 + 0.5) * hold
    if a > 0:
        k = ease_out(ramp(t, c1 + 0.05, c1 + 0.95))
        num = f"{int(round(78 * k))}"
        wn = p.width(num, LAT_SB, 104)
        ws = p.width(" / 78", LAT_SB, 60)
        x0 = 640 - (wn + 10 + ws) / 2
        p.text(x0, 286 + (1 - k) * 8, num, LAT_SB, 104, WHITE, 255 * a, tracking=-2)
        p.text(x0 + wn + 10, 316, "/ 78", LAT_SB, 60, GRAY, 255 * a, tracking=-1)
        b = ramp(t, c1 + 1.0, c1 + 1.7) * hold
        p.text(640, 406, "0 failures", LAT, 20, GRAY, 255 * b, anchor="ma")
        c = ramp(t, c1 + 1.9, c1 + 2.8) * hold
        p.text(640, 456, "No API key. Same input, same decision.", LAT_SB, 26, SOFT, 255 * c, anchor="ma")

    # 엔딩 카드
    e = ramp(t, total - 5.2, total - 4.2)
    if e > 0:
        fade = 1 - ramp(t, total - 0.9, total)
        p.text(640, 284, "Gatekeeper", LAT_SB, 52, WHITE, 255 * e * fade, anchor="mm", tracking=-1.2)
        p.text(640, 354, REPO, MONO, 13, GRAY, 200 * e * fade, anchor="mm")
        p.text(640, 388, CREDIT, LAT, 11.5, (140, 148, 160), 225 * e * fade, anchor="mm")


SCENE_FN = {"title": s_title, "problem": s_problem, "user": s_user,
            "run": s_run, "verify": s_verify}


# ------------------------------------------------------------------ 타임라인

def vrt_plan(scene: dict):
    """영문판과 동일한 조각 배치(앞 0.55/0.60, 사이 0.22, 뒤 0.35/0.90)."""
    chunks = scene["chunks"]
    lead = 0.60 if scene["index"] == 1 else 0.55
    tail = 0.90 if scene["index"] == 10 else 0.35
    gap = 0.22
    timeline, t = [], lead
    for c in chunks:
        # 조각 시작을 프레임 격자에 맞춘다 — 자막이 바뀌는 프레임과 음성 시작 샘플이 정확히 같아진다
        st = round(round(t * FPS) / FPS, 6)
        timeline.append({"start": st, "seconds": c["seconds"], "en": c["en"], "ko": c["ko"]})
        t = st + c["seconds"] + gap
    total = t - gap + tail
    frames = math.ceil(total * FPS - 1e-9)
    return timeline, frames, total


def load_all():
    scenes = json.loads(SCENES_PATH.read_text(encoding="utf-8"))
    chunks = json.loads((DEMO / "chunks.json").read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in chunks["chunks"]}
    for sc in scenes:
        for i, c in enumerate(sc["chunks"], start=1):
            c["seconds"] = by_id[f"s{sc['index']:02d}-{i}"]["seconds"]
    plans = [vrt_plan(s) for s in scenes]
    return scenes, chunks, [p[0] for p in plans], [p[1] for p in plans]


def render_frame(scene, t, total, timeline, fade_in=0.30, fade_out=0.30, frame_index=None):
    img = BG.copy()
    SCENE_FN[scene["render"]](img, t, total, scene, timeline)

    f = int(round(t * FPS)) if frame_index is None else int(frame_index)
    ci = 0
    for i, c in enumerate(timeline):
        if f >= int(round(c["start"] * FPS)):
            ci = i
    cap = timeline[ci]
    since = f - int(round(cap["start"] * FPS))
    a = clamp((since + 1) / (0.16 * FPS))
    draw_caption(img, cap["en"], cap["ko"], 255 * a, (1 - ease_out(a)) * 3)

    frame = img.convert("RGB")
    fa = min(ramp(t, 0, fade_in), 1 - ramp(t, total - fade_out, total))
    if fa < 0.999:
        frame = Image.blend(BLACK, frame, clamp(fa))
    return frame


# ------------------------------------------------------------------ 오디오

def build_audio(scenes, timelines, scene_frames) -> Path:
    buf_all = []
    for sc, timeline, frames in zip(scenes, timelines, scene_frames):
        buf = np.zeros((frames * SPF, 2), dtype=np.int16)
        for i, c in enumerate(timeline):
            mp3 = NARR / f"s{sc['index']:02d}-{i + 1}.mp3"
            tmp = Path(tempfile.mkdtemp(prefix="narr-", dir=str(OUT_DIR)))
            wav = tmp / "c.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp3), "-ar", str(SR), "-ac", "2",
                            "-c:a", "pcm_s16le", str(wav)], check=True)
            with wave.open(str(wav), "rb") as wf:
                a = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).reshape(-1, 2)
            shutil.rmtree(tmp, ignore_errors=True)
            s = int(round(c["start"] * SR))
            if s + len(a) > len(buf):
                a = a[: max(0, len(buf) - s)]
            buf[s:s + len(a)] = a
        buf_all.append(buf)
    audio = np.concatenate(buf_all)
    wav_out = NARR / "narration-apple-48k.wav"
    with wave.open(str(wav_out), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(audio.tobytes())
    return wav_out


def loudnorm(src: Path, dst: Path) -> dict:
    probe = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(src), "-af",
                            "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True, check=True)
    block = re.search(r"\{[^{}]*\"input_i\".*?\}", probe.stderr, re.S).group(0)
    m = json.loads(block)
    flt = ("loudnorm=I=-14:TP=-1.5:LRA=11:linear=true"
           f":measured_I={m['input_i']}:measured_TP={m['input_tp']}"
           f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
           f":offset={m['target_offset']}")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", flt,
                    "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(dst)], check=True)
    return m


# ------------------------------------------------------------------ 실행

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", nargs="*", type=float, help="이 시각(초)들의 프레임을 PNG로 저장")
    ap.add_argument("--sheet", action="store_true", help="10장면 접촉판 PNG 생성")
    ap.add_argument("--frames", action="store_true", help="프레임만 렌더(영상 합성 생략)")
    args = ap.parse_args()

    scenes, chunks, timelines, scene_frames = load_all()
    total_frames = sum(scene_frames)
    bounds, acc = [], 0
    for nf in scene_frames:
        bounds.append((acc, acc + nf))
        acc += nf
    print(f"장면 {len(scenes)} · 프레임 {total_frames} · {total_frames / FPS:.3f}s")

    def frame_at(sec: float):
        f = min(total_frames - 1, int(round(sec * FPS)))
        for i, (a, b) in enumerate(bounds):
            if a <= f < b:
                local = (f - a) / FPS
                total = scene_frames[i] / FPS
                return render_frame(scenes[i], local, total, timelines[i],
                                    fade_out=0.70 if i == len(scenes) - 1 else 0.30, frame_index=f - a)
        return render_frame(scenes[0], 0, scene_frames[0] / FPS, timelines[0], frame_index=0)

    if args.preview is not None:
        dst = Path(tempfile.mkdtemp(prefix="apple-preview-", dir=str(OUT_DIR)))
        for sec in args.preview:
            p = dst / f"frame-{sec:07.2f}.png"
            frame_at(sec).save(p)
            print(p)
        return

    if args.sheet:
        picks = []
        for i, sc in enumerate(scenes):
            total = scene_frames[i] / FPS
            start = bounds[i][0] / FPS
            if sc["render"] == "run":
                rec = load_record(sc["run_id"])
                lines = run_lines(rec, [tuple(e) for e in sc.get("extras", [])])
                n = len(lines)
                type_end = 0.65 + len(lines[0][1]) / 46.0
                t0 = type_end + 0.42
                step = clamp((total * 0.60 - t0) / max(1, n - 1), 0.34, 1.02)
                dec_i = next((j for j, (k, _) in enumerate(lines) if k in ("ok", "hold", "silence")), 3)
                local = t0 + step * (dec_i - 1) + 1.5
            elif sc["render"] == "verify":
                local = tl_pick = timelines[i][1]["start"] + 2.6
            elif sc["render"] == "problem":
                local = timelines[i][2]["start"] + 2.2
            elif sc["render"] == "user":
                local = timelines[i][1]["start"] + 2.2
            else:
                local = total * 0.55
            picks.append(frame_at(start + min(local, total - 0.4)))

        tw, th = 640, 360
        gap = 10
        cols, rowsn = 5, 2
        sheet = Image.new("RGB", (cols * tw + (cols + 1) * gap, rowsn * th + (rowsn + 1) * gap), (24, 26, 32))
        for i, im in enumerate(picks):
            c, r = i % cols, i // cols
            sheet.paste(im.resize((tw, th), Image.LANCZOS),
                        (gap + c * (tw + gap), gap + r * (th + gap)))
        sheet.save(SHEET)
        print(SHEET)
        return

    tmp_video = Path(tempfile.mkdtemp(prefix="apple-", dir=str(OUT_DIR))) / "video.mp4"
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-framerate", str(FPS), "-i", "-",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium",
         "-profile:v", "high", "-x264-params", "keyint=60:min-keyint=60", str(tmp_video)],
        stdin=subprocess.PIPE)
    assert proc.stdin is not None

    for si, sc in enumerate(scenes):
        total = scene_frames[si] / FPS
        fo = 0.70 if si == len(scenes) - 1 else 0.30
        fi = 0.45 if si == 0 else 0.30
        for f in range(scene_frames[si]):
            t = f / FPS
            frame = render_frame(sc, t, total, timelines[si], fade_in=fi, fade_out=fo, frame_index=f)
            proc.stdin.write(frame.tobytes())
        print(f"scene {si + 1}/{len(scenes)} · {scene_frames[si]} frames", flush=True)
    proc.stdin.close()
    proc.wait()
    if proc.returncode:
        raise SystemExit("ffmpeg 인코딩 실패")

    dur = total_frames / FPS
    wav = build_audio(scenes, timelines, scene_frames)
    wav_norm = NARR / "narration-apple-48k-norm.wav"
    measured = loudnorm(wav, wav_norm)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp_video), "-i", str(wav_norm),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
                    "-t", f"{dur:.6f}", "-movflags", "+faststart", str(OUT)], check=True)
    shutil.rmtree(tmp_video.parent, ignore_errors=True)

    APPLE.mkdir(parents=True, exist_ok=True)
    starts = [sum(scene_frames[:i]) / FPS for i in range(len(scene_frames))]
    manifest = [{"index": s["index"], "title": s["title"], "render": s["render"],
                 "note": s.get("run_id", s["render"]), "start": round(starts[i], 6),
                 "seconds": round(scene_frames[i] / FPS, 3), "frames": scene_frames[i]}
                for i, s in enumerate(scenes)]
    timing = {
        "video": "Gatekeeper-demo-apple.mp4", "style": "Apple keynote, bilingual caption plate",
        "fps": FPS, "sample_rate": SR, "samples_per_frame": SPF,
        "total_frames": total_frames, "total_seconds": round(dur, 6),
        "speech_seconds": chunks["speech_seconds"], "voice": chunks["voice"],
        "loudness_target": "-14 LUFS (TP -1.5 dBTP)",
        "loudness_measured_input": {k: measured[k] for k in ("input_i", "input_tp", "input_lra", "input_thresh")},
        "sync": "모든 조각 시작을 프레임 격자에 맞춤 — 자막 전환 프레임 = 음성 시작 샘플(오차 0.000초)",
        "scenes": [dict(m, chunks=[{"start": round(starts[i] + c["start"], 6),
                                    "start_frame": int(round((starts[i] + c["start"]) * FPS)),
                                    "en": c["en"], "ko": c["ko"]}
                                   for c in timelines[i]]) for i, m in enumerate(manifest)],
    }
    (APPLE / "timing-apple.json").write_text(json.dumps(timing, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "demo-scenes-apple.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                                    encoding="utf-8")

    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "stream=index,codec_type,codec_name,width,height,duration,nb_frames,sample_rate,r_frame_rate",
                            "-show_entries", "format=duration,size", "-of", "json", str(OUT)],
                           capture_output=True, text=True)
    print(json.dumps(json.loads(probe.stdout), ensure_ascii=False, indent=1))
    print(f"{OUT} · {dur:.3f}s · {total_frames} frames · {OUT.stat().st_size / 1024 / 1024:.1f} MB")


if __name__ == "__main__":
    main()
