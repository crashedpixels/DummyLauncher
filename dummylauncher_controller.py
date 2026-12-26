"""
Per-game controller settings, through DummyPSC (psctrl) on this computer: PlayStation or Xbox mode and the
lightbar color. They're set before the game starts, because many games only look for controllers then, and
put back when it ends.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import urllib.error
import urllib.request
from typing import Dict, Iterator, Optional

import dummylauncher_core as core

PSCTRL_URL = "http://127.0.0.1:8741"
RESTORE_PATH = core.CONFIG_DIR / "controller.json"  # what to put back, in case we're killed before the game ends
MODES = ("sony", "xbox")


def clean(mode: str, color: str) -> Dict[str, str]:
    """Check settings from the page. Empty ones are left out: the controller stays as it is."""
    mode, color = mode.strip().lower(), color.strip().lower()
    if mode and mode not in MODES:
        raise ValueError("The controller type must be PlayStation or Xbox.")
    if color and not re.fullmatch(r"#[0-9a-f]{6}", color):
        raise ValueError("The lightbar color must look like #ff8800.")
    return {k: v for k, v in (("output_mode", mode), ("lightbar_color", color)) if v}


def _psctrl(path: str, body: Optional[Dict] = None) -> Dict[str, str]:
    """Returns psctrl's settings."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(PSCTRL_URL + path, data=data, headers={"Content-Type": "application/json"})
    # Never through a proxy: this is our own computer
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=3) as reply:
        return json.load(reply)["config"]


def _put_back(saved: Dict) -> None:
    now = _psctrl("/api/status")
    # Leave alone what was changed by hand during the game
    back = {k: v for k, v in saved["before"].items() if now.get(k) == saved["set"][k]}
    if back:
        _psctrl("/api/config", back)
    RESTORE_PATH.unlink(missing_ok=True)


def _in_use() -> bool:
    """Whether another running game has set the controller. Tidies up after one whose launcher was killed."""
    saved = core.load_json(RESTORE_PATH, None)
    if not isinstance(saved, dict):
        return False
    started = core.process_start(saved.get("pid") or 0)
    if started is not None and started == saved.get("started"):
        return True
    _put_back(saved)
    return False


@contextlib.contextmanager
def settings_for(entry: core.GameEntry) -> Iterator[None]:
    """Use the game's controller settings while it runs. The game starts regardless of what goes wrong here."""
    saved = None
    try:
        if (entry.controller or RESTORE_PATH.exists()) and not _in_use() and entry.controller:
            now = _psctrl("/api/status")
            change = {k: v for k, v in entry.controller.items() if now.get(k) != v}
            if change:
                saved = {"pid": os.getpid(), "started": core.process_start(os.getpid()),
                         "before": {k: now.get(k, "") for k in change}, "set": change}
                core.save_json(RESTORE_PATH, saved)
                _psctrl("/api/config", change)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        core.warn(f"controller settings not used, is DummyController open? ({exc})")
    try:
        yield
    finally:
        if saved:
            try:
                _put_back(saved)
            except (OSError, ValueError, KeyError, TypeError) as exc:  # tried again before the next game
                core.warn(f"controller settings not put back: {exc}")
