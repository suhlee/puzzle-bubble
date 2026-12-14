/* 퍼즐 버블 — 규칙 엔진
 *
 * 화면·소리와 분리된 순수 로직만 담는다(테스트에서 그대로 실행).
 * 좌표는 '방울 반지름 = 1' 인 논리 단위를 쓴다.
 *   · 천장은 y = 0, 첫 줄 중심은 y = 1
 *   · 줄 간격 ROW_H = √3 (육각 격자)
 *   · 짝수 줄(even)은 8칸(중심 x = 1,3,…,15), 홀수 줄은 7칸(중심 x = 2,4,…,14)
 */
(function (root) {
  'use strict';

  var COLS = 8;              // 짝수 줄 칸 수
  var ROWS = 14;             // 보드가 가질 수 있는 최대 줄 수(천장이 내려와도 버틸 여유)
  var ROW_H = Math.sqrt(3);  // 줄 간격(반지름 1 기준)
  var DANGER_ROW = 12;       // 이 줄까지 방울이 내려오면 게임오버

  /* 오리지널 감각의 시간 압박 */
  var SHOT_TIME = 10;        // 한 발 겨눌 수 있는 시간(초) — 넘으면 지금 방향으로 자동 발사
  var DROP_WARN_SECONDS = 4; // 천장이 내려오기 이만큼 전부터 덜덜 흔들린다
  var DROP_WARN_SHOTS = 2;   // 남은 발수가 이만큼이면 마찬가지
  var DANGER_WARN_ROWS = 2;  // 마감선 위 이만큼까지 오면 경고

  /* 방울 색 — 3D 광택은 밝은 하이라이트(light) / 기본(mid) / 그늘(dark) / 바닥(deep) 4단계로 만든다.
     glyph 는 색을 구분하기 어려운 사람도 같은 색을 알아볼 수 있게 넣는 무늬다. */
  var PALETTE = [
    { id: 1, key: 'coral',  name: '코랄', light: '#ffd3d8', mid: '#ff5f74', dark: '#b41632', deep: '#5c0119', glow: '#ff8fa0', glyph: 'heart' },
    { id: 2, key: 'lemon',  name: '레몬', light: '#fff4c9', mid: '#ffcb32', dark: '#c88700', deep: '#6b4300', glow: '#ffe089', glyph: 'star' },
    { id: 3, key: 'mint',   name: '민트', light: '#cffff0', mid: '#3fdd97', dark: '#0c9a58', deep: '#024c2a', glow: '#8bf5c6', glyph: 'clover' },
    { id: 4, key: 'azure',  name: '아주르', light: '#d5ecff', mid: '#4aa9ff', dark: '#0f63c4', deep: '#052c5e', glow: '#96d0ff', glyph: 'drop' },
    { id: 5, key: 'violet', name: '바이올렛', light: '#ecdcff', mid: '#b17dff', dark: '#6a2fd0', deep: '#2d0a6b', glow: '#cfa8ff', glyph: 'diamond' }
  ];

  /* 스테이지 — half 는 좌우 대칭인 반쪽 4칸.
     짝수 줄: a b c d d c b a (8칸) / 홀수 줄: a b c d c b a (7칸)
     '.' 은 빈칸, 숫자는 색 번호. dropEvery 는 몇 발마다 천장이 한 줄 내려오는지(0 = 안 내려옴). */
  var STAGES = [
    { name: '첫 방울',      colors: 3, dropEvery: 0, half: ['1123', '1123', '.122', '..22'] },
    { name: '무지개 아치',  colors: 3, dropEvery: 0, half: ['1213', '1..1', '2..2', '2..2', '3..3'] },
    { name: '방패',         colors: 3, dropEvery: 0, half: ['1211', '1111', '.122', '.122', '..12', '...1'] },
    { name: '쌍둥이 방울',  colors: 4, dropEvery: 0, half: ['1212', '1..1', '2..2', '22.2', '2323', '.222'] },
    { name: '물결',         colors: 4, dropEvery: 0, half: ['1234', '1234', '2341', '2341', '3412'] },
    { name: '작은 성',      colors: 3, dropEvery: 0, half: ['1213', '1.11', '11.1', '1111', '.1..', '.1..'] },
    { name: '산호',         colors: 4, dropEvery: 0, half: ['1231', '..1.', '1.12', '11.2', '.122', '..22'] },
    { name: '소라껍질',     colors: 4, dropEvery: 0, half: ['1213', '1..1', '1..2', '1.22', '1.22', '1.23'] },
    { name: '거미줄',       colors: 3, dropEvery: 8, half: ['1213', '1212', '1221', '.2.2', '3121', '3131'] },
    { name: '물방울',       colors: 4, dropEvery: 8, half: ['1213', '...1', '..12', '.122', '1223', '1223'] },
    { name: '무지개',       colors: 5, dropEvery: 0, half: ['1234', '2345', '3451', '4512'] },
    { name: '웃는 얼굴',    colors: 3, dropEvery: 0, half: ['1211', '..11', '.111', '1111', '1211', '1111', '1133'] },
    { name: '다이아몬드',           colors: 4, dropEvery: 0, half: ['1213', '...1', '..12', '1234', '..13', '..13'] },
    { name: '벌집',         colors: 3, dropEvery: 10, half: ['1212', '2121', '1212', '2121', '1212', '2121'] },
    { name: '요새',         colors: 4, dropEvery: 10, half: ['1213', '1.12', '1112', '2.22', '2.23', '3.33', '3...'] },
    { name: '우주',         colors: 4, dropEvery: 0, half: ['1213', '1.2.', '3.4.', '1.23', '4.12', '3.42'] },
    { name: '미로',         colors: 3, dropEvery: 0, half: ['1213', '1111', '.1.2', '1112', '.1.2', '1111'] },
    { name: '보석',         colors: 4, dropEvery: 12, half: ['1213', '1.2.', '1234', '1.2.', '1122', '..33'] }
  ];

  /* 한 스테이지/모드에서 천장이 시간으로 내려오는 간격(초). 후반일수록 짧아진다. */
  function stageDropSec(index) {
    if (index == null || index < 0) return 15;     // 아케이드
    if (index < 5) return 20;
    if (index < 12) return 18;
    return 16;
  }

  /* 남은 시간·남은 발수로 본 '천장이 곷 내려온다' 경고 강도 0~1 */
  function dropWarning(secLeft, shotsLeft) {
    var byTime = (secLeft != null && secLeft <= DROP_WARN_SECONDS)
      ? 1 - Math.max(0, secLeft) / DROP_WARN_SECONDS : 0;
    var byShots = (shotsLeft != null && shotsLeft <= DROP_WARN_SHOTS)
      ? 1 - Math.max(0, shotsLeft) / (DROP_WARN_SHOTS + 1) : 0;
    return Math.max(0, Math.min(1, Math.max(byTime, byShots)));
  }

  /* 연쇄·낙하의 이름표 — 오리지널의 "GREAT!" 감각 */
  function comboLabel(popped, dropped, combo) {
    if (dropped >= 7) return 'EXCELLENT!';
    if (dropped >= 4) return 'GREAT!';
    if (combo >= 4) return 'SUPER!';
    if (combo >= 3) return 'NICE!';
    if (popped >= 6) return 'GREAT!';
    if (popped >= 4) return 'NICE!';
    return '';
  }

  /* ------------------------------------------------------------------ 격자 */

  function colsInRow(r) {
    return r % 2 === 0 ? COLS : COLS - 1;
  }

  function createGrid() {
    var grid = [];
    for (var r = 0; r < ROWS; r++) {
      var row = [];
      for (var c = 0; c < colsInRow(r); c++) row.push(null);
      grid.push(row);
    }
    return grid;
  }

  /* 반쪽 4칸 → 실제 줄 문자열 */
  function expandHalf(half, r) {
    if (typeof half !== 'string' || half.length !== 4) throw new Error('스테이지 반쪽은 4칸이어야 합니다: ' + half);
    var a = half.charAt(0), b = half.charAt(1), c = half.charAt(2), d = half.charAt(3);
    return r % 2 === 0 ? a + b + c + d + d + c + b + a : a + b + c + d + c + b + a;
  }

  function stageRows(stage) {
    var rows = [];
    for (var r = 0; r < stage.half.length; r++) {
      var s = expandHalf(stage.half[r], r);
      if (s.length !== colsInRow(r)) throw new Error('줄 길이 오류: ' + stage.name + ' ' + r);
      rows.push(s);
    }
    return rows;
  }

  function stageGrid(stage) {
    var rows = stageRows(stage);
    var grid = createGrid();
    for (var r = 0; r < rows.length; r++) {
      for (var c = 0; c < rows[r].length; c++) {
        var ch = rows[r].charAt(c);
        if (ch !== '.') {
          var id = parseInt(ch, 10);
          if (!(id >= 1 && id <= stage.colors)) throw new Error('색 범위 오류: ' + stage.name + ' ' + id);
          grid[r][c] = id;
        }
      }
    }
    return grid;
  }

  function cellPos(r, c) {
    return { x: 1 + c * 2 + (r % 2 === 1 ? 1 : 0), y: 1 + r * ROW_H };
  }

  function neighbours(r, c) {
    // 위·아래 줄에서 왼쪽 이웃의 열: 짝수 줄은 c-1, 홀수 줄은 c (홀수 줄이 반 칸 오른쪽으로 밀려 있으므로)
    var left = r % 2 === 0 ? c - 1 : c;
    var dirs = [[r, c - 1], [r, c + 1], [r - 1, left], [r - 1, left + 1], [r + 1, left], [r + 1, left + 1]];
    var out = [];
    for (var i = 0; i < dirs.length; i++) {
      var nr = dirs[i][0], nc = dirs[i][1];
      if (nr < 0 || nr >= ROWS) continue;
      if (nc < 0 || nc >= colsInRow(nr)) continue;
      out.push([nr, nc]);
    }
    return out;
  }

  function countBubbles(grid) {
    var n = 0;
    for (var r = 0; r < ROWS; r++) for (var c = 0; c < grid[r].length; c++) if (grid[r][c] != null) n++;
    return n;
  }

  function lowestOccupiedRow(grid) {
    for (var r = ROWS - 1; r >= 0; r--) {
      for (var c = 0; c < grid[r].length; c++) if (grid[r][c] != null) return r;
    }
    return -1;
  }

  function colorsOnBoard(grid) {
    var seen = {};
    for (var r = 0; r < ROWS; r++) for (var c = 0; c < grid[r].length; c++) if (grid[r][c] != null) seen[grid[r][c]] = 1;
    return Object.keys(seen).map(Number).sort(function (a, b) { return a - b; });
  }

  /* 같은 색이 이어진 덩어리 */
  function sameColorCluster(grid, r0, c0) {
    var color = grid[r0][c0];
    if (color == null) return [];
    var seen = {}, out = [], q = [[r0, c0]];
    seen[r0 + ':' + c0] = 1;
    while (q.length) {
      var cur = q.pop();
      out.push(cur);
      var ns = neighbours(cur[0], cur[1]);
      for (var i = 0; i < ns.length; i++) {
        var nr = ns[i][0], nc = ns[i][1], k = nr + ':' + nc;
        if (seen[k]) continue;
        if (grid[nr][nc] !== color) continue;
        seen[k] = 1;
        q.push([nr, nc]);
      }
    }
    return out;
  }

  /* 천장(row 0)과 이어지지 않은 방울 — 터진 뒤 공중에 남은 섬 */
  function detachedCells(grid) {
    var seen = {}, q = [], r, c;
    for (c = 0; c < grid[0].length; c++) {
      if (grid[0][c] != null) { seen['0:' + c] = 1; q.push([0, c]); }
    }
    while (q.length) {
      var cur = q.pop();
      var ns = neighbours(cur[0], cur[1]);
      for (var i = 0; i < ns.length; i++) {
        var nr = ns[i][0], nc = ns[i][1], k = nr + ':' + nc;
        if (seen[k] || grid[nr][nc] == null) continue;
        seen[k] = 1;
        q.push([nr, nc]);
      }
    }
    var out = [];
    for (r = 0; r < ROWS; r++) {
      for (c = 0; c < grid[r].length; c++) {
        if (grid[r][c] != null && !seen[r + ':' + c]) out.push([r, c]);
      }
    }
    return out;
  }

  /* ------------------------------------------------------------------ 점수 */

  var POP_SCORE = 10;        // 터진 방울 1개
  var POP_BONUS = 8;         // 4개째부터 1개당 추가
  var DROP_SCORE = 30;       // 떨어진 방울 1개
  var DROP_BONUS = 15;       // 3개째부터 1개당 추가

  function scoreFor(popped, dropped, combo) {
    var base = 0;
    if (popped > 0) base += popped * POP_SCORE + Math.max(0, popped - 3) * POP_BONUS;
    if (dropped > 0) base += dropped * DROP_SCORE + Math.max(0, dropped - 2) * DROP_BONUS;
    var mult = 1 + Math.min(4, Math.max(0, (combo || 1) - 1)) * 0.25;
    return Math.round(base * mult);
  }

  /* ---------------------------------------------------------------- 발사 궤적 */

  /* (x0,y0) 에서 angle 방향(0 = 위, + = 오른쪽)으로 쏠 때의 이동 경로.
     벽에 튕기며 진행하고, 천장이나 방울에 닿으면 붙을 칸을 돌려준다.
     반환: { pts: [{x,y}...], bounces: [{x,y}...], cell: {r,c}|null, overflow: bool } */
  function traceShot(grid, x0, y0, angle, maxBounces) {
    var limit = maxBounces == null ? 64 : maxBounces;
    var step = 0.07;
    var dx = Math.sin(angle), dy = -Math.cos(angle);
    var x = x0, y = y0;
    var pts = [{ x: x, y: y }], bounces = [];
    var guard = 0;
    while (guard++ < 12000) {
      x += dx * step;
      y += dy * step;
      if (x < 1) {
        x = 2 - x; dx = -dx;
        pts.push({ x: x, y: y }); bounces.push({ x: x, y: y });
        if (bounces.length > limit) return { pts: pts, bounces: bounces, cell: null, overflow: true };
      } else if (x > COLS * 2 - 1) {
        x = 2 * (COLS * 2 - 1) - x; dx = -dx;
        pts.push({ x: x, y: y }); bounces.push({ x: x, y: y });
        if (bounces.length > limit) return { pts: pts, bounces: bounces, cell: null, overflow: true };
      }
      if (y <= 1) return finishTrace(grid, pts, x, y, bounces);
      if (y > 1 + (ROWS + 2) * ROW_H) break;
      if (hitsBubble(grid, x, y)) return finishTrace(grid, pts, x, y, bounces);
    }
    return { pts: pts, bounces: bounces, cell: null, overflow: true };
  }

  function finishTrace(grid, pts, x, y, bounces) {
    var cell = snapCell(grid, x, y);
    if (cell) pts = pts.concat([cellPos(cell.r, cell.c)]);
    return { pts: pts, bounces: bounces, cell: cell, overflow: false };
  }

  function hitsBubble(grid, x, y) {
    var r0 = Math.max(0, Math.floor((y - 1) / ROW_H) - 1);
    var r1 = Math.min(ROWS - 1, Math.ceil((y - 1) / ROW_H) + 1);
    for (var r = r0; r <= r1; r++) {
      var row = grid[r];
      var c0 = Math.max(0, Math.floor((x - 1) / 2) - 2);
      var c1 = Math.min(row.length - 1, Math.ceil((x - 1) / 2) + 2);
      for (var c = c0; c <= c1; c++) {
        if (row[c] == null) continue;
        var p = cellPos(r, c);
        var ddx = x - p.x, ddy = y - p.y;
        if (ddx * ddx + ddy * ddy < 3.92) return true; // (2 - 0.02)²
      }
    }
    return false;
  }

  /* 방울이 멈춘 자리에서 가장 가까운, 붙을 수 있는 빈칸 */
  function snapCell(grid, x, y) {
    var best = null, bestD = Infinity;
    for (var r = 0; r < ROWS; r++) {
      var row = grid[r];
      for (var c = 0; c < row.length; c++) {
        if (row[c] != null) continue;
        var p = cellPos(r, c);
        var d = (x - p.x) * (x - p.x) + (y - p.y) * (y - p.y);
        if (d >= bestD) continue;
        if (r !== 0) {
          var ns = neighbours(r, c), touch = false;
          for (var i = 0; i < ns.length; i++) if (grid[ns[i][0]][ns[i][1]] != null) { touch = true; break; }
          if (!touch) continue;
        }
        best = { r: r, c: c };
        bestD = d;
      }
    }
    return best;
  }

  /* ------------------------------------------------------------- 한 발 처리 */

  /* 방울을 놓고 → 3개 이상이면 터뜨리고 → 공중에 뜬 섬을 떨어뜨린다.
     반환: { placed, cluster, popped: [{r,c,color}], dropped: [{r,c,color}], score, cleared } */
  function resolveShot(grid, cell, color, combo) {
    grid[cell.r][cell.c] = color;
    var cluster = sameColorCluster(grid, cell.r, cell.c);
    var result = { placed: { r: cell.r, c: cell.c, color: color }, cluster: cluster.length, popped: [], dropped: [], score: 0 };
    if (cluster.length >= 3) {
      var i;
      for (i = 0; i < cluster.length; i++) {
        var r = cluster[i][0], c = cluster[i][1];
        result.popped.push({ r: r, c: c, color: grid[r][c] });
        grid[r][c] = null;
      }
      var floaters = detachedCells(grid);
      for (i = 0; i < floaters.length; i++) {
        var fr = floaters[i][0], fc = floaters[i][1];
        result.dropped.push({ r: fr, c: fc, color: grid[fr][fc] });
        grid[fr][fc] = null;
      }
      result.score = scoreFor(result.popped.length, result.dropped.length, combo);
    }
    result.cleared = countBubbles(grid) === 0;
    return result;
  }

  /* 놓기 전에 "여기에 쏘면 몇 개가 터질까" 미리보기 (쉬운 조준 모드) */
  function previewMatch(grid, cell, color) {
    var backup = grid[cell.r][cell.c];
    grid[cell.r][cell.c] = color;
    var cluster = sameColorCluster(grid, cell.r, cell.c);
    grid[cell.r][cell.c] = backup;
    return cluster.length >= 3 ? cluster : [];
  }

  /* ------------------------------------------------------------- 천장 내려오기 */

  function pushCeiling(grid, colorCount, rng) {
    for (var c = 0; c < grid[ROWS - 1].length; c++) if (grid[ROWS - 1][c] != null) return false;
    for (var r = ROWS - 1; r > 0; r--) {
      var dst = grid[r], src = grid[r - 1];
      for (var i = 0; i < dst.length; i++) dst[i] = i < src.length ? src[i] : null;
    }
    for (var j = 0; j < grid[0].length; j++) grid[0][j] = randomColor(colorCount, rng);
    return true;
  }

  /* ------------------------------------------------------------------ 무작위 */

  function mulberry32(seed) {
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function randomColor(colorCount, rng) {
    return 1 + Math.floor((rng ? rng() : Math.random()) * colorCount);
  }

  /* 다음에 쏠 색 — 보드에 남은 색 중에서 고른다(없는 색을 쏘게 되는 답답함 방지) */
  function pickShotColor(grid, colorCount, rng) {
    var alive = colorsOnBoard(grid);
    var pool = alive.length ? alive : null;
    var id = randomColor(colorCount, rng);
    if (pool) {
      for (var i = 0; i < 12; i++) {
        if (pool.indexOf(id) >= 0) break;
        id = randomColor(colorCount, rng);
      }
      if (pool.indexOf(id) < 0) id = pool[Math.floor((rng ? rng() : Math.random()) * pool.length)];
    }
    return id;
  }

  /* 아케이드 시작 배치 — 위에서 아래로 자라게 만들고, 천장과 끊긴 방울은 지운다 */
  function arcadeGrid(colorCount, rowCount, rng) {
    var grid = createGrid();
    var rand = rng || mulberry32(20261214);
    for (var r = 0; r < rowCount; r++) {
      for (var c = 0; c < grid[r].length; c++) {
        var support = false;
        if (r === 0) support = true;
        else {
          var ns = neighbours(r, c);
          for (var i = 0; i < ns.length; i++) if (ns[i][0] === r - 1 && grid[ns[i][0]][ns[i][1]] != null) support = true;
        }
        var chance = r === 0 ? 0.94 : support ? 0.86 : 0.05;
        if (rand() < chance) grid[r][c] = randomColor(colorCount, rand);
      }
    }
    var floaters = detachedCells(grid);
    for (var k = 0; k < floaters.length; k++) grid[floaters[k][0]][floaters[k][1]] = null;
    return grid;
  }

  /* ------------------------------------------------------------------ 대전 */

  /* 방해(상대에게 보내는 압박) — 한 발에 4개 이상을 터뜨리거나 떨어뜨린 '큰 콤보'만 상대에게 간다.
     방해방울 GARBAGE_ROW 개가 모이면 상대 보드에 한 줄이 밀려 내려온다. */
  var GARBAGE_MAX = 6;      // 한 발에 보낼 수 있는 방해 최대치
  var GARBAGE_ROW = 6;      // 방해 6개 = 한 줄

  function attackFor(popped, dropped, combo) {
    var p = popped >= 4 ? popped - 3 : 0;
    var d = dropped >= 4 ? dropped - 3 : 0;
    if (!p && !d) return 0;
    var bonus = Math.min(3, Math.max(0, (combo || 1) - 1));   // 연쇄 콤보 보너스
    return Math.min(GARBAGE_MAX, p + d + bonus);
  }

  /* 보드 → 문자열. 줄은 '/'로, 빈칸은 0. 14줄이면 최대 112자라 통신에 그대로 실어 보낼 수 있다. */
  function encodeBoard(grid) {
    if (!grid) return '';
    var rows = [];
    for (var r = 0; r < ROWS; r++) {
      var s = '';
      for (var c = 0; c < grid[r].length; c++) s += (grid[r][c] == null ? '0' : String(grid[r][c]));
      rows.push(s);
    }
    return rows.join('/');
  }

  function decodeBoard(str) {
    var grid = createGrid();
    if (!str) return grid;
    var rows = String(str).split('/');
    for (var r = 0; r < ROWS && r < rows.length; r++) {
      var row = rows[r];
      for (var c = 0; c < grid[r].length && c < row.length; c++) {
        var id = parseInt(row.charAt(c), 10);
        grid[r][c] = (id >= 1 && id <= 9) ? id : null;
      }
    }
    return grid;
  }

  /* 마감선까지 얼마나 찼는지 — 0(빈 보드) ~ 1(마감선) */
  function dangerLevel(grid) {
    var low = lowestOccupiedRow(grid);
    if (low < 0) return 0;
    return Math.max(0, Math.min(1, low / DANGER_ROW));
  }

  /* 방해 한 줄 밀어 넣기 — 천장이 내려오는 것과 같은 동작(맨 윗줄을 무작위 색으로 채움) */
  function pushGarbage(grid, colorCount, rng) {
    return pushCeiling(grid, colorCount, rng);
  }

  /* 방해를 몇 줄로 바꿀지 */
  function garbageRows(pending) {
    return Math.max(0, Math.floor((pending || 0) / GARBAGE_ROW));
  }

  /* ---------------------------------------------------------- 입력 히트박스
   * 색 교체 버튼은 NEXT 구슬 하나뿐이다. 대포 받침은 '지금 각도 그대로 한 발',
   * 보드는 조준 영역이라 어느 쪽도 현재/다음 구슬을 바꾸지 않는다.
   * 좌표는 화면 픽셀을 그대로 받는다(반지름도 픽셀).
   */

  /* NEXT 구슬 + 위의 ⇄ 배지·아래의 NEXT 글자까지 — 이 안을 직접 눌렀을 때만 색 교체 */
  function nextHit(x, y, nx, ny, nr) {
    var dx = x - nx, dy = y - ny;
    if (dx * dx + dy * dy <= (nr * 1.12) * (nr * 1.12)) return true;
    return Math.abs(dx) <= nr * 1.05 && dy >= -nr * 1.95 && dy <= nr * 2.05;
  }

  /* 대포 받침 — 색은 그대로 두고 바로 한 발(같은 각도 연사) */
  function fireZone(x, y, cx, cy, r) {
    var dx = (x - cx) / (r * 1.85), dy = (y - cy) / (r * 1.85);
    return dx * dx + dy * dy <= 1;
  }

  var API = {
    COLS: COLS, ROWS: ROWS, ROW_H: ROW_H, DANGER_ROW: DANGER_ROW,
    PALETTE: PALETTE, STAGES: STAGES,
    POP_SCORE: POP_SCORE, DROP_SCORE: DROP_SCORE,
    colsInRow: colsInRow, createGrid: createGrid, expandHalf: expandHalf,
    stageRows: stageRows, stageGrid: stageGrid, cellPos: cellPos, neighbours: neighbours,
    countBubbles: countBubbles, lowestOccupiedRow: lowestOccupiedRow, colorsOnBoard: colorsOnBoard,
    sameColorCluster: sameColorCluster, detachedCells: detachedCells,
    scoreFor: scoreFor, traceShot: traceShot, snapCell: snapCell, hitsBubble: hitsBubble,
    resolveShot: resolveShot, previewMatch: previewMatch, pushCeiling: pushCeiling,
    mulberry32: mulberry32, randomColor: randomColor, pickShotColor: pickShotColor, arcadeGrid: arcadeGrid,
    GARBAGE_MAX: GARBAGE_MAX, GARBAGE_ROW: GARBAGE_ROW,
    SHOT_TIME: SHOT_TIME, DROP_WARN_SECONDS: DROP_WARN_SECONDS,
    DROP_WARN_SHOTS: DROP_WARN_SHOTS, DANGER_WARN_ROWS: DANGER_WARN_ROWS,
    stageDropSec: stageDropSec, dropWarning: dropWarning, comboLabel: comboLabel,
    attackFor: attackFor, encodeBoard: encodeBoard, decodeBoard: decodeBoard,
    dangerLevel: dangerLevel, pushGarbage: pushGarbage, garbageRows: garbageRows,
    nextHit: nextHit, fireZone: fireZone,
    colorOf: function (id) { return PALETTE[id - 1] || PALETTE[0]; }
  };

  root.__PB_CORE__ = API;
  if (typeof module !== 'undefined' && module.exports) module.exports = API;
})(typeof globalThis !== 'undefined' ? globalThis : this);
