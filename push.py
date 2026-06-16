"""A tiny local ledger that records what's already been pushed for a call.

This is the mechanism that makes the skill safe to re-run on a live account:
before creating anything remotely, push.py checks the ledger; after a successful
create, it records the remote id. Run the same call twice and the second run
skips everything it already did instead of duplicating it.

The ledger is local JSON under .pushed/<call_key>.json (gitignored). It records
only what was created and the returned remote ids — never any credential.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

LEDGER_DIR = Path(".pushed")


def _path(call_key: str) -> Path:
    return LEDGER_DIR / f"{call_key}.json"


def load(call_key: str) -> dict:
    p = _path(call_key)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def is_done(ledger: dict, key: str) -> bool:
    return key in ledger


def mark(call_key: str, ledger: dict, key: str, info: dict | None = None) -> None:
    ledger[key] = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "info": info or {},
    }
    LEDGER_DIR.mkdir(parents=True, exist_ok=True)
    _path(call_key).write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
