#!/usr/bin/env python3
"""Launch a provisioned Digital Avatar scenario."""

import argparse
import json
import os
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    args = parser.parse_args()
    settings = ROOT / "local-scenarios.json"
    if not settings.is_file():
        parser.error("run the online scenario provisioning step first")
    selected = json.loads(settings.read_text(encoding="utf-8"))[args.scenario]
    if type(selected["kb_id"]) is not int or selected["kb_id"] <= 0:
        parser.error("invalid provisioned knowledge base ID")
    if not re.fullmatch(r"wav2lip_avatar_[A-Za-z0-9_]+_256", selected["skin_id"]):
        parser.error("invalid provisioned avatar ID")
    definition = SCENARIOS[args.scenario]
    app = ROOT / "app"
    launcher = ROOT / "launchers" / f"start_avatar_{args.scenario}.sh"
    prompt = ROOT / "scenarios" / args.scenario / definition["prompt"]
    environment = {
        **os.environ,
        "AVATAR_APP": str(app),
        "AVATAR_PROMPT_FILE": str(prompt),
        "AVATAR_KB_ID": str(selected["kb_id"]),
        "AVATAR_KB_NAME": definition["kb_name"],
        "AVATAR_SKIN_ID": selected["skin_id"],
    }
    os.execvpe("/bin/bash", ["bash", str(launcher)], environment)


if __name__ == "__main__":
    main()
