#!/usr/bin/env python3
"""퍼즐 버블 — 피클끼리 원격 대전 백엔드 (Flask + SQLite).

같은 미니앱을 함께 쓰는 두 사람이 방을 만들고/참가해 실시간으로 겨룬다.

  · 방 만들기 · 코드로 참가 → 양쪽 '준비' → 서버 시각 기준 3·2·1 동시 출발
  · 플레이 중에는 1초에 한 번 보드 스냅샷 · 점수 · 보낸 방해 개수를 주고받는다
  · 방해 6개가 모이면 상대 보드에 한 줄이 밀려 내려온다
  · 먼저 마감선에 닿아 죽는(또는 나가는) 쪽이 진다

규격: skills/mini-app/references/backend.md, shared.md
  · app.py 는 요청마다 새로 뜬다 → 오래 두는 값은 DATA_DIR 안 SQLite 파일에만
  · 사람 구분은 앱이 붙여 주는 X-User 헤더
  · /api/load 는 누구나 보는 값이라 늘 같은 답만 돌려준다(불필요한 새로고침 방지)
"""

from __future__ import annotations

import os
import random
import re
import sqlite3
import tempfile
import time

from flask import Flask, jsonify, request

app = Flask(__name__)

DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(tempfile.gettempdir(), "puzzle-bubble-data")
DB_PATH = os.path.join(DATA_DIR, "matches.db")

PROTOCOL = 2               # 앱과 서버가 맞춰야 하는 규약 번호
COUNTDOWN_MS = 3200        # 3 · 2 · 1 (초)
STALE_MS = 12000           # 이만큼 소식이 없으면 '연결 끊김'
ROOM_TTL_S = 2 * 3600      # 이보다 오래된 빈 방은 목록에서 감춘다
DANGER_ROW = 12            # 게임 규칙(bubble-core.js)과 같은 값
MAX_ROWS = 14
MAX_BOARD = 260            # "0123456789/" 14줄이면 125자 — 넘치면 거절
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # 헷갈리는 O/0, I/1 제외
CODE_LEN = 5
NAME_MAX = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS matches (
  code        TEXT PRIMARY KEY,
  created_at  REAL NOT NULL,
  status      TEXT NOT NULL,          -- waiting | countdown | playing | finished
  seed        INTEGER NOT NULL,
  start_at    REAL,
  finished_at REAL,
  winner      INTEGER                 -- 1 | 2 | 0(무승부) | NULL
);
CREATE TABLE IF NOT EXISTS players (
  code       TEXT NOT NULL,
  slot       INTEGER NOT NULL,        -- 1 | 2
  user       TEXT NOT NULL,
  name       TEXT,
  ready      INTEGER NOT NULL DEFAULT 0,
  board      TEXT NOT NULL DEFAULT '',
  score      INTEGER NOT NULL DEFAULT 0,
  sent       INTEGER NOT NULL DEFAULT 0,
  consumed   INTEGER NOT NULL DEFAULT 0,
  dead       INTEGER NOT NULL DEFAULT 0,
  left_game  INTEGER NOT NULL DEFAULT 0,
  updated_at REAL
);
CREATE INDEX IF NOT EXISTS players_user ON players(user);
"""


# --------------------------------------------------------------------- 공통
def now_ms() -> int:
    return int(time.time() * 1000)


def connect() -> sqlite3.Connection:
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.Error:
        pass
    conn.executescript(SCHEMA)
    return conn


def me_id() -> str:
    return (request.headers.get("X-User") or "").strip() or "anon"


def clean_name(raw, slot: int) -> str:
    if not isinstance(raw, str):
        return f"{slot}P"
    name = re.sub(r"[\x00-\x1f\x7f]", "", raw).strip()[:NAME_MAX]
    return name or f"{slot}P"


def board_danger(board: str) -> float:
    """가장 아래에 방울이 있는 줄 / 마감선 — 0(빈 보드) ~ 1(마감선)."""
    if not board:
        return 0.0
    rows = board.split("/")
    for r in range(len(rows) - 1, -1, -1):
        if any(ch not in ("0", "") for ch in rows[r]):
            return round(min(1.0, r / DANGER_ROW), 3)
    return 0.0


def valid_board(board: str) -> bool:
    if not isinstance(board, str) or len(board) > MAX_BOARD:
        return False
    if board == "":
        return True
    rows = board.split("/")
    if len(rows) > MAX_ROWS:
        return False
    for r, row in enumerate(rows):
        if len(row) > 8:
            return False
        if any(ch not in "0123456" for ch in row):    # 0=빈칸, 1~6=방울 색
            return False
    return True


def clamp_int(v, lo=0, hi=10_000_000) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return lo
    return max(lo, min(hi, n))


def player_payload(row) -> dict:
    if row is None:
        return {"joined": False, "slot": 0, "name": "", "ready": False, "score": 0,
                "sent": 0, "consumed": 0, "dead": False, "left": False,
                "board": "", "danger": 0.0, "updated_ms": 0, "stale": False}
    age = (time.time() - (row["updated_at"] or 0)) * 1000
    return {
        "joined": True,
        "slot": row["slot"],
        "name": row["name"] or f"{row['slot']}P",
        "ready": bool(row["ready"]),
        "score": row["score"],
        "sent": row["sent"],
        "consumed": row["consumed"],
        "dead": bool(row["dead"]),
        "left": bool(row["left_game"]),
        "board": row["board"],
        "danger": board_danger(row["board"]),
        "updated_ms": int((row["updated_at"] or 0) * 1000),
        "stale": age > STALE_MS,
    }


def state_payload(conn: sqlite3.Connection, code: str, user: str):
    m = conn.execute("SELECT * FROM matches WHERE code=?", (code,)).fetchone()
    if m is None:
        return jsonify(ok=False, error="no_such_room"), 404
    me = conn.execute("SELECT * FROM players WHERE code=? AND user=?", (code, user)).fetchone()
    if me is None:
        return jsonify(ok=False, error="not_in_room"), 403
    foe = conn.execute("SELECT * FROM players WHERE code=? AND slot=?",
                       (code, 3 - me["slot"])).fetchone()
    incoming = max(0, (foe["sent"] if foe else 0) - me["consumed"])
    to_foe = max(0, me["sent"] - (foe["consumed"] if foe else 0))
    status = m["status"]
    # 서버 시각이 시작 시각을 지나면 곧바로 playing 으로 본다(누가 먼저 동기화하든 같은 순간)
    if status == "countdown" and m["start_at"] and time.time() >= m["start_at"]:
        status = "playing"
    return jsonify(
        ok=True,
        code=code,
        seed=m["seed"],
        status=status,
        now=now_ms(),
        start_ms=int((m["start_at"] or 0) * 1000),
        countdown_ms=COUNTDOWN_MS,
        winner=m["winner"],
        finished_ms=int((m["finished_at"] or 0) * 1000),
        you=player_payload(me),
        foe=player_payload(foe),
        incoming=incoming,
        to_foe=to_foe,
    )


def new_code(conn: sqlite3.Connection) -> str:
    for _ in range(40):
        code = "".join(random.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
        if conn.execute("SELECT 1 FROM matches WHERE code=?", (code,)).fetchone() is None:
            return code
    raise RuntimeError("방 코드를 만들지 못했어요")


def active_match(conn: sqlite3.Connection, user: str):
    return conn.execute(
        "SELECT m.* FROM matches m JOIN players p ON p.code = m.code "
        "WHERE p.user=? AND m.status IN ('waiting','countdown','playing') "
        "ORDER BY m.created_at DESC LIMIT 1",
        (user,),
    ).fetchone()


def body_json() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


# --------------------------------------------------------------------- 라우트
@app.get("/api/load")
def load():
    """누구나 보는 첫 값. 매번 달라지면 화면이 계속 새로고침되므로 늘 같은 답만 준다."""
    return jsonify(game="puzzle-bubble", protocol=PROTOCOL, vs="remote")


@app.get("/api/lobby")
def lobby():
    """지금 들어갈 수 있는 방 목록 + 내가 이미 들어가 있는 방."""
    user = me_id()
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT code, created_at FROM matches "
            "WHERE status IN ('waiting','countdown') AND created_at > ? "
            "ORDER BY created_at DESC LIMIT 12",
            (time.time() - ROOM_TTL_S,),
        ).fetchall()
        rooms = []
        for row in rows:
            players = conn.execute(
                "SELECT slot, name, ready FROM players WHERE code=? ORDER BY slot",
                (row["code"],),
            ).fetchall()
            if len(players) >= 2:
                continue
            rooms.append({
                "code": row["code"],
                "created_ms": int(row["created_at"] * 1000),
                "names": [p["name"] or f"{p['slot']}P" for p in players],
                "seats": len(players),
            })
        mine = active_match(conn, user)
        return jsonify(ok=True, rooms=rooms, mine=(mine["code"] if mine else None), now=now_ms())
    finally:
        conn.close()


@app.post("/api/match")
def create_match():
    """방 만들기. 이미 진행 중인 방이 있으면 그 방으로 돌려보낸다(새로고침 대비)."""
    user = me_id()
    name = clean_name(body_json().get("name"), 1)
    conn = connect()
    try:
        active = active_match(conn, user)
        if active is not None:
            conn.execute("UPDATE players SET name=?, updated_at=? WHERE code=? AND user=?",
                         (name, time.time(), active["code"], user))
            conn.commit()
            return state_payload(conn, active["code"], user)
        code = new_code(conn)
        seed = random.randrange(1, 2 ** 31)
        conn.execute("INSERT INTO matches(code, created_at, status, seed) VALUES(?,?,?,?)",
                     (code, time.time(), "waiting", seed))
        conn.execute("INSERT INTO players(code, slot, user, name, ready, updated_at) VALUES(?,1,?,?,0,?)",
                     (code, user, name, time.time()))
        conn.commit()
        return state_payload(conn, code, user)
    finally:
        conn.close()


@app.post("/api/match/<code>/join")
def join_match(code: str):
    """코드로 참가. 이미 이 방의 참가자면 그 자리로 다시 들어온다."""
    user = me_id()
    code = (code or "").strip().upper()[:CODE_LEN]
    conn = connect()
    try:
        m = conn.execute("SELECT * FROM matches WHERE code=?", (code,)).fetchone()
        if m is None:
            return jsonify(ok=False, error="no_such_room"), 404
        mine = conn.execute("SELECT * FROM players WHERE code=? AND user=?", (code, user)).fetchone()
        if mine is None:
            if m["status"] == "finished":
                return jsonify(ok=False, error="room_over"), 409
            taken = {row["slot"] for row in conn.execute(
                "SELECT slot FROM players WHERE code=?", (code,)).fetchall()}
            seat = 1 if 1 not in taken else (2 if 2 not in taken else 0)
            if not seat:
                return jsonify(ok=False, error="room_full"), 409
            name = clean_name(body_json().get("name"), seat)
            conn.execute(
                "INSERT INTO players(code, slot, user, name, ready, updated_at) VALUES(?,?,?,?,0,?)",
                (code, seat, user, name, time.time()),
            )
            conn.commit()
        else:
            conn.execute("UPDATE players SET updated_at=?, left_game=0 WHERE code=? AND user=?",
                         (time.time(), code, user))
            conn.commit()
        return state_payload(conn, code, user)
    finally:
        conn.close()


@app.get("/api/match/<code>")
def get_match(code: str):
    code = (code or "").strip().upper()
    conn = connect()
    try:
        return state_payload(conn, code, me_id())
    finally:
        conn.close()


@app.post("/api/match/<code>/ready")
def ready_match(code: str):
    """준비 / 준비 취소. 두 사람 모두 준비되면 서버 시각으로 3·2·1을 시작한다."""
    user = me_id()
    code = (code or "").strip().upper()
    conn = connect()
    try:
        m = conn.execute("SELECT * FROM matches WHERE code=?", (code,)).fetchone()
        if m is None:
            return jsonify(ok=False, error="no_such_room"), 404
        mine = conn.execute("SELECT * FROM players WHERE code=? AND user=?", (code, user)).fetchone()
        if mine is None:
            return jsonify(ok=False, error="not_in_room"), 403
        if m["status"] == "finished":
            return jsonify(ok=False, error="room_over"), 409
        want = 1 if body_json().get("ready", True) else 0
        conn.execute("UPDATE players SET ready=?, updated_at=? WHERE code=? AND user=?",
                     (want, time.time(), code, user))
        both = conn.execute(
            "SELECT COUNT(*) AS n FROM players WHERE code=? AND ready=1", (code,)
        ).fetchone()["n"]
        seats = conn.execute("SELECT COUNT(*) AS n FROM players WHERE code=?", (code,)).fetchone()["n"]
        now = time.time()
        if both >= 2 and seats >= 2:
            start_at = now + COUNTDOWN_MS / 1000.0
            conn.execute("UPDATE matches SET status='countdown', start_at=?, winner=NULL, finished_at=NULL WHERE code=?",
                         (start_at, code))
            conn.execute(
                "UPDATE players SET board='', score=0, sent=0, consumed=0, dead=0, left_game=0, updated_at=? "
                "WHERE code=?", (now, code),
            )
        else:
            conn.execute("UPDATE matches SET status='waiting', start_at=NULL WHERE code=?", (code,))
        conn.commit()
        return state_payload(conn, code, user)
    finally:
        conn.close()


@app.post("/api/match/<code>/sync")
def sync_match(code: str):
    """내 보드 스냅샷 · 점수 · 보낸 방해 · 받은 방해 · 탈락/보드 클리어를 올리고 상대 것을 받아 온다."""
    user = me_id()
    code = (code or "").strip().upper()
    data = body_json()
    board = data.get("board", "")
    if not valid_board(board):
        return jsonify(ok=False, error="bad_board"), 400
    conn = connect()
    try:
        m = conn.execute("SELECT * FROM matches WHERE code=?", (code,)).fetchone()
        if m is None:
            return jsonify(ok=False, error="no_such_room"), 404
        mine = conn.execute("SELECT * FROM players WHERE code=? AND user=?", (code, user)).fetchone()
        if mine is None:
            return jsonify(ok=False, error="not_in_room"), 403

        name = clean_name(data.get("name", mine["name"]), mine["slot"])
        # 시작 시각을 넘겼으면 이 시점부터 playing
        promote = (m["status"] == "countdown" and m["start_at"] and time.time() >= m["start_at"])
        conn.execute(
            "UPDATE players SET board=?, score=?, sent=?, consumed=?, dead=?, name=?, updated_at=? "
            "WHERE code=? AND user=?",
            (
                board,
                clamp_int(data.get("score")),
                clamp_int(data.get("sent")),
                clamp_int(data.get("consumed")),
                1 if data.get("dead") else 0,
                name,
                time.time(),
                code,
                user,
            ),
        )
        # 내가 죽었으면 이 방은 끝난다 — 상대가 이긴다. 내 보드를 모두 비웠으면 내가 이긴다.
        seats = conn.execute("SELECT COUNT(*) AS n FROM players WHERE code=?", (code,)).fetchone()["n"]
        if m["status"] in ("countdown", "playing") and (data.get("dead") or data.get("cleared")):
            if data.get("dead"):
                winner = 3 - mine["slot"] if seats >= 2 else 0
            else:
                winner = mine["slot"] if seats >= 2 else 0
            conn.execute("UPDATE matches SET status='finished', winner=?, finished_at=? WHERE code=?",
                         (winner, time.time(), code))
        elif promote:
            conn.execute("UPDATE matches SET status='playing' WHERE code=?", (code,))
        conn.commit()
        return state_payload(conn, code, user)
    finally:
        conn.close()


@app.post("/api/match/<code>/leave")
def leave_match(code: str):
    """나가기. 진행 중이었다면 남은 사람이 이긴다."""
    user = me_id()
    code = (code or "").strip().upper()
    conn = connect()
    try:
        m = conn.execute("SELECT * FROM matches WHERE code=?", (code,)).fetchone()
        if m is None:
            return jsonify(ok=False, error="no_such_room"), 404
        mine = conn.execute("SELECT * FROM players WHERE code=? AND user=?", (code, user)).fetchone()
        if mine is None:
            return jsonify(ok=False, error="not_in_room"), 403
        conn.execute("UPDATE players SET left_game=1, ready=0, updated_at=? WHERE code=? AND user=?",
                     (time.time(), code, user))
        seats = conn.execute("SELECT COUNT(*) AS n FROM players WHERE code=?", (code,)).fetchone()["n"]
        if m["status"] in ("countdown", "playing"):
            conn.execute("UPDATE matches SET status='finished', winner=?, finished_at=? WHERE code=?",
                         (3 - mine["slot"] if seats >= 2 else 0, time.time(), code))
        elif m["status"] == "waiting":
            # 아직 시작 전이면 자리를 비워 준다(혼자 남은 방은 없앤다)
            conn.execute("DELETE FROM players WHERE code=? AND user=?", (code, user))
            left = conn.execute("SELECT COUNT(*) AS n FROM players WHERE code=?", (code,)).fetchone()["n"]
            if left == 0:
                conn.execute("DELETE FROM matches WHERE code=?", (code,))
                conn.commit()
                return jsonify(ok=True, closed=True)
        conn.commit()
        return jsonify(ok=True)
    finally:
        conn.close()


@app.post("/api/match/<code>/rematch")
def rematch(code: str):
    """같은 방에서 한 판 더 — 보드를 비우고 다시 준비 상태로."""
    user = me_id()
    code = (code or "").strip().upper()
    conn = connect()
    try:
        mine = conn.execute("SELECT * FROM players WHERE code=? AND user=?", (code, user)).fetchone()
        if mine is None:
            return jsonify(ok=False, error="not_in_room"), 403
        conn.execute(
            "UPDATE players SET ready=0, board='', score=0, sent=0, consumed=0, dead=0, left_game=0, updated_at=? "
            "WHERE code=?", (time.time(), code),
        )
        conn.execute("UPDATE matches SET status='waiting', start_at=NULL, winner=NULL, finished_at=NULL, seed=? "
                     "WHERE code=?", (random.randrange(1, 2 ** 31), code))
        conn.commit()
        return state_payload(conn, code, user)
    finally:
        conn.close()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8765, debug=True)
