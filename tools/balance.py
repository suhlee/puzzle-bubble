#!/usr/bin/env python3
"""스테이지 난이도 시뮬레이션.

'3개 이상 같은 색을 노리는' 탐욕적인 플레이어를 흉내 내어 스테이지를 몇 발 만에
깨는지 3회씩 재고 중간값을 보여 준다. 4발 이하면 너무 쉽고, 못 깨면 너무 어렵다.

사용법: python3 tools/balance.py [스테이지번호...]
"""
from __future__ import annotations

import json
import os
import sys

import quickjs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

JS = r"""
(function () {
  var C = __PB_CORE__;
  var ROW_H = C.ROW_H;
  var OUT = [];
  var lastColor = 1;

  function muzzleY() { return 1 + (C.DANGER_ROW + 1) * ROW_H + 0.35; }

  // 지금 색으로 가장 많이 터뜨릴 수 있는 각도 (터질 게 없으면 같은 색 옆에 붙는 각도)
  function bestShot(grid) {
    var best = null;
    for (var i = 0; i <= 120; i++) {
      var a = -1.32 + (2.64 * i) / 120;
      var tr = C.traceShot(grid, C.COLS, muzzleY(), a, 4);
      if (!tr.cell) continue;
      var cluster = C.previewMatch(grid, tr.cell, lastColor);
      var sc = cluster.length >= 3 ? cluster.length : 0;
      if (!sc) {
        var ns = C.neighbours(tr.cell.r, tr.cell.c);
        for (var k = 0; k < ns.length; k++) {
          var v = grid[ns[k][0]][ns[k][1]];
          if (v !== null && v === lastColor) { sc = 0.4; break; }
        }
      }
      sc -= tr.cell.r * 0.01;   // 가능하면 위쪽에 붙인다
      if (!best || sc > best.sc) best = { sc: sc, cell: tr.cell };
    }
    return best;
  }

  for (var s = 0; s < C.STAGES.length; s++) {
    var st = C.STAGES[s];
    var runs = [];
    for (var trial = 0; trial < 3; trial++) {
      var grid = C.stageGrid(st);
      var total = C.countBubbles(grid);
      var shots = 0, combo = 0, score = 0;
      var cleared = false;
      while (shots < 60) {
        var colors = C.colorsOnBoard(grid);
        if (!colors.length) { cleared = true; break; }
        lastColor = colors[Math.floor(Math.random() * colors.length)];
        var shot = bestShot(grid);
        if (!shot) break;
        shots++;
        var res = C.resolveShot(grid, shot.cell, lastColor, combo + 1);
        score += res.score;
        combo = res.popped.length ? combo + 1 : 0;
        if (res.cleared) { cleared = true; break; }
        if (C.lowestOccupiedRow(grid) >= C.DANGER_ROW) break;
        if (st.dropEvery && shots % st.dropEvery === 0) {
          if (!C.pushCeiling(grid, st.colors, Math.random)) break;
        }
      }
      runs.push({ shots: shots, cleared: cleared, score: score, total: total });
    }
    var list = runs.map(function (r) { return r.shots; }).sort(function (a, b) { return a - b; });
    OUT.push({
      n: s + 1, name: st.name, bubbles: runs[0].total,
      median: list[1], all: list,
      cleared: runs.filter(function (r) { return r.cleared; }).length,
      score: Math.round(runs.reduce(function (a, r) { return a + r.score; }, 0) / 3)
    });
  }
  return JSON.stringify(OUT);
})()
"""


def main() -> None:
    with open(os.path.join(ROOT, "src", "bubble-core.js"), encoding="utf-8") as f:
        core = f.read()
    ctx = quickjs.Context()
    ctx.eval(core)
    res = json.loads(ctx.eval(JS))
    only = [int(a) for a in sys.argv[1:] if a.isdigit()]
    print(f"{'#':>3} {'이름':10s} {'방울':>4} {'중간':>4} {'3회 발수':>16} {'평균점수':>8} {'클리어':>6}")
    hard, easy = [], []
    for r in res:
        if only and r["n"] not in only:
            continue
        print(f"{r['n']:>3} {r['name']:10s} {r['bubbles']:>4} {r['median']:>4} "
              f"{str(r['all']):>16} {r['score']:>8} {r['cleared']}/3")
        if r["cleared"] < 3:
            hard.append(r["n"])
        elif r["median"] <= 4:
            easy.append(r["n"])
    print()
    if easy:
        print("너무 쉬움:", easy)
    if hard:
        print("어려움:", hard)


if __name__ == "__main__":
    main()
