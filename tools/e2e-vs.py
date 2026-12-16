#!/usr/bin/env python3
"""퍼즐 버블 대전 E2E 점검 (개발/검증용, 배포물 아님).

app.py 백엔드를 임시 폴더로 띄우고, 브라우저 두 대(피클 두 사람)로
방 만들기 → 코드로 참가 → 둘 다 준비 → 3·2·1 → 플레이 → 상대 미니 보드 →
콤보로 방해 보내기 → 승패 판정까지 실제로 돌려 본다.

  python3 tools/e2e-vs.py

플랫폼은 fetch 에 X-User 를 붙여 주지만 로컬 점검에서는 그게 없으므로,
테스트 서버가 쿠키(pb_user)를 읽어 X-User 로 바꿔 준다.
"""
from __future__ import annotations

import os
import sys
import threading
import time

from playwright.sync_api import sync_playwright

ENV = dict(os.environ)
ENV["LD_LIBRARY_PATH"] = "/workspace/tmp/sysroot/usr/lib/x86_64-linux-gnu:" + ENV.get("LD_LIBRARY_PATH", "")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOT = os.path.join(os.path.dirname(os.path.dirname(ROOT)), "browser")
PORT = 8917
BASE = f"http://127.0.0.1:{PORT}"

FAILS: list[str] = []


def ok(cond, msg):
    print(("  [OK] " if cond else "  [XX] ") + msg)
    if not cond:
        FAILS.append(msg)


def wait_until(page, expr, timeout=8000, step=150):
    """페이지 안 조건이 참이 될 때까지 — 네트워크 1.2초 주기를 기다려 준다."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if page.evaluate(expr):
                return True
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(step)
    return False


def make_server():
    """index.html · sounds · api 를 한 포트로 — X-User 는 쿠키에서."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("pb_backend", os.path.join(ROOT, "app.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    from flask import request, send_from_directory
    flask_app = mod.app

    @flask_app.get("/")
    def page():
        return send_from_directory(ROOT, "index.html")

    @flask_app.get("/sounds/<path:name>")
    def sounds(name):
        return send_from_directory(os.path.join(ROOT, "sounds"), name)

    @flask_app.before_request
    def who():
        if not request.headers.get("X-User"):
            user = request.cookies.get("pb_user")
            if user:
                request.environ["HTTP_X_USER"] = user

    return flask_app


def main() -> None:
    os.makedirs(SHOT, exist_ok=True)
    import logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    flask_app = make_server()
    threading.Thread(
        target=lambda: flask_app.run(port=PORT, use_reloader=False, threaded=True),
        daemon=True,
    ).start()
    time.sleep(1.2)
    print("[0] 서버 준비", BASE, flush=True)

    errors: list[str] = []
    with sync_playwright() as p:
        print("  ... 브라우저 시작", flush=True)
        b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"], env=ENV)
        ctx_a = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                              is_mobile=True, has_touch=True, locale="ko-KR")
        ctx_b = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                              is_mobile=True, has_touch=True, locale="ko-KR")
        ctx_a.add_cookies([{"name": "pb_user", "value": "u-suhyung", "url": BASE}])
        ctx_b.add_cookies([{"name": "pb_user", "value": "u-sohee", "url": BASE}])
        a = ctx_a.new_page()
        bb = ctx_b.new_page()
        for pg, tag in ((a, "A"), (bb, "B")):
            pg.on("pageerror", lambda e, t=tag: errors.append(f"{t} pageerror: {e}"))
            pg.on("console", lambda m, t=tag: errors.append(f"{t} {m.type}: {m.text}") if m.type == "error" else None)
            pg.goto(BASE + "/", wait_until="domcontentloaded", timeout=20000)
            pg.wait_for_timeout(900)
            print(f"  ... {tag} 페이지 열림", flush=True)

        print("[1] 모드 전환")
        ok(a.is_visible("#tab-vs"), "피클 대전 탭이 보인다")
        a.click("#tab-vs")
        a.wait_for_timeout(600)
        ok(a.is_visible("#ov-vs"), "대전 로비가 열린다")
        ok(a.evaluate("() => __PB__.S.mode") == "vs", "모드가 vs")

        print("[2] 방 만들기 / 코드로 참가")
        a.fill("#vs-name", "수형")
        a.click("#btn-vs-create")
        a.wait_for_timeout(900)
        code = a.evaluate("() => __PB__.VS.code")
        ok(bool(code) and len(code) == 5, f"방 코드 {code}")
        ok(a.is_visible("#vs-pane-wait"), "대기 화면으로 바뀐다")
        a.screenshot(path=os.path.join(SHOT, "pb-vs-1-wait.png"))

        bb.click("#tab-vs")
        bb.wait_for_timeout(500)
        bb.fill("#vs-name", "소희")
        bb.fill("#vs-code", code)
        bb.click("#btn-vs-join")
        bb.wait_for_timeout(900)
        ok(bb.evaluate("() => __PB__.VS.slot") == 2, "B 는 2P 로 들어왔다")
        ok(bb.evaluate("() => __PB__.VS.foe.name") == "수형", "B 화면에 상대 이름이 보인다")
        ok(wait_until(a, "() => __PB__.VS.foe.name === '소희'", 5000), "A 화면에도 상대가 들어온 것이 보인다")

        print("[3] 둘 다 준비 → 3 2 1")
        a.click("#btn-vs-ready")
        a.wait_for_timeout(400)
        bb.click("#btn-vs-ready")
        ok(wait_until(a, "() => __PB__.VS.status === 'countdown'"), "A 도 카운트다운 상태를 받았다")
        ok(wait_until(bb, "() => __PB__.VS.status === 'countdown'"), "B 도 카운트다운 상태")
        ok(a.is_visible("#ov-count"), "A 에 카운트다운이 뜬다")
        ok(bb.is_visible("#ov-count"), "B 에도 카운트다운이 뜬다")
        sa = a.evaluate("() => ({start: __PB__.VS.startAt, skew: __PB__.VS.skew})")
        sb = bb.evaluate("() => ({start: __PB__.VS.startAt, skew: __PB__.VS.skew})")
        ok(sa["start"] > 0 and sa["start"] == sb["start"], f"두 화면의 시작 시각이 같다 ({sa['start']})")
        a.screenshot(path=os.path.join(SHOT, "pb-vs-2-count.png"))
        ok(wait_until(a, "() => __PB__.S.phase === 'playing'", 9000), "A 시작")
        ok(wait_until(bb, "() => __PB__.S.phase === 'playing'", 9000), "B 시작")
        ga = a.evaluate("() => __PB__.C.encodeBoard(__PB__.S.grid)")
        gb = bb.evaluate("() => __PB__.C.encodeBoard(__PB__.S.grid)")
        ok(ga == gb, "두 사람의 시작 보드가 같다(같은 시드)")
        # 이 점검은 대전 배관(방·준비·동기화·방해·승패)을 보는 것이라
        # 10초 자동 발사와 천장 낙하의 시간 압박은 잠시 꺼 둔다(제품 기본값은 켜짐)
        for pg in (a, bb):
            pg.evaluate("() => { __PB__.S.timeLimit = false; __PB__.S.dropSec = 9999; }")

        print("[4] 왼쪽 위 상대 미니 보드")
        ok(a.is_visible("#foe"), "A 화면 왼쪽 위에 상대 패널")
        box = a.evaluate("() => { const r = document.getElementById('foe').getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height}; }")
        ok(box["x"] < 30 and box["y"] < 90, f"패널이 왼쪽 위 (x={box['x']:.0f}, y={box['y']:.0f})")
        bb.evaluate("() => { __PB__.S.aim = 0.1; __PB__.fire(); }")
        ok(wait_until(a, "() => __PB__.VS.foe.grid && __PB__.C.countBubbles(__PB__.VS.foe.grid) > 0", 6000),
           "A 의 미니 보드에 상대 방울이 그려진다")
        a.screenshot(path=os.path.join(SHOT, "pb-vs-3-play.png"))

        print("[5] 콤보 → 방해 → 한 줄 밀림")
        a.evaluate("() => __PB__.sendAttack(6)")
        a.wait_for_timeout(300)
        ok(a.evaluate("() => __PB__.VS.me.sent") >= 6, "A 가 방해를 보냈다")
        ok(wait_until(bb, "() => __PB__.VS.incoming > 0 || __PB__.VS.me.applied >= 6", 8000),
           "B 가 방해 신호를 받았다")
        applied = bb.evaluate("() => __PB__.VS.me.applied")
        ok(applied >= 6, f"B 보드에 한 줄이 밀려들어왔다 (applied {applied})")
        bb.screenshot(path=os.path.join(SHOT, "pb-vs-4-garbage.png"))

        print("[6] 한쪽이 무너지면 승패")
        # B 보드를 마감선까지 채우고 실제로 한 발 쏘아 게임오버(vsLose → 서버 동기화)가 나게 한다
        bb.bring_to_front()
        bb.evaluate("""() => {
          const S = __PB__.S;
          for (let r = 10; r <= 12; r++) for (let c = 0; c < S.grid[r].length; c++) S.grid[r][c] = 2;
          S.current = 1; S.next = 1; S.aim = 0.3; S.aimTarget = 0.3; S.timeLimit = false; S.dropSec = 9999;
          S.shot = null; S.lockFire = false;
        }""")
        bb.evaluate("() => __PB__.fire()")
        ok(wait_until(bb, "() => __PB__.S.phase === 'result'", 7000), "B 는 마감선에 닿아 무너진다")
        a.bring_to_front()
        ok(wait_until(a, "() => __PB__.S.phase === 'result'", 9000), "A 는 결과 화면")
        ok("이겼" in a.evaluate("() => document.getElementById('result-title').textContent"), "A 가 승리")
        ok("아쉬" in bb.evaluate("() => document.getElementById('result-title').textContent"), "B 는 패배")
        a.screenshot(path=os.path.join(SHOT, "pb-vs-5-result.png"))

        print("[7] 연습 상대")
        a.bring_to_front()
        a.click("#btn-result-lobby")
        a.wait_for_timeout(700)
        a.click("#btn-vs-bot")
        a.wait_for_timeout(300)
        a.click("#btn-bot-start")
        a.wait_for_timeout(2600)
        ok(a.evaluate("() => __PB__.S.phase") == "playing", "연습 대전이 시작된다")
        ok(a.evaluate("() => __PB__.VS.foe.name") == "연습 상대", "상대 이름은 연습 상대")
        ok(a.evaluate("() => __PB__.C.countBubbles(__PB__.VS.foe.grid)") > 0, "연습 상대 보드가 그려진다")
        a.wait_for_timeout(3000)
        a.screenshot(path=os.path.join(SHOT, "pb-vs-6-bot.png"))

        print("[8] 혼자 하기는 그대로")
        # 플레이 중에는 모드 탭이 숨는다 — 일시정지 → 대전 나가기 → 로비 닫기로 돌아온다
        a.click("#btn-pause")
        a.wait_for_timeout(250)
        a.click("#btn-quit")
        a.wait_for_timeout(800)
        ok(a.is_visible("#ov-vs"), "대전 나가기 → 로비")
        a.click("#btn-vs-close")
        a.wait_for_timeout(450)
        ok(a.is_visible("#ov-menu"), "로비 닫기 → 혼자 하기 메뉴")
        a.click("#btn-continue")
        a.wait_for_timeout(700)
        ok(a.evaluate("() => __PB__.S.phase") == "playing", "스테이지 시작")
        ok(a.evaluate("() => __PB__.S.mode") == "solo", "혼자 하기 모드")
        ok(a.evaluate("() => __PB__.L.gutter") == 0, "상대 패널 자리를 비우지 않는다")
        a.screenshot(path=os.path.join(SHOT, "pb-vs-7-solo.png"))

        b.close()

    if errors:
        print("\n콘솔 오류:")
        for e in errors[:12]:
            print("  -", e)
    else:
        print("\n콘솔 오류 없음")
    if FAILS or errors:
        print(f"\n[X] 실패 {len(FAILS)} · 오류 {len(errors)}")
        sys.exit(1)
    print("\n[OK] 대전 E2E 통과 · 스크린샷:", SHOT)


if __name__ == "__main__":
    main()
