#!/usr/bin/env python3
"""퍼즐 버블 테스트 러너.

1) 게임 규칙(src/bubble-core.js)을 JS 엔진(quickjs)으로 실제 실행해 단위 테스트
2) 빌드된 index.html 검사 (외부 요청 0, alert/confirm/prompt 없음, iPhone 오디오, 안전영역 등)
3) sounds/*.mp3 검사 (존재, 길이, BGM 루프 길이와 이음매, 효과음 길이)

사용법:  python3 tests/run.py            # 전체
        python3 tests/run.py --core     # 규칙 테스트만
        python3 tests/run.py --page     # 페이지 검사만
        python3 tests/run.py --audio    # 사운드 검사만
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASS = 0
FAIL = []


def check(name, fn):
    global PASS
    try:
        fn()
    except AssertionError as e:
        FAIL.append(f"{name} → {e}")
        print(f"  ✗ {name} → {e}")
    except Exception as e:  # noqa: BLE001
        FAIL.append(f"{name} → {type(e).__name__}: {e}")
        print(f"  ✗ {name} → {type(e).__name__}: {e}")
    else:
        PASS += 1
        print(f"  ✓ {name}")


# --------------------------------------------------------------- core tests
def run_core():
    print("\n[1/3] 게임 규칙 단위 테스트 (src/bubble-core.js)")
    try:
        import quickjs
    except ImportError:
        FAIL.append("quickjs 미설치 → `pip install quickjs` 필요")
        print("  ✗ quickjs 없음: pip install quickjs")
        return

    ctx = quickjs.Context()
    with open(os.path.join(ROOT, "src", "bubble-core.js"), encoding="utf-8") as f:
        ctx.eval(f.read())
    with open(os.path.join(ROOT, "tests", "core.test.js"), encoding="utf-8") as f:
        ctx.eval(f.read())
    raw = ctx.eval("JSON.stringify(globalThis.__TEST_RESULT__)")
    res = json.loads(raw)
    global PASS
    PASS += res["passed"]
    for case in res["cases"]:
        print("  " + ("✓ " if case.startswith("PASS") else "✗ ") + case.split(" ", 1)[1])
    for f in res["failed"]:
        FAIL.append(f)
    print(f"  → {res['passed']}/{res['total']} 통과")


# ------------------------------------------------------------ page checks
def read_page():
    with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
        return f.read()


def _no_match(html, needles):
    for n in needles:
        assert n not in html, f"'{n}' 발견"


def _has_any(html, needles):
    assert any(n in html for n in needles), f"{needles} 중 아무것도 없음"


SOUNDS = ["bgm", "shoot", "bounce", "pop", "drop", "clear", "gameover", "ceiling", "count"]


def _sounds_exist():
    for s in SOUNDS:
        p = os.path.join(ROOT, "sounds", s + ".mp3")
        assert os.path.exists(p), f"sounds/{s}.mp3 없음"
        assert os.path.getsize(p) > 1200, f"sounds/{s}.mp3 너무 작음"


def run_page():
    print("\n[2/4] index.html 검사")
    html = read_page()

    def has(needle, msg=None):
        assert needle in html, msg or f"'{needle}' 없음"

    check("index.html 존재", lambda: has("<html", "html 태그 없음"))
    check("data-wide (넓은 화면 대응)", lambda: has("<html lang=\"ko\" data-wide>"))
    check("한국어 제목", lambda: has("<title>퍼즐 버블</title>"))
    check("Pretendard·Jua 폰트 지정", lambda: (has("Pretendard"), has("Jua")))
    check("iPhone 안전영역 여백", lambda: has("safe-area-inset-bottom"))
    check("뷰포트 메타 + 확대 금지", lambda: has("user-scalable=no"))
    check("외부 스크립트 없음", lambda: _no_match(html, ['<script src="http', '<link rel="stylesheet" href="http']))
    check("외부 이미지/폰트 요청 없음", lambda: _no_match(html, ['src="http', "url(http", "@import"]))
    check("alert/confirm/prompt 미사용", lambda: _no_match(html, ["alert(", "confirm(", "prompt("]))
    check("BGM 오디오 엘리먼트 + loop", lambda: (has("sounds/bgm.mp3"), has("loop")))
    check("첫 탭에서 오디오 잠금 해제", lambda: _has_any(html, ["unlockAudio", "unlock: function", "unlock()"]))
    check("BGM ON/OFF 토글", lambda: has('id="btn-bgm"'))
    check("효과음 ON/OFF 토글", lambda: has('id="btn-sfx"'))
    check("<audio> 기반 재생(iPhone 대응)", lambda: has("new Audio(") or has("<audio"))
    check("WebAudio 필수 의존 없음", lambda: _no_match(html, ["createOscillator", "createBufferSource"]))
    check("canvas 렌더링", lambda: (has('id="board"'), has("getContext('2d')")))
    check("3D 광택: 방사형 그라디언트 + 하이라이트", lambda: (has("createRadialGradient"), has("rgba(255,255,255,0.9")))
    check("색 구분 무늬(색약 대응)", lambda: _has_any(html, ["drawGlyph", "glyph"]))
    check("육각 격자 상수", lambda: (has("ROW_H"), has("COLS = 8")))
    check("벽 튕김 궤적 점선", lambda: (has("traceShot"), has("setLineDash"), has("bounces")))
    check("발사·조준 입력(포인터)", lambda: (has("pointerdown"), has("pointermove"), has("touch-action")))
    check("키보드 조작", lambda: (has("ArrowLeft"), has("ArrowRight"), has("' '")))
    check("NEXT 미리보기 + 교체", lambda: (has("drawNext"), has("swap")))
    check("색 교체는 NEXT 구슬을 직접 눌렀을 때만", lambda: _swap_only_on_next(html))
    check("대포/발사대 그리기", lambda: _has_any(html, ["drawLauncher", "cannon"]))
    check("3개 이상 터뜨리기 규칙", lambda: has("cluster.length >= 3"))
    check("매달린 방울 낙하", lambda: _has_any(html, ["detachedCells", "dropped"]))
    check("콤보 연출", lambda: has("콤보"))
    check("스테이지 15개 이상", lambda: _has_any(html, ["'소라껍질'", "'왕관'"]))
    check("아케이드 모드", lambda: has("아케이드"))
    check("쉬운 조준 토글", lambda: (has('id="chip-easy"'), has("S.easy")))
    check("천장 내려오기", lambda: (has("pushCeiling"), has("천장이 내려와요")))
    check("게임오버·클리어 처리", lambda: (has("gameOver"), has("stageCleared")))
    check("localStorage 저장", lambda: has("localStorage"))
    check("점수 표기", lambda: (has("hud-score"), has("fmt(")))
    check("스테이지 목록 화면", lambda: has('id="stage-grid"'))
    check("일시정지 화면", lambda: has('id="ov-pause"'))
    check("9개 사운드 모두 참조", lambda: _all_sounds(html))
    check("외부 링크 없음", lambda: html.count("<a ") == 0)
    check("html 파일 크기 60KB 이상", lambda: os.path.getsize(os.path.join(ROOT, "index.html")) > 60000)
    check("sounds/ 폴더에 9개 파일", _sounds_exist)

    # ---- 피클 대전(원격) ----
    check("모드 전환 탭(혼자 하기 / 피클 대전)",
          lambda: has('id="tab-solo"') and has('id="tab-vs"') and has('data-mode="vs"'))
    check("왼쪽 위 상대 미니 보드",
          lambda: has('id="foe"') and has('id="foe-board"') and has('class="foe"'))
    check("상대 점수·위험 게이지",
          lambda: has('id="foe-score"') and has('id="foe-danger"') and has('위험!'))
    check("내가 받을 방해 표시", lambda: has('id="gib-in"') and has('받을 방해'))
    check("3 · 2 · 1 · 시작! 카운트", lambda: has('id="ov-count"') and has('id="count-num"'))
    check("방 만들기 / 코드로 참가", lambda: has('id="btn-vs-create"') and has('id="vs-code"'))
    check("준비 완료 → 동시 출발", lambda: has('id="btn-vs-ready"') and has("준비 완료"))
    check("대전 결과 화면", lambda: has('id="ov-result"') and has('id="btn-rematch"'))
    check("백엔드 호출(fetch api/)", lambda: has("fetch('api/"))
    check("방해 규칙(4개 이상 콤보)", lambda: has("attackFor") and has("GARBAGE_ROW"))
    check("보드 스냅샷 인코딩", lambda: has("encodeBoard") and has("decodeBoard"))
    check("서버 시각 기준 카운트다운", lambda: has("start_ms") and has("skew"))

    # ---- 오리지널 요소 ----
    check("시간이 지나면 천장이 내려온다", lambda: has("dropCeilingNow") and has("S.dropSec"))
    check("천장 내려오기 전 흔들림·경고", lambda: has("updateCeilShake") and has("dropWarn"))
    check("천장 내려오는 '쿵' 소리", lambda: has("'ceiling'") and has("'count'"))
    check("한 발 10초 제한 + 자동 발사", lambda: has("SHOT_TIME") and has("autoFire"))
    check("제한 시간 on/off 칩", lambda: has('id="chip-timer"') and has("toggleTimer"))
    check("제한 시간 링 표시", lambda: has("drawShotTimer"))
    check("낙하·연쇄 이름표(GREAT/NICE)", lambda: has("comboLabel") and has("GREAT!"))
    check("마감선 경고 연출(붉은 조임+BGM 템포)", lambda: has("drawDangerVignette") and has("tempo"))
    check("보드에 없는 색은 장전하지 않음", lambda: has("colorsOnBoard") and has("alive.indexOf"))

    # ---- 전체 점검에서 고친 것들 ----
    check("아케이드 보드 클리어 → 새 웨이브(끝없이 계속)", lambda: has("arcadeCleared") and has("웨이브 클리어"))
    check("대전에서 보드 클리어 → 그 판 승리", lambda: has("vsCleared") and has("cleared: VS.me.cleared"))
    check("승패 동기화 재시도(vsSyncFinal)", lambda: has("vsSyncFinal"))
    check("새로고침하면 대전 방 복구(sessionStorage)", lambda: has("pb_vs_resume") and has("resumeVsIfAny") and has("restoreVsState"))
    check("모드 탭이 바뀌면 캔버스 다시 배치", lambda: has("syncModeTabs();\n    layout();"))
    check("시작 화면 도움말이 새 조작과 일치", lambda: has("NEXT 방울을 누르면 다음 방울과 바꿔요") and "대포나 NEXT 방울을 누르면" not in html)


def _swap_only_on_next(html):
    """색 교체는 NEXT 구슬 히트박스에서만. 대포·보드에서 swap() 가 불리면 안 된다."""
    import re

    for name in ("nextHit", "fireZone"):
        assert name in html, f"{name} 판정 없음"
    assert "nearLauncher(p) || nearNext(p)" not in html, "대포 주변에서도 색이 바뀌는 조건이 남아 있음"

    def body(marker):
        i = html.index(marker)
        j = html.index("\n  });", i)
        return html[i:j]

    down = body("cv.addEventListener('pointerdown'")
    assert "swap" not in down, "pointerdown 에서 곷로 색을 바꾸고 있음(대포·보드를 누를 때도 바뀜)"
    assert "inNextHit" in down and "inFireZone" in down, "누른 위치를 NEXT/대포로 나누지 않음"

    i = html.index("function endDrag(e)")
    up = html[i:html.index("cv.addEventListener('pointerup', endDrag)", i)]
    assert "inNextHit" in up and "swap()" in up, "손을 뗐을 때 NEXT 판정을 거쳐 교체하지 않음"
    assert "fire()" in up, "대포를 눌렀을 때 발사하지 않음"
    assert up.index("inNextHit") < up.index("swap()"), "NEXT 판정보다 교체가 먼저 일어남"


def _all_sounds(html):
    assert "sounds/bgm.mp3" in html, "BGM 경로 없음"
    assert "'sounds/' + name + '.mp3'" in html, "효과음 경로 조합 없음"
    for s in SOUNDS:
        if s == "bgm":
            continue
        assert f"'{s}'" in html or f'"{s}"' in html, f"{s} 이름 없음"


# ----------------------------------------------------------- audio checks
def ffprobe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name,sample_rate",
         "-of", "json", path],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


def ffprobe_duration(path):
    return float(ffprobe(path)["format"]["duration"])


def decode(path):
    import numpy as np

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-ac", "1", "-ar", "44100", wav],
                       check=True, capture_output=True)
        import wave

        with wave.open(wav, "rb") as w:
            data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768.0
        return data
    finally:
        os.unlink(wav)


def run_audio():
    print("\n[3/4] 사운드 파일 검사 (sounds/*.mp3)")
    sdir = os.path.join(ROOT, "sounds")

    def exists_all():
        for s in SOUNDS:
            p = os.path.join(sdir, s + ".mp3")
            assert os.path.exists(p), f"{s}.mp3 없음"
            assert os.path.getsize(p) > 1200, f"{s}.mp3 너무 작음"

    check("9개 mp3 모두 존재", exists_all)

    def bgm_len():
        d = ffprobe_duration(os.path.join(sdir, "bgm.mp3"))
        assert 16.0 <= d <= 24.5, f"BGM 길이 {d:.1f}s (16~24초 목표)"

    check("BGM 16~24초 루프", bgm_len)

    def sfx_len():
        for s in SOUNDS:
            if s == "bgm":
                continue
            d = ffprobe_duration(os.path.join(sdir, s + ".mp3"))
            assert d < 2.5, f"{s}.mp3 이 너무 김 ({d:.2f}s)"

    check("효과음은 2.5초 미만", sfx_len)

    def codec_ok():
        for s in SOUNDS:
            info = ffprobe(os.path.join(sdir, s + ".mp3"))
            assert info["streams"][0]["codec_name"] == "mp3", f"{s}: {info['streams'][0]['codec_name']}"

    check("모든 파일이 mp3 코덱", codec_ok)

    def not_silent():
        import numpy as np

        for s in SOUNDS:
            data = decode(os.path.join(sdir, s + ".mp3"))
            rms = float(np.sqrt(np.mean(data ** 2)))
            peak = float(np.max(np.abs(data)))
            assert rms > 0.02, f"{s}: 너무 조용함 (rms {rms:.3f})"
            assert peak > 0.3, f"{s}: 피크가 낮음 ({peak:.2f})"

    check("모든 파일에 소리가 들어 있음", not_silent)

    def bgm_loop_seam():
        """루프 이음매: 끝과 시작의 음량이 비슷해야 한다(갑자기 끊기지 않도록)."""
        import numpy as np

        data = decode(os.path.join(sdir, "bgm.mp3"))
        # mp3 인코더 지연을 감안해 양끝 80ms 는 비교에서 뺀다
        head = data[int(0.08 * 44100): int(0.30 * 44100)]
        tail = data[-int(0.30 * 44100): -int(0.08 * 44100)]
        rh, rt = float(np.sqrt(np.mean(head ** 2))), float(np.sqrt(np.mean(tail ** 2)))
        assert rh > 0.02 and rt > 0.02, f"루프 양끝이 무음 (head {rh:.3f}, tail {rt:.3f})"
        assert 0.35 < rh / rt < 2.8, f"루프 이음매 음량 차이 큼 (head {rh:.3f}, tail {rt:.3f})"

    check("BGM 루프 이음매가 자연스러움", bgm_loop_seam)

    def sfx_tones():
        """효과음이 서로 다른 소리인지(같은 파일 복사가 아닌지) 확인."""
        import hashlib

        digests = {}
        for s in SOUNDS:
            with open(os.path.join(sdir, s + ".mp3"), "rb") as f:
                digests[s] = hashlib.md5(f.read()).hexdigest()
        assert len(set(digests.values())) == len(SOUNDS), "같은 소리가 중복됨"

    check("효과음 9종이 모두 다른 소리", sfx_tones)


def run_backend():
    print("\n[4/4] 대전 API (app.py)")
    path = os.path.join(ROOT, "tests", "backend.test.py")
    assert os.path.exists(os.path.join(ROOT, "app.py")), "app.py 없음"
    proc = subprocess.run([sys.executable, path], capture_output=True, text=True,
                          cwd=ROOT, env={**os.environ, "PYTHONPATH": ROOT})
    lines = (proc.stdout + proc.stderr).strip().splitlines()
    ok_count = 0
    for line in lines:
        s = line.strip()
        if s.startswith("test_") and s.endswith("ok"):
            ok_count += 1
            print("  ✓ " + s[:-3].strip())
        elif s.startswith("FAIL:") or s.startswith("ERROR:"):
            print("  ✗ " + s)
    global PASS
    PASS += ok_count
    if proc.returncode != 0:
        tail = "\n".join(lines[-14:])
        FAIL.append("대전 API 테스트 실패\n" + tail)
        print("  ✗ 실패 — 아래 로그")
        print(tail)
        return
    print(f"  → {ok_count}개 통과")


def main():
    only = set(a for a in sys.argv[1:] if a.startswith("--"))
    print("🫧 퍼즐 버블 테스트")
    if not only or "--core" in only or "--all" in only:
        run_core()
    if not only or "--page" in only or "--all" in only:
        run_page()
    if not only or "--audio" in only or "--all" in only:
        run_audio()
    if not only or "--backend" in only or "--all" in only:
        run_backend()
    total = PASS + len(FAIL)
    print(f"\n{'✅' if not FAIL else '❌'} {PASS}/{total} 통과")
    if FAIL:
        print("\n실패:")
        for f in FAIL:
            print("  -", f)
        sys.exit(1)


if __name__ == "__main__":
    main()
