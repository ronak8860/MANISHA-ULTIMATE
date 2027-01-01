"""Small compatibility types ported from FreeFall's MIT-licensed event layer.

Copyright (c) 2026 Freefall contributors. Adapted for MANISHA; see
third_party/freefall/LICENSE. The original command planner is intentionally
not copied: MANISHA retains its own task and permission policy.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass


@dataclass
class OSEvent:
    kind: str
    x: float | None = None
    y: float | None = None
    button: str = "left"
    click_state: int = 1
    keycode: int | None = None
    key: str | None = None
    flags: int = 0
    text: str | None = None
    dx: int = 0
    dy: int = 0
    ms: int = 0


_JOINER = "\u200d"
_VARIATION = {"\ufe0e", "\ufe0f"}
_SKIN_TONES = range(0x1F3FB, 0x1F400)
_REGIONAL = range(0x1F1E6, 0x1F200)


def _clusters(text: str) -> list[str]:
    """Keep combining marks, emoji sequences and flag pairs in one cluster."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        j = i + 1
        while j < n:
            ch = text[j]
            if (
                ch == _JOINER
                or ch in _VARIATION
                or ord(ch) in _SKIN_TONES
                or unicodedata.category(ch)[0] == "M"
                or text[j - 1] == _JOINER
            ):
                j += 1
                continue
            break
        if j == i + 1 and ord(text[i]) in _REGIONAL and i + 1 < n and ord(text[i + 1]) in _REGIONAL:
            j = i + 2
        out.append(text[i:j])
        i = j
    return out



def _units(text: str) -> int:
    """Count UTF-16 code units, matching the Win32 Unicode input path."""
    return sum(2 if ord(char) > 0xFFFF else 1 for char in text)


def type_chunks(text: str, limit: int = 32) -> list[str]:
    """Split bounded text between grapheme clusters, never between normal glyphs."""
    if limit < 1:
        raise ValueError("Text chunk limit must be positive.")
    out: list[str] = []
    current: list[str] = []
    used = 0
    for cluster in _clusters(text):
        size = _units(cluster)
        if size > limit:
            if current:
                out.append("".join(current))
                current, used = [], 0
            for char in cluster:
                char_units = _units(char)
                if used + char_units > limit and current:
                    out.append("".join(current))
                    current, used = [], 0
                current.append(char)
                used += char_units
            continue
        if used + size > limit and current:
            out.append("".join(current))
            current, used = [], 0
        current.append(cluster)
        used += size
    if current:
        out.append("".join(current))
    return out
