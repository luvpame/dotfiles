#!/usr/bin/env python3
"""Typed GitHub issue-tracker operations for this repository."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from typing import Any, Iterable, Sequence

TRIAGE_LABELS = ("needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix")
EXTERNAL_PR_ASSOCIATIONS = {"CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "NONE"}


@dataclass(frozen=True)
class IssueRef:
    number: int
    title: str = ""
    state: str = ""
    labels: tuple[str, ...] = ()
    assignees: tuple[str, ...] = ()
    body: str = ""
    blocked_by: tuple[int, ...] = ()

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "IssueRef":
        labels = tuple(label.get("name", "") if isinstance(label, dict) else str(label) for label in data.get("labels", []))
        assignees = tuple(user.get("login", "") if isinstance(user, dict) else str(user) for user in data.get("assignees", []))
        return cls(
            number=int(data.get("number", 0)),
            title=str(data.get("title", "")),
            state=str(data.get("state", "")),
            labels=tuple(filter(None, labels)),
            assignees=tuple(filter(None, assignees)),
            body=str(data.get("body") or ""),
            blocked_by=parse_blocked_by(str(data.get("body") or "")),
        )


def run_gh(arguments: Sequence[str], *, input_text: str | None = None) -> str:
    result = subprocess.run(
        ["gh", *arguments],
        input=input_text,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"gh {' '.join(arguments)} failed with {result.returncode}")
    return result.stdout


def gh_json(arguments: Sequence[str]) -> Any:
    return json.loads(run_gh(arguments))


def issue_view(number: int) -> IssueRef:
    data = gh_json([
        "issue", "view", str(number),
        "--json", "number,title,state,body,labels,assignees,comments",
    ])
    return IssueRef.from_api(data)


def issue_list(state: str = "open", labels: Iterable[str] = ()) -> list[IssueRef]:
    arguments = [
        "issue", "list", "--state", state,
        "--json", "number,title,state,body,labels,assignees,comments",
    ]
    for label in labels:
        arguments.extend(["--label", label])
    return [IssueRef.from_api(item) for item in gh_json(arguments)]


def create_issue(title: str, body: str, labels: Iterable[str] = ()) -> str:
    arguments = ["issue", "create", "--title", title, "--body", body]
    for label in labels:
        arguments.extend(["--label", label])
    return run_gh(arguments).strip()


def comment(number: int, body: str) -> str:
    return run_gh(["issue", "comment", str(number), "--body", body]).strip()


def edit_labels(number: int, add: Iterable[str] = (), remove: Iterable[str] = ()) -> str:
    arguments = ["issue", "edit", str(number)]
    for label in add:
        arguments.extend(["--add-label", label])
    for label in remove:
        arguments.extend(["--remove-label", label])
    if len(arguments) == 3:
        raise ValueError("at least one label change is required")
    return run_gh(arguments).strip()


def close(number: int, body: str | None = None) -> str:
    arguments = ["issue", "close", str(number)]
    if body is not None:
        arguments.extend(["--comment", body])
    return run_gh(arguments).strip()


def read_any(number: int) -> dict[str, Any]:
    try:
        data = gh_json(["pr", "view", str(number), "--json", "number,title,state,body,labels,author,authorAssociation,comments"])
        data["kind"] = "pr"
        return data
    except RuntimeError:
        data = gh_json(["issue", "view", str(number), "--json", "number,title,state,body,labels,assignees,comments"])
        data["kind"] = "issue"
        return data


def external_prs(state: str = "open") -> list[dict[str, Any]]:
    rows = gh_json([
        "pr", "list", "--state", state,
        "--json", "number,title,body,labels,author,authorAssociation,comments",
    ])
    return [row for row in rows if row.get("authorAssociation") in EXTERNAL_PR_ASSOCIATIONS]


def issue_database_id(number: int) -> int:
    output = run_gh(["api", "repos/{owner}/{repo}/issues/" + str(number), "--jq", ".id"])
    return int(output.strip())


def add_blocked_by(child: int, blocker: int) -> None:
    blocker_id = issue_database_id(blocker)
    run_gh([
        "api", "--method", "POST",
        f"repos/{{owner}}/{{repo}}/issues/{child}/dependencies/blocked_by",
        "-F", f"issue_id={blocker_id}",
    ])


def parse_blocked_by(body: str) -> tuple[int, ...]:
    for line in body.splitlines():
        match = re.match(r"^Blocked by:\s*(.+?)\s*$", line)
        if match:
            return tuple(int(number) for number in re.findall(r"#(\d+)", match.group(1)))
    return ()


def parse_task_list_issues(body: str) -> tuple[int, ...]:
    numbers = []
    for line in body.splitlines():
        if re.match(r"^\s*-\s*\[[ xX]\]\s*", line):
            numbers.extend(int(number) for number in re.findall(r"#(\d+)", line))
    return tuple(dict.fromkeys(numbers))


def child_issue_numbers(map_number: int) -> tuple[int, ...]:
    try:
        rows = gh_json(["api", f"repos/{{owner}}/{{repo}}/issues/{map_number}/sub_issues", "--paginate"])
        return tuple(int(row["number"]) for row in rows)
    except (RuntimeError, json.JSONDecodeError, KeyError, TypeError):
        return parse_task_list_issues(issue_view(map_number).body)


def open_blockers(issue: IssueRef) -> tuple[int, ...]:
    blockers = []
    for number in issue.blocked_by:
        try:
            blocker = issue_view(number)
        except RuntimeError:
            blockers.append(number)
            continue
        if blocker.state.upper() != "CLOSED":
            blockers.append(number)
    return tuple(blockers)


def frontier(map_number: int) -> list[IssueRef]:
    ready: list[IssueRef] = []
    for number in child_issue_numbers(map_number):
        issue = issue_view(number)
        if issue.state.upper() != "OPEN" or issue.assignees:
            continue
        if open_blockers(issue):
            continue
        ready.append(issue)
    return ready


def claim(number: int) -> str:
    return run_gh(["issue", "edit", str(number), "--add-assignee", "@me"]).strip()


def resolve(number: int, answer: str) -> str:
    comment(number, answer)
    return close(number)


def print_json(value: Any) -> None:
    def convert(item: Any) -> Any:
        if isinstance(item, IssueRef):
            return asdict(item)
        if isinstance(item, list):
            return [convert(child) for child in item]
        if isinstance(item, dict):
            return {key: convert(child) for key, child in item.items()}
        return item
    print(json.dumps(convert(value), ensure_ascii=False, indent=2))


def add_label_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--label", action="append", default=[], choices=TRIAGE_LABELS + tuple(f"wayfinder:{kind}" for kind in ("map", "research", "prototype", "grilling", "task")))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)

    create = subcommands.add_parser("create", help="create a GitHub issue")
    create.add_argument("--title", required=True)
    create.add_argument("--body", required=True)
    add_label_arguments(create)

    view = subcommands.add_parser("view", help="read an issue as JSON")
    view.add_argument("number", type=int)

    list_command = subcommands.add_parser("list", help="list issues as JSON")
    list_command.add_argument("--state", default="open", choices=("open", "closed", "all"))
    add_label_arguments(list_command)

    comment_command = subcommands.add_parser("comment", help="comment on an issue")
    comment_command.add_argument("number", type=int)
    comment_command.add_argument("body")

    label = subcommands.add_parser("label", help="add or remove labels")
    label.add_argument("number", type=int)
    label.add_argument("--add", action="append", default=[])
    label.add_argument("--remove", action="append", default=[])

    close_command = subcommands.add_parser("close", help="close an issue")
    close_command.add_argument("number", type=int)
    close_command.add_argument("--comment")

    read_any_command = subcommands.add_parser("read-any", help="resolve a bare number as PR first, then issue")
    read_any_command.add_argument("number", type=int)

    external = subcommands.add_parser("external-prs", help="list external PRs that use the triage surface")
    external.add_argument("--state", default="open", choices=("open", "closed", "all"))

    block = subcommands.add_parser("block", help="mark CHILD as blocked by BLOCKER using native dependencies")
    block.add_argument("child", type=int)
    block.add_argument("blocker", type=int)

    frontier_command = subcommands.add_parser("frontier", help="list unblocked, unassigned child tickets of a wayfinder map")
    frontier_command.add_argument("map", type=int)

    claim_command = subcommands.add_parser("claim", help="claim an issue for the current user")
    claim_command.add_argument("number", type=int)

    resolve_command = subcommands.add_parser("resolve", help="answer and close an issue")
    resolve_command.add_argument("number", type=int)
    resolve_command.add_argument("--answer", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "create":
            print(create_issue(args.title, args.body, args.label))
        elif args.command == "view":
            print_json(issue_view(args.number))
        elif args.command == "list":
            print_json(issue_list(args.state, args.label))
        elif args.command == "comment":
            print(comment(args.number, args.body))
        elif args.command == "label":
            print(edit_labels(args.number, args.add, args.remove))
        elif args.command == "close":
            print(close(args.number, args.comment))
        elif args.command == "read-any":
            print_json(read_any(args.number))
        elif args.command == "external-prs":
            print_json(external_prs(args.state))
        elif args.command == "block":
            add_blocked_by(args.child, args.blocker)
        elif args.command == "frontier":
            print_json(frontier(args.map))
        elif args.command == "claim":
            print(claim(args.number))
        elif args.command == "resolve":
            print(resolve(args.number, args.answer))
    except (RuntimeError, ValueError, json.JSONDecodeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
