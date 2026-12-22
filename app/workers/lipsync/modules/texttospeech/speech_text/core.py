"""Rules operate on the TTS request only, never on displayed text or history."""
from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import unicodedata

_ROOT = Path(__file__).parent / "profiles"
_DIGITS = "零一二三四五六七八九"
_LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (
    "欸", "逼", "西", "滴", "伊", "艾夫", "吉", "欸取", "愛", "傑", "開",
    "艾爾", "艾姆", "恩", "歐", "批", "丘", "阿爾", "艾斯", "踢", "優",
    "維", "達布溜", "艾克斯", "歪", "茲",
)))
_SYMBOLS = {"@": "小老鼠", ".": "點", "-": "連字號", "_": "底線",
            "/": "斜線", ":": "冒號", "+": "加號", "?": "問號", "=": "等號",
            "&": "與號", "%": "百分號", "#": "井號"}


@dataclass(frozen=True)
class SpeechText:
    original: str
    spoken: str
    profile: str
    rules: tuple[str, ...] = ()
    unknown_terms: tuple[str, ...] = ()


@lru_cache(maxsize=16)
def _profile(name):
    if not re.fullmatch(r"[a-z0-9_-]+", name):
        raise ValueError("Invalid speech profile name")
    with (_ROOT / "common_zh.json").open(encoding="utf-8") as stream:
        common = json.load(stream)
    with (_ROOT / (name + ".json")).open(encoding="utf-8") as stream:
        specific = json.load(stream)
    return {**common, **specific, "terms": {**common["terms"], **specific.get("terms", {})}}


def _number(number):
    value = int(number)
    if value < 10:
        return _DIGITS[value]
    if value < 100:
        tens, units = divmod(value, 10)
        return ("" if tens == 1 else _DIGITS[tens]) + "十" + (_DIGITS[units] if units else "")
    # Floors larger than 99 are not guessed; digit-by-digit remains exact.
    return "".join(_DIGITS[int(digit)] for digit in str(number))


def _digits(text):
    return "".join(_DIGITS[int(char)] if char.isascii() and char.isdigit() else char for char in text)


def _spell(text):
    return "，".join(_LETTERS.get(char.upper(), _DIGITS[int(char)] if char.isascii() and char.isdigit()
                    else _SYMBOLS.get(char, char)) for char in text if not char.isspace())


def normalize_for_speech(text, voice="zf_xiaoxiao", profile=None):
    """Chinese voices opt in automatically; env flag 0 bypasses all processing.

    Unknown Latin words are spelled, never deleted or semantically guessed.
    A profile's bare_basement_floors distinguishes hospital B1 from station gate B1.
    """
    name = profile or os.environ.get("DEMO_SPEECH_PROFILE", "hospital_zh_tw")
    if os.environ.get("DEMO_SPEECH_NORMALIZE", "1").lower() in {"0", "false", "off"}:
        return SpeechText(text, text, "disabled")
    if not str(voice).lower().startswith(("zf_", "zm_", "zh", "cmn")):
        return SpeechText(text, text, "non-chinese")
    config = _profile(name)
    used, unknown, protected = [], [], []
    out = unicodedata.normalize("NFKC", text)
    if out != text:
        used.append("unicode-width")

    def apply(rule, pattern, replacement, flags=0):
        nonlocal out
        out, count = re.subn(pattern, replacement, out, flags=flags)
        if count:
            used.append(rule)

    def protect(value):
        # No ASCII letters or digits in placeholders: later rules cannot alter them.
        protected.append(value)
        return "\ue000" + chr(0xE100 + len(protected) - 1) + "\ue001"

    apply("kb-heading", r"(?m)^[ \t]*[【\[]\s*KB[-_]\d+[A-Z]?[｜|:：]\s*([^\n】\]]+)[】\]]",
          lambda match: match[1] + "。", re.I)
    # URLs, email and hyphenated wireless identifiers must not be translated as words.
    aliases = {key.casefold(): value for key, value in config["terms"].items()}

    def literal(match):
        value = match[0]
        if "@" not in value and not re.match(r"https?://|www\.", value, re.I) and value.casefold() in aliases:
            return protect(aliases[value.casefold()])
        return protect(_spell(value))

    apply("literal-identifier", r"(?<![A-Za-z0-9_])(?:https?://[A-Za-z0-9._~:/?=@!$&%#+\-]+|www\.[A-Za-z0-9._/?=&%#+:\-]+|[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}|[A-Za-z][A-Za-z0-9]*-[A-Za-z][A-Za-z0-9_-]*)",
          literal, re.I)
    apply("wireless-term", r"(?<![A-Za-z0-9])Wi[- ]?Fi(?![A-Za-z0-9])", config["terms"]["Wi-Fi"], re.I)
    apply("phone", r"(?<!\d)(?:0\d{1,3}-\d{3,4}-\d{4}|09\d{8})(?!\d)",
          lambda match: protect("，".join(_digits(part) for part in match[0].split("-"))))
    apply("extension", r"(分機|分机)\s*([0-9]{2,8})(?!\d)",
          lambda match: match[1] + _digits(match[2]))
    apply("labelled-code", r"(?:檢票口|检票口|登機口|登机口|出口|候車區|候车区|停車區|停车区|車次|车次)\s*[A-Za-z][A-Za-z0-9]*|[A-Za-z][A-Za-z0-9]*\s*(?:檢票口|检票口|登機口|登机口|出口|候車區|候车区|停車區|停车区)",
          lambda match: re.sub(r"[A-Za-z][A-Za-z0-9]*", lambda code: _spell(code[0]), match[0]))

    # Profile entries are literal replacements, bounded by Latin letters/digits only.
    for original, replacement in sorted(config["terms"].items(), key=lambda item: -len(item[0])):
        pattern = r"(?<![A-Za-z0-9_])" + re.escape(original).replace(r"\ ", r"\s+") + r"(?![A-Za-z0-9_])"
        apply("term:" + original, pattern, replacement, re.I)

    def floor(match, basement=False):
        return ("地下" if basement else "") + _number(match["floor"]) + config["floor_suffix"]

    # Explicit floor units are meaningful in every profile.
    apply("basement-explicit", r"(?<![A-Za-z0-9])B\s*(?P<floor>[1-9]\d{0,2})\s*(?:F|樓|楼|層|层)(?![A-Za-z0-9])",
          lambda match: floor(match, True), re.I)
    if config["bare_basement_floors"]:
        apply("basement-floor", r"(?<![A-Za-z0-9])B\s*(?P<floor>[1-9]\d{0,2})(?![A-Za-z0-9]|\s*(?:檢票口|检票口|登機口|登机口|月台|站台|出口|車次|车次))",
              lambda match: floor(match, True), re.I)
    apply("aboveground-floor", r"(?<![A-Za-z0-9])(?P<floor>[1-9]\d{0,2})\s*F(?![A-Za-z0-9])",
          floor, re.I)
    apply("floor-prefix", r"(?<![A-Za-z0-9])F\s*(?P<floor>[1-9]\d{0,2})(?![A-Za-z0-9])", floor, re.I)

    # Preserve letter labels, rather than invent an ordinal/elevator name.
    apply("elevator-label", r"(?<![A-Za-z0-9])([A-Za-z])\s*(電梯|电梯)",
          lambda match: _LETTERS[match[1].upper()] + match[2])

    def clock(match):
        hour, minute = int(match[1]), int(match[2])
        if hour > 24 or minute > 59 or (hour == 24 and minute):
            return match[0]
        return _number(hour) + config["clock_hour"] + (_number(minute) + "分" if minute else "")

    apply("clock", r"(?<![0-9])([0-2]?\d):([0-5]\d)(?!\d)", clock)
    # Preserve bracketed information, replace only delimiters. Includes KB-like wrappers.
    apply("bracket-punctuation", r"[()\[\]{}<>（）［］｛｝【】〔〕〈〉《》「」『』]", "，")
    apply("markdown", r"[*`#]", "")

    def fallback(match):
        value = match[0]
        unknown.append(value)
        return _spell(value)

    apply("latin-spelling", r"[A-Za-z][A-Za-z0-9]*", fallback)
    # Final composition happens after all patterns so literal identifiers stay literal.
    for index, value in enumerate(protected):
        out = out.replace("\ue000" + chr(0xE100 + index) + "\ue001", value)
    out = out.translate(str.maketrans({",": "，", ";": "；", "!": "！", "?": "？"}))
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r"[，,]{2,}", "，", out).strip(" ，\n")
    if re.search(r"[A-Za-zＡ-Ｚａ-ｚ\ue000\ue001()\[\]{}<>（）【】]", out):
        raise ValueError("Speech conversion left an unresolved identifier")
    return SpeechText(text, out, name, tuple(dict.fromkeys(used)), tuple(dict.fromkeys(unknown)))
