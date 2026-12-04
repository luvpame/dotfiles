#!/usr/bin/env python3
# PreToolUse hook: artifact の作業を始めたら tsuzuri と frontend-design を Claude 自身に読み込ませる。
# hook からは Skill ツールを呼べないので、未読なら呼び出しを一度止め、読み込んでから続けるよう返す。
# 書き始める前に読ませたいので、publish より先に呼ばれる guide でも止める。
import json
import sys

REQUIRED = ("tsuzuri", "frontend-design:frontend-design")

hook = json.load(sys.stdin)
used = set()
try:
    with open(hook["transcript_path"]) as f:
        for line in f:
            if '"Skill"' not in line and "<command-name>" not in line:
                continue
            message = json.loads(line).get("message") or {}
            content = message.get("content")
            if isinstance(content, str):
                content = [{"type": "text", "text": content}]
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_use" and block.get("name") == "Skill":
                    used.add((block.get("input") or {}).get("skill"))
                elif block.get("type") == "text" and message.get("role") == "user":
                    used.update(s for s in REQUIRED if f"<command-name>/{s}</command-name>" in block["text"])
except (KeyError, OSError):
    sys.exit(0)

missing = [s for s in REQUIRED if s not in used]
if not missing:
    sys.exit(0)

print(json.dumps({
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            "artifact の作業には次のスキルを使う。今すぐ Skill ツールで "
            + " と ".join(missing)
            + " を読み込み、その指示に従って本文とデザインを作ってから、この呼び出しをやり直す。"
            + "利用者への確認は要らない。"
        ),
    }
}, ensure_ascii=False))
