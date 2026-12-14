#!/usr/bin/env python3
"""화면 확인용 미리보기 (배포물 아님).

브라우저에서 실제로 열어 콘솔 오류를 모으고, 화면들을 browser/preview-*.png 로 저장한다.

사용법: python3 tools/preview.py [--shots]
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

# 이 작업 환경의 크로미움은 필요한 시스템 라이브러리가 sysroot 안에만 있다
ENV = dict(os.environ)
ENV["LD_LIBRARY_PATH"] = "/workspace/tmp/sysroot/usr/lib/x86_64-linux-gnu:" + ENV.get("LD_LIBRARY_PATH", "")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "file://" + os.path.join(ROOT, "index.html")
SHOT = os.path.join(os.path.dirname(os.path.dirname(ROOT)), "browser")


def shot(page, name: str) -> None:
    page.screenshot(path=os.path.join(SHOT, name))


def main() -> None:
    os.makedirs(SHOT, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"], env=ENV)
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                            is_mobile=True, has_touch=True, locale="ko-KR")
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"{m.type}: {m.text}") if m.type == "error" else None)
        page.goto(URL)
        page.wait_for_timeout(700)
        shot(page, "pb-1-menu.png")

        # 하트 스테이지 조준 화면
        page.evaluate("() => { __PB__.startStage(2); __PB__.S.aim = 0.55; }")
        page.wait_for_timeout(700)
        shot(page, "pb-2-aim.png")
        page.evaluate("() => { __PB__.S.aim = -0.9; }")
        page.wait_for_timeout(300)
        shot(page, "pb-3-bounce.png")

        # 쉬운 조준 (터질 방울 표시)
        page.evaluate("() => { __PB__.S.easy = true; __PB__.S.aim = 0.2; }")
        page.wait_for_timeout(300)
        shot(page, "pb-4-easy.png")

        # 여러 발 쏘며 점수·연출
        page.evaluate("() => { __PB__.S.easy = false; }")
        for a in (0.05, -0.2, 0.35, -0.45, 0.1, 0.6):
            page.evaluate("(a) => { __PB__.S.aim = a; __PB__.fire(); }", a)
            page.wait_for_timeout(700)
        shot(page, "pb-5-play.png")

        # 웃는 얼굴 스테이지
        page.evaluate("() => { __PB__.startStage(11); __PB__.S.aim = 0.1; }")
        page.wait_for_timeout(700)
        shot(page, "pb-5b-smiley.png")

        # 소라껍질 스테이지
        page.evaluate("() => { __PB__.startStage(7); __PB__.S.aim = -0.35; }")
        page.wait_for_timeout(700)
        shot(page, "pb-6-stage8.png")

        # 아케이드
        page.evaluate("() => { __PB__.startArcade(); __PB__.S.aim = 0.15; }")
        page.wait_for_timeout(700)
        shot(page, "pb-7-arcade.png")

        # 대포 클로즈업
        box = page.evaluate("""() => {
          const L = __PB__.L;
          return {x: L.cannonX - L.r * 3, y: L.cannonY - L.r * 5, w: L.r * 8, h: L.r * 7};
        }""")
        page.screenshot(path=os.path.join(SHOT, "pb-8-cannon.png"),
                        clip={"x": max(0, box["x"]), "y": max(0, box["y"]), "width": box["w"], "height": box["h"]})

        # 일시정지 · 스테이지 목록
        page.evaluate("() => { __PB__.startStage(2); }")
        page.wait_for_timeout(300)
        page.click("#btn-pause")
        page.wait_for_timeout(300)
        shot(page, "pb-9-pause.png")
        page.click("#btn-quit")
        page.wait_for_timeout(300)
        page.click("#btn-pick")
        page.wait_for_timeout(400)
        shot(page, "pb-10-stages.png")

        print("상태:", page.evaluate("() => ({phase: __PB__.S.phase, overlay: __PB__.S.overlay})"))
        b.close()

    if errors:
        print("콘솔 오류:")
        for e in errors[:20]:
            print("  -", e)
        sys.exit(1)
    print("콘솔 오류 없음 · 스크린샷:", SHOT)


if __name__ == "__main__":
    main()
