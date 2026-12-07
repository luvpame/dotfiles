#!/usr/bin/env python3
"""Unit tests for the typed issue-tracker CLI."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path


spec = importlib.util.spec_from_file_location("issue_tracker", Path("script/issue-tracker.py"))
tracker = importlib.util.module_from_spec(spec)
sys.modules["issue_tracker"] = tracker
spec.loader.exec_module(tracker)


class IssueTrackerParsingTest(unittest.TestCase):
    def test_parse_blocked_by(self):
        body = "Notes\nBlocked by: #12, #34\nMore"
        self.assertEqual(tracker.parse_blocked_by(body), (12, 34))

    def test_parse_blocked_by_absent(self):
        self.assertEqual(tracker.parse_blocked_by("no blockers"), ())

    def test_parse_task_list_issues_deduplicates_in_order(self):
        body = "- [ ] #12\n- [x] done\n- [ ] #34 and #12\nplain #99"
        self.assertEqual(tracker.parse_task_list_issues(body), (12, 34))

    def test_issue_ref_from_api_shapes_labels_and_assignees(self):
        issue = tracker.IssueRef.from_api({
            "number": 7,
            "title": "ticket",
            "state": "OPEN",
            "labels": [{"name": "ready-for-agent"}],
            "assignees": [{"login": "octocat"}],
            "body": "Blocked by: #8",
        })
        self.assertEqual(issue.labels, ("ready-for-agent",))
        self.assertEqual(issue.assignees, ("octocat",))
        self.assertEqual(issue.blocked_by, (8,))

    def test_label_choices_include_canonical_triage_labels(self):
        for label in ("needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix"):
            self.assertIn(label, tracker.TRIAGE_LABELS)


if __name__ == "__main__":
    unittest.main()
