"""Optional STT-only script conversion; dictionaries live in this worker process."""
from pathlib import Path
from threading import RLock
from importlib.metadata import version
import sys

_converters = {}
_lock = RLock()
_version = None
MODES = ("original", "zh-TW", "zh-CN")


def initialize():
    global _version
    with _lock:
        if _converters:
            return status()
        vendor = Path(__file__).resolve().parents[1] / "thirdparty" / "opencc-python"
        if vendor.is_dir():
            sys.path.insert(0, str(vendor))
        try:
            from opencc import OpenCC
            loaded = {"zh-TW": OpenCC("s2tw.json"), "zh-CN": OpenCC("t2s.json")}
            assert loaded["zh-TW"].convert("请问车站在哪里？") == "請問車站在哪裡？"
            assert loaded["zh-CN"].convert("請問車站在哪裡？") == "请问车站在哪里？"
            _version = version("OpenCC")
        except Exception as error:
            raise RuntimeError(
                "OpenCC initialization failed. Run the update package's install-deps.sh "
                "for this STT worker and restart it."
            ) from error
        _converters.update(loaded)
        return status()


def status():
    return {"ready": len(_converters) == 2, "version": _version,
            "default_mode": "original", "modes": list(MODES)}


def convert_text(text, mode="original"):
    if mode not in MODES:
        raise ValueError("Unsupported OpenCC mode")
    if mode == "original":
        return text
    with _lock:
        if mode not in _converters:
            raise RuntimeError("OpenCC is not initialized")
        return _converters[mode].convert(text)


def convert_result(result, mode="original"):
    """Keep the existing response unchanged on bypass, including timestamps."""
    if mode not in MODES:
        raise ValueError("Unsupported OpenCC mode")
    if mode == "original":
        return result
    converted = {**result, "text": convert_text(result.get("text", ""), mode)}
    if "segments" in result:
        converted["segments"] = [
            {**segment, "text": convert_text(segment.get("text", ""), mode)}
            for segment in result["segments"]
        ]
    return converted
