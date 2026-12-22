"""CLI preview only; does not contact TTS or change application settings."""
import argparse
from dataclasses import asdict
import json
import sys
from . import normalize_for_speech

parser = argparse.ArgumentParser()
parser.add_argument("--text", help="Read stdin when omitted")
parser.add_argument("--voice", default="zf_xiaoxiao")
parser.add_argument("--profile", default=None)
args = parser.parse_args()
result = normalize_for_speech(args.text if args.text is not None else sys.stdin.read(), args.voice, args.profile)
print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
