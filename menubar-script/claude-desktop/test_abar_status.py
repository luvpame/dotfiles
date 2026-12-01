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

    def test_collect_groups_scheduled_runs_to_latest_session(self):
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

            self.assertEqual(1, len(sessions))
            self.assertEqual("review", sessions[0].state)
            self.assertEqual("hourly-task", sessions[0].title)

    def test_render_prioritizes_attention_states_over_done_count(self):
        sessions = [
            abar_status.SessionStatus("1", "running task", "active", "", 1),
            abar_status.SessionStatus("2", "finished task", "done", "done", 1),
        ]

        output = abar_status.render_xbar(sessions)
        header = output.splitlines()[0]

        self.assertIn("●1", header)
        self.assertNotIn("✓", header)
        self.assertIn("running task", output)
        self.assertIn("finished task", output)


if __name__ == "__main__":
    unittest.main()
