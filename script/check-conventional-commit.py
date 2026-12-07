#!/usr/bin/env python3
"""Validate one Conventional Commit message."""

from __future__ import annotations

import argparse
import re
import sys

ALLOWED_TYPES = "build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test"
SUBJECT = re.compile(rf"^(?:{ALLOWED_TYPES})(?:\([a-z0-9][a-z0-9._/-]*\))?!?: [^\s].{{0,63}}$")


def validate(message: str) -> list[str]:
    errors: list[str] = []
    lines = message.splitlines()
    subject = lines[0] if lines else ""
    if not SUBJECT.fullmatch(subject):
        errors.append("subject must match type(scope): subject using a standard type and be at most 64 characters")
    if subject.endswith((".", "。")):
        errors.append("subject must not end with punctuation")
    if len(lines) > 1 and lines[1] != "":
        errors.append("subject and body must be separated by one blank line")
    for number, line in enumerate(lines[2:], start=3):
        if len(line) > 72:
            errors.append(f"body line {number} is longer than 72 characters")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", help="commit message file; stdin when omitted or '-'")
    args = parser.parse_args()
    if args.file and args.file != "-":
        with open(args.file, encoding="utf-8") as handle:
            message = handle.read()
    else:
        message = sys.stdin.read()
    errors = validate(message)
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
