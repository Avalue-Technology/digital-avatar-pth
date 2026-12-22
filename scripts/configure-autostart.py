#!/usr/bin/env python3
"""Install a GNOME login entry for one Digital Avatar scenario."""

import argparse
import os
from pathlib import Path
import re


SCENARIOS = (
    "hotel_en", "hotel_zh_cn", "hospital_en",
    "hospital_zh_tw", "train_station_en", "train_station_zh_cn",
)


def desktop_argument(arg):
    # The desktop entry string and its Exec field each interpret backslashes.
    if any(ord(char) < 32 or ord(char) == 127 for char in arg):
        raise ValueError("control characters are invalid in desktop paths")
    escaped = re.sub(r'(["`$\\])', r'\\\1', arg).replace("%", "%%")
    return '"' + escaped.replace("\\", "\\\\") + '"'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("run as the desktop user")
    root = Path(__file__).resolve().parents[1]
    launcher = root / "scripts" / "launch-scenario.py"
    if not all(path.is_file() for path in (launcher, root / "local-scenarios.json")):
        parser.error("run online scenario provisioning and test the launcher first")
    command = ["/usr/bin/python3", str(launcher), args.scenario]
    desktop_entry = "\n".join([
        "[Desktop Entry]", "Type=Application", "Name=Digital Avatar",
        "Exec=" + " ".join(desktop_argument(arg) for arg in command),
        "Terminal=false", "X-GNOME-Autostart-enabled=true", "",
    ])
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    if not config.is_absolute():
        parser.error("XDG_CONFIG_HOME must be absolute")
    entry = config / "autostart" / "demo-studio-digital-avatar.desktop"
    entry.parent.mkdir(parents=True, exist_ok=True)
    with entry.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(desktop_entry)
    print(f"Created {entry}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(f"Autostart setup failed: {error}") from error
