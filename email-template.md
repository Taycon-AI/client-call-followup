# Keeping the Claude Project history current

The point of the history entry is to give a Claude Project a growing memory of an account
so that prepping for the next status call or business review pulls from real history
instead of starting cold.

Claude Projects don't currently expose a direct write API for project knowledge, so the
skill produces a file (`review/account_history_entry.md`) and you sync it into the
Project one of two ways.

## Option A — One running history doc per account (recommended)

Keep a single `ACCOUNT_HISTORY.md` per account in a place the Project reads from (for
example a Google Drive folder connected to the Project, or a file you re-upload).

After each call, append the new entry to the top of that doc:

```bash
cat review/account_history_entry.md ACCOUNT_HISTORY.md > _tmp && mv _tmp ACCOUNT_HISTORY.md
```

Newest-first means the most recent context is what the Project sees first. One file per
account keeps the Project knowledge tidy and easy to prune.

## Option B — One file per call

Drop each `account_history_entry.md` (renamed with the date and account, e.g.
`acme-2026-06-16.md`) into the Project's knowledge as its own file. Simpler to generate,
but the Project accumulates many files over time, so plan to archive old ones.

## What the entry contains

Each entry is dated and includes the summary, decisions, risks (with severity), the open
action items and their owners, and the next steps — the same structured content as the
rest of the package, formatted for a human or a model to skim later. It deliberately
keeps the internal detail (risks, owners) since the Project is an internal asset, not a
customer-facing one.
