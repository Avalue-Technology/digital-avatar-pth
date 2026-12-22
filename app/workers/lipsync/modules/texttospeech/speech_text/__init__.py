"""Deterministic speech-only text preparation; no model or network dependency."""
from .core import SpeechText, normalize_for_speech

__all__ = ["SpeechText", "normalize_for_speech"]
