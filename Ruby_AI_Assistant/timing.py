"""
Ruby AI turn timing
===================
Oru voice turn-la enge neram poagudhu nu chinna log print pannum.

Example output:
  [TIMING] mic 1.42s | stt 0.86s | brain 2.10s | tts_first 2.65s | tts_total 5.10s | => reply start 7.03s

Off panna: .env la RUBY_TIMING=0
"""

from __future__ import annotations

import os
import time

SHOW = os.getenv("RUBY_TIMING", "1").strip().lower() not in ("0", "off", "no", "false")

_current: dict[str, float] = {}

# Ithu vandhu "user pesi mudicha" -> "reply kettadhu" varai ulla main phases
_REPLY_KEYS = ("mic", "stt", "brain", "tts_first")
_ORDER = ("mic", "stt", "brain", "tts_first", "tts_total", "tts_gen", "action", "other")


def reset() -> None:
    _current.clear()


def add(name: str, seconds: float) -> None:
    if seconds is None:
        return
    _current[name] = _current.get(name, 0.0) + round(float(max(seconds, 0.0)), 2)


def since(name: str, started: float) -> None:
    add(name, time.perf_counter() - started)


class Phase:
    """`with timing.Phase("brain"):` - block mudinja udane time add aagum."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.started = 0.0

    def __enter__(self) -> "Phase":
        self.started = time.perf_counter()
        return self

    def __exit__(self, *exc: object) -> None:
        since(self.name, self.started)


def report(prefix: str = "[TIMING]") -> str:
    """Ippo irukkura timings-ah oru line-a print pannu."""
    if not SHOW or not _current:
        return ""

    keys = [k for k in _ORDER if k in _current] + [k for k in _current if k not in _ORDER]
    parts = []
    total = 0.0
    for key in keys:
        value = _current[key]
        parts.append(f"{key} {value:.2f}s")
        if key in _REPLY_KEYS:
            total += value

    line = f"{prefix} " + " | ".join(parts)
    if total > 0:
        line += f" | => reply start {total:.2f}s"
    print(line, flush=True)
    return line
