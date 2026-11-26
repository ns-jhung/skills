---
name: swg-lookup-svc-update-deploy-ticket
description: Update an existing ENG "Deployment" Jira ticket in place — always syncs the Release Version to the latest swg-lookup-svc release tag and links every not-yet-linked ticket from the PRs in the range (bot commits filtered like the creation skill), rewrites the summary and description to the new version (Version bullet, Dependencies @mentions of newly linked ticket owners), syncs the linked "[swg-lookup-svc] promote …" Story's title/description to the same version whenever it drifts (PDV tag kept verbatim) and restores the PDV Version section if an earlier rewrite dropped it, plus optional reschedule of the prod deploy date (recalculates every region's planned start/end), add/remove "relates to" ticket links, or a status comment. Use whenever the user wants to update, edit, reschedule, or change a swg-lookup-svc / ENG deployment ticket, says things like "update the deploy ticket", "push ENG-XXXXXX to next Tuesday", "add ENG-YYYYYY to the deployment ticket", or "comment on the deploy ticket that batch 2 is done" — but NOT to create one (use swg-lookup-svc-deploy-ticket) or resolve one (use resolve-ticket).
disable-model-invocation: false
allowed-tools: Bash(bash -ic *) Read AskUserQuestion
---

# Update a swg-lookup-svc deployment ticket

All Jira work goes through
`${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-update-deploy-ticket/run.py`. Run it via
`bash -ic '...'` so `ATLASSIAN_EMAIL` / `ATLASSIAN_API_TOKEN` from `~/.bashrc`
are loaded (`~/.bashrc` early-returns in non-interactive shells). Discard the
harmless "no job control" stderr noise with `2>/dev/null`.

This skill only updates Deployment-type tickets. If `show` reports a different
issuetype, stop and tell the user rather than writing deployment fields onto an
unrelated ticket.

## Workflow

1. **Get the ticket key.** The user must provide it (e.g. `ENG-1151426` or a
   `netskope.atlassian.net/browse/...` URL). If they haven't, ask — never
   search for or guess the ticket.

2. **Show the current state.**
   ```bash
   bash -ic 'python3 ${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-update-deploy-ticket/run.py show <KEY>' 2>/dev/null
   ```
   Prints the summary, status, release version, current planned dates per
   region, existing "relates to" links, and the accountIds already @mentioned
   in the description.

   Every `update` also syncs the ticket to the latest swg-lookup-svc release
   tag (Release Version field + any missing "relates to" links from PRs in
   the range; bot commits are filtered the same way as at creation time —
   GitHub `Bot`-type authors plus logins like `cicd-bot`), regardless of
   which flags the user passed. To preview that sync on its own, run
   `collect`:
   ```bash
   bash -ic 'python3 ${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-update-deploy-ticket/run.py collect <KEY>' 2>/dev/null
   ```
   It prints the ticket's current version, the latest release tag, the PRs
   in between, and the not-yet-linked tickets that the sync would add.

3. **Update — no confirmation needed.** Updating the version and related
   tickets is this skill's whole purpose: run `update` directly with the
   user's requested flags; the version/link sync is always applied
   automatically. Don't ask before writing. `--dry-run` exists only if the
   user explicitly asks to see the payload.

4. **Update.**
   ```bash
   bash -ic 'python3 ${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-update-deploy-ticket/run.py update <KEY> [--date YYYY-MM-DD] [--version TAG] [--add-tickets K1,K2] [--remove-tickets K3] [--comment "TEXT"]' 2>/dev/null
   ```
   Flags combine freely with the always-on sync.

   - **Version/link sync (always applied, no flag):** every update re-targets
     the ticket to the latest swg-lookup-svc release tag and links any
     not-yet-linked tickets from the PRs in the old→new range (bot commits
     filtered like at creation). `--version` only exists to verify the user's
     expectation — it errors unless it matches the latest tag; omitted, the
     latest tag is used.
   - **Summary/description rewrite (applied when the summary names a
     different version):** the summary becomes `[swg-lookup-svc] deploy
     <latest tag>` and the description is rebuilt with the creation
     helpers — the Version bullet shows the new tag, and the Dependencies
     section carries over every existing @mention verbatim and only
     **adds** the owner (assignee, else reporter) of every newly linked
     ticket not already mentioned or in the CC list. Mentions are never
     removed — if someone should no longer be there, the user edits the
     ticket by hand. The Events table is rebuilt from the existing batch1
     planned date (or `--date` when given).
   - **Promotion Story sync (automatic whenever the Story drifts):** when
     the deploy ticket has a "relates to" link to a `[swg-lookup-svc]
     promote swg-lookup-svc:…` Story (created by
     swg-lookup-svc-promotion-ticket) and that Story names a different
     version than the deploy ticket — whether because this update just
     changed the version or an earlier run left it stale — the Story's
     summary and description are rewritten in place to name the deploy
     ticket's version. Only the service version changes — the
     `swg-lookup-svc-pdv:` tag in the old text is kept verbatim. If the
     Story's summary doesn't match the promote pattern, the script warns
     and leaves it unchanged.
   - **PDV Version restore (automatic):** the rebuilt description always
     contains the PDV Version section the creation helper writes. When an
     older rewrite dropped it from a ticket whose version is already
     current, the update patches just that section back in place (heading
     + latest `swg-lookup-svc-pdv` tag, right after the Version bullet)
     without touching the rest of the description.
   - `--date` is the prod deploy date (day of Batch 1 and 2). The script
     recalculates every region's planned start/end from `BATCH_REGIONS` in
     `swg-lookup-svc-common/schedule.py` — the same batch hours and UTC+8
     window used when the ticket was created — so a reschedule stays
     consistent with the original schedule. If the user hasn't given a date,
     ask; never guess.
   - `--version` rewrites the Release Version field (and, via the sync, the
     summary and description when they still name an older version).
   - `--add-tickets` / `--remove-tickets` manage the "Relates" links the
     deployment validator cares about, on top of the sync.
   - `--comment` posts a plain-text status comment.

5. **Report** the ticket URL and a one-line summary of what changed.

## Updating related tickets

When the user also asks to update the *linked* tickets (e.g. add a comment to
each related ticket, or mark them as shipped in this release), repeat this
same flow per linked key — `show` first, then `update --comment ...` — after
the user confirms the list. Unlike the deployment ticket itself (step 3),
writes to *other* tickets do need that confirmation. Never fan out writes to
tickets the user didn't explicitly name or approve.
