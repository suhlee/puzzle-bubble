#!/usr/bin/env python3
"""스테이지 배치 검증기.

`src/bubble-core.js` 의 STAGES 는 좌우 대칭인 반쪽 4칸으로 적혀 있고, 게임이
시작할 때 짝수 줄 8칸 / 홀수 줄 7칸으로 펼쳐진다. 이 스크립트는 같은 규칙으로
펼쳐서 ① 칸 수 ② 천장과의 연결(공중에 뜬 방울 없음) ③ 색 사용 범위를 검사하고
터미널에 모양을 찍는다.

사용법: python3 tools/gen_stages.py
"""
from __future__ import annotations

import re
import sys

ROOT_SRC = "src/bubble-core.js"
COLS = 8


def cols(r: int) -> int:
    return COLS if r % 2 == 0 else COLS - 1


def row_str(half: str, r: int) -> str:
    a, b, c, d = half
    return (a + b + c + d + d + c + b + a) if r % 2 == 0 else (a + b + c + d + c + b + a)


def neighbours(r: int, c: int, g: list[list[str]]):
    out = []
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            nr, nc = r + dr, c + dc
            if nr < 0 or nr >= len(g) or nc < 0 or nc >= len(g[nr]):
                continue
            if dr != 0 and dc != 0:
                # 육각 격자: 짝수 줄(오프셋 0)은 왼쪽 위/아래, 홀수 줄(오프셋 +1)은 오른쪽 위/아래와 이웃
                if r % 2 == 0 and dc > 0:
                    continue
                if r % 2 == 1 and dc < 0:
                    continue
            out.append((nr, nc))
    return out


def connected(g: list[list[str]]):
    from collections import deque

    seen, q = set(), deque()
    for c, ch in enumerate(g[0]):
        if ch != ".":
            seen.add((0, c))
            q.append((0, c))
    while q:
        r, c = q.popleft()
        for nr, nc in neighbours(r, c, g):
            if (nr, nc) not in seen and g[nr][nc] != ".":
                seen.add((nr, nc))
                q.append((nr, nc))
    allb = {(r, c) for r, row in enumerate(g) for c, ch in enumerate(row) if ch != "."}
    return allb - seen


def parse_stages():
    text = open(ROOT_SRC, encoding="utf-8").read()
    m = re.search(r"(?:var|const) STAGES = \[(.*?)\n  \];", text, re.S)
    if not m:
        raise SystemExit("STAGES 를 찾지 못했습니다")
    stages = []
    for blk in re.finditer(
        r"\{\s*name:\s*['\"]([^'\"]+)['\"],\s*colors:\s*(\d+),\s*dropEvery:\s*(\d+),\s*half:\s*\[([^\]]*)\]",
        m.group(1),
    ):
        stages.append(
            (blk.group(1), int(blk.group(2)), int(blk.group(3)), re.findall(r"['\"]([^'\"]*)['\"]", blk.group(4)))
        )
    return stages


def main() -> None:
    stages = parse_stages()
    bad = 0
    print(f"스테이지 {len(stages)}개\n")
    for i, (name, colors, drop, halves) in enumerate(stages, 1):
        g: list[list[str]] = []
        for r, h in enumerate(halves):
            if len(h) != 4:
                print(f"  ✗ {i}. {name}: {r}행 반쪽 길이 {len(h)}")
                bad += 1
                continue
            g.append(list(row_str(h, r)))
        floating = sorted(connected(g))
        used = {ch for row in g for ch in row if ch != "."}
        over = {int(ch) for ch in used if ch.isdigit() and int(ch) > colors}
        bad_chars = {ch for ch in used if not ch.isdigit()}
        cnt = sum(1 for row in g for ch in row if ch != ".")
        flag = ""
        if floating:
            flag += f" ⚠ 떠있는 방울 {floating}"
            bad += 1
        if over:
            flag += f" ⚠ 색 범위 초과 {sorted(over)}"
            bad += 1
        if bad_chars:
            flag += f" ⚠ 잘못된 문자 {bad_chars}"
            bad += 1
        print(f"{i:2d}. {name:10s} 줄 {len(g)} · 방울 {cnt:3d} · 색 {colors} · 내려오기 {drop or '-'}{flag}")
        print("    " + " / ".join("".join(r) for r in g))
    print()
    if bad:
        print(f"❌ 문제 {bad}건")
        sys.exit(1)
    print("✅ 모든 스테이지 정상")


if __name__ == "__main__":
    main()
