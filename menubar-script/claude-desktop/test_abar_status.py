import importlib.util
import json
import os
import tempfile
import time
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).with_name("abar-status.py")
spec = importlib.util.spec_from_file_location("abar_status", MODULE_PATH)
abar_status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(abar_status)




def varint(value):
    encoded = bytearray()
    while value >= 0x80:
        encoded.append((value & 0x7F) | 0x80)
        value >>= 7
    encoded.append(value)
    return bytes(encoded)


def v8_string(value):
    raw = value.encode("latin1")
    return b'"' + varint(len(raw)) + raw


def v8_object(pairs):
    encoded = bytearray(b"o")
    for key, value in pairs:
        encoded.extend(v8_string(key))
        encoded.extend(value)
    encoded.extend(b"{")
    encoded.extend(varint(len(pairs)))
    return bytes(encoded)


def v8_dense_array(values):
    encoded = bytearray(b"A")
    encoded.extend(varint(len(values)))
    for value in values:
        encoded.extend(value)
    encoded.extend(b"$")
    encoded.extend(varint(0))
    encoded.extend(varint(len(values)))
    return bytes(encoded)


def snappy_literals(data):
    encoded = bytearray(varint(len(data)))
    for offset in range(0, len(data), 60):
        chunk = data[offset : offset + 60]
        encoded.append(((len(chunk) - 1) << 2) | 0)
        encoded.extend(chunk)
    return bytes(encoded)


def jsonl_line(value):
    return json.dumps(value, separators=(",", ":")).encode()


class AbarStatusTest(unittest.TestCase):
    def test_project_dir_name_matches_claude_project_encoding(self):
        self.assertEqual(
            "-Users-nasuno-ayumu-dev-github-com-local-smartcamp-log",
            abar_status.project_dir_name(
                "/Users/nasuno.ayumu/dev/github.com/local/smartcamp-log"
            ),
        )

    def test_transcript_end_turn_is_idle(self):
        lines = [jsonl_line({"type": "assistant", "message": {"stop_reason": "end_turn"}})]

        self.assertEqual("idle", abar_status.transcript_activity(lines))

    def test_transcript_tool_use_is_active(self):
        lines = [jsonl_line({"type": "assistant", "message": {"stop_reason": "tool_use"}})]

        self.assertEqual("active", abar_status.transcript_activity(lines))

    def test_transcript_user_message_is_active(self):
        lines = [jsonl_line({"type": "user", "message": {"content": "continue"}})]

        self.assertEqual("active", abar_status.transcript_activity(lines))

    def test_transcript_api_error_is_error(self):
        lines = [jsonl_line({"type": "system", "subtype": "api_error"})]

        self.assertEqual("error", abar_status.transcript_activity(lines))

    def test_tail_lines_are_newest_first(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.jsonl"
            path.write_bytes(
                b'{"type":"assistant","stop_reason":"end_turn"}\n'
                b'{"type":"system","subtype":"stop_hook_summary"}\n'
            )

            lines = abar_status.read_tail_lines(path)

        self.assertGreaterEqual(len(lines), 2)
        self.assertIn(b"stop_hook_summary", lines[0])
        self.assertEqual("idle", abar_status.transcript_activity(lines))

    def test_focused_review_is_done(self):
        now = time.time()
        metadata = {
            "sessionId": "local_test",
            "title": "reviewed task",
            "postTurnSummary": {
                "status_category": "review_ready",
                "status_detail": "ready",
            },
            "lastFocusedAt": int((now - 10) * 1000),
            "lastTurnEdgeAt": int((now - 20) * 1000),
            "lastActivityAt": int((now - 20) * 1000),
        }

        status = abar_status.classify_session(metadata, None, now)

        self.assertEqual("done", status.state)

    def test_focused_completion_is_read(self):
        now = time.time()
        metadata = {
            "sessionId": "local_test",
            "title": "finished task",
            "postTurnSummary": {
                "status_category": "completed",
                "status_detail": "done",
            },
            "lastFocusedAt": int((now - 10) * 1000),
            "lastTurnEdgeAt": int((now - 20) * 1000),
            "lastActivityAt": int((now - 20) * 1000),
        }

        status = abar_status.classify_session(metadata, None, now)

        self.assertEqual("done", status.state)
        self.assertTrue(status.read)

        metadata["lastFocusedAt"] = int((now - 30) * 1000)
        status = abar_status.classify_session(metadata, None, now)

        self.assertFalse(status.read)

    def test_collect_excludes_scheduled_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            session_dir = root / "sessions" / "account" / "org"
            transcript_dir = root / "transcripts" / "-tmp-project"
            session_dir.mkdir(parents=True)
            transcript_dir.mkdir(parents=True)
            now = time.time()

            def write_run(name, updated_ms, category):
                cli_session_id = f"cli-{name}"
                metadata = {
                    "sessionId": f"local_{name}",
                    "title": "hourly-task",
                    "scheduledTaskId": "hourly-task",
                    "cliSessionId": cli_session_id,
                    "cwd": "/tmp/project",
                    "createdAt": updated_ms - 1000,
                    "lastActivityAt": updated_ms,
                    "lastTurnEdgeAt": updated_ms,
                    "completedTurns": 1,
                    "postTurnSummary": {
                        "status_category": category,
                        "status_detail": category,
                    },
                }
                session_path = session_dir / f"local_{name}.json"
                session_path.write_text(json.dumps(metadata), encoding="utf-8")
                transcript_path = transcript_dir / f"{cli_session_id}.jsonl"
                transcript_path.write_text(
                    '{"type":"system","subtype":"stop_hook_summary"}\n',
                    encoding="utf-8",
                )

            newest_ms = int((now - 60) * 1000)
            write_run("older", newest_ms - 3_600_000, "completed")
            write_run("newer", newest_ms, "review_ready")

            sessions = abar_status.collect_sessions(
                root / "sessions",
                root / "transcripts",
                now=now,
                cache_file=root / "cache.json",
            )

            self.assertEqual([], sessions)

    def test_project_name_prefers_git_common_dir(self):
        metadata = {
            "cwd": "/tmp/worktree-branch",
            "gitAnchors": [
                {
                    "gitRoot": "/tmp/worktree-branch",
                    "commonDir": "/tmp/project-main/.git",
                }
            ],
        }

        self.assertEqual("project-main", abar_status.project_name(metadata))

    def test_project_summary_extracts_desktop_project_names_and_threads(self):
        value = {
            "clientState": {
                "queries": [
                    {
                        "queryKey": [(0, "cc-project-channels"), (1, "org")],
                        "state": {
                            "data": [
                                {"id": "chan_review", "name": "PR Review"},
                                {"id": "chan_migration", "name": "口コミ移行PJ"},
                            ]
                        },
                    }
                ]
            },
            "conversationUuid": "project:chan_migration",
            "tree": {
                "chat": {
                    "rows": [
                        {
                            "id": "row-1",
                            "has_thread": True,
                            "in_timeline": True,
                            "created_at": "2026-12-01T10:00:00Z",
                            "thread_status": "idle",
                            "thread_any_session_working": True,
                            "thread_preview": "working on migration",
                            "has_unread": False,
                            "bound_sessions": [
                                (
                                    0,
                                    {
                                        "id": "cse_1",
                                        "status_bucket": "completed",
                                        "title": "移行バッチを直す",
                                    },
                                )
                            ],
                        }
                    ]
                }
            },
        }

        summary = abar_status.extract_indexeddb_summary(value)
        row = summary["transcripts"]["chan_migration"][0]
        status = abar_status.project_row_status("chan_migration", "口コミ移行PJ", row)

        self.assertEqual("口コミ移行PJ", summary["projects"]["chan_migration"])
        self.assertEqual("active", status.state)
        self.assertEqual("移行バッチを直す", status.title)
        self.assertTrue(status.read)

    def test_project_thread_state_maps_blocked_and_resolved(self):
        row = {
            "thread_status": "idle",
            "working": False,
            "bound_sessions": [{"status_bucket": "blocked"}],
        }
        self.assertEqual("blocked", abar_status.project_thread_state(row))

        row["thread_status"] = "resolved"
        self.assertEqual("done", abar_status.project_thread_state(row))

    def test_compressed_indexeddb_record_yields_project_transcript(self):
        row = v8_object(
            [
                ("id", v8_string("row-1")),
                ("has_thread", b"T"),
                ("thread_status", v8_string("idle")),
                ("thread_any_session_working", b"T"),
            ]
        )
        rows = v8_dense_array([row])
        chat = v8_object([("rows", rows)])
        tree = v8_object([("chat", chat)])
        transcript = v8_object(
            [
                ("conversationUuid", v8_string("project:chan_test")),
                ("tree", tree),
            ]
        )
        serialized = b"\xff\x10" + transcript
        payload = b"\xff\x15\xfe" + (b"\x00" * 12) + serialized
        record = b"prefix" + snappy_literals(payload)

        values = abar_status.values_from_serialized_record(record)

        self.assertTrue(
            any(
                value.get("conversationUuid") == "project:chan_test"
                and value["tree"]["chat"]["rows"][0]["thread_any_session_working"] is True
                for value in values
            )
        )

    def test_render_lists_project_states_in_header(self):
        sessions = [
            abar_status.SessionStatus(
                session_id="1",
                project="PR Review",
                title="finished task",
                state="done",
                detail="done",
                updated_ms=1,
            ),
            abar_status.SessionStatus(
                session_id="2",
                project="口コミ移行PJ",
                title="waiting task",
                state="blocked",
                detail="waiting",
                updated_ms=2,
            ),
        ]

        output = abar_status.render_xbar(sessions)
        header = output.splitlines()[0]

        self.assertIn("\uec82", header)
        self.assertIn("口コミ移行PJ: 指示待ち", header)
        self.assertIn("PR Review: 完了", header)
        self.assertLess(header.index("口コミ移行PJ"), header.index("PR Review"))
        self.assertIn(" │ ", header)
        self.assertIn("color=#D97757", header)
        self.assertIn("finished task", output)
        self.assertIn("waiting task", output)

    def test_render_keeps_attention_states_in_header(self):
        sessions = [
            abar_status.SessionStatus(
                session_id=state,
                project=f"{state} project",
                title=f"{state} task",
                state=state,
                detail=state,
                updated_ms=1,
            )
            for state in ("error", "review")
        ]

        header = abar_status.render_xbar(sessions).splitlines()[0]

        self.assertIn("error project: エラー", header)
        self.assertIn("review project: レビュー", header)

    def test_render_hides_inactive_projects_from_header_only(self):
        sessions = [
            abar_status.SessionStatus(
                session_id="1",
                project="Active Project",
                title="running task",
                state="active",
                detail="running",
                updated_ms=2,
            ),
            abar_status.SessionStatus(
                session_id="2",
                project="Waiting Project",
                title="waiting task",
                state="blocked",
                detail="waiting",
                updated_ms=1,
            ),
        ]

        output = abar_status.render_xbar(sessions)
        header = output.splitlines()[0]

        self.assertIn("Waiting Project: 指示待ち", header)
        self.assertNotIn("Active Project", header)
        self.assertIn("running task", output)

    def test_render_hides_read_done_and_empty_when_nothing_is_visible(self):
        sessions = [
            abar_status.SessionStatus(
                session_id="1",
                project="Read Project",
                title="read task",
                state="done",
                detail="done",
                updated_ms=1,
                read=True,
            )
        ]

        self.assertEqual("", abar_status.render_xbar(sessions))

    def test_project_row_read_comes_from_has_unread(self):
        row = {
            "thread_status": "idle",
            "has_unread": False,
            "bound_sessions": [{"status_bucket": "completed"}],
        }

        self.assertTrue(
            abar_status.project_row_status("chan_test", "Project", row).read
        )

        row["has_unread"] = True
        self.assertFalse(
            abar_status.project_row_status("chan_test", "Project", row).read
        )


if __name__ == "__main__":
    unittest.main()
