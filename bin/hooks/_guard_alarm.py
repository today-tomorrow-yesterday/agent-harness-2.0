"""_guard_alarm.py -- a guard that crashes still lets the tool call through, but now it says so.

Not a hook (leading underscore; never registered). stdlib only and nothing runs at import time:
the guards import this on every tool call.

Every guard fails open; report() adds the missing signal when a guard crashes:
  - one line in forge/locks/guard-crash-<name>.stamp and one state-gated alert through
    harness_common.alert,
  - at most once an hour per guard, so a crashing guard cannot flood logs or slow commands,
  - never raises and never changes the guard's answer.
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

BIN = Path(__file__).resolve().parents[1]
STAMPS = BIN.parent / "forge" / "locks"
QUIET_S = 3600


def report(guard: str, exc, where: str = "") -> None:
    """Record that `guard` crashed (`exc` is the exception or a short text). Never raises."""
    try:
        stamp = STAMPS / ("guard-crash-" + re.sub(r"[^A-Za-z0-9_.-]", "_", guard) + ".stamp")
        try:
            if time.time() - stamp.stat().st_mtime < QUIET_S:
                return
        except OSError:
            pass
        detail = exc if isinstance(exc, str) else f"{type(exc).__name__}: {exc}"
        message = ("guard crashed and let the tool call through (error)"
                   + (f" in {where}" if where else "") + f": {detail}")[:400]
        STAMPS.mkdir(parents=True, exist_ok=True)
        stamp.write_text(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {message}\n", encoding="utf-8")
        if str(BIN) not in sys.path:
            sys.path.insert(0, str(BIN))
        import harness_common as hc  # noqa: PLC0415
        hc.alert(f"guard:{guard}", message)
    except Exception:  # noqa: BLE001 -- the alarm must never be the reason a tool call dies
        pass
