"""Push approved drafts to the selected destinations.

Safe to re-run. Dry run by default — prints exactly what it would do and changes
nothing. Add --commit to actually write. Each destination is opt-in via its own
flag, so you can push only Slack and Asana and handle the email yourself.

Re-running a call that was already pushed is a no-op for the parts already done:
a per-call ledger (.pushed/<call_key>.json) records what was created, and each
destination skips anything already in it. Nothing here ever edits or deletes an
existing record — every write is a new Slack message, Asana task, Gainsight note,
or Gmail draft.

Usage:
    # See the plan, change nothing:
    python -m scripts.push call_summary.json --slack --asana --gainsight

    # Do it for real:
    python -m scripts.push call_summary.json --slack --asana --gainsight --commit

    # Optional Gmail draft (still never sends):
    python -m scripts.push call_summary.json --email-draft --commit
"""

from __future__ import annotations

import argparse
import json
import sys

from scripts import ledger as ledger_mod
from scripts.config import load_env, load_summary, MissingCredential, redact
from scripts.integrations import (
    push_slack, push_asana, push_gainsight, push_email_draft, IntegrationError,
)


def main() -> int:
    load_env()
    ap = argparse.ArgumentParser(description="Push approved drafts to Slack/Asana/Gainsight/Gmail.")
    ap.add_argument("summary", help="Path to call_summary.json")
    ap.add_argument("--slack", action="store_true", help="Post the internal Slack update")
    ap.add_argument("--asana", action="store_true", help="Create Asana tasks")
    ap.add_argument("--gainsight", action="store_true", help="Append the Gainsight note")
    ap.add_argument("--email-draft", action="store_true",
                    help="Create a Gmail draft (never sends)")
    ap.add_argument("--commit", action="store_true",
                    help="Actually write. Without this, it's a dry run.")
    args = ap.parse_args()

    if not any([args.slack, args.asana, args.gainsight, args.email_draft]):
        ap.error("Pick at least one destination: --slack, --asana, --gainsight, --email-draft")

    s = load_summary(args.summary)
    ledger = ledger_mod.load(s.call_key())
    mode = "COMMIT" if args.commit else "DRY RUN"
    print(f"=== {mode} — {s.account_name} ({s.call_date}) [{s.call_key()}] ===\n")

    if args.commit and s.unassigned_internal_items:
        names = ", ".join(a.task for a in s.unassigned_internal_items)
        print(f"WARNING: {len(s.unassigned_internal_items)} internal item(s) have no owner: {names}")
        print("         They'll be created without an assignee. Ctrl-C now if that's wrong.\n")

    results: dict[str, object] = {}
    try:
        if args.slack:
            results["slack"] = push_slack(s, args.commit, ledger)
        if args.asana:
            results["asana"] = push_asana(s, args.commit, ledger)
        if args.gainsight:
            results["gainsight"] = push_gainsight(s, args.commit, ledger)
        if args.email_draft:
            results["email_draft"] = push_email_draft(s, args.commit, ledger)
    except MissingCredential as e:
        print(f"\nERROR: {e}", file=sys.stderr)
        return 1
    except IntegrationError as e:
        print(f"\nERROR: {redact(str(e))}", file=sys.stderr)
        return 1

    print(json.dumps(results, indent=2))
    if not args.commit:
        print("\nDry run only. Re-run with --commit to apply.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
