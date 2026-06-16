---
name: client-call-followup
description: >-
  Turn a customer or client call transcript into a complete post-call follow-up
  package: a drafted customer-facing recap email, an internal Slack status update
  that tags the owners of open tasks, Asana tasks for every action item, a Gainsight
  timeline note, and an account-history entry to feed a Claude Project. Use this
  whenever the user finishes a status call, check-in, QBR, or business review and
  has a transcript or notes, or says things like "wrap up this call", "follow up
  after my call", "post-call", "turn this transcript into follow-ups", or mentions
  sending a recap / logging to Gainsight, Asana, or Slack after a meeting. The skill
  is read-heavy and write-light on purpose: it drafts everything for human review
  first and never auto-sends a customer-facing email.
---

# Client Call Follow-up

Take a single call transcript and produce everything a CSM normally hand-assembles
afterward, while keeping a human firmly in the loop for anything that leaves the
building.

The design principle behind every step here: **reading is safe to automate, doing is
not.** Pulling a transcript apart into a structured summary is internal and reversible,
so the skill does it freely. Anything that writes to a system of record or touches a
customer (email, Slack, Asana, Gainsight) is rendered as a draft for review first and
only pushed after the user explicitly approves it. Nothing is sent to a customer
automatically, ever.

## Workflow

### 1. Get the transcript and account context

Ask for / locate the transcript (a `.txt`, `.vtt`, `.md`, or pasted text is fine). Then
confirm the account context you'll need to route the outputs. If the user has a saved
config for this account, use it; otherwise ask for whatever is missing:

- Account name
- Customer contact(s) and email(s) for the recap email
- Slack channel to post the internal update to
- Asana project to create tasks in
- Gainsight company/account identifier

Don't guess identifiers. A wrong Asana project ID or Slack channel is exactly the kind
of write error this skill exists to prevent.

### 2. Extract a structured summary

Read the transcript and produce `call_summary.json` following the schema in
`references/extraction-schema.md`. Read that file now if you haven't — it defines every
field and how to fill it.

The extraction is the one genuinely AI-shaped step: pull out the recap, the decisions,
the risks, and especially the **action items**, each with an owner, an owner email, a
due date if one was stated or implied, and whether it's an internal or customer-side
task. Owners and emails matter because they drive the Slack @mentions and the Asana
assignments downstream.

Be conservative. If an action item has no clear owner, leave the owner blank rather than
inventing one, and flag it in the summary so the human assigns it. If a due date wasn't
discussed, leave it empty rather than fabricating a date.

Save `call_summary.json` to the working directory.

### 3. Render the drafts (offline, no network)

Run the renderer to turn the structured summary into reviewable drafts:

```bash
python -m scripts.render call_summary.json --out review/
```

This writes, with no network calls at all:

- `review/email_draft.md` — the customer-facing recap email (subject + body)
- `review/slack_message.md` — the internal status update, with owners tagged
- `review/asana_tasks.json` — a preview of every task that would be created
- `review/gainsight_note.md` — the timeline note that would be logged
- `review/account_history_entry.md` — an entry to add to the Claude Project history
- `review/SUMMARY.md` — an index tying it together

### 4. Review with the human

Show the user the rendered drafts and let them edit. The email especially is theirs to
approve word-for-word before anything happens with it. Edits can be made directly in the
`review/` files or by adjusting `call_summary.json` and re-running the renderer.

This review gate is the whole point. Do not skip it, and do not push anything in the
next step until the user has said the drafts look right.

### 5. Push the approved pieces

Only after approval, push the selected destinations. Each is opt-in via a flag, and the
script defaults to a dry run that prints what it *would* do without making any change:

```bash
# Dry run first — shows exactly what will be created/posted, changes nothing
python -m scripts.push call_summary.json --slack --asana --gainsight

# Commit for real once the dry run looks right
python -m scripts.push call_summary.json --slack --asana --gainsight --commit
```

Pushing is re-run safe. Every write is a create (a new message, task, note, or draft);
nothing is ever edited or deleted. A per-call ledger records what's been pushed, so if you
re-run after fixing one item, the items that already went through are skipped rather than
duplicated.

What each flag does:

- `--slack` posts the internal status update to the configured channel, tagging the
  owners of open internal action items (resolved by email). Internal only.
- `--asana` creates one task per action item in the configured project, assigns by
  owner email where it can resolve the user, and sets due dates and notes.
- `--gainsight` appends the timeline note to the account.
- `--email-draft` (optional) creates a **draft** in Gmail. It never sends. If you omit
  this, the email simply stays in `review/email_draft.md` for the user to send by hand.

The customer recap email is deliberately not on the auto-push path. The strongest
default is the human copying the approved draft and sending it themselves, or at most a
saved Gmail draft they hit send on.

### 6. Update the Claude Project history

`review/account_history_entry.md` is a dated, append-friendly entry meant to accumulate
into a running history for status calls and business reviews. Add it to the account's
Claude Project knowledge (or to a history doc you keep synced to the Project). See
`references/claude-project-history.md` for the two recommended ways to keep this current,
since Claude Projects don't expose a direct write API.

## Guardrails summary

These are the rules that keep the skill safe to hand to a stranger or run on a live
enterprise account:

1. **Read-heavy, write-light.** Extraction and rendering touch no systems. Only the
   explicit push step writes anywhere.
2. **Create-only, never overwrite.** Every write adds a new record. There is no update or
   delete path, so the skill can't modify or remove data a human already put in your
   systems.
3. **Re-run safe.** A per-call ledger means pushing the same call twice skips what's
   already done instead of duplicating it.
4. **No silent customer contact.** The recap email is draft-only. The skill never sends
   to a customer domain on its own.
5. **Least privilege.** The integration tokens only need write scope on the specific
   project/channel/account they target. See `README.md` for the minimal scopes.
6. **Secrets stay out of git.** Tokens come only from the environment; errors are
   redacted before printing; `scripts/scan_secrets.py` blocks a commit that contains a
   live-looking token or a checked-in `.env`.
7. **Dry run by default + human approval gate.** `push` changes nothing until `--commit`,
   and step 4 review is mandatory before step 5.

## Files in this skill

- `references/extraction-schema.md` — the `call_summary.json` schema (read before extracting)
- `references/email-template.md` — recap email structure and tone
- `references/slack-template.md` — internal status message structure
- `references/claude-project-history.md` — how to keep the Project history current
- `scripts/render.py` — offline rendering of drafts into `review/`
- `scripts/push.py` — opt-in, dry-run-by-default, idempotent push to Slack / Asana / Gainsight / Gmail draft
- `scripts/integrations.py` — the Slack, Asana, Gainsight, Gmail functions (all create-only)
- `scripts/ledger.py` — per-call ledger that makes re-running safe
- `scripts/config.py` — env loading, schema dataclasses, secret redaction, shared helpers
- `scripts/scan_secrets.py` — pre-commit secret check
- `examples/` — a fake transcript and summary so you can try the whole flow with no real data
