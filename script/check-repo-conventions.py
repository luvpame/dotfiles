#!/usr/bin/env python3
"""Enforce repository conventions that previously existed only as prose."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*_\d{4}-\d{2}-\d{2}\.md$")
SCRIPT_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*\.sh$")
BASH_SHEBANG = re.compile(r"^#!(?:/bin/bash|/usr/bin/env bash)\s*$")
COMMIT_SUBJECT = re.compile(
    r"^(build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)"
    r"(?:\([a-z0-9][a-z0-9._/-]*\))?!?: [^\s].{0,63}$"
)
SECRET_PATTERNS = {
    "private key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"),
    "GitHub token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{30,}\b"),
    "OpenAI token": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{30,}\b"),
    "Anthropic token": re.compile(r"\bsk-ant-[A-Za-z0-9_-]{30,}\b"),
    "Slack token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
    "AWS access key": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
}
TEXT_EXTENSIONS = {
    ".md", ".mdc", ".nix", ".sh", ".py", ".lua", ".js", ".ts", ".tsx", ".json", ".toml", ".yaml", ".yml", ".fish", ".zsh", ""
}


@dataclass(frozen=True)
class Finding:
    check: str
    path: str
    line: int
    message: str

    def format(self) -> str:
        location = f"{self.path}:{self.line}" if self.line else self.path
        return f"{location}: {self.check}: {self.message}"


def tracked_files() -> list[str]:
    return subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines()


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def shell_scripts() -> list[str]:
    candidates = [
        *sorted(str(path) for path in Path("script").glob("*.sh")),
        *sorted(str(path) for path in Path("config/agents/skills/voicevox-tts/scripts").glob("*.sh")),
    ]
    return [path for path in candidates if (ROOT / path).is_file()]


def parse_local_skills(text: str) -> list[str]:
    match = re.search(r"localSkills\s*=\s*\[(.*?)\];", text, re.S)
    if not match:
        raise ValueError("localSkills list not found")
    return re.findall(r'"([^"]+)"', match.group(1))


def valid_commit_subject(subject: str) -> bool:
    return bool(COMMIT_SUBJECT.fullmatch(subject)) and not subject.endswith((".", "。"))


def check_adr_filenames() -> list[Finding]:
    findings = []
    for path in sorted((ROOT / "docs/adr").glob("*.md")):
        if not ADR_NAME.fullmatch(path.name):
            findings.append(Finding("adr-filename", path.relative_to(ROOT).as_posix(), 0, "expected docs/adr/{kebab-summary}_{yyyy-mm-dd}.md"))
    return findings


def check_script_names() -> list[Finding]:
    return [
        Finding("script-name", path, 0, "shell scripts in script/ use kebab-case.sh")
        for path in sorted(str(path) for path in Path("script").glob("*.sh"))
        if not SCRIPT_NAME.fullmatch(Path(path).name)
    ]


def check_shell_style() -> list[Finding]:
    findings: list[Finding] = []
    for path in shell_scripts():
        lines = read(path).splitlines()
        if not lines or not BASH_SHEBANG.match(lines[0]):
            findings.append(Finding("shell-style", path, 1, "use a Bash shebang"))
        prefix = "\n".join(lines[:15])
        if "set -euo pipefail" not in prefix:
            findings.append(Finding("shell-style", path, 1, "put set -euo pipefail near the top"))
        for number, line in enumerate(lines, start=1):
            if re.search(r"\becho\s+-[A-Za-z]*e", line):
                findings.append(Finding("shell-style", path, number, "use printf instead of echo -e"))
    return findings


def check_local_skills_sync() -> list[Finding]:
    skills_nix = "nix/nix-darwin/home-manager/skills.nix"
    try:
        declared = parse_local_skills(read(skills_nix))
    except ValueError as error:
        return [Finding("local-skills-sync", skills_nix, 0, str(error))]
    actual = sorted(
        path.name
        for path in (ROOT / "config/agents/skills").iterdir()
        if path.is_dir() and (path / "SKILL.md").is_file()
    )
    findings = []
    for missing in sorted(set(declared) - set(actual)):
        findings.append(Finding("local-skills-sync", "config/agents/skills", 0, f"localSkills entry has no skill directory: {missing}"))
    for undeclared in sorted(set(actual) - set(declared)):
        findings.append(Finding("local-skills-sync", f"config/agents/skills/{undeclared}", 0, "skill directory is missing from localSkills"))
    return findings


def parse_frontmatter(path: str) -> dict[str, str]:
    lines = read(path).splitlines()
    if len(lines) < 3 or lines[0] != "---":
        return {}
    result: dict[str, str] = {}
    for line in lines[1:]:
        if line == "---":
            return result
        if ":" in line and not line.startswith((" ", "\t")):
            key, value = line.split(":", 1)
            result[key.strip()] = value.strip().strip('"')
    return {}


def check_skill_frontmatter() -> list[Finding]:
    findings: list[Finding] = []
    roots = [Path("config/agents/skills"), Path(".cursor/skills"), Path("agents/skills")]
    for root in roots:
        if not (ROOT / root).is_dir():
            continue
        for skill in sorted(root.glob("*/SKILL.md")):
            path = skill.as_posix()
            metadata = parse_frontmatter(path)
            expected = skill.parent.name
            if metadata.get("name") != expected:
                findings.append(Finding("skill-frontmatter", path, 2, f"name must match directory name {expected!r}"))
            if not metadata.get("description"):
                findings.append(Finding("skill-frontmatter", path, 3, "description is required"))
    return findings


def check_claude_settings() -> list[Finding]:
    path = "config/claude/settings.json"
    findings: list[Finding] = []
    if not (ROOT / path).is_file():
        return findings
    try:
        settings = json.loads(read(path))
    except json.JSONDecodeError as error:
        return [Finding("claude-settings", path, error.lineno, str(error))]
    plugin_dirs = settings.get("env", {}).get("CLAUDE_CODE_PLUGIN_DIRS", "")
    for raw in filter(None, plugin_dirs.split(":")):
        expanded = raw.replace("~/.dotfiles/", "", 1) if raw.startswith("~/.dotfiles/") else raw
        if raw.startswith("~/.dotfiles/") and not (ROOT / expanded).is_dir():
            findings.append(Finding("claude-settings", path, 0, f"CLAUDE_CODE_PLUGIN_DIRS entry does not exist in repo: {raw}"))
    return findings


def check_claude_imports() -> list[Finding]:
    path = "config/claude/CLAUDE.md"
    findings: list[Finding] = []
    if not (ROOT / path).is_file():
        return findings
    for number, line in enumerate(read(path).splitlines(), start=1):
        if not line.startswith("@") or line.startswith("@~/"):
            continue
        target = line[1:].strip()
        if target and not (ROOT / "config/claude" / target).is_file():
            findings.append(Finding("claude-import", path, number, f"imported file does not exist: {target}"))
    return findings


def check_pstack_models() -> list[Finding]:
    path = "config/claude/pstack-models.md"
    findings: list[Finding] = []
    if not (ROOT / path).is_file():
        return findings
    for number, line in enumerate(read(path).splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not re.fullmatch(r"[a-z0-9][a-z0-9 ,-]*:\s*\S+(?:\s+(?:low|medium|high|xhigh|max))?(?:\s*,\s*\S+(?:\s+(?:low|medium|high|xhigh|max))?)*", stripped):
            findings.append(Finding("pstack-models", path, number, "expected '<role>: <model> [budget][, ...]'"))
    return findings


def check_active_markdown_links() -> list[Finding]:
    files = [
        "AGENTS.md",
        "nix/AGENTS.md",
        "config/nvim/AGENTS.md",
        "docs/agents/domain.md",
        "docs/agents/issue-tracker.md",
        "docs/agents/triage-labels.md",
    ]
    findings: list[Finding] = []
    link_re = re.compile(r"(?<!!)\[[^\]]*\]\(([^)]+)\)")
    for path in files:
        if not (ROOT / path).is_file():
            continue
        base = (ROOT / path).parent
        for number, line in enumerate(read(path).splitlines(), start=1):
            for target in link_re.findall(line):
                target = target.split("#", 1)[0].strip()
                if not target or re.match(r"^[a-z]+://", target) or target.startswith(("mailto:", "~/", "${")):
                    continue
                if target.startswith("/"):
                    continue
                if not (base / target).resolve().exists():
                    findings.append(Finding("markdown-link", path, number, f"broken relative link: {target}"))
    return findings


def check_secret_patterns() -> list[Finding]:
    findings: list[Finding] = []
    for path in tracked_files():
        disk = ROOT / path
        if not disk.is_file() or disk.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        try:
            text = disk.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            for name, pattern in SECRET_PATTERNS.items():
                if pattern.search(line):
                    findings.append(Finding("secret-scan", path, number, f"possible {name}"))
    return findings


def check_nvim_plugin_files() -> list[Finding]:
    findings: list[Finding] = []
    plugin_dir = ROOT / "config/nvim/lua/plugins"
    for path in sorted(plugin_dir.glob("*.lua")):
        relative = path.relative_to(ROOT).as_posix()
        if path.name == "init.lua":
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        try:
            return_index = next(index for index, line in enumerate(lines) if line == "return {")
        except StopIteration:
            findings.append(Finding("nvim-plugin-file", relative, 0, "plugin file must return a lazy.nvim spec"))
            continue
        top_level_specs = []
        for line in lines[return_index + 1:]:
            if re.match(r"^  [A-Za-z_][A-Za-z0-9_]*\s*=", line):
                break
            match = re.match(r'^  ["\']([^"\']+)["\'],?\s*$', line)
            if match:
                top_level_specs.append(match.group(1))
        if len(top_level_specs) != 1:
            findings.append(Finding("nvim-plugin-file", relative, return_index + 1, "keep exactly one primary plugin spec per file"))
    return findings


def tool_checks(require_tools: bool) -> list[Finding]:
    findings: list[Finding] = []
    nix_files = subprocess.check_output(["git", "ls-files", "nix/*.nix", "nix/**/*.nix"], cwd=ROOT, text=True).splitlines()
    if nix_files:
        try:
            subprocess.run(["nixfmt", "--check", *nix_files], cwd=ROOT, check=True, capture_output=True, text=True)
        except FileNotFoundError:
            if require_tools:
                findings.append(Finding("nixfmt", "nix", 0, "nixfmt is not on PATH"))
        except subprocess.CalledProcessError as error:
            output = (error.stderr or error.stdout or "nixfmt check failed").strip().splitlines()
            findings.append(Finding("nixfmt", "nix", 0, output[0] if output else "nixfmt check failed"))
    scripts = shell_scripts()
    if scripts:
        try:
            subprocess.run(["shellcheck", *scripts], cwd=ROOT, check=True, capture_output=True, text=True)
        except FileNotFoundError:
            if require_tools:
                findings.append(Finding("shellcheck", "script", 0, "shellcheck is not on PATH"))
        except subprocess.CalledProcessError as error:
            output = (error.stdout or error.stderr or "shellcheck failed").strip().splitlines()
            first = next((line for line in output if line), "shellcheck failed")
            findings.append(Finding("shellcheck", "script", 0, first))
    return findings


def all_checks(require_tools: bool) -> list[Finding]:
    findings: list[Finding] = []
    for check in (
        check_adr_filenames,
        check_script_names,
        check_shell_style,
        check_local_skills_sync,
        check_skill_frontmatter,
        check_claude_settings,
        check_claude_imports,
        check_pstack_models,
        check_active_markdown_links,
        check_secret_patterns,
        check_nvim_plugin_files,
    ):
        findings.extend(check())
    findings.extend(tool_checks(require_tools))
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-tools", action="store_true", help="fail when nixfmt or shellcheck is missing")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    findings = all_checks(args.require_tools)
    if args.format == "json":
        print(json.dumps([finding.__dict__ for finding in findings], ensure_ascii=False, indent=2))
    else:
        for finding in findings:
            print(finding.format())
        if not findings:
            print("repo conventions ok")
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
