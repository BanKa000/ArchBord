#!/usr/bin/env python3
"""Supply a compact, live shortcut tooltip for one Waybar module."""

import argparse
from html import escape
import json
import subprocess
from textwrap import shorten

GROUPS = {
    "apps": ("Приложения", "󰀻"),
    "windows": ("Окна", "󰖲"),
    "system": ("Система", "󰒓"),
    "other": ("Прочее", "󰌌"),
}
HIDDEN_SECTIONS = {"Рабочие пространства", "Рабочие столы", "Мультимедиа"}
WORKSPACE_DISPATCHERS = {
    "workspace", "movetoworkspace", "movetoworkspacesilent",
    "togglespecialworkspace", "workspaceopt",
}
MODIFIERS = (
    (64, "Super"), (4, "Ctrl"), (8, "Alt"), (1, "Shift"),
    (2, "Caps"), (16, "Mod2"), (32, "Mod3"), (128, "Mod5"),
)
KEY_NAMES = {
    "left": "←", "right": "→", "up": "↑", "down": "↓", "print": "PrtSc",
    "space": "Space", "mouse:272": "ЛКМ", "mouse:273": "ПКМ", "mouse:274": "СКМ",
    "mouse_up": "Колесо ↑", "mouse_down": "Колесо ↓",
}
QUERY_ERRORS = (OSError, ValueError, subprocess.SubprocessError)


def hyprctl(*args):
    result = subprocess.run(
        ["hyprctl", "-j", *args], capture_output=True, text=True, check=True, timeout=2
    )
    return json.loads(result.stdout)


def read_bindings(group):
    section_name = GROUPS[group][0]
    sections = {name for name, _ in GROUPS.values()}
    for bind in hyprctl("binds"):
        key = bind.get("key", "")
        dispatcher = bind.get("dispatcher", "")
        description = bind.get("description", "").strip()
        section, separator, label = description.partition(" | ")
        if (
            section in HIDDEN_SECTIONS
            or dispatcher in WORKSPACE_DISPATCHERS
            or key.startswith(("XF86Audio", "XF86MonBrightness"))
        ):
            continue
        if not separator or section not in sections:
            section, label = "Прочее", description
        if section != section_name:
            continue

        modifiers = [name for flag, name in MODIFIERS if bind.get("modmask", 0) & flag]
        if not key:
            code = bind.get("keycode")
            key = f"code:{code}" if code else "Любая" if bind.get("catch_all") else ""
        key = KEY_NAMES.get(key.lower(), key.upper() if len(key) == 1 else key)
        shortcut = "+".join(filter(None, (*modifiers, key))) or "Модификаторы"
        title = label or " ".join(filter(None, (dispatcher, bind.get("arg"))))
        title = title or "Действие Hyprland"
        submap = bind.get("submap")
        if submap and submap not in ("global", "reset"):
            title = f"[{submap}] {title}"
        if bind.get("release"):
            title += " (отпускание)"
        yield shortcut, shorten(title, width=44, placeholder="…")

    if group == "system":
        try:
            options = hyprctl("getoption", "input:kb_options").get("str", "")
        except QUERY_ERRORS:
            options = ""
        if "grp:win_space_toggle" in {option.strip() for option in options.split(",")}:
            yield "Super+Space", "Сменить раскладку"


def format_tooltip(title, rows):
    lines = [f"<span foreground='#f5f5f5'><b>{escape(title)}</b></span>"]
    for key, description in rows:
        lines.append(
            f"<span foreground='#ff7474' weight='semibold'>{escape(key)}</span>"
            f"  ·  {escape(description)}"
        )
    return "<small>" + "\n".join(lines) + "</small>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=GROUPS)
    group = parser.parse_args().group
    title, icon = GROUPS[group]
    try:
        rows = list(dict.fromkeys(read_bindings(group)))
        status = {"text": icon, "tooltip": format_tooltip(title, rows), "class": "hint"}
        if not rows:
            status = {"text": ""}
    except QUERY_ERRORS:
        status = {"text": ""} if group == "other" else {
            "text": icon, "tooltip": f"{title}\nСочетания недоступны", "class": "error",
        }
    print(json.dumps(status, ensure_ascii=False))


if __name__ == "__main__":
    main()
