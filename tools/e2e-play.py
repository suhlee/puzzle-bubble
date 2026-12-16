#!/usr/bin/env python3
"""퍼즐 버블 — 실전 플레이 전체 점검 (390×844 아이폰 세로 · 터치 조작).

브라우저에서 실제 손가락 제스처(CDP touch)로 조준·발사·NEXT 교체를 하며
혼자 하기(스테이지·아케이드) / 연습 상대(AI 대전) / 원격 피클 대전을 끝까지
플레이하고, 원작 규칙·레이아웃·WebGL 꺼진 환경을 함께 확인한다.

  python3 tools/e2e-play.py

스크린샷은 downloads/puzzle-bubble-2026-12-16/ 에 저장한다.
"""
from __future__ import annotations

import importlib.util
import json
import math
import os
import sys
import threading
import time

from playwright.sync_api import sync_playwright

ENV = dict(os.environ)
ENV["LD_LIBRARY_PATH"] = "/workspace/tmp/sysroot/usr/lib/x86_64-linux-gnu:" + ENV.get("LD_LIBRARY_PATH", "")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.path.dirname(os.path.dirname(ROOT))
SHOTS = os.path.join(WS, "downloads", "puzzle-bubble-2026-12-16")
PORT = 8933
BASE = f"http://127.0.0.1:{PORT}"

FAILS: list[str] = []
NOTES: list[str] = []
ERRORS: list[str] = []
NETBAD: list[str] = []


def check(cond, msg):
    print(("  OK   " if cond else "  FAIL ") + msg, flush=True)
    if not cond:
        FAILS.append(msg)
    return bool(cond)


def note(msg):
    NOTES.append(msg)
    print("  note " + msg, flush=True)


def shot(page, name):
    os.makedirs(SHOTS, exist_ok=True)
    path = os.path.join(SHOTS, name)
    page.screenshot(path=path)
    print("  shot " + path, flush=True)
    return path


# ------------------------------------------------------------------ 서버
def make_server():
    spec = importlib.util.spec_from_file_location("pb_backend_play", os.path.join(ROOT, "app.py"))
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


# ------------------------------------------------------------------ 터치
class Touch:
    """CDP Input.dispatchTouchEvent — 진짜 터치 포인터(pointerType='touch')를 보낸다."""

    def __init__(self, page):
        self.page = page
        self.cdp = page.context.new_cdp_session(page)

    def start(self, x, y):
        self.cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y, "id": 1}]})

    def move(self, x, y):
        self.cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y, "id": 1}]})

    def end(self):
        self.cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    def tap(self, x, y, hold=40):
        self.start(x, y)
        self.page.wait_for_timeout(hold)
        self.end()
        self.page.wait_for_timeout(30)


# ------------------------------------------------------------------ 해법사
SOLVER_JS = r"""
(() => {
  const C = __PB_CORE__;
  function make() {
    function evalAngle(S, a, color) {
      const m = __PB__.muzzle(a);
      const tr = C.traceShot(S.grid, m.x, m.y, a, 40);
      if (!tr.cell) return null;
      const copy = S.grid.map(r => r.slice());
      const res = C.resolveShot(copy, tr.cell, color, S.combo + 1);
      const lowest = C.lowestOccupiedRow(copy);
      let val;
      if (res.cleared) val = 1e8 + res.score;
      else if (res.popped.length) val = 1e6 + res.score * 10 + res.dropped.length * 60 + res.popped.length * 15;
      else {
        let adj = 0;
        const ns = C.neighbours(tr.cell.r, tr.cell.c);
        for (let i = 0; i < ns.length; i++) if (S.grid[ns[i][0]][ns[i][1]] === color) adj++;
        val = adj * 12 - tr.cell.r * 1.2 - tr.bounces.length * 0.05;
        if (lowest >= C.DANGER_ROW - 1) val -= 400;
      }
      if (lowest >= C.DANGER_ROW) val -= 1e9;
      return { a: a, val: val, cell: tr.cell, bounces: tr.bounces.length, popped: res.popped.length,
               dropped: res.dropped.length, cleared: res.cleared, score: res.score, lowest: lowest };
    }
    function best(color) {
      const S = __PB__.S;
      if (!S.grid) return null;
      let top = null;
      for (let i = 0; i <= 480; i++) {
        const a = -1.32 + 2.64 * i / 480;
        const r = evalAngle(S, a, color);
        if (r && (!top || r.val > top.val)) top = r;
      }
      if (top) {
        const c = top.a;
        for (let j = -8; j <= 8; j++) {
          const a = Math.max(-1.32, Math.min(1.32, c + j * 0.0007));
          const r = evalAngle(S, a, color);
          if (r && r.val > top.val) top = r;
        }
      }
      return top;
    }
    /* 지금 구슬로 제일 좋은 한 수. 지금 색이 안 터지는데 다음 색이 터지면 NEXT 교체를 고른다. */
    function plan() {
      const S = __PB__.S;
      const C = __PB_CORE__;
      const cur = best(S.current);
      let useNext = false, pick = cur;
      if (!cur || (cur.popped === 0 && !cur.cleared)) {
        const nx = best(S.next);
        if (nx && (nx.popped > 0 || nx.cleared)) { pick = nx; useNext = true; }
      }
      if (!pick) return null;
      return Object.assign({ useNext: useNext, color: useNext ? S.next : S.current }, pick);
    }
    /* 방해를 보내려면 큰 콤보(4개 이상 터뜨리기/낙하)가 필요하다 — 그걸 최우선으로 노린다 */
    function planAttack() {
      const S = __PB__.S;
      const cur = best(S.current);
      let pick = cur, useNext = false;
      if (!cur || cur.popped < 4 && cur.dropped < 4) {
        const nx = best(S.next);
        if (nx && (nx.popped >= 4 || nx.dropped >= 4)) { pick = nx; useNext = true; }
      }
      if (!pick) return null;
      return Object.assign({ useNext: useNext, color: useNext ? S.next : S.current }, pick);
    }
    return { best: best, plan: plan, planAttack: planAttack };
  }
  window.__pbSolver = make();
  return true;
})()
"""

GEOM_JS = r"""
() => {
  const b = document.getElementById('board').getBoundingClientRect();
  const L = __PB__.L;
  return { left: b.left + L.left, top: b.top + L.top, r: L.r,
           yC: (L.cannonY - L.top) / L.r, cx: b.left + L.cannonX, cy: b.top + L.cannonY,
           nextX: b.left + L.nextX, nextY: b.top + L.nextY, nextR: L.nextR,
           board: { left: b.left, top: b.top, w: b.width, h: b.height }, Lh: L.h, Lw: L.w, Ltop: L.top };
}
"""

LAYOUT_JS = r"""
() => {
  const out = [];
  const vw = innerWidth, vh = innerHeight;
  const de = document.documentElement;
  if (de.scrollWidth > vw + 1) out.push('가로 스크롤 ' + de.scrollWidth + ' > ' + vw);
  if (de.scrollHeight > vh + 1) out.push('세로 스크롤 ' + de.scrollHeight + ' > ' + vh);
  if (document.body.scrollWidth > vw + 1) out.push('body 가로 넘침 ' + document.body.scrollWidth);
  if (document.body.scrollHeight > vh + 1) out.push('body 세로 넘침 ' + document.body.scrollHeight);
  function clipped(el) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const hides = cs.overflowX === 'hidden' || cs.overflowY === 'hidden';
    const leaf = el.children.length === 0 && (el.textContent || '').trim().length > 0;
    if (!leaf || !hides) return false;
    if (el.classList.contains('foe-name')) return false;       // 이름은 말줄임 대신 긴 이름만 줄임
    return el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1;
  }
  for (const o of document.querySelectorAll('.overlay.show')) {
    const card = o.querySelector('.ov-card');
    if (!card) continue;
    const r = card.getBoundingClientRect();
    if (r.top < -1 || r.bottom > vh + 1 || r.left < -1 || r.right > vw + 1)
      out.push(o.id + ' 카드가 화면 밖 ' + JSON.stringify([Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]));
    if (o.scrollHeight > o.clientHeight + 1) out.push(o.id + ' 오버레이 내부 스크롤 ' + o.scrollHeight + '>' + o.clientHeight);
    if (o.scrollWidth > o.clientWidth + 1) out.push(o.id + ' 오버레이 가로 스크롤');
    for (const el of card.querySelectorAll('button, input, .tag, .tiny, .hint, .howto, h2, .title, .best, .score-big, .vs-score, .room-code, .logo')) {
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      const b = el.getBoundingClientRect();
      if (b.width < 1 || b.height < 1) continue;
      if (b.left < r.left - 1 || b.right > r.right + 1 || b.top < r.top - 1 || b.bottom > r.bottom + 1)
        out.push(o.id + ' 자식이 카드 밖으로: ' + (el.id || el.className || el.tagName));
    }
  }
  for (const el of document.querySelectorAll('body *')) {
    if (!clipped(el)) continue;
    out.push('텍스트 잘림: ' + (el.id || el.className || el.tagName) + ' "' + el.textContent.trim().slice(0, 24) + '"');
  }
  const hud = document.querySelector('.hud').getBoundingClientRect();
  const tabs = document.getElementById('mode-tabs');
  const tabsShown = getComputedStyle(tabs).display !== 'none';
  const brd = document.getElementById('board').getBoundingClientRect();
  const wrap = document.getElementById('stage-wrap').getBoundingClientRect();
  if (tabsShown) {
    const t = tabs.getBoundingClientRect();
    if (hud.bottom > t.top + 1) out.push('HUD 와 모드 탭이 겹침');
    if (t.bottom > brd.top + 1) out.push('모드 탭과 보드가 겹침');
    if (t.right > vw + 1 || t.left < -1) out.push('모드 탭 가로 넘침');
  }
  if (Math.abs(brd.height - wrap.height) > 1.5) out.push('캔버스 높이 ' + brd.height + ' ≠ 무대 ' + wrap.height);
  if (Math.abs(brd.width - wrap.width) > 1.5) out.push('캔버스 너비 ' + brd.width + ' ≠ 무대 ' + wrap.width);
  const L = __PB__.L;
  if (Math.abs(L.h - wrap.height) > 1.5) out.push('논리 높이 L.h ' + L.h + ' ≠ 무대 ' + wrap.height);
  if (Math.abs(L.w - wrap.width) > 1.5) out.push('논리 너비 L.w ' + L.w + ' ≠ 무대 ' + wrap.width);
  const foe = document.getElementById('foe');
  if (!foe.hidden) {
    const f = foe.getBoundingClientRect();
    if (f.left < -1 || f.top < -1) out.push('상대 패널 화면 밖');
    if (f.right > L.left + Math.max(0, L.gutter) + 2 && f.right > L.left + 2)
      out.push('상대 패널이 보드 그림과 겹침 ' + Math.round(f.right) + ' > ' + Math.round(L.left));
    if (f.right > vw + 1 || f.bottom > vh + 1) out.push('상대 패널 화면 밖(오른쪽/아래)');
    const fb = document.getElementById('foe-board').getBoundingClientRect();
    if (fb.width < 30 || fb.height < 40) out.push('상대 미니 보드가 너무 작음 ' + fb.width + 'x' + fb.height);
    const nameEl = document.getElementById('foe-name');
    if (nameEl.scrollWidth > nameEl.clientWidth + 1 && (nameEl.textContent || '').length <= 4)
      out.push('상대 이름이 잘림(짧은 이름인데도)');
  }
  return out;
}
"""

RENDER_STATS_JS = r"""
() => {
  const c = document.getElementById('board');
  if (!c || !c.width) return {ok:false};
  const g = c.getContext('2d');
  const w = c.width, h = c.height;
  const data = g.getImageData(0, 0, w, h).data;
  let opaque = 0, sum = 0, samples = 0;
  const colors = new Set();
  const step = Math.max(1, Math.floor((w * h) / 4000));
  for (let i = 0; i < w * h; i += step) {
    const p = i * 4;
    const r = data[p], gg = data[p+1], b = data[p+2], a = data[p+3];
    if (a > 0) opaque++;
    sum += r + gg + b;
    samples++;
    colors.add(((r >> 4) << 8) | ((gg >> 4) << 4) | (b >> 4));
  }
  return {ok:true, w:w, h:h, opaque:opaque, samples:samples, avg: sum / Math.max(1, samples), colors: colors.size};
}
"""


class Game:
    """한 페이지를 터치로 조작하는 도우미."""

    def __init__(self, page, tag=""):
        self.page = page
        self.tag = tag
        self.touch = Touch(page)
        page.evaluate(SOLVER_JS)

    def geom(self):
        return self.page.evaluate(GEOM_JS)

    def point(self, angle, dist):
        g = self.geom()
        ux = 8 + math.sin(angle) * dist       # COLS = 8
        uy = g["yC"] - math.cos(angle) * dist
        return g["left"] + ux * g["r"], g["top"] + uy * g["r"]

    def wait_idle(self, timeout=3000):
        self.page.wait_for_function(
            "() => __PB__.S.phase === 'playing' && !__PB__.S.shot && !__PB__.S.lockFire && !__PB__.S.overlay",
            timeout=timeout)

    def drag_fire(self, angle):
        """조준점을 손가락으로 끌어다 놓고 떼어 발사한다 (진짜 드래그 제스처)."""
        self.wait_idle()
        before = self.page.evaluate("() => ({shots: __PB__.S.shots, bubbles: __PB_CORE__.countBubbles(__PB__.S.grid), score: __PB__.S.score, combo: __PB__.S.combo, current: __PB__.S.current})")
        sx, sy = self.point(0.0, 9.0)
        tx, ty = self.point(angle, 6.0)
        self.touch.start(sx, sy)
        self.page.wait_for_timeout(24)
        for i in range(1, 6):
            self.touch.move(sx + (tx - sx) * i / 5, sy + (ty - sy) * i / 5)
            self.page.wait_for_timeout(16)
        self.page.wait_for_timeout(30)
        self.touch.end()
        self.page.wait_for_function(
            "(n) => __PB__.S.shots > n && !__PB__.S.shot", arg=before["shots"], timeout=5000)
        self.page.wait_for_timeout(30)
        after = self.page.evaluate("() => ({shots: __PB__.S.shots, bubbles: __PB_CORE__.countBubbles(__PB__.S.grid), score: __PB__.S.score, combo: __PB__.S.combo, phase: __PB__.S.phase, fallers: __PB__.S.fallers.length, poppers: __PB__.S.poppers.length})")
        return before, after

    def tap_next(self, on_badge=False):
        g = self.geom()
        y = g["nextY"] - (g["nextR"] * 1.4 if on_badge else 0)
        self.touch.tap(g["nextX"], y)
        self.page.wait_for_timeout(60)

    def plan(self, attack=False):
        return self.page.evaluate("(attack) => attack ? __pbSolver.planAttack() : __pbSolver.plan()", attack)

    def solve_shot(self, attack=False):
        plan = self.plan(attack=attack)
        if not plan:
            return None, None
        swapped = False
        if plan["useNext"]:
            cur0 = self.page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next})")
            self.tap_next()
            cur1 = self.page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next})")
            swapped = cur1["c"] == cur0["n"] and cur1["n"] == cur0["c"]
            if not swapped:
                plan["useNext"] = False
        before, after = self.drag_fire(plan["a"])
        return plan, {"before": before, "after": after, "swapped": swapped}


# ------------------------------------------------------------------ 테스트들
def front(page):
    """이 페이지를 앞으로 — 백그라운드 페이지는 rAF 가 멈춰 발사한 방울이 날아가지 않는다."""
    page.bring_to_front()
    page.wait_for_timeout(150)
    try:
        page.wait_for_function("() => new Promise(r => requestAnimationFrame(() => r(true)))", timeout=1500)
    except Exception:  # noqa: BLE001
        page.bring_to_front()
        page.wait_for_timeout(200)


def wait_until(page, expr, timeout=8000, step=120, arg=None):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if page.evaluate(expr, arg):
                return True
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(step)
    return False


def check_layout(page, label, allow_overlay=False):
    probs = page.evaluate(LAYOUT_JS)
    ok = check(len(probs) == 0, f"[레이아웃] {label} — 문제 없음" + ("" if not probs else " :: " + "; ".join(probs[:6])))
    return ok


def attach(page, tag):
    page.on("pageerror", lambda e: ERRORS.append(f"{tag} pageerror: {e}"))
    page.on("console", lambda m: ERRORS.append(f"{tag} console.error: {m.text}") if m.type == "error" else None)
    page.on("response", lambda r: NETBAD.append(f"{tag} HTTP {r.status} {r.request.method} {r.url}") if r.status >= 400 else None)

    def on_reqfail(r):
        # 새로고침하며 끊긴 요청(ERR_ABORTED)은 실패가 아니다
        if r.failure and "ERR_ABORTED" in r.failure:
            return
        NETBAD.append(f"{tag} FAILED {r.method} {r.url} {r.failure}")

    page.on("requestfailed", on_reqfail)


def solo_suite(browser, ctx, page, tag="solo"):
    print("\n[1] 혼자 하기 — 시작 화면·레이아웃", flush=True)
    page.goto(BASE + "/", wait_until="networkidle")
    page.wait_for_timeout(500)
    page.evaluate(SOLVER_JS)
    check(page.evaluate("() => __PB__.S.phase") == "menu", "첫 화면은 메뉴")
    check(page.is_visible("#ov-menu"), "시작 화면 오버레이가 보인다")
    check_layout(page, "시작 화면 390×844")
    st = page.evaluate(RENDER_STATS_JS)
    check(st.get("ok") and st["colors"] > 40 and st["avg"] > 20, f"뒤 배경 보드 렌더링(색 {st.get('colors')}종, 평균 {st.get('avg', 0):.0f})")
    shot(page, "01-시작화면.png")

    page.tap("#btn-pick")
    page.wait_for_timeout(350)
    check(page.is_visible("#ov-stages"), "스테이지 고르기 열림")
    check(page.locator(".stage-cell").count() == 18, "스테이지 18칸")
    check(page.locator(".stage-cell.locked").count() == 17, "처음에는 1번만 열려 있다")
    check_layout(page, "스테이지 목록")
    shot(page, "02-스테이지-목록.png")
    page.tap("#btn-stages-close")
    page.wait_for_timeout(250)

    print("\n[2] 스테이지 1 — 터치 조준·벽 반사·3개 이상 터뜨리기", flush=True)
    page.tap("#btn-continue")
    page.wait_for_timeout(450)
    check(page.evaluate("() => __PB__.S.phase") == "playing", "스테이지 1 시작")
    check(page.evaluate("() => __PB__.S.mode") == "solo", "모드 solo")
    check_layout(page, "스테이지 1 플레이 중")
    check(page.evaluate("() => document.getElementById('mode-tabs').hidden"), "플레이 중에는 모드 탭이 숨는다")
    shot(page, "03-스테이지1-시작.png")

    # --- 육각 격자(8열/홀짝 오프셋)
    hexa = page.evaluate("""() => {
      const C = __PB_CORE__;
      const p0 = C.cellPos(0,0), p0b = C.cellPos(0,7), p1 = C.cellPos(1,0), p1b = C.cellPos(1,6);
      let bad = 0;
      for (let r = 0; r < 14; r++) {
        for (let c = 0; c < C.colsInRow(r); c++) {
          const p = C.cellPos(r, c), ns = C.neighbours(r, c);
          for (const n of ns) {
            const q = C.cellPos(n[0], n[1]);
            const d = Math.hypot(p.x - q.x, p.y - q.y);
            if (Math.abs(d - 2) > 1e-6) bad++;
          }
          if (c > 0) { const l = C.cellPos(r, c-1); if (Math.abs(p.x - l.x - 2) > 1e-6) bad++; }
        }
      }
      return {even: C.colsInRow(0), odd: C.colsInRow(1), x00: p0.x, x07: p0b.x, x10: p1.x, x16: p1b.x,
              dy: Math.abs(p1.y - p0.y), rowH: C.ROW_H, bad: bad};
    }""")
    check(hexa["even"] == 8 and hexa["odd"] == 7, f"짝수 줄 8칸 · 홀수 줄 7칸 ({hexa['even']}/{hexa['odd']})")
    check(abs(hexa["x10"] - hexa["x00"] - 1) < 1e-9 and hexa["x00"] == 1 and hexa["x07"] == 15,
          f"홀수 줄이 반 칸(1단위) 오른쪽으로 어긋남 (x0={hexa['x00']}, x10={hexa['x10']}, x07={hexa['x07']}, x16={hexa['x16']})")
    check(hexa["bad"] == 0, f"모든 이웃 칸이 정확히 방울 2개 지름 거리(반지름 단위 2) — 위반 {hexa['bad']}")

    # --- NEXT 교체는 NEXT 구슬을 직접 터치할 때만
    page.evaluate("() => { __PB__.S.current = 1; __PB__.S.next = 2; __PB__.S.shotClock = 10; }")
    cur0 = page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next})")
    # ① NEXT 구슬을 직접 톡
    g = page.evaluate(GEOM_JS)
    g0 = page.evaluate("() => ({shots: __PB__.S.shots})")
    page.evaluate("() => { __PB__.S.current = 1; __PB__.S.next = 2; }")
    page.touchscreen.tap(g["nextX"], g["nextY"])
    page.wait_for_timeout(120)
    cur1 = page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next, shots: __PB__.S.shots, pulse: __PB__.S.nextPulse})")
    check(cur1["c"] == 2 and cur1["n"] == 1, f"NEXT 구슬을 직접 터치하면 교체된다 ({cur1['c']}↔{cur1['n']})")
    check(cur1["shots"] == g0["shots"], "NEXT 교체 터치로는 발사되지 않는다")
    check(cur1["pulse"] > 0, "교체되면 NEXT 버튼이 톡 튀는 표시(nextPulse)")
    # ② ⇄ 배지
    page.wait_for_function("() => !__PB__.S.shot")
    page.evaluate("() => { __PB__.S.current = 1; __PB__.S.next = 2; __PB__.S.shotClock = 10; }")
    page.touchscreen.tap(g["nextX"], g["nextY"] - g["nextR"] * 1.4)
    page.wait_for_timeout(120)
    cur2 = page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next, shots: __PB__.S.shots})")
    check(cur2["c"] == 2 and cur2["n"] == 1, "NEXT 위 ⇄ 배지를 터치해도 교체된다")
    # ③ NEXT 밖(위쪽 4칸)은 교체가 아니고 그 방향으로 발사
    page.wait_for_function("() => !__PB__.S.shot")
    page.evaluate("() => { __PB__.S.current = 1; __PB__.S.next = 2; __PB__.S.shotClock = 10; }")
    before_shots = page.evaluate("() => __PB__.S.shots")
    page.touchscreen.tap(g["nextX"], g["nextY"] - g["nextR"] * 4.0)
    page.wait_for_timeout(150)
    cur3 = page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next, shots: __PB__.S.shots, flying: !!__PB__.S.shot, shotColor: __PB__.S.shot ? __PB__.S.shot.color : null})")
    check(cur3["c"] == 2 and cur3["shotColor"] == 1 and cur3["shots"] == before_shots + 1,
          f"NEXT 바깥(위 4칸)을 터치하면 교체되지 않고 지금 구슬이 발사된다 (current={cur3['c']}, flying={cur3['shotColor']})")
    page.wait_for_function("() => !__PB__.S.shot")
    # ④ 대포를 톡 → 같은 각도로 한 발, 색은 그대로 (손 뗐다 다시 누르는 연사)
    page.evaluate("() => { const S = __PB__.S; S.current = 1; S.next = 2; S.aim = 0.37; S.aimTarget = 0.37; S.shotClock = 10; }")
    b4 = page.evaluate("() => ({shots: __PB__.S.shots, aim: __PB__.S.aim})")
    page.touchscreen.tap(g["cx"], g["cy"])
    page.wait_for_timeout(120)
    a4 = page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next, shots: __PB__.S.shots, shotColor: __PB__.S.shot ? __PB__.S.shot.color : null, aim: __PB__.S.aim})")
    check(a4["c"] == 2, f"대포를 터치해도 색은 바뀌지 않고 다음 구슬(2)이 장전된다 (current={a4['c']})")
    check(a4["shots"] == b4["shots"] + 1 and a4["shotColor"] == 1, "대포를 톡 누르면 지금 구슬이 바로 나간다")
    check(abs(a4["aim"] - b4["aim"]) < 0.002, "대포를 눌러도 조준 각도가 그대로다")
    page.wait_for_function("() => !__PB__.S.shot")
    # ⑤ 보드(조준 영역)를 터치 → 그 방향으로 겨누고 발사, 색 그대로
    page.evaluate("() => { const S = __PB__.S; S.current = 1; S.next = 2; S.shotClock = 10; }")
    b5 = page.evaluate("() => __PB__.S.shots")
    bx = g["left"] + 8 * g["r"] + 5.5 * g["r"]
    by = g["top"] + 6 * g["r"]
    page.touchscreen.tap(bx, by)
    page.wait_for_timeout(150)
    a5 = page.evaluate("() => ({c: __PB__.S.current, n: __PB__.S.next, shots: __PB__.S.shots, aimTarget: __PB__.S.aimTarget, shotColor: __PB__.S.shot ? __PB__.S.shot.color : null})")
    check(a5["c"] == 2 and a5["shotColor"] == 1, f"보드를 터치해도 색이 바뀌지 않고 지금 구슬이 나간다 (current={a5['c']})")
    check(a5["shots"] == b5 + 1 and a5["aimTarget"] > 0.2, f"보드를 누르면 누른 방향으로 한 발 나간다 (aimTarget {a5['aimTarget']:.2f})")
    page.wait_for_function("() => !__PB__.S.shot")

    print("\n[3] 드래그 조준선·벽 반사 발사·3개 이상 터뜨리기 (실제 터치)", flush=True)
    page.evaluate("() => __PB__.startStage(0)")
    page.wait_for_timeout(350)
    # 벽에 한 번 이상 튕기는 각도를 찾아 실제 드래그로 쏜다
    bounce_plan = page.evaluate("""() => {
      const C = __PB_CORE__, S = __PB__.S;
      let best = null;
      for (let i = 0; i <= 300; i++) {
        const a = -1.3 + 2.6 * i / 300;
        const m = __PB__.muzzle(a);
        const tr = C.traceShot(S.grid, m.x, m.y, a, 40);
        if (!tr.cell || tr.bounces.length < 1) continue;
        const copy = S.grid.map(r => r.slice());
        const res = C.resolveShot(copy, tr.cell, S.current, S.combo + 1);
        if (res.popped.length || res.cleared) continue;      // 터지지 않고 안착하는 각도만
        if (!best || tr.bounces.length > best.bounces) best = {a: a, bounces: tr.bounces.length, cell: tr.cell};
      }
      return best;
    }""")
    check(bounce_plan is not None, f"벽에 튕기는 각도를 찾음 (튕김 {bounce_plan['bounces'] if bounce_plan else 0}회)")
    if bounce_plan:
        before, after = page.evaluate("() => ({n: 0})"), None
        # 드래그하는 동안 조준선을 스크린샷으로 남긴다
        g = page.evaluate(GEOM_JS)
        sx, sy = g["left"] + 8 * g["r"], g["top"] + (g["yC"] - 9) * g["r"]
        tx, ty = g["left"] + (8 + math.sin(bounce_plan["a"]) * 6) * g["r"], g["top"] + (g["yC"] - math.cos(bounce_plan["a"]) * 6) * g["r"]
        page.evaluate("() => { __PB__.S.shotClock = 10; }")
        b = page.evaluate("() => ({shots: __PB__.S.shots, bubbles: __PB_CORE__.countBubbles(__PB__.S.grid), score: __PB__.S.score})")
        t = Touch(page)
        t.start(sx, sy); page.wait_for_timeout(20)
        for i in range(1, 7):
            t.move(sx + (tx - sx) * i / 6, sy + (ty - sy) * i / 6); page.wait_for_timeout(16)
        page.wait_for_timeout(80)
        aim = page.evaluate("() => ({aim: __PB__.S.aim, target: __PB__.S.aimTarget, dragging: __PB__.S.dragging})")
        check(aim["dragging"] and abs(aim["aim"] - bounce_plan["a"]) < 0.02, f"끄는 동안 조준각이 손가락을 따라온다 (목표 {bounce_plan['a']:.3f} / 실제 {aim['aim']:.3f})")
        shot(page, "04-조준선-벽반사.png")
        t.end()
        page.wait_for_function("(n) => __PB__.S.shots > n && !__PB__.S.shot", arg=b["shots"], timeout=5000)
        a = page.evaluate("() => ({shots: __PB__.S.shots, bubbles: __PB_CORE__.countBubbles(__PB__.S.grid), score: __PB__.S.score})")
        check(a["shots"] == b["shots"] + 1 and a["bubbles"] == b["bubbles"] + 1, "벽에 튕긴 방울이 보드에 안착한다(방울 +1)")
        check(page.evaluate("(c) => __PB_CORE__.countBubbles(__PB__.S.grid) > 0 && __PB__.S.phase === 'playing'", None), "벽 반사 후에도 게임 계속")

    # 터뜨리기: 해법사가 3개 이상 터지는 각도를 찾아 실제 드래그로 쏜다
    page.evaluate("() => __PB__.startStage(0)")
    page.wait_for_timeout(350)
    g1 = Game(page)
    pop_seen = None; drop_seen = None
    for i in range(14):
        ph = page.evaluate("() => __PB__.S.phase")
        if ph != "playing":
            break
        if page.evaluate("() => __PB__.S.lockFire"):
            page.wait_for_timeout(450)
            continue
        try:
            plan, res = g1.solve_shot()
        except Exception as e:  # noqa: BLE001
            print("    (shot retry:", str(e)[:70], ")", flush=True)
            page.wait_for_timeout(250)
            continue
        if not plan:
            break
        boom = page.evaluate("() => ({poppers: __PB__.S.poppers.length, banner: __PB__.S.banners.map(b=>b.text).slice(-2), popup: __PB__.S.popups.length})")
        if plan["popped"] >= 3 and pop_seen is None:
            pop_seen = (plan, res)
            check(res["after"]["bubbles"] == res["before"]["bubbles"] + 1 - plan["popped"] - plan["dropped"],
                  f"같은 색 {plan['popped']}개가 터졌다 (방울 {res['before']['bubbles']} → {res['after']['bubbles']})")
            exp = page.evaluate("(p) => __PB_CORE__.scoreFor(p.popped, p.dropped, p.combo + 1)",
                               {"popped": plan["popped"], "dropped": plan["dropped"], "combo": res["before"]["combo"]})
            check(res["after"]["score"] - res["before"]["score"] == exp,
                  f"점수 규칙 일치: {plan['popped']}개 터짐 + {plan['dropped']}개 낙하 → +{res['after']['score'] - res['before']['score']} (공식 {exp})")
            check(boom["poppers"] > 0, "터지는 연출(poppers)이 생긴다")
            shot(page, "05-터뜨리기.png")
        if plan["dropped"] >= 4 and drop_seen is None:
            drop_seen = (plan, res)
            check(plan["dropped"] >= 4, f"천장과 끊어진 방울 {plan['dropped']}개가 떨어졌다")
            check(plan["score"] >= plan["popped"] * 10 + plan["dropped"] * 30, "낙하 보너스(개당 30점+)가 점수에 들어갔다")
            shot(page, "06-고립방울-낙하.png")
        if page.evaluate("() => __PB__.S.phase") == "clear":
            break
    check(pop_seen is not None, "3개 이상 터뜨리기를 실제 플레이로 확인")

    print("\n[4] 스테이지 클리어까지 실제 플레이", flush=True)
    if page.evaluate("() => __PB__.S.phase") == "over":
        page.tap("#btn-again")
        page.wait_for_timeout(450)
    elif page.evaluate("() => __PB__.S.phase") == "menu":
        page.evaluate("() => __PB__.startStage(0)")
        page.wait_for_timeout(350)
    cleared = page.evaluate("() => __PB__.S.phase") == "clear"
    for i in range(70):
        ph = page.evaluate("() => __PB__.S.phase")
        if ph == "clear":
            cleared = True; break
        if ph != "playing":
            break
        if page.evaluate("() => __PB__.S.lockFire"):
            page.wait_for_timeout(550)
            continue
        try:
            plan, res = g1.solve_shot()
        except Exception as e:  # noqa: BLE001
            print("    (shot retry:", str(e)[:70], ")", flush=True)
            page.wait_for_timeout(300)
            continue
        if not plan:
            break
        page.wait_for_timeout(20)
    cleared = cleared or page.evaluate("() => __PB__.S.phase") == "clear"
    check(cleared, "스테이지 1을 실제 터치 플레이로 끝까지 클리어")
    page.wait_for_timeout(500)
    if cleared:
        check(page.is_visible("#ov-clear"), "클리어 화면이 뜬다")
        check_layout(page, "클리어 화면")
        title = page.eval_on_selector("#clear-title", "e => e.textContent")
        score = page.eval_on_selector("#clear-score", "e => e.textContent")
        sub = page.eval_on_selector("#clear-sub", "e => e.textContent")
        check("스테이지 1" in title and "클리어" in title, f"클리어 제목: {title}")
        check(score not in ("0", "") and "발수 보너스" in sub, f"클리어 점수 {score} · {sub}")
        prog = page.evaluate("() => Number(localStorage.getItem('pb_progress'))")
        check(prog >= 2, f"다음 스테이지가 열렸다 (progress={prog})")
        shot(page, "07-스테이지1-클리어.png")
        page.tap("#btn-next")
        page.wait_for_timeout(450)
        st2 = page.evaluate("() => ({phase: __PB__.S.phase, idx: __PB__.S.stageIndex, name: __PB__.S.stage && __PB__.S.stage.name})")
        check(st2["phase"] == "playing" and st2["idx"] == 1, f"다음 스테이지(2 {st2['name']})로 넘어간다")
        shot(page, "08-스테이지2-시작.png")
        # 다음 스테이지에서도 실제 터치로 플레이 — 아직 고립 낙하를 못 봤으면 여기서 이어 본다
        for i in range(12):
            ph = page.evaluate("() => __PB__.S.phase")
            if ph != "playing" or drop_seen is not None:
                break
            if page.evaluate("() => __PB__.S.lockFire"):
                page.wait_for_timeout(450); continue
            try:
                plan, res = g1.solve_shot()
            except Exception:  # noqa: BLE001
                page.wait_for_timeout(250); continue
            if not plan:
                break
            if plan["dropped"] >= 4 and drop_seen is None:
                drop_seen = (plan, res)
                check(res["after"]["bubbles"] == res["before"]["bubbles"] + 1 - plan["popped"] - plan["dropped"],
                      f"고립 방울 {plan['dropped']}개 낙하 + 터짐 {plan['popped']}개 (방울 {res['before']['bubbles']} → {res['after']['bubbles']})")
                exp = page.evaluate("(p) => __PB_CORE__.scoreFor(p.popped, p.dropped, p.combo + 1)",
                                   {"popped": plan["popped"], "dropped": plan["dropped"], "combo": res["before"]["combo"]})
                check(res["after"]["score"] - res["before"]["score"] == exp and exp >= plan["dropped"] * 30 + plan["popped"] * 10,
                      f"낙하 보너스 포함 점수 +{res['after']['score'] - res['before']['score']} (공식 {exp})")
                shot(page, "06b-고립방울-낙하.png")
                break
        check_layout(page, "스테이지 2 플레이 중")

    if drop_seen is None:
        # 고립 낙하를 실제 플레이에서 아직 못 봤다면, 공중에 매달린 덩어리가 있는 판을 만들어 진짜 터치로 떨어뜨린다
        page.wait_for_timeout(650)      # 앞선 발의 클리어/게임오버 예약(420ms)이 끝난 뒤에 판을 새로 깐다
        page.evaluate("""() => {
          const C = __PB_CORE__, S = __PB__.S;
          __PB__.startStage(2);
          S.grid = C.createGrid();
          S.grid[0][3] = 2;
          S.grid[1][2] = 1; S.grid[1][3] = 1; S.grid[1][4] = 1;
          S.grid[2][3] = 3; S.grid[2][4] = 3; S.grid[2][5] = 3; S.grid[3][3] = 3;
          S.colorCount = 3; S.dropEvery = 0; S.dropSec = 9999; S.timeLimit = false;
          S.current = 1; S.next = 1; S.shot = null; S.lockFire = false; S.combo = 0; S.score = 0; S.shots = 0;
        }""")
        page.wait_for_timeout(300)
        gd = Game(page)
        plan, res = gd.solve_shot()
        fb = page.evaluate("() => ({fallers: __PB__.S.fallers.length, poppers: __PB__.S.poppers.length, score: __PB__.S.score, bubbles: __PB_CORE__.countBubbles(__PB__.S.grid), banner: __PB__.S.banners.map(b=>b.text).join(' ') || __PB__.S.banners.map(b=>b.title).join(' ')})")
        if plan and plan["dropped"] >= 4:
            drop_seen = (plan, res)
            check(fb["fallers"] > 0, f"천장과 연결이 끊어진 방울 {plan['dropped']}개가 낙하 연출(fallers={fb['fallers']})로 떨어진다")
            check(fb["bubbles"] == res["before"]["bubbles"] + 1 - plan["popped"] - plan["dropped"], f"낙하 뒤 보드 방울 수 일치 ({res['before']['bubbles']} → {fb['bubbles']})")
            exp = page.evaluate("(p) => __PB_CORE__.scoreFor(p.popped, p.dropped, p.combo + 1)", {"popped": plan["popped"], "dropped": plan["dropped"], "combo": res["before"]["combo"]})
            check(fb["score"] == exp and exp >= plan["dropped"] * 30 + plan["popped"] * 10, f"낙하 보너스 점수 +{fb['score']} (방울 {plan['popped']}개 터뜨림 + {plan['dropped']}개 낙하 · 공식 {exp})")
            shot(page, "06-고립방울-낙하.png")
    check(drop_seen is not None, "고립 방울 낙하 + 보너스를 실제 플레이로 확인")

    print("\n[5] 천장 내려오기(20초) + 10초 제한 자동 발사", flush=True)
    page.evaluate("() => __PB__.startStage(0)")
    page.wait_for_timeout(400)
    # 시간 제한을 켜고(기본) 가만히 둔다: 10초 뒤 자동 발사, 16초부터 천장 경고, 20초에 한 줄
    page.evaluate("() => { __PB__.S.timeLimit = true; __PB__.S.aim = 0; __PB__.S.aimTarget = 0; }")
    base = page.evaluate("() => ({shots: __PB__.S.shots, low: __PB_CORE__.lowestOccupiedRow(__PB__.S.grid), topFull: __PB__.S.grid[0].filter(v=>v!=null).length})")
    t0 = time.time()
    auto = wait_until(page, "() => __PB__.S.shots > %d" % base["shots"], timeout=14000, step=100)
    dt_auto = time.time() - t0
    check(auto and 8.5 <= dt_auto <= 12.5, f"가만히 두면 10초 제한으로 자동 발사된다 ({dt_auto:.1f}s 후, shots {base['shots']}→{page.evaluate('() => __PB__.S.shots')})")
    page.screenshot(path=os.path.join(SHOTS, "09-10초제한-자동발사.png"))
    banner_ok = page.evaluate("() => __PB__.S.banners.some(b => (b.text || '').includes('시간 초과')) || __PB__.S.shotClock <= 9.5")
    check(banner_ok, "자동 발사 배너/타이머 리셋 확인")
    # 천장 경고(내려오기 4초 전)를 기다린다
    warn_ok = wait_until(page, "() => __PB__.S.dropWarn > 0.56 && __PB__.S.sinceDrop > 10", timeout=11000, step=120)
    page.wait_for_timeout(150)
    hud_txt = page.eval_on_selector("#hud-stage", "e => e.textContent")
    check(warn_ok, f"천장 내려오기 전에 경고가 켜진다 (dropWarn={page.evaluate('() => __PB__.S.dropWarn'):.2f}, HUD '{hud_txt}')")
    check("⬇ 천장 임박" in hud_txt, "HUD 에 '⬇ 천장 임박' 표시")
    shot(page, "10-천장내려오기-경고.png")
    low_before = page.evaluate("() => __PB_CORE__.lowestOccupiedRow(__PB__.S.grid)")
    pushed = wait_until(page, "() => Math.abs(__PB__.S.sinceDrop) < 0.6 && __PB__.S.shots >= 0 && __PB__.S.phase === 'playing'", timeout=6000, step=80)
    # sinceDrop 이 0으로 돌아갔는지만으로는 부족하니 실제 보드 변화 확인
    low_after = page.evaluate("() => __PB_CORE__.lowestOccupiedRow(__PB__.S.grid)")
    top_full = page.evaluate("() => __PB__.S.grid[0].filter(v => v != null).length")
    # 발사가 하나 더 일어났을 수 있으니 천장 줄(8칸)이 새로 찼는지로 판정
    check(top_full >= 7, f"천장이 한 줄 내려온다 (아래줄 {low_before}→{low_after}, 맨 윗줄 {top_full}/8칸)")
    check(page.evaluate("() => __PB__.S.phase") == "playing", "천장 낙하 후에도 게임 계속")
    shot(page, "11-천장내려오기-완료.png")

    print("\n[6] 마감선 도달 → 게임오버 · 일시정지 · 다시하기", flush=True)
    page.evaluate("() => __PB__.startStage(0)")
    page.wait_for_timeout(350)
    page.evaluate("""() => {
      const C = __PB_CORE__, S = __PB__.S;
      for (let r = 10; r <= 12; r++) for (let c = 0; c < S.grid[r].length; c++) S.grid[r][c] = 2;
      S.current = 1; S.next = 1; S.aim = 0.3; S.aimTarget = 0.3; S.shotClock = 10; S.timeLimit = false;
    }""")
    g2 = Game(page)
    plan = {"a": 0.3}
    # 현재 색(1)로 마감선 근처에 붙여 게임오버가 나게 한다
    g2.drag_fire(0.3)
    page.wait_for_timeout(700)
    ph = page.evaluate("() => __PB__.S.phase")
    check(ph == "over" and page.is_visible("#ov-over"), f"마감선에 닿으면 게임오버 화면이 뜬다 (phase={ph})")
    if ph == "over":
        check_layout(page, "게임오버 화면")
        sub = page.eval_on_selector("#over-sub", "e => e.textContent")
        check("내려왔" in sub or "마감" in sub, f"게임오버 사유: {sub}")
        shot(page, "12-게임오버.png")
        page.tap("#btn-again")
        page.wait_for_timeout(450)
        check(page.evaluate("() => __PB__.S.phase") == "playing", "게임오버에서 '다시 하기' → 같은 스테이지 재시작")
    # 일시정지 → 계속하기 / 그만두기
    page.tap("#btn-pause")
    page.wait_for_timeout(300)
    check(page.is_visible("#ov-pause") and page.evaluate("() => __PB__.S.phase") == "paused", "일시정지 화면이 뜬다")
    check_layout(page, "일시정지 화면")
    shot(page, "13-일시정지.png")
    page.tap("#btn-resume")
    page.wait_for_timeout(250)
    check(page.evaluate("() => __PB__.S.phase") == "playing" and not page.is_visible("#ov-pause"), "계속하기 → 다시 플레이")
    page.tap("#btn-pause")
    page.wait_for_timeout(200)
    page.tap("#btn-quit")
    page.wait_for_timeout(350)
    check(page.evaluate("() => __PB__.S.phase") == "menu" and page.is_visible("#ov-menu"), "그만두기 → 시작 화면")
    check_layout(page, "그만두기 후 메뉴")

    print("\n[7] 아케이드 — 실전 플레이로 게임오버까지", flush=True)
    page.tap("#btn-arcade")
    page.wait_for_timeout(500)
    arc0 = page.evaluate("() => ({phase: __PB__.S.phase, mode: __PB__.S.mode, bubbles: __PB_CORE__.countBubbles(__PB__.S.grid), floating: __PB_CORE__.detachedCells(__PB__.S.grid).length})")
    check(arc0["phase"] == "playing" and arc0["mode"] == "arcade", "아케이드 시작")
    check(arc0["bubbles"] > 10 and arc0["floating"] == 0, f"아케이드 시작 배치(방울 {arc0['bubbles']}개, 뜬 방울 0)")
    check_layout(page, "아케이드 플레이 중")
    shot(page, "14-아케이드-시작.png")
    g3 = Game(page)
    # ① 보드를 다 비우면 새 웨이브로 끝없이 이어진다 (실제 터치로 클리어)
    page.evaluate("""() => {
      const C = __PB_CORE__, S = __PB__.S;
      S.grid = C.createGrid(); S.grid[0][3] = 1; S.grid[0][4] = 1;
      S.current = 1; S.next = 1; S.aim = 0; S.aimTarget = 0; S.timeLimit = false; S.dropSec = 9999; S.lockFire = false; S.shot = null;
      S.score = 0; S.shots = 0;
    }""")
    g3.solve_shot()
    page.wait_for_timeout(800)
    wave = page.evaluate("() => ({phase: __PB__.S.phase, mode: __PB__.S.mode, score: __PB__.S.score, bubbles: __PB_CORE__.countBubbles(__PB__.S.grid), overlay: __PB__.S.overlay, banner: __PB__.S.banners.map(b=>b.text)})")
    check(wave["phase"] == "playing" and wave["mode"] == "arcade" and wave["bubbles"] > 10,
          f"아케이드 보드 클리어 → 새 웨이브(방울 {wave['bubbles']}개) · 보너스 점수 {wave['score']}")
    check("웨이브 클리어" in " ".join(wave["banner"]) or wave["score"] >= 500, f"웨이브 클리어 배너/보너스 확인 (banners={wave['banner']})")
    shot(page, "15-아케이드-웨이브클리어.png")
    # ② 이제 게임오버까지: 일부러 터뜨리지 않는 조준으로 채운다
    page.evaluate("() => { __PB__.S.timeLimit = true; __PB__.S.dropSec = 15; __PB__.S.dropEvery = 6; }")
    angles = [-1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0]
    k = 0
    over = False
    for i in range(110):
        ph = page.evaluate("() => __PB__.S.phase")
        if ph == "over":
            over = True; break
        if ph != "playing":
            break
        try:
            g3.drag_fire(angles[k % len(angles)]); k += 1
        except Exception as e:  # noqa: BLE001
            print("    (shot retry:", str(e)[:80], ")", flush=True)
            page.wait_for_timeout(200)
    over = over or page.evaluate("() => __PB__.S.phase") == "over"
    check(over, f"아케이드가 게임오버까지 진행된다 ({k}발)")
    if over:
        page.wait_for_timeout(500)
        check(page.is_visible("#ov-over"), "아케이드 게임오버 화면")
        check_layout(page, "아케이드 게임오버 화면")
        best = page.evaluate("() => ({best: localStorage.getItem('pb_arcade_best'), overBest: document.getElementById('over-best').textContent})")
        check(best["best"] is not None and int(best["best"]) > 0, f"아케이드 최고 기록 저장 ({best['best']}점 · {best['overBest']})")
        shot(page, "16-아케이드-게임오버.png")
        page.tap("#btn-again")
        page.wait_for_timeout(450)
        check(page.evaluate("() => __PB__.S.mode") == "arcade" and page.evaluate("() => __PB__.S.phase") == "playing", "아케이드 '다시 하기' → 새 아케이드")
        page.tap("#btn-pause"); page.wait_for_timeout(200); page.tap("#btn-quit"); page.wait_for_timeout(300)
        check(page.is_visible("#ov-menu"), "아케이드 그만두기 → 메뉴")


def bot_suite(browser, page):
    print("\n[8] 연습 상대 (AI 대전) — 실전 플레이로 승패까지", flush=True)
    page.tap("#tab-vs")
    page.wait_for_timeout(700)
    check(page.is_visible("#ov-vs"), "피클 대전 로비")
    check_layout(page, "피클 대전 로비")
    shot(page, "17-피클대전-로비.png")
    page.tap("#btn-vs-bot")
    page.wait_for_timeout(300)
    check(page.is_visible("#vs-pane-bot"), "연습 상대 화면")
    check_layout(page, "연습 상대 안내")
    page.tap("#btn-bot-start")
    page.wait_for_timeout(600)
    bs = page.evaluate("() => ({phase: __PB__.S.phase, mode: __PB__.S.mode, kind: __PB__.VS.kind, foe: __PB__.VS.foe.name, foeBubbles: __PB__.VS.foe.grid ? __PB_CORE__.countBubbles(__PB__.VS.foe.grid) : -1, foeHidden: document.getElementById('foe').hidden})")
    check(bs["phase"] == "playing" and bs["mode"] == "vs" and bs["kind"] == "bot", f"연습 대전 시작 (kind={bs['kind']})")
    check(bs["foe"] == "연습 상대" and bs["foeBubbles"] > 0 and not bs["foeHidden"], f"왼쪽 위 상대 패널: '{bs['foe']}' · 미니 보드 {bs['foeBubbles']}개")
    g = Game(page)
    fb = page.evaluate("() => { const r = document.getElementById('foe').getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}; }")
    check(fb["x"] < 20 and fb["y"] < 120, f"상대 패널이 왼쪽 위 (x={fb['x']}, y={fb['y']}, {fb['w']}×{fb['h']})")
    foe_pixels = page.evaluate("""() => { const c = document.getElementById('foe-board'); const d = c.getContext('2d').getImageData(0,0,c.width,c.height).data; let n=0; for (let i=3;i<d.length;i+=4*37) if (d[i]>30) n++; return n; }""")
    check(foe_pixels > 20, f"상대 미니 보드에 실제로 방울이 그려진다 (표본 {foe_pixels})")
    check_layout(page, "연습 대전 플레이 중")
    shot(page, "18-연습대전-시작.png")
    # 상대 미니 보드가 시간에 따라 바뀌는지 (로봇이 1.4초마다 방울을 놓는다)
    grid0 = page.evaluate("() => __PB_CORE__.encodeBoard(__PB__.VS.foe.grid)")
    page.wait_for_timeout(1800)
    grid1 = page.evaluate("() => __PB_CORE__.encodeBoard(__PB__.VS.foe.grid)")
    check(grid0 != grid1, "상대 미니 보드가 실시간으로 바뀐다 (연습 상대가 방울을 놓음)")
    # 실제 터치 플레이: 큰 콤보를 노려 방해를 보내고, 상대가 무너지거나 내가 무너질 때까지
    ended = False
    attack_sent = False
    for i in range(12):
        ph = page.evaluate("() => __PB__.S.phase")
        if ph == "result":
            ended = True; break
        if ph != "playing":
            break
        if page.evaluate("() => __PB__.S.lockFire"):
            page.wait_for_timeout(450); continue
        try:
            plan, res = g.solve_shot(attack=True)
        except Exception as e:  # noqa: BLE001
            page.wait_for_timeout(150); continue
        if plan and (plan["popped"] >= 4 or plan["dropped"] >= 4) and not attack_sent:
            attack_sent = True
            page.wait_for_timeout(120)
            st = page.evaluate("() => ({sent: __PB__.VS.me.sent, toFoe: __PB__.VS.toFoe, botDead: __PB__.VS.bot.dead})")
            check(st["sent"] > 0, f"큰 콤보로 상대에게 방해를 보냈다 (sent={st['sent']}, →보낸 방해 {st['toFoe']})")
            shot(page, "19-연습대전-방해전송.png")
        if i == 6 and page.evaluate("() => __PB__.S.phase") == "playing":
            shot(page, "20-연습대전-중반.png")
        page.wait_for_timeout(30)
    # 자연 플레이로 끝나지 않았으면, 큰 콤보가 터지는 판을 준비해 실제 터치로 방해를 쌓아 연습 상대를 무너뜨린다
    j = 0
    if not ended and page.evaluate("() => __PB__.S.phase") == "playing":
        note("연습 상대가 아직 안 죽어서 큰 콤보(방해)를 연속으로 보낸다")
        for j in range(16):
            if page.evaluate("() => __PB__.S.phase") == "result":
                ended = True; break
            if page.evaluate("() => __PB__.S.lockFire"):
                page.wait_for_timeout(400); continue
            page.evaluate("""() => {
              const C = __PB_CORE__, S = __PB__.S;
              S.grid = C.createGrid();
              for (let c = 0; c < 6; c++) S.grid[0][c] = 1;
              for (let c = 0; c < 5; c++) S.grid[1][c] = 1;
              for (let c = 0; c < 3; c++) S.grid[2][c] = 1;
              S.grid[0][6] = 2; S.grid[0][7] = 2; S.grid[1][5] = 2; S.grid[1][6] = 2;
              S.current = 1; S.next = 1; S.shot = null; S.lockFire = false; S.combo = 0;
            }""")
            page.wait_for_timeout(120)
            try:
                plan, res = g.solve_shot(attack=True)
            except Exception:  # noqa: BLE001
                page.wait_for_timeout(150); continue
            if plan and (plan["popped"] >= 4 or plan["dropped"] >= 4) and not attack_sent:
                attack_sent = True
                page.wait_for_timeout(100)
                st = page.evaluate("() => ({sent: __PB__.VS.me.sent, toFoe: __PB__.VS.toFoe})")
                check(st["sent"] > 0, f"큰 콤보로 상대에게 방해를 보냈다 (sent={st['sent']}, →보낸 방해 {st['toFoe']})")
                shot(page, "19-연습대전-방해전송.png")
            page.wait_for_timeout(80)
    ended = ended or page.evaluate("() => __PB__.S.phase") == "result"
    print(f"    (연습 대전 {i}발+{j}발째 끝)", flush=True)
    check(ended, f"연습 대전이 승패 화면까지 끝난다 (phase={page.evaluate('() => __PB__.S.phase')})")
    if ended:
        page.wait_for_timeout(400)
        check(page.is_visible("#ov-result"), "대전 결과 화면이 뜬다")
        check_layout(page, "연습 대전 결과")
        r = page.evaluate("() => ({title: document.getElementById('result-title').textContent, sub: document.getElementById('result-sub').textContent, me: document.getElementById('result-me').textContent, foe: document.getElementById('result-foe').textContent, foeName: document.getElementById('result-foe-name').textContent})")
        print("    결과:", r, flush=True)
        check(("이겼" in r["title"]) or ("아쉬" in r["title"]), f"승패 제목 표시: {r['title']}")
        check(r["foeName"] == "연습 상대", "결과 화면 상대 이름")
        shot(page, "21-연습대전-결과.png")
        # 한 판 더 (연습 상대는 같은 화면에서 새 판)
        page.tap("#btn-rematch")
        page.wait_for_timeout(600)
        check(page.evaluate("() => __PB__.S.phase") == "playing" and page.evaluate("() => __PB__.VS.kind") == "bot", "연습 대전 '한 판 더' → 새 판 시작")
        # 일시정지 → 대전 나가기 → 로비
        page.tap("#btn-pause"); page.wait_for_timeout(250)
        check(page.evaluate("() => __PB__.S.phase") == "paused", "대전 중 일시정지")
        page.tap("#btn-quit"); page.wait_for_timeout(600)
        check(page.is_visible("#ov-vs") and page.is_visible("#vs-pane-net"), "대전 나가기 → 피클 대전 로비")
        page.tap("#btn-vs-close"); page.wait_for_timeout(350)
        check(page.is_visible("#ov-menu"), "로비 닫기 → 혼자 하기 메뉴")


def vs_suite(browser, page_a, page_b, code_holder):
    print("\n[9] 원격 피클 대전 — 방 만들기·참가·3·2·1·동기화·방해·승패", flush=True)
    a, bb = page_a, page_b
    front(a); a.wait_for_timeout(100)
    a.tap("#tab-vs"); a.wait_for_timeout(600)
    a.fill("#vs-name", "수형")
    page_b.evaluate("() => { try { sessionStorage.clear(); } catch(e) {} }")
    a.tap("#btn-vs-create")
    ok = wait_until(a, "() => __PB__.VS.code && __PB__.VS.code.length === 5", timeout=5000)
    code = a.evaluate("() => __PB__.VS.code")
    check(ok, f"방이 만들어졌다 (코드 {code})")
    check(a.is_visible("#vs-pane-wait"), "방 만들기 → 대기 화면")
    check_layout(a, "대전 대기 화면")
    shot(a, "22-대전-방만들기.png")

    # 새로고침해도 대기 방으로 돌아온다 (1차 복구 확인)
    a.reload(wait_until="networkidle")
    a.wait_for_timeout(900)
    a.evaluate(SOLVER_JS)
    back = a.evaluate("() => ({on: __PB__.VS.on, code: __PB__.VS.code, slot: __PB__.VS.slot, overlay: __PB__.S.overlay, paneWait: !document.getElementById('vs-pane-wait').hidden, phase: __PB__.S.phase})")
    check(back["on"] and back["code"] == code and back["overlay"] == "ov-vs" and back["paneWait"],
          f"대기 중 새로고침 → 같은 방 대기 화면으로 복구 (code={back['code']}, slot={back['slot']})")

    # B: 탭 → 코드로 참가
    front(bb); bb.wait_for_timeout(100)
    bb.tap("#tab-vs"); bb.wait_for_timeout(600)
    bb.fill("#vs-name", "소희")
    bb.fill("#vs-code", code)
    bb.tap("#btn-vs-join")
    okb = wait_until(bb, "() => __PB__.VS.slot === 2 && __PB__.VS.on", timeout=5000)
    check(okb, "B 가 코드로 2P 참가")
    check(wait_until(a, "() => __PB__.VS.foe.name === '소희' && __PB__.VS.foe.joined", timeout=5000), "A 화면에 상대 '소희' 입장 반영")
    ok_foe = bb.evaluate("() => __PB__.VS.foe.name")
    check(ok_foe == "수형", "B 화면에 상대 '수형' 표시")
    a.screenshot(path=os.path.join(SHOTS, "23-대전-상대입장.png"))

    # 둘 다 준비 완료 → 카운트다운
    front(a); a.tap("#btn-vs-ready"); a.wait_for_timeout(300)
    front(bb); bb.tap("#btn-vs-ready")
    okc = wait_until(a, "() => __PB__.VS.status === 'countdown'", timeout=5000)
    check(okc and wait_until(bb, "() => __PB__.VS.status === 'countdown'", timeout=5000), "둘 다 준비 완료 → 카운트다운")
    front(a)
    a.wait_for_timeout(500)
    check_layout(a, "카운트다운")
    shot(a, "24-대전-카운트다운.png")
    sa = a.evaluate("() => ({start: __PB__.VS.startAt, skew: __PB__.VS.skew})")
    sb = bb.evaluate("() => ({start: __PB__.VS.startAt, skew: __PB__.VS.skew})")
    check(sa["start"] > 0 and sa["start"] == sb["start"], "두 기기가 같은 서버 시각으로 출발")
    check(wait_until(a, "() => __PB__.S.phase === 'playing'", timeout=9000), "A 시작")
    check(wait_until(bb, "() => __PB__.S.phase === 'playing'", timeout=9000), "B 시작")
    a.wait_for_timeout(350)
    # 레이아웃(모드 탭이 숨으며 커진 무대에 캔버스가 다시 맞춰졌는지)
    ga = a.evaluate("() => ({canvasH: document.getElementById('board').getBoundingClientRect().height, wrapH: document.getElementById('stage-wrap').getBoundingClientRect().height, Lh: __PB__.L.h, attrH: document.getElementById('board').height, dpr: devicePixelRatio})")
    check(abs(ga["canvasH"] - ga["wrapH"]) < 1.5 and abs(ga["Lh"] - ga["wrapH"]) < 1.5 and abs(ga["attrH"] - ga["wrapH"] * ga["dpr"]) < 2,
          f"대전 플레이 중에도 캔버스가 무대 전체를 채운다 ({ga['canvasH']}/{ga['wrapH']}, L.h={ga['Lh']}, attr={ga['attrH']})")
    check_layout(a, "원격 대전 플레이 중")
    same = a.evaluate("() => __PB__.C.encodeBoard(__PB__.S.grid)") == bb.evaluate("() => __PB__.C.encodeBoard(__PB__.S.grid)")
    check(same, "두 사람의 시작 보드가 같다 (서버 시드)")
    # 왼쪽 위 상대 미니 보드
    foe = a.evaluate("() => { const e = document.getElementById('foe'); const r = e.getBoundingClientRect(); return {hidden: e.hidden, x: r.x, y: r.y, w: r.width, h: r.height, name: document.getElementById('foe-name').textContent}; }")
    check(not foe["hidden"] and foe["x"] < 20 and foe["y"] < 130 and foe["name"] == "소희", f"왼쪽 위 상대 미니 보드 패널 (x={foe['x']:.0f}, y={foe['y']:.0f}, {foe['w']:.0f}×{foe['h']:.0f}, '{foe['name']}')")
    shot(a, "25-대전-시작-상대미니보드.png")

    g_a = Game(a); g_b = Game(bb)
    # B 가 실제 터치로 한 발 쏘면 A 의 상대 미니 보드 / 상대 점수가 따라온다
    front(bb)
    bb.evaluate("() => { __PB__.S.timeLimit = false; __PB__.S.dropSec = 9999; }")
    a.evaluate("() => { __PB__.S.timeLimit = false; __PB__.S.dropSec = 9999; }")
    plan_b, res_b = g_b.solve_shot()
    grid_b_after = bb.evaluate("() => __PB__.C.encodeBoard(__PB__.S.grid)")
    score_b_after = bb.evaluate("() => __PB__.S.score")
    synced = wait_until(a, "(args) => __PB__.VS.foe.grid && __PB__.C.encodeBoard(__PB__.VS.foe.grid) === args.g", timeout=5000, arg={"g": grid_b_after})
    check(synced, "B 가 쏜 결과가 A 의 상대 미니 보드에 실시간 동기화된다")
    check(wait_until(a, "(s) => __PB__.VS.foe.score === s", timeout=4000, arg=score_b_after), f"A 화면 상대 점수 {score_b_after} 반영")
    front(a)
    shot(a, "26-대전-상대미니보드-동기화.png")

    # A 가 큰 콤보로 방해를 보낸다 (실제 터치 플레이, 최대 30발)
    sent_before = a.evaluate("() => __PB__.VS.me.sent")
    got_attack = False
    applied_before = bb.evaluate("() => __PB__.VS.me.applied")
    for i in range(40):
        if a.evaluate("() => __PB__.S.phase") != "playing":
            break
        try:
            plan, res = g_a.solve_shot(attack=True)
        except Exception as e:  # noqa: BLE001
            print("    (A shot retry:", str(e)[:70], ")", flush=True)
            a.wait_for_timeout(150); continue
        if plan and (plan["popped"] >= 4 or plan["dropped"] >= 4):
            got_attack = True
            a.wait_for_timeout(150)
            st = a.evaluate("() => ({sent: __PB__.VS.me.sent, toFoe: __PB__.VS.toFoe})")
            check(st["sent"] > sent_before, f"A 큰 콤보로 방해 전송 (sent {sent_before}→{st['sent']}, →보낸 방해 {st['toFoe']})")
            shot(a, "27-대전-방해전송.png")
            break
    check(got_attack, "원격 대전에서 4개 이상 콤보로 상대 방해를 보냈다")
    # 6개가 모이면 B 보드에 한 줄이 밀려온다 — B 쪽에서 받을 방해가 보이는지/밀린 줄이 적용되는지
    if got_attack:
        front(bb)
        wait_until(bb, "() => __PB__.VS.incoming > 0 || __PB__.VS.me.applied > %d" % applied_before, timeout=6000)
        inc = bb.evaluate("() => ({incoming: __PB__.VS.incoming, applied: __PB__.VS.me.applied, meterHidden: document.getElementById('gib-in').hidden, label: document.getElementById('gib-in-label').textContent})")
        note(f"B 받는 방해 상태: {inc}")
        if inc["incoming"] > 0:
            check(not inc["meterHidden"] or inc["applied"] > applied_before, f"B 화면에 받을 방해 표시({inc['label']}) / 적용 {inc['applied']}")
            shot(bb, "28-대전-받을방해.png")
        # 방해가 6개 이상 모일 때까지 A 가 계속 큰 콤보를 노린다 (A 를 앞으로 — 백그라운드에서는 rAF 가 멈춘다)
        front(a)
        for i in range(12):
            if bb.evaluate("() => __PB__.VS.me.applied") > applied_before or a.evaluate("() => __PB__.S.phase") != "playing":
                break
            try:
                plan, res = g_a.solve_shot(attack=True)
            except Exception as e:  # noqa: BLE001
                print("    (A attack retry:", str(e)[:90], ")", flush=True)
                a.wait_for_timeout(150); continue
            print(f"    (A attack {i}: plan popped={plan['popped'] if plan else None} dropped={plan['dropped'] if plan else None} sent={a.evaluate('() => __PB__.VS.me.sent')} appliedB={bb.evaluate('() => __PB__.VS.me.applied')})", flush=True)
            if plan and (plan["popped"] >= 4 or plan["dropped"] >= 4):
                if wait_until(bb, "() => __PB__.VS.me.applied > %d" % applied_before, timeout=1200):
                    break
        if a.evaluate("() => __PB__.S.lockFire"):
            a.wait_for_timeout(550)      # 앞선 발의 클리어 예약이 끝난 뒤에
        if bb.evaluate("() => __PB__.VS.me.applied") <= applied_before and a.evaluate("() => __PB__.S.phase") == "playing":
            # 아직 6개가 안 모였다면, 판을 준비해 큰 콤보 한 발을 실제 터치로 쏠 수 있게 한다
            note("A 가 보낸 방해가 6개 미만 — 큰 콤보가 나오는 판을 준비해 마저 보낸다")
            front(a)
            a.evaluate("""() => {
              const C = __PB_CORE__, S = __PB__.S;
              S.grid = C.createGrid();
              for (let c = 0; c < 6; c++) S.grid[0][c] = 1;
              S.grid[0][6] = 2; S.grid[0][7] = 2; S.grid[1][6] = 2;
              S.current = 1; S.next = 1; S.shot = null; S.lockFire = false; S.combo = 0;
            }""")
            a.wait_for_timeout(150)
            try:
                g_a.solve_shot(attack=True)
            except Exception as e:  # noqa: BLE001
                note("큰 콤보 준비 발사 실패: " + str(e)[:60])
            wait_until(bb, "() => __PB__.VS.me.applied > %d" % applied_before, timeout=2500)
        front(bb)
        if wait_until(bb, "() => __PB__.VS.me.applied > %d" % applied_before, timeout=4000):
            ap = bb.evaluate("() => ({applied: __PB__.VS.me.applied, low: __PB_CORE__.lowestOccupiedRow(__PB__.S.grid), phase: __PB__.S.phase})")
            check(ap["applied"] >= applied_before + 6, f"방해 6개가 모여 B 보드에 한 줄이 밀려 왔다 (applied {applied_before}→{ap['applied']})")
            shot(bb, "29-대전-방해한줄-적용.png")
        else:
            note("이번 판에서는 A 의 방해가 6개까지 모이지 않았다")
    front(a)

    print("\n[10] 원격 대전 — 새로고침 복구·승패·다시하기·나가기", flush=True)
    # 마지막 터치 결과가 서버로 올라갈 때까지(1.2초 하트비트) 조금 기다린 뒤 내 보드·점수를 기록한다
    wait_until(a, "() => !__PB__.VS.busy", timeout=3000)
    a.wait_for_timeout(1400)
    pre = a.evaluate("() => ({code: __PB__.VS.code, slot: __PB__.VS.slot, grid: __PB__.C.encodeBoard(__PB__.S.grid), score: __PB__.S.score, sent: __PB__.VS.me.sent, bubbleCount: __PB_CORE__.countBubbles(__PB__.S.grid), phase: __PB__.S.phase})")
    a.reload(wait_until="networkidle")
    a.wait_for_timeout(1200)
    a.evaluate(SOLVER_JS)
    rec = a.evaluate("() => ({on: __PB__.VS.on, code: __PB__.VS.code, slot: __PB__.VS.slot, phase: __PB__.S.phase, overlay: __PB__.S.overlay, mode: __PB__.S.mode, grid: __PB__.S.grid ? __PB__.C.encodeBoard(__PB__.S.grid) : null, score: __PB__.S.score, foe: __PB__.VS.foe.name, foeHidden: document.getElementById('foe').hidden, kind: __PB__.VS.kind})")
    check(rec["on"] and rec["code"] == pre["code"] and rec["slot"] == pre["slot"], f"플레이 중 새로고침 → 같은 방·같은 자리로 복구 (code={rec['code']}, slot={rec['slot']})")
    check(rec["phase"] == "playing" and rec["overlay"] is None and rec["mode"] == "vs", f"새로고침 뒤 바로 플레이 화면 (phase={rec['phase']}, overlay={rec['overlay']})")
    check(rec["grid"] == pre["grid"] and rec["score"] == pre["score"], f"내 보드·점수가 서버 스냅샷에서 복원된다 (방울 {pre['bubbleCount']}개, 점수 {pre['score']})")
    check(rec["foe"] == "소희" and not rec["foeHidden"], f"상대 패널도 유지 ('{rec['foe']}')")
    check_layout(a, "새로고침 복구 후 플레이 화면")
    shot(a, "30-대전-새로고침복구.png")
    # 복구 뒤에도 실제 터치 발사가 된다
    g_a = Game(a)
    plan, res = g_a.solve_shot()
    check(res is not None and res["after"]["shots"] == res["before"]["shots"] + 1, "새로고침 복구 뒤에도 터치 발사가 정상")
    a.wait_for_timeout(600)
    # 이제 B 를 마감선까지 몰아 A 승리를 만든다: B 가 일부러 터뜨리지 않는 각도로 계속 쏘아
    # 보드를 채우고(천장 낙하·A 의 방해도 밀려온다), 실제 한 줄 밀림으로 마감선을 넘게 한다.
    front(bb)
    bb.evaluate("() => { __PB__.S.timeLimit = true; __PB__.S.dropSec = 16; __PB__.S.dropEvery = 0; }")
    a.evaluate("() => { __PB__.S.timeLimit = true; __PB__.S.dropSec = 16; }")
    g_b = Game(bb)
    angles = [-1.05, -0.8, -0.55, -0.3, -0.05, 0.2, 0.45, 0.7, 0.95]
    kk = 0
    b_over = False

    def fill_b(max_shots):
        nonlocal kk
        for i in range(max_shots):
            ph = bb.evaluate("() => __PB__.S.phase")
            if ph == "result":
                return True
            if ph != "playing":
                return False
            if bb.evaluate("() => __PB__.S.lockFire"):
                bb.wait_for_timeout(500)
                if bb.evaluate("() => __PB__.S.phase") == "result":
                    return True
                continue
            try:
                g_b.drag_fire(angles[kk % len(angles)]); kk += 1
            except Exception:  # noqa: BLE001
                bb.wait_for_timeout(150)
            if bb.evaluate("() => __PB__.S.phase === 'result'"):
                return True
        return bb.evaluate("() => __PB__.S.phase") == "result"

    b_over = fill_b(45)
    if not b_over:
        # 자연스럽게 채워지지 않으면 마감선 한 줄 위까지 앞두고(11줄) 실제 천장/방해 한 줄로 넘기게 한다
        note("B 보드가 아직 마감선에 닿지 않아 11줄을 채우고 계속한다")
        bb.evaluate("""() => {
          const S = __PB__.S;
          for (let r = 10; r <= 11; r++) for (let c = 0; c < S.grid[r].length; c++) if (S.grid[r][c] == null) S.grid[r][c] = [1,3,4][c % 3];
        }""")
        b_over = fill_b(30)
    b_over = b_over or bb.evaluate("() => __PB__.S.phase") == "result"
    print(f"    (B 채우기 {kk}발)", flush=True)
    check(b_over, f"한쪽이 마감선에 닿아 대전이 끝난다 (B phase={bb.evaluate('() => __PB__.S.phase')}, 결과 화면={bb.is_visible('#ov-result')})")
    if b_over:
        bb.wait_for_timeout(500)
        rb = bb.evaluate("() => ({title: document.getElementById('result-title').textContent, sub: document.getElementById('result-sub').textContent})")
        print("    B 결과:", rb, flush=True)
        # B 는 졌거나 이겼거나 결과 화면이 떠야 한다
        check(("아쉬" in rb["title"]) or ("이겼" in rb["title"]), f"B 결과 화면 제목: {rb['title']} ({rb['sub']})")
        check_layout(bb, "원격 대전 결과 (B)")
        shot(bb, "31-대전-결과-B.png")
        if "아쉬" in rb["title"]:
            # A 는 이겼어야 한다
            won_a = wait_until(a, "() => __PB__.S.phase === 'result'", timeout=9000)
            front(a)
            ra = a.evaluate("() => ({title: document.getElementById('result-title').textContent, sub: document.getElementById('result-sub').textContent, me: document.getElementById('result-me').textContent, foeName: document.getElementById('result-foe-name').textContent, foe: document.getElementById('result-foe').textContent})")
            check(won_a and "이겼" in ra["title"], f"B 가 먼저 무너지면 A 가 '이겼어요!' ({ra['title']} / {ra['sub']})")
            check(ra["foeName"] == "소희", f"A 결과 화면 상대 이름/점수 ({ra['foeName']} {ra['foe']}점 · 나 {ra['me']}점)")
            check_layout(a, "원격 대전 결과 (A)")
            shot(a, "32-대전-결과-A-승리.png")

            # 한 판 더 (둘 다) → 같은 방에서 새 판
            a.tap("#btn-rematch")
            a.wait_for_timeout(500)
            front(bb); bb.tap("#btn-rematch")
            same_room = wait_until(a, "(c) => __PB__.VS.code === c && __PB__.VS.status === 'waiting' && __PB__.S.overlay === 'ov-vs'", timeout=6000, arg=pre["code"])
            check(same_room, f"한 판 더 → 같은 방({pre['code']}) 대기 화면")
            check(wait_until(bb, "(c) => __PB__.VS.code === c && __PB__.VS.status === 'waiting'", timeout=5000, arg=pre["code"]), "B 도 같은 방 대기 화면")
            check(a.is_visible("#vs-pane-wait"), "A 대기 화면 표시")
            front(a)
            shot(a, "33-대전-한판더-대기.png")
            a.tap("#btn-vs-ready"); a.wait_for_timeout(300)
            bb.tap("#btn-vs-ready")
            check(wait_until(a, "() => __PB__.S.phase === 'playing'", timeout=10000), "한 판 더 → 다시 3·2·1 뒤 시작")
            check(wait_until(bb, "() => __PB__.S.phase === 'playing'", timeout=6000), "B 도 새 판 시작")
            a.wait_for_timeout(250)
            chk_new = a.evaluate("() => ({score: __PB__.S.score, bubbles: __PB_CORE__.countBubbles(__PB__.S.grid)})")
            check(chk_new["score"] == 0 and chk_new["bubbles"] > 0, f"새 판은 점수 0·새 보드 (방울 {chk_new['bubbles']}개)")
            same2 = a.evaluate("() => __PB__.C.encodeBoard(__PB__.S.grid)") == bb.evaluate("() => __PB__.C.encodeBoard(__PB__.S.grid)")
            check(same2, "새 판도 양쪽 시작 보드가 같다")

            # 이번에는 A 가 나가기: 일시정지 → 대전 나가기 → B 승리
            front(a)
            a.tap("#btn-pause"); a.wait_for_timeout(300)
            check(a.is_visible("#ov-pause") and a.eval_on_selector("#btn-quit", "e => e.textContent") == "대전 나가기", "대전 일시정지 화면에 '대전 나가기'")
            shot(a, "34-대전-일시정지.png")
            a.tap("#btn-quit")
            a.wait_for_timeout(900)
            check(a.is_visible("#ov-vs") and a.is_visible("#vs-pane-net"), "대전 나가기 → A 는 로비로")
            bree = wait_until(bb, "() => __PB__.S.phase === 'result'", timeout=6000)
            rb2 = bb.evaluate("() => ({title: document.getElementById('result-title').textContent, sub: document.getElementById('result-sub').textContent})")
            check(bree and "이겼" in rb2["title"], f"상대가 나가면 남은 쪽(B)이 '이겼어요!' ({rb2['title']} / {rb2['sub']})")
            shot(bb, "35-대전-상대나감-승리.png")
            # 결과 화면의 '로비로' / '혼자 하기'
            front(bb)
            bb.tap("#btn-result-lobby"); bb.wait_for_timeout(600)
            check(bb.is_visible("#ov-vs") and bb.is_visible("#vs-pane-net"), "결과 화면 '로비로' → 로비")
            bb.tap("#btn-vs-close"); bb.wait_for_timeout(350)
            check(bb.is_visible("#ov-menu") and bb.evaluate("() => __PB__.S.mode") == "solo", "로비 닫기 → 혼자 하기 메뉴")


def webgl_off_suite(playwright, port):
    print("\n[11] WebGL 꺼진 환경(아이폰 WebView 폴백) — Canvas 2D 렌더링 확인", flush=True)
    global BASE
    b = playwright.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--disable-webgl", "--disable-webgl2", "--disable-gpu"], env=ENV)
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
    ctx.add_init_script("""(() => {
      const orig = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (type) {
        if (typeof type === 'string' && /webgl/i.test(type)) return null;
        return orig.apply(this, arguments);
      };
    })();""")
    ctx.add_cookies([{"name": "pb_user", "value": "u-nogl", "url": BASE}])
    pg = ctx.new_page()
    attach(pg, "nogl")
    pg.goto(BASE + "/", wait_until="networkidle")
    pg.wait_for_timeout(600)
    gl = pg.evaluate("() => { const c = document.createElement('canvas'); return {gl: !!c.getContext('webgl'), gl2: !!c.getContext('webgl2'), boardCtx2d: !!document.getElementById('board').getContext('2d')}; }")
    check(gl["gl"] is False and gl["gl2"] is False and gl["boardCtx2d"], f"WebGL 사용 불가 환경 확인 (webgl={gl['gl']}, webgl2={gl['gl2']}, 2d={gl['boardCtx2d']})")
    st = pg.evaluate(RENDER_STATS_JS)
    check(st.get("ok") and st["colors"] > 40 and st["opaque"] > 1000, f"WebGL 없이도 2D 캔버스로 화면이 그려진다 (색 {st.get('colors')}종, 샘플 {st.get('opaque')}/{st.get('samples')})")
    check_layout(pg, "WebGL 꺼짐 · 시작 화면")
    shot(pg, "36-webgl꺼짐-시작화면.png")
    pg.tap("#btn-continue")
    pg.wait_for_timeout(450)
    pg.evaluate(SOLVER_JS)
    g = Game(pg)
    plan, res = g.solve_shot()
    st2 = pg.evaluate(RENDER_STATS_JS)
    check(res is not None and res["after"]["shots"] == res["before"]["shots"] + 1, "WebGL 꺼진 환경에서도 터치 조준·발사가 동작")
    check(st2.get("ok") and st2["colors"] > 40, f"플레이 화면도 정상 렌더링 (색 {st2.get('colors')}종)")
    check_layout(pg, "WebGL 꺼짐 · 플레이 중")
    shot(pg, "37-webgl꺼짐-플레이.png")
    b.close()


def new_context(browser, user):
    c = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                            is_mobile=True, has_touch=True, locale="ko-KR")
    c.add_cookies([{"name": "pb_user", "value": user, "url": BASE}])
    return c


def main():
    part = "all"
    if "--part" in sys.argv:
        part = sys.argv[sys.argv.index("--part") + 1]
    os.makedirs(SHOTS, exist_ok=True)
    if part == "all":
        for f in os.listdir(SHOTS):
            try:
                os.remove(os.path.join(SHOTS, f))
            except OSError:
                pass
    import logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    flask_app = make_server()
    threading.Thread(target=lambda: flask_app.run(port=PORT, use_reloader=False, threaded=True), daemon=True).start()
    time.sleep(1.1)
    print("[0] 서버 준비", BASE, "· part=" + part, flush=True)
    T0 = time.time()

    with sync_playwright() as p:
        if part in ("all", "solo"):
            b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"], env=ENV)
            ctx = new_context(b, "u-suhyung")
            page = ctx.new_page()
            attach(page, "solo")
            solo_suite(b, ctx, page)
            print(f"    (t={time.time()-T0:.0f}s)", flush=True)
            ctx.close(); b.close()

        if part in ("all", "bot"):
            b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"], env=ENV)
            ctx = new_context(b, "u-suhyung")
            page = ctx.new_page()
            attach(page, "bot")
            page.goto(BASE + "/", wait_until="networkidle")
            page.wait_for_timeout(500)
            page.evaluate(SOLVER_JS)
            bot_suite(b, page)
            print(f"    (t={time.time()-T0:.0f}s)", flush=True)
            ctx.close(); b.close()

        if part in ("all", "vs"):
            # 원격 대전: 브라우저 두 대(서로 다른 사용자)
            b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"], env=ENV)
            ca = new_context(b, "u-suhyung"); cb = new_context(b, "u-sohee")
            pa = ca.new_page(); pb = cb.new_page()
            attach(pa, "vsA"); attach(pb, "vsB")
            pa.goto(BASE + "/", wait_until="networkidle"); pa.wait_for_timeout(500); pa.evaluate(SOLVER_JS)
            pb.goto(BASE + "/", wait_until="networkidle"); pb.wait_for_timeout(500); pb.evaluate(SOLVER_JS)
            vs_suite(b, pa, pb, None)
            print(f"    (t={time.time()-T0:.0f}s)", flush=True)
            ca.close(); cb.close(); b.close()

        if part in ("all", "nogl"):
            webgl_off_suite(p, PORT)
            print(f"    (t={time.time()-T0:.0f}s)", flush=True)

    print("\n=========== 오류/네트워크 ===========", flush=True)
    print("console error / pageerror:", len(ERRORS))
    for e in ERRORS[:20]:
        print("  -", e)
    print("HTTP 4xx·5xx / requestfailed:", len(NETBAD))
    for e in NETBAD[:20]:
        print("  -", e)
    if ERRORS:
        FAILS.append(f"콘솔/페이지 오류 {len(ERRORS)}건")
    if NETBAD:
        FAILS.append(f"HTTP 실패 {len(NETBAD)}건")
    print("\n=========== 결과 ===========", flush=True)
    if FAILS:
        print(f"실패 {len(FAILS)}건:")
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("모든 점검 통과 · 스크린샷:", SHOTS)


if __name__ == "__main__":
    main()
