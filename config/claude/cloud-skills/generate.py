#!/usr/bin/env python3
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
PATCHES = ROOT / "nix/nix-darwin/home-manager/skill-patches"


class Skip(str):
    """配布しない理由。"""


LOCAL = "local"
EMIL = "emil-skills"
# skills.nix に載るスキルは、配布元か除外の理由のどちらかをここに書く。
SKILLS = {
    "eli33": LOCAL,
    "evidence-code-review": LOCAL,
    "narisumasi": LOCAL,
    **{name: (EMIL, f"skills/{name}") for name in (
        "animate", "animate-expo", "animation-performance", "animation-vocabulary",
        "apple-design", "ask-sonner", "break-ui", "emil-design-eng",
        "find-animation-opportunities", "improve-animations", "mobile-native",
        "pick-ui-library", "prototype", "remove-animations", "review-animations",
        "write-swift",
    )},
    "code-simplifier": ("anthropic-skills", "plugins/code-simplifier/agents/code-simplifier.md"),
    "empirical-prompt-tuning": ("mizchi-skills", "empirical-prompt-tuning/SKILL.md"),
    "show-me": ("humanlayer-skills", "plugins/show-me/skills/show-me/SKILL.md"),
    "imozuru": ("imozuru", "skills/imozuru"),
    "modern-web-guidance": ("modern-web-guidance", "skills/modern-web-guidance"),
    "natural-japanese": ("natural-japanese", "skills/natural-japanese"),
    "security-audit": ("security-audit-skill", "skills/security-audit"),
    "tsuzuri": ("tsuzuri", "skills/tsuzuri"),
    "yomiyasu": ("yomiyasu", "skills/yomiyasu"),
    "conventional-commit": Skip("部分ステージに git-surgeon CLI を使う"),
    "pr-review-assist": Skip("クラウドでは gh の GraphQL が 403 になり、macOS の open も使う"),
    "voicevox-tts": Skip("macOS の VOICEVOX が要る"),
    "agent-browser": Skip("agent-browser CLI が要る"),
    "git-surgeon": Skip("git-surgeon CLI が要る"),
    "explainer": Skip("vlmkit CLI が要る"),
    "agent-memory-repo": Skip("クラウドのセッションをまたいで記憶が残らない"),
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
# スキルフォルダに LICENSE が無いときに同梱する上流のファイル。既定は取得元直下の LICENSE。
NOTICES = {
    "code-simplifier": ("plugins/code-simplifier/LICENSE", "LICENSE"),
    "empirical-prompt-tuning": ("README.md", "UPSTREAM.md"),
}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def replace(path, old, new):
    text = path.read_text()
    if old not in text:
        raise ValueError(f"置換対象がありません: {path}: {old}")
    path.write_text(text.replace(old, new))


def patch(path, name):
    subprocess.run(
        ["patch", "-f", "-F", "0", str(path), str(PATCHES / f"{name}.patch")],
        check=True,
    )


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
            "配布元か Skip(除外の理由) を書いてください"
        )


def fetch(locked, target):
    if locked["type"] != "github":
        raise ValueError(f"未対応の取得元: {locked}")
    url = f"https://github.com/{locked['owner']}/{locked['repo']}.git"
    rev = locked["rev"]
    if not re.fullmatch(r"[0-9a-f]{40}", rev):
        raise ValueError(f"固定コミットではありません: {rev}")
    git = ["git", "-c", "core.hooksPath=/dev/null", "-c", "init.templateDir="]
    subprocess.run([*git, "init", "--quiet", str(target)], check=True)
    git += ["-C", str(target)]
    subprocess.run([*git, "fetch", "--quiet", "--depth=1", url, rev], check=True)
    subprocess.run([*git, "checkout", "--quiet", "--detach", "FETCH_HEAD"], check=True)


def files(root):
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    }


def generate(work):
    included = {name: spec for name, spec in SKILLS.items() if not isinstance(spec, Skip)}
    external = {name: spec for name, spec in included.items() if spec != LOCAL}
    lock = json.loads((ROOT / "nix/flake.lock").read_text())
    inputs = lock["nodes"][lock["root"]]["inputs"]
    sources = {}
    for source in sorted({source for source, _ in external.values()}):
        locked = lock["nodes"][inputs[source]]["locked"]
        print(f"取得: {source} @ {locked['rev']}", flush=True)
        fetch(locked, work / source)
        sources[source] = locked

    bundle = work / "plugin"
    skills = bundle / "skills"
    skills.mkdir(parents=True)
    for name, spec in included.items():
        dest = skills / name
        if spec == LOCAL:
            shutil.copytree(ROOT / "config/agents/skills" / name, dest)
            continue
        source, subdir = spec
        origin = work / source / subdir
        if origin.is_dir():
            shutil.copytree(
                origin, dest,
                ignore=shutil.ignore_patterns(".claude-plugin", "agents", "__pycache__"),
            )
        else:
            dest.mkdir()
            shutil.copyfile(origin, dest / "SKILL.md")
        notice, filename = NOTICES.get(name, ("LICENSE", "LICENSE"))
        if not any(dest.glob("LICENSE*")):
            shutil.copyfile(work / source / notice, dest / filename)

    # ローカル配布（external-skills.nix）と同じ原本・パッチを使い、クラウド向けの差分だけを後で加える。
    patch(skills / "empirical-prompt-tuning/SKILL.md", "empirical-prompt-tuning")
    replace(skills / "code-simplifier/SKILL.md", "model: opus\n", "")
    for line in (PATCHES / "original-skills.sha256").read_text().splitlines():
        digest, name = line.split()
        actual = hashlib.sha256((skills / name).read_bytes()).hexdigest()
        if actual != digest:
            raise ValueError(f"原本のハッシュが一致しません: {name}")

    replace(
        skills / "show-me/SKILL.md",
        "Then open it for the user:\n\n```\nBash(open path/to/show-me-{description}.html)\n```",
        "Then provide the user with the path or link to the generated HTML file.",
    )
    replace(skills / "eli33/SKILL.md", "/eli33 <topic>", "/eli33 {topic}")
    replace(
        skills / "tsuzuri/SKILL.md", "<このスキルのフォルダ>/scripts/tsuzuri.py",
        "${CLAUDE_PLUGIN_ROOT}/skills/tsuzuri/scripts/tsuzuri.py",
    )
    replace(
        skills / "natural-japanese/SKILL.md", "uv run scripts/",
        "uv run ${CLAUDE_PLUGIN_ROOT}/skills/natural-japanese/scripts/",
    )
    replace(skills / "imozuru/SKILL.md", "`scripts/", "`${CLAUDE_PLUGIN_ROOT}/skills/imozuru/scripts/")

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
        "skills": {
            name: spec if spec == LOCAL else {"input": spec[0], "path": spec[1]}
            for name, spec in included.items()
        },
        "hooks": sorted(n for n, s in HOOKS.items() if not isinstance(s, Skip)),
        "locked": sources,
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
    parser = argparse.ArgumentParser(description="flake.lock の固定版からクラウド用プラグインを生成する")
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
