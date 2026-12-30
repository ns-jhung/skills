---
name: slack-todo
version: 1.5.1
description: Triage Gmail Inbox mail (minus the External label), GitHub PRs (review requests outside the infrastructure repo, new comments on the user's open PRs), Slack, Jira, and Confluence mentions of the user, and assigned Jira tickets due in the next 7 days, then add the items needing the user's action to the Slack List "Slack Todo". Reruns skip analyzed items. DMs a summary when records are added. Supports a dry run. Clears completed records and lists what remains after each run or on request. Use when the user asks to organize or triage their inbox, find mail, PRs, Slack, Jira, or wiki mentions that need a reply, find their Jira tickets due this week, sync action items to Slack, archive done items, or see what is left on the todo list, e.g. "check my email", "triage my inbox", "check my PRs", "what am I tagged in on Slack or Jira", "which of my Jira tickets are due soon", "add action items to my Slack todo list", "clear completed todos", "show my Slack todo list".
disable-model-invocation: false
---

# Mail and GitHub triage to Slack List

Read recent Gmail from the Inbox (excluding the External label) and GitHub PRs
awaiting the user's review or carrying new comments on the user's open PRs.
Include Slack messages, Jira tickets, and Confluence pages that tag the user.
Also include unresolved Jira tickets assigned to the user that are due in the
next 7 days. Decide which items need the user to act, and add one record to the
`Slack Todo` Slack List per action item. Mailbox, GitHub, Slack, Jira, and
Confluence contents stay untouched. Items already analyzed are skipped on rerun.

## 1. Check prerequisites

- Gmail MCP tools (`search_emails`, `read_email`) must be available. If they
  are not, read `references/setup.md` and show the user the Gmail MCP steps,
  then stop — without mail access there is nothing to triage.
- `gh` CLI must be installed and authenticated (`gh auth status`). If it is
  not, skip the GitHub steps and say so in the reply; mail triage still runs.
- Slack MCP tools (`slack_search_public_and_private`, `slack_read_thread`,
  `slack_read_channel`, `slack_read_list`, `slack_create_list`,
  `slack_add_list_record`, `slack_update_list_record`) must be available. If
  they are not, skip Slack mentions, still present the triage result, and tell
  the user the Slack MCP connection needs to be connected with `search:read`,
  `lists:read`, and `lists:write`.
- `ATLASSIAN_SITE`, `ATLASSIAN_EMAIL`, and `ATLASSIAN_API_TOKEN` must be set
  for Jira and Confluence mentions. If they are not, skip that source and
  point the user to the `jira` skill setup.
- Triage state lives in `~/.claude/slack-todo-state.json` (override with
  `SLACK_TODO_STATE`). `triage_state.py` creates it on the first record.

## 2. Pick the mail window

Scope is mail in the Inbox, excluding anything with the `External` label.

Default query: `in:inbox -label:External newer_than:7d`.

Keep `in:inbox -label:External` in every query. Translate what the user asks
for into the Gmail query: "unread" adds `is:unread`, "last week" changes
`newer_than`, a sender or subject becomes `from:` or `subject:`. If the user
points at one email outside the Inbox or with the `External` label, say it is
out of scope and stop.

## 3. Read the messages

1. Call `search_emails` with `query` set to the Gmail syntax query and
   `maxResults` up to 50. Each hit has a message `id`, `Subject`, `From`, and
   `Date`.
2. Pipe all hits into the state filter:

   ```bash
   python3 <skill-dir>/scripts/triage_state.py filter <<'JSON'
   {"messages": [{"id": "<messageId>", "subject": "...", "from": "...", "date": "..."}]}
   JSON
   ```

   Pass every hit with its message `id` and keep the other fields so they come
   back in `analyze`. `filter` prints `last_run`, `analyze` (unseen message
   IDs), and `skipped` (previously analyzed messages with `analyzed_at` and
   `bucket`). Only messages in `analyze` are read and classified. If `analyze`
   is empty, skip to step 5 with an empty message list.
3. Call `read_email` with `messageId` for external messages in `analyze` whose
   subject or sender suggests a person may be waiting on the user, or where
   the subject is ambiguous. It returns `Thread ID`, Subject, From, To, Date,
   and body. Skip full reads for obvious newsletters, receipts, and automated
   notifications.
4. Fold messages that share a `Thread ID` into one conversation. When a run
   returns many messages, filter on the metadata first. Keep the reply to one
   line per conversation and never paste email bodies.

## 4. Classify each conversation

Put every conversation in `analyze` in exactly one bucket. Use the newest
message in the conversation by `Date`; its `From` decides who spoke last.

**Action needed** — a human is waiting on the user: a direct question, a
review or approval request, a task assignment, an explicit deadline, an
invitation that needs an RSVP, or an incident or escalation addressed to them.
A conversation whose newest message is from the user (`jhung@netskope.com`) is
not action needed.

For each action item produce:

- `title` — imperative, at most 120 characters, names the sender or topic,
  e.g. `Approve PR #1234 for swg-lookup-svc (from Alex)`.
- `priority` — `High`, `Medium`, or `Low`:
  - `High` — explicit deadline within 3 days, incident or escalation, direct
    ask from a manager or leadership, a PR comment waiting on the user for more
    than 2 days, or a review request open more than 7 days.
  - `Medium` — any other request, review request, or PR comment that needs a
    reply.
  - `Low` — optional or informational actions with no time pressure.

One conversation yields at most one action item; fold replies into it.

**Waiting on others** — the user asked or replied and the next move is not
theirs.

**FYI / no action** — newsletters, marketing, receipts, CI, Jira, or Slack
notifications, automated digests, and conversations already handled.

When a conversation is borderline, put it in FYI and say why; do not add a
record for a maybe.

## 5. Collect GitHub items

Run the GitHub collector and pipe its output through the shared state filter:

```bash
python3 <skill-dir>/scripts/github_items.py | python3 <skill-dir>/scripts/triage_state.py filter
```

It collects:

- open PRs where the user is a requested reviewer, excluding the
  `netSkope/infrastructure` repo (override with repeatable `--exclude-repo`),
  Renovator/bot PRs (`cicd-bot`, `renovator`, and titles starting with
  `Renovator`), and PRs the user has already approved;
- comments and reviews with a non-empty body from other humans on the user's
  open PRs in the last 7 days (`--days`), skipping the user and bots. Review
  comments in resolved threads are skipped, and review bodies are skipped when
  every review thread on the PR is resolved, so a PR whose comments are all
  resolved is not listed. Comments older than the user's latest comment or
  commit on the PR are also skipped, so a reply or push addresses them even
  without a resolved thread.

If `github_items.py` fails (non-zero exit, e.g. `gh` not authenticated), skip
GitHub for this run and quote the error in the reply; continue with mail.

`filter` returns unseen items in `analyze` and previously analyzed ones in
`skipped`, same as for mail. Each item has an `id`, `kind`
(`review_request` or `comment`), `repo`, `number`, and `url` (comments also
have `pr_url`, `pr_title`, `comment_kind`, `author`, `body`).

## 6. Classify each GitHub item

Put every GitHub PR (all items in `analyze` with the same `repo` and `number`)
in exactly one bucket.

**Action needed**

- `review_request` — the user is asked to review the PR.
- `comment` — a question, change request, or anything that asks the user to
  reply or change code. Approvals, LGTM, and `+1`-only comments are not action
  on their own.

Group every GitHub item for the same PR (`repo` + `number`) within one run
into a single action item; never create more than one action item per PR. Fold
approvals, LGTM, and `+1` comments on that PR into the same action item.

- If the PR has a `review_request`, title it
  `Review <repo>#<number>: <PR title> (from <author>)`, at most 120
  characters, and link the PR `url`.
- Otherwise title it `Address PR comments on <repo>#<number>: <PR title>`, at
  most 120 characters, and link the newest action comment's `url`.

When a title exceeds 120 characters, shorten `<PR title>` and keep the
prefix, PR reference, and `(from <author>)` intact.

Titles depend only on the PR, never on the comment, so a PR maps to one row in
the Slack List across runs.

`priority` uses the same `High` / `Medium` / `Low` rule as section 4,
measured from the PR's `updated_at` (review requests) or the newest action
comment's `created_at` (comments).

**FYI / no action** — a PR whose items are all approvals, LGTM, or `+1`-only
comments, and anything already handled.

When an item is borderline, put it in FYI and say why; do not add a record for
a maybe.

## 7. Collect and classify Slack mentions

Find Slack messages from other people that tag the user (`<@U0907JUPH9N>`)
in the last 7 days, in channels, DMs, and group DMs:

```text
slack_search_public_and_private(keywords=["<@U0907JUPH9N>"], filters="after:<YYYY-MM-DD 8 days ago>", sort="timestamp", include_bots=false, include_context=false, limit=20)
```

`after:` excludes its own date, hence 8 days. Follow `cursor` until the
results run past the window or 100 hits. Translate
what the user asks for the same way as the mail window: "last week" changes
`after:`, a channel adds `in:<#C...>`. Drop hits whose `From` is the user. If
the Slack search fails, skip Slack mentions for this run and quote the error
in the reply; continue with mail and GitHub.

Pipe the hits into the same state filter, with `id`
`slack-mention:<channel ID>:<Message_ts>`:

```bash
python3 <skill-dir>/scripts/triage_state.py filter <<'JSON'
{"messages": [{"id": "slack-mention:C0CR5GB31G8:1797986405.509349", "channel": "#ngc-vpe-troubleshooting", "from": "Jean Cheng", "time": "...", "thread_ts": "1797832101.297439", "permalink": "...", "text": "..."}]}
JSON
```

Take `thread_ts` from the `Permalink` query string; a hit without one is its
own thread, so use its `Message_ts`. Fold hits in `analyze` that share a
channel and `thread_ts` into one conversation. Classify each conversation by
the section 4 buckets and priority rule, reading the mention text:

- Read the thread with `slack_read_thread` (`channel_id`, `message_ts` set to
  the `thread_ts`) when the mention is in a thread, so a reply from the user
  after the newest mention moves it out of action needed. For a top-level
  mention or a DM, read newer messages with `slack_read_channel` and `oldest`
  set to the mention's `Message_ts`.
- **Action needed** — the mention asks the user something, assigns them a
  task, or waits on their input or review.
- **FYI / no action** — a cc, a mention in passing ("will discuss with
  @user"), a greeting with no ask, or an ask the user already answered.

Title an action item `Reply to <sender> in <#channel or DM>: <topic>`, at
most 120 characters; the title depends only on the thread, so a thread maps to
one row across runs. Link the newest action mention's `Permalink`.

## 8. Collect and classify Jira and Confluence items

Run the Atlassian collector and pipe its output through the shared state
filter:

```bash
python3 <skill-dir>/scripts/atlassian_mentions.py | python3 <skill-dir>/scripts/triage_state.py filter
```

It reads `ATLASSIAN_SITE`, `ATLASSIAN_EMAIL`, and `ATLASSIAN_API_TOKEN` (the
same variables as the `jira` skill). For the last 7 days (`--days`), it
collects:

- Jira comments and issue descriptions that @mention the user, skipping the
  user, automation accounts, and comments older than the user's latest
  comment on the issue, so a reply addresses them;
- Confluence pages, blog posts, and comments that @mention the user and were
  last edited by someone else in the window.

It also collects unresolved Jira tickets assigned to the user with a due date
from today through `--days` days ahead.

If the collector fails (non-zero exit, e.g. a variable is unset or the token
expired), skip Jira and Confluence for this run and quote the error in the
reply; continue with the other sources.

Jira mention items have `id` (`jira-comment:<id>` or
`jira-description:<key>`), `key`, `summary`, `status`, `url`, `author`,
`created_at`, and `body`. Jira due items have `id`
(`jira-due:<key>:<due_date>:<priority band>`), `kind` (`jira_due`), `key`,
`summary`, `status`, `url`, and `due_date`. Confluence
items have `id` (`confluence-mention:<content id>`), `content_type`, `title`,
`space`, `url`, `author`, `modified_at`, and `body`, an excerpt around the
mention marked `@me`.

Group items in `analyze` by Jira `key` or Confluence `title`. Classify mentions
by the section 4 buckets and priority rule, reading `body`:

- **Action needed** — the mention asks the user a question, assigns them a
  task, or waits on their input or review.
- **FYI / no action** — a cc, a mention in passing, or a meeting note that
  lists the user without an ask. A `Closed` or `Resolved` status alone does not
  make a mention FYI; a direct question on such a ticket is still action.

Every Jira due item is action needed. Set its priority to High when the due
date is within 3 days, including today. Set it to Medium otherwise. Produce at
most one action item per Jira ticket. When a ticket has an action-worthy
mention and a due item, use the mention title and link. Keep the High priority
when its due date is within 3 days.

Title a Jira mention action item `Reply on <key>: <summary> (from <author>)`.
Title a Jira due action item `Complete <key>: <summary> (due <due_date>)`.
Title a Confluence action item `Reply on Confluence "<title>" (from <author>)`.
Keep titles at most 120 characters, shortening `<summary>` or `<title>` first.
Link the due item's `url` or the newest action mention's `url`.

## 9. Add action items to the Slack List

Use the Slack MCP tools; no Slack token is needed.

1. Read the list with `slack_read_list` and `list_title` `Slack Todo`, following
   `cursor` until `next_cursor` is empty. If it returns `list_not_found`, create it:

   ```text
   slack_create_list(name="Slack Todo", description="Todo list triaged from Gmail and GitHub", columns=[{"name": "Task", "type": "text"}, {"name": "Source", "type": "text"}, {"name": "Priority", "type": "select", "options": {"choices": [{"value": "High", "label": "High", "color": "red"}, {"value": "Medium", "label": "Medium", "color": "yellow"}, {"value": "Low", "label": "Low", "color": "gray"}]}}], todo_mode=true)
   ```

   Keep the list `ID` and `Link` from the result. `todo_mode` adds the
   `Completed`, `Assignee`, and `Due Date` columns; leave `Assignee` and
   `Due Date` unused. If the existing list has no `Priority` column, add it
   with `slack_update_list` and `columns_to_add` using the same select options.
2. Compare titles against the `Task` column, case- and whitespace-insensitively,
   whether or not the row is completed. For Jira items, also match the complete
   `<key>` token in the `Task` column. Treat the row as the same ticket when its
   title differs. Do not match a substring, so `ENG-1` does not match `ENG-10`.
3. For each action item whose title is not in the list, reuse a row with an
   empty `Task` before adding a record. Use each blank row only once in the
   run. Update it:

   ```text
   slack_update_list_record(list_id="<list ID>", record_id="<blank record ID>", updated_columns={
     "Task": "<title>",
     "Source": "[mail](https://mail.google.com/mail/u/0/#inbox/<Thread ID>)",
     "Priority": "<High|Medium|Low>",
     "Completed": false
   })
   ```

   When no blank row remains, add one record:

   ```text
   slack_add_list_record(list_id="<list ID>", columns={
     "Task": "<title>",
     "Source": "[mail](https://mail.google.com/mail/u/0/#inbox/<Thread ID>)",
     "Priority": "<High|Medium|Low>"
   })
   ```

   For GitHub items, put the link in the same `Source` column:
   `[PR](<PR url>)` for a review request, `[comment](<comment url>)` for a PR
   comment. For a Slack mention, use `[slack](<Permalink>)`; for Jira,
   `[jira](<url>)`; for Confluence, `[wiki](<url>)`. Keep the record ID and
   link for each title, whether the row was reused or added.
4. For a GitHub PR or Jira ticket with an existing row and new action-worthy
   comments, mentions, or due items in `analyze`, update the row instead of
   adding another one:

   ```text
   slack_update_list_record(list_id="<list ID>", record_id="<existing record ID>", updated_columns={
     "Task": "<current action item title>",
     "Source": "[comment](<newest action comment url>)",
     "Priority": "<High|Medium|Low>",
     "Completed": false
   })
   ```

   For a Jira ticket, `Source` is `[jira](<current action item url>)`. Setting
   `Completed` to false reopens a completed row. Keep the existing record ID
   and link. If the new items on that PR are all approvals or LGTM, do not
   update or reopen the row; record them as `fyi`. Mail, Slack mention, and
   Confluence items whose title is already in the list are skipped.

On a dry run, read the list and compare titles but do not call
`slack_add_list_record` or `slack_update_list_record`; report the titles that
would be added or reopened. If a Slack tool call fails, report that the list
was not updated and quote the error.

## 10. Record the analysis

Skip this step on a dry run. After the Slack List updates succeed, record
every item from `analyze` with the time it was analyzed, in one call:

```bash
python3 <skill-dir>/scripts/triage_state.py record <<'JSON'
{"messages": [
  {"id": "<messageId>", "bucket": "action", "title": "Approve PR #1234 (from Alex)", "record_id": "<record ID from the new or reused list row>"},
  {"id": "<messageId>", "bucket": "waiting"},
  {"id": "<messageId>", "bucket": "fyi"},
  {"id": "gh-review-request:netSkope/prism#15536", "bucket": "action", "title": "Review ...", "record_id": "<record ID>"},
  {"id": "gh-review-comment:5043150182", "bucket": "action", "title": "Address PR comments on netSkope/dataplane#18445: ...", "record_id": "<record ID>"},
  {"id": "slack-mention:C0CR5GB31G8:1797986405.509349", "bucket": "action", "title": "Reply to Jean Cheng in #ngc-vpe-troubleshooting: ...", "record_id": "<record ID>"},
  {"id": "jira-comment:22467166", "bucket": "action", "title": "Reply on ENG-1521401: ... (from Jackie Cheng)", "record_id": "<record ID>"},
  {"id": "jira-due:ENG-1532743:2027-01-06:medium", "bucket": "action", "title": "Complete ENG-1532743: ... (due 2027-01-06)", "record_id": "<record ID>"},
  {"id": "confluence-mention:8916174468", "bucket": "fyi"}
]}
JSON
```

Buckets are `action`, `waiting`, and `fyi`. Use the `id` from `github_items.py`
and `atlassian_mentions.py` verbatim for their items and the `slack-mention:`
id from section 7 for Slack mentions. Include `title` and `record_id` for `action` items
that were added or reopened; messages or comments folded into one action item
share the same title and record_id. `record` stamps `analyzed_at` and `last_run` and
prints `{"recorded": N, "last_run": "..."}`. If `analyze` is empty for every
source, still call it with `{"messages": []}` to update `last_run`. If adding
to the Slack List failed, do not record the items that failed to add, so the
next run retries them.

## 11. DM the summary

On a real run that added or reopened at least one record, DM the summary to the
user with `slack_send_message` and `channel_id` `U0907JUPH9N`:

```text
Action items added (analyzed at <last_run>)
- [<priority>] <title> — [mail](<mail link>) · [record](<record link>)
- [<priority>] <title> — [comment](<comment link>) · [record](<record link>)
- [<priority>] <title> — [comment](<comment link>) · reopened · [record](<record link>)
- [<priority>] <title> — [slack](<permalink>) · [record](<record link>)
- [<priority>] <title> — [jira](<url>) or [wiki](<url>) · [record](<record link>)
List: <list Link>
```

Include one line per added or reopened record. Skip the DM on a dry run or when
no record was added or reopened. If the DM fails, report the error in the
reply; the list records and state are already saved.

## 12. Reply

Open with the analysis time from `record`, the skipped count, and the Slack
List link:

```markdown
Analyzed at <last_run>. Skipped <N> previously analyzed items.
Slack List: <list Link>

## Action items added to Slack List (N)
- [<priority>] **<title>** — <sender>, "<subject>" ([mail](https://mail.google.com/mail/u/0/#inbox/<Thread ID>))
- [<priority>] **<title>** — <repo>#<number>, @<author>[, @<author>...] ([PR](<url>) or [comment](<url>))
- [<priority>] **<title>** — reopened with new comment ([comment](<url>))
- [<priority>] **<title>** — <sender>, <#channel or DM> ([slack](<permalink>))
- [<priority>] **<title>** — <author>, <key or page title> ([jira](<url>) or [wiki](<url>))
- [<priority>] **<title>** — <key>, due <due_date> ([jira](<url>))
- **<title>** — already in list

## Waiting on others (N)
- <sender>, "<subject>" — <one-line reason>

## No action needed (N)
- <sender>, "<subject>" — <one-line reason>
```

Do not list skipped items individually. When `analyze` is empty for every
source, say no new items were found since the previous run
and skip the empty sections. On a dry run, title the first section
`Would add or reopen in Slack List (N)` and state that nothing was added,
updated, recorded, or cleared.
Use the `Thread ID` from `read_email` for the mail link. Report only the
records actually added or skipped; never claim an item was added when it was
skipped or the call failed.

After the reply, run section 13 to clear completed records and list the
remaining items. On a dry run, section 13 lists without clearing.

## 13. Clear completed items and list the rest

Run this instead of sections 1-12 when the user asks to archive, clear, or
clean up completed items, or to see what is left on the list ("archive done
list", "clear completed todos", "clean up Slack Todo", "list all my Slack
todos", "show my Slack todo list"). It blanks the cells of completed records in
the `Slack Todo` list, then reports every record that is left. Mail, GitHub,
and triage state are untouched.

Section 12 also sends every triage here after the reply, so a normal run clears
completed records and lists the rest too.

Clearing is part of every run of this section. Do not ask the user to confirm
it. On a dry run, skip step 3 and report the completed records as
`Would clear (N)` instead of a cleared count.

1. Read the list with `slack_read_list` and `list_title` `Slack Todo`, following
   `cursor` until `next_cursor` is empty. If it returns `list_not_found`, say
   there is nothing to clear or list and stop.
2. Ignore every row with an empty `Task`, completed or not. Split the other
   records in two. A record is completed
   when its `Completed` column is `1` (checked). Every other record is
   remaining.
3. For each completed record, clear every column in one call:

   ```text
   slack_update_list_record(list_id="<list ID>", record_id="<record ID>", updated_columns={
     "Task": null,
     "Source": null,
     "Priority": null,
     "Completed": null,
     "Assignee": null,
     "Due Date": null
   })
   ```

   Clearing `Completed` keeps the blank row out of the next run's completed
   set. The row itself stays in the list; Slack MCP has no tool to delete it.
4. Report the cleared count. If a call fails, quote the error and name the
   records that were not cleared.
5. Report every remaining record, one line each:

   ```markdown
   ## Remaining in Slack Todo (N)
   - [<priority>] **<Task>** — <Source>
   ```

   Use the `Source` cell verbatim so its mail or comment link survives. Omit
   `[<priority>] ` when `Priority` is empty. When nothing remains, say the list
   is empty. End with the list link, except after a triage run, where section
   12 already gave it.
