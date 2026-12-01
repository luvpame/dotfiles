#!/usr/bin/env python3

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

TERMINAL_SYSTEM_SUBTYPES = {"away_summary", "stop_hook_summary", "turn_duration"}
CLAUDE_ICON = "\uec82"
CLAUDE_COLOR = "#D97757"
ACTIVE_STATES = {"active", "starting"}
STATE_ORDER = {
    "active": 0,
    "starting": 0,
    "error": 1,
    "blocked": 2,
    "review": 3,
    "interrupted": 4,
    "done": 5,
    "unknown": 6,
}
STATE_STYLE = {
    "active": ("●", "#4aa8ff", "実行中"),
    "starting": ("●", "#4aa8ff", "開始中"),
    "error": ("!", "#ff5f57", "エラー"),
    "blocked": ("◆", "#ff9f43", "指示待ち"),
    "review": ("◈", "#c678dd", "レビュー"),
    "interrupted": ("×", "#e0af68", "中断"),
    "done": ("✓", "#9ece6a", "完了"),
    "unknown": ("?", "#8b949e", "不明"),
}

@dataclass(frozen=True)
class SessionStatus:
    session_id: str
    project: str
    title: str
    state: str
    detail: str
    updated_ms: int


def project_dir_name(cwd):
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def transcript_path_for(transcript_root, cli_session_id, cwd):
    if not cli_session_id:
        return None
    filename = f"{cli_session_id}.jsonl"
    if cwd:
        direct = transcript_root / project_dir_name(cwd) / filename
        if direct.exists():
            return direct
    try:
        for entry in os.scandir(transcript_root):
            if not entry.is_dir(follow_symlinks=False):
                continue
            candidate = Path(entry.path) / filename
            if candidate.exists():
                return candidate
    except OSError:
        return None
    return None


def read_tail_lines(path, max_scan_bytes=1024 * 1024, max_lines=160):
    try:
        size = path.stat().st_size
        lines = []
        buffer = b""
        scanned = 0
        position = size
        with path.open("rb") as file:
            while position > 0 and scanned < max_scan_bytes and len(lines) < max_lines:
                read_size = min(64 * 1024, position, max_scan_bytes - scanned)
                position -= read_size
                scanned += read_size
                file.seek(position)
                buffer = file.read(read_size) + buffer
                while len(lines) < max_lines:
                    newline = buffer.rfind(b"\n")
                    if newline < 0:
                        break
                    line = buffer[newline + 1 :]
                    buffer = buffer[:newline]
                    if line:
                        lines.append(line)
            if position == 0 and buffer and len(lines) < max_lines:
                lines.append(buffer)
        return lines
    except OSError:
        return []


def transcript_activity(lines):
    for line in lines:
        if b'"type":"assistant"' in line:
            if b'"stop_reason":"tool_use"' in line:
                return "active"
            if b'"stop_reason":"end_turn"' in line:
                return "idle"
            if b'"stop_reason":"stop_sequence"' in line:
                return "interrupted"
            return "active"
        if b'"type":"user"' in line or b'"type":"api-request"' in line:
            return "active"
        if b'"type":"system"' in line:
            if b'"subtype":"api_error"' in line:
                return "error"
            if any(
                f'"subtype":"{subtype}"'.encode() in line
                for subtype in TERMINAL_SYSTEM_SUBTYPES
            ):
                return "idle"
    return "unknown"


def compact_text(value, limit=96):
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split()).replace("|", "/")
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def numeric_ms(value):
    return value if isinstance(value, (int, float)) else 0


def project_name(metadata):
    git_anchors = metadata.get("gitAnchors")
    if isinstance(git_anchors, list):
        for anchor in git_anchors:
            if not isinstance(anchor, dict):
                continue
            common_dir = anchor.get("commonDir")
            if isinstance(common_dir, str) and common_dir.endswith("/.git"):
                name = Path(common_dir).parent.name
                if name:
                    return compact_text(name, limit=24)
            git_root = anchor.get("gitRoot")
            if isinstance(git_root, str):
                name = Path(git_root).name
                if name:
                    return compact_text(name, limit=24)
    for key in ("cwd", "originCwd"):
        cwd = metadata.get(key)
        if isinstance(cwd, str):
            name = Path(cwd).name
            if name:
                return compact_text(name, limit=24)
    return "unknown"


def terminal_state(post_turn_summary):
    category = post_turn_summary.get("status_category") if post_turn_summary else None
    if category in {"blocked", "need_input"}:
        return "blocked"
    if category == "review_ready":
        return "review"
    if category == "completed":
        return "done"
    return "unknown"


def terminal_detail(post_turn_summary, state):
    if not post_turn_summary:
        return ""
    if state == "blocked":
        return compact_text(
            post_turn_summary.get("needs_action") or post_turn_summary.get("status_detail")
        )
    return compact_text(post_turn_summary.get("status_detail"))


def classify_session(metadata, transcript_path, now):
    post_turn_summary = metadata.get("postTurnSummary")
    if not isinstance(post_turn_summary, dict):
        post_turn_summary = None

    error = compact_text(metadata.get("error"), limit=140)
    activity = "unknown"
    transcript_mtime = 0.0
    if transcript_path is not None:
        activity = transcript_activity(read_tail_lines(transcript_path))
        try:
            transcript_mtime = transcript_path.stat().st_mtime
        except OSError:
            transcript_mtime = 0.0

    state = terminal_state(post_turn_summary)
    detail = terminal_detail(post_turn_summary, state)
    if state == "review" and numeric_ms(metadata.get("lastFocusedAt")) > numeric_ms(
        metadata.get("lastTurnEdgeAt")
    ):
        state = "done"

    if error:
        state = "error"
        detail = error
    elif activity == "error":
        state = "error"
        detail = "API error"
    elif activity == "active":
        age = now - transcript_mtime if transcript_mtime else 0
        state = "active" if age <= active_stale_seconds() else "interrupted"
        detail = ""
    elif activity == "interrupted":
        state = "interrupted"
    elif state == "unknown":
        latest_user_frame_at = numeric_ms(metadata.get("latestUserFrameAt")) / 1000
        last_turn_edge_at = numeric_ms(metadata.get("lastTurnEdgeAt")) / 1000
        if (
            latest_user_frame_at
            and now - latest_user_frame_at <= 120
            and latest_user_frame_at > last_turn_edge_at
        ):
            state = "starting"
        elif not metadata.get("completedTurns") and now - numeric_ms(metadata.get("createdAt")) / 1000 <= 300:
            state = "starting"

    updated_ms = max(
        numeric_ms(metadata.get("lastActivityAt")),
        numeric_ms(metadata.get("lastTurnEdgeAt")),
        numeric_ms(metadata.get("errorAt")),
        numeric_ms(metadata.get("createdAt")),
    )
    if state in ACTIVE_STATES:
        updated_ms = max(updated_ms, int(transcript_mtime * 1000))
    return SessionStatus(
        session_id=metadata.get("sessionId") or "",
        project=project_name(metadata),
        title=compact_text(metadata.get("title") or "Untitled", limit=42),
        state=state,
        detail=detail,
        updated_ms=int(updated_ms),
    )


def active_stale_seconds():
    value = os.environ.get("CLAUDE_DESKTOP_STATUS_ACTIVE_STALE_SECONDS", "1800")
    try:
        return max(60, int(value))
    except ValueError:
        return 1800


def iter_recent_session_files(session_root, now, window_hours):
    cutoff = now - window_hours * 3600
    try:
        accounts = list(os.scandir(session_root))
    except OSError:
        return
    for account in accounts:
        if not account.is_dir(follow_symlinks=False):
            continue
        try:
            organizations = list(os.scandir(account.path))
        except OSError:
            continue
        for organization in organizations:
            if not organization.is_dir(follow_symlinks=False):
                continue
            try:
                files = list(os.scandir(organization.path))
            except OSError:
                continue
            for entry in files:
                if not entry.name.startswith("local_") or not entry.name.endswith(".json"):
                    continue
                try:
                    stat = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.st_mtime >= cutoff:
                    yield Path(entry.path), stat


def read_json(path):
    try:
        with path.open(encoding="utf-8") as file:
            value = json.load(file)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def summarize_metadata(metadata):
    keys = (
        "sessionId",
        "title",
        "isArchived",
        "cliSessionId",
        "unarchivedCliSessionId",
        "cwd",
        "originCwd",
        "gitAnchors",
        "error",
        "errorAt",
        "completedTurns",
        "latestUserFrameAt",
        "lastTurnEdgeAt",
        "lastActivityAt",
        "lastFocusedAt",
        "createdAt",
        "scheduledTaskId",
    )
    summary = {key: metadata.get(key) for key in keys if key in metadata}
    post_turn_summary = metadata.get("postTurnSummary")
    if isinstance(post_turn_summary, dict):
        summary["postTurnSummary"] = {
            key: post_turn_summary.get(key)
            for key in ("status_category", "status_detail", "needs_action", "summarizes_uuid")
            if key in post_turn_summary
        }
    return summary


def load_metadata_cache(path):
    if path is None:
        return {}
    data = read_json(path)
    if not data or data.get("version") != 3 or not isinstance(data.get("entries"), dict):
        return {}
    return data["entries"]


def write_metadata_cache(path, entries):
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        with temporary.open("w", encoding="utf-8") as file:
            json.dump({"version": 3, "entries": entries}, file, separators=(",", ":"))
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except OSError:
        pass


def collect_sessions(session_root, transcript_root, now=None, window_hours=12, cache_file=None):
    now = time.time() if now is None else now
    cache_entries = load_metadata_cache(cache_file)
    next_cache_entries = {}
    cache_dirty = False
    groups = {}
    for path, stat in iter_recent_session_files(session_root, now, window_hours):
        cache_key = str(path)
        cached = cache_entries.get(cache_key)
        if (
            isinstance(cached, dict)
            and cached.get("mtime_ns") == stat.st_mtime_ns
            and cached.get("size") == stat.st_size
            and isinstance(cached.get("metadata"), dict)
        ):
            metadata = cached["metadata"]
        else:
            metadata = read_json(path)
            if metadata is None:
                continue
            metadata = summarize_metadata(metadata)
            cached = {"metadata": metadata}
            cache_dirty = True

        transcript_path = None
        cached_transcript_path = cached.get("transcript_path")
        if isinstance(cached_transcript_path, str):
            candidate = Path(cached_transcript_path)
            if candidate.exists():
                transcript_path = candidate
        if transcript_path is None:
            cli_session_id = metadata.get("cliSessionId") or metadata.get("unarchivedCliSessionId")
            transcript_path = transcript_path_for(
                transcript_root,
                cli_session_id if isinstance(cli_session_id, str) else "",
                metadata.get("cwd") if isinstance(metadata.get("cwd"), str) else "",
            )

        next_entry = {
            "mtime_ns": stat.st_mtime_ns,
            "size": stat.st_size,
            "metadata": metadata,
        }
        if transcript_path is not None:
            next_entry["transcript_path"] = str(transcript_path)
        next_cache_entries[cache_key] = next_entry
        if next_entry != cached:
            cache_dirty = True

        if metadata.get("isArchived") is True or metadata.get("scheduledTaskId"):
            continue
        status = classify_session(metadata, transcript_path, now)
        key = f"session:{status.session_id or status.title}"
        previous = groups.get(key)
        if previous is None or status.updated_ms >= previous.updated_ms:
            groups[key] = status

    if set(next_cache_entries) != set(cache_entries):
        cache_dirty = True
    if cache_dirty:
        write_metadata_cache(cache_file, next_cache_entries)

    return sorted(
        groups.values(),
        key=lambda session: (STATE_ORDER.get(session.state, 99), -session.updated_ms, session.title),
    )


def project_statuses(sessions):
    best = {}
    for session in sessions:
        rank = (STATE_ORDER.get(session.state, 99), -session.updated_ms)
        current = best.get(session.project)
        if current is None or rank < (STATE_ORDER.get(current.state, 99), -current.updated_ms):
            best[session.project] = session
    return sorted(
        best.values(),
        key=lambda session: (STATE_ORDER.get(session.state, 99), -session.updated_ms, session.project),
    )


def render_xbar(sessions):
    if not sessions:
        return ""

    parts = []
    for session in project_statuses(sessions):
        label = STATE_STYLE.get(session.state, STATE_STYLE["unknown"])[2]
        parts.append(f"{session.project}: {label}")

    lines = [f"{CLAUDE_ICON} {' │ '.join(parts)} | color={CLAUDE_COLOR}", "---"]
    for session in sessions[:12]:
        icon, color, label = STATE_STYLE.get(session.state, STATE_STYLE["unknown"])
        updated = ""
        if session.updated_ms:
            updated = datetime.fromtimestamp(session.updated_ms / 1000).strftime("%H:%M")
        text = f"{icon} {session.title} · {label}"
        if updated:
            text += f" {updated}"
        if session.detail:
            text += f" · {session.detail}"
        text = compact_text(text, limit=110)
        lines.append(
            f"{text} | color={color} shell=open param1=-a param2=Claude terminal=false"
        )
    if len(sessions) > 12:
        lines.append(f"… {len(sessions) - 12} more sessions | color=#8b949e")
    lines.append("---")
    lines.append("Open Claude | shell=open param1=-a param2=Claude terminal=false")
    lines.append("Refresh | refresh=true")
    return "\n".join(lines) + "\n"


def parse_args(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--session-root",
        type=Path,
        default=Path.home() / "Library/Application Support/Claude/claude-code-sessions",
    )
    parser.add_argument(
        "--transcript-root",
        type=Path,
        default=Path.home() / ".claude/projects",
    )
    parser.add_argument("--window-hours", type=float, default=12)
    cache_home = os.environ.get("XDG_CACHE_HOME")
    cache_base = Path(cache_home) if cache_home else Path.home() / ".cache"
    parser.add_argument(
        "--cache-file",
        type=Path,
        default=cache_base / "claude-desktop-abar-status" / "metadata-cache.json",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    sessions = collect_sessions(
        args.session_root,
        args.transcript_root,
        window_hours=args.window_hours,
        cache_file=args.cache_file,
    )
    sys.stdout.write(render_xbar(sessions))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
