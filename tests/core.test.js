/* 퍼즐 버블 — 규칙 단위 테스트
 * quickjs 로 src/bubble-core.js 를 먼저 실행한 뒤 이 파일을 실행한다.
 * 결과는 globalThis.__TEST_RESULT__ 에 담는다.
 */
(function () {
  'use strict';
  var C = globalThis.__PB_CORE__;
  var passed = 0, failed = [], cases = [];

  function ok(name, cond, info) {
    if (cond) { passed++; cases.push('PASS ' + name); }
    else { failed.push(name + (info ? ' → ' + info : '')); cases.push('FAIL ' + name); }
  }
  function eq(name, a, b) { ok(name, a === b, '기대 ' + b + ' / 실제 ' + a); }
  function close(name, a, b, eps) {
    ok(name, Math.abs(a - b) <= (eps || 1e-6), '기대 ' + b + ' / 실제 ' + a);
  }
  function makeGrid(rows) {
    // rows: [[r,c,color], ...]
    var g = C.createGrid();
    for (var i = 0; i < rows.length; i++) g[rows[i][0]][rows[i][1]] = rows[i][2];
    return g;
  }

  /* ---------------------------------------------------------- 격자 기하 */
  eq('COLS = 8', C.COLS, 8);
  eq('홀수 줄은 7칸', C.colsInRow(1), 7);
  eq('짝수 줄은 8칸', C.colsInRow(4), 8);
  eq('첫 줄 중심 y = 1', C.cellPos(0, 0).y, 1);
  eq('첫 줄 첫 칸 x = 1', C.cellPos(0, 0).x, 1);
  eq('마지막 칸 x = 15', C.cellPos(0, 7).x, 15);
  close('홀수 줄은 반 칸 오른쪽', C.cellPos(1, 0).x, 2);
  close('줄 간격 √3', C.cellPos(1, 0).y, 1 + Math.sqrt(3));

  eq('모서리 이웃 2개', C.neighbours(0, 0).length, 2);
  eq('가장자리 이웃 4개', C.neighbours(0, 3).length, 4);
  eq('안쪽 이웃 6개', C.neighbours(5, 3).length, 6);
  (function () {
    var ns = C.neighbours(5, 3).map(function (p) { return p[0] + ':' + p[1]; }).sort().join(',');
    eq('안쪽 이웃 좌표', ns, '4:3,4:4,5:2,5:4,6:3,6:4');
  })();
  (function () {
    var ns = C.neighbours(1, 0).map(function (p) { return p[0] + ':' + p[1]; }).sort().join(',');
    eq('홀수 줄 이웃 좌표', ns, '0:0,0:1,1:1,2:0,2:1');
  })();

  /* ---------------------------------------------------------- 스테이지 */
  ok('스테이지 15개 이상', C.STAGES.length >= 15, C.STAGES.length + '개');
  (function () {
    var bad = [], floatingStages = [];
    for (var i = 0; i < C.STAGES.length; i++) {
      var st = C.STAGES[i];
      var rows = C.stageRows(st);
      for (var r = 0; r < rows.length; r++) {
        if (rows[r].length !== C.colsInRow(r)) bad.push(st.name + ':' + r);
        for (var c = 0; c < rows[r].length; c++) {
          var ch = rows[r].charAt(c);
          if (ch !== '.' && !(Number(ch) >= 1 && Number(ch) <= st.colors)) bad.push(st.name + ' 색 ' + ch);
        }
      }
      // 시작부터 공중에 뜬 방울이 있으면 안 된다
      var g = C.stageGrid(st);
      if (C.detachedCells(g).length) floatingStages.push(st.name);
      // 첫 줄은 꽉 차 있어야 스테이지가 쉽게 무너지지 않는다
      var top = 0;
      for (var k = 0; k < C.colsInRow(0); k++) if (g[0][k] != null) top++;
      if (top !== C.COLS) bad.push(st.name + ' 첫 줄 빈칸');
    }
    ok('모든 스테이지 줄 길이·색 범위 정상', bad.length === 0, bad.join(', '));
    ok('시작 배치에 뜬 방울 없음', floatingStages.length === 0, floatingStages.join(', '));
  })();
  (function () {
    var names = C.STAGES.map(function (s) { return s.name; });
    ok('스테이지 이름 중복 없음', new Set(names).size === names.length);
    ok('스테이지마다 방울 15개 이상', C.STAGES.every(function (st) {
      return C.countBubbles(C.stageGrid(st)) >= 15;
    }));
    ok('후반부는 천장이 내려온다', C.STAGES.slice(8).some(function (st) { return st.dropEvery > 0; }));
    ok('초반부는 천장이 고정', C.STAGES.slice(0, 5).every(function (st) { return st.dropEvery === 0; }));
  })();

  /* ---------------------------------------------------------- 같은 색 덩어리 */
  (function () {
    var g = makeGrid([[0, 0, 1], [0, 1, 1], [1, 0, 1], [0, 2, 2]]);
    eq('같은 색 3개 연결', C.sameColorCluster(g, 0, 0).length, 3);
    eq('다른 색은 따로', C.sameColorCluster(g, 0, 2).length, 1);
    eq('빈칸은 0', C.sameColorCluster(g, 0, 5).length, 0);
  })();

  /* ---------------------------------------------------------- 떠 있는 섬 */
  (function () {
    var g = makeGrid([[0, 0, 2], [1, 0, 2], [2, 0, 3]]);
    eq('천장에 이어진 방울은 그대로', C.detachedCells(g).length, 0);
    g[1][0] = null;   // 중간 연결을 끊으면 아래 방울이 뜬다
    eq('끊긴 방울 하나', C.detachedCells(g).length, 1);
    var g2 = makeGrid([[0, 0, 2], [1, 0, 2], [2, 0, 3], [2, 1, 3]]);
    eq('붙어 있는 두 방울 모두 뜬다', (function () { g2[1][0] = null; return C.detachedCells(g2).length; })(), 2);
  })();

  /* ---------------------------------------------------------- 한 발 처리 */
  (function () {
    var g = makeGrid([[0, 0, 1], [0, 1, 1], [0, 2, 1]]);
    var res = C.resolveShot(g, { r: 0, c: 3 }, 1, 1);
    eq('4개가 터짐', res.popped.length, 4);
    eq('터진 자리는 빈칸', g[0][3], null);
    eq('점수 = 4*10 + 1*8', res.score, 48);
    eq('보드가 비면 cleared', res.cleared, true);
  })();
  (function () {
    var g = makeGrid([[0, 0, 1], [0, 1, 2]]);
    var res = C.resolveShot(g, { r: 0, c: 3 }, 1, 1);
    eq('2개는 터지지 않음', res.popped.length, 0);
    eq('그래도 방울은 붙는다', g[0][3], 1);
    eq('점수 0', res.score, 0);
  })();
  (function () {
    // 1 세 개를 터뜨리면 그 아래 매달려 있던 3 세 개가 떨어진다
    var g = makeGrid([
      [0, 0, 2],
      [1, 0, 1], [1, 1, 1], [1, 2, 1],
      [2, 3, 3], [2, 4, 3], [2, 5, 3]
    ]);
    var res = C.resolveShot(g, { r: 1, c: 3 }, 1, 1);
    eq('놓은 방울까지 4개가 터짐', res.popped.length, 4);
    eq('3 세 개가 떨어짐', res.dropped.length, 3);
    eq('떨어진 방울 색', res.dropped[0].color, 3);
    eq('낙하 점수 포함', res.score, C.scoreFor(4, 3, 1));
    eq('천장 방울은 남음', g[0][0], 2);
  })();
  (function () {
    var g = makeGrid([[0, 0, 1], [0, 1, 1], [0, 2, 1]]);
    var before = JSON.stringify(g);
    var preview = C.previewMatch(g, { r: 0, c: 3 }, 1);
    eq('미리보기 4개', preview.length, 4);
    eq('미리보기는 격자를 바꾸지 않음', JSON.stringify(g), before);
    eq('미리보기 - 안 맞으면 빈 배열', C.previewMatch(g, { r: 0, c: 3 }, 2).length, 0);
  })();

  /* ---------------------------------------------------------- 점수 */
  ok('많이 터질수록 점수 증가', C.scoreFor(5, 0, 1) > C.scoreFor(3, 0, 1));
  ok('낙하에 보너스', C.scoreFor(3, 4, 1) > C.scoreFor(3, 0, 1));
  ok('콤보 배수', C.scoreFor(3, 0, 3) > C.scoreFor(3, 0, 1));
  eq('콤보 상한', C.scoreFor(3, 0, 99), Math.round((3 * 10) * 2));

  /* ---------------------------------------------------------- 궤적 */
  (function () {
    var g = C.createGrid();
    var m = { x: C.COLS, y: 1 + (C.DANGER_ROW + 1) * C.ROW_H + 0.35 };
    var tr = C.traceShot(g, m.x, m.y, 0, 6);
    ok('똑바로 쏘면 착탄 칸이 있다', !!tr.cell);
    eq('빈 보드에 똑바로 쏘면 첫 줄', tr.cell.r, 0);
    ok('착탄 칸은 비어 있다', g[tr.cell.r][tr.cell.c] == null);
    var last = tr.pts[tr.pts.length - 1];
    close('경로 끝은 칸 중심', last.x, C.cellPos(tr.cell.r, tr.cell.c).x);
    close('경로 끝 y', last.y, C.cellPos(tr.cell.r, tr.cell.c).y);
  })();
  (function () {
    var g = C.stageGrid(C.STAGES[2]);
    var below = C.traceShot(g, C.COLS, 1 + (C.DANGER_ROW + 1) * C.ROW_H + 0.35, 0, 6);
    ok('방울 아래로 쏘면 그 아래 칸에 붙는다', below.cell.r > 2, 'r=' + (below.cell && below.cell.r));
    var m = { x: C.COLS, y: 1 + (C.DANGER_ROW + 1) * C.ROW_H + 0.35 };
    var tr = C.traceShot(g, m.x, m.y, 1.1, 6);
    ok('비스듬히 쏘면 벽에 튕긴다', tr.bounces.length >= 1, tr.bounces.length + '회');
    ok('튕긴 뒤에도 착탄 칸이 있다', !!tr.cell);
    ok('착탄 칸은 붙을 수 있는 자리', tr.cell.r === 0 || C.neighbours(tr.cell.r, tr.cell.c).some(function (p) {
      return g[p[0]][p[1]] != null;
    }));
    ok('경로 위 어느 곳도 방울 안쪽이 아니다', tr.pts.every(function (p) {
      return !C.hitsBubble(g, p.x, p.y);
    }));
  })();
  (function () {
    var g = makeGrid([[0, 3, 1], [0, 4, 1]]);
    var cell = C.snapCell(g, C.cellPos(0, 3).x, C.cellPos(0, 3).y);
    ok('이미 찬 칸은 고르지 않는다', !(cell.r === 0 && cell.c === 3));
    ok('찾은 칸은 비어 있다', g[cell.r][cell.c] == null);
  })();
  (function () {
    // 빈 보드: 어디로 쏘아도 첫 줄에 붙는다
    var g = C.createGrid();
    var m = { x: C.COLS, y: 1 + (C.DANGER_ROW + 1) * C.ROW_H + 0.35 };
    for (var i = -6; i <= 6; i++) {
      var tr = C.traceShot(g, m.x, m.y, i * 0.2, 8);
      if (!tr.cell) { ok('빈 보드 각도 ' + (i * 0.2).toFixed(1), false); return; }
      if (tr.cell.r !== 0) { ok('빈 보드는 첫 줄에 붙는다 (각도 ' + (i * 0.2).toFixed(1) + ')', false, 'r=' + tr.cell.r); return; }
    }
    ok('빈 보드는 모든 각도에서 첫 줄에 붙는다', true);
  })();

  /* ---------------------------------------------------------- 천장 내려오기 */
  (function () {
    var g = makeGrid([[0, 0, 1], [0, 1, 2], [0, 2, 3]]);
    var before = C.countBubbles(g);
    var okPush = C.pushCeiling(g, 3, C.mulberry32(1));
    eq('천장이 내려온다', okPush, true);
    eq('아래 줄로 밀림', g[1][0], 1);
    eq('새 첫 줄은 8칸 모두 참', C.colsInRow(0), g[0].filter(function (v) { return v != null; }).length);
    eq('방울 수 = 이전 + 8', C.countBubbles(g), before + 8);
  })();
  (function () {
    var g = C.createGrid();
    g[C.ROWS - 1][0] = 1;
    eq('바닥까지 차면 내려오지 못한다', C.pushCeiling(g, 3, C.mulberry32(1)), false);
  })();
  (function () {
    // 8칸짜리 줄이 7칸짜리로 내려갈 때 넘치는 한 칸은 버려진다
    var g = C.createGrid();
    for (var c = 0; c < C.COLS; c++) g[0][c] = 1;
    C.pushCeiling(g, 3, C.mulberry32(1));
    eq('밀린 줄은 7칸', g[1].length, 7);
    eq('넘친 방울은 떨어져 나감', g[1][6], 1);
    eq('그 줄 마지막 칸은 비었다', g[1].filter(function (v) { return v != null; }).length, 7);
  })();

  /* ---------------------------------------------------------- 색 고르기 */
  (function () {
    var g = makeGrid([[0, 0, 3], [0, 1, 3]]);
    var rng = C.mulberry32(7), allThree = true;
    for (var i = 0; i < 300; i++) if (C.pickShotColor(g, 5, rng) !== 3) allThree = false;
    ok('보드에 있는 색만 쏜다', allThree);
    var empty = C.createGrid();
    var seen = {};
    for (var j = 0; j < 300; j++) seen[C.pickShotColor(empty, 4, rng)] = 1;
    eq('빈 보드에서는 4색 모두 나온다', Object.keys(seen).length, 4);
  })();

  /* ---------------------------------------------------------- 아케이드 */
  (function () {
    var g = C.arcadeGrid(4, 5, C.mulberry32(3));
    var n = C.countBubbles(g);
    ok('아케이드 시작 배치에 방울이 있다', n > 12, n + '개');
    eq('아케이드 배치도 뜬 방울 없음', C.detachedCells(g).length, 0);
    ok('아케이드 배치는 5줄 이내', C.lowestOccupiedRow(g) <= 4);
  })();

  /* ---------------------------------------------------------- 위험선 */
  (function () {
    var g = C.createGrid();
    eq('빈 보드의 lowest = -1', C.lowestOccupiedRow(g), -1);
    g[9][2] = 1;
    eq('가장 아래 방울 줄', C.lowestOccupiedRow(g), 9);
    ok('위험선 상수', C.DANGER_ROW > 6 && C.DANGER_ROW < C.ROWS);
  })();

  /* ---------------------------------------------------------- 대전 규칙 */
  (function () {
    eq('3개만 터뜨리면 방해 없음', C.attackFor(3, 0, 1), 0);
    eq('4개면 방해 1', C.attackFor(4, 0, 1), 1);
    eq('7개면 방해 4', C.attackFor(7, 0, 1), 4);
    eq('떨어뜨리기 3개는 아직 없음', C.attackFor(3, 3, 1), 0);
    eq('떨어뜨리기 4개면 방해 1', C.attackFor(0, 4, 1), 1);
    ok('콤보가 붙으면 더 아프다', C.attackFor(4, 0, 3) > C.attackFor(4, 0, 1));
    eq('한 발 최대치는 6', C.attackFor(20, 20, 9), C.GARBAGE_MAX);
    eq('아무것도 안 터지면 0', C.attackFor(0, 0, 0), 0);
  })();
  (function () {
    var g = C.stageGrid(C.STAGES[0]);
    var s = C.encodeBoard(g);
    ok('보드 문자열은 14줄', s.split('/').length, C.ROWS);
    ok('빈칸은 0', s.indexOf('0') >= 0);
    var back = C.decodeBoard(s);
    eq('인코딩·디코딩 왕복', C.encodeBoard(back), s);
    eq('왕복한 보드의 방울 수', C.countBubbles(back), C.countBubbles(g));
    eq('빈 보드도 왕복', C.encodeBoard(C.decodeBoard('')), C.encodeBoard(C.createGrid()));
    eq('빈 문자열이면 빈 보드', C.countBubbles(C.decodeBoard('')), 0);
    ok('문자열 길이가 통신에 무난함', s.length <= 130, s.length);
  })();
  (function () {
    var g = C.createGrid();
    eq('빈 보드 위험도 0', C.dangerLevel(g), 0);
    g[6][0] = 1;
    close('6줄이면 위험도 절반', C.dangerLevel(g), 6 / C.DANGER_ROW);
    g[C.DANGER_ROW][0] = 1;
    eq('마감선이면 위험도 1', C.dangerLevel(g), 1);
  })();
  (function () {
    var g = makeGrid([[0, 0, 1], [0, 1, 2]]);
    var before = C.countBubbles(g);
    eq('방해 한 줄이 내려온다', C.pushGarbage(g, 4, C.mulberry32(2)), true);
    eq('방해는 8개가 늘어난다', C.countBubbles(g), before + 8);
    eq('내 방울은 한 줄 아래로', g[1][0], 1);
    eq('방해 6개는 한 줄', C.garbageRows(6), 1);
    eq('방해 5개는 아직', C.garbageRows(5), 0);
    eq('방해 13개는 두 줄', C.garbageRows(13), 2);
  })();

  /* ---------------------------------------------------------- 오리지널 규칙 */
  (function () {
    ok('한 발 고민 시간 10초', C.SHOT_TIME === 10);
    ok('초반 스테이지는 천장이 느리게', C.stageDropSec(0) > C.stageDropSec(17));
    ok('아케이드가 가장 짧다', C.stageDropSec(-1) <= C.stageDropSec(17));
    eq('시간이 넉넉하면 경고 없음', C.dropWarning(9, null), 0);
    close('3초 남으면 경고', C.dropWarning(3, null), 0.25);
    eq('0초면 최대 경고', C.dropWarning(0, null), 1);
    close('마지막 2발이면 경고', C.dropWarning(99, 2), 1 - 2 / 3);
    eq('시간·발수 중 센 쪽', C.dropWarning(2, 99), 0.5);
    eq('3개 낙하는 이름표 없음', C.comboLabel(3, 3, 1), '');
    eq('4개 낙하 GREAT', C.comboLabel(3, 4, 1), 'GREAT!');
    eq('7개 낙하 EXCELLENT', C.comboLabel(3, 7, 1), 'EXCELLENT!');
    eq('3연쇄 NICE', C.comboLabel(3, 0, 3), 'NICE!');
    eq('4연쇄 SUPER', C.comboLabel(3, 0, 4), 'SUPER!');
    eq('6개 팡 GREAT', C.comboLabel(6, 0, 1), 'GREAT!');
  })();

  /* ---------------------------------------------------------- 입력 히트박스 (색 교체는 NEXT 만) */
  (function () {
    // 실제 배치와 같은 비율: 반지름 r=20, NEXT 는 대포에서 오른쪽으로 4.35r, 반지름 0.88r
    var r = 20, cx = 200, cy = 600;
    var nx = cx + 4.35 * r, ny = cy - 0.15 * r, nr = 0.88 * r;
    ok('NEXT 구슬 한가운데를 누르면 교체', C.nextHit(nx, ny, nx, ny, nr));
    ok('NEXT 구슬 톡 옆(1.0r)도 교체', C.nextHit(nx + nr * 0.9, ny, nx, ny, nr));
    ok('위의 ⇄ 배지도 교체', C.nextHit(nx, ny - nr * 1.5, nx, ny, nr));
    ok('아래 NEXT 글자도 교체', C.nextHit(nx, ny + nr * 1.6, nx, ny, nr));
    ok('NEXT 옆 1.3칸은 교체 아님', C.nextHit(nx + nr * 1.3, ny, nx, ny, nr) === false);
    ok('NEXT 위·아래 멀리는 교체 아님',
       C.nextHit(nx, ny - nr * 3, nx, ny, nr) === false && C.nextHit(nx, ny + nr * 3.2, nx, ny, nr) === false);
    ok('대포 한가운데는 교체 아님', C.nextHit(cx, cy, nx, ny, nr) === false);
    ok('대포 주변(±1.8r)도 교체 아님',
       C.nextHit(cx, cy - r * 1.8, nx, ny, nr) === false && C.nextHit(cx - r * 1.6, cy, nx, ny, nr) === false);
    ok('보드 아래·하단 가장자리도 교체 아님',
       C.nextHit(cx, cy - r * 6, nx, ny, nr) === false && C.nextHit(cx + r * 2.6, cy + r * 0.4, nx, ny, nr) === false);

    ok('대포 한가운데는 발사 영역', C.fireZone(cx, cy, cx, cy, r));
    ok('대포 받침 아래쪽도 발사 영역', C.fireZone(cx, cy + r * 1.5, cx, cy, r));
    ok('NEXT 구슬은 발사 영역 아님', C.fireZone(nx, ny, cx, cy, r) === false);
    ok('보드 쪽은 발사 영역 아님', C.fireZone(cx, cy - r * 5, cx, cy, r) === false);
    ok('대포에서 먼 하단 가장자리도 발사 영역 아님', C.fireZone(cx - r * 3.5, cy + r * 0.5, cx, cy, r) === false);
  })();

  globalThis.__TEST_RESULT__ = { passed: passed, failed: failed, cases: cases, total: passed + failed.length };
})();
