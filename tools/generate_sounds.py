#!/usr/bin/env python3
"""퍼즐 버블 BGM · 효과음 합성기.

외부 음원 없이 numpy 로 파형을 직접 만들어 ffmpeg 로 mp3 로 인코딩한다.
- sounds/bgm.mp3     : 148 BPM, 12마디(19.5초) 이음매 없는 루프 (C장조 칩튠 아케이드)
- sounds/shoot.mp3   : 발사 '삐융'
- sounds/bounce.mp3  : 벽에 튕길 때 '틱'
- sounds/pop.mp3     : 방울 터질 때 '팡'
- sounds/drop.mp3    : 매달린 방울이 떨어질 때 '휘잉'
- sounds/ceiling.mp3 : 천장이 한 칸 내려오는 '쿵'
- sounds/count.mp3   : 제한 시간 카운트다운 '뚝'
- sounds/clear.mp3   : 스테이지 클리어 팡파레
- sounds/gameover.mp3: 게임오버

사용법: python3 tools/generate_sounds.py
"""
from __future__ import annotations

import os
import subprocess

import numpy as np

SR = 44100
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "sounds")
rng = np.random.default_rng(20261214)


# ------------------------------------------------------------------ 기본기
def midi(n: float) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def t_axis(dur: float) -> np.ndarray:
    return np.arange(int(dur * SR)) / SR


def wave(kind: str, phase: np.ndarray, duty: float = 0.5) -> np.ndarray:
    frac = np.mod(phase / (2 * np.pi), 1.0)
    if kind == "pulse":
        return np.where(frac < duty, 1.0, -1.0)
    if kind == "square":
        return np.where(frac < 0.5, 1.0, -1.0)
    if kind == "triangle":
        return 2 * np.abs(2 * frac - 1) - 1
    if kind == "saw":
        return 2 * frac - 1
    if kind == "sine":
        return np.sin(phase)
    if kind == "bell":
        # 금속 막대 소리: 기본음 + 2.76배 + 5.4배 성분
        return np.sin(phase) * 0.7 + np.sin(phase * 2.76) * 0.2 + np.sin(phase * 5.4) * 0.1
    raise ValueError(kind)


def env_ad(n: int, attack: float, decay: float, power: float = 2.0) -> np.ndarray:
    """어택 → 지수 감쇠."""
    t = np.arange(n) / SR
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    d = np.exp(-t / max(decay, 1e-4)) ** power
    return a * d


def env_adsr(n: int, a: float, d: float, s: float, r: float) -> np.ndarray:
    t = np.arange(n) / SR
    total = n / SR
    e = np.full(n, s, dtype=np.float64)
    ai = max(1, int(a * SR))
    di = max(1, int(d * SR))
    ri = max(1, int(r * SR))
    e[:ai] = np.linspace(0, 1, ai)
    end_d = min(n, ai + di)
    if end_d > ai:
        e[ai:end_d] = np.linspace(1, s, end_d - ai)
    if n > ri:
        e[-ri:] *= np.linspace(1, 0, ri) ** 1.5
    return e


def tone(freq: float, dur: float, kind: str = "pulse", vol: float = 0.2, duty: float = 0.25,
         attack: float = 0.004, decay: float = 0.09, sustain: float = 0.6, release: float = 0.05,
         vib: float = 0.0, vib_rate: float = 5.5, glide: float = 0.0) -> np.ndarray:
    """한 음. glide 는 끝날 때 주파수 배율(예: 0.5 → 한 옥타브 아래로)."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = freq * (1 + (glide - 1) * (t / max(dur, 1e-4)) ** 1.4)
    phase = 2 * np.pi * np.cumsum(f) / SR
    if vib:
        phase = phase + vib * np.sin(2 * np.pi * vib_rate * t)
    return wave(kind, phase, duty) * env_adsr(n, attack, decay, sustain, release) * vol


def add(buf: np.ndarray, start_s: float, sig: np.ndarray, gain: float = 1.0) -> None:
    """버퍼에 더한다. 끝을 넘어가면 앞으로 감아 붙여 루프 이음매를 없앤다."""
    if not len(sig):
        return
    n = len(buf)
    i0 = int(round(start_s * SR)) % n
    k = 0
    remaining = len(sig)
    while remaining > 0:
        take = min(remaining, n - i0)
        buf[i0:i0 + take] += sig[k:k + take] * gain
        k += take
        remaining -= take
        i0 = (i0 + take) % n


def norm(x: np.ndarray, peak: float = 0.9) -> np.ndarray:
    m = float(np.max(np.abs(x))) or 1.0
    return x / m * peak


def soft_clip(x: np.ndarray) -> np.ndarray:
    return np.tanh(x * 1.1) * 0.92


def write_mp3(name: str, data: np.ndarray, bitrate: str = "128k", channels: int = 1) -> None:
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name + ".mp3")
    pcm = np.clip(data, -1, 1).astype(np.float32)
    if channels == 1:
        raw = pcm.tobytes()
        layout = ["-ac", "1"]
    else:
        raw = np.repeat(pcm.reshape(-1, 1), channels, axis=1).astype(np.float32).tobytes()
        layout = ["-ac", str(channels)]
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR)] + layout + [
        "-i", "pipe:0", "-c:a", "libmp3lame", "-b:a", bitrate,
        "-write_xing", "1", "-id3v2_version", "0", path,
    ]
    subprocess.run(cmd, input=raw, check=True)
    dur = len(data) / SR
    print(f"  ✔ sounds/{name}.mp3  {dur:5.2f}s  {os.path.getsize(path) / 1024:6.1f} KB")


# ------------------------------------------------------------------ BGM
def build_bgm() -> np.ndarray:
    bpm = 148.0
    beat = 60.0 / bpm
    bar = beat * 4
    bars = 12
    total = bar * bars
    n = int(round(total * SR))
    buf = np.zeros(n, dtype=np.float64)

    # 코드 진행 (C장조): C G Am F | C G F G | Am F C G
    prog = ["C", "G", "Am", "F", "C", "G", "F", "G", "Am", "F", "C", "G"]
    chords = {
        "C": [60, 64, 67],
        "G": [59, 62, 67],
        "Am": [57, 60, 64],
        "F": [57, 60, 65],
    }
    roots = {"C": 48, "G": 43, "Am": 45, "F": 41}          # C3 · G2 · A2 · F2
    upper = {"C": 60, "G": 55, "Am": 57, "F": 53}          # 휴대폰 스피커용 위쪽 베이스

    # 1) 베이스 — 8분음표로 통통 튀게
    for b, ch in enumerate(prog):
        t0 = b * bar
        pattern = [0, 0, 12, 0, 7, 0, 12, 7]              # 도 · 도 · (옥타브) · 파 · 솔 …
        for i, step in enumerate(pattern):
            if step == 7 and i % 4 == 3:
                continue
            f = midi(roots[ch] + step)
            sig = tone(f, beat * 0.46, "triangle", vol=0.30, attack=0.004, decay=0.10,
                       sustain=0.35, release=0.05)
            add(buf, t0 + i * beat * 0.5, sig, 1.0)
        # 위쪽 베이스 (작게) — 작은 스피커에서도 저음이 들리게
        add(buf, t0, tone(midi(upper[ch]), beat * 1.8, "triangle", vol=0.10,
                          attack=0.01, decay=0.35, sustain=0.5, release=0.1))
        add(buf, t0 + bar * 0.5, tone(midi(upper[ch]), beat * 1.6, "triangle", vol=0.09,
                                      attack=0.01, decay=0.35, sustain=0.5, release=0.1))

    # 2) 아르페지오 — 16분음표로 반짝이는 엔진
    for b, ch in enumerate(prog):
        t0 = b * bar
        notes = chords[ch]
        seq = [notes[0], notes[1], notes[2], notes[0] + 12,
               notes[1] + 12, notes[2] + 12, notes[0] + 12, notes[1]]
        for i in range(16):
            f = midi(seq[i % len(seq)] + 12)
            v = 0.085 if i % 4 == 0 else 0.055
            sig = tone(f, beat * 0.22, "pulse", vol=v, duty=0.18, attack=0.002,
                       decay=0.055, sustain=0.05, release=0.02)
            add(buf, t0 + i * beat * 0.25, sig)

    # 3) 멜로디 — 3번 반복하며 마지막에는 한 옥타브 위 벨을 겹친다
    motif_a = [  # (마디 안 박자, 음, 길이(박))
        (0.0, 76, 0.5), (0.5, 79, 0.5), (1.0, 81, 0.5), (1.5, 79, 0.5),
        (2.0, 76, 0.5), (2.5, 74, 0.5), (3.0, 72, 0.9),
    ]
    motif_b = [
        (0.0, 74, 0.5), (0.5, 79, 0.5), (1.0, 83, 0.5), (1.5, 79, 0.5),
        (2.0, 74, 0.5), (2.5, 71, 0.5), (3.0, 74, 0.9),
    ]
    motif_c = [
        (0.0, 76, 0.5), (0.5, 81, 0.5), (1.0, 84, 0.5), (1.5, 81, 0.5),
        (2.0, 76, 0.5), (2.5, 72, 0.5), (3.0, 76, 0.9),
    ]
    motif_d = [
        (0.0, 77, 0.5), (0.5, 81, 0.5), (1.0, 84, 1.0),
        (2.0, 81, 0.5), (2.5, 79, 0.5), (3.0, 77, 0.9),
    ]
    melody = [motif_a, motif_b, motif_c, motif_d,
              motif_a, motif_b, motif_d,
              [(0.0, 79, 0.5), (0.5, 74, 0.5), (1.0, 79, 0.5), (1.5, 83, 0.5), (2.0, 79, 0.5), (2.5, 74, 0.5), (3.0, 79, 0.9)],
              motif_c, motif_d, motif_a, motif_b]

    for b, (ch, notes) in enumerate(zip(prog, melody)):
        t0 = b * bar
        bright = 0.19 if b >= 8 else 0.15
        for (pos, note, length) in notes:
            dur = beat * length * 0.96
            sig = tone(midi(note), dur, "pulse", vol=bright, duty=0.32,
                       attack=0.006, decay=dur * 0.35, sustain=0.62, release=0.05,
                       vib=0.013, vib_rate=5.2)
            add(buf, t0 + pos * beat, sig)
            # 벨 배음 — 방울 같은 반짝임
            bell = tone(midi(note + 12), dur * 0.75, "bell", vol=0.05, attack=0.002,
                        decay=0.16, sustain=0.02, release=0.03)
            add(buf, t0 + pos * beat, bell)

    # 4) 드럼
    def kick():
        d = 0.16
        t = t_axis(d)
        f = 130 * np.exp(-t * 26) + 48
        ph = 2 * np.pi * np.cumsum(f) / SR
        body = np.sin(ph) * np.exp(-t * 13)
        click = rng.normal(0, 1, len(t)) * np.exp(-t * 320) * 0.25
        return (body + click) * 0.55

    def snare():
        d = 0.13
        t = t_axis(d)
        noise = rng.normal(0, 1, len(t)) * np.exp(-t * 34) * 0.34
        tone_ = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30) * 0.16
        return noise + tone_

    def hat(open_: bool = False):
        d = 0.09 if open_ else 0.035
        t = t_axis(d)
        noise = rng.normal(0, 1, len(t)) * np.exp(-t * (46 if open_ else 120))
        # 살짝 밝게: 차분(1차)으로 저역을 깎는다
        noise = np.diff(np.concatenate([[0.0], noise]))
        return noise * 0.11

    for b in range(bars):
        t0 = b * bar
        for i in range(4):
            if i in (0, 2):
                add(buf, t0 + i * beat, kick())
            else:
                add(buf, t0 + i * beat, snare(), 0.9)
        for i in range(8):
            add(buf, t0 + i * beat * 0.5, hat(i == 3 or i == 7), 1.0)
        # 마디 끝 필인
        if b % 4 == 3:
            for k in range(3):
                add(buf, t0 + beat * (3 + k * 0.16), drum_snare_soft())

    # 5) 살짝의 공간감 (짧은 딜레이, 루프 안에서 감아 붙임)
    delayed = np.zeros_like(buf)
    d = int(0.115 * SR)
    delayed[d:] = buf[:-d] * 0.16
    buf = buf + delayed

    return soft_clip(norm(buf, 0.86))


def drum_snare_soft() -> np.ndarray:
    d = 0.06
    t = t_axis(d)
    return rng.normal(0, 1, len(t)) * np.exp(-t * 60) * 0.16


# ------------------------------------------------------------------ 효과음
def sfx_shoot() -> np.ndarray:
    d = 0.16
    t = t_axis(d)
    f = 1150 * np.exp(-t * 16) + 240
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = (np.sin(ph) * 0.8 + np.sin(ph * 2) * 0.2) * np.exp(-t * 15)
    air = rng.normal(0, 1, len(t)) * np.exp(-t * 90) * 0.18
    return norm(body + air, 0.75)


def sfx_bounce() -> np.ndarray:
    d = 0.07
    t = t_axis(d)
    ph = 2 * np.pi * 1900 * t
    body = np.sin(ph) * np.exp(-t * 85)
    noise = rng.normal(0, 1, len(t)) * np.exp(-t * 160) * 0.3
    return norm(body + noise, 0.55)


def sfx_pop() -> np.ndarray:
    """물방울이 터지는 소리: 짧은 클릭 + 아래로 꺼지는 공명."""
    d = 0.22
    t = t_axis(d)
    f = 1500 * np.exp(-t * 22) + 220
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = (np.sin(ph) * 0.7 + np.sin(ph * 1.7) * 0.3) * np.exp(-t * 26)
    click = rng.normal(0, 1, len(t)) * np.exp(-t * 400) * 0.5
    # 살짝 물컹한 저역
    thump = np.sin(2 * np.pi * 150 * t) * np.exp(-t * 40) * 0.25
    return norm(click + body + thump, 0.85)


def sfx_drop() -> np.ndarray:
    d = 0.55
    t = t_axis(d)
    f = 760 * np.exp(-t * 3.2) + 130
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t * 4.2) * 0.9
    shimmer = np.sin(ph * 2.01) * np.exp(-t * 7) * 0.15
    return norm(body + shimmer, 0.7)


def sfx_clear() -> np.ndarray:
    out = np.zeros(int(1.5 * SR))
    notes = [(0.0, 72), (0.11, 76), (0.22, 79), (0.33, 84), (0.5, 88)]
    for i, (pos, note) in enumerate(notes):
        sig = tone(midi(note), 0.9, "bell", vol=0.42 - i * 0.03, attack=0.002,
                   decay=0.25, sustain=0.05, release=0.15)
        sig = sig + tone(midi(note), 0.9, "sine", vol=0.16, attack=0.003,
                         decay=0.3, sustain=0.05, release=0.15)
        add(out, pos, sig)
    # 반짝이
    for k in range(10):
        pos = 0.45 + k * 0.06
        f = rng.uniform(2200, 4200)
        add(out, pos, tone(f, 0.16, "sine", vol=0.05, attack=0.001, decay=0.04,
                           sustain=0.0, release=0.02))
    return norm(out, 0.8)


def sfx_gameover() -> np.ndarray:
    out = np.zeros(int(1.6 * SR))
    notes = [(0.0, 67), (0.22, 63), (0.44, 60), (0.66, 55)]
    for i, (pos, note) in enumerate(notes):
        sig = tone(midi(note), 0.5, "pulse", vol=0.3, duty=0.4, attack=0.01,
                   decay=0.2, sustain=0.45, release=0.12, vib=0.02, vib_rate=5.0)
        sig = sig + tone(midi(note - 12), 0.5, "triangle", vol=0.22, attack=0.01,
                         decay=0.2, sustain=0.45, release=0.12)
        add(out, pos, sig)
    add(out, 0.9, tone(midi(48), 0.65, "triangle", vol=0.3, attack=0.02,
                       decay=0.3, sustain=0.3, release=0.25, glide=0.72))
    return norm(out, 0.8)


def sfx_ceiling() -> np.ndarray:
    """천장이 한 칸 내려오는 '쿵!' — 낮은 진동 + 철판 울림 + 먼지."""
    d = 0.62
    t = t_axis(d)
    # 낮은 몸통: 70Hz → 42Hz 로 떨어지는 사인
    f = 70 * np.exp(-2.4 * t) + 42
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t * 5.2) * 0.95
    # 철판 금속음(벨 성분) — 위에서 막히는 느낌
    metal = (np.sin(ph * 2.76) * 0.3 + np.sin(ph * 5.4) * 0.16) * np.exp(-t * 7.5)
    # 충격 노이즈(먼지 퍼지기)
    dust = rng.normal(0, 1, len(t)) * np.exp(-t * 16) * 0.22
    # 뒤따르는 낮은 울림
    tail = np.sin(2 * np.pi * 58 * t) * np.exp(-t * 3.4) * 0.28
    return norm(body + metal + dust + tail, 0.92)


def sfx_count() -> np.ndarray:
    """제한 시간 카운트다운 경고 '똑' — 짧고 또렷한 비프."""
    d = 0.13
    t = t_axis(d)
    ph = 2 * np.pi * 1180 * t
    body = np.where(np.mod(ph / (2 * np.pi), 1.0) < 0.35, 1.0, -1.0) * np.exp(-t * 26) * 0.5
    click = rng.normal(0, 1, len(t)) * np.exp(-t * 260) * 0.25
    return norm(body + click, 0.7)


def main() -> None:
    print("🫧 퍼즐 버블 사운드 생성")
    write_mp3("bgm", build_bgm(), bitrate="112k")
    write_mp3("shoot", sfx_shoot(), bitrate="96k")
    write_mp3("bounce", sfx_bounce(), bitrate="96k")
    write_mp3("pop", sfx_pop(), bitrate="96k")
    write_mp3("drop", sfx_drop(), bitrate="96k")
    write_mp3("clear", sfx_clear(), bitrate="112k")
    write_mp3("gameover", sfx_gameover(), bitrate="112k")
    write_mp3("ceiling", sfx_ceiling(), bitrate="96k")
    write_mp3("count", sfx_count(), bitrate="96k")


if __name__ == "__main__":
    main()
