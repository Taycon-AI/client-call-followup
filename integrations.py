"""Shared config, schema, and helpers for the client-call-followup skill.

Keeps the data model in one place so render.py and push.py agree on shapes.
Secrets come only from environment variables (optionally loaded from a .env file);
nothing sensitive is ever written into the repo or the review/ output.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# --- env loading -----------------------------------------------------------

def load_env() -> None:
    """Load a local .env into os.environ if python-dotenv is available.

    This is optional. If python-dotenv isn't installed, real environment
    variables still work; we just don't read a .env file.
    """
    try:
        from dotenv import load_dotenv  # type: ignore
        load_dotenv()
    except Exception:
        pass


def env(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)


# --- schema ----------------------------------------------------------------

@dataclass
class Contact:
    name: str = ""
    email: str = ""


@dataclass
class ActionItem:
    task: str = ""
    owner_name: str = ""
    owner_email: str = ""
    due_date: str = ""        # ISO YYYY-MM-DD or ""
    side: str = "internal"    # "internal" | "customer"
    notes: str = ""

    @property
    def is_internal(self) -> bool:
        return self.side.strip().lower() != "customer"

    @property
    def has_owner(self) -> bool:
        return bool(self.owner_email or self.owner_name)


@dataclass
class Risk:
    description: str = ""
    severity: str = "low"     # low | medium | high


@dataclass
class CallSummary:
    account_name: str = ""
    gainsight_company_id: str = ""
    asana_project_id: str = ""
    slack_channel: str = ""
    customer_contacts: list[Contact] = field(default_factory=list)

    call_id: str = ""        # optional stable id; derived if blank
    call_date: str = ""
    call_type: str = "status call"
    attendees_internal: list[Contact] = field(default_factory=list)
    attendees_customer: list[str] = field(default_factory=list)

    summary: str = ""
    decisions: list[str] = field(default_factory=list)
    risks: list[Risk] = field(default_factory=list)
    action_items: list[ActionItem] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)

    email_to: list[str] = field(default_factory=list)
    email_cc: list[str] = field(default_factory=list)
    email_subject: str = ""
    email_body: str = ""

    # convenience views -----------------------------------------------------

    @property
    def open_internal_items(self) -> list[ActionItem]:
        return [a for a in self.action_items if a.is_internal]

    @property
    def customer_items(self) -> list[ActionItem]:
        return [a for a in self.action_items if not a.is_internal]

    @property
    def unassigned_internal_items(self) -> list[ActionItem]:
        return [a for a in self.open_internal_items if not a.has_owner]

    # idempotency keys -----------------------------------------------------

    def call_key(self) -> str:
        """A stable, human-readable id for this call. Used to scope the ledger.

        Uses call_id if set, otherwise derives a slug from account + date so
        the same call always maps to the same ledger file.
        """
        if self.call_id.strip():
            return re.sub(r"[^a-z0-9._-]+", "-", self.call_id.strip().lower()).strip("-")
        base = f"{self.account_name}-{self.call_date}".lower()
        return re.sub(r"[^a-z0-9]+", "-", base).strip("-") or "call"

    def item_key(self, a: ActionItem) -> str:
        """Deterministic key for one action item, stable across re-runs."""
        digest = hashlib.sha1(f"{self.call_key()}|{a.task}".encode("utf-8")).hexdigest()
        return f"asana:{digest[:12]}"


def _contacts(raw: list[dict[str, Any]] | None) -> list[Contact]:
    return [Contact(name=c.get("name", ""), email=c.get("email", "")) for c in (raw or [])]


def load_summary(path: str | Path) -> CallSummary:
    """Parse a call_summary.json file into a CallSummary."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    account = data.get("account", {})
    call = data.get("call", {})
    email = data.get("follow_up_email", {})

    return CallSummary(
        account_name=account.get("name", ""),
        gainsight_company_id=account.get("gainsight_company_id", ""),
        asana_project_id=account.get("asana_project_id", ""),
        slack_channel=account.get("slack_channel", ""),
        customer_contacts=_contacts(account.get("customer_contacts")),
        call_id=call.get("id", ""),
        call_date=call.get("date", ""),
        call_type=call.get("type", "status call"),
        attendees_internal=_contacts(call.get("attendees_internal")),
        attendees_customer=list(call.get("attendees_customer", [])),
        summary=data.get("summary", ""),
        decisions=list(data.get("decisions", [])),
        risks=[Risk(description=r.get("description", ""), severity=r.get("severity", "low"))
               for r in data.get("risks", [])],
        action_items=[
            ActionItem(
                task=a.get("task", ""),
                owner_name=a.get("owner_name", ""),
                owner_email=a.get("owner_email", ""),
                due_date=a.get("due_date", ""),
                side=a.get("side", "internal"),
                notes=a.get("notes", ""),
            )
            for a in data.get("action_items", [])
        ],
        next_steps=list(data.get("next_steps", [])),
        email_to=list(email.get("to", [])),
        email_cc=list(email.get("cc", [])),
        email_subject=email.get("subject", ""),
        email_body=email.get("body", ""),
    )


# --- small shared helpers --------------------------------------------------

def first_names(contacts: list[Contact]) -> str:
    names = [c.name.split()[0] for c in contacts if c.name.strip()]
    if not names:
        return "there"
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return ", ".join(names[:-1]) + f", and {names[-1]}"


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


# --- secret hygiene --------------------------------------------------------

class MissingCredential(RuntimeError):
    """Raised when a required token is absent. Never carries the value."""


def require_env(name: str) -> str:
    """Fetch a required secret, or fail with a message that names the variable
    but never prints any value."""
    value = os.environ.get(name)
    if not value:
        raise MissingCredential(
            f"{name} is not set. Add it to your environment or .env (which is gitignored)."
        )
    return value


_SECRET_PATTERNS = [
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{8,}"),       # Slack tokens
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{8,}"),       # bearer headers
    re.compile(r"AccessKey['\"]?\s*[:=]\s*['\"]?\S{8,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),                   # AWS access key id
]


def redact(text: str) -> str:
    """Mask anything that looks like a credential before printing or logging.

    Deliberately conservative: it targets known token shapes rather than any
    long string, so it won't mangle ordinary content.
    """
    out = text
    for pat in _SECRET_PATTERNS:
        out = pat.sub("[redacted]", out)
    return out
