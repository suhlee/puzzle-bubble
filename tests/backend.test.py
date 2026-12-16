#!/usr/bin/env python3
"""퍼즐 버블 대전 API 테스트 (app.py).

Flask 테스트 클라이언트로 실제 라우트를 두드린다 — 방 생성 · 코드 참가 · 준비 ·
3·2·1 동시 출발 · 스냅샷 동기화 · 방해 전달 · 승패 판정 · 나가기.

사용법:  python3 tests/backend.test.py
        (tests/run.py 가 임시 DATA_DIR 로 이 파일을 돌린다)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# app.py 는 DATA_DIR 를 import 시점에 읽는다 — 모듈을 올리기 전에 임시 폴더로 바꿔 둔다
_TMP = tempfile.mkdtemp(prefix="pb-test-")
os.environ["DATA_DIR"] = _TMP

import app as backend  # noqa: E402


def board_with(bottom_row: int = 0) -> str:
    """마지막 줄에만 방울이 있는 보드 문자열."""
    rows = []
    for r in range(14):
        rows.append("11112222"[: 8 if r % 2 == 0 else 7] if r == bottom_row else
                    ("0" * (8 if r % 2 == 0 else 7)))
    return "/".join(rows)


class VsApiTest(unittest.TestCase):
    def setUp(self):
        self.c = backend.app.test_client()
        self.dir = tempfile.mkdtemp(prefix="pb-db-")
        backend.DATA_DIR = self.dir
        backend.DB_PATH = os.path.join(self.dir, "matches.db")

    # ---------------------------------------------------------- 도우미
    def call(self, method, path, user=None, data=None):
        headers = {"X-User": user} if user else {}
        if method == "GET":
            res = self.c.get(path, headers=headers)
        else:
            res = self.c.post(path, headers=headers, json=data or {})
        return res.status_code, res.get_json()

    def create(self, user="u1", name="수형"):
        code, body = self.call("POST", "/api/match", user, {"name": name})
        self.assertEqual(code, 200, body)
        return body

    def join(self, code, user="u2", name="소희"):
        return self.call("POST", f"/api/match/{code}/join", user, {"name": name})

    def ready(self, code, user):
        return self.call("POST", f"/api/match/{code}/ready", user, {"ready": True})

    def sync(self, code, user, **kw):
        body = {"board": "", "score": 0, "sent": 0, "consumed": 0, "dead": 0, "name": ""}
        body.update(kw)
        return self.call("POST", f"/api/match/{code}/sync", user, body)

    def start_pair(self):
        """두 사람이 준비를 마쳐 countdown 까지 간 방을 만든다."""
        m = self.create()
        code = m["code"]
        self.join(code)
        self.ready(code, "u1")
        code2, st = self.ready(code, "u2")
        self.assertEqual(code2, 200, st)
        return code, st

    # ---------------------------------------------------------- 기본
    def test_load_is_static_and_has_no_user_data(self):
        a = self.call("GET", "/api/load")
        b = self.call("GET", "/api/load")
        self.assertEqual(a[0], 200)
        self.assertEqual(a[1], b[1], "load 는 매번 같은 답이어야 한다")
        self.assertEqual(a[1]["game"], "puzzle-bubble")
        self.assertNotIn("now", a[1], "매번 달라지는 값을 load 에 넣지 않는다")

    def test_create_room_and_seat(self):
        body = self.create()
        self.assertTrue(body["ok"])
        self.assertEqual(len(body["code"]), 5)
        self.assertEqual(body["you"]["slot"], 1)
        self.assertEqual(body["you"]["name"], "수형")
        self.assertEqual(body["status"], "waiting")
        self.assertFalse(body["foe"]["joined"])
        self.assertGreater(body["seed"], 0, "같은 시작 보드를 만들 시드가 있어야 한다")

    def test_create_again_returns_same_room(self):
        first = self.create()
        again = self.create()
        self.assertEqual(first["code"], again["code"], "이미 방이 있으면 같은 방으로 돌아간다")

    def test_join_second_player(self):
        code = self.create()["code"]
        status, body = self.join(code)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["you"]["slot"], 2)
        self.assertTrue(body["foe"]["joined"])
        self.assertEqual(body["foe"]["name"], "수형")
        # 코드는 대소문자를 가리지 않는다
        status2, _ = self.join(code.lower(), user="u9")
        self.assertEqual(status2, 409, "이미 두 명이면 세 번째는 들어올 수 없다")

    def test_join_unknown_code(self):
        status, body = self.join("ZZZZZ")
        self.assertEqual(status, 404)
        self.assertEqual(body["error"], "no_such_room")

    def test_outsider_cannot_read_or_change_room(self):
        code = self.create()["code"]
        status, body = self.call("GET", f"/api/match/{code}", "intruder")
        self.assertEqual(status, 403)
        status2, _ = self.call("POST", f"/api/match/{code}/sync", "intruder",
                               {"board": "", "score": 0, "sent": 0, "consumed": 0})
        self.assertEqual(status2, 403)

    def test_lobby_lists_waiting_rooms(self):
        code = self.create()["code"]
        status, body = self.call("GET", "/api/lobby", "u2")
        self.assertEqual(status, 200)
        codes = [r["code"] for r in body["rooms"]]
        self.assertIn(code, codes)
        self.assertIsNone(body["mine"], "아직 들어가지 않은 방은 mine 이 아니다")
        _, mine = self.call("GET", "/api/lobby", "u1")
        self.assertEqual(mine["mine"], code)

    def test_full_room_leaves_lobby(self):
        code = self.create()["code"]
        self.join(code)
        _, body = self.call("GET", "/api/lobby", "u3")
        self.assertNotIn(code, [r["code"] for r in body["rooms"]], "두 명이 찬 방은 목록에 없다")

    # ---------------------------------------------------------- 준비 · 동시 출발
    def test_both_ready_starts_countdown(self):
        code = self.create()["code"]
        self.join(code)
        _, one = self.ready(code, "u1")
        self.assertEqual(one["status"], "waiting", "한 명만 준비하면 아직 대기")
        self.assertTrue(one["you"]["ready"])
        _, both = self.ready(code, "u2")
        self.assertEqual(both["status"], "countdown")
        self.assertGreater(both["start_ms"], both["now"], "시작 시각은 미래(서버 시각 기준)")
        gap = both["start_ms"] - both["now"]
        self.assertLessEqual(gap, backend.COUNTDOWN_MS + 60)
        self.assertGreater(gap, backend.COUNTDOWN_MS - 1500)
        # 양쪽이 같은 시작 시각을 본다(동시 출발)
        _, other = self.call("GET", f"/api/match/{code}", "u1")
        self.assertEqual(other["start_ms"], both["start_ms"])

    def test_unready_returns_to_waiting(self):
        code, _ = self.start_pair()
        _, body = self.call("POST", f"/api/match/{code}/ready", "u2", {"ready": False})
        self.assertEqual(body["status"], "waiting")

    def test_countdown_becomes_playing_after_start_time(self):
        code, st = self.start_pair()
        # 서버 시각을 시작 시각 너머로 밀어 놓고 다시 본다
        import time as _t
        real = _t.time
        try:
            _t.time = lambda: real() + (backend.COUNTDOWN_MS / 1000.0) + 1
            _, later = self.call("GET", f"/api/match/{code}", "u1")
        finally:
            _t.time = real
        self.assertEqual(later["status"], "playing", "3·2·1 이 지나면 playing")

    # ---------------------------------------------------------- 동기화 · 방해
    def test_sync_stores_snapshot_for_opponent(self):
        code, _ = self.start_pair()
        board = board_with(3)
        self.sync(code, "u1", board=board, score=1200)
        _, seen = self.call("GET", f"/api/match/{code}", "u2")
        self.assertTrue(seen["foe"]["joined"])
        self.assertEqual(seen["foe"]["board"], board)
        self.assertEqual(seen["foe"]["score"], 1200)
        self.assertGreater(seen["foe"]["danger"], 0)

    def test_garbage_pending_counts_down_with_consumed(self):
        code, _ = self.start_pair()
        self.sync(code, "u1", sent=8)
        _, mine = self.call("GET", f"/api/match/{code}", "u2")
        self.assertEqual(mine["incoming"], 8, "상대가 보낸 8개가 모두 대기")
        self.sync(code, "u2", consumed=6)
        _, mine2 = self.call("GET", f"/api/match/{code}", "u2")
        self.assertEqual(mine2["incoming"], 2, "한 줄(6개)을 받으면 2개만 남는다")
        _, sender = self.call("GET", f"/api/match/{code}", "u1")
        self.assertEqual(sender["to_foe"], 2)

    def test_attack_only_counts_big_combos(self):
        # 방해 규칙 자체는 JS(core)와 같은 값을 쓴다 — 서버는 개수만 나른다
        self.assertEqual(backend.clamp_int(-5), 0)
        self.assertEqual(backend.clamp_int(4), 4)

    def test_bad_board_rejected(self):
        code, _ = self.start_pair()
        status, body = self.sync(code, "u1", board="9" * 400)
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "bad_board")

    def test_short_board_accepted(self):
        code, _ = self.start_pair()
        status, _ = self.sync(code, "u1", board="11111111")
        self.assertEqual(status, 200)

    # ---------------------------------------------------------- 승패
    def test_death_ends_match_and_opponent_wins(self):
        code, _ = self.start_pair()
        self.sync(code, "u1", dead=1, score=300)
        _, st = self.call("GET", f"/api/match/{code}", "u2")
        self.assertEqual(st["status"], "finished")
        self.assertEqual(st["winner"], 2, "죽은 쪽(1P)이 아니라 상대가 이긴다")
        self.assertTrue(st["foe"]["dead"])
        _, me = self.call("GET", f"/api/match/{code}", "u1")
        self.assertEqual(me["winner"], 2)

    def test_clearing_board_ends_match_and_owner_wins(self):
        code, _ = self.start_pair()
        self.sync(code, "u1", board="0" * 8, cleared=1, score=700)
        _, st = self.call("GET", f"/api/match/{code}", "u2")
        self.assertEqual(st["status"], "finished")
        self.assertEqual(st["winner"], 1, "보드를 모두 비운 쪽이 이긴다")
        _, me = self.call("GET", f"/api/match/{code}", "u1")
        self.assertEqual(me["winner"], 1)

    def test_cleared_sync_does_not_override_dead_winner(self):
        code, _ = self.start_pair()
        self.sync(code, "u1", dead=1)
        _, st = self.sync(code, "u2", board="0" * 8, cleared=1)
        self.assertEqual(st["status"], "finished")
        self.assertEqual(st["winner"], 2, "이미 죽어서 끝난 판은 그대로 둔다")

    def test_leaving_mid_game_gives_win_to_other(self):
        code, _ = self.start_pair()
        self.call("POST", f"/api/match/{code}/leave", "u1", {})
        _, st = self.call("GET", f"/api/match/{code}", "u2")
        self.assertEqual(st["status"], "finished")
        self.assertEqual(st["winner"], 2)

    def test_leaving_waiting_room_frees_seat(self):
        code = self.create()["code"]
        self.join(code, user="u2")
        self.call("POST", f"/api/match/{code}/leave", "u1", {})
        status, body = self.join(code, user="u3")
        self.assertEqual(status, 200, "방장이 나간 방에는 다시 들어갈 수 있다")
        self.assertEqual(body["you"]["slot"], 1, "비어 있는 자리(1P)로 들어간다")
        self.assertEqual(body["foe"]["name"], "소희")

    def test_empty_waiting_room_disappears(self):
        code = self.create()["code"]
        self.call("POST", f"/api/match/{code}/leave", "u1", {})
        status, body = self.join(code, user="u2")
        self.assertEqual(status, 404, "혼자 있던 방은 사라진다")

    def test_rematch_resets_scores_and_ready(self):
        code, _ = self.start_pair()
        self.sync(code, "u1", dead=1, score=900)
        self.call("POST", f"/api/match/{code}/rematch", "u2", {})
        _, st = self.call("GET", f"/api/match/{code}", "u1")
        self.assertEqual(st["status"], "waiting")
        self.assertEqual(st["you"]["score"], 0)
        self.assertFalse(st["you"]["ready"])
        self.assertFalse(st["foe"]["dead"])

    def test_sync_after_finish_keeps_result(self):
        code, _ = self.start_pair()
        self.sync(code, "u1", dead=1)
        _, st = self.sync(code, "u2", score=100)
        self.assertEqual(st["status"], "finished")
        self.assertEqual(st["winner"], 2)

    def test_state_reports_quiet_player_as_stale(self):
        code, _ = self.start_pair()
        self.sync(code, "u1", board=board_with(2))
        # u1 의 마지막 소식을 아주 오래 전으로 밀어 둔다
        conn = backend.connect()
        conn.execute("UPDATE players SET updated_at=? WHERE code=? AND slot=1",
                     (0, code))
        conn.commit()
        conn.close()
        _, st = self.call("GET", f"/api/match/{code}", "u2")
        self.assertTrue(st["foe"]["stale"], "12초 넘게 소식이 없으면 알린다")


if __name__ == "__main__":
    unittest.main(verbosity=2)
