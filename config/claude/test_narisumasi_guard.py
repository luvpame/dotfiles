import json
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "hooks/narisumasi-guard.py"
SKILL = Path(__file__).resolve().parents[1] / "agents/skills/narisumasi/SKILL.md"
SLACK = "mcp__claude_ai_Slack__slack_send_message"


class NarisumasiGuardTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        installed = self.home / ".claude/skills/narisumasi"
        installed.mkdir(parents=True)
        (installed / "SKILL.md").write_text(SKILL.read_text())
        self.transcript = self.home / "transcript.jsonl"
        self.transcript.write_text("")

    def load_skill(self):
        block = {"type": "tool_use", "name": "Skill", "input": {"skill": "narisumasi"}}
        self.transcript.write_text(json.dumps({"message": {"role": "assistant", "content": [block]}}) + "\n")

    def user_says(self, text):
        with self.transcript.open("a") as f:
            f.write(json.dumps({"message": {"role": "user", "content": text}}) + "\n")

    def decision(self, tool_name, tool_input):
        hook = {"tool_name": tool_name, "tool_input": tool_input, "transcript_path": str(self.transcript), "cwd": str(self.home)}
        result = subprocess.run(
            ["python3", str(HOOK)], input=json.dumps(hook), capture_output=True, text=True,
            env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"}, check=True,
        )
        return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if result.stdout else None

    def test_post_is_stopped_until_the_skill_is_loaded(self):
        message = {"channel_id": "C1", "message": "対応しました！"}
        self.assertIn("narisumasi を読み込み", self.decision(SLACK, message))
        self.load_skill()
        self.assertIsNone(self.decision(SLACK, message))

    def test_post_in_his_voice_passes(self):
        self.load_skill()
        for message in (
            "@reviewer\nPR 作ったのでお手隙でレビューお願いします！！",
            "【件名】\n■ 背景\n• 現在は調査系のタスクが多い。\n\n確認いただきたいです！",
            "キリがいいな",
        ):
            self.assertIsNone(self.decision(SLACK, {"channel_id": "C1", "message": message}))

    def test_stiff_wording_is_stopped_with_the_reason(self):
        self.load_skill()
        cases = {
            "PR を作成いたしました。ご確認のほどよろしくお願いいたします。": "いたしました",
            "確認しました。問題ありませんでした。": "「。」",
            "**結論** 問題なし": "太字",
            "私の方で対応します！": "自分",
        }
        for message, reason in cases.items():
            self.assertIn(reason, self.decision(SLACK, {"channel_id": "C1", "message": message}))

    def test_github_comment_is_checked_including_body_file(self):
        self.load_skill()
        (self.home / "body.md").write_text("修正いたしました。")
        self.assertIn("いたしました", self.decision("Bash", {"command": "gh pr comment 1 --body-file body.md"}))
        self.assertIn("「。」", self.decision("Bash", {"command": "gh pr review 1 --approve --body '確認しました。'"}))
        self.assertIsNone(self.decision("Bash", {"command": "gh pr review 1 --approve --body 'LGTM!!'"}))
        reply = "gh api repos/o/r/pulls/1/comments/2/replies -f body='確認しました。'"
        self.assertIn("「。」", self.decision("Bash", {"command": reply}))

    def test_text_the_user_dictated_passes_as_is(self):
        self.load_skill()
        message = {"channel_id": "C1", "message": "本日はお休みをいただきます。\nよろしくお願いいたします。"}
        self.assertIn("いたします", self.decision(SLACK, message))
        self.user_says("これをそのまま送って:\n本日はお休みをいただきます。\nよろしくお願いいたします。")
        self.assertIsNone(self.decision(SLACK, message))

    def test_review_under_the_claude_badge_keeps_its_own_format(self):
        self.load_skill()
        body = "![reviewed by Claude](https://img.shields.io/badge/reviewed_by-Claude-D97757)\n\n境界値の検査が抜けています。"
        (self.home / "review.md").write_text(body)
        self.assertIsNone(self.decision("Bash", {"command": "gh pr review 1 --comment --body-file review.md"}))

    def test_other_commands_and_reports_are_left_alone(self):
        for command in ("gh pr view 1 --json body", "git commit -m '修正いたしました。'", "gh pr create --body '私の変更。'"):
            self.assertIsNone(self.decision("Bash", {"command": command}))
        self.assertIsNone(self.decision("Write", {"file_path": "a.md", "content": "修正いたしました。"}))
        self.load_skill()
        report = "## 動作確認\n\n| 確認項目 | 結果 |\n| --- | --- |\n| 表示される。 | OK |\n\n確認しました。"
        self.assertIsNone(self.decision("Bash", {"command": f"gh pr comment 1 --body '{report}'"}))

    def test_post_passes_when_the_skill_is_not_installed(self):
        (self.home / ".claude/skills/narisumasi/SKILL.md").unlink()
        self.assertIsNone(self.decision(SLACK, {"channel_id": "C1", "message": "確認いたしました。"}))


if __name__ == "__main__":
    unittest.main()
