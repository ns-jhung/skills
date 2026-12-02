---
name: swg-lookup-svc-deploy-ticket
description: Create the ENG "Deployment" Jira ticket for a swg-lookup-svc production release (modeled on ENG-1151426), followed by its fed-preprod promotion Story, the two EP FedRAMP/PBMM distribution Tasks, and the NGS FedRAMP deployment Task. Finds the version to ship (latest swg-lookup-svc release tag), diffs it against the version currently running on the prod c1-sv5 MP, collects the Jira tickets from every human-authored PR in that range (skipping cicd-bot / bot PRs), then creates and links the complete ticket chain after one consolidated confirmation. Use whenever the user wants to open, file, draft, or prepare a swg-lookup-svc deployment / release / deploy ticket, asks "what's going out in the next swg-lookup-svc release", or says things like "create the deploy ticket for lookup-svc" — even if they don't name the version.
disable-model-invocation: false
allowed-tools: Bash(bash -ic *) Read AskUserQuestion
---

# Create a swg-lookup-svc deployment ticket

All Jira / GitHub / kubectl work goes through
`${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-deploy-ticket/run.py`. Run it via
`bash -ic '...'` so `ATLASSIAN_EMAIL` / `ATLASSIAN_API_TOKEN` from `~/.bashrc`
are loaded (`~/.bashrc` early-returns in non-interactive shells). Discard the
harmless "no job control" stderr noise with `2>/dev/null`.

## Workflow

1. **Collect.**
   ```bash
   bash -ic 'python3 ${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-deploy-ticket/run.py collect' 2>/dev/null
   ```
   It prints JSON:
   - `latest_tag` — latest swg-lookup-svc GitHub release; this is the version to deploy.
   - `baseline_version` — the tag on the swg-lookup-svc deployment in
     `swg-lookup-mp` on the prod c1-sv5 MP (`~/.nsk/c1-sv5.yaml`, refreshed via
     `nsk` with the `prod` profile first). The last released version, so it is
     the baseline.
   - `prs` — every non-bot commit in `baseline_version...latest_tag` (squash-merged
     PRs; bot authors — GitHub `Bot` type plus logins matching `is_bot()`, e.g.
     `cicd-bot` — are counted in `skipped_bot_prs` and dropped).
   - `tickets` — unique ticket keys from those PR titles, in merge order,
     validated against Jira; keys that don't resolve land in
     `dropped_invalid_tickets` instead.

   If `latest_tag == baseline_version` there is nothing new to ship — tell the user
   and stop. If kubectl still fails, point the user at
   `eng-skills:setup-k8s-access`.

2. **Show the draft and confirm.** Creating a ticket and adding links is visible
   to the whole team, so show before writing:
   - Summary `[swg-lookup-svc] deploy <latest_tag>` and the version range.
   - A table of included PRs (number, author, title, tickets), the bot-skip
     count, and any `dropped_invalid_tickets`.
   - Flag any PR with no ticket key — it can't be linked, so the user may want
     to add one by hand.
   - The prod deploy date (`YYYY-MM-DD`), i.e. the day of Batch 1 and 2. All
     other event dates are derived from it via the `EVENTS` offsets in run.py.
     Jira rejects a Deployment ticket without planned dates, so if the user
     hasn't given it, ask — never guess.

   Ask the user to confirm the complete ticket chain, or to add/remove tickets
   or change the version. The same confirmation covers the promotion Story, two
   EP distribution Tasks, and NGS FedRAMP deployment Task described below;
   don't ask again after each ticket.

3. **Create.**
   ```bash
   bash -ic 'python3 ${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-deploy-ticket/run.py create --version <tag> --tickets <K1,K2,...> --date <YYYY-MM-DD>' 2>/dev/null
   ```
   The date sets each region's planned start/end from the batch hours in
   `BATCH_REGIONS` (batch time UTC+8, 1h window).
   The Dependencies section @-mentions the owner (assignee, else reporter) of
   every linked ticket other than the caller, asking them to fill in any
   deployment dependency their change needs.
   Add `--dry-run` first if the user wants to see the exact payload. The script
   creates the issue with one "Relates" link per ticket in the same request (the
   Deployment validator rejects a create without links), so it either succeeds
   with all links or creates nothing. Report the new ticket URL and the number
   of links.

4. **Create the matching promotion ticket.** A deploy ticket always ships with a
   fed-preprod promotion Story linked from it, so after the deploy ticket is
   created, invoke the `swg-lookup-svc-promotion-ticket` skill with the new
   deploy ticket's key. It reads the version back from the deploy ticket,
   creates the Story, and adds the "relates to" link on the deploy ticket
   pointing to it. This is part of the same workflow, not a separate ask —
   confirm the promotion draft (summary, PDV version, fixVersion) with the user
   at the same time as the deploy draft in step 2 so both tickets go out
   together.

5. **Create both EP distribution Tasks, then the Fed deployment ticket.** The
   promotion skill's `distribute` command is the next required step, not an
   optional offer. It creates the service and PDV EP Tasks and links them from
   the promotion Story. Then invoke `swg-lookup-svc-fedramp-ticket` with the new
   ENG Deployment key: it discovers the two EP Tasks and creates one NGS Task
   with `Deployment day` set to the ENG ticket's Fed date, both EP links in the
   description, and related links to the ENG Deployment and both EP tickets.
   Show the EP and NGS drafts during the consolidated confirmation in step 2;
   their exact keys are assigned at creation. Stop the chain on any failure and
   report every ticket already created — don't retry earlier creates blindly.

## What the ticket contains

Modeled on ENG-1151426, minus the parts the user doesn't want copied:

- **Not included:** the "Tickets" list in the description
  (tickets are issue links instead).
- **Description:** Action Items, Dependencies (linked-ticket owners tagged to
  fill it in, above an "N/A" bullet they replace), an Events table (rows and
  date offsets from `EVENTS`, with a trailing Status column left blank for
  humans to fill in as each event completes), Deployment Info (Version,
  PDV Version (latest `netSkope/swg-lookup-svc-pdv` release tag),
  Jenkins jobs, Monitoring dashboard, Maintenance window page), and a
  trailing `cc @…` line (`CC_LIST`).
- **Fields:** Component URL Security (URLSec), Assignee = the caller, and the
  remaining defaults set in `create()` (Deployment Type, Datacenters,
  Customer/Service Impact, Business hours, Release Version, Engineering VP,
  Story Points).

If a batch's pops, the event offsets, or a default field value changes: the
schedule constants (`EVENTS`, `BATCH_REGIONS`, `DATACENTERS`, `planned_dates`)
live in `${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-common/schedule.py`, shared
with `swg-lookup-svc-update-deploy-ticket` — edit there, not in `run.py`.
Field IDs and the remaining create-only defaults stay in `create()`.

Creating this ticket also creates its fed-preprod promotion Story, both EP
distribution Tasks, and the NGS FedRAMP deployment Task (steps 4-5). After the
deploy runs (via `swg-lookup-svc-deploy`), use
`swg-lookup-svc-update-deploy-ticket` to reschedule, re-version, or comment on
this ticket.
