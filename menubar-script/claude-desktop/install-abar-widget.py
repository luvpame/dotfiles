#!/usr/bin/env python3

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

WIDGET_NAME = "Claude Desktop"
WIDGET_COMMAND = str(
    Path.home() / ".dotfiles/menubar-script/claude-desktop/abar-status.py"
)
CONFIG_PATH = Path.home() / ".a-barrc"


def display_sections(display):
    for bar_name in ("topBar", "bottomBar"):
        bar = display.get(bar_name)
        if not isinstance(bar, dict):
            continue
        for section_name in ("left", "center", "right"):
            section = bar.get(section_name)
            if isinstance(section, list):
                yield bar_name, section_name, section


def layout_sections(profile):
    layout = profile.get("multiDisplayLayout")
    if not isinstance(layout, dict):
        return
    displays = layout.get("displays")
    if not isinstance(displays, list):
        return
    for display in displays:
        if not isinstance(display, dict):
            continue
        for bar_name, section_name, section in display_sections(display):
            yield display, bar_name, section_name, section


def remove_widget_instances(profile, target_index, widget_count):
    for _, _, _, section in layout_sections(profile):
        kept = []
        for item in section:
            if item.get("identifier") == "user-widget":
                index = item.get("userWidgetIndex")
                if (
                    index == target_index
                    or not isinstance(index, int)
                    or index < 0
                    or index >= widget_count
                ):
                    continue
            kept.append(item)
        section[:] = kept


def profiles(config):
    return [profile for profile in config.get("profiles", []) if isinstance(profile, dict)]


def widget_instance(index, instance_id=None):
    return {
        "enabled": True,
        "id": instance_id or str(uuid.uuid4()).upper(),
        "identifier": "user-widget",
        "showIcon": True,
        "userWidgetIndex": index,
    }


def existing_instance_ids(profile, index):
    ids = {}
    for display, _, _, section in layout_sections(profile):
        display_id = display.get("id")
        if not isinstance(display_id, str):
            continue
        for item in section:
            if item.get("identifier") == "user-widget" and item.get("userWidgetIndex") == index:
                ids.setdefault(display_id, item.get("id"))
                break
    return ids


def insert_widget_instances(profile, index, instance_ids=None):
    layout = profile.get("multiDisplayLayout")
    displays = layout.get("displays") if isinstance(layout, dict) else None
    if not isinstance(displays, list):
        raise ValueError("a-bar profile has no displays")

    for display in displays:
        if not isinstance(display, dict):
            continue
        sections = list(display_sections(display))
        target = None
        insert_at = None
        for _, _, section in sections:
            for position, item in enumerate(section):
                if item.get("identifier") == "aerospace-process":
                    target = section
                    insert_at = position + 1
                    break
            if target is not None:
                break
        if target is None:
            for _, section_name, section in sections:
                if section_name == "left":
                    target = section
                    insert_at = len(section)
                    break
        if target is None:
            if not sections:
                continue
            target = sections[0][2]
            insert_at = len(target)
        display_id = display.get("id")
        existing_id = instance_ids.get(display_id) if instance_ids else None
        target.insert(insert_at, widget_instance(index, existing_id))


def install_config(config, command):
    widgets = config.setdefault("userWidgets", [])
    if not isinstance(widgets, list):
        raise ValueError("userWidgets is not a list")

    index = None
    existing = None
    for position, widget in enumerate(widgets):
        if widget.get("name") == WIDGET_NAME or widget.get("command") == command:
            index = position
            existing = widget
            break

    if existing is None:
        index = len(widgets)
        existing = {"id": str(uuid.uuid4()).upper()}
        widgets.append(existing)

    existing.update(
        {
            "name": WIDGET_NAME,
            "command": command,
            "refreshInterval": 5,
            "isActive": True,
            "backgroundColor": None,
            "hideWhenEmpty": True,
            "cycleDuration": 4,
        }
    )
    config_profiles = profiles(config)
    if not config_profiles:
        raise ValueError("no a-bar profile found")
    for profile in config_profiles:
        instance_ids = existing_instance_ids(profile, index)
        remove_widget_instances(profile, index, len(widgets))
        insert_widget_instances(profile, index, instance_ids)
    return config


def read_config(path):
    with path.open(encoding="utf-8") as file:
        config = json.load(file)
    if not isinstance(config, dict):
        raise ValueError("a-bar config is not an object")
    return config


def write_config(path, config):
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump(config, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def abar_running():
    result = subprocess.run(["pgrep", "-x", "a-bar"], capture_output=True)
    return result.returncode == 0


def quit_abar():
    if not abar_running():
        return
    subprocess.run(
        ["osascript", "-e", 'tell application "a-bar" to quit'],
        capture_output=True,
        check=False,
    )
    deadline = time.time() + 5
    while time.time() < deadline:
        if not abar_running():
            return
        time.sleep(0.1)
    raise RuntimeError("a-bar did not quit")


def launch_abar():
    subprocess.run(["open", "-a", "a-bar"], check=True)
    deadline = time.time() + 5
    while time.time() < deadline:
        if abar_running():
            return
        time.sleep(0.1)
    raise RuntimeError("a-bar did not start")


def refresh_widget():
    deadline = time.time() + 5
    result = None
    while time.time() < deadline:
        result = subprocess.run(
            [
                "osascript",
                "-e",
                f'tell application "a-bar" to refresh "{WIDGET_NAME}"',
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return result
        time.sleep(0.2)
    return result


def parse_args(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--command", default=WIDGET_COMMAND)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-restart", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if not args.config.exists():
        raise SystemExit(f"a-bar config not found: {args.config}")

    config = install_config(read_config(args.config), args.command)
    if args.dry_run:
        json.dump(config, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return 0

    was_running = abar_running()
    if not args.no_restart:
        quit_abar()
    elif was_running:
        raise SystemExit("a-bar is running; stop it or omit --no-restart")

    backup_path = args.config.with_name(f"{args.config.name}.claude-widget-backup")
    shutil.copy2(args.config, backup_path)
    write_config(args.config, config)

    if not args.no_restart:
        launch_abar()
        result = refresh_widget()
        if result.returncode != 0:
            raise SystemExit(result.stderr.strip() or "failed to refresh a-bar widget")
    print(f"Installed a-bar widget: {WIDGET_NAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
