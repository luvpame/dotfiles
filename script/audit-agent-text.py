#!/usr/bin/env python3
"""Build a machine-readable inventory of agent-facing prose in this repository."""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {".md", ".mdc", ".markdown"}

CLASSIFICATIONS = (
    "code_restatement_delete",
    "mechanizable_rule",
    "judgment_candidate",
    "reference_not_instruction",
)

ROLE_RULES = (
    ("always_instruction", lambda p: p in {"AGENTS.md", "config/claude/CLAUDE.md", "config/claude/pstack-models.md"}),
    ("scoped_instruction", lambda p: p.endswith("/AGENTS.md")),
    ("cursor_skill", lambda p: p.startswith(".cursor/skills/")),
    ("local_skill", lambda p: p.startswith("config/agents/skills/")),
    ("cloud_skill", lambda p: p.startswith("config/claude/cloud-skills/plugin/skills/")),
    ("retrieval_corpus", lambda p: p.startswith("agents/skills/linear-docs/references/")),
    ("standalone_skill", lambda p: p.startswith("agents/skills/")),
    ("agent_guide", lambda p: p.startswith("docs/agents/")),
    ("adr", lambda p: p.startswith("docs/adr/")),
    ("research", lambda p: p.startswith("docs/research/")),
    ("historical_plan", lambda p: p.startswith("docs/superpowers/plans/")),
    ("historical_spec", lambda p: p.startswith("docs/superpowers/specs/")),
    ("archive", lambda p: p.startswith("archive/")),
    ("agent_profile", lambda p: p.startswith("config/devin/agents/")),
    ("readme", lambda p: p.endswith("README.md") or p == "README.md"),
)

MECHANIZABLE_PATTERNS = (
    r"\bnixfmt\b", r"\bflake check\b", r"\bjust check\b", r"\bjust switch\b",
    r"\bset -euo pipefail\b", r"\bkebab-case\b", r"\becho -e\b", r"\bprintf\b",
    r"\blocalSkills\b", r"\bgh (issue|pr|api)\b", r"--add-label", r"--remove-label",
    r"コミットしない", r"埋め込まない", r"実行する", r"実行。", r"使う", r"使用する",
    r"置く", r"配置する", r"追加する", r"更新する", r"従う", r"必ず", r"推奨",
    r"\buse\b", r"\brun\b", r"\bmust\b", r"\bdo not\b", r"\bnever\b", r"\balways\b",
    r"\bprefer\b", r"\bkeep\b", r"\bcreate\b", r"\bedit\b", r"\bapply\b",
)
RESTATEMENT_PATTERNS = (
    r"^[-*]?\s*`[^`]+/`?[:：]", r"エントリポイント", r"配置するディレクトリ", r"ディレクトリ",
    r"ファイル", r"コマンド", r"covers?", r"contains?", r"entrypoint", r"entry point",
    r"provides access", r"this directory", r"this repo", r"このリポジトリ",
)
JUDGMENT_PATTERNS = (
    r"理由", r"判断", r"trade.?off", r"because", r"why", r"conflict", r"食い違い",
    r"判断基準", r"優先", r"最小限", r"簡潔", r"自然", r"読みやすさ", r"品質", r"risk",
    r"false positive", r"actionable", r"価値", r"context", r"unclear", r"曖昧",
)
CODE_FENCE = re.compile(r"^```")
MECHANIZABLE_RE = re.compile("|".join(f"(?:{x})" for x in MECHANIZABLE_PATTERNS), re.I)
RESTATEMENT_RE = re.compile("|".join(f"(?:{x})" for x in RESTATEMENT_PATTERNS), re.I)
JUDGMENT_RE = re.compile("|".join(f"(?:{x})" for x in JUDGMENT_PATTERNS), re.I)


@dataclass(frozen=True)
class TextFile:
    path: str
    bytes: int
    role: str
    context_surface: str
    exists: bool


@dataclass(frozen=True)
class Statement:
    path: str
    role: str
    line_start: int
    line_end: int
    kind: str
    classification: str
    action: str
    reason: str
    text: str


def tracked_text_files() -> list[Path]:
    output = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True)
    return [Path(line) for line in output.splitlines() if Path(line).suffix.lower() in TEXT_SUFFIXES]


def role_for(path: str) -> str:
    for role, predicate in ROLE_RULES:
        if predicate(path):
            return role
    return "other_markdown"


def surface_for(role: str, path: str) -> str:
    if role == "always_instruction":
        return "always_or_home_loaded"
    if role == "scoped_instruction":
        return "loaded_when_scope_is_used"
    if role in {"cursor_skill", "local_skill", "cloud_skill", "standalone_skill", "agent_profile"}:
        if "/references/" in path or path.endswith("UPSTREAM.md"):
            return "on_demand_reference"
        return "body_on_skill_invocation_description_in_catalog"
    if role == "retrieval_corpus":
        return "retrieval_result_only"
    if role in {"adr", "research", "historical_plan", "historical_spec", "archive", "readme", "agent_guide"}:
        return "on_demand_document"
    return "not_known_to_be_agent_loaded"


def inventory_files() -> list[TextFile]:
    files: list[TextFile] = []
    for relative in tracked_text_files():
        path = relative.as_posix()
        disk = ROOT / relative
        role = role_for(path)
        files.append(
            TextFile(
                path=path,
                bytes=disk.stat().st_size if disk.exists() else 0,
                role=role,
                context_surface=surface_for(role, path),
                exists=disk.exists(),
            )
        )
    return files


def normalize_block(lines: Iterable[str]) -> str:
    return re.sub(r"\s+", " ", "\n".join(lines)).strip()


def extract_statements(path: Path, role: str) -> list[tuple[int, int, str, str]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        lines = path.read_text(errors="replace").splitlines()
    statements: list[tuple[int, int, str, str]] = []
    paragraph: list[str] = []
    paragraph_start = 0
    in_code = False
    code_start = 0
    code_lines: list[str] = []
    frontmatter_end = 0

    if lines and lines[0].strip() == "---":
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                frontmatter_end = index + 1
                statements.append((1, frontmatter_end, "frontmatter", normalize_block(lines[:frontmatter_end])))
                break

    def flush(line_number: int) -> None:
        nonlocal paragraph, paragraph_start
        if paragraph:
            statements.append((paragraph_start, line_number - 1, "paragraph", normalize_block(paragraph)))
            paragraph = []

    for zero_index, line in enumerate(lines[frontmatter_end:], start=frontmatter_end):
        line_number = zero_index + 1
        if CODE_FENCE.match(line.strip()):
            if in_code:
                code_lines.append(line)
                statements.append((code_start, line_number, "code_block", normalize_block(code_lines)))
                code_lines = []
                in_code = False
            else:
                flush(line_number)
                in_code = True
                code_start = line_number
                code_lines = [line]
            continue
        if in_code:
            code_lines.append(line)
            continue
        stripped = line.strip()
        if not stripped:
            flush(line_number)
            continue
        if stripped.startswith("#"):
            flush(line_number)
            statements.append((line_number, line_number, "heading", stripped))
            continue
        if re.match(r"^([-*+] |\d+[.)] |\|)", stripped):
            flush(line_number)
            statements.append((line_number, line_number, "bullet_or_table_row", stripped))
            continue
        if not paragraph:
            paragraph_start = line_number
        paragraph.append(line)
    flush(len(lines) + 1)
    return statements


def classify_statement(role: str, kind: str, text: str) -> tuple[str, str, str]:
    if role in {"retrieval_corpus", "research", "historical_plan", "historical_spec", "archive", "readme"}:
        return (
            "reference_not_instruction",
            "exclude_from_automatic_context",
            "historical, reference, or retrieval material rather than an operative instruction",
        )
    if kind == "frontmatter":
        return ("mechanizable_rule", "validate_schema", "skill/agent metadata is structured and schema-checkable")
    if kind == "code_block":
        return ("mechanizable_rule", "execute_or_validate_example", "command or configuration example can be executed or validated")
    if JUDGMENT_RE.search(text) and not MECHANIZABLE_RE.search(text):
        return ("judgment_candidate", "keep_only_if_concise_and_evaluated", "requires taste, prioritization, conflict resolution, or evidence judgment")
    if MECHANIZABLE_RE.search(text):
        return ("mechanizable_rule", "convert_to_lint_type_test_or_cli", "contains a checkable command, invariant, path placement, or prohibition")
    if RESTATEMENT_RE.search(text) or ("`" in text and kind in {"bullet_or_table_row", "paragraph"}):
        return ("code_restatement_delete", "delete_after_verifying_executable_source", "restates paths, commands, files, or behavior already discoverable from code")
    if role in {"adr", "agent_guide"}:
        return ("judgment_candidate", "keep_only_if_concise_and_evaluated", "domain/decision guidance whose correctness depends on context")
    return ("judgment_candidate", "manual_review_needed", "no mechanical marker was found; defaulting to human judgment rather than over-deleting")


def build_statement_inventory() -> list[Statement]:
    rows: list[Statement] = []
    for file in inventory_files():
        if not file.exists:
            continue
        path = ROOT / file.path
        for line_start, line_end, kind, text in extract_statements(path, file.role):
            if not text:
                continue
            classification, action, reason = classify_statement(file.role, kind, text)
            rows.append(
                Statement(
                    path=file.path,
                    role=file.role,
                    line_start=line_start,
                    line_end=line_end,
                    kind=kind,
                    classification=classification,
                    action=action,
                    reason=reason,
                    text=text[:500],
                )
            )
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def summarize(files: list[TextFile], statements: list[Statement]) -> dict:
    by_role: dict[str, dict[str, int]] = {}
    for file in files:
        bucket = by_role.setdefault(file.role, {"files": 0, "bytes": 0})
        bucket["files"] += 1
        bucket["bytes"] += file.bytes
    by_class = {name: 0 for name in CLASSIFICATIONS}
    for statement in statements:
        by_class[statement.classification] += 1
    return {
        "total_files": len(files),
        "total_bytes": sum(file.bytes for file in files),
        "total_statements": len(statements),
        "by_role": dict(sorted(by_role.items())),
        "by_classification": by_class,
    }


def write_markdown_summary(path: Path, files: list[TextFile], statements: list[Statement]) -> None:
    summary = summarize(files, statements)
    lines = [
        "# Agent text inventory summary",
        "",
        "Generated by `python3 script/audit-agent-text.py`. Do not edit manually.",
        "",
        "## Totals",
        "",
        f"- Files: {summary['total_files']}",
        f"- Bytes: {summary['total_bytes']}",
        f"- Extracted statements/blocks: {summary['total_statements']}",
        "",
        "## Bytes by role",
        "",
        "| Role | Files | Bytes |",
        "| --- | ---: | ---: |",
    ]
    for role, values in summary["by_role"].items():
        lines.append(f"| `{role}` | {values['files']} | {values['bytes']} |")
    lines.extend(["", "## Statements by classification", "", "| Classification | Count |", "| --- | ---: |"])
    for classification, count in summary["by_classification"].items():
        lines.append(f"| `{classification}` | {count} |")
    lines.extend(["", "## Largest files", "", "| Bytes | Path | Role | Context surface |", "| ---: | --- | --- | --- |"])
    for file in sorted(files, key=lambda item: item.bytes, reverse=True)[:80]:
        lines.append(f"| {file.bytes} | `{file.path}` | `{file.role}` | `{file.context_surface}` |")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default=".audit/agent-text", help="directory for generated inventory files")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON instead of writing files")
    args = parser.parse_args()

    files = inventory_files()
    statements = build_statement_inventory()
    summary = summarize(files, statements)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    output_dir = ROOT / args.output_dir
    write_csv(output_dir / "files.csv", [asdict(file) for file in files])
    write_csv(output_dir / "statements.csv", [asdict(statement) for statement in statements])
    write_markdown_summary(output_dir / "summary.md", files, statements)
    (output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote inventory for {len(files)} files and {len(statements)} statements to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
