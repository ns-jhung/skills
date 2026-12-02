---
name: swg-lookup-svc-fedramp-ticket
description: Create the separate NGS "Task" that asks Government Services to deploy swg-lookup-svc to FedRAMP/PBMM production, modeled on NGS-11351 as originally filed before Triage IQ automation and before the later per-datacenter split. Requires the original ENG swg-lookup-svc Deployment ticket, reads its release version and linked fed-preprod promotion Story, then creates one NGS ticket covering fed01-mp-prod, fed02-mp-prod, pbmm01-mp-prod, and pbmm02-mp-prod and links it back to the ENG Deployment ticket. Use whenever the user wants to create, file, draft, or prepare the FedRAMP, FedRAMP/PBMM, gov, or NGS deployment ticket for swg-lookup-svc, mentions NGS-11351 as a template, or says things like "create the fedramp deploy ticket for lookup-svc" — even if they only provide the ENG deployment ticket key. Do not use for the ENG Deployment ticket itself (swg-lookup-svc-deploy-ticket), the fed-preprod promotion Story or EP distribution Tasks (swg-lookup-svc-promotion-ticket), or triggering Jenkins (swg-lookup-svc-deploy).
disable-model-invocation: false
allowed-tools: Bash(bash -ic *) Read AskUserQuestion
---

# Create a swg-lookup-svc FedRAMP/PBMM deployment ticket

All Jira work goes through
`${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-fedramp-ticket/run.py`. Run it via
`bash -ic '...'` so `ATLASSIAN_EMAIL` / `ATLASSIAN_API_TOKEN` from `~/.bashrc`
are loaded (`~/.bashrc` early-returns in non-interactive shells). Discard the
harmless "no job control" stderr noise with `2>/dev/null`.

This is a separate ticket from the ENG Deployment ticket and its promotion
Story. The original ENG Deployment ticket must already exist; never create an
NGS ticket from only a version or promotion ticket.

## Workflow

1. **Get the deployment ticket key.** Accept `ENG-XXXXXX` or its Jira URL. If
   the user hasn't supplied it, ask — don't search for or guess one.

2. **Collect.**
   ```bash
   bash -ic 'python3 ${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-fedramp-ticket/run.py collect --deploy-ticket ENG-XXXXXX' 2>/dev/null
   ```
   It prints JSON:
   - `version` — the Deployment ticket's Release Version, falling back to the
     version in its summary.
   - `promotion_ticket` — the linked `[swg-lookup-svc] promote …` Story used to
     discover its two EP distribution Tasks.
   - `ep_tickets` — the service and PDV `Distribute … to fedramp-prod,
     pbmm-prod` Tasks linked from the promotion Story. Both are used as the
     promotion completion confirmation and related links.
   - `deployment_day` — the Fed date in the Deployment ticket's Events table;
     this appears in the NGS ticket description, not its Due Date field.
   - `existing_ngs_ticket` / `existing_ngs_tickets` — existing linked NGS
     deployment Tasks for this service. When any exist, tell the user and stop
     rather than create a duplicate.

   If the ticket is not a Deployment, has no version, has no linked promotion
   Story, or has multiple linked promotion Stories, report the problem and stop.
   Create the missing prerequisite with the appropriate existing skill only if
   the user asks.

3. **Show the draft and confirm.** Creating a ticket and link is visible to the
   whole team, so show before writing:
   - Summary `Deploy Swg-lookup-svc helm (<version>) to [FedRAMP|PBMM]`.
   - Project NGS, issue type Task, component `deployments`, reporter = the
     authenticated caller (Jira default; the NGS create screen does not accept
     an explicit reporter), and no preset assignee or labels; NGS triage owns
     those.
   - Description section `Deployment day : <Deployment ticket's Fed date>`.
     Do not set or edit Jira's Due Date field.
   - Issue Classification = `Systems / Deployments`, Server Environment =
     `Kubernetes`, Environment Class = `FedRAMP / Production`, and Datacenters =
     `IAD3`, `DFW2`, `YYZ2`, `YMQ2`, matching the four production stacks.
   - The pipeline/build/rollback table, with rollback `N/A` and all four stacks:
     `fed01-mp-prod`, `fed02-mp-prod`, `pbmm01-mp-prod`, `pbmm02-mp-prod`.
   - The two EP distribution ticket links and fed02-mp-preprod Jenkins
     validation URL.
   - "Relates" links from the new NGS ticket to the ENG Deployment ticket and
     both EP distribution tickets.

   Ask the user to confirm or change the version / promotion Story. When invoked
   by `swg-lookup-svc-deploy-ticket` as the final step of the full release flow,
   its consolidated confirmation already covers this ticket — don't ask again.
   Do not add Triage IQ analysis, automation labels, per-datacenter summaries,
   or "Scoped to …" paragraphs; those were later changes to the example, not
   part of the original request.

4. **Create.**
   ```bash
   bash -ic 'python3 ${CLAUDE_PLUGIN_ROOT}/skills/swg-lookup-svc-fedramp-ticket/run.py create --deploy-ticket ENG-XXXXXX --version <tag> --promotion-ticket ENG-YYYYYY [--dry-run]' 2>/dev/null
   ```
   Add `--dry-run` when the user wants the exact payload without writes. A real
   create revalidates the Deployment type, version, and linked promotion Story,
   and refuses when a matching NGS link already exists; this narrows the stale-
   draft window but cannot prevent a concurrent external creation. The create
   request includes the description and all three "Relates" links (the ENG
   Deployment ticket and both EP distribution tickets), so it either creates
   the complete ticket or creates nothing. Report the new ticket URL and links.

## Original NGS-11351 template

The description contains only:
- `Deploy Swg-lookup-svc helm (<version>) to [FedRAMP|PBMM].`
- A table with Pipeline Name, Build Version, Rollback Version, and
  FedRAMP/PBMM Stacks.
- `Deployment day` with the Fed date from the ENG Deployment ticket.
- `Promotion Completion confirmation` with links to both EP distribution
  tickets (service and PDV), not the ENG promotion Story.
- `Fed-Preprod Deployment Validation` with the preprod helm Jenkins URL.

Do not copy the example's later datacenter split, assignee, labels, comments,
attachments, or AI-generated content.
