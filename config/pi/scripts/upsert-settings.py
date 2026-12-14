#!/usr/bin/env python3
import argparse
import json
import os
import tempfile
from pathlib import Path


def read_json_object(path, label, required=False):
    if not path.exists():
        if required:
            raise TypeError(f"{label} does not exist: {path}")
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TypeError(f"cannot read {label} {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TypeError(f"{label} must be a JSON object: {path}")
    return data


def write_json(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    existing_mode = path.stat().st_mode & 0o777 if path.exists() else mode
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        delete=False,
    ) as temp:
        json.dump(data, temp, ensure_ascii=False, indent=2)
        temp.write("\n")
        temp_path = Path(temp.name)
    os.chmod(temp_path, existing_mode)
    os.replace(temp_path, path)


def merged_settings(managed, target, previous_keys):
    managed_keys = set(managed)
    stale_keys = previous_keys - managed_keys

    merged = dict(target)
    for key in sorted(stale_keys):
        merged.pop(key, None)
    for key, value in managed.items():
        merged[key] = value
    return merged, managed_keys, stale_keys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--managed", type=Path, required=True)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        managed = read_json_object(args.managed, "managed Pi settings", required=True)
        target = read_json_object(args.target, "Pi settings")
        state = read_json_object(args.state, "Pi dotfiles state")
    except TypeError as exc:
        parser.exit(1, f"error: {exc}\n")

    previous_value = state.get("managedKeys", [])
    previous_keys = set(previous_value) if isinstance(previous_value, list) else set()
    merged, managed_keys, stale_keys = merged_settings(managed, target, previous_keys)

    target_before = json.dumps(target, sort_keys=True, ensure_ascii=False)
    target_after = json.dumps(merged, sort_keys=True, ensure_ascii=False)
    state_before = json.dumps(state, sort_keys=True, ensure_ascii=False)
    next_state = {"managedKeys": sorted(managed_keys)}
    state_after = json.dumps(next_state, sort_keys=True, ensure_ascii=False)

    if target_before == target_after and state_before == state_after:
        print("Pi settings are already up to date.")
        return 0

    if args.dry_run:
        print(f"Would update Pi settings in {args.target}.")
        if stale_keys:
            print(f"Would remove stale managed keys: {', '.join(sorted(stale_keys))}")
        return 0

    write_json(args.target, merged)
    write_json(args.state, next_state)
    print(f"Updated Pi settings in {args.target}.")
    if stale_keys:
        print(f"Removed stale managed keys: {', '.join(sorted(stale_keys))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
