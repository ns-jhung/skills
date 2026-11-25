---
name: swg-lookup-svc-promotion-ticket
description: Create the ENG "Story" promotion ticket for a swg-lookup-svc release (modeled on ENG-1409938) so its deployment ticket can link to it. Reads the version from an existing swg-lookup-svc Deployment ticket (created by swg-lookup-svc-deploy-ticket), derives the PDV version (from the deploy ticket's "PDV Version" field, else the latest swg-lookup-svc-pdv release), then creates a Story titled "[swg-lookup-svc] promote swg-lookup-svc:<ver>, swg-lookup-svc-pdv:<pdv> to fed-preprod" and adds a "relates to" link on the deploy ticket pointing to the new Story. Use whenever the user has a swg-lookup-svc deploy ticket and wants to open, file, or prepare the matching fed-preprod promotion ticket, or says things like "create the promotion ticket for the swg-lookup-svc deploy" — even if they only give the deploy ticket key.
disable-model-invocation: false
allowed-tools: Bash(bash -ic *) Read AskUserQuestion
---

# Create a swg-lookup-svc promotion ticket and link it to the deploy ticket

All Jira / GitHub work goes through
`${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-promotion-ticket/run.py`. Run it via
`bash -ic '...'` so `ATLASSIAN_EMAIL` / `ATLASSIAN_API_TOKEN` from `~/.bashrc`
are loaded (`~/.bashrc` early-returns in non-interactive shells). Discard the
harmless "no job control" stderr noise with `2>/dev/null`.

A promotion ticket is the Story that tracks promoting the artifacts a deploy
ticket ships (the service image and its PDV image) to fed-preprod. It is always
derived from an existing swg-lookup-svc Deployment ticket, so you need that
ticket's key first — the user gives it, or it is the ticket the deploy-ticket
skill just created in this session.

## Workflow

1. **Collect.** Pass the deploy ticket key:
   ```bash
   bash -ic 'python3 ${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-promotion-ticket/run.py collect --deploy-ticket ENG-XXXXXX' 2>/dev/null
   ```
   It prints JSON:
   - `deploy_ticket` — the key you passed, echoed back.
   - `version` — the service release tag, read from the deploy ticket's Release
     Version field (`customfield_20823`), falling back to the `v…` token in its
     summary.
   - `pdv_version` — read from the deploy ticket's "PDV Version" description
     bullet when present, else the latest `netSkope/swg-lookup-svc-pdv` GitHub
     release tag.
   - `existing_promotion_link` — a ticket key if the deploy ticket already has a
     "relates to" link to a promote Story; when set, tell the user and stop
     rather than create a duplicate.

   If the deploy ticket doesn't resolve, or has no usable version, say so and
   stop — don't invent one.

2. **Show the draft and confirm.** Creating a ticket and a link is visible to
   the whole team, so show before writing:
   - Summary `[swg-lookup-svc] promote swg-lookup-svc:<version>, swg-lookup-svc-pdv:<pdv_version> to fed-preprod`.
   - The one-line description (same text as the summary).
   - The fields: Story, Component URL Security (URLSec), Assignee = the caller.
   - The fixVersion (e.g. `202611.1`). The example carried one, but it is the
     train the change rides, not something derivable from the deploy ticket, so
     if the user hasn't given it, ask — never guess. It is optional: if the
     user declines, create without it.
   - The "relates to" link that will be added on the deploy ticket, pointing to
     the new Story.

   Ask the user to confirm, or to change the version / PDV version / fixVersion.

3. **Create.**
   ```bash
   bash -ic 'python3 ${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-promotion-ticket/run.py create --deploy-ticket ENG-XXXXXX --version <tag> --pdv-version <tag> [--fix-version 202611.1] [--dry-run]' 2>/dev/null
   ```
   The script first creates the Story on its own (no links on it), then adds a
   "Relates" link **on the deploy ticket** whose outward issue is the deploy
   ticket and inward issue is the new Story — so the deploy ticket is the one
   that links out, matching how the promotion ticket is referenced from the
   deploy ticket rather than carrying links itself. Add `--dry-run` first if
   the user wants to see the exact payloads. Report the new ticket URL and
   confirm the deploy ticket now links to it.

## What the ticket contains

Modeled on ENG-1409938:

- **Summary:** `[swg-lookup-svc] promote swg-lookup-svc:<version>, swg-lookup-svc-pdv:<pdv_version> to fed-preprod`
- **Description:** a single paragraph with the same promote text — the example
  was deliberately minimal.
- **Fields:** Issue type Story, Component URL Security (URLSec), Assignee = the
  caller, and fixVersion when the user supplies one. No other fields are set;
  the rest are Jira defaults.

Field IDs and the create body live in `run.py` (`create()`), mirroring the
structure of the deploy-ticket skill. The URLSec component id and the shared
`jira()` helper are the same as in
`swg-lookup-svc-deploy-ticket/run.py` — keep them in sync if either changes.

After the deploy ticket ships and is promoted, use
`swg-lookup-svc-update-deploy-ticket` to reschedule, re-version, or comment on
the deploy ticket; there is no update flow for the promotion ticket itself.
