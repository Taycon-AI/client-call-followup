# client-call-followup

A Claude skill that takes one customer call transcript and produces the pile of
follow-up work that usually eats an hour or two afterward: a drafted recap email, an
internal Slack update that tags whoever owns each open task, an Asana task per action
item, a Gainsight timeline note, and a dated entry to feed a Claude Project so the next
status call or business review starts with real history instead of a blank page.

The thing it's careful about is the difference between reading and doing. Reading a
transcript and turning it into a structured summary is internal and reversible, so the
skill just does it. Anything that writes to one of your systems or reaches a customer is
held back as a draft you review, and only goes out when you explicitly push it. The recap
email is draft-only and never sends itself. That split is the whole point, and it's what
makes this safe to point at a live, enterprise account.

## What "safe on a real account" means here

Three guarantees, all enforced in code rather than just promised in a readme:

**It only ever adds, never overwrites.** Every write is a create: a new Slack message, a
new Asana task, a new Gainsight timeline note, a new Gmail draft. There is no PUT, PATCH,
or DELETE anywhere in `scripts/integrations.py`. The skill cannot edit or remove data that
already exists in your systems, so there's no path by which it clobbers something a human
put there.

**Re-running is a no-op for whatever's already done.** Each call gets a small local ledger
(`.pushed/<call_key>.json`). Before creating anything, the push step checks it; after a
successful create, it records the returned id. Run the same call twice and the second run
skips the parts it already pushed instead of duplicating them. You can re-run after fixing
one failed item without worrying about the items that already went through.

**Secrets stay out of the repo.** Tokens come only from the environment or a gitignored
`.env`. Errors are run through a redactor before they print, so a token can't leak into a
log. There's a `scripts/scan_secrets.py` you can run (or wire into pre-commit) that blocks
a commit if it spots a live-looking token, key, or a checked-in `.env`.

On top of that, the push step is a dry run unless you pass `--commit`, each destination is
opt-in by its own flag, and the renderer won't overwrite a `review/` folder you've edited
unless you pass `--force`.

## How it flows

```
transcript ──▶ call_summary.json ──▶ review/ ──▶  you read and edit  ──▶ push (--commit)
              Claude extracts        render.py     drafts, nothing sent    Slack/Asana/Gainsight/draft
```

Claude reads the transcript and writes `call_summary.json` against the schema in
`references/extraction-schema.md`. `render.py` turns that into reviewable drafts with no
network calls at all. You read them, fix anything, and then push only the destinations you
want.

## Trying it without touching anything real

There's a fake transcript and summary in `examples/` so you can run the whole thing with
no credentials and no live data:

```bash
pip install -r requirements.txt
python -m scripts.render examples/sample_call_summary.json --out review/
cat review/SUMMARY.md
```

Look through the files it drops in `review/` — the email, the Slack message, the task
list, the Gainsight note, the history entry. That's exactly what you'd review before
anything goes out.

## Using it for real

Copy `.env.example` to `.env` and fill in only the tokens for the destinations you
actually use. Produce a `call_summary.json` for your call (Claude does this through the
skill, or you can write it by hand from the schema). Then:

```bash
python -m scripts.render call_summary.json --out review/        # build the drafts
# ... read and edit review/ ...
python -m scripts.push call_summary.json --slack --asana --gainsight    # dry run, shows the plan
python -m scripts.push call_summary.json --slack --asana --gainsight --commit   # do it
```

For the email, send the approved `review/email_draft.md` yourself, or stage a Gmail draft
with `--email-draft --commit` and hit send when you're ready. Either way it doesn't send
on its own. Add `review/account_history_entry.md` to the account's Claude Project — the
two ways to keep that current are in `references/claude-project-history.md`.

## Tokens, and the least each one needs

Give every token the narrowest scope that works. The skill is built to need very little:

- Slack (`SLACK_BOT_TOKEN`): `chat:write` to post, `users:read.email` to turn task owners
  into real @mentions. Nothing else.
- Asana (`ASANA_TOKEN`): access to the one project you're creating tasks in.
- Gainsight (`GAINSIGHT_ACCESS_KEY`): timeline write on the tenant.
- Gmail (`GMAIL_ACCESS_TOKEN`): `gmail.compose`, which can create drafts but cannot send.

## A couple of honest caveats

Gainsight's API differs between editions, so the timeline call may need a small tweak for
your tenant. It's deliberately isolated in one function (`push_gainsight`) so that's the
only place you'd touch.

Claude Projects don't expose a write API, so the history entry comes out as a file you
sync into the Project rather than something the skill pushes directly. Both recommended
patterns are documented.

Salesforce isn't wired in, but it's a clean extension: add a `push_salesforce` function
next to the others and a flag in `push.py`, and keep it create-only like the rest.

## Layout

```
client-call-followup/
├── SKILL.md                 the skill itself (what Claude follows)
├── README.md
├── LICENSE                  MIT
├── requirements.txt
├── .env.example
├── .pre-commit-config.yaml  runs the secret scan on every commit
├── references/              schema, email/Slack templates, history guidance
├── scripts/
│   ├── render.py            offline drafts, no network
│   ├── push.py              opt-in, dry-run-by-default, idempotent
│   ├── integrations.py      Slack/Asana/Gainsight/Gmail — all create-only
│   ├── ledger.py            the re-run-safety ledger
│   ├── config.py            schema, env loading, secret redaction
│   └── scan_secrets.py      pre-commit secret check
└── examples/                fake transcript + summary to try it safely
```

MIT licensed. The copyright line names Taycon AI — change it if you're publishing under a
different handle.
