/* 퍼즐 버블 — 화면 · 소리 · 조작
 *
 * 규칙은 bubble-core.js, 여기서는 그리기와 입력만 다룬다.
 * iPhone 사파리에서는 AudioContext 가 없으므로 소리는 모두 <audio>/new Audio() 로 낸다.
 */
(function () {
  'use strict';

  var C = globalThis.__PB_CORE__;
  var COLS = C.COLS, ROW_H = C.ROW_H, DANGER_ROW = C.DANGER_ROW;
  var TAU = Math.PI * 2;

  /* 탄속 — 원작 퍼즐 버블처럼 한 발은 거리와 상관없이 늘 같은 속도로 날아간다.
     단위는 '방울 반지름 = 1'. 총구에서 천장까지가 약 23이라 곧바로 쏘면 0.38초,
     벽에 여러 번 튕겨 경로가 길어져도 1.1초를 넘지 않는다. */
  var SHOT_SPEED = 60;        // 단위/초
  var SHOT_MIN_TIME = 0.09;   // 아주 가까운 발이 순간이동처럼 보이지 않게 하는 하한
  var SHOT_MAX_TIME = 1.1;    // 튕김이 많은 먼 경로의 상한
  var AIM_FOLLOW = 40;        // 조준이 손가락을 따라붙는 빠르기(1/초)
  var MUZZLE_LEN = 3.9;       // 대포 중심 → 총구의 방울 중심까지(반지름 단위)

  var $ = function (id) { return document.getElementById(id); };
  var clamp = function (v, a, b) { return v < a ? a : v > b ? b : v; };
  var lerp = function (a, b, t) { return a + (b - a) * t; };
  var rand = function (a, b) { return a + Math.random() * (b - a); };

  function rgba(hex, a) {
    var n = parseInt(hex.slice(1), 16);
    return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')';
  }
  function fmt(n) { return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ','); }

  /* --------------------------------------------------------------- 저장 */
  var K = {
    bgm: 'pb_bgm', sfx: 'pb_sfx', easy: 'pb_easy', name: 'pb_vs_name', timer: 'pb_timer',
    best: 'pb_best', arcadeBest: 'pb_arcade_best', progress: 'pb_progress',
    stageBest: function (i) { return 'pb_stage_best_' + i; },
    stageStars: function (i) { return 'pb_stage_stars_' + i; }
  };
  var store = {
    get: function (k, d) { try { var v = localStorage.getItem(k); return v == null ? d : v; } catch (e) { return d; } },
    set: function (k, v) { try { localStorage.setItem(k, String(v)); } catch (e) { /* 저장 못 해도 게임은 계속 */ } },
    num: function (k, d) { var v = parseFloat(this.get(k, '')); return isFinite(v) ? v : d; },
    bool: function (k, d) { var v = this.get(k, null); return v == null ? d : v === '1'; }
  };

  /* --------------------------------------------------------------- 소리 */
  var Snd = {
    bgmEl: null, bgmOn: store.bool(K.bgm, true), sfxOn: store.bool(K.sfx, true),
    pools: {}, unlocked: false,
    init: function () {
      this.bgmEl = $('bgm');
      if (this.bgmEl) this.bgmEl.volume = 0.45;
    },
    unlock: function () {
      if (this.unlocked) return;
      this.unlocked = true;
      if (this.bgmOn) this.startBgm();
    },
    startBgm: function () {
      if (!this.bgmEl || !this.bgmOn) return;
      var p = this.bgmEl.play();
      if (p && p.catch) p.catch(function () { /* 첫 제스처 전이면 조용히 무시 */ });
    },
    stopBgm: function () { if (this.bgmEl) { try { this.bgmEl.pause(); } catch (e) {} } },
    setBgm: function (on) {
      this.bgmOn = !!on; store.set(K.bgm, on ? '1' : '0');
      if (on) { this.unlock(); this.startBgm(); } else this.stopBgm();
      syncSoundButtons();
    },
    setSfx: function (on) { this.sfxOn = !!on; store.set(K.sfx, on ? '1' : '0'); syncSoundButtons(); },
    /* 위험할 때 BGM 을 살짝 빠르게 — 오리지널의 조여 오는 느낌 */
    tempo: function (rate) {
      if (!this.bgmEl) return;
      try {
        if (Math.abs((this.bgmEl.playbackRate || 1) - rate) > 0.01) this.bgmEl.playbackRate = rate;
      } catch (e) { /* 재생 속도를 못 바꿔도 게임은 계속 */ }
    },
    play: function (name, opt) {
      if (!this.sfxOn) return;
      opt = opt || {};
      var pool = this.pools[name];
      if (!pool) {
        pool = this.pools[name] = [];
        for (var i = 0; i < 4; i++) {
          var a = new Audio('sounds/' + name + '.mp3');
          a.preload = 'auto';
          pool.push(a);
        }
      }
      var el = null;
      for (var j = 0; j < pool.length; j++) {
        if (pool[j].paused || pool[j].ended) { el = pool[j]; break; }
      }
      if (!el) el = pool[0];
      try {
        el.pause();
        el.currentTime = 0;
        el.volume = clamp(opt.volume == null ? 0.55 : opt.volume, 0, 1);
        el.playbackRate = opt.rate || 1;
        var p = el.play();
        if (p && p.catch) p.catch(function () {});
      } catch (e) { /* 재생 실패는 게임을 막지 않는다 */ }
    }
  };

  /* --------------------------------------------------------------- 상태 */
  var S = {
    phase: 'menu',              // menu | count | playing | paused | clear | over | result
    mode: 'solo',               // solo | vs
    stageIndex: 0,
    stage: null,
    grid: null,
    colorCount: 3,
    dropEvery: 0,
    score: 0,
    shots: 0,
    combo: 0,
    current: 1,
    next: 2,
    easy: store.bool(K.easy, false),
    progress: clamp(store.num(K.progress, 1), 1, C.STAGES.length),
    best: store.num(K.best, 0),
    arcadeBest: store.num(K.arcadeBest, 0),
    aim: 0,
    aimTarget: 0,
    dragging: false,
    tapFire: null,              // 대포 받침을 톡 누른 채(각도 유지 연사)
    nextPress: null,            // NEXT 구슬을 누른 채(손을 떼면 교체)
    nextPulse: 0,               // NEXT 교체 버튼이 눌린 표시
    shot: null,
    poppers: [], fallers: [], sparks: [], popups: [], banners: [], trail: [], impacts: [], attackFx: [],
    placeFx: null,
    recoil: 0,
    pushT: 0,
    shake: 0,
    t: 0,
    overlay: 'ov-menu',
    lockFire: false,
    arcadeLevel: 1,
    bg: [],
    /* 오리지널 시간 압박 */
    timeLimit: store.bool(K.timer, true),   // 10초 안에 쏘기
    shotClock: C.SHOT_TIME,                 // 남은 겨눔 시간(초)
    sinceDrop: 0,                           // 마지막 천장 내려오기 이후 시간(초)
    dropSec: 20,                            // 이번 판의 시간 간격
    dropWarn: 0,                            // 0~1 천장 경고 강도
    ceilingKick: 0,                         // 내려올 때 철판이 울리는 정도
    warnBeep: 0,
    dangerFlash: 0
  };

  /* --------------------------------------------------------------- 화면 */
  var cv = $('board');
  var ctx = cv.getContext('2d');
  var L = { w: 0, h: 0, r: 20, left: 0, top: 0, cannonX: 0, cannonY: 0, dangerY: 0, nextX: 0, nextY: 0, nextR: 0, gutter: 0 };

  function layout() {
    var wrap = $('stage-wrap');
    var rect = wrap.getBoundingClientRect();
    var w = Math.max(200, rect.width), h = Math.max(240, rect.height);
    var dpr = Math.min(3, window.devicePixelRatio || 1);
    cv.width = Math.round(w * dpr);
    cv.height = Math.round(h * dpr);
    cv.style.width = w + 'px';
    cv.style.height = h + 'px';
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    var padX = 8, padTop = 10, padBottom = 4;
    var totalUnits = 1 + (DANGER_ROW + 1) * ROW_H + 6.5;      // 천장 여유 + 줄 + 대포 자리
    // 대전 중에는 왼쪽 위 상대 정보 패널 자리를 비워 두고 보드를 그 오른쪽에 놓는다
    var gutter = (S.mode === 'vs' && VS.on) ? Math.round(clamp(w * 0.225, 64, 100)) + 6 : 0;
    var availW = w - padX * 2 - gutter;
    var r = Math.min(availW / (COLS * 2), (h - padTop - padBottom) / totalUnits);
    r = Math.max(10, r);
    L.r = r;
    L.w = w; L.h = h;
    L.gutter = gutter;
    L.left = padX + gutter + (availW - COLS * 2 * r) / 2;
    L.top = padTop + Math.max(0, (h - padTop - padBottom - totalUnits * r) * 0.35);
    L.dangerY = L.top + (1 + (DANGER_ROW + 0.5) * ROW_H) * r;
    L.cannonX = L.left + COLS * r;
    L.cannonY = L.top + (1 + (DANGER_ROW + 1) * ROW_H + 4.25) * r;
    L.nextX = L.cannonX + r * 4.35;
    L.nextY = L.cannonY - r * 0.15;
    L.nextR = r * 0.88;
    spriteCache = {};
    makeBg();
    if (S.mode === 'vs' && VS.on) sizeFoeCanvas();
  }

  function makeBg() {
    S.bg = [];
    for (var i = 0; i < 16; i++) {
      S.bg.push({
        x: Math.random() * L.w, y: Math.random() * L.h,
        r: rand(L.r * 0.18, L.r * 0.55),
        s: rand(6, 22), a: rand(0.04, 0.12), ph: Math.random() * TAU
      });
    }
  }

  function toScreen(p) { return { x: L.left + p.x * L.r, y: L.top + p.y * L.r }; }
  function toUnit(px, py) { return { x: (px - L.left) / L.r, y: (py - L.top) / L.r }; }
  function cellScreen(r, c) { return toScreen(C.cellPos(r, c)); }
  /* 총구(장전된 방울의 중심) — 대포가 기울면 그 끝도 같이 움직인다.
     방울은 늘 이 점에서 출발하므로 그려진 총구와 발사 지점이 어긋나지 않는다. */
  function muzzleUnit(ang) {
    var a = ang == null ? S.aim : ang;
    return {
      x: COLS + Math.sin(a) * MUZZLE_LEN,
      y: (L.cannonY - L.top) / L.r - Math.cos(a) * MUZZLE_LEN
    };
  }

  /* ------------------------------------------------------- 방울 스프라이트 */
  var spriteCache = {};

  function spriteFor(id, rad) {
    var key = id + '|' + rad.toFixed(1) + '|' + (window.devicePixelRatio || 1);
    var s = spriteCache[key];
    if (s) return s;
    var col = C.colorOf(id);
    var pad = 1.3;
    var size = Math.ceil(rad * 2 * pad);
    var ss = Math.min(3, (window.devicePixelRatio || 1)) * 1.4;
    var c2 = document.createElement('canvas');
    c2.width = Math.round(size * ss);
    c2.height = Math.round(size * ss);
    var g = c2.getContext('2d');
    g.scale(ss, ss);
    paintBubble(g, size / 2, size / 2, rad, col);
    s = spriteCache[key] = { cv: c2, size: size, rad: rad, col: col };
    return s;
  }

  function drawSprite(sprite, x, y, scale, alpha, rot) {
    var sz = sprite.size * (scale == null ? 1 : scale);
    ctx.save();
    if (alpha != null) ctx.globalAlpha = alpha;
    if (rot) { ctx.translate(x, y); ctx.rotate(rot); x = 0; y = 0; }
    ctx.drawImage(sprite.cv, x - sz / 2, y - sz / 2, sz, sz);
    ctx.restore();
  }

  /* 방울이 칸에 '딱' 꽂히는 순간 — 날아온 방향으로 살짝 눌렸다가 튕겨 돌아온다 */
  function drawSquashBubble(id, x, y, fx) {
    var k = clamp(fx.age / fx.dur, 0, 1);
    var e = Math.exp(-5.2 * k) * Math.cos(k * Math.PI * 2.6);   // 1 → 0 으로 잦아드는 진동
    var sq = 0.2 * e;
    var sp = spriteFor(id, L.r);
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(fx.ang || 0);
    ctx.scale(1 + sq, 1 - sq);
    ctx.drawImage(sp.cv, -sp.size / 2, -sp.size / 2, sp.size, sp.size);
    ctx.restore();
  }

  /* 3D 광택 방울 한 개를 그린다 — 유리구슬처럼 보이도록 5겹으로 쌓는다 */
  function paintBubble(g, x, y, R, col) {
    // 0) 아래로 떨어지는 그림자
    var sh = g.createRadialGradient(x, y + R * 0.42, R * 0.1, x, y + R * 0.42, R * 1.05);
    sh.addColorStop(0, 'rgba(0,10,22,0.42)');
    sh.addColorStop(0.7, 'rgba(0,10,22,0.14)');
    sh.addColorStop(1, 'rgba(0,10,22,0)');
    g.fillStyle = sh;
    g.beginPath(); g.arc(x, y + R * 0.18, R * 1.02, 0, TAU); g.fill();

    g.save();
    g.beginPath(); g.arc(x, y, R, 0, TAU); g.clip();

    // 1) 몸통: 좌상단에서 빛을 받아 오른쪽 아래로 어두워진다
    var body = g.createRadialGradient(x - R * 0.34, y - R * 0.4, R * 0.04, x, y, R * 1.08);
    body.addColorStop(0, col.light);
    body.addColorStop(0.2, col.mid);
    body.addColorStop(0.6, col.mid);
    body.addColorStop(0.85, col.dark);
    body.addColorStop(1, col.deep);
    g.fillStyle = body;
    g.fillRect(x - R, y - R, R * 2, R * 2);

    // 2) 아래쪽 반사광 — 바닥에서 되돌아온 빛이 테두리를 밝힌다
    var rim = g.createRadialGradient(x + R * 0.18, y + R * 0.66, R * 0.02, x + R * 0.05, y + R * 0.48, R * 1.15);
    rim.addColorStop(0, rgba(col.light, 0.55));
    rim.addColorStop(0.32, rgba(col.glow, 0.24));
    rim.addColorStop(1, rgba(col.glow, 0));
    g.fillStyle = rim;
    g.fillRect(x - R, y - R, R * 2, R * 2);

    // 3) 색 구분용 무늬 (색을 잘 구분 못 해도 같은 색끼리 알아보게)
    drawGlyph(g, col.glyph, x, y + R * 0.03, R * 0.45);

    // 4) 아래쪽 안쪽 그늘
    var shade = g.createLinearGradient(x, y + R * 0.05, x, y + R);
    shade.addColorStop(0, rgba(col.deep, 0));
    shade.addColorStop(1, rgba(col.deep, 0.5));
    g.fillStyle = shade;
    g.fillRect(x - R, y - R, R * 2, R * 2);

    // 5) 유리 광택 — 좌상단 큰 하이라이트 + 작은 반짝임
    var sp = g.createRadialGradient(x - R * 0.34, y - R * 0.44, 0, x - R * 0.34, y - R * 0.44, R * 0.78);
    sp.addColorStop(0, 'rgba(255,255,255,0.96)');
    sp.addColorStop(0.22, 'rgba(255,255,255,0.52)');
    sp.addColorStop(0.6, 'rgba(255,255,255,0.1)');
    sp.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = sp;
    g.beginPath(); g.arc(x - R * 0.3, y - R * 0.38, R * 0.84, 0, TAU); g.fill();

    g.fillStyle = 'rgba(255,255,255,0.9)';
    g.beginPath(); g.ellipse(x - R * 0.52, y - R * 0.16, R * 0.11, R * 0.075, -0.7, 0, TAU); g.fill();
    g.globalAlpha = 0.5;
    g.beginPath(); g.ellipse(x + R * 0.42, y - R * 0.54, R * 0.07, R * 0.05, 0.5, 0, TAU); g.fill();
    g.globalAlpha = 1;

    g.restore();

    // 6) 테두리 — 위는 밝고 아래는 어두운 가는 선
    g.lineWidth = Math.max(1, R * 0.05);
    var edge = g.createLinearGradient(x - R * 0.7, y - R, x + R * 0.7, y + R);
    edge.addColorStop(0, rgba(col.light, 0.7));
    edge.addColorStop(0.5, rgba(col.mid, 0.22));
    edge.addColorStop(1, rgba(col.dark, 0.55));
    g.strokeStyle = edge;
    g.beginPath(); g.arc(x, y, R - g.lineWidth * 0.5, 0, TAU); g.stroke();

    // 7) 바닥에 닿는 부분의 짙은 호
    g.strokeStyle = rgba(col.deep, 0.4);
    g.lineWidth = Math.max(1, R * 0.13);
    g.beginPath(); g.arc(x, y, R * 0.84, Math.PI * 0.18, Math.PI * 0.82); g.stroke();
  }

  function glyphPath(g, kind, s) {
    var i, a;
    if (kind === 'heart') {
      g.beginPath();
      g.moveTo(0, s * 0.78);
      g.bezierCurveTo(-s * 1.32, -s * 0.12, -s * 0.62, -s * 1.05, 0, -s * 0.34);
      g.bezierCurveTo(s * 0.62, -s * 1.05, s * 1.32, -s * 0.12, 0, s * 0.78);
      g.closePath();
    } else if (kind === 'star') {
      g.beginPath();
      for (i = 0; i < 10; i++) {
        a = -Math.PI / 2 + i * Math.PI / 5;
        var rr = i % 2 === 0 ? s * 0.98 : s * 0.42;
        if (i === 0) g.moveTo(Math.cos(a) * rr, Math.sin(a) * rr);
        else g.lineTo(Math.cos(a) * rr, Math.sin(a) * rr);
      }
      g.closePath();
    } else if (kind === 'clover') {
      g.beginPath();
      var arms = [-Math.PI / 2, Math.PI / 6, Math.PI * 5 / 6];
      for (i = 0; i < 3; i++) {
        var ax = Math.cos(arms[i]) * s * 0.44, ay = Math.sin(arms[i]) * s * 0.44;
        g.moveTo(ax + s * 0.4, ay);
        g.arc(ax, ay, s * 0.4, 0, TAU);
      }
      g.moveTo(s * 0.1, s * 0.55);
      g.quadraticCurveTo(s * 0.05, s * 0.95, s * 0.3, s * 1.0);
      g.quadraticCurveTo(s * 0.0, s * 0.85, -s * 0.02, s * 0.5);
      g.closePath();
    } else if (kind === 'drop') {
      g.beginPath();
      g.moveTo(0, -s * 1.0);
      g.bezierCurveTo(s * 0.78, -s * 0.12, s * 0.64, s * 0.82, 0, s * 0.82);
      g.bezierCurveTo(-s * 0.64, s * 0.82, -s * 0.78, -s * 0.12, 0, -s * 1.0);
      g.closePath();
    } else {
      g.beginPath();
      g.moveTo(0, -s);
      g.lineTo(s * 0.74, 0);
      g.lineTo(0, s);
      g.lineTo(-s * 0.74, 0);
      g.closePath();
    }
  }

  function drawGlyph(g, kind, x, y, s) {
    g.save();
    g.translate(x, y);
    g.save();
    g.translate(0, s * 0.08);
    glyphPath(g, kind, s);
    g.fillStyle = 'rgba(0,18,30,0.22)';
    g.fill();
    g.restore();
    glyphPath(g, kind, s);
    g.fillStyle = 'rgba(255,255,255,0.44)';
    g.fill();
    g.restore();
  }

  /* --------------------------------------------------------------- 배경 */
  var bgGrad = null, bgGradKey = '';

  function drawBackdrop() {
    var key = L.w + 'x' + L.h;
    if (!bgGrad || bgGradKey !== key) {
      bgGrad = ctx.createLinearGradient(0, 0, 0, L.h);
      bgGrad.addColorStop(0, '#0b3550');
      bgGrad.addColorStop(0.4, '#082336');
      bgGrad.addColorStop(0.75, '#06182a');
      bgGrad.addColorStop(1, '#03101c');
      bgGradKey = key;
    }
    ctx.fillStyle = bgGrad;
    ctx.fillRect(0, 0, L.w, L.h);

    // 위쪽에서 번지는 은은한 빛
    ctx.save();
    var g1 = ctx.createRadialGradient(L.w * 0.28, -L.r * 1.5, 0, L.w * 0.28, -L.r * 1.5, L.h * 0.85);
    g1.addColorStop(0, 'rgba(90,225,255,0.18)');
    g1.addColorStop(0.45, 'rgba(70,190,240,0.06)');
    g1.addColorStop(1, 'rgba(70,190,240,0)');
    ctx.fillStyle = g1;
    ctx.fillRect(0, 0, L.w, L.h);
    var g2 = ctx.createRadialGradient(L.w * 0.85, L.h * 0.1, 0, L.w * 0.85, L.h * 0.1, L.h * 0.7);
    g2.addColorStop(0, 'rgba(150,110,255,0.12)');
    g2.addColorStop(1, 'rgba(150,110,255,0)');
    ctx.fillStyle = g2;
    ctx.fillRect(0, 0, L.w, L.h);
    // 아래쪽 어둠 (대포 쪽으로 갈수록 깊게)
    var g3 = ctx.createLinearGradient(0, L.h * 0.45, 0, L.h);
    g3.addColorStop(0, 'rgba(2,10,18,0)');
    g3.addColorStop(1, 'rgba(2,10,18,0.55)');
    ctx.fillStyle = g3;
    ctx.fillRect(0, 0, L.w, L.h);
    ctx.restore();

    // 천천히 떠오르는 배경 방울
    for (var k = 0; k < S.bg.length; k++) {
      var b = S.bg[k];
      var y = L.h - ((S.t * b.s + b.ph * 40) % (L.h + 80)) - 20;
      ctx.beginPath();
      ctx.arc(b.x + Math.sin(S.t * 0.5 + b.ph) * 8, y, b.r, 0, TAU);
      ctx.strokeStyle = 'rgba(140,235,255,' + b.a + ')';
      ctx.lineWidth = 1.2;
      ctx.stroke();
      ctx.fillStyle = 'rgba(140,235,255,' + (b.a * 0.35) + ')';
      ctx.fill();
    }
  }

  /* --------------------------------------------------------------- 천장 */
  var ceilSh = { x: 0, y: 0 };

  /* 천장이 내려오기 직전·내려오는 순간의 흔들림 */
  function updateCeilShake() {
    var warn = S.dropWarn || 0;
    var kick = S.ceilingKick || 0;
    if (warn <= 0.001 && kick <= 0.001) { ceilSh.x = 0; ceilSh.y = 0; return; }
    var jitter = L.r * 0.16 * warn;
    ceilSh.x = jitter ? (Math.random() * 2 - 1) * jitter * 0.6 : 0;
    ceilSh.y = (jitter ? (Math.random() * 2 - 1) * jitter : 0) - kick * L.r * 0.5;
  }

  function drawCeiling() {
    var beamH = Math.max(9, L.r * 0.52);
    var y0 = L.top - beamH * 0.85;
    var x0 = L.left - L.r * 0.34, w = COLS * 2 * L.r + L.r * 0.68;
    var warn = S.dropWarn || 0;

    ctx.save();
    ctx.translate(ceilSh.x, ceilSh.y);
    var g = ctx.createLinearGradient(0, y0, 0, y0 + beamH);
    g.addColorStop(0, '#a8c4d4');
    g.addColorStop(0.35, '#5d7f93');
    g.addColorStop(0.62, '#33506280');
    g.addColorStop(1, '#16303f');
    ctx.fillStyle = g;
    roundRect(ctx, x0, y0, w, beamH, beamH * 0.42);
    ctx.fill();

    // 리벳
    ctx.fillStyle = 'rgba(220,240,250,0.5)';
    var step = (w - 14) / 8;
    for (var i = 0; i < 9; i++) {
      ctx.beginPath();
      ctx.arc(x0 + 7 + step * i, y0 + beamH * 0.52, Math.max(1, L.r * 0.055), 0, TAU);
      ctx.fill();
    }

    // 램프 (천장이 내려올 때 붉게 깜빡)
    var alarm = S.pushT > 0 || (warn > 0.45 && Math.sin(S.t * 16) > 0);
    var pulse = alarm ? (0.5 + 0.5 * Math.sin(S.t * 30)) : 0.35 + 0.15 * Math.sin(S.t * 1.6);
    for (var j = 1; j < 8; j += 2) {
      var lx = x0 + step * j + 7;
      var lg = ctx.createRadialGradient(lx, y0 + beamH, 0, lx, y0 + beamH, L.r * 1.3);
      var lc = alarm ? '255,110,120' : '110,240,220';
      lg.addColorStop(0, 'rgba(' + lc + ',' + (0.55 * pulse + 0.25) + ')');
      lg.addColorStop(1, 'rgba(' + lc + ',0)');
      ctx.fillStyle = lg;
      ctx.beginPath(); ctx.arc(lx, y0 + beamH, L.r * 1.3, 0, TAU); ctx.fill();
      ctx.fillStyle = 'rgba(' + lc + ',' + (0.6 + 0.3 * pulse) + ')';
      ctx.beginPath(); ctx.arc(lx, y0 + beamH * 0.98, Math.max(1.2, L.r * 0.08), 0, TAU); ctx.fill();
    }

    // 경고: 천장이 붉게 달아오른다
    if (warn > 0.02) {
      ctx.globalAlpha = (0.18 + 0.22 * warn) * (0.6 + 0.4 * Math.sin(S.t * 14));
      ctx.fillStyle = '#ff5b6e';
      roundRect(ctx, x0, y0, w, beamH, beamH * 0.42);
      ctx.fill();
      ctx.globalAlpha = 1;
    }

    // 천장 그늘
    var sh = ctx.createLinearGradient(0, L.top, 0, L.top + L.r * 1.2);
    sh.addColorStop(0, 'rgba(2,12,20,0.55)');
    sh.addColorStop(1, 'rgba(2,12,20,0)');
    ctx.fillStyle = sh;
    ctx.fillRect(x0, L.top, w, L.r * 1.2);
    ctx.restore();
  }

  function roundRect(g, x, y, w, h, r) {
    r = Math.min(r, h / 2, w / 2);
    g.beginPath();
    g.moveTo(x + r, y);
    g.arcTo(x + w, y, x + w, y + h, r);
    g.arcTo(x + w, y + h, x, y + h, r);
    g.arcTo(x, y + h, x, y, r);
    g.arcTo(x, y, x + w, y, r);
    g.closePath();
  }

  /* --------------------------------------------------------------- 격자 */
  function drawGrid() {
    if (!S.grid) return;
    var shift = S.pushT > 0 ? -ROW_H * L.r * (S.pushT / 0.3) : 0;
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, L.top + L.r * 0.05, L.w, L.h);
    ctx.clip();
    ctx.translate(ceilSh.x, ceilSh.y + shift);

    for (var r = 0; r < C.ROWS; r++) {
      for (var c = 0; c < S.grid[r].length; c++) {
        var id = S.grid[r][c];
        if (id == null) continue;
        var p = cellScreen(r, c);
        if (S.placeFx && S.placeFx.r === r && S.placeFx.c === c) drawSquashBubble(id, p.x, p.y, S.placeFx);
        else drawSprite(spriteFor(id, L.r), p.x, p.y);
      }
    }
    ctx.restore();
  }

  function drawDangerLine() {
    if (!S.grid) return;
    var low = C.lowestOccupiedRow(S.grid);
    var danger = low >= DANGER_ROW - 2;
    var a = danger ? 0.4 + 0.3 * Math.sin(S.t * 6) : 0.16;
    var y = L.dangerY;
    ctx.save();
    ctx.setLineDash([L.r * 0.42, L.r * 0.42]);
    ctx.lineWidth = Math.max(1.2, L.r * 0.07);
    ctx.strokeStyle = danger ? 'rgba(255,110,130,' + a + ')' : 'rgba(150,220,255,' + a + ')';
    ctx.beginPath();
    ctx.moveTo(L.left - L.r * 0.2, y);
    ctx.lineTo(L.left + COLS * 2 * L.r + L.r * 0.2, y);
    ctx.stroke();
    ctx.setLineDash([]);
    if (danger) {
      ctx.fillStyle = 'rgba(255,110,130,' + (a + 0.2) + ')';
      ctx.font = '600 ' + Math.max(9, L.r * 0.5) + 'px Pretendard, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('위험', L.left + COLS * L.r, y - L.r * 0.25);
    }
    ctx.restore();
  }

  /* --------------------------------------------------------------- 조준선 */
  function drawAim() {
    if (!S.grid || S.phase !== 'playing') return;
    // 방울이 날아가는 동안에도 다음 발을 미리 겨눌 수 있다 — 그때는 흐리게
    var dim = S.shot ? 0.4 : 1;
    var m = muzzleUnit();
    var maxB = S.easy ? 6 : 3;
    var tr = C.traceShot(S.grid, m.x, m.y, S.aim, maxB);
    var pts = tr.pts.map(toScreen);

    // 점선 궤적 — 발사 지점에서 멀어질수록 작고 흐려진다
    var spacing = Math.max(8, L.r * 0.6);
    var travelled = (S.t * 62) % spacing;
    var dots = [];
    var acc = 0;
    for (var i = 1; i < pts.length; i++) {
      var a = pts[i - 1], b = pts[i];
      var seg = Math.hypot(b.x - a.x, b.y - a.y);
      var d = travelled;
      while (d < seg) {
        var t = d / seg;
        dots.push({ x: lerp(a.x, b.x, t), y: lerp(a.y, b.y, t), d: acc + d });
        d += spacing;
      }
      acc += seg;
    }
    var col = C.colorOf(S.current);
    for (var j = 0; j < dots.length; j++) {
      var fade = clamp(1 - dots[j].d / (L.r * 16), 0.18, 1);
      var rad = Math.max(1.4, L.r * 0.13 * (0.55 + fade * 0.6));
      ctx.beginPath();
      ctx.arc(dots[j].x, dots[j].y, rad, 0, TAU);
      ctx.fillStyle = rgba(col.mid, (0.25 + fade * 0.5) * dim);
      ctx.fill();
    }

    if (!tr.cell) {
      // 튕김이 너무 많아 착탄 지점을 못 그리는 드문 경우
      var last = pts[pts.length - 1];
      ctx.fillStyle = 'rgba(255,160,170,' + (0.8 * dim) + ')';
      ctx.font = '600 ' + Math.max(10, L.r * 0.6) + 'px Pretendard, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('?', last.x, last.y);
      return;
    }

    var target = cellScreen(tr.cell.r, tr.cell.c);
    var pulse = 0.5 + 0.5 * Math.sin(S.t * 5);

    // 착탄 지점 표시
    ctx.save();
    ctx.setLineDash([L.r * 0.3, L.r * 0.22]);
    ctx.lineWidth = Math.max(1.2, L.r * 0.09);
    ctx.strokeStyle = rgba(col.light, (0.55 + pulse * 0.3) * dim);
    ctx.beginPath();
    ctx.arc(target.x, target.y, L.r * (0.92 + pulse * 0.08), 0, TAU);
    ctx.stroke();
    ctx.restore();

    // 쉬운 조준: 여기에 놓이는 방울 모습 + 터질 방울들 표시
    // 여기에 놓일 방울의 유령 — 반투명 유리처럼 보이게
    ctx.save();
    ctx.globalAlpha = (S.easy ? 0.62 : 0.42) * dim;
    drawSprite(spriteFor(S.current, L.r), target.x, target.y, 0.96);
    ctx.restore();

    if (S.easy) {
      var match = C.previewMatch(S.grid, tr.cell, S.current);
      if (match.length) {
        ctx.save();
        ctx.lineWidth = Math.max(1.5, L.r * 0.11);
        ctx.strokeStyle = 'rgba(255,255,255,' + ((0.35 + pulse * 0.35) * dim) + ')';
        for (var k = 0; k < match.length; k++) {
          var mp = cellScreen(match[k][0], match[k][1]);
          ctx.beginPath();
          ctx.arc(mp.x, mp.y, L.r * (0.9 + pulse * 0.1), 0, TAU);
          ctx.stroke();
        }
        ctx.restore();
      }
    }
  }

  /* --------------------------------------------------------------- 대포 */
  function drawLauncher() {
    var cx = L.cannonX, cy = L.cannonY, r = L.r;
    var baseR = r * 1.7;

    // NEXT 는 포신 뒤에 둔다 — 크게 기울였을 때 총구의 방울이 그 앞을 지나간다
    drawNext();

    // 받침 그림자
    ctx.save();
    var sh = ctx.createRadialGradient(cx, cy + baseR * 0.62, r * 0.2, cx, cy + baseR * 0.62, r * 2.3);
    sh.addColorStop(0, 'rgba(0,8,16,0.6)');
    sh.addColorStop(1, 'rgba(0,8,16,0)');
    ctx.fillStyle = sh;
    ctx.beginPath(); ctx.ellipse(cx, cy + baseR * 0.7, r * 2.2, r * 0.8, 0, 0, TAU); ctx.fill();
    ctx.restore();

    // 받침 돔
    var base = ctx.createRadialGradient(cx - r * 0.55, cy - r * 0.65, r * 0.15, cx, cy, baseR * 1.1);
    base.addColorStop(0, '#5c8296');
    base.addColorStop(0.45, '#2b4c5e');
    base.addColorStop(1, '#0a1c27');
    ctx.fillStyle = base;
    ctx.beginPath(); ctx.arc(cx, cy, baseR, 0, TAU); ctx.fill();

    // 테두리 링
    ctx.lineWidth = Math.max(1.5, r * 0.11);
    var ringG = ctx.createLinearGradient(cx - r, cy - r, cx + r, cy + r);
    ringG.addColorStop(0, 'rgba(190,240,255,0.7)');
    ringG.addColorStop(0.5, 'rgba(90,140,170,0.25)');
    ringG.addColorStop(1, 'rgba(16,44,62,0.6)');
    ctx.strokeStyle = ringG;
    ctx.beginPath(); ctx.arc(cx, cy, baseR * 0.96, 0, TAU); ctx.stroke();

    // 볼트
    for (var i = 0; i < 8; i++) {
      var a2 = i * TAU / 8 + 0.2;
      ctx.fillStyle = 'rgba(200,232,245,0.5)';
      ctx.beginPath();
      ctx.arc(cx + Math.cos(a2) * baseR * 0.83, cy + Math.sin(a2) * baseR * 0.83, Math.max(1, r * 0.055), 0, TAU);
      ctx.fill();
    }

    // 눈 — 조준 방향을 바라본다
    var lookX = Math.sin(S.aim) * r * 0.16, lookY = -Math.cos(S.aim) * r * 0.12;
    var blink = (Math.sin(S.t * 0.9) > 0.985) ? 0.14 : 1;
    var eyeY = cy + r * 0.36;
    [-1, 1].forEach(function (side) {
      var ex = cx + side * r * 0.74;
      ctx.fillStyle = '#f7fdff';
      ctx.beginPath();
      ctx.ellipse(ex, eyeY, r * 0.3, r * 0.3 * blink, 0, 0, TAU);
      ctx.fill();
      if (blink > 0.5) {
        ctx.fillStyle = '#101f28';
        ctx.beginPath();
        ctx.arc(ex + lookX, eyeY + lookY, r * 0.145, 0, TAU);
        ctx.fill();
        ctx.fillStyle = 'rgba(255,255,255,0.95)';
        ctx.beginPath();
        ctx.arc(ex + lookX - r * 0.045, eyeY + lookY - r * 0.05, r * 0.045, 0, TAU);
        ctx.fill();
      }
    });
    // 입
    ctx.strokeStyle = 'rgba(190,235,255,0.6)';
    ctx.lineWidth = Math.max(1, r * 0.075);
    ctx.beginPath();
    ctx.arc(cx, eyeY + r * 0.24, r * 0.24, Math.PI * 0.1, Math.PI * 0.9);
    ctx.stroke();

    // 포신과 받침이 만나는 고리
    ctx.fillStyle = '#3d5f73';
    ctx.beginPath(); ctx.ellipse(cx, cy - r * 0.12, r * 0.86, r * 0.3, 0, 0, TAU); ctx.fill();
    ctx.strokeStyle = 'rgba(180,225,245,0.35)';
    ctx.lineWidth = Math.max(1, r * 0.06);
    ctx.stroke();

    // 포신 (받침 위에 얹는다)
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(S.aim);
    ctx.translate(0, (S.recoil || 0) * r * 0.45);   // 발사 반동 — 총신이 살짝 젖혀진다
    var w0 = r * 1.5, w1 = r * 1.12, bh = r * 3.6;

    // 스프링
    ctx.strokeStyle = 'rgba(215,238,250,0.7)';
    ctx.lineWidth = Math.max(1, r * 0.085);
    for (var s2 = 0; s2 < 3; s2++) {
      ctx.beginPath();
      ctx.ellipse(0, -r * (0.5 + s2 * 0.17), r * (0.62 - s2 * 0.03), r * 0.07, 0, 0, TAU);
      ctx.stroke();
    }

    // 몸통 (아래는 넓고 총구 쪽은 좁은 사다리꼴)
    var brass = ctx.createLinearGradient(-w0 / 2, 0, w0 / 2, 0);
    brass.addColorStop(0, '#4e2e0b');
    brass.addColorStop(0.16, '#a9741f');
    brass.addColorStop(0.34, '#ffe9b2');
    brass.addColorStop(0.55, '#e6b25a');
    brass.addColorStop(0.8, '#96601a');
    brass.addColorStop(1, '#432706');
    ctx.fillStyle = brass;
    ctx.beginPath();
    ctx.moveTo(-w0 / 2, r * 0.5);
    ctx.lineTo(-w1 / 2, -bh);
    ctx.lineTo(w1 / 2, -bh);
    ctx.lineTo(w0 / 2, r * 0.5);
    ctx.closePath();
    ctx.fill();
    ctx.lineWidth = Math.max(1, r * 0.06);
    ctx.strokeStyle = 'rgba(36,18,0,0.65)';
    ctx.stroke();

    // 가는 광택선
    ctx.strokeStyle = 'rgba(255,247,214,0.55)';
    ctx.lineWidth = Math.max(1, r * 0.06);
    ctx.beginPath();
    ctx.moveTo(-w0 * 0.26, -r * 0.2);
    ctx.lineTo(-w1 * 0.26, -bh + r * 0.25);
    ctx.stroke();

    // 장식 밴드 두 개
    [1.25, 2.5].forEach(function (k) {
      var yy = -r * k;
      var ww = lerp(w0, w1, k / 3.6) * 1.16;
      var band = ctx.createLinearGradient(-ww / 2, 0, ww / 2, 0);
      band.addColorStop(0, '#3f2606');
      band.addColorStop(0.3, '#e8bb66');
      band.addColorStop(0.55, '#fff3cd');
      band.addColorStop(1, '#5a3608');
      ctx.fillStyle = band;
      roundRect(ctx, -ww / 2, yy - r * 0.1, ww, r * 0.24, r * 0.1);
      ctx.fill();
      ctx.strokeStyle = 'rgba(36,18,0,0.45)';
      ctx.lineWidth = Math.max(0.8, r * 0.03);
      ctx.stroke();
    });

    // 총구 나팔
    var flare = ctx.createLinearGradient(-w1, -bh, w1, -bh);
    flare.addColorStop(0, '#5a3608');
    flare.addColorStop(0.28, '#ffeec0');
    flare.addColorStop(0.6, '#d9a44a');
    flare.addColorStop(1, '#3f2606');
    ctx.fillStyle = flare;
    roundRect(ctx, -w1 * 0.82, -bh - r * 0.34, w1 * 1.64, r * 0.7, r * 0.3);
    ctx.fill();
    ctx.strokeStyle = 'rgba(36,18,0,0.6)';
    ctx.lineWidth = Math.max(1, r * 0.05);
    ctx.stroke();

    // 총구 구멍
    ctx.fillStyle = '#0b151c';
    ctx.beginPath();
    ctx.ellipse(0, -bh - r * 0.3, w1 * 0.52, r * 0.2, 0, 0, TAU);
    ctx.fill();

    // 장전된 방울 (총구 끝에 살짝 물려 있다)
    var col = C.colorOf(S.current);
    var by = -bh - r * 0.3;
    ctx.save();
    var halo = ctx.createRadialGradient(0, by, r * 0.2, 0, by, r * 1.6);
    halo.addColorStop(0, rgba(col.glow, 0.5));
    halo.addColorStop(1, rgba(col.glow, 0));
    ctx.fillStyle = halo;
    ctx.beginPath(); ctx.arc(0, by, r * 1.6, 0, TAU); ctx.fill();
    ctx.restore();
    var sp = spriteFor(S.current, r);
    ctx.drawImage(sp.cv, -sp.size / 2, by - sp.size / 2, sp.size, sp.size);
    ctx.restore();
  }

  function drawNext() {
    var x = L.nextX, y = L.nextY, r = L.nextR;
    var pulse = S.nextPulse > 0 ? 1 + 0.16 * Math.sin(S.nextPulse * Math.PI) : 1;
    ctx.save();
    if (pulse !== 1) { ctx.translate(x, y); ctx.scale(pulse, pulse); ctx.translate(-x, -y); }
    // 유리 돔
    ctx.save();
    var g = ctx.createRadialGradient(x - r * 0.3, y - r * 0.4, r * 0.1, x, y, r * 1.2);
    g.addColorStop(0, 'rgba(150,225,255,0.22)');
    g.addColorStop(0.7, 'rgba(40,95,130,0.28)');
    g.addColorStop(1, 'rgba(10,32,48,0.5)');
    ctx.fillStyle = g;
    ctx.beginPath(); ctx.arc(x, y, r, 0, TAU); ctx.fill();
    ctx.strokeStyle = 'rgba(160,235,255,0.35)';
    ctx.lineWidth = Math.max(1, r * 0.09);
    ctx.beginPath(); ctx.arc(x, y, r, 0, TAU); ctx.stroke();

    var sp = spriteFor(S.next, r * 0.72);
    ctx.globalAlpha = 0.95;
    ctx.drawImage(sp.cv, x - sp.size / 2, y - sp.size / 2, sp.size, sp.size);
    ctx.globalAlpha = 1;

    // 교체 화살표
    ctx.fillStyle = 'rgba(150,235,255,0.6)';
    ctx.font = '400 ' + Math.max(9, r * 0.55) + 'px Jua, Pretendard, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('NEXT', x, y + r * 1.45);
    ctx.font = '400 ' + Math.max(10, r * 0.7) + 'px Jua, Pretendard, sans-serif';
    ctx.fillStyle = 'rgba(150,235,255,0.85)';
    ctx.fillText('⇄', x + r * 0.02, y - r * 1.18);
    ctx.restore();
    ctx.restore();
  }

  /* --------------------------------------------------------------- 비행 */
  function drawShot() {
    var sh = S.shot;
    if (!sh) return;
    // 잔상
    for (var i = 0; i < S.trail.length; i++) {
      var tp = S.trail[i];
      var a = (1 - i / S.trail.length) * 0.3;
      ctx.beginPath();
      ctx.arc(tp.x, tp.y, L.r * (0.85 - i / S.trail.length * 0.5), 0, TAU);
      ctx.fillStyle = rgba(C.colorOf(sh.color).glow, a);
      ctx.fill();
    }
    var p = sh.pos || { x: L.cannonX, y: L.cannonY };
    drawSprite(spriteFor(sh.color, L.r), p.x, p.y);
  }

  /* --------------------------------------------------------------- 효과 */
  function spawnPop(b) {
    var p = cellScreen(b.r, b.c);
    S.poppers.push({ x: p.x, y: p.y, col: C.colorOf(b.color), age: 0, dur: 0.3, seed: Math.random() });
    for (var i = 0; i < 6; i++) {
      var a = Math.random() * TAU, sp = rand(60, 210);
      S.sparks.push({
        x: p.x, y: p.y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp - 40,
        life: rand(0.28, 0.6), age: 0, col: C.colorOf(b.color), size: rand(L.r * 0.06, L.r * 0.16)
      });
    }
  }

  function spawnImpact(x, y, ang) {
    S.impacts.push({ x: x, y: y, ang: ang || 0, age: 0, dur: 0.2 });
  }

  /* 발사 순간 총구에서 튀는 잔불 — 손맛이 살짝 느껴지게 */
  function spawnMuzzleFx(m) {
    var p = toScreen(m);
    var base = -Math.PI / 2 + S.aim;    // 화면 좌표에서 위(-90°) 기준으로 조준 방향
    for (var i = 0; i < 4; i++) {
      var a = base + rand(-0.5, 0.5), sp = rand(90, 210);
      S.sparks.push({
        x: p.x, y: p.y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp - 30,
        life: rand(0.12, 0.26), age: 0, col: C.colorOf(S.current), size: rand(L.r * 0.05, L.r * 0.12)
      });
    }
  }

  function spawnFall(b) {
    var p = cellScreen(b.r, b.c);
    S.fallers.push({
      x: p.x + rand(-4, 4), y: p.y, vx: rand(-70, 70), vy: rand(-190, -90),
      rot: 0, vr: rand(-6, 6), col: b.color, age: 0
    });
  }

  function addPopup(x, y, text, color) {
    S.popups.push({ x: x, y: y, text: text, color: color || '#ffe9a8', age: 0, dur: 0.95 });
  }

  function banner(text, sub, color) {
    S.banners.push({ text: text, sub: sub, color: color || '#58f0d0', age: 0, dur: 1.25 });
    if (S.banners.length > 2) S.banners.shift();
  }

  function updateFx(dt) {
    var i;
    for (i = S.poppers.length - 1; i >= 0; i--) {
      S.poppers[i].age += dt;
      if (S.poppers[i].age >= S.poppers[i].dur) S.poppers.splice(i, 1);
    }
    for (i = S.fallers.length - 1; i >= 0; i--) {
      var f = S.fallers[i];
      f.age += dt;
      f.vy += 1500 * dt;
      f.x += f.vx * dt;
      f.y += f.vy * dt;
      f.rot += f.vr * dt;
      if (f.y > L.h + L.r * 2) S.fallers.splice(i, 1);
    }
    for (i = S.sparks.length - 1; i >= 0; i--) {
      var s = S.sparks[i];
      s.age += dt;
      s.vy += 900 * dt;
      s.x += s.vx * dt; s.y += s.vy * dt;
      if (s.age >= s.life) S.sparks.splice(i, 1);
    }
    for (i = S.popups.length - 1; i >= 0; i--) {
      S.popups[i].age += dt;
      if (S.popups[i].age >= S.popups[i].dur) S.popups.splice(i, 1);
    }
    for (i = S.banners.length - 1; i >= 0; i--) {
      S.banners[i].age += dt;
      if (S.banners[i].age >= S.banners[i].dur) S.banners.splice(i, 1);
    }
    if (S.placeFx) {
      S.placeFx.age += dt;
      if (S.placeFx.age >= S.placeFx.dur) S.placeFx = null;
    }
    for (i = S.impacts.length - 1; i >= 0; i--) {
      S.impacts[i].age += dt;
      if (S.impacts[i].age >= S.impacts[i].dur) S.impacts.splice(i, 1);
    }
    for (i = S.attackFx.length - 1; i >= 0; i--) {
      var af = S.attackFx[i];
      af.t += dt;
      if (af.t > af.dur) S.attackFx.splice(i, 1);
    }
    if (S.trail.length) {
      for (i = 0; i < S.trail.length; i++) S.trail[i].age += dt;
      while (S.trail.length && S.trail[0].age > 0.28) S.trail.shift();
    }
  }

  function drawFx() {
    var i;
    // 상대 미니 보드로 날아가는 방해 방울 (대전)
    for (i = 0; i < S.attackFx.length; i++) {
      var af = S.attackFx[i];
      if (af.t < 0) continue;
      var ak = clamp(af.t / af.dur, 0, 1);
      var ax = (1 - ak) * (1 - ak) * af.x + 2 * (1 - ak) * ak * af.cx + ak * ak * af.tx;
      var ay = (1 - ak) * (1 - ak) * af.y + 2 * (1 - ak) * ak * af.cy + ak * ak * af.ty;
      drawSprite(spriteFor(af.colorId, af.size), ax, ay, 1 - ak * 0.35, 0.95 - ak * 0.35);
    }
    // 꽂히는 순간의 짧은 충격 링 — 날아온 축으로 살짝 눌린 타원
    for (i = 0; i < S.impacts.length; i++) {
      var im = S.impacts[i];
      var ik = clamp(im.age / im.dur, 0, 1);
      ctx.save();
      ctx.globalAlpha = (1 - ik) * 0.5;
      ctx.translate(im.x, im.y);
      ctx.rotate(im.ang);
      ctx.scale(1 + (1 - ik) * 0.24, 1 - (1 - ik) * 0.24);
      ctx.strokeStyle = 'rgba(235,252,255,0.9)';
      ctx.lineWidth = Math.max(1, L.r * 0.13 * (1 - ik));
      ctx.beginPath(); ctx.arc(0, 0, L.r * (0.72 + ik * 0.5), 0, TAU); ctx.stroke();
      ctx.restore();
    }

    // 터지는 방울: 부풀며 사라지는 링
    for (i = 0; i < S.poppers.length; i++) {
      var p = S.poppers[i];
      var k = p.age / p.dur;
      var rad = L.r * (1 + k * 0.65);
      ctx.save();
      ctx.globalAlpha = 1 - k;
      ctx.strokeStyle = rgba(p.col.light, 0.9);
      ctx.lineWidth = Math.max(1, L.r * 0.16 * (1 - k));
      ctx.beginPath(); ctx.arc(p.x, p.y, rad, 0, TAU); ctx.stroke();
      ctx.globalAlpha = (1 - k) * 0.6;
      drawSprite(spriteFor(C.PALETTE.indexOf(p.col) + 1, L.r), p.x, p.y, 1 + k * 0.5, 1 - k);
      ctx.restore();
    }

    // 떨어지는 방울
    for (i = 0; i < S.fallers.length; i++) {
      var f = S.fallers[i];
      var alpha = clamp(1.15 - f.y / L.h, 0, 1);
      drawSprite(spriteFor(f.col, L.r), f.x, f.y, 1, alpha, f.rot);
    }

    // 반짝이
    for (i = 0; i < S.sparks.length; i++) {
      var s = S.sparks[i];
      var a = 1 - s.age / s.life;
      ctx.beginPath();
      ctx.arc(s.x, s.y, s.size * (0.4 + a * 0.8), 0, TAU);
      ctx.fillStyle = rgba(s.col.light, a * 0.9);
      ctx.fill();
    }

    // 점수 팝업
    ctx.textAlign = 'center';
    for (i = 0; i < S.popups.length; i++) {
      var u = S.popups[i];
      var ua = 1 - Math.pow(u.age / u.dur, 2);
      ctx.globalAlpha = ua;
      ctx.font = '400 ' + Math.max(13, L.r * 0.85) + 'px Jua, Pretendard, sans-serif';
      ctx.fillStyle = u.color;
      ctx.shadowColor = 'rgba(0,0,0,0.5)';
      ctx.shadowBlur = 6;
      ctx.fillText(u.text, u.x, u.y - u.age * 52);
      ctx.shadowBlur = 0;
      ctx.globalAlpha = 1;
    }

    // 큰 배너 — 위험선 위쪽에 어두운 알약 배경을 깔아 방울 위에서도 잘 읽히게
    for (i = 0; i < S.banners.length; i++) {
      var bn = S.banners[i];
      var bk = bn.age / bn.dur;
      var scale = bk < 0.16 ? 0.7 + (bk / 0.16) * 0.35 : 1.04 - Math.min(0.04, (bk - 0.16) * 0.4);
      var ba = bk > 0.72 ? 1 - (bk - 0.72) / 0.28 : 1;
      var by2 = L.dangerY - L.r * (2.6 + i * 3.2);
      ctx.save();
      ctx.globalAlpha = ba;
      ctx.translate(L.w / 2, by2);
      ctx.scale(scale, scale);
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      var mainFont = '400 ' + Math.max(17, L.r * 1.05) + 'px Jua, Pretendard, sans-serif';
      var subFont = '600 ' + Math.max(10, L.r * 0.52) + 'px Pretendard, sans-serif';
      ctx.font = mainFont;
      var tw = ctx.measureText(bn.text).width;
      var subW = 0;
      if (bn.sub) { ctx.font = subFont; subW = ctx.measureText(bn.sub).width; }
      var pillW = Math.max(tw, subW) + L.r * 1.9;
      var pillH = L.r * (bn.sub ? 2.05 : 1.35);
      ctx.fillStyle = 'rgba(4,18,30,0.78)';
      roundRect(ctx, -pillW / 2, -pillH / 2, pillW, pillH, pillH * 0.5);
      ctx.fill();
      ctx.strokeStyle = rgba(bn.color, 0.45);
      ctx.lineWidth = Math.max(1.1, L.r * 0.06);
      ctx.stroke();

      ctx.font = mainFont;
      ctx.fillStyle = bn.color;
      ctx.fillText(bn.text, 0, bn.sub ? -L.r * 0.3 : 0);
      if (bn.sub) {
        ctx.font = subFont;
        ctx.fillStyle = 'rgba(226,244,252,0.88)';
        ctx.fillText(bn.sub, 0, L.r * 0.54);
      }
      ctx.restore();
    }
  }

  /* --------------------------------------------------------------- 그리기 */
  function render() {
    if (!L.w) return;
    ctx.clearRect(0, 0, L.w, L.h);
    updateCeilShake();
    ctx.save();
    if (S.shake > 0) {
      var m = S.shake * S.shake * 12;
      ctx.translate(rand(-m, m), rand(-m, m));
    }
    drawBackdrop();
    drawDangerVignette();
    drawCeiling();
    drawGrid();
    drawDangerLine();
    drawAim();
    drawLauncher();
    drawShotTimer();
    drawShot();
    drawFx();
    ctx.restore();
  }

  /* 마감선이 코앞이면 화면 테두리가 붉게 조여 온다 */
  function drawDangerVignette() {
    if (!S.grid || S.phase !== 'playing') return;
    var low = C.lowestOccupiedRow(S.grid);
    if (low < DANGER_ROW - C.DANGER_WARN_ROWS) return;
    var a = 0.16 + 0.13 * Math.sin(S.t * 6.5);
    var g = ctx.createRadialGradient(L.w / 2, L.h / 2, Math.min(L.w, L.h) * 0.30,
                                     L.w / 2, L.h / 2, Math.max(L.w, L.h) * 0.74);
    g.addColorStop(0, 'rgba(255,60,90,0)');
    g.addColorStop(1, 'rgba(255,50,80,' + a.toFixed(3) + ')');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, L.w, L.h);
  }

  /* 제한 시간 링 — 원작처럼 한 발 고민할 수 있는 시간이 줄어든다 */
  function drawShotTimer() {
    if (!S.grid || S.phase !== 'playing' || !S.timeLimit) return;
    var x = L.nextX, y = L.nextY + L.nextR * 3.15;
    var rad = Math.max(12, L.r * 0.86);
    var frac = clamp(S.shotClock / C.SHOT_TIME, 0, 1);
    var low = S.shotClock <= 5;
    var pulse = low ? 1 + 0.06 * Math.sin(S.t * 12) : 1;
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(pulse, pulse);
    ctx.beginPath();
    ctx.arc(0, 0, rad, 0, TAU);
    ctx.fillStyle = 'rgba(4,18,30,0.78)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(120,220,255,0.22)';
    ctx.lineWidth = Math.max(1, L.r * 0.06);
    ctx.stroke();
    // 남은 시간 호
    ctx.beginPath();
    ctx.arc(0, 0, rad * 0.82, -Math.PI / 2, -Math.PI / 2 + TAU * frac);
    ctx.strokeStyle = low ? rgba(C.colorOf(1).mid, 0.95) : 'rgba(120,235,255,0.9)';
    ctx.lineWidth = Math.max(2, L.r * 0.16);
    ctx.lineCap = 'round';
    ctx.stroke();
    ctx.fillStyle = low ? '#ffd0d8' : '#eaf6ff';
    ctx.font = '400 ' + Math.max(11, rad * 1.02) + 'px Jua, Pretendard, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(String(Math.max(0, Math.ceil(S.shotClock))), 0, rad * 0.04);
    ctx.restore();
  }

  /* --------------------------------------------------------------- 진행 */
  function clearFx() {
    S.poppers = []; S.fallers = []; S.sparks = []; S.popups = []; S.banners = []; S.impacts = [];
    S.trail = []; S.shot = null; S.placeFx = null; S.pushT = 0; S.shake = 0; S.recoil = 0;
    S.attackFx = [];
  }

  function resetClocks() {
    S.shotClock = C.SHOT_TIME;
    S.sinceDrop = 0;
    S.dropWarn = 0;
    S.ceilingKick = 0;
    S.warnBeep = 0;
  }

  function refill() {
    S.current = S.next;
    S.next = C.pickShotColor(S.grid, S.colorCount);
    // 보드에 없는 색은 장전하지 않는다 — 남은 색만으로 클리어할 수 있게(오리지널 규칙)
    var alive = C.colorsOnBoard(S.grid);
    if (alive.length) {
      if (alive.indexOf(S.current) < 0) S.current = alive[Math.floor(Math.random() * alive.length)];
      if (alive.indexOf(S.next) < 0) S.next = alive[Math.floor(Math.random() * alive.length)];
    }
    S.shotClock = C.SHOT_TIME;
  }

  /* 천장이 한 줄 내려온다 — 시간·발수 어느 쪽이든 같은 연출 */
  function dropCeilingNow(reason) {
    if (S.phase !== 'playing' || !S.grid) return false;
    S.sinceDrop = 0;
    S.dropWarn = 0;
    S.warnBeep = 0;
    var pushed = C.pushCeiling(S.grid, S.colorCount, Math.random);
    if (!pushed) {
      S.lockFire = true;
      setTimeout(function () { if (S.phase === 'playing') gameOver('천장이 끝까지 내려왔어요'); }, 380);
      return false;
    }
    S.pushT = 0.32;
    S.ceilingKick = 1;
    S.shake = Math.max(S.shake, 0.9);
    Snd.play('ceiling', { volume: 0.85 });
    if (S.mode === 'arcade') {
      S.arcadeLevel = 1 + Math.floor(S.shots / 18);
      S.colorCount = Math.min(5, 4 + Math.floor(S.arcadeLevel / 2));
      S.dropEvery = Math.max(4, 6 - Math.floor(S.arcadeLevel / 2));
      S.dropSec = Math.max(9, 15 - S.arcadeLevel);
    }
    banner('천장이 내려와요!', reason === '시간' ? '시간이 지나 한 줄 내려왔어요' : '이제 ' + S.dropEvery + '발마다 한 줄씩', '#ff8fa0');
    if (C.lowestOccupiedRow(S.grid) >= DANGER_ROW) {
      S.lockFire = true;
      setTimeout(function () { if (S.phase === 'playing') gameOver('방울이 너무 내려왔어요'); }, 420);
    }
    updateHud();
    return true;
  }

  /* 남은 시간·발수로 천장이 흔들리고, 제한 시간이 끝나면 지금 방향으로 자동 발사 */
  function updateClocks(dt) {
    if (S.phase !== 'playing' || S.overlay || !S.grid) return;
    if (S.dropSec > 0) {
      S.sinceDrop += dt;
      var secLeft = S.dropSec - S.sinceDrop;
      var shotsLeft = S.dropEvery ? (S.dropEvery - (S.shots % S.dropEvery)) : null;
      var warnNow = C.dropWarning(secLeft, shotsLeft);
      if ((S.dropWarn > 0.55) !== (warnNow > 0.55)) { S.dropWarn = warnNow; updateHud(); }
      else S.dropWarn = warnNow;
      if (S.dropWarn > 0 && secLeft <= 3) {
        S.warnBeep -= dt;
        if (S.warnBeep <= 0) { S.warnBeep = 1; Snd.play('count', { volume: 0.2, rate: 0.85 }); }
      } else {
        S.warnBeep = 0;
      }
      if (secLeft <= 0 && !S.shot) dropCeilingNow('시간');   // 날아가는 방울이 있으면 착탄 뒤에
    }
    if (S.timeLimit && !S.shot && !S.lockFire) {
      var before = Math.ceil(S.shotClock);
      S.shotClock -= dt;
      var nowSec = Math.ceil(S.shotClock);
      if (nowSec !== before && nowSec > 0 && nowSec <= 5) {
        Snd.play('count', { volume: 0.28, rate: 0.85 + (5 - nowSec) * 0.08 });
      }
      if (S.shotClock <= 0) autoFire();
    }
  }

  function autoFire() {
    S.shotClock = C.SHOT_TIME;
    if (S.phase !== 'playing' || S.shot || S.lockFire || !S.grid) return;
    banner('시간 초과!', '지금 방향으로 발사', '#ffd166');
    Snd.play('count', { volume: 0.5, rate: 0.62 });
    S.aim = S.aimTarget;
    fire();
  }

  function startStage(idx) {
    var st = C.STAGES[idx];
    stopVs();
    S.mode = 'solo';
    S.stageIndex = idx;
    S.stage = st;
    S.grid = C.stageGrid(st);
    S.colorCount = st.colors;
    S.dropEvery = st.dropEvery;
    S.dropSec = C.stageDropSec(idx);
    S.score = 0; S.shots = 0; S.combo = 0;
    S.aim = 0; S.aimTarget = 0; S.dragging = false;
    S.phase = 'playing';
    S.lockFire = false;
    resetClocks();
    clearFx();
    S.current = C.pickShotColor(S.grid, S.colorCount);
    S.next = C.pickShotColor(S.grid, S.colorCount);
    showOverlay(null);
    syncModeTabs();
    layout();
    updateHud();
    banner('스테이지 ' + (idx + 1), st.name, '#8ff8e2');
  }

  function startArcade() {
    stopVs();
    S.mode = 'arcade';
    S.stageIndex = -1;
    S.stage = null;
    S.colorCount = 4;
    S.dropEvery = 6;
    S.dropSec = C.stageDropSec(-1);
    S.arcadeLevel = 1;
    S.grid = C.arcadeGrid(4, 5, C.mulberry32((Date.now() & 0xffffff) ^ 0x9e3779b9));
    S.score = 0; S.shots = 0; S.combo = 0;
    S.aim = 0; S.aimTarget = 0; S.dragging = false;
    S.phase = 'playing';
    S.lockFire = false;
    resetClocks();
    clearFx();
    S.current = C.pickShotColor(S.grid, S.colorCount);
    S.next = C.pickShotColor(S.grid, S.colorCount);
    showOverlay(null);
    syncModeTabs();
    layout();
    updateHud();
    banner('아케이드', '끝없이 터뜨려 최고 점수에 도전!', '#ffd166');
  }

  function currentStageNumber() {
    return S.mode === 'arcade' ? 0 : S.stageIndex + 1;
  }

  function fire() {
    if (S.phase !== 'playing' || S.shot || S.lockFire || !S.grid) return;
    var m = muzzleUnit();
    var tr = C.traceShot(S.grid, m.x, m.y, S.aim, 40);
    if (!tr.cell || tr.pts.length < 2) return;

    var pts = tr.pts;
    var cum = [0], total = 0;
    for (var i = 1; i < pts.length; i++) {
      total += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y);
      cum.push(total);
    }
    // 거리와 상관없이 같은 탄속 — 짧은 발은 툭, 긴 반사도 같은 속도로 날아간다.
    // 아주 먼(여러 번 튕기는) 경로만 1.1초 안에 도착하도록 살짝 앞당긴다.
    var dur = clamp(total / SHOT_SPEED, SHOT_MIN_TIME, SHOT_MAX_TIME);
    var last = pts.length - 1;
    var dir = Math.atan2(pts[last].x - pts[last - 1].x, -(pts[last].y - pts[last - 1].y));
    S.shot = {
      color: S.current, cell: tr.cell, pts: pts, cum: cum, total: total, dir: dir,
      s: 0, speed: total / dur, nextBounce: 1, pos: toScreen(pts[0])
    };
    S.trail = [];
    S.shots += 1;
    S.recoil = 1;
    spawnMuzzleFx(m);
    Snd.play('shoot', { volume: 0.5, rate: 1 + Math.random() * 0.06 });
    refill();
    updateHud();
  }

  function updateShot(dt) {
    var sh = S.shot;
    if (!sh) return;
    sh.s += sh.speed * dt;
    // 현재 위치
    var i = 0;
    while (i < sh.cum.length - 2 && sh.s > sh.cum[i + 1]) i++;
    var a = sh.pts[i], b = sh.pts[i + 1] || sh.pts[i];
    var segLen = (sh.cum[i + 1] || sh.cum[i]) - sh.cum[i];
    var t = segLen > 0 ? clamp((sh.s - sh.cum[i]) / segLen, 0, 1) : 0;
    var p = toScreen({ x: lerp(a.x, b.x, t), y: lerp(a.y, b.y, t) });
    sh.pos = p;
    S.trail.push({ x: p.x, y: p.y, age: 0 });
    if (S.trail.length > 10) S.trail.shift();

    // 벽에 튕길 때마다 소리 (한 프레임에 여러 번 튕겨도 빠짐없이)
    while (sh.nextBounce < sh.pts.length - 1 && sh.s >= sh.cum[sh.nextBounce]) {
      Snd.play('bounce', { volume: 0.28, rate: 1.1 });
      sh.nextBounce++;
    }
    if (sh.s >= sh.total) land();
  }

  function land() {
    var sh = S.shot;
    S.shot = null;
    if (!sh) return;
    var res = C.resolveShot(S.grid, sh.cell, sh.color, S.combo + 1);
    var popped = res.popped.length > 0;
    S.combo = popped ? S.combo + 1 : 0;
    var target = cellScreen(sh.cell.r, sh.cell.c);
    S.placeFx = { r: sh.cell.r, c: sh.cell.c, age: 0, dur: 0.26, ang: sh.dir || 0 };
    spawnImpact(target.x, target.y, sh.dir || 0);

    if (res.score > 0) {
      S.score += res.score;
      bumpScore();
    }

    if (res.popped.length) {
      for (var i = 0; i < res.popped.length; i++) spawnPop(res.popped[i]);
      Snd.play('pop', { volume: 0.5, rate: 1 + Math.min(0.6, (S.combo - 1) * 0.07) });
      addPopup(target.x, target.y - L.r * 0.6, '+' + fmt(res.score), '#fff0b8');
      if (res.popped.length >= 5) addPopup(target.x, target.y + L.r * 1.3, res.popped.length + '개 팡!', '#8ff8e2');
    } else {
      Snd.play('bounce', { volume: 0.22, rate: 0.8 });
    }

    if (res.dropped.length) {
      for (var j = 0; j < res.dropped.length; j++) spawnFall(res.dropped[j]);
      Snd.play('drop', { volume: 0.55 });
      banner('낙하!', res.dropped.length + '개가 떨어졌어요 +' + fmt(res.score), '#ffd166');
      S.shake = Math.max(S.shake, 0.45);
      if (res.dropped.length >= 4) Snd.play('clear', { volume: 0.3, rate: 1.15 });
    }

    // 오리지널 이름표: GREAT! · NICE! · 2배 보너스!
    var label = C.comboLabel(res.popped.length, res.dropped.length, S.combo);
    if (label) addPopup(target.x, target.y - L.r * 2.2, label, '#8ff8e2');
    if (S.combo >= 5) addPopup(target.x, target.y - L.r * 3.4, '2배 보너스!', '#ffd166');
    if (S.combo >= 3) banner('콤보 x' + S.combo, '기세가 좋아요!', '#8ff8e2');

    if (S.mode === 'vs') {
      var atk = C.attackFor(res.popped.length, res.dropped.length, S.combo);
      if (atk > 0) sendAttack(atk);
      else vsSyncSoon();
    }


    updateHud();

    if (res.cleared) {
      S.lockFire = true;
      if (S.mode === 'arcade') {
        setTimeout(function () { if (S.phase === 'playing' && S.mode === 'arcade') arcadeCleared(); }, 420);
      } else if (S.mode === 'vs') {
        setTimeout(function () { if (S.phase === 'playing' && S.mode === 'vs') vsCleared(); }, 420);
      } else {
        setTimeout(function () { if (S.phase === 'playing') stageCleared(); }, 420);
      }
      return;
    }
    if (C.lowestOccupiedRow(S.grid) >= DANGER_ROW) {
      S.lockFire = true;
      setTimeout(function () { if (S.phase === 'playing') gameOver('방울이 너무 내려왔어요'); }, 380);
      return;
    }
    if (S.dropEvery && S.shots % S.dropEvery === 0) {
      dropCeilingNow('발수');
      return;
    }
    updateHud();
  }

  /* 아케이드에서 보드를 다 비우면 — 웨이브 보너스와 함께 새 방울 무리가 내려온다 (끝없이 계속) */
  function arcadeCleared() {
    if (S.phase !== 'playing' || S.mode !== 'arcade' || !S.grid) return;
    var bonus = 500;
    S.score += bonus;
    S.arcadeLevel = 1 + Math.floor(S.shots / 18);
    S.colorCount = Math.min(5, 4 + Math.floor(S.arcadeLevel / 2));
    S.dropEvery = Math.max(4, 6 - Math.floor(S.arcadeLevel / 2));
    S.dropSec = Math.max(9, 15 - S.arcadeLevel);
    var rows = Math.min(8, 4 + Math.floor(S.arcadeLevel / 2));
    var seed = (((Date.now() & 0x7fffffff) ^ Math.imul(S.shots + 1, 2654435761)) >>> 0) || 1;
    S.grid = C.arcadeGrid(S.colorCount, rows, C.mulberry32(seed));
    S.combo = 0;
    clearFx();
    resetClocks();
    S.lockFire = false;
    S.current = C.pickShotColor(S.grid, S.colorCount);
    S.next = C.pickShotColor(S.grid, S.colorCount);
    Snd.play('clear', { volume: 0.65 });
    banner('웨이브 클리어!', '새 방울이 나타나요 · 보너스 +' + fmt(bonus), '#8ff8e2');
    updateHud();
  }

  function stageCleared() {
    S.phase = 'clear';
    var bonus = Math.max(120, 900 - S.shots * 25);
    S.score += bonus;
    var idx = S.stageIndex;
    var bestKey = K.stageBest(idx);
    var prevBest = store.num(bestKey, 0);
    var isBest = S.score > prevBest;
    if (isBest) store.set(bestKey, S.score);
    if (S.score > S.best) { S.best = S.score; store.set(K.best, S.best); }
    if (idx + 1 >= S.progress) S.progress = Math.min(C.STAGES.length, idx + 2);
    store.set(K.progress, S.progress);
    Snd.play('clear', { volume: 0.7 });

    // 별 3개: 적은 발수로 깰수록 많이
    var stars = S.shots <= C.countBubbles(C.stageGrid(S.stage)) / 3 ? 3 : S.shots <= C.countBubbles(C.stageGrid(S.stage)) / 1.9 ? 2 : 1;
    if (stars > store.num(K.stageStars(idx), 0)) store.set(K.stageStars(idx), stars);

    $('clear-title').textContent = '스테이지 ' + (idx + 1) + ' 클리어!';
    $('clear-emoji').textContent = stars === 3 ? '🏆' : stars === 2 ? '🎉' : '✨';
    $('clear-sub').textContent = '발수 보너스 +' + fmt(bonus) + ' · ' + S.shots + '발';
    $('clear-score').textContent = fmt(S.score);
    $('clear-best').textContent = isBest ? '🎊 최고 기록!' : '이 스테이지 최고 ' + fmt(prevBest) + '점';
    $('btn-next').style.display = idx + 1 >= C.STAGES.length ? 'none' : '';
    showOverlay('ov-clear');
    updateHud();
    buildStageGrid();
  }

  function gameOver(reason) {
    if (S.mode === 'vs') { vsLose(reason); return; }
    S.phase = 'over';
    Snd.play('gameover', { volume: 0.7 });
    var isBest;
    if (S.mode === 'arcade') {
      isBest = S.score > S.arcadeBest;
      if (isBest) { S.arcadeBest = S.score; store.set(K.arcadeBest, S.arcadeBest); }
      $('over-best').textContent = isBest ? '🎊 최고 기록!' : '아케이드 최고 ' + fmt(S.arcadeBest) + '점';
    } else {
      var key = K.stageBest(S.stageIndex);
      var prev = store.num(key, 0);
      isBest = S.score > prev;
      if (isBest) store.set(key, S.score);
      if (S.score > S.best) { S.best = S.score; store.set(K.best, S.best); }
      $('over-best').textContent = isBest ? '🎊 최고 기록!' : '이 스테이지 최고 ' + fmt(prev) + '점';
    }
    $('over-sub').textContent = reason || '방울이 너무 내려왔어요';
    $('over-score').textContent = fmt(S.score);
    showOverlay('ov-over');
    updateHud();
  }

  /* --------------------------------------------------------------- HUD */
  function updateHud() {
    if (S.phase === 'menu') { $('hud-stage').textContent = S.mode === 'vs' ? '피클 대전' : '퍼즐 버블'; $('hud-score').textContent = '0'; return; }
    var label = S.mode === 'vs'
      ? '피클 대전 · ' + (VS.foe.name || '상대')
      : S.mode === 'arcade'
        ? '아케이드 · 레벨 ' + S.arcadeLevel
        : (S.stage ? '스테이지 ' + (S.stageIndex + 1) + ' · ' + S.stage.name : '퍼즐 버블');
    if (S.phase === 'playing' && S.dropWarn > 0.55) label += ' · ⬇ 천장 임박';
    $('hud-stage').textContent = label;
    $('hud-score').textContent = fmt(S.score);
  }

  function bumpScore() {
    var el = $('hud-score');
    var wrap = el.parentElement;
    wrap.classList.add('bump');
    setTimeout(function () { wrap.classList.remove('bump'); }, 130);
  }

  function syncSoundButtons() {
    $('btn-bgm').classList.toggle('off', !Snd.bgmOn);
    $('btn-sfx').classList.toggle('off', !Snd.sfxOn);
    $('chip-easy').classList.toggle('on', S.easy);
    $('chip-easy2').classList.toggle('on', S.easy);
    $('chip-timer').classList.toggle('on', S.timeLimit);
    $('chip-timer2').classList.toggle('on', S.timeLimit);
  }

  function showOverlay(id) {
    ['ov-menu', 'ov-vs', 'ov-stages', 'ov-pause', 'ov-clear', 'ov-over', 'ov-result'].forEach(function (o) {
      $(o).classList.toggle('show', o === id);
    });
    S.overlay = id;
    if (S.phase !== 'playing' && S.phase !== 'count') S.dragging = false;
    if (id === 'ov-menu') refreshMenu();
    syncModeTabs();
    layout();      // 모드 탭이 숨거나 나타나면 화면 높이가 바뀐다 — 캔버스를 다시 맞춘다
  }

  function refreshMenu() {
    $('continue-num').textContent = String(S.progress);
    $('menu-best').textContent = fmt(S.best);
    $('menu-arcade-best').textContent = fmt(S.arcadeBest);
  }

  function buildStageGrid() {
    var wrap = $('stage-grid');
    wrap.innerHTML = '';
    C.STAGES.forEach(function (st, i) {
      var unlocked = i < S.progress;
      var b = document.createElement('button');
      b.className = 'stage-cell' + (unlocked ? '' : ' locked') + (i === S.progress - 1 ? ' now' : '');
      if (store.num(K.stageBest(i), 0) > 0) b.classList.add('done');
      b.innerHTML = (unlocked ? String(i + 1) : '🔒') + '<span class="nm">' + st.name + '</span>';
      if (!unlocked) b.disabled = true;
      b.addEventListener('click', function () {
        Snd.unlock();
        startStage(i);
      });
      wrap.appendChild(b);
    });
    $('stage-hint').textContent = S.progress >= C.STAGES.length
      ? '모든 스테이지가 열렸어요! 🏆'
      : '앞 스테이지를 깨면 다음 스테이지가 열려요. (' + S.progress + '/' + C.STAGES.length + ')';
  }

  /* --------------------------------------------------------------- 입력 */
  function pointer(e) {
    var rect = cv.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  }

  /* 대포의 회전축에서 손가락 쪽을 바라보는 각 — 원작처럼 대포를 돌려 겨누는 감각.
     총구 쪽에서 재지 않아 손가락이 총구에 가까워도 각도가 튀지 않는다. */
  function aimAt(p) {
    var u = toUnit(p.x, p.y);
    var yC = (L.cannonY - L.top) / L.r;
    var dx = u.x - COLS;
    var dy = yC - u.y;
    if (dy < 1.2) dy = 1.2;     // 총구 가까이에서 손가락이 떨려도 조준이 흔들리지 않게
    return clamp(Math.atan2(dx, dy), -1.32, 1.32);
  }

  function setAimTarget(a, immediate) {
    S.aimTarget = clamp(a, -1.32, 1.32);
    if (immediate) S.aim = S.aimTarget;
  }

  /* 발사대(대포 받침) — 톡 누르면 지금 각도 그대로 한 발. 여기서는 절대 색이 바뀌지 않는다. */
  function inFireZone(p) {
    return C.fireZone(p.x, p.y, L.cannonX, L.cannonY, L.r);
  }

  /* 색 교체 버튼은 NEXT 구슬 하나뿐 — 유리 돔 안의 다음 구슬과 그 위 ⇄ 배지·아래 NEXT 글자까지.
     대포 주변·보드·하단 어디를 눌러도 여기에 들어오지 않으므로 색이 바뀌지 않는다. */
  function inNextHit(p) {
    return C.nextHit(p.x, p.y, L.nextX, L.nextY, L.nextR);
  }

  function swap() {
    if (S.phase !== 'playing' || S.shot) return;
    var t = S.current;
    S.current = S.next;
    S.next = t;
    S.nextPulse = 1;                   // 버튼이 눌린 걸 알아보게 톡 튀는 표시
    Snd.play('pop', { volume: 0.35, rate: 1.5 });
    S.placeFx = null;
  }

  cv.addEventListener('pointerdown', function (e) {
    Snd.unlock();
    if (S.overlay) return;
    if (S.phase !== 'playing') return;
    var p = pointer(e);
    S.tapFire = null;
    S.nextPress = null;
    if (inNextHit(p)) {                // NEXT 구슬을 직접 눌렀을 때만 — 손을 떼며 교체
      S.nextPress = { id: e.pointerId, x: p.x, y: p.y };
      return;
    }
    if (inFireZone(p)) {               // 대포를 톡 누르면 각도를 건드리지 않고 바로 한 발(연사)
      S.tapFire = { id: e.pointerId, x: p.x, y: p.y };
      return;
    }
    S.dragging = true;
    setAimTarget(aimAt(p), true);      // 처음 닿은 순간 바로 그 방향으로 — 손가락이 곧 조준
    try { cv.setPointerCapture(e.pointerId); } catch (err) {}
  });

  cv.addEventListener('pointermove', function (e) {
    if (S.tapFire) {                   // 받침에서 끌기 시작하면 그때부터 조준
      var q = pointer(e);
      if (Math.hypot(q.x - S.tapFire.x, q.y - S.tapFire.y) > L.r * 0.75) {
        S.tapFire = null;
        S.dragging = true;
        setAimTarget(aimAt(q), true);
        try { cv.setPointerCapture(e.pointerId); } catch (err) {}
      }
      return;
    }
    if (!S.dragging) return;
    if (S.phase !== 'playing') return;
    setAimTarget(aimAt(pointer(e)));
  });

  function endDrag(e) {
    if (S.nextPress) {                 // NEXT 를 톡 눌렀다 뗀 그 순간에만 교체
      var np = S.nextPress;
      S.nextPress = null;
      var p = pointer(e);
      if (Math.hypot(p.x - np.x, p.y - np.y) <= L.r * 0.9 && inNextHit(p)) swap();
      return;
    }
    if (S.tapFire) {                   // 각도 그대로 한 발
      S.tapFire = null;
      if (S.overlay || S.phase !== 'playing') return;
      fire();
      return;
    }
    if (!S.dragging) return;
    S.dragging = false;
    if (S.phase !== 'playing') return;
    S.aim = S.aimTarget;               // 손을 뗀 자리에 정확히 맞춘 뒤 쏜다
    if (S.shot) return;                // 앞 방울이 아직 날아가는 중이면 다음 발은 착탄 뒤에
    fire();
  }
  cv.addEventListener('pointerup', endDrag);
  cv.addEventListener('pointercancel', function () {
    S.dragging = false;
    S.tapFire = null;
    S.nextPress = null;
  });

  document.addEventListener('keydown', function (e) {
    if (S.overlay === 'ov-pause' && (e.key === 'p' || e.key === 'Escape')) { resume(); return; }
    if (S.phase !== 'playing' || S.overlay) return;
    if (e.key === 'ArrowLeft') { setAimTarget(S.aimTarget - 0.06, true); e.preventDefault(); }
    else if (e.key === 'ArrowRight') { setAimTarget(S.aimTarget + 0.06, true); e.preventDefault(); }
    else if (e.key === ' ' || e.key === 'Enter') { fire(); e.preventDefault(); }
    else if (e.key === 's' || e.key === 'S') swap();
    else if (e.key === 'p' || e.key === 'P') pause();
  });

  /* --------------------------------------------------------------- 버튼 */
  function resume() {
    if (S.mode === 'vs') {
      if (S.phase === 'result') { showOverlay('ov-result'); return; }
      S.phase = 'playing';
      showOverlay(null);
      syncModeTabs();
      return;
    }
    S.phase = 'playing';
    showOverlay(null);
  }
  function pause() {
    if (S.phase !== 'playing') return;
    S.phase = 'paused';
    if (S.mode === 'vs') {
      $('pause-info').textContent = '피클 대전 · ' + fmt(S.score) + '점';
      $('btn-restart').hidden = true;
      $('btn-quit').textContent = '대전 나가기';
    } else {
      $('pause-info').textContent = S.mode === 'arcade'
        ? '아케이드 · ' + fmt(S.score) + '점'
        : '스테이지 ' + (S.stageIndex + 1) + ' · ' + S.stage.name;
      $('btn-restart').hidden = false;
      $('btn-quit').textContent = '그만두기';
    }
    showOverlay('ov-pause');
  }

  function bind() {
    $('btn-continue').addEventListener('click', function () {
      Snd.unlock();
      startStage(clamp(S.progress - 1, 0, C.STAGES.length - 1));
    });
    $('btn-pick').addEventListener('click', function () { buildStageGrid(); showOverlay('ov-stages'); });
    $('btn-stages-close').addEventListener('click', function () { showOverlay('ov-menu'); });
    $('btn-arcade').addEventListener('click', function () { Snd.unlock(); startArcade(); });

    $('chip-easy').addEventListener('click', function () { toggleEasy(); });
    $('chip-easy2').addEventListener('click', function () { toggleEasy(); });
    $('chip-timer').addEventListener('click', function () { toggleTimer(); });
    $('chip-timer2').addEventListener('click', function () { toggleTimer(); });

    $('btn-bgm').addEventListener('click', function () { Snd.setBgm(!Snd.bgmOn); });
    $('btn-sfx').addEventListener('click', function () { Snd.setSfx(!Snd.sfxOn); if (Snd.sfxOn) Snd.play('pop', { volume: 0.3, rate: 1.3 }); });

    $('btn-pause').addEventListener('click', function () {
      if (S.overlay === 'ov-pause') resume();
      else if (!S.overlay) pause();
    });
    $('btn-resume').addEventListener('click', resume);
    $('btn-restart').addEventListener('click', function () {
      if (S.mode === 'arcade') startArcade(); else startStage(S.stageIndex);
    });
    $('btn-quit').addEventListener('click', function () {
      if (S.mode === 'vs') {
        vsLeave(false);
        return;
      }
      S.phase = 'menu'; clearFx(); showOverlay('ov-menu'); updateHud();
    });

    /* ---- 모드 전환 · 피클 대전 ---- */
    $('tab-solo').addEventListener('click', function () { Snd.unlock(); setMode('solo'); });
    $('tab-vs').addEventListener('click', function () { Snd.unlock(); setMode('vs'); });
    $('btn-vs-close').addEventListener('click', function () { setMode('solo'); });
    $('btn-vs-create').addEventListener('click', function () { Snd.unlock(); createRoom(); });
    $('btn-vs-join').addEventListener('click', function () { Snd.unlock(); joinRoom($('vs-code').value); });
    $('vs-code').addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); joinRoom($('vs-code').value); }
    });
    $('vs-code').addEventListener('input', function () {
      this.value = this.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 5);
    });
    $('btn-vs-bot').addEventListener('click', function () {
      Snd.unlock();
      showVsPane('bot');
    });
    $('btn-bot-start').addEventListener('click', function () { Snd.unlock(); startBot(); });
    $('btn-bot-back').addEventListener('click', function () { showVsPane('net'); openLobby(); });
    $('btn-vs-ready').addEventListener('click', function () { Snd.unlock(); vsReady(); });
    $('btn-vs-leave').addEventListener('click', function () { vsLeave(false); });
    $('btn-vs-help').addEventListener('click', function () {
      vsNote('상대도 이 미니앱을 함께 쓰고 있어야 해요 — ⋯ → 공유 → 함께 쓰기', 4200);
    });
    $('btn-rematch').addEventListener('click', function () { Snd.unlock(); rematch(); });
    $('btn-result-lobby').addEventListener('click', function () {
      stopVs();
      S.mode = 'vs';
      S.phase = 'menu';
      showOverlay('ov-vs');
      showVsPane('net');
      openLobby();
      updateHud();
      layout();
    });
    $('btn-result-solo').addEventListener('click', function () {
      stopVs();
      S.mode = 'solo';
      S.phase = 'menu';
      clearFx();
      syncModeTabs();
      showOverlay('ov-menu');
      updateHud();
      layout();
    });

    $('btn-next').addEventListener('click', function () {
      var next = Math.min(C.STAGES.length - 1, S.stageIndex + 1);
      startStage(next);
    });
    $('btn-replay').addEventListener('click', function () { startStage(S.stageIndex); });
    $('btn-clear-list').addEventListener('click', function () { buildStageGrid(); showOverlay('ov-stages'); });
    $('btn-again').addEventListener('click', function () {
      if (S.mode === 'arcade') startArcade(); else startStage(S.stageIndex);
    });
    $('btn-over-list').addEventListener('click', function () {
      S.phase = 'menu'; clearFx(); buildStageGrid(); showOverlay('ov-stages');
    });
    $('btn-over-arcade').addEventListener('click', function () { startArcade(); });

    document.addEventListener('pointerdown', function once() {
      Snd.unlock();
      document.removeEventListener('pointerdown', once);
    }, { passive: true });

    document.addEventListener('visibilitychange', function () {
      if (document.hidden) { Snd.stopBgm(); if (S.phase === 'playing') pause(); }
      else {
        if (Snd.bgmOn) Snd.startBgm();
        // 대전 중이면 다시 보고 있는 순간의 상대 상태부터 맞춘다
        if (VS.on && VS.kind === 'net' && (VS.status === 'playing' || VS.status === 'countdown')) vsSync();
      }
    });

    window.addEventListener('resize', function () {
      layout();
      schedule();
    });
    if (window.visualViewport) window.visualViewport.addEventListener('resize', function () { layout(); });
  }

  function toggleTimer() {
    S.timeLimit = !S.timeLimit;
    store.set(K.timer, S.timeLimit ? '1' : '0');
    S.shotClock = C.SHOT_TIME;
    syncSoundButtons();
    Snd.play('count', { volume: 0.35, rate: S.timeLimit ? 1.1 : 0.8 });
    banner(S.timeLimit ? '10초 제한 켬' : '10초 제한 끔', S.timeLimit ? '시간이 다 되면 지금 방향으로 발사' : '천천히 겨눠도 돼요', S.timeLimit ? '#ffd166' : '#8ff8e2');
  }

  function toggleEasy() {
    S.easy = !S.easy;
    store.set(K.easy, S.easy ? '1' : '0');
    syncSoundButtons();
    Snd.play('pop', { volume: 0.35, rate: S.easy ? 1.2 : 0.9 });
  }

  /* ================================================================ 피클 대전
   *
   * 혼자 하기(스테이지·아케이드)는 그대로 두고, 같은 미니앱을 함께 쓰는 두 피클이
   * 방을 만들어 겨루는 모드. 화면 왼쪽 위에 상대의 실시간 미니 보드를 띄운다.
   *   · 서버(app.py)가 방·준비·시작 시각을 들고, 클라이언트는 1.2초마다 스냅샷을 주고받는다
   *   · 큰 콤보(4개 이상 터뜨리기/떨어뜨리기) → 상대에게 방해 → 6개 모이면 상대 보드에 한 줄
   *   · 먼저 마감선에 닿는 쪽이 진다
   */
  var VS = {
    on: false,
    kind: '',                 // '' | 'net' | 'bot'
    code: '',
    slot: 0,
    status: 'idle',           // idle | waiting | countdown | playing | finished
    name: '',
    seed: 0,
    startAt: 0,               // 서버 시각(ms) 기준 시작 시각
    skew: 0,                  // 서버 시각 - 내 시각
    incoming: 0,
    toFoe: 0,
    boardReady: false,
    resultShown: false,
    busy: false,
    countShown: '',
    me: { sent: 0, applied: 0, dead: false, cleared: false, ready: false },
    foe: { name: '상대', score: 0, grid: null, danger: 0, dead: false, joined: false, ready: false, stale: false, sent: 0 },
    bot: { grid: null, sentToMe: 0, garbage: 0, score: 0, dead: false, t: 0, popT: 0 },
    syncTimer: 0,
    lobbyTimer: 0,
    resumeState: null         // 새로고침 뒤 서버에 남아 있던 내 보드·점수를 되살릴 때
  };
  var syncSoonT = 0;
  var VS_RESUME_KEY = 'pb_vs_resume';
  function rememberVsResume(code) {
    try { if (code) sessionStorage.setItem(VS_RESUME_KEY, code); else sessionStorage.removeItem(VS_RESUME_KEY); } catch (e) { /* 저장을 못 해도 게임은 계속 */ }
  }
  function recallVsResume() {
    try { return sessionStorage.getItem(VS_RESUME_KEY) || ''; } catch (e) { return ''; }
  }
  var toastEl = null;
  var foeBox = { w: 0, h: 0 };
  var foeCtx = $('foe-board').getContext('2d');

  /* ------------------------------------------------------------ 서버 통신 */
  function api(method, path, body) {
    var opt = { method: method, headers: {} };
    if (body != null) {
      opt.headers['Content-Type'] = 'application/json';
      opt.body = JSON.stringify(body);
    }
    return fetch('api/' + path, opt).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (j) {
        if (!res.ok || j.ok === false) {
          var err = new Error(j.error || ('HTTP ' + res.status));
          err.code = j.error || ('http' + res.status);
          throw err;
        }
        return j;
      });
    });
  }

  function errText(e) {
    var c = (e && e.code) || '';
    if (c === 'room_full') return '그 방은 이미 두 명이에요';
    if (c === 'no_such_room') return '그런 코드의 방이 없어요';
    if (c === 'room_over') return '이미 끝난 방이에요';
    if (c === 'not_in_room') return '그 방의 참가자가 아니에요';
    return '연결을 확인해 주세요';
  }

  function vsNote(text, ms) {
    if (!toastEl) {
      toastEl = document.createElement('div');
      toastEl.className = 'vs-toast';
      $('stage-wrap').appendChild(toastEl);
    }
    toastEl.textContent = text;
    toastEl.hidden = false;
    toastEl.style.animation = 'none';
    void toastEl.offsetWidth;
    toastEl.style.animation = '';
    clearTimeout(toastEl._t);
    toastEl._t = setTimeout(function () { toastEl.hidden = true; }, ms || 2800);
  }

  /* -------------------------------------------------------- 모드 · 패널 */
  function syncModeTabs() {
    var solo = S.mode !== 'vs';
    $('tab-solo').classList.toggle('on', solo);
    $('tab-vs').classList.toggle('on', !solo);
    $('mode-tabs').hidden = (S.phase === 'playing' || S.phase === 'count' || S.phase === 'result');
  }

  function setMode(mode) {
    if (S.phase === 'playing' || S.phase === 'count') return;
    if (mode === 'solo') {
      if (VS.kind === 'net' && VS.code) vsLeave(true);
      stopVs();
      S.mode = 'solo';
      S.phase = 'menu';
      clearFx();
      syncModeTabs();
      showOverlay('ov-menu');
      updateHud();
      layout();
      return;
    }
    stopVs();
    S.mode = 'vs';
    S.phase = 'menu';
    clearFx();
    syncModeTabs();
    showOverlay('ov-vs');
    showVsPane('net');
    openLobby();
    updateHud();
    layout();
  }

  function showVsPane(which) {
    $('vs-pane-net').hidden = which !== 'net';
    $('vs-pane-wait').hidden = which !== 'wait';
    $('vs-pane-bot').hidden = which !== 'bot';
  }

  function foeStateText() {
    if (S.phase === 'result') return VS.foe.dead ? '무너짐' : '끝';
    if (VS.kind === 'net' && !VS.foe.joined) return '기다림';
    if (S.phase === 'playing') {
      if (VS.foe.stale) return '연결 끊김';
      if (VS.foe.dead) return '무너짐';
      return '';            // 평소에는 이름이 다 보이게 비워 둔다
    }
    return VS.foe.ready ? '준비' : '대기';
  }

  function syncFoePanel() {
    var show = S.mode === 'vs' && VS.on &&
      (S.phase === 'playing' || S.phase === 'count' || S.phase === 'paused' || S.phase === 'result');
    $('foe').hidden = !show;
    if (!show) {
      $('gib-in').hidden = true;
      return;
    }
    $('foe-name').textContent = VS.foe.name || '상대';
    $('foe-state').textContent = foeStateText();
    $('foe-score').textContent = fmt(VS.foe.score);
    var d = clamp(VS.foe.danger || 0, 0, 1);
    $('foe-danger').style.width = Math.round(d * 100) + '%';
    $('foe').classList.toggle('danger', d >= 0.82 && S.phase === 'playing');
    $('foe-gib').textContent = '→ ' + Math.max(0, VS.toFoe || 0);
    if (!foeBox.w) sizeFoeCanvas();
    else renderFoe();
    updateGarbageMeter();
  }

  /* --------------------------------------------------- 상대 미니 보드(왼쪽 위) */
  function sizeFoeCanvas() {
    var cv2 = $('foe-board');
    var w = Math.round(cv2.clientWidth || 0);
    if (!w) return;
    var h = Math.round(w * 1.46);
    var dpr = Math.min(3, window.devicePixelRatio || 1);
    cv2.width = Math.round(w * dpr);
    cv2.height = Math.round(h * dpr);
    cv2.style.height = h + 'px';
    foeBox.w = w; foeBox.h = h;
    foeCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    renderFoe();
  }

  function miniBubble(g, x, y, rr, id) {
    var col = C.colorOf(id);
    var grad = g.createRadialGradient(x - rr * 0.34, y - rr * 0.4, rr * 0.08, x, y, rr * 1.05);
    grad.addColorStop(0, col.light);
    grad.addColorStop(0.5, col.mid);
    grad.addColorStop(1, col.deep);
    g.fillStyle = grad;
    g.beginPath(); g.arc(x, y, rr * 0.97, 0, TAU); g.fill();
    g.fillStyle = 'rgba(255,255,255,0.8)';
    g.beginPath(); g.arc(x - rr * 0.3, y - rr * 0.34, Math.max(0.5, rr * 0.22), 0, TAU); g.fill();
  }

  function renderFoe() {
    var w = foeBox.w, h = foeBox.h;
    if (!w || !h) return;
    var g = foeCtx;
    var grid = VS.foe.grid;
    g.clearRect(0, 0, w, h);
    var unitsH = 2 + (C.ROWS - 1) * ROW_H;
    var rr = Math.min(w / (COLS * 2), h / unitsH);
    var ox = (w - COLS * 2 * rr) / 2;
    var oy = (h - unitsH * rr) / 2 + rr;

    // 격자 점 — 빈 칸 위치가 보이게
    g.fillStyle = 'rgba(140, 205, 235, 0.13)';
    for (var r = 0; r < C.ROWS; r++) {
      for (var c = 0; c < C.colsInRow(r); c++) {
        var p = C.cellPos(r, c);
        g.beginPath();
        g.arc(ox + p.x * rr, oy + (p.y - 1) * rr, Math.max(0.6, rr * 0.12), 0, TAU);
        g.fill();
      }
    }

    // 마감선
    var dy = oy + (DANGER_ROW * ROW_H) * rr;
    g.save();
    g.setLineDash([rr * 0.6, rr * 0.5]);
    g.lineWidth = 1;
    g.strokeStyle = 'rgba(255,120,140,0.55)';
    g.beginPath(); g.moveTo(ox - rr, dy); g.lineTo(ox + COLS * 2 * rr - rr, dy); g.stroke();
    g.restore();

    if (grid) {
      for (var r2 = 0; r2 < C.ROWS; r2++) {
        for (var c2 = 0; c2 < grid[r2].length; c2++) {
          var id = grid[r2][c2];
          if (id == null) continue;
          var p2 = C.cellPos(r2, c2);
          miniBubble(g, ox + p2.x * rr, oy + (p2.y - 1) * rr, rr, id);
        }
      }
    } else {
      g.fillStyle = 'rgba(157,185,204,0.65)';
      g.font = '600 ' + Math.max(9, w * 0.12) + 'px Pretendard, sans-serif';
      g.textAlign = 'center';
      g.fillText(VS.kind === 'net' && !VS.foe.joined ? '기다리는 중' : '준비 중', w / 2, h / 2);
    }

    // 내가 보낸 방해가 쌓이는 자리 — 상대 보드 위쪽 테두리
    if ((VS.toFoe || 0) > 0) {
      g.fillStyle = 'rgba(255, 157, 176, 0.85)';
      g.fillRect(ox - rr * 0.4, oy - rr * 0.55, Math.min(w - ox, (VS.toFoe / C.GARBAGE_ROW) * COLS * rr), Math.max(1.5, rr * 0.3));
    }
  }

  function updateGarbageMeter() {
    var el = $('gib-in');
    if (!VS.on || S.phase !== 'playing') { el.hidden = true; return; }
    var pending = VS.kind === 'bot'
      ? Math.max(0, VS.bot.sentToMe - VS.me.applied)
      : Math.max(0, VS.incoming);
    if (pending <= 0) { el.hidden = true; return; }
    el.hidden = false;
    $('gib-in-label').textContent = '받을 방해 ' + pending + '/' + C.GARBAGE_ROW;
    var f = (pending % C.GARBAGE_ROW) || C.GARBAGE_ROW;
    $('gib-in-bar').style.transform = 'scaleX(' + (f / C.GARBAGE_ROW) + ')';
  }

  /* ---------------------------------------------------------- 로비(방 목록) */
  function vsNameValue() {
    var el = $('vs-name');
    return el && el.value ? el.value.trim().slice(0, 10) : '';
  }

  function openLobby() {
    showVsPane('net');
    var el = $('vs-name');
    if (el && !el.value) el.value = store.get(K.name, '');
    loadLobby();
    if (VS.lobbyTimer) clearInterval(VS.lobbyTimer);
    VS.lobbyTimer = setInterval(loadLobby, 4500);
  }

  function loadLobby() {
    if (S.overlay !== 'ov-vs' || VS.on) return;
    if ($('vs-pane-net').hidden) return;
    api('GET', 'lobby').then(function (res) {
      renderRooms(res.rooms || [], res.mine);
      var hint = $('vs-hint');
      hint.classList.remove('err');
      hint.textContent = '상대와 함께 쓰려면 이 미니앱을 ⋯ → 공유 → 함께 쓰기로 초대해야 해요.';
    }).catch(function () {
      renderRooms([], null);
      var hint = $('vs-hint');
      hint.classList.add('err');
      hint.textContent = '지금은 서버에 연결할 수 없어요. 피클 앱에서 이 미니앱을 열면 대전할 수 있어요.';
    });
  }

  function renderRooms(rooms, mine) {
    var wrap = $('vs-rooms');
    wrap.innerHTML = '';
    var list = (rooms || []).filter(function (r) { return r.code !== mine; });
    list.slice(0, 4).forEach(function (r) {
      var b = document.createElement('button');
      b.className = 'room-row';
      var code = document.createElement('span');
      code.className = 'rc';
      code.textContent = r.code;
      var nm = document.createElement('span');
      nm.className = 'rn';
      nm.textContent = (r.names && r.names.length ? r.names.join(', ') : '1P') + ' 기다리는 중';
      var go = document.createElement('span');
      go.className = 'go';
      go.textContent = '참가';
      b.appendChild(code); b.appendChild(nm); b.appendChild(go);
      b.addEventListener('click', function () { joinRoom(r.code); });
      wrap.appendChild(b);
    });
  }

  function createRoom() {
    VS.name = vsNameValue() || '1P';
    store.set(K.name, VS.name);
    var btn = $('btn-vs-create');
    btn.disabled = true;
    api('POST', 'match', { name: VS.name }).then(function (st) {
      btn.disabled = false;
      enterRoom(st);
    }).catch(function (e) {
      btn.disabled = false;
      vsNote('방을 만들지 못했어요 — ' + errText(e));
    });
  }

  function joinRoom(code) {
    code = String(code || '').trim().toUpperCase();
    if (code.length < 4) { vsNote('방 코드를 확인해 주세요'); return; }
    VS.name = vsNameValue() || '2P';
    store.set(K.name, VS.name);
    api('POST', 'match/' + encodeURIComponent(code) + '/join', { name: VS.name }).then(function (st) {
      enterRoom(st);
    }).catch(function (e) {
      vsNote(errText(e));
    });
  }

  function enterRoom(st) {
    VS.kind = 'net';
    VS.on = true;
    VS.code = st.code;
    VS.slot = st.you.slot;
    VS.seed = st.seed || 0;
    VS.resultShown = false;
    VS.boardReady = false;
    if (VS.lobbyTimer) { clearInterval(VS.lobbyTimer); VS.lobbyTimer = 0; }
    S.mode = 'vs';
    S.phase = 'menu';
    rememberVsResume(VS.code);
    applyState(st);
    // 이미 시작된 방(새로고침 복구)이나 카운트다운이면 applyState 가 그 화면을 띄운다
    if (S.phase === 'menu' && VS.status === 'waiting') {
      showVsPane('wait');
      showOverlay('ov-vs');
    }
    syncModeTabs();
    syncFoePanel();
    layout();
    updateHud();
    startVsTimer();
  }

  function updateWaitPane() {
    $('vs-room-code').textContent = VS.code || '-----';
    var foe = VS.foe.name || '상대';
    var sub;
    if (!VS.foe.joined) sub = '상대를 기다리는 중… 코드를 알려주세요';
    else if (VS.me.ready && VS.foe.ready) sub = '곧 시작해요!';
    else if (VS.foe.ready) sub = foe + ' 준비 완료 — 준비하면 시작!';
    else if (VS.me.ready) sub = '준비 완료! ' + foe + '를 기다리는 중';
    else sub = foe + '가 들어왔어요 — 둘 다 준비하면 시작!';
    $('vs-wait-sub').textContent = sub;
    var r = $('btn-vs-ready');
    r.textContent = VS.me.ready ? '준비 취소' : '준비 완료';
    r.classList.toggle('primary', !VS.me.ready);
    $('foe-name').textContent = foe;
  }

  /* ------------------------------------------------------------- 서버 상태 */
  function applyState(st) {
    if (!st || st.ok === false) return;
    VS.skew = (st.now || Date.now()) - Date.now();
    if (st.code) VS.code = st.code;
    // 대기·카운트다운 중에는 서버의 최신 시드를 따른다 — 둘 다 '한 판 더'를 누르면
    // 두 번째 rematch 가 시드를 새로 뽑으므로, 먼저 누른 쪽도 시작 전에 그 시드를 받아야 같은 보드가 된다
    if (st.seed && !VS.boardReady && (st.status === 'waiting' || st.status === 'countdown')) VS.seed = st.seed;
    if (st.you) {
      VS.slot = st.you.slot || VS.slot;
      VS.me.ready = !!st.you.ready;
      VS.me.dead = !!st.you.dead;
      if (typeof st.you.sent === 'number') VS.me.sent = Math.max(VS.me.sent, st.you.sent);
    }
    if (st.foe) {
      var f = st.foe;
      VS.foe.joined = !!f.joined;
      VS.foe.name = f.name || '상대';
      VS.foe.score = f.score || 0;
      VS.foe.danger = f.danger || 0;
      VS.foe.dead = !!f.dead;
      VS.foe.ready = !!f.ready;
      VS.foe.stale = !!f.stale && st.status === 'playing';
      VS.foe.sent = f.sent || 0;
      if (f.board) VS.foe.grid = C.decodeBoard(f.board);
      else if (st.status === 'countdown' || st.status === 'waiting') VS.foe.grid = null;
    }
    VS.incoming = st.incoming || 0;
    VS.toFoe = st.to_foe || 0;
    VS.status = st.status || VS.status;
    VS.startAt = st.start_ms || 0;

    if (st.status === 'finished') {
      if (!VS.resultShown) {
        var won = st.winner === VS.slot;
        var why;
        if (won) {
          why = VS.me.cleared ? '보드를 모두 비웠어요!' : (f && f.left ? '상대가 방을 나갔어요' : '상대가 먼저 무너졌어요');
        } else {
          why = VS.me.dead ? '내가 먼저 무너졌어요' : '상대가 보드를 모두 비웠어요';
        }
        showResult(won, why);
      }
    } else if (st.status === 'countdown') {
      if (S.phase !== 'count') {
        S.phase = 'count';
        VS.countShown = '';
        showOverlay(null);
        $('ov-count').hidden = false;
        $('count-sub').textContent = '둘 다 준비 완료!';
        prepareVsBoard();
      }
    } else if (st.status === 'playing') {
      if (!VS.resultShown && (S.phase === 'count' || S.phase === 'menu' || S.phase === 'result')) {
        VS.resumeState = st;
        startVsPlay();
        VS.resumeState = null;
      }
    } else {
      if (S.phase !== 'menu') { S.phase = 'menu'; }
      if (VS.on && !VS.resultShown) showVsPane('wait');
      updateWaitPane();
    }
    syncFoePanel();
    updateHud();
  }

  function startVsTimer() {
    if (VS.syncTimer) clearInterval(VS.syncTimer);
    VS.syncTimer = setInterval(vsHeartbeat, 1200);
  }

  function stopVsTimer() {
    if (VS.syncTimer) { clearInterval(VS.syncTimer); VS.syncTimer = 0; }
  }

  function vsHeartbeat() {
    if (!VS.on || VS.kind !== 'net') return;
    if (VS.status === 'waiting') vsPoll();
    else if (VS.status === 'countdown' || VS.status === 'playing') vsSync();
  }

  function vsPoll() {
    if (VS.busy || !VS.code) return;
    VS.busy = true;
    api('GET', 'match/' + encodeURIComponent(VS.code)).then(function (st) {
      VS.busy = false;
      applyState(st);
    }).catch(function (e) {
      VS.busy = false;
      if (e && (e.code === 'no_such_room' || e.code === 'not_in_room')) {
        // 상대가 나가서 방이 사라졌다 → 로비로
        vsNote('방이 닫혔어요 (상대가 나갔어요)');
        stopVs();
        S.mode = 'vs';
        S.phase = 'menu';
        showOverlay('ov-vs');
        showVsPane('net');
        openLobby();
        return;
      }
      vsNote('서버와 연결이 잠깐 끊겼어요');
    });
  }

  function vsSync() {
    if (VS.kind !== 'net' || !VS.code || VS.busy) return;
    VS.busy = true;
    api('POST', 'match/' + encodeURIComponent(VS.code) + '/sync', {
      board: S.grid ? C.encodeBoard(S.grid) : '',
      score: Math.round(S.score),
      sent: Math.round(VS.me.sent),
      consumed: Math.round(VS.me.applied),
      dead: VS.me.dead ? 1 : 0,
      cleared: VS.me.cleared ? 1 : 0,
      name: VS.name
    }).then(function (st) {
      VS.busy = false;
      applyState(st);
      checkIncoming();
    }).catch(function (e) {
      VS.busy = false;
      if (e && e.code === 'not_in_room') {
        vsNote('이 방에서 나왔어요');
        stopVs();
        S.phase = 'menu';
        showOverlay('ov-vs');
        openLobby();
      }
    });
  }

  function vsSyncSoon() {
    if (VS.kind !== 'net' || !VS.on) return;
    if (syncSoonT) return;
    syncSoonT = setTimeout(function () { syncSoonT = 0; vsSync(); }, 200);
  }

  /* 승패가 정해진 순간의 동기화 — 그 사이 다른 요청이 날아가는 중이어도 반드시 한 번 더 보낸다 */
  function vsSyncFinal() {
    if (VS.kind !== 'net' || !VS.code) return;
    if (VS.busy) {
      if (!syncSoonT) syncSoonT = setTimeout(function () { syncSoonT = 0; vsSyncFinal(); }, 250);
      return;
    }
    vsSync();
  }

  function vsReady() {
    if (!VS.code) return;
    api('POST', 'match/' + encodeURIComponent(VS.code) + '/ready', { ready: !VS.me.ready }).then(function (st) {
      applyState(st);
      Snd.unlock();
      Snd.play('pop', { volume: 0.4, rate: VS.me.ready ? 1.2 : 0.9 });
    }).catch(function (e) {
      vsNote(errText(e));
    });
  }

  function stopVs() {
    stopVsTimer();
    if (VS.lobbyTimer) { clearInterval(VS.lobbyTimer); VS.lobbyTimer = 0; }
    if (syncSoonT) { clearTimeout(syncSoonT); syncSoonT = 0; }
    rememberVsResume('');
    VS.resumeState = null;
    VS.on = false; VS.kind = ''; VS.code = ''; VS.slot = 0; VS.status = 'idle';
    VS.me = { sent: 0, applied: 0, dead: false, cleared: false, ready: false };
    VS.foe = { name: '상대', score: 0, grid: null, danger: 0, dead: false, joined: false, ready: false, stale: false, sent: 0 };
    VS.bot = { grid: null, sentToMe: 0, garbage: 0, score: 0, dead: false, t: 0, popT: 0 };
    VS.incoming = 0; VS.toFoe = 0;
    VS.boardReady = false; VS.resultShown = false;
    S.attackFx = [];
    $('ov-count').hidden = true;
    $('gib-in').hidden = true;
    $('foe').hidden = true;
    syncFoePanel();
    layout();
  }

  function vsLeave(quiet) {
    var code = VS.code;
    if (VS.kind === 'net' && code) {
      api('POST', 'match/' + encodeURIComponent(code) + '/leave', {}).catch(function () {});
    }
    stopVs();
    S.mode = 'solo';
    S.phase = 'menu';
    syncModeTabs();
    if (!quiet) {
      S.mode = 'vs';
      showOverlay('ov-vs');
      showVsPane('net');
      openLobby();
      updateHud();
      layout();
    } else {
      showOverlay('ov-menu');
    }
  }

  /* ------------------------------------------------------------- 대전 진행 */
  function prepareVsBoard() {
    var seed = VS.seed || ((Date.now() & 0x7fffffff) ^ 0x51ed);
    S.grid = C.arcadeGrid(4, 4, C.mulberry32(seed >>> 0));
    S.colorCount = 4;
    S.dropEvery = 0;
    S.dropSec = 16;            // 대전도 시간이 지나면 천장이 내려온다
    S.score = 0; S.shots = 0; S.combo = 0;
    S.aim = 0; S.aimTarget = 0; S.dragging = false;
    S.lockFire = false;
    resetClocks();
    clearFx();
    S.current = C.pickShotColor(S.grid, S.colorCount);
    S.next = C.pickShotColor(S.grid, S.colorCount);
    VS.me.sent = 0; VS.me.applied = 0; VS.me.dead = false; VS.me.cleared = false;
    VS.incoming = 0; VS.toFoe = 0;
    VS.boardReady = true;
    VS.resultShown = false;
    if (VS.kind === 'bot') {
      VS.bot.grid = C.arcadeGrid(4, 3, C.mulberry32((seed ^ 0x9e3779b9) >>> 0));
      VS.bot.sentToMe = 0; VS.bot.garbage = 0; VS.bot.score = 0; VS.bot.dead = false;
      VS.bot.t = 0; VS.bot.popT = 0;
      VS.foe.name = '연습 상대';
      VS.foe.grid = VS.bot.grid;
      VS.foe.score = 0;
      VS.foe.danger = C.dangerLevel(VS.bot.grid);
      VS.foe.dead = false;
      VS.foe.joined = true;
    } else if (!VS.foe.grid) {
      // 카운트다운 동안에도 상대 칸을 보여 준다 — 두 사람의 시작 보드는 같다
      VS.foe.grid = C.decodeBoard(C.encodeBoard(S.grid));
    }
    updateHud();
    syncFoePanel();
  }

  function restoreVsState(st) {
    // 새로고침 전 서버에 올라가 있던 내 보드·점수·주고받은 방해를 그대로 되살린다
    var y = (st && st.you) || {};
    if (typeof y.board === 'string' && y.board) {
      var loaded = C.decodeBoard(y.board);
      if (C.countBubbles(loaded) > 0) S.grid = loaded;
    }
    if (typeof y.score === 'number') S.score = y.score;
    if (typeof y.sent === 'number') VS.me.sent = y.sent;
    if (typeof y.consumed === 'number') VS.me.applied = y.consumed;
    VS.incoming = st.incoming || 0;
    VS.toFoe = st.to_foe || 0;
    VS.me.cleared = false;
    S.current = C.pickShotColor(S.grid, S.colorCount);
    S.next = C.pickShotColor(S.grid, S.colorCount);
    S.lockFire = false;
    updateHud();
  }

  function startVsPlay() {
    $('ov-count').hidden = true;
    if (VS.resultShown) return;
    if (!VS.boardReady) {
      prepareVsBoard();
      if (VS.resumeState) restoreVsState(VS.resumeState);
    }
    S.phase = 'playing';
    VS.status = 'playing';
    showOverlay(null);
    syncFoePanel();
    updateHud();
    Snd.unlock();
    banner('대전 시작!', (VS.foe.name || '상대') + '와 겨뤄요', '#8ff8e2');
  }

  function startBot() {
    stopVs();
    S.mode = 'vs';
    S.phase = 'menu';
    VS.on = true;
    VS.kind = 'bot';
    VS.slot = 1;
    VS.seed = (Date.now() & 0x7fffffff) ^ 0x2f;
    VS.resultShown = false;
    layout();
    prepareVsBoard();
    startVsPlay();
  }

  function vsLose(reason) {
    if (S.phase !== 'playing') return;
    VS.me.dead = true;
    Snd.play('gameover', { volume: 0.7 });
    S.shake = Math.max(S.shake, 0.9);
    if (VS.kind === 'net') vsSyncFinal();
    showResult(false, reason || '내가 먼저 무너졌어요');
  }

  /* 대전에서 내 보드를 모두 비웠을 때 — 원작처럼 그 판의 승리 */
  function vsCleared() {
    if (S.phase !== 'playing') return;
    if (VS.kind === 'bot') {
      VS.bot.dead = true;
      VS.foe.dead = true;
      VS.foe.danger = 1;
      showResult(true, '보드를 모두 비웠어요!');
      return;
    }
    if (VS.kind === 'net') {
      VS.me.cleared = true;
      Snd.play('clear', { volume: 0.8 });
      vsSyncFinal();
      showResult(true, '보드를 모두 비웠어요!');
    }
  }

  function showResult(won, reason) {
    var wasShown = VS.resultShown;
    VS.resultShown = true;
    S.phase = 'result';    stopVsTimer();
    VS.status = 'finished';
    $('result-emoji').textContent = won ? '🏆' : '💧';
    var t = $('result-title');
    t.textContent = won ? '이겼어요!' : '아쉬워요';
    t.className = won ? 'win' : 'lose';
    $('result-sub').textContent = reason || '';
    $('result-me').textContent = fmt(S.score);
    $('result-foe-name').textContent = VS.foe.name || '상대';
    $('result-foe').textContent = fmt(VS.foe.score);
    showOverlay('ov-result');
    syncModeTabs();
    syncFoePanel();
    updateHud();
    if (!wasShown) Snd.play(won ? 'clear' : 'gameover', { volume: 0.7 });
  }

  function rematch() {
    if (VS.kind === 'bot') {
      stopVs();
      startBot();
      return;
    }
    api('POST', 'match/' + encodeURIComponent(VS.code) + '/rematch', {}).then(function (st) {
      VS.me = { sent: 0, applied: 0, dead: false, cleared: false, ready: false };
      VS.incoming = 0; VS.toFoe = 0;
      VS.boardReady = false; VS.resultShown = false;
      VS.seed = st.seed || VS.seed;
      S.score = 0;
      S.grid = null;
      S.phase = 'menu';
      applyState(st);
      showVsPane('wait');
      showOverlay('ov-vs');
      startVsTimer();
      layout();
    }).catch(function (e) {
      vsNote(errText(e));
    });
  }

  /* ------------------------------------------------------- 콤보 → 상대 압박 */
  function sendAttack(n) {
    VS.me.sent += n;
    if (VS.kind === 'bot') {
      VS.bot.garbage += n;
      while (VS.bot.garbage >= C.GARBAGE_ROW && VS.bot.grid) {
        VS.bot.garbage -= C.GARBAGE_ROW;
        C.pushGarbage(VS.bot.grid, 4, Math.random);
      }
      VS.foe.danger = C.dangerLevel(VS.bot.grid);
      if (!VS.bot.dead && VS.bot.grid && C.lowestOccupiedRow(VS.bot.grid) >= DANGER_ROW) botDie();
    } else {
      VS.toFoe += n;
      vsSyncSoon();
    }
    spawnAttackFx(n);
    Snd.play('drop', { volume: 0.4, rate: 1.35 });
    banner('방해 +' + n, '상대에게 날아갑니다', '#ff9db0');
    syncFoePanel();
  }

  function spawnAttackFx(n) {
    var from = toScreen({ x: COLS, y: (L.cannonY - L.top) / L.r - 3 });
    var tx = 6 + (foeBox.w || 80) / 2;
    var ty = 6 + (foeBox.h || 110) * 0.45;
    var count = Math.min(4, Math.max(1, Math.round(n / 1.5)));
    for (var i = 0; i < count; i++) {
      S.attackFx.push({
        x: from.x, y: from.y,
        cx: (from.x + tx) / 2 + rand(-26, 26),
        cy: Math.min(from.y, ty) - rand(40, 120),
        tx: tx, ty: ty,
        t: -i * 0.09, dur: rand(0.5, 0.74),
        colorId: 1 + Math.floor(Math.random() * 5),
        size: L.r * rand(0.45, 0.8)
      });
    }
    var el = $('foe');
    el.classList.add('hit');
    setTimeout(function () { el.classList.remove('hit'); }, 260);
  }

  function checkIncoming() {
    if (S.phase !== 'playing' || !S.grid) { updateGarbageMeter(); return 0; }
    if (S.shot) { updateGarbageMeter(); return 0; }   // 날아가는 방울이 있으면 착탄 뒤에 밀린다
    var pending = VS.kind === 'bot'
      ? Math.max(0, VS.bot.sentToMe - VS.me.applied)
      : Math.max(0, VS.incoming);
    var rows = C.garbageRows(pending);
    if (!rows) { updateGarbageMeter(); return 0; }
    var pushed = 0;
    for (var i = 0; i < rows; i++) {
      if (!C.pushGarbage(S.grid, S.colorCount, Math.random)) break;
      pushed++;
    }
    if (!pushed) { updateGarbageMeter(); return 0; }
    VS.me.applied += pushed * C.GARBAGE_ROW;
    if (VS.kind !== 'bot') VS.incoming = Math.max(0, VS.incoming - pushed * C.GARBAGE_ROW);
    S.pushT = 0.3;
    S.shake = Math.max(S.shake, 0.75);
    Snd.play('bounce', { volume: 0.75, rate: 0.5 });
    banner('방해 도착!', pushed + '줄이 밀려왔어요', '#ff8fa0');
    updateGarbageMeter();
    if (VS.kind === 'net') vsSyncSoon();
    if (C.lowestOccupiedRow(S.grid) >= DANGER_ROW) vsLose('방해가 밀려와 마감선에 닿았어요');
    return pushed;
  }

  /* ------------------------------------------------------------- 연습 상대 */
  function botDie() {
    VS.bot.dead = true;
    VS.foe.dead = true;
    VS.foe.danger = 1;
    syncFoePanel();
    if (S.phase === 'playing') {
      VS.foe.score = VS.bot.score;
      showResult(true, '연습 상대가 먼저 무너졌어요');
    }
  }

  function botPlace() {
    var grid = VS.bot.grid;
    if (!grid) return;
    var cand = [];
    for (var r = 0; r < C.ROWS; r++) {
      for (var c = 0; c < grid[r].length; c++) {
        if (grid[r][c] != null) continue;
        if (r === 0) { cand.push([r, c]); continue; }
        var ns = C.neighbours(r, c), touch = false;
        for (var i = 0; i < ns.length; i++) if (grid[ns[i][0]][ns[i][1]] != null) { touch = true; break; }
        if (touch) cand.push([r, c]);
      }
    }
    if (!cand.length) return;
    var pick = cand[Math.floor(Math.random() * cand.length)];
    grid[pick[0]][pick[1]] = 1 + Math.floor(Math.random() * 4);
  }

  function botPop() {
    var grid = VS.bot.grid;
    if (!grid) return;
    for (var tries = 0; tries < 20; tries++) {
      var r = Math.floor(Math.random() * (DANGER_ROW + 1));
      var c = Math.floor(Math.random() * grid[r].length);
      if (grid[r][c] == null) continue;
      var cl = C.sameColorCluster(grid, r, c);
      if (cl.length < 3) continue;
      for (var i = 0; i < cl.length; i++) grid[cl[i][0]][cl[i][1]] = null;
      VS.bot.score += cl.length * 14;
      return;
    }
  }

  function botTick(dt) {
    var b = VS.bot;
    if (!b.grid || b.dead) return;
    b.t += dt;
    b.popT += dt;
    if (b.t >= 1.4) {
      b.t = 0;
      botPlace();
      b.score += Math.round(rand(8, 26));
      if (b.popT >= 6) { b.popT = 0; botPop(); }
      if (Math.random() < 0.06 && S.phase === 'playing') {
        b.sentToMe += 2;
        vsNote((VS.foe.name || '상대') + '가 방해를 준비해요', 1400);
      }
      VS.foe.score = b.score;
      VS.foe.danger = C.dangerLevel(b.grid);
      VS.toFoe = Math.max(0, b.garbage);
      if (!b.dead && C.lowestOccupiedRow(b.grid) >= DANGER_ROW) { botDie(); return; }
      syncFoePanel();
    }
    checkIncoming();
  }

  /* --------------------------------------------------- 대전 한 틱 (count/봇) */
  function updateVs(dt) {
    if (!VS.on) return;
    if (S.phase === 'count') {
      var remain = VS.startAt - (Date.now() + VS.skew);
      var text = remain <= 0 ? '시작!' : String(Math.max(1, Math.ceil(remain / 1000)));
      if (text !== VS.countShown) {
        VS.countShown = text;
        var el = $('count-num');
        el.textContent = text;
        el.classList.remove('beat');
        void el.offsetWidth;
        el.classList.add('beat');
        Snd.play(text === '시작!' ? 'clear' : 'pop', { volume: 0.45, rate: text === '시작!' ? 1.3 : 0.8 });
      }
      if (remain <= -400) startVsPlay();
      return;
    }
    if (S.phase === 'playing' && VS.kind === 'bot') botTick(dt);
  }

  /* --------------------------------------------------------------- 루프 */
  var last = 0, rafId = 0;

  function update(dt) {
    S.t += dt;
    // 조준은 손가락을 부드럽게 따라간다 — 끄는 동안의 작은 떨림이 각도로 튀지 않게
    if (S.dragging) {
      var d = S.aimTarget - S.aim;
      if (Math.abs(d) < 0.0015) S.aim = S.aimTarget;
      else S.aim += d * (1 - Math.exp(-AIM_FOLLOW * dt));
    }
    if (S.recoil > 0) S.recoil = Math.max(0, S.recoil - dt * 7);
    if (S.nextPulse > 0) S.nextPulse = Math.max(0, S.nextPulse - dt * 4);
    if (S.shot) updateShot(dt);
    updateFx(dt);
    updateVs(dt);
    updateClocks(dt);
    if (S.pushT > 0) S.pushT = Math.max(0, S.pushT - dt);
    if (S.shake > 0) S.shake = Math.max(0, S.shake - dt * 2.6);
    if (S.ceilingKick > 0) S.ceilingKick = Math.max(0, S.ceilingKick - dt * 3.4);
    // 마감선이 가까우면 BGM 이 살짝 조여 온다
    if (S.grid && S.phase === 'playing') {
      var tight = C.lowestOccupiedRow(S.grid) >= DANGER_ROW - C.DANGER_WARN_ROWS;
      Snd.tempo(tight ? 1.07 : 1);
    } else {
      Snd.tempo(1);
    }
  }

  function frame(now) {
    if (!last) last = now;
    var dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    if (S.phase !== 'paused') update(dt);
    else S.t += dt * 0.2;
    render();
    rafId = requestAnimationFrame(frame);
  }

  function schedule() { if (!rafId) rafId = requestAnimationFrame(frame); }

  /* 새로고침으로 페이지가 다시 열렸을 때 — 이전에 들어가 있던 대전 방이 아직 살아 있으면 그리로 돌아간다 */
  function resumeVsIfAny() {
    var code = recallVsResume();
    if (!code || !/^[A-Z0-9]{4,5}$/.test(code)) return;
    api('POST', 'match/' + encodeURIComponent(code) + '/join', { name: store.get(K.name, '') || '1P' }).then(function (st) {
      if (!st || st.ok === false || st.status === 'finished') { rememberVsResume(''); return; }
      VS.name = (st.you && st.you.name) || store.get(K.name, '') || '1P';
      VS.seed = st.seed || 0;
      enterRoom(st);
    }).catch(function () { rememberVsResume(''); });
  }

  /* --------------------------------------------------------------- 시작 */
  function boot() {
    Snd.init();
    layout();
    // 시작 화면 뒤로도 방울이 보이도록 1번 스테이지를 깔아 둔다
    S.stage = C.STAGES[0];
    S.grid = C.stageGrid(S.stage);
    S.colorCount = S.stage.colors;
    S.dropEvery = S.stage.dropEvery;
    S.current = C.pickShotColor(S.grid, S.colorCount);
    S.next = C.pickShotColor(S.grid, S.colorCount);
    bind();
    syncSoundButtons();
    refreshMenu();
    updateHud();
    buildStageGrid();
    syncModeTabs();
    showOverlay('ov-menu');
    resumeVsIfAny();
    schedule();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();

  // 테스트·디버그용
  globalThis.__PB__ = {
    S: S, L: L, C: C, VS: VS, fire: fire, startStage: startStage, startArcade: startArcade, layout: layout,
    muzzle: function (a) { return muzzleUnit(a); }, aimAt: aimAt, setAimTarget: setAimTarget,
    SHOT_SPEED: SHOT_SPEED, MUZZLE_LEN: MUZZLE_LEN,
    setMode: setMode, startBot: startBot, applyState: applyState, sendAttack: sendAttack,
    checkIncoming: checkIncoming, prepareVsBoard: prepareVsBoard, renderFoe: renderFoe,
    createRoom: createRoom, joinRoom: joinRoom, vsReady: vsReady, vsSync: vsSync, showResult: showResult
  };
})();
