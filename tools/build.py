#!/usr/bin/env python3
"""index.html 빌드.

src/template.html 의 자리표시자에 style.css · bubble-core.js · app.js 를 끼워 넣어
외부 요청이 하나도 없는 index.html 한 장을 만든다. 미니앱 폴더(mini-apps/puzzle-bubble)에도
같은 파일과 sounds/, 그리고 대전 백엔드 app.py 를 복사한다.

사용법: python3 tools/build.py
"""
from __future__ import annotations

import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.path.dirname(os.path.dirname(ROOT))
MINI_DIR = os.path.join(WS, "mini-apps", "puzzle-bubble")

BANNER = "/* 빌드: tools/build.py — src/ 를 고친 뒤 다시 빌드하세요. */\n"


def read(name: str) -> str:
    with open(os.path.join(ROOT, "src", name), encoding="utf-8") as f:
        return f.read()


def build() -> str:
    html = read("template.html")
    html = html.replace("__STYLE__", read("style.css").strip())
    html = html.replace("__CORE__", BANNER + read("bubble-core.js").strip())
    html = html.replace("__APP__", BANNER + read("app.js").strip())
    for marker in ("__STYLE__", "__CORE__", "__APP__"):
        if marker in html:
            raise SystemExit(f"치환 실패: {marker}")
    out = os.path.join(ROOT, "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"  ✔ index.html ({os.path.getsize(out) / 1024:.1f} KB)")
    return html


def sync_mini_app() -> None:
    src_sounds = os.path.join(ROOT, "sounds")
    dst_sounds = os.path.join(MINI_DIR, "sounds")
    os.makedirs(MINI_DIR, exist_ok=True)
    shutil.copy2(os.path.join(ROOT, "index.html"), os.path.join(MINI_DIR, "index.html"))
    # 원격 대전 백엔드는 페이지 바로 옆에 있어야 한다
    app_py = os.path.join(ROOT, "app.py")
    if os.path.exists(app_py):
        shutil.copy2(app_py, os.path.join(MINI_DIR, "app.py"))
    if os.path.isdir(dst_sounds):
        shutil.rmtree(dst_sounds)
    os.makedirs(dst_sounds, exist_ok=True)
    n = 0
    for name in sorted(os.listdir(src_sounds)):
        if name.endswith(".mp3"):
            shutil.copy2(os.path.join(src_sounds, name), os.path.join(dst_sounds, name))
            n += 1
    print(f"  ✔ mini-apps/puzzle-bubble/ (index.html + app.py + {n}개 사운드)")


def main() -> None:
    print("🫧 퍼즐 버블 빌드")
    build()
    sync_mini_app()


if __name__ == "__main__":
    main()
