# Extraction schema: `call_summary.json`

Read this before extracting. It defines every field the rest of the skill depends on.
Produce one JSON object with this shape. Keep it strictly valid JSON (no comments, no
trailing commas).

```json
{
  "account": {
    "name": "Acme Corp",
    "gainsight_company_id": "1P01abc...",
    "asana_project_id": "1209876543210",
    "slack_channel": "#acme-account",
    "customer_contacts": [
      { "name": "Jordan Lee", "email": "jordan.lee@acme.com" }
    ]
  },
  "call": {
    "date": "2026-06-16",
    "type": "status call",
    "attendees_internal": [
      { "name": "You", "email": "you@yourco.com" }
    ],
    "attendees_customer": ["Jordan Lee", "Priya Shah"]
  },
  "summary": "Two to four sentences a colleague could read in 15 seconds and know what happened.",
  "decisions": [
    "Customer approved moving the rollout date to July 14."
  ],
  "risks": [
    { "description": "Admin who owns the integration is leaving in 3 weeks.", "severity": "high" }
  ],
  "action_items": [
    {
      "task": "Send updated onboarding plan with the new July dates",
      "owner_name": "You",
      "owner_email": "you@yourco.com",
      "due_date": "2026-06-19",
      "side": "internal",
      "notes": "Jordan wants it before their internal kickoff on the 20th."
    }
  ],
  "next_steps": [
    "Reconvene next Thursday to confirm the data migration window."
  ],
  "follow_up_email": {
    "to": ["jordan.lee@acme.com"],
    "cc": [],
    "subject": "",
    "body": ""
  }
}
```

## Field guidance

**account** — Routing identifiers. These come from the user's config or from asking,
never from the transcript. A blank identifier means "don't push to that destination";
the push step will skip a destination whose ID is missing rather than guess.

**summary** — A short, plain recap. No filler. Write it the way you'd brief a teammate
who couldn't attend.

**decisions** — Things that were actually agreed, not discussed. If it wasn't decided,
it's a next step or a risk, not a decision.

**risks** — Anything that threatens the account or the timeline. `severity` is
`low`, `medium`, or `high`. These feed the Gainsight note and the history entry, and a
`high` risk should be called out to the user explicitly during review.

**action_items** — The most important array.
- `owner_name` / `owner_email`: who owns it. If the transcript doesn't make the owner
  clear, leave both blank and surface it during review so the human assigns it. Do not
  guess an owner.
- `due_date`: ISO `YYYY-MM-DD`. Only fill it if a date was stated or clearly implied
  ("by end of week" → that Friday). Otherwise leave it empty.
- `side`: `internal` (your team owns it) or `customer` (the customer owns it). Only
  `internal` items get tagged in the Slack update and assigned in Asana. Customer-side
  items are recorded but not assigned to anyone on your side.
- `notes`: any context that helps whoever picks it up.

**next_steps** — Forward-looking items that aren't yet owned tasks (the "what happens
next" the customer expects to hear in the recap email).

**follow_up_email** — You can leave `subject` and `body` empty and let
`render.py` build them from `references/email-template.md`, or you can pre-fill them if
you want a specific framing. If you fill `body`, keep it customer-appropriate: no
internal risk language, no owner emails, no Gainsight/Asana jargon.

## Extraction principles

- Prefer leaving a field empty over inventing content. A blank owner is a prompt for the
  human; a fabricated owner is a silent error.
- Keep customer-facing text (the email) free of anything internal. Risks, severities,
  and owner assignments stay on the internal side.
- If the transcript is messy or partial, extract what's there and note the gaps in
  `summary` so the human knows what to fill in.
