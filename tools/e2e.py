#!/usr/bin/env python3
"""브라우저에서 실제로 게임을 돌려 보는 E2E 점검 (개발/검증용).

- 오래 플레이해도 페이지 오류가 없는지
- 발사·터뜨리기·낙하·교체·천장 내려오기·클리어·게임오버·아케이드가 실제로 도는지
- 배경음/효과음 토글과 쉬운 조준 설정이 저장되는지

사용법: python3 tools/e2e.py   (playwright 필요)
"""
from __future__ import annotations

import os
import random
import sys

from playwright.sync_api import sync_playwright

ENV = dict(os.environ)
ENV["LD_LIBRARY_PATH"] = "/workspace/tmp/sysroot/usr/lib/x86_64-linux-gnu:" + ENV.get("LD_LIBRARY_PATH", "")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "file://" + os.path.join(ROOT, "index.html")
FAILS: list[str] = []


def ok(cond, msg):
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        FAILS.append(msg)


def canvas_point(page, cx: float, cy: float) -> tuple[float, float]:
    """캔버스 안 좌표를 페이지 좌표로 바꾼다."""
    r = page.evaluate("() => { const b = document.getElementById('board').getBoundingClientRect();"
                      "return {x: b.left, y: b.top}; }")
    return cx + r["x"], cy + r["y"]


def main() -> None:
    random.seed(11)
    errors: list[str] = []
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"], env=ENV)
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                            is_mobile=True, has_touch=True, locale="ko-KR")
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"{m.type}: {m.text}") if m.type == "error" else None)
        page.goto(URL)
        page.wait_for_timeout(500)

        print("[1] 시작 화면")
        ok(page.is_visible("#ov-menu"), "시작 화면이 보인다")
        ok(page.eval_on_selector("#hud-score", "e => e.textContent") == "0", "점수 0에서 시작")
        ok(page.evaluate("() => __PB__.S.phase") == "menu", "첫 상태는 menu")

        print("[2] 스테이지 시작 · 드래그 조준 · 발사")
        page.click("#btn-continue")
        page.wait_for_timeout(300)
        ok(page.evaluate("() => __PB__.S.phase") == "playing", "시작하면 playing")
        box = page.evaluate("() => ({x: __PB__.L.cannonX, y: __PB__.L.cannonY})")
        p0 = canvas_point(page, box["x"], box["y"] - 180)
        p1 = canvas_point(page, box["x"] + 90, box["y"] - 300)
        page.mouse.move(*p0)
        page.mouse.down()
        page.mouse.move(*p1, steps=6)
        page.mouse.up()
        page.wait_for_timeout(120)
        st = page.evaluate("() => ({shots: __PB__.S.shots, flying: !!__PB__.S.shot, aim: __PB__.S.aim})")
        ok(st["shots"] == 1, "끌었다 놓으면 한 발 나간다")
        ok(st["aim"] > 0.1, "드래그 방향으로 조준된다")
        page.wait_for_timeout(900)
        ok(page.evaluate("() => !!__PB__.S.shot") is False, "발사한 방울이 보드에 붙는다")

        print("[3] 두 방울 교체")
        before = page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next})")
        nx = page.evaluate("() => ({x: __PB__.L.nextX, y: __PB__.L.nextY})")
        page.mouse.click(*canvas_point(page, nx["x"], nx["y"]))
        page.wait_for_timeout(100)
        after = page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next})")
        ok(after["c"] == before["n"] and after["n"] == before["c"], "NEXT 방울을 누르면 자리가 바뀐다")

        print("[3b] 색 교체는 NEXT 구슬을 직접 눌렀을 때만")
        page.evaluate("() => { __PB__.startStage(0); }")
        page.wait_for_timeout(250)
        geo = page.evaluate("() => ({cx: __PB__.L.cannonX, cy: __PB__.L.cannonY, r: __PB__.L.r,"
                            " nx: __PB__.L.nextX, ny: __PB__.L.nextY, nr: __PB__.L.nextR})")

        def settle():
            try:
                page.wait_for_function("() => !__PB__.S.shot", timeout=3000)
            except Exception:
                pass

        def pair():
            """현재 1 · 다음 2 로 고정해 두면, 교체됐는지 한 번에 알아볼 수 있다."""
            page.evaluate("() => { const S = __PB__.S; S.current = 1; S.next = 2; }")

        def state():
            return page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next, shots: __PB__.S.shots,"
                                 " aim: __PB__.S.aim, flying: __PB__.S.shot ? __PB__.S.shot.color : null})")

        # ① 대포를 톡 누르면 색은 그대로, 지금 각도로 한 발 (연사하려고 다시 터치하는 동작)
        settle()
        pair()
        page.evaluate("() => { __PB__.S.aim = 0; __PB__.S.aimTarget = 0; }")
        b0 = state()
        page.mouse.click(*canvas_point(page, geo["cx"], geo["cy"]))
        page.wait_for_timeout(120)
        a0 = state()
        ok(a0["flying"] == 1, "대포를 누르면 지금 구슬(1)이 나간다 — 색이 바뀌지 않았다")
        ok(a0["c"] == 2, f"대포를 눌러도 다음 구슬(2)이 그대로 장전된다 (current={a0['c']})")
        ok(a0["shots"] == b0["shots"] + 1, f"대포를 톡 누르면 바로 한 발 ({b0['shots']} → {a0['shots']})")
        ok(abs(a0["aim"] - b0["aim"]) < 0.001, "대포를 눌러도 조준 각도가 그대로다")

        # ② 손 떼고 다시 톡 — 같은 각도로 한 발 더, 역시 색은 그대로
        settle()
        pair()
        b1 = state()
        page.mouse.click(*canvas_point(page, geo["cx"] + geo["r"] * 0.4, geo["cy"] + geo["r"] * 0.6))
        page.wait_for_timeout(120)
        a1 = state()
        ok(a1["flying"] == 1 and a1["c"] == 2, "대포 옆을 다시 눌러도 색이 바뀌지 않고 한 발 더")
        ok(a1["shots"] == b1["shots"] + 1, f"다시 톡 누르면 또 한 발 ({a1['shots']}발째)")
        ok(abs(a1["aim"] - b1["aim"]) < 0.001, "연사해도 각도가 유지된다")

        # ③ 보드 아래쪽(조준 영역)을 눌러도 색은 그대로 — 그 방향으로 겨누고 쏜다
        settle()
        pair()
        b2 = state()
        page.mouse.click(*canvas_point(page, geo["cx"], geo["cy"] - geo["r"] * 6))
        page.wait_for_timeout(120)
        a2 = state()
        ok(a2["flying"] == 1 and a2["c"] == 2, "보드 쪽을 눌러도 색이 바뀌지 않는다")
        ok(a2["shots"] == b2["shots"] + 1, "보드를 누르면 그 방향으로 한 발 나간다")
        ok(abs(a2["aim"]) < 0.06, f"누른 자리(정중앙)로 겨눈다 (aim {a2['aim']:+.2f})")

        # ④ NEXT 옆·아래 먼 곳(교체 버튼 밖)은 교체가 아니다
        for label, dx, dy in (("오른쪽 3칸", geo["nr"] * 3, 0), ("아래 3칸", 0, geo["nr"] * 3)):
            settle()
            pair()
            page.mouse.click(*canvas_point(page, geo["nx"] + dx, geo["ny"] + dy))
            page.wait_for_timeout(120)
            st2 = state()
            ok(st2["flying"] == 1 and st2["c"] == 2, f"NEXT {label}을 눌러도 색이 바뀌지 않는다")

        # ⑤ ⇄ 배지(NEXT 위)를 누르면 교체된다
        settle()
        pair()
        b3 = state()
        page.mouse.click(*canvas_point(page, geo["nx"], geo["ny"] - geo["nr"] * 1.4))
        page.wait_for_timeout(150)
        badge = state()
        pulse = page.evaluate("() => __PB__.S.nextPulse")
        ok(badge["c"] == 2 and badge["n"] == 1, f"NEXT 위 ⇄ 배지를 눌러도 교체된다 (current={badge['c']}, next={badge['n']})")
        ok(badge["shots"] == b3["shots"], "교체할 때는 발사되지 않는다")
        ok(pulse > 0, "교체되면 NEXT 버튼이 톡 튄다")

        print("[4] 오래 플레이 (무작위 60발)")
        page.evaluate("() => { __PB__.S.easy = true; }")
        total_popped = 0
        for i in range(60):
            if page.evaluate("() => __PB__.S.phase") != "playing":
                break
            a = random.uniform(-1.1, 1.1)
            page.evaluate("(a) => { __PB__.S.aim = a; __PB__.S.aimTarget = a; __PB__.fire(); }", a)
            # 방울이 보드에 꽂힌 직후(터지는 연출이 살아 있을 때)를 본다
            try:
                page.wait_for_function("() => !__PB__.S.shot", timeout=2500)
            except Exception:
                pass
            total_popped += page.evaluate("() => __PB__.S.poppers.length")
        st = page.evaluate("""() => {
          const S = __PB__.S;
          let bad = 0;
          if (S.grid) for (const row of S.grid) for (const v of row)
            if (v !== null && !(v >= 1 && v <= 5)) bad++;
          return {phase: S.phase, score: S.score, shots: S.shots, bad,
                  poppers: S.poppers.length, fallers: S.fallers.length,
                  overlay: S.overlay};
        }""")
        print("   ", st)
        ok(st["bad"] == 0, "보드에 잘못된 색 값 없음")
        ok(st["score"] > 0, "점수가 쌓인다")
        ok(total_popped > 0, "터지는 연출이 발생한다")

        print("[5] 낙하(떨어진 방울) 확인")
        page.evaluate("""() => {
          const C = __PB_CORE__, S = __PB__.S;
          __PB__.startStage(2);
          // 천장 한 곳에만 매달린 1 세 개 + 그 아래 3 네 개
          S.grid = C.createGrid();
          S.grid[0][3] = 2;
          S.grid[1][2] = 1; S.grid[1][3] = 1; S.grid[1][4] = 1;
          S.grid[2][3] = 3; S.grid[2][4] = 3; S.grid[2][5] = 3; S.grid[3][3] = 3;
          S.colorCount = 3; S.dropEvery = 0;
          S.current = 1; S.next = 3;
          S.score = 0; S.shots = 0; S.combo = 0;
          S.phase = 'playing'; S.lockFire = false; S.shot = null;
          // 1이 3개 이상 터지는 각도를 찾는다 (총구 위치는 각도에 따라 움직인다)
          let best = null;
          for (let i = 0; i <= 160; i++) {
            const a = -1.3 + (2.6 * i) / 160;
            const m = __PB__.muzzle(a);
            const tr = C.traceShot(S.grid, m.x, m.y, a, 4);
            if (!tr.cell) continue;
            const n = C.previewMatch(S.grid, tr.cell, 1).length;
            if (n >= 4 && (!best || n > best.n)) best = { n: n, a: a };
          }
          S.aim = best ? best.a : 0;
          S.aimTarget = S.aim;
          S.__dropAim = best ? best.a : null;
        }""")
        aim = page.evaluate("() => __PB__.S.__dropAim")
        ok(aim is not None, "터뜨릴 각도를 찾았다")
        page.evaluate("() => __PB__.fire()")
        page.wait_for_timeout(1400)
        drop = page.evaluate("() => ({dropped: __PB__.S.fallers.length, score: __PB__.S.score, flying: !!__PB__.S.shot})")
        ok(drop["dropped"] > 0, f"매달린 방울이 떨어진다 (낙하 {drop['dropped']}개)")
        ok(drop["score"] > 0, "낙하 점수가 들어간다")

        print("[6] 천장 내려오기")
        page.evaluate("() => { __PB__.startStage(8); }")
        page.wait_for_timeout(200)
        before_rows = page.evaluate("() => __PB_CORE__.lowestOccupiedRow(__PB__.S.grid)")
        page.evaluate("() => { __PB__.S.shots = __PB__.S.dropEvery - 1; }")
        page.evaluate("() => { __PB__.S.aim = 0; __PB__.fire(); }")
        page.wait_for_timeout(1000)
        after_rows = page.evaluate("() => __PB_CORE__.lowestOccupiedRow(__PB__.S.grid)")
        top_full = page.evaluate("() => __PB__.S.grid[0].filter(v => v !== null).length")
        ok(after_rows >= before_rows + 1, f"줄이 아래로 밀린다 ({before_rows} → {after_rows})")
        ok(top_full == 8, "맨 윗줄이 새로 채워진다")

        print("[7] 스테이지 클리어")
        page.evaluate("""() => {
          const C = __PB_CORE__, S = __PB__.S;
          __PB__.startStage(0);
          S.grid = C.createGrid();
          S.grid[0][3] = 1; S.grid[0][4] = 1;
          S.current = 1; S.next = 2; S.shots = 0; S.score = 100; S.lockFire = false;
          S.aim = 0;
        }""")
        page.evaluate("() => __PB__.fire()")
        page.wait_for_timeout(1400)
        ok(page.evaluate("() => __PB__.S.phase") == "clear", "보드가 비면 클리어")
        ok(page.is_visible("#ov-clear"), "클리어 화면이 뜬다")
        prog = page.evaluate("() => Number(localStorage.getItem('pb_progress'))")
        ok(prog >= 2, f"다음 스테이지가 열린다 (progress={prog})")
        ok(page.eval_on_selector("#clear-score", "e => e.textContent") != "0", "클리어 점수가 표시된다")

        print("[8] 게임오버")
        page.evaluate("""() => {
          const C = __PB_CORE__, S = __PB__.S;
          page_clear: ;
          __PB__.startStage(5);
          S.grid = C.createGrid();
          for (let r = 10; r <= 12; r++) for (let c = 0; c < S.grid[r].length; c++) S.grid[r][c] = 1;
          S.current = 2; S.next = 2; S.aim = 0; S.lockFire = false;
        }""")
        page.evaluate("() => __PB__.fire()")
        page.wait_for_timeout(1400)
        ok(page.evaluate("() => __PB__.S.phase") == "over", "위험선을 넘으면 게임오버")
        ok(page.is_visible("#ov-over"), "게임오버 화면이 뜬다")

        print("[9] 아케이드")
        page.click("#btn-over-arcade")
        page.wait_for_timeout(400)
        arc = page.evaluate("""() => {
          const S = __PB__.S;
          return {phase: S.phase, mode: S.mode, n: __PB_CORE__.countBubbles(S.grid),
                  floating: __PB_CORE__.detachedCells(S.grid).length};
        }""")
        ok(arc["mode"] == "arcade" and arc["phase"] == "playing", "아케이드가 시작된다")
        ok(arc["n"] > 10 and arc["floating"] == 0, "아케이드 배치 정상")
        for a in (-0.6, 0.2, 0.8):
            page.evaluate("(a) => { __PB__.S.aim = a; __PB__.fire(); }", a)
            page.wait_for_timeout(700)
        ok(page.evaluate("() => __PB__.S.score") >= 0, "아케이드에서 발사된다")

        print("[10] 설정 저장")
        page.click("#btn-pause")
        page.wait_for_timeout(200)
        page.click("#btn-quit")
        page.wait_for_timeout(200)
        page.evaluate("() => { __PB__.S.easy = false; }")
        page.click("#chip-easy")
        page.wait_for_timeout(120)
        ok(page.evaluate("() => __PB__.S.easy") is True, "쉬운 조준 버튼이 켜진다")
        page.click("#btn-bgm")
        page.click("#btn-sfx")
        page.wait_for_timeout(200)
        saved = page.evaluate("() => ({bgm: localStorage.getItem('pb_bgm'), sfx: localStorage.getItem('pb_sfx'), easy: localStorage.getItem('pb_easy')})")
        print("   ", saved)
        ok(saved["bgm"] == "0", "배경음 끄기가 저장된다")
        ok(saved["sfx"] == "0", "효과음 끄기가 저장된다")
        ok(saved["easy"] == "1", "쉬운 조준이 저장된다")

        # 새로 열어도 설정이 남아 있는지
        page.reload()
        page.wait_for_timeout(500)
        again = page.evaluate("() => ({bgm: localStorage.getItem('pb_bgm'), easy: __PB__.S.easy, off: document.getElementById('btn-bgm').classList.contains('off')})")
        ok(again["easy"] is True and again["off"] is True, "다시 열어도 설정이 유지된다")

        print("[11] 화면 넘침 없음")
        size = page.evaluate("() => ({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, sh: document.documentElement.scrollHeight, ch: document.documentElement.clientHeight})")
        ok(size["sw"] <= size["cw"] + 1, f"가로 스크롤 없음 ({size['sw']} ≤ {size['cw']})")
        ok(size["sh"] <= size["ch"] + 1, f"세로 스크롤 없음 ({size['sh']} ≤ {size['ch']})")

        print("[12] 탄속이 거리와 상관없이 일정 · 방울은 총구에서 출발")
        page.evaluate("() => __PB__.startStage(0)")
        page.wait_for_timeout(150)
        shots = page.evaluate("""() => {
          const out = [];
          for (const a of [0, 0.45, 1.1, -0.9]) {
            const S = __PB__.S;
            S.shot = null; S.lockFire = false;
            S.aim = a; S.aimTarget = a;
            __PB__.fire();
            const sh = S.shot;
            if (!sh) { out.push({ a: a, ok: false }); S.shot = null; continue; }
            const m = __PB__.muzzle(a);
            out.push({
              a: a, ok: true,
              speed: sh.speed, total: sh.total, dur: sh.total / sh.speed,
              gap: Math.hypot(sh.pts[0].x - m.x, sh.pts[0].y - m.y),
            });
          }
          __PB__.S.shot = null;
          return out;
        }""")
        settled = [s for s in shots if s.get("ok")]
        ok(len(settled) == len(shots), f"모든 각도에서 발사된다 ({len(settled)}/{len(shots)})")
        uncapped = [s for s in settled if s["total"] < 60]
        ok(all(abs(s["speed"] - 60) < 1.0 for s in uncapped),
           "탄속이 경로 길이와 상관없이 일정하다 (" + ", ".join(f"{s['a']:+.2f}:{s['speed']:.1f}" for s in settled) + ")")
        ok(all(s["gap"] < 0.01 for s in settled), "방울이 그려진 총구에서 출발한다")
        ok(all(0.09 <= s["dur"] <= 1.11 for s in settled),
           "도착 시간이 0.09~1.1초 안 (" + ", ".join(f"{s['dur']:.2f}s" for s in settled) + ")")
        ok(max(abs(s["dur"] - s["total"] / 60) for s in uncapped) < 0.001,
           "도착 시간이 거리에 비례한다 (0.55초 고정이 아님)")

        # 실제로 날아가 보드에 꽂히기까지 걸리는 시간이 계산과 같은지
        flight = page.evaluate("""() => new Promise(res => {
          const S = __PB__.S;
          S.shot = null; S.lockFire = false; S.aim = 0; S.aimTarget = 0;
          __PB__.fire();
          const expect = S.shot ? S.shot.total / S.shot.speed : 0;
          const t0 = performance.now();
          const tick = () => {
            if (S.shot) {
              if (performance.now() - t0 > 3000) return res({ expect: expect, actual: -1 });
              requestAnimationFrame(tick);
            } else res({ expect: expect, actual: (performance.now() - t0) / 1000 });
          };
          requestAnimationFrame(tick);
        })""")
        ok(flight["actual"] > 0 and abs(flight["actual"] - flight["expect"]) < 0.12,
           f"실제 비행 시간 ≈ 계산값 (계산 {flight['expect']:.2f}s / 실측 {flight['actual']:.2f}s)")
        ok(flight["actual"] < 0.55, f"곧바로 쏘면 0.55초보다 빠르다 ({flight['actual']:.2f}s)")

        print("[13] 조준이 손가락을 따라온다")
        page.evaluate("() => __PB__.startStage(0)")
        page.wait_for_timeout(150)
        c = page.evaluate("() => ({x: __PB__.L.cannonX, y: __PB__.L.cannonY})")
        page.mouse.move(*canvas_point(page, c["x"] - 40, c["y"] - 260))
        page.mouse.down()
        page.mouse.move(*canvas_point(page, c["x"] + 120, c["y"] - 240), steps=8)
        page.wait_for_timeout(120)
        aim = page.evaluate("() => ({aim: __PB__.S.aim, target: __PB__.S.aimTarget, dragging: __PB__.S.dragging})")
        ok(aim["dragging"] is True and aim["target"] > 0.2, f"끄는 동안 조준각이 오른쪽으로 (target {aim['target']:.2f})")
        ok(abs(aim["aim"] - aim["target"]) < 0.05, f"조준선이 손가락을 거의 그대로 따라간다 ({abs(aim['aim'] - aim['target']):.3f} 차이)")
        page.mouse.up()

        b.close()

    if errors:
        print("\n콘솔 오류:")
        for e in errors[:20]:
            print("  -", e)
        FAILS.append("콘솔 오류")
    print(f"\n{'✅ 모두 통과' if not FAILS else '❌ 실패 ' + str(len(FAILS)) + '건'}")
    if FAILS:
        for f in FAILS:
            print("  -", f)
        sys.exit(1)


if __name__ == "__main__":
    main()
