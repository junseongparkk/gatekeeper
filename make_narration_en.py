#!/usr/bin/env python3
"""데모 영상(영문판) — 영어 여성 앵커 나레이션 생성.

`$GATEKEEPER_VIDEO_DIR/demo-en/scenes-en.json`(기본 `./video-out/demo-en`)의 자막 단위(chunk)마다 `speech` 명령으로 영어 음성을
만들고(many-language 여성 음성 `Kore`), 조각별 실제 길이를 `chunks.json`에 남긴다.
자막과 음성이 같은 경계에서 바뀌도록 조각을 자막 단위와 1:1로 맞춘다.

    python3 make_narration_en.py           # 없는 조각만 생성
    python3 make_narration_en.py --force   # 전부 다시 생성
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT_DIR = Path(os.environ.get("GATEKEEPER_VIDEO_DIR", (ROOT / "video-out").resolve())).resolve()
DEMO = OUT_DIR / "demo-en"
NARR = OUT_DIR / "narration-en"
VOICE = "Kore"


def width(seconds: float) -> float:
    return round(seconds, 3)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    scenes = json.loads((DEMO / "scenes-en.json").read_text(encoding="utf-8"))
    NARR.mkdir(parents=True, exist_ok=True)
    manifest = []
    total = 0.0
    for scene in scenes:
        for i, chunk in enumerate(scene["chunks"], start=1):
            cid = f"s{scene['index']:02d}-{i}"
            mp3 = NARR / f"{cid}.mp3"
            txt = NARR / f"{cid}.txt"
            txt.write_text(chunk["en"], encoding="utf-8")
            if args.force or not mp3.exists():
                subprocess.run(["speech", "--file", str(txt), "--voice", VOICE, "--out", str(mp3)],
                               check=True)
            probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                    "-of", "csv=p=0", str(mp3)], capture_output=True, text=True, check=True)
            sec = float(probe.stdout.strip())
            total += sec
            manifest.append({"id": cid, "scene": scene["index"], "file": mp3.name,
                             "seconds": width(sec), "en": chunk["en"], "ko": chunk["ko"]})
            print(f"{cid}  {sec:6.2f}s  {chunk['en'][:64]}")
    out = DEMO / "chunks.json"
    out.write_text(json.dumps({"voice": VOICE, "count": len(manifest),
                               "speech_seconds": width(total), "chunks": manifest},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n{len(manifest)} chunks · speech {total:.2f}s → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
