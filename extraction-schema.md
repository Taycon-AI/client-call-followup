# Recap email template

The customer-facing follow-up. It must read like a person wrote it, stay free of any
internal language, and be short enough that a busy customer actually reads it.

`render.py` builds the email from `call_summary.json` using the structure below when
`follow_up_email.body` is empty. If the body is pre-filled, the renderer uses it as-is.

## Structure

```
Subject: <Account> <call type> recap — <date>

Hi <first names of customer contacts>,

Thanks for the time today. Quick recap of where we landed:

<2–3 sentence summary in plain language>

What we agreed:
- <each decision, customer-appropriate phrasing>

What's next:
- <each next step the customer should expect>

On our side, <you / your team> will <the customer-relevant internal action items, phrased
as commitments, no owner emails>.

Anything I missed, just reply here. Otherwise talk <next touchpoint>.

<your name>
```

## Rules

- **No internal content.** Risks, severities, Gainsight/Asana references, owner emails,
  and task assignments never appear. The customer sees commitments and next steps, not
  your internal machinery.
- **Only include customer-relevant action items.** Internal prep that the customer
  doesn't care about can be left out of the email even though it still becomes an Asana
  task.
- **Plain, human tone.** Contractions are fine. Skip the corporate throat-clearing.
- **Keep it skimmable.** If there are more than ~5 bullets total, the call probably has
  a few things worth their own short paragraph instead.

## Example

Input summary: a status call where the rollout moved to July 14, the customer will send
sandbox credentials, and you'll send an updated onboarding plan.

```
Subject: Acme status call recap — June 16

Hi Jordan and Priya,

Thanks for the time today. Quick recap of where we landed:

We're moving the rollout to July 14 to give your team room before the internal kickoff.
Everything else stays on track.

What we agreed:
- Rollout date moves to July 14
- Your team sends over sandbox credentials this week

What's next:
- We'll reconnect next Thursday to lock the data migration window

On our side, I'll get you the updated onboarding plan with the new dates by Thursday.

Anything I missed, just reply here. Otherwise talk next week.

Sam
```
