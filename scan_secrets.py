"""Render call_summary.json into reviewable drafts. No network calls.

Usage:
    python -m scripts.render call_summary.json --out review/

Produces, in the output directory:
    email_draft.md, slack_message.md, asana_tasks.json,
    gainsight_note.md, account_history_entry.md, SUMMARY.md
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.config import CallSummary, ActionItem, first_names, ensure_dir, load_summary


# --- email -----------------------------------------------------------------

def render_email(s: CallSummary) -> tuple[str, str]:
    """Return (subject, body). Uses pre-filled values if present."""
    subject = s.email_subject or f"{s.account_name} {s.call_type} recap — {s.call_date}".strip(" —")
    if s.email_body:
        return subject, s.email_body

    lines: list[str] = []
    lines.append(f"Hi {first_names(s.customer_contacts)},")
    lines.append("")
    lines.append("Thanks for the time today. Quick recap of where we landed:")
    lines.append("")
    if s.summary:
        lines.append(s.summary)
        lines.append("")
    if s.decisions:
        lines.append("What we agreed:")
        lines += [f"- {d}" for d in s.decisions]
        lines.append("")
    if s.next_steps:
        lines.append("What's next:")
        lines += [f"- {n}" for n in s.next_steps]
        lines.append("")

    # Customer-relevant internal commitments, phrased as commitments (no owners/emails).
    commitments = [a.task for a in s.open_internal_items if a.task]
    if commitments:
        if len(commitments) == 1:
            lines.append(f"On our side, we'll {commitments[0][0].lower()}{commitments[0][1:]}.")
        else:
            lines.append("On our side, we'll take care of:")
            lines += [f"- {c}" for c in commitments]
        lines.append("")

    lines.append("Anything I missed, just reply here.")
    lines.append("")
    lines.append("[your name]")
    return subject, "\n".join(lines)


# --- slack -----------------------------------------------------------------

def _due(a: ActionItem) -> str:
    return f" (due {a.due_date})" if a.due_date else ""


def render_slack(s: CallSummary) -> str:
    lines: list[str] = []
    lines.append(f"*{s.account_name} — {s.call_type} recap* ({s.call_date})")
    lines.append("")
    if s.summary:
        lines.append(s.summary)
        lines.append("")

    internal = s.open_internal_items
    if internal:
        lines.append("*Open items:*")
        for a in internal:
            # In the rendered draft we show plain owner names. push.py swaps these
            # for real <@USER> mentions after resolving emails against Slack.
            owner = a.owner_name or a.owner_email or "_unassigned_"
            lines.append(f"• {a.task} — {owner}{_due(a)}")
        lines.append("")

    waiting = s.customer_items
    if waiting:
        lines.append("*Waiting on customer:*")
        for a in waiting:
            lines.append(f"• {a.task}{_due(a)}")
        lines.append("")

    if s.risks:
        lines.append("*Risks:*")
        for r in s.risks:
            lines.append(f"• [{r.severity}] {r.description}")
        lines.append("")

    if s.next_steps:
        lines.append(f"*Next:* {' '.join(s.next_steps)}")

    return "\n".join(lines).rstrip() + "\n"


# --- asana -----------------------------------------------------------------

def render_asana(s: CallSummary) -> list[dict]:
    """Preview of the tasks push.py --asana would create (internal items only)."""
    tasks = []
    for a in s.open_internal_items:
        note = a.notes
        context = f"From {s.account_name} {s.call_type} on {s.call_date}."
        full_note = (note + "\n\n" + context).strip() if note else context
        tasks.append({
            "name": a.task,
            "assignee_email": a.owner_email,
            "due_on": a.due_date or None,
            "notes": full_note,
            "project": s.asana_project_id,
        })
    return tasks


# --- gainsight -------------------------------------------------------------

def render_gainsight_note(s: CallSummary) -> str:
    lines: list[str] = []
    lines.append(f"{s.call_type.title()} — {s.call_date}")
    lines.append("")
    if s.summary:
        lines.append(s.summary)
        lines.append("")
    if s.decisions:
        lines.append("Decisions:")
        lines += [f"- {d}" for d in s.decisions]
        lines.append("")
    if s.action_items:
        lines.append("Action items:")
        for a in s.action_items:
            who = a.owner_name or ("customer" if not a.is_internal else "unassigned")
            due = f" — due {a.due_date}" if a.due_date else ""
            lines.append(f"- {a.task} ({who}){due}")
        lines.append("")
    if s.risks:
        lines.append("Risks:")
        for r in s.risks:
            lines.append(f"- [{r.severity}] {r.description}")
        lines.append("")
    if s.next_steps:
        lines.append("Next steps:")
        lines += [f"- {n}" for n in s.next_steps]
    return "\n".join(lines).rstrip() + "\n"


# --- claude project history entry -----------------------------------------

def render_history_entry(s: CallSummary) -> str:
    lines: list[str] = []
    lines.append(f"## {s.call_date} — {s.account_name} {s.call_type}")
    lines.append("")
    if s.summary:
        lines.append(s.summary)
        lines.append("")
    if s.decisions:
        lines.append("**Decisions:** " + "; ".join(s.decisions))
    if s.risks:
        lines.append("**Risks:** " + "; ".join(f"[{r.severity}] {r.description}" for r in s.risks))
    if s.action_items:
        lines.append("**Open items:**")
        for a in s.action_items:
            who = a.owner_name or ("customer" if not a.is_internal else "unassigned")
            due = f" (due {a.due_date})" if a.due_date else ""
            lines.append(f"- {a.task} — {who}{due}")
    if s.next_steps:
        lines.append("**Next:** " + "; ".join(s.next_steps))
    lines.append("")
    lines.append("---")
    lines.append("")
    return "\n".join(lines)


# --- index -----------------------------------------------------------------

def render_summary_index(s: CallSummary) -> str:
    unassigned = len(s.unassigned_internal_items)
    high_risks = [r for r in s.risks if r.severity.lower() == "high"]
    lines = [
        f"# Review package — {s.account_name} ({s.call_date})",
        "",
        "Review these before pushing anything. Edit the files here or adjust",
        "call_summary.json and re-run the renderer.",
        "",
        "- `email_draft.md` — customer-facing recap (you send this; nothing auto-sends)",
        "- `slack_message.md` — internal status update (push.py --slack)",
        "- `asana_tasks.json` — tasks to create (push.py --asana)",
        "- `gainsight_note.md` — timeline note (push.py --gainsight)",
        "- `account_history_entry.md` — add to the account's Claude Project",
        "",
        "## Flags to check",
    ]
    if unassigned:
        lines.append(f"- ⚠️  {unassigned} internal action item(s) have no owner — assign before pushing.")
    if high_risks:
        lines.append(f"- ⚠️  {len(high_risks)} high-severity risk(s) flagged — review with the team.")
    if not s.slack_channel:
        lines.append("- Slack channel is blank — the Slack push will be skipped.")
    if not s.asana_project_id:
        lines.append("- Asana project ID is blank — the Asana push will be skipped.")
    if not s.gainsight_company_id:
        lines.append("- Gainsight company ID is blank — the Gainsight push will be skipped.")
    if unassigned == 0 and not high_risks and s.slack_channel and s.asana_project_id and s.gainsight_company_id:
        lines.append("- All routing IDs present, all internal items owned. Looks ready to review.")
    lines.append("")
    return "\n".join(lines)


# --- main ------------------------------------------------------------------

def render_all(summary_path: str, out_dir: str, force: bool = False) -> None:
    s = load_summary(summary_path)
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()) and not force:
        raise SystemExit(
            f"{out}/ already exists and isn't empty. It may contain edits you made "
            f"during review. Re-run with --force to overwrite, or point --out somewhere else."
        )
    out = ensure_dir(out_dir)

    subject, body = render_email(s)
    (out / "email_draft.md").write_text(f"Subject: {subject}\n\n{body}\n", encoding="utf-8")
    (out / "slack_message.md").write_text(render_slack(s), encoding="utf-8")
    (out / "asana_tasks.json").write_text(
        json.dumps(render_asana(s), indent=2) + "\n", encoding="utf-8")
    (out / "gainsight_note.md").write_text(render_gainsight_note(s), encoding="utf-8")
    (out / "account_history_entry.md").write_text(render_history_entry(s), encoding="utf-8")
    (out / "SUMMARY.md").write_text(render_summary_index(s), encoding="utf-8")

    print(f"Rendered review package to {out}/")
    print(render_summary_index(s))


def main() -> None:
    ap = argparse.ArgumentParser(description="Render call_summary.json into reviewable drafts.")
    ap.add_argument("summary", help="Path to call_summary.json")
    ap.add_argument("--out", default="review", help="Output directory (default: review/)")
    ap.add_argument("--force", action="store_true",
                    help="Overwrite the output dir even if it has files (discards review edits)")
    args = ap.parse_args()
    render_all(args.summary, args.out, force=args.force)


if __name__ == "__main__":
    main()
