#!/usr/bin/env python3
"""Unit tests for executable repository-convention checks."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path


def load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, Path(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


conventions = load("repo_conventions", "script/check-repo-conventions.py")
commit = load("conventional_commit", "script/check-conventional-commit.py")


class RepoConventionHelpersTest(unittest.TestCase):
    def test_parse_local_skills(self):
        text = '''{
  localSkills = [
    "alpha"
    "beta-two"
  ];
}
'''
        self.assertEqual(conventions.parse_local_skills(text), ["alpha", "beta-two"])

    def test_adr_filename_contract(self):
        self.assertRegex("use-summary-date-adr-filenames_2026-07-09.md", conventions.ADR_NAME)
        self.assertNotRegex("2026-07-09-use-summary-date.md", conventions.ADR_NAME)
        self.assertNotRegex("use_summary_date_2026-07-09.md", conventions.ADR_NAME)

    def test_script_name_contract(self):
        self.assertRegex("set-fish-default.sh", conventions.SCRIPT_NAME)
        self.assertNotRegex("set_fish_default.sh", conventions.SCRIPT_NAME)

    def test_shell_style_rules_catch_echo_e(self):
        script = Path("script/set-fish-default.sh").read_text()
        self.assertNotIn("echo -e", script)
        self.assertIn("set -euo pipefail", script)

    def test_pstack_model_lines_have_machine_readable_shape(self):
        path = Path("config/claude/pstack-models.md")
        if not path.exists():
            self.skipTest("pstack config is absent")
        bad = []
        for line in path.read_text().splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and ":" not in stripped:
                bad.append(stripped)
        self.assertEqual(bad, [])


class ConventionalCommitTest(unittest.TestCase):
    def valid(self, message: str) -> None:
        self.assertEqual(commit.validate(message), [])

    def invalid(self, message: str) -> None:
        self.assertNotEqual(commit.validate(message), [])

    def test_scoped_japanese_subject(self):
        self.valid("chore(nix): 設定を更新する")

    def test_type_is_required(self):
        self.invalid("設定を更新する")

    def test_scope_is_kebabish(self):
        self.invalid("feat(Nix): add thing")

    def test_subject_must_not_end_with_punctuation(self):
        self.invalid("fix(nix): repair evaluation.")

    def test_body_needs_blank_line_and_short_lines(self):
        self.invalid("fix(nix): repair evaluation\nbody starts immediately")
        self.invalid("fix(nix): repair evaluation\n\n" + "x" * 73)

    def test_body_is_optional(self):
        self.valid("fix(nix): repair evaluation")


if __name__ == "__main__":
    unittest.main()
