"""Integration functions: Slack, Asana, Gainsight, Gmail draft.

Two invariants hold across every function here, and they're the whole reason
this is safe to run on a real account:

1. CREATE-ONLY. Every call is an HTTP POST that adds a new record (a Slack
   message, an Asana task, a Gainsight timeline note, a Gmail draft). Nothing
   here issues a PUT, PATCH, or DELETE. The skill never edits or removes data
   that already exists in your systems.

2. IDEMPOTENT. Each function takes the call's ledger (see scripts/ledger.py).
   On commit it checks the ledger first and skips anything already pushed, then
   records what it created. Re-running the same call does not duplicate work.

When `commit` is False (the default everywhere) a function does only read-only
lookups and returns a description of what it would write, touching nothing.

Credentials come only from environment variables. Errors are passed through
`redact()` so a token can never end up in a log line. `requests` is the only
third-party dependency.
"""

from __future__ import annotations

import base64
from email.message import EmailMessage
from typing import Any

import requests

from scripts import ledger as ledger_mod
from scripts.config import CallSummary, env, require_env, redact
from scripts.render import render_slack, render_gainsight_note, render_email


SLACK_API = "https://slack.com/api"
ASANA_API = "https://app.asana.com/api/1.0"
GMAIL_API = "https://gmail.googleapis.com/gmail/v1"

HTTP_TIMEOUT = 20


class IntegrationError(RuntimeError):
    pass


# --- Slack -----------------------------------------------------------------

def _slack_user_id(email: str) -> str | None:
    """Resolve a Slack user ID from an email. Read-only. None on miss."""
    if not email:
        return None
    token = env("SLACK_BOT_TOKEN")
    if not token:
        return None
    try:
        r = requests.get(
            f"{SLACK_API}/users.lookupByEmail",
            headers={"Authorization": f"Bearer {token}"},
            params={"email": email},
            timeout=HTTP_TIMEOUT,
        )
        data = r.json()
        if data.get("ok"):
            return data["user"]["id"]
    except (requests.RequestException, ValueError):
        pass
    return None


def _slack_message_with_mentions(s: CallSummary) -> tuple[str, list[str]]:
    """Build the Slack body, swapping resolvable owners for <@ID>. Returns
    (text, warnings)."""
    text = render_slack(s)
    warnings: list[str] = []
    for a in s.open_internal_items:
        if not a.has_owner:
            warnings.append(f"Unassigned item: {a.task}")
            continue
        uid = _slack_user_id(a.owner_email)
        label = a.owner_name or a.owner_email
        if uid:
            text = text.replace(f"— {label}", f"— <@{uid}>")
        else:
            warnings.append(f"Could not resolve Slack user for {label}")
    return text, warnings


def push_slack(s: CallSummary, commit: bool, ledger: dict) -> dict[str, Any]:
    if not s.slack_channel:
        return {"skipped": "no slack_channel set"}
    key = "slack:message"
    if commit and ledger_mod.is_done(ledger, key):
        return {"skipped": "already posted (ledger)", "committed": False}

    text, warnings = _slack_message_with_mentions(s)
    plan: dict[str, Any] = {"channel": s.slack_channel, "warnings": warnings, "preview": text}
    if not commit:
        plan["committed"] = False
        return plan

    token = require_env("SLACK_BOT_TOKEN")
    try:
        r = requests.post(
            f"{SLACK_API}/chat.postMessage",
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type": "application/json; charset=utf-8"},
            json={"channel": s.slack_channel, "text": text, "unfurl_links": False},
            timeout=HTTP_TIMEOUT,
        )
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        raise IntegrationError(redact(f"Slack request failed: {e}"))
    if not data.get("ok"):
        raise IntegrationError(redact(f"Slack post failed: {data.get('error')}"))
    ledger_mod.mark(s.call_key(), ledger, key, {"ts": data.get("ts")})
    plan["committed"] = True
    plan["ts"] = data.get("ts")
    return plan


# --- Asana -----------------------------------------------------------------

def _asana_user_gid(email: str, workspace: str | None, token: str) -> str | None:
    """Resolve an Asana user gid from email. Read-only. None on miss."""
    if not email:
        return None
    try:
        params = {"workspace": workspace} if workspace else {}
        r = requests.get(f"{ASANA_API}/users/{email}",
                         headers={"Authorization": f"Bearer {token}"},
                         params=params, timeout=HTTP_TIMEOUT)
        if r.status_code == 200:
            return r.json()["data"]["gid"]
    except (requests.RequestException, ValueError):
        pass
    return None


def push_asana(s: CallSummary, commit: bool, ledger: dict) -> dict[str, Any]:
    if not s.asana_project_id:
        return {"skipped": "no asana_project_id set"}

    workspace = env("ASANA_WORKSPACE_GID")
    token = require_env("ASANA_TOKEN") if commit else None
    planned: list[dict[str, Any]] = []
    created: list[dict[str, Any]] = []
    skipped: list[str] = []

    for a in s.open_internal_items:
        ikey = s.item_key(a)
        if commit and ledger_mod.is_done(ledger, ikey):
            skipped.append(a.task)
            continue

        context = f"From {s.account_name} {s.call_type} on {s.call_date}."
        notes = (a.notes + "\n\n" + context).strip() if a.notes else context
        data: dict[str, Any] = {"name": a.task, "notes": notes,
                                "projects": [s.asana_project_id]}
        if a.due_date:
            data["due_on"] = a.due_date

        gid = _asana_user_gid(a.owner_email, workspace, token) if (commit and a.owner_email) else None
        if gid:
            data["assignee"] = gid
        planned.append({"name": a.task, "assignee_resolved": bool(gid),
                        "due_on": a.due_date or None})

        if commit:
            try:
                r = requests.post(f"{ASANA_API}/tasks",
                                  headers={"Authorization": f"Bearer {token}",
                                           "Content-Type": "application/json"},
                                  json={"data": data}, timeout=HTTP_TIMEOUT)
            except requests.RequestException as e:
                raise IntegrationError(redact(f"Asana request failed: {e}"))
            if r.status_code not in (200, 201):
                raise IntegrationError(redact(f"Asana create failed for '{a.task}': {r.text}"))
            gid_new = r.json()["data"]["gid"]
            ledger_mod.mark(s.call_key(), ledger, ikey, {"gid": gid_new, "name": a.task})
            created.append({"name": a.task, "gid": gid_new})

    return {"committed": commit, "planned": planned, "created": created, "skipped_existing": skipped}


# --- Gainsight -------------------------------------------------------------

def push_gainsight(s: CallSummary, commit: bool, ledger: dict) -> dict[str, Any]:
    """Append a timeline note to the account. Create-only — it adds a new
    timeline activity and never edits existing Gainsight records.

    Gainsight's API surface varies by edition (NXT / Horizon). The payload below
    targets a generic Timeline activity create endpoint; confirm the path/body
    for your tenant and adjust here if needed. This is the integration most
    likely to need a per-tenant tweak, which is why it's isolated in one place.
    """
    if not s.gainsight_company_id:
        return {"skipped": "no gainsight_company_id set"}
    key = "gainsight:note"
    if commit and ledger_mod.is_done(ledger, key):
        return {"skipped": "already logged (ledger)", "committed": False}

    note = render_gainsight_note(s)
    plan: dict[str, Any] = {"company_id": s.gainsight_company_id, "preview": note}
    if not commit:
        plan["committed"] = False
        return plan

    base = require_env("GAINSIGHT_API_URL")
    access_key = require_env("GAINSIGHT_ACCESS_KEY")
    payload = {
        "companyId": s.gainsight_company_id,
        "subject": f"{s.call_type.title()} — {s.call_date}",
        "note": note,
        "activityType": env("GAINSIGHT_ACTIVITY_TYPE", "UPDATE"),
    }
    try:
        r = requests.post(
            base.rstrip("/") + "/v1/timeline/activity",
            headers={"AccessKey": access_key, "Content-Type": "application/json"},
            json=payload, timeout=HTTP_TIMEOUT,
        )
    except requests.RequestException as e:
        raise IntegrationError(redact(f"Gainsight request failed: {e}"))
    if r.status_code not in (200, 201):
        raise IntegrationError(redact(f"Gainsight note create failed: {r.status_code} {r.text}"))
    ledger_mod.mark(s.call_key(), ledger, key, {"company_id": s.gainsight_company_id})
    plan["committed"] = True
    return plan


# --- Gmail draft (never sends) --------------------------------------------

def push_email_draft(s: CallSummary, commit: bool, ledger: dict) -> dict[str, Any]:
    """Create a Gmail DRAFT. Create-only and never sends — it stages a draft
    you open and send yourself. Requires GMAIL_ACCESS_TOKEN with gmail.compose
    (a compose-only scope cannot send). Skip it entirely to just send the
    approved review/email_draft.md by hand."""
    subject, body = render_email(s)
    to = ", ".join(s.email_to)
    key = "email:draft"
    if commit and ledger_mod.is_done(ledger, key):
        return {"skipped": "draft already created (ledger)", "committed": False}

    plan: dict[str, Any] = {"to": to, "subject": subject}
    if not commit:
        plan["committed"] = False
        plan["note"] = "Would create a Gmail draft (never sends)."
        return plan

    token = require_env("GMAIL_ACCESS_TOKEN")
    if not s.email_to:
        raise IntegrationError("No recipient set in follow_up_email.to.")

    msg = EmailMessage()
    msg["To"] = to
    if s.email_cc:
        msg["Cc"] = ", ".join(s.email_cc)
    msg["Subject"] = subject
    msg.set_content(body)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

    try:
        r = requests.post(
            f"{GMAIL_API}/users/me/drafts",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"message": {"raw": raw}}, timeout=HTTP_TIMEOUT,
        )
    except requests.RequestException as e:
        raise IntegrationError(redact(f"Gmail request failed: {e}"))
    if r.status_code not in (200, 201):
        raise IntegrationError(redact(f"Gmail draft create failed: {r.status_code} {r.text}"))
    draft_id = r.json().get("id")
    ledger_mod.mark(s.call_key(), ledger, key, {"draft_id": draft_id})
    plan["committed"] = True
    plan["draft_id"] = draft_id
    plan["note"] = "Draft created. It has NOT been sent."
    return plan
