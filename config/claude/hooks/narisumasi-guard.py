#!/usr/bin/env python3
# PreToolUse hook: 本人名義で出す会話の投稿を narisumasi スキルの口調に揃えさせる。
# hook からは文章を書き直せないので、スキルを読んでいない投稿と、本人が書かない表現を含む投稿を止めて理由を返す。
# 表現の検査は本人の投稿をほぼ全件通す少数の規則に絞る。口調の細部はスキル側に任せ、ここでは決め打ちしない。
import json
import os
import re
import sys

SKILL = "narisumasi"
SKILL_FILE = f"{SKILL}/SKILL.md"
TEXT_KEYS = {"message", "body", "content", "text", "markdown"}
GH_POST = re.compile(
    r"\bgh\s+(?:pr\s+(?:comment|review)|issue\s+comment)\b"
    r"|\bgh\s+api\b[^\n]*/(?:comments|reviews|replies)\b[^\n]*(?:\s-[fF]\b|--field|--raw-field|--input|-X\s*P|--method\s+P)"
)
BODY_FILE = re.compile(r"(?:--body-file|--input|-F)[=\s]+(?!-)[\"']?([^\s\"']+)")
INLINE_BODY = re.compile(
    r"(?:--body|-b)[=\s]+([\"'])(?P<flag>.*?)\1"
    r"|(?:-[fF]|--field|--raw-field)\s+body=([\"']?)(?P<field>.*?)\3(?:\s|$)"
    r"|<<-?\s*['\"]?(\w+)['\"]?\n(?P<heredoc>.*?)\n\s*\5",
    re.S,
)
CLAUDE_REVIEW = "![reviewed by Claude]"

# 本人の投稿での出現率が 0.3% 以下で、AI の下書きには頻出する言い回し。
STIFF = (
    "いたします", "いたしました", "幸いです", "ご確認のほど", "恐れ入りますが", "かしこまりました",
    "何卒", "ございません", "お手数ですが", "お手数をおかけ", "いただけますと", "具体的には", "なお、",
)


def strings(value, key=None):
    if isinstance(value, str):
        return [value] if key in TEXT_KEYS else []
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in strings(v, k)]
    if isinstance(value, list):
        return [s for v in value for s in strings(v, key)]
    return []


def post(hook):
    """(投稿先, 本文, 本文を切り出せたか) を返す。会話の投稿でなければ None。"""
    name, args = hook.get("tool_name", ""), hook.get("tool_input") or {}
    if name.startswith("mcp__"):
        return ("slack" if "slack" in name.lower() else "other"), "\n".join(strings(args)), True
    if name != "Bash":
        return None
    command = args.get("command", "")
    if not GH_POST.search(command):
        return None
    bodies = [m.group("flag") or m.group("field") or m.group("heredoc") or "" for m in INLINE_BODY.finditer(command)]
    for path in BODY_FILE.findall(command):
        try:
            with open(os.path.join(hook.get("cwd", ""), path)) as f:
                bodies.append(f.read())
        except OSError:
            pass
    return ("github", "\n".join(bodies), True) if any(bodies) else ("github", command, False)


def blocks(transcript_path, needle):
    with open(transcript_path) as f:
        for line in f:
            if needle not in line:
                continue
            message = json.loads(line).get("message") or {}
            content = message.get("content")
            if isinstance(content, str):
                content = [{"type": "text", "text": content}]
            for block in content if isinstance(content, list) else []:
                yield message.get("role"), block


def loaded(transcript_path):
    for role, block in blocks(transcript_path, SKILL):
        args = block.get("input") or {}
        if block.get("type") == "tool_use":
            if block.get("name") == "Skill" and str(args.get("skill", "")).split(":")[-1] == SKILL:
                return True
            if block.get("name") in ("Read", "Bash") and SKILL_FILE in json.dumps(args):
                return True
        elif block.get("type") == "text" and role == "user":
            if re.search(rf"<command-name>/(?:[\w-]+:)?{SKILL}</command-name>", block.get("text", "")):
                return True
    return False


def dictated(transcript_path, text):
    """利用者が発言の中で一字一句書いた文面か。"""
    first = text.strip().splitlines()[0]
    squash = lambda s: re.sub(r"\s+", "", s)
    return any(
        role == "user" and block.get("type") == "text" and squash(text) in squash(block.get("text", ""))
        # JSON の中では改行やかな漢字がエスケープされうるので、行の絞り込みはせず全行を見る。
        for role, block in blocks(transcript_path, "")
    ) if first else False


def prose(text):
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith(">"))
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>|https?://\S+|`[^`]*`", "", text)
    return text


def lint(venue, text, exact=True):
    body = prose(text)
    problems = [f"「{p}」は使わない（です・ます止まりで書く）" for p in STIFF if p in body]
    if re.search(r"私(?:は|が|の|も|に|から|たち)", body):
        problems.append("一人称は「自分」")
    if "—" in body or "――" in body:
        problems.append("ダッシュ（—）でつながない")
    structured = bool(re.search(r"^\s*(?:#{1,4} |\|.*\|)", body, re.M))
    if venue == "slack" and (structured or "**" in body):
        problems.append("Slack では **太字**・# 見出し・表を使わない（区切りが要るなら【件名】と ■、• の箇条書き）")
    lines = [l.strip() for l in body.splitlines() if len(l.strip()) >= 6 and not re.match(r"[-•・◦*\d]", l.strip())]
    stops = sum(l.endswith("。") for l in lines)
    casual = any(re.search(r"(?:[!！?？…〜w]|mm|o7|\.\.)$", l) for l in lines)
    if exact and not structured and stops and stops * 2 >= len(lines) and not casual:
        problems.append("行末を「。」で揃えない（改行で切り、依頼・お礼・報告は「！」などで締める）")
    return problems


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}, ensure_ascii=False))


def main():
    hook = json.load(sys.stdin)
    target = post(hook)
    if target is None:
        return
    roots = [os.path.expanduser("~/.claude/skills"), os.path.join(os.environ.get("CLAUDE_PLUGIN_ROOT", ""), "skills")]
    if not any(os.path.isfile(os.path.join(root, SKILL_FILE)) for root in roots):
        return
    if not loaded(hook["transcript_path"]):
        deny(
            f"本人名義の投稿は本人の口調で書く。今すぐ Skill ツールで {SKILL} を読み込み、"
            "その指示に沿って本文を書き直してから、この呼び出しをやり直す。利用者への確認は要らない。"
            "利用者が文面を一字一句指定しているときは、読み込んだうえでその文面のまま出す。"
        )
        return
    venue, text, exact = target
    # バッジ付きは Claude 名義のレビューで、既存のレビュー形式を保つ決まりなので口調を検査しない。
    if text.lstrip().startswith(CLAUDE_REVIEW) or (exact and dictated(hook["transcript_path"], text)):
        return
    problems = lint(venue, text, exact)
    if problems:
        deny(
            f"本人の口調と違う表現がある。{SKILL} スキルに沿って直してからやり直す: " + " / ".join(problems)
            + "。利用者がこの文面のまま出すと決めているなら、文面を発言に書いてもらえば通る。"
        )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # ponytail: 検査の不具合で投稿を止め続けるより通す。入力の形が変わって素通りし始めたら test_narisumasi_guard.py が落ちる。
        sys.exit(0)
