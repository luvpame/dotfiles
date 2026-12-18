#!/usr/bin/env python3
import argparse
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent


class Skip(str):
    """配布しない理由。"""


LOCAL = "local"
# 配布するのはフックと、フックが使うスキル（narisumasi-guard.py が読む narisumasi）だけ。
# skills.nix に載るスキルは、LOCAL か除外の理由のどちらかをここに書く。
SKILLS = {
    "narisumasi": LOCAL,
    "eli33": Skip("フックが使うスキル以外は配布しない"),
    "code-simplifier": Skip("フックが使うスキル以外は配布しない"),
    "empirical-prompt-tuning": Skip("フックが使うスキル以外は配布しない"),
    "imozuru": Skip("フックが使うスキル以外は配布しない"),
    "modern-web-guidance": Skip("フックが使うスキル以外は配布しない"),
    "security-audit": Skip("フックが使うスキル以外は配布しない"),
    "tsuzuri": Skip("フックが使うスキル以外は配布しない"),
    "yomiyasu": Skip("フックが使うスキル以外は配布しない"),
    "conventional-commit": Skip("フックが使うスキル以外は配布しない"),
    "voicevox-tts": Skip("フックが使うスキル以外は配布しない"),
    "agent-browser": Skip("フックが使うスキル以外は配布しない"),
    "git-surgeon": Skip("フックが使うスキル以外は配布しない"),
    "agent-memory-repo": Skip("フックが使うスキル以外は配布しない"),
    # emilkowalski/skills 由来。
    "animate": Skip("フックが使うスキル以外は配布しない"),
    "animate-expo": Skip("フックが使うスキル以外は配布しない"),
    "animation-performance": Skip("フックが使うスキル以外は配布しない"),
    "animation-vocabulary": Skip("フックが使うスキル以外は配布しない"),
    "apple-design": Skip("フックが使うスキル以外は配布しない"),
    "ask-emil": Skip("フックが使うスキル以外は配布しない"),
    "ask-sonner": Skip("フックが使うスキル以外は配布しない"),
    "break-ui": Skip("フックが使うスキル以外は配布しない"),
    "choreograph": Skip("フックが使うスキル以外は配布しない"),
    "emil-design-eng": Skip("フックが使うスキル以外は配布しない"),
    "find-animation-opportunities": Skip("フックが使うスキル以外は配布しない"),
    "fix-layout-shift": Skip("フックが使うスキル以外は配布しない"),
    "gestures": Skip("フックが使うスキル以外は配布しない"),
    "improve-animations": Skip("フックが使うスキル以外は配布しない"),
    "interrupt-ui": Skip("フックが使うスキル以外は配布しない"),
    "learn-taste": Skip("フックが使うスキル以外は配布しない"),
    "mobile-native": Skip("フックが使うスキル以外は配布しない"),
    "pick-ui-library": Skip("フックが使うスキル以外は配布しない"),
    "prototype": Skip("フックが使うスキル以外は配布しない"),
    "remove-animations": Skip("フックが使うスキル以外は配布しない"),
    "review-animations": Skip("フックが使うスキル以外は配布しない"),
    "ui-research": Skip("フックが使うスキル以外は配布しない"),
    "write-swift": Skip("フックが使うスキル以外は配布しない"),
}
# config/claude/hooks/ のフックは、(イベント, matcher) か除外の理由をここに書く。
HOOKS = {
    "poteto-mode.sh": ("SessionStart", "^(startup|clear|compact)$"),
    "agent-memory-reminder.sh": Skip("~/agent-memory が要る"),
    "artifact-skill-guard.py": Skip("ローカルの claude-artifacts MCP と frontend-design に頼り、止め続けうる"),
    "desktop-worktree-setup.sh": Skip("Claude desktop 専用"),
    "narisumasi-guard.py": ("PreToolUse", "^(mcp__.*[Ss]lack.*__slack_(send_message|send_message_draft|schedule_message)|mcp__.*Linear__save_comment|mcp__.*Notion__notion-create-comment|Bash)$"),
    "rtk-rewrite.sh": Skip("rtk CLI が要る"),
}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def check_coverage():
    nix = (ROOT / "nix/nix-darwin/home-manager/skills.nix").read_text()
    skills = set()
    for pattern in (r"localSkills = \[(.*?)\];", r"skills\.enable = \[(.*?)\];"):
        block = re.search(pattern, nix, re.S)
        names = re.findall(r'"([^"]+)"', block.group(1)) if block else []
        if not names:
            raise ValueError(f"skills.nix からスキル一覧を読めません: {pattern}")
        skills.update(names)
    skills.update(re.findall(r"skills\.explicit\.([\w-]+)", nix))
    hooks = {p.name for p in (ROOT / "config/claude/hooks").iterdir() if not p.name.startswith(".")}
    missing = sorted(skills - SKILLS.keys()) + sorted(hooks - HOOKS.keys())
    if missing:
        raise ValueError(
            "未分類のスキル・フックがあります: " + ", ".join(missing)
            + "。config/claude/cloud-skills/generate.py の SKILLS か HOOKS に、"
            "LOCAL か Skip(除外の理由) を書いてください"
        )


def files(root):
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    }


def generate(work):
    included = sorted(name for name, spec in SKILLS.items() if not isinstance(spec, Skip))

    bundle = work / "plugin"
    skills = bundle / "skills"
    skills.mkdir(parents=True)
    for name in included:
        shutil.copytree(ROOT / "config/agents/skills" / name, skills / name)

    hooks = {}
    for name, (event, matcher) in ((n, s) for n, s in HOOKS.items() if not isinstance(s, Skip)):
        (bundle / "hooks").mkdir(exist_ok=True)
        shutil.copyfile(ROOT / "config/claude/hooks" / name, bundle / "hooks" / name)
        runner = {".sh": "sh", ".py": "python3"}[Path(name).suffix]
        hooks.setdefault(event, []).append({"matcher": matcher, "hooks": [{
            "type": "command",
            # 有効にするとローカルにも同期されるため、クラウドのセッションでだけ動かす。
            "command": f'[ "$CLAUDE_CODE_REMOTE" = "true" ] || exit 0; {runner} "${{CLAUDE_PLUGIN_ROOT}}/hooks/{name}"',
            "timeout": 5,
        }]})
    if hooks:
        write_json(bundle / "hooks/hooks.json", {"hooks": hooks})

    write_json(bundle / "SOURCES.json", {
        "skills": {name: LOCAL for name in included},
        "hooks": sorted(n for n, s in HOOKS.items() if not isinstance(s, Skip)),
    })
    for name in included:
        path = skills / name / "SKILL.md"
        text = path.read_text()
        if f"\nname: {name}\n" not in text or not text.startswith("---\n"):
            raise ValueError(f"スキル名が一致しません: {name}")
        if "~/.agents/skills/" in text or "/nix/store/" in text:
            raise ValueError(f"ローカル参照が残っています: {name}")
        for ref in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^`\s\)\"]+)", text):
            if not (bundle / ref).is_file():
                raise ValueError(f"参照先がありません: {name}: {ref}")
    if any(p.is_symlink() for p in bundle.rglob("*")):
        raise ValueError("配布物にシンボリックリンクが含まれています")

    digest = hashlib.sha256()
    for name, content in files(bundle).items():
        digest.update(name.encode() + b"\0" + content + b"\0")
    write_json(bundle / ".claude-plugin/plugin.json", {
        "name": "dotfiles",
        # 数字だけの識別子は先頭の 0 を許さないため、ハッシュの前に英字を付けて一つの識別子にする。
        "version": f"0.0.0-sha{digest.hexdigest()[:12]}",
        "description": "Skills and hooks from dotfiles for Claude Code on the web",
        "author": {"name": "luvpame"},
    })
    return bundle


def main():
    parser = argparse.ArgumentParser(description="クラウド用プラグインを生成する")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="再生成と比較し、差分があれば失敗する")
    mode.add_argument("--dry-run", action="store_true", help="再生成して差分を表示し、配布物は変更しない")
    args = parser.parse_args()
    check_coverage()
    target = HERE / "plugin"
    with tempfile.TemporaryDirectory(prefix="dotfiles-cloud-skills-") as directory:
        bundle = generate(Path(directory))
        old, new = files(target), files(bundle)
        changed = sorted(name for name in old.keys() | new.keys() if old.get(name) != new.get(name))
        if args.check or args.dry_run:
            print("\n".join(changed) if changed else "生成物は最新です")
            return int(args.check and bool(changed))
        if changed:
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(bundle, target)
        count = len({name.split("/")[1] for name in new if name.startswith("skills/")})
        print(f"{count}件のスキルを生成しました: {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
