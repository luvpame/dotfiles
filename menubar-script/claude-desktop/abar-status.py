#!/usr/bin/env python3

import argparse
import json
import os
import re
import struct
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

TERMINAL_SYSTEM_SUBTYPES = {"away_summary", "stop_hook_summary", "turn_duration"}
CLAUDE_ICON = "\uec82"
CLAUDE_COLOR = "#D97757"
ACTIVE_STATES = {"active", "starting"}
HEADER_STATES = {"error", "blocked", "review", "done"}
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
    read: bool = False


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


def local_session_read(metadata, state):
    if state == "error":
        transition_ms = max(
            numeric_ms(metadata.get("errorAt")),
            numeric_ms(metadata.get("lastTurnEdgeAt")),
        )
    else:
        transition_ms = max(
            numeric_ms(metadata.get("lastTurnEdgeAt")),
            numeric_ms(metadata.get("lastActivityAt")),
            numeric_ms(metadata.get("createdAt")),
        )
    return (
        transition_ms > 0
        and numeric_ms(metadata.get("lastFocusedAt")) > transition_ms
    )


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
        read=local_session_read(metadata, state),
    )


def active_stale_seconds():
    value = os.environ.get("CLAUDE_DESKTOP_STATUS_ACTIVE_STALE_SECONDS", "1800")
    try:
        return max(60, int(value))
    except ValueError:
        return 1800



class IndexedDBParseError(Exception):
    pass


def read_varint(buf, pos):
    result = 0
    shift = 0
    while pos < len(buf):
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if byte < 0x80:
            return result, pos
        shift += 7
        if shift > 63:
            raise IndexedDBParseError("varint too long")
    raise IndexedDBParseError("truncated varint")


def snappy_decompress(buf, pos=0):
    total, pos = read_varint(buf, pos)
    out = bytearray()
    while pos < len(buf) and len(out) < total:
        tag = buf[pos]
        pos += 1
        kind = tag & 3
        if kind == 0:
            length_tag = tag >> 2
            if length_tag < 60:
                length = length_tag + 1
            else:
                size = length_tag - 59
                if pos + size > len(buf):
                    raise IndexedDBParseError("truncated snappy literal length")
                length = int.from_bytes(buf[pos : pos + size], "little") + 1
                pos += size
            if pos + length > len(buf):
                raise IndexedDBParseError("truncated snappy literal")
            out.extend(buf[pos : pos + length])
            pos += length
            continue
        if kind == 1:
            length = ((tag >> 2) & 7) + 4
            if pos >= len(buf):
                raise IndexedDBParseError("truncated snappy copy")
            offset = ((tag >> 5) << 8) | buf[pos]
            pos += 1
        elif kind == 2:
            length = (tag >> 2) + 1
            if pos + 2 > len(buf):
                raise IndexedDBParseError("truncated snappy copy")
            offset = int.from_bytes(buf[pos : pos + 2], "little")
            pos += 2
        else:
            length = (tag >> 2) + 1
            if pos + 4 > len(buf):
                raise IndexedDBParseError("truncated snappy copy")
            offset = int.from_bytes(buf[pos : pos + 4], "little")
            pos += 4
        if offset <= 0 or offset > len(out):
            raise IndexedDBParseError("invalid snappy offset")
        start = len(out) - offset
        while length:
            take = min(length, len(out) - start)
            out.extend(out[start : start + take])
            start += take
            length -= take
    if len(out) != total:
        raise IndexedDBParseError("invalid snappy length")
    return bytes(out), pos


class V8ValueParser:
    def __init__(self, data, pos=0):
        self.data = data
        self.pos = pos
        self.refs = []

    def varint(self):
        value, self.pos = read_varint(self.data, self.pos)
        return value

    def zigzag(self):
        value = self.varint()
        return (value >> 1) ^ -(value & 1)

    def addref(self, value):
        self.refs.append(value)
        return value

    def parse(self):
        while self.pos < len(self.data) and self.data[self.pos] == 0:
            self.pos += 1
        if self.pos >= len(self.data):
            raise IndexedDBParseError("truncated value")
        tag = self.data[self.pos]
        self.pos += 1
        try:
            if tag == 0xFF:
                return ("version", self.varint())
            if tag in (0x30, 0x5F, 0x2D):
                return None
            if tag == 0x54:
                return True
            if tag == 0x46:
                return False
            if tag == ord("I"):
                return self.zigzag()
            if tag == ord("U"):
                return self.varint()
            if tag == ord("N"):
                value = struct.unpack_from("<d", self.data, self.pos)[0]
                self.pos += 8
                return value
            if tag == ord("D"):
                value = struct.unpack_from("<d", self.data, self.pos)[0]
                self.pos += 8
                return self.addref(("date", value))
            if tag == ord("y"):
                return self.addref(True)
            if tag == ord("x"):
                return self.addref(False)
            if tag == ord("n"):
                value = struct.unpack_from("<d", self.data, self.pos)[0]
                self.pos += 8
                return self.addref(value)
            if tag == ord("s"):
                return self.addref(self.parse())
            if tag == ord("?"):
                self.varint()
                return self.parse()
            if tag in (ord("t"), ord("u"), ord("E")):
                return self.addref(("external", self.varint()))
            if tag == ord('"'):
                length = self.varint()
                raw = self.data[self.pos : self.pos + length]
                self.pos += length
                return raw.decode("latin1")
            if tag == ord("c"):
                length = self.varint()
                raw = self.data[self.pos : self.pos + length]
                self.pos += length
                return raw.decode("utf-16le")
            if tag == ord("S"):
                length = self.varint()
                raw = self.data[self.pos : self.pos + length]
                self.pos += length
                return raw.decode("utf8")
            if tag == ord("^"):
                index = self.varint()
                if index >= len(self.refs):
                    raise IndexedDBParseError("invalid object reference")
                return self.refs[index]
            if tag == ord("o"):
                obj = {}
                self.addref(obj)
                while True:
                    if self.pos >= len(self.data):
                        raise IndexedDBParseError("truncated object")
                    if self.data[self.pos] == ord("{"):
                        self.pos += 1
                        self.varint()
                        break
                    key = self.parse()
                    value = self.parse()
                    try:
                        obj[key] = value
                    except TypeError:
                        obj[repr(key)] = value
                return obj
            if tag == ord("A"):
                arr = []
                self.addref(arr)
                length = self.varint()
                for _ in range(length):
                    arr.append(self.parse())
                while True:
                    if self.pos >= len(self.data):
                        raise IndexedDBParseError("truncated array")
                    if self.data[self.pos] == ord("$"):
                        self.pos += 1
                        self.varint()
                        self.varint()
                        break
                    self.parse()
                    self.parse()
                return arr
            if tag == ord("a"):
                arr = []
                self.addref(arr)
                self.varint()
                while True:
                    if self.pos >= len(self.data):
                        raise IndexedDBParseError("truncated sparse array")
                    if self.data[self.pos] == ord("@"):
                        self.pos += 1
                        self.varint()
                        self.varint()
                        break
                    key = self.parse()
                    arr.append((key, self.parse()))
                return arr
            if tag == ord(";"):
                result = {}
                self.addref(result)
                while True:
                    if self.data[self.pos] == ord(":"):
                        self.pos += 1
                        self.varint()
                        break
                    key = self.parse()
                    result[repr(key)] = self.parse()
                return result
            if tag == ord("'"):
                result = []
                self.addref(result)
                while True:
                    if self.data[self.pos] == ord(","):
                        self.pos += 1
                        self.varint()
                        break
                    result.append(self.parse())
                return result
            if tag in (ord("B"), ord("C")):
                length = self.varint()
                self.pos += length
                return self.addref(("arraybuffer", length))
            if tag == ord("~"):
                length = self.varint()
                self.varint()
                self.pos += length
                return self.addref(("arraybuffer", length))
            if tag == ord("V"):
                subtype = self.data[self.pos]
                self.pos += 1
                offset = self.varint()
                length = self.varint()
                flags = self.varint()
                return self.addref(("view", subtype, offset, length, flags))
            if tag == ord("R"):
                pattern = self.parse()
                flags = self.varint()
                return self.addref(("regexp", pattern, flags))
        except (UnicodeDecodeError, struct.error, IndexError) as error:
            raise IndexedDBParseError(str(error)) from error
        raise IndexedDBParseError(f"unsupported tag 0x{tag:02x}")


def parse_v8_object(data, pos):
    try:
        parser = V8ValueParser(data, pos)
        parser.parse()
        value = parser.parse()
    except IndexedDBParseError:
        return None
    return value if isinstance(value, dict) else None


def array_values(value):
    if not isinstance(value, list):
        return []
    if all(isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], int) for item in value):
        return [item[1] for item in sorted(value, key=lambda item: item[0])]
    return value


def leveldb_logical_records(path):
    try:
        data = path.read_bytes()
    except OSError:
        return []
    pos = 0
    physical = []
    while pos + 7 <= len(data):
        block_offset = pos % 32768
        if block_offset > 32768 - 7:
            pos += 32768 - block_offset
            continue
        length = int.from_bytes(data[pos + 4 : pos + 6], "little")
        record_type = data[pos + 6]
        pos += 7
        if length == 0 and record_type == 0:
            pos += (32768 - pos % 32768) % 32768
            continue
        if pos + length > len(data):
            break
        physical.append((record_type, data[pos : pos + length]))
        pos += length

    logical = []
    current = bytearray()
    for record_type, payload in physical:
        if record_type == 1:
            logical.append(payload)
        elif record_type == 2:
            current = bytearray(payload)
        elif record_type == 3:
            current.extend(payload)
        elif record_type == 4:
            current.extend(payload)
            logical.append(bytes(current))
            current = bytearray()
    return logical


def project_channel_from_record_key(record):
    marker = "project:chan_".encode("utf-16le")
    pos = record.find(marker)
    if pos < 0:
        return None
    pos += len(marker)
    chars = []
    while pos + 1 < len(record) and record[pos + 1] == 0:
        byte = record[pos]
        if not (48 <= byte <= 57 or 65 <= byte <= 90 or 97 <= byte <= 122):
            break
        chars.append(chr(byte))
        pos += 2
    return "chan_" + "".join(chars) if chars else None


def values_from_serialized_record(record):
    values = []
    positions = []
    start = 0
    while True:
        pos = record.find(b"\xff\x10o", start)
        if pos < 0:
            break
        positions.append(pos)
        start = pos + 1
    for pos in positions:
        value = parse_v8_object(record, pos)
        if value is not None:
            values.append(value)
        for compressed_pos in range(max(0, pos - 32), pos + 1):
            try:
                uncompressed, _ = snappy_decompress(record, compressed_pos)
            except IndexedDBParseError:
                continue
            if len(uncompressed) < 100:
                continue
            inner_pos = uncompressed.find(b"\xff\x10o")
            if inner_pos < 0:
                continue
            value = parse_v8_object(uncompressed, inner_pos)
            if value is not None:
                values.append(value)
    return values


def values_from_leveldb_log(path):
    values = []
    complete_channels = set()
    for record in reversed(leveldb_logical_records(path)):
        channel_id = project_channel_from_record_key(record)
        if channel_id in complete_channels:
            continue
        record_values = values_from_serialized_record(record)
        if channel_id and any(
            isinstance(value.get("tree"), dict)
            and isinstance(value["tree"].get("chat"), dict)
            and value["tree"]["chat"].get("rows")
            for value in record_values
        ):
            complete_channels.add(channel_id)
        values.extend(record_values)
    return values


def values_from_indexeddb_blob(path):
    try:
        data = path.read_bytes()
    except OSError:
        return []
    raw = data
    for start in range(20):
        try:
            uncompressed, end = snappy_decompress(data, start)
        except IndexedDBParseError:
            continue
        if end == len(data) and len(uncompressed) > 100:
            raw = uncompressed
            break
    interesting = b"cc-project-channels" in raw or b"project:chan_" in raw[:1000]
    if not interesting:
        return []
    pos = raw.find(b"\xff\x10o")
    if pos < 0:
        return []
    value = parse_v8_object(raw, pos)
    return [value] if value is not None else []


def iso_ms(value):
    if isinstance(value, (int, float)):
        return int(value)
    if not isinstance(value, str) or not value:
        return 0
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return 0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp() * 1000)


def summarize_project_row(row):
    bound_sessions = []
    for session in array_values(row.get("bound_sessions", [])):
        if isinstance(session, dict):
            bound_sessions.append(
                {
                    "id": session.get("id"),
                    "status_bucket": session.get("status_bucket"),
                    "title": compact_text(session.get("title"), limit=80),
                }
            )
    return {
        "id": row.get("id"),
        "body": compact_text(row.get("body"), limit=160),
        "created_ms": iso_ms(row.get("created_at")),
        "last_reply_ms": iso_ms(row.get("last_reply_at")),
        "resolved_ms": iso_ms(row.get("resolved_at")),
        "thread_status": row.get("thread_status"),
        "working": row.get("thread_any_session_working") is True,
        "preview": compact_text(row.get("thread_preview"), limit=120),
        "has_thread": row.get("has_thread") is True,
        "in_timeline": row.get("in_timeline") is not False,
        "has_unread": (
            row.get("has_unread") if isinstance(row.get("has_unread"), bool) else None
        ),
        "bound_sessions": bound_sessions,
    }


def extract_indexeddb_summary(value):
    projects = {}
    transcripts = {}
    client_state = value.get("clientState") if isinstance(value, dict) else None
    if isinstance(client_state, dict):
        for query in array_values(client_state.get("queries", [])):
            if not isinstance(query, dict):
                continue
            key = array_values(query.get("queryKey", []))
            if not key or key[0] != "cc-project-channels":
                continue
            data = query.get("state", {}).get("data")
            for project in array_values(data):
                if isinstance(project, dict) and isinstance(project.get("id"), str) and project.get("name"):
                    projects[project["id"]] = compact_text(project["name"], limit=32)

    conversation_uuid = value.get("conversationUuid") if isinstance(value, dict) else None
    if isinstance(conversation_uuid, str) and conversation_uuid.startswith("project:chan_"):
        channel_id = conversation_uuid[len("project:") :]
        tree = value.get("tree")
        chat = tree.get("chat") if isinstance(tree, dict) else None
        rows = chat.get("rows") if isinstance(chat, dict) else []
        summaries = []
        for row in array_values(rows):
            if isinstance(row, dict):
                summaries.append(summarize_project_row(row))
        if summaries:
            transcripts[channel_id] = summaries
    return {"projects": projects, "transcripts": transcripts}


def empty_indexeddb_summary():
    return {"projects": {}, "transcripts": {}}


def merge_indexeddb_summaries(target, source):
    target["projects"].update(source.get("projects", {}))
    for channel_id, rows in source.get("transcripts", {}).items():
        existing = target["transcripts"].setdefault(channel_id, {})
        for row in rows:
            row_id = row.get("id")
            if not row_id:
                continue
            updated = max(row.get("created_ms") or 0, row.get("last_reply_ms") or 0, row.get("resolved_ms") or 0)
            previous = existing.get(row_id)
            if previous is None or updated > previous[0]:
                existing[row_id] = (updated, row)


def scan_indexeddb_file(path):
    if path.suffix == ".log":
        values = values_from_leveldb_log(path)
    else:
        values = values_from_indexeddb_blob(path)
    merged = empty_indexeddb_summary()
    for value in values:
        merge_indexeddb_summaries(merged, extract_indexeddb_summary(value))
    condensed = {
        "projects": merged["projects"],
        "transcripts": {
            channel_id: [row for _, row in rows_by_id.values()]
            for channel_id, rows_by_id in merged["transcripts"].items()
        },
    }
    if not condensed["projects"] and not condensed["transcripts"]:
        return []
    return [condensed]


def load_project_cache(path):
    if path is None:
        return {}
    data = read_json(path)
    if not data or data.get("version") != 5 or not isinstance(data.get("entries"), dict):
        return {}
    return data["entries"]


def write_project_cache(path, entries):
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        with temporary.open("w", encoding="utf-8") as file:
            json.dump({"version": 5, "entries": entries}, file, separators=(",", ":"))
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except OSError:
        pass


def iter_indexeddb_files(indexeddb_root):
    leveldb_root = indexeddb_root / "https_claude.ai_0.indexeddb.leveldb"
    blob_root = indexeddb_root / "https_claude.ai_0.indexeddb.blob"
    for path in sorted(leveldb_root.glob("*.log")) + sorted(blob_root.glob("*/*/*")):
        try:
            stat = path.stat()
        except OSError:
            continue
        yield path, stat


def project_thread_state(row):
    bound_sessions = row.get("bound_sessions") or []
    session = bound_sessions[0] if bound_sessions else {}
    bucket = session.get("status_bucket")
    thread_status = row.get("thread_status")
    if row.get("working") or thread_status in {"running", "working", "active"}:
        return "active"
    if bucket == "failed":
        return "error"
    if bucket in {"blocked", "need_input"} and thread_status != "resolved":
        return "blocked"
    if thread_status == "resolved" or bucket == "completed" or thread_status == "idle":
        return "done"
    return "unknown"


def project_row_status(channel_id, project_name_value, row):
    bound_sessions = row.get("bound_sessions") or []
    session = bound_sessions[0] if bound_sessions else {}
    state = project_thread_state(row)
    title = session.get("title") or row.get("body") or "Untitled"
    updated_ms = max(
        row.get("created_ms") or 0,
        row.get("last_reply_ms") or 0,
        row.get("resolved_ms") or 0,
    )
    return SessionStatus(
        session_id=session.get("id") or row.get("id") or channel_id,
        project=project_name_value,
        title=compact_text(title, limit=42),
        state=state,
        detail=row.get("preview") or "",
        updated_ms=updated_ms,
        read=row.get("has_unread") is False,
    )


def collect_project_sessions(indexeddb_root, now=None, window_hours=12, cache_file=None):
    now = time.time() if now is None else now
    cache_entries = load_project_cache(cache_file)
    next_entries = {}
    cache_dirty = False
    merged = {"projects": {}, "transcripts": {}}
    for path, stat in iter_indexeddb_files(indexeddb_root):
        key = str(path)
        cached = cache_entries.get(key)
        if (
            isinstance(cached, dict)
            and cached.get("mtime_ns") == stat.st_mtime_ns
            and cached.get("size") == stat.st_size
            and isinstance(cached.get("summaries"), list)
        ):
            summaries = cached["summaries"]
        else:
            summaries = scan_indexeddb_file(path)
            cache_dirty = True
        next_entry = {"mtime_ns": stat.st_mtime_ns, "size": stat.st_size, "summaries": summaries}
        next_entries[key] = next_entry
        if next_entry != cached:
            cache_dirty = True
        for summary in summaries:
            merge_indexeddb_summaries(merged, summary)

    if set(next_entries) != set(cache_entries):
        cache_dirty = True
    if cache_dirty:
        write_project_cache(cache_file, next_entries)

    cutoff_ms = int((now - window_hours * 3600) * 1000)
    sessions = []
    for channel_id, rows_by_id in merged["transcripts"].items():
        project = merged["projects"].get(channel_id)
        if not project:
            continue
        for _, row in rows_by_id.values():
            if not row.get("has_thread") or not row.get("in_timeline") or not row.get("bound_sessions"):
                continue
            status = project_row_status(channel_id, project, row)
            if status.updated_ms >= cutoff_ms:
                sessions.append(status)
    return sorted(
        sessions,
        key=lambda session: (STATE_ORDER.get(session.state, 99), -session.updated_ms, session.title),
    )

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


def shows_in_header(session):
    return session.state in HEADER_STATES and not session.read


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
    for session in project_statuses(
        [session for session in sessions if shows_in_header(session)]
    ):
        label = STATE_STYLE.get(session.state, STATE_STYLE["unknown"])[2]
        parts.append(f"{session.project}: {label}")
    if not parts:
        return ""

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
    parser.add_argument(
        "--indexeddb-root",
        type=Path,
        default=Path.home() / "Library/Application Support/Claude/IndexedDB",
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
    sessions = collect_project_sessions(
        args.indexeddb_root,
        window_hours=args.window_hours,
        cache_file=args.cache_file.with_name("project-cache.json"),
    )
    if not sessions:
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
