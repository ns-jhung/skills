---
name: slack-todo
description: Triage Gmail Inbox mail (excluding the External label) to find what needs the user's action and add those action items to the Slack List "Mail Action Items" (a task tracker with Completed, Assignee, and Due Date columns). Reruns skip mail already analyzed and record the analysis time. DMs a summary to the user when records are added. Supports a dry run that previews without adding records or recording state. Use whenever the user asks to organize mail, review their inbox, find emails they need to act on, check what mail needs a reply, or sync email action items to Slack — including phrases like "check my email", "what do I need to action in mail", "organize my inbox", "triage my inbox", "add email action items to Slack", or "add email action items to my Slack todo list".
disable-model-invocation: false
---

# Mail triage to Slack List

Read recent Gmail from the Inbox, excluding the External label, decide which
messages need the user to act, and add one record to the `Mail Action Items`
Slack List per action item. Mailbox contents stay untouched. Messages already
analyzed are skipped on rerun.

## 1. Check prerequisites

- Gmail MCP tools (`search_emails`, `read_email`) must be available. If they
  are not, read `references/setup.md` and show the user the Gmail MCP steps,
  then stop — without mail access there is nothing to triage.
- Slack MCP tools (`slack_read_list`, `slack_create_list`,
  `slack_add_list_record`) must be available. If they are not, still present
  the triage result and tell the user the Slack MCP connection needs to be
  connected with `lists:read` and `lists:write`.
- Triage state lives in `~/.claude/slack-todo-state.json` (override with
  `SLACK_TODO_STATE`). `triage_state.py` creates it on the first record.

## 2. Pick the mail window

Scope is mail in the Inbox, excluding anything with the `External` label.

Default query: `in:inbox -label:External newer_than:2d`.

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
   is empty, skip to step 6 with an empty message list.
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
- `due` — `YYYY-MM-DD` only when the conversation states a deadline or meeting
  date; otherwise `null`. Never invent a deadline.

One conversation yields at most one action item; fold replies into it.

**Waiting on others** — the user asked or replied and the next move is not
theirs.

**FYI / no action** — newsletters, marketing, receipts, CI, Jira, or Slack
notifications, automated digests, and conversations already handled.

When a conversation is borderline, put it in FYI and say why; do not add a
record for a maybe.

## 5. Add action items to the Slack List

Use the Slack MCP tools; no Slack token is needed.

1. Read the list with `slack_read_list` and `list_title` `Mail Action Items`.
   If it returns `list_not_found`, create it:

   ```text
   slack_create_list(name="Mail Action Items", description="Action items from Gmail triage", columns=[{"name": "Task", "type": "text"}, {"name": "Mail", "type": "text"}], todo_mode=true)
   ```

   Keep the list `ID` and `Link` from the result. `todo_mode` adds the
   `Completed`, `Assignee`, and `Due Date` columns.
2. Compare titles against the `Task` column, case- and whitespace-insensitively,
   whether or not the row is completed. Skip titles already in the list.
3. For each remaining action item, add one record:

   ```text
   slack_add_list_record(list_id="<list ID>", columns={
     "Task": "<title>",
     "Mail": "[mail](https://mail.google.com/mail/u/0/#inbox/<Thread ID>)",
     "Due Date": "<YYYY-MM-DD>"
   })
   ```

   Omit `Due Date` when the action item has no due date. Keep the returned
   record ID and link for each title.

On a dry run, read the list and compare titles but do not call
`slack_add_list_record`; report the titles that would be added. If a Slack tool
call fails, report that the list was not updated and quote the error.

## 6. Record the analysis

Skip this step on a dry run. After the Slack List updates succeed, record
every message from `analyze` with the time it was analyzed:

```bash
python3 <skill-dir>/scripts/triage_state.py record <<'JSON'
{"messages": [
  {"id": "<messageId>", "bucket": "action", "title": "Approve PR #1234 (from Alex)", "record_id": "<record ID from slack_add_list_record>"},
  {"id": "<messageId>", "bucket": "waiting"},
  {"id": "<messageId>", "bucket": "fyi"}
]}
JSON
```

Buckets are `action`, `waiting`, and `fyi`. Include `title` and `record_id`
for `action` items that were added;
messages folded into one action item share the same title and record_id.
`record` stamps `analyzed_at` and `last_run` and prints
`{"recorded": N, "last_run": "..."}`. If `analyze` is empty, still call it with
`{"messages": []}` to update `last_run`. If adding to the Slack List failed,
do not record, so the next run retries these messages.

## 7. DM the summary

On a real run that added at least one record, DM the summary to the user with
`slack_send_message` and `channel_id` `U0907JUPH9N`:

```text
Mail action items added (analyzed at <last_run>)
- <title> — [mail](<mail link>) · [record](<record link>)
List: <list Link>
```

Include one line per added record. Skip the DM on a dry run or when no record
was added. If the DM fails, report the error in the reply; the list records
and state are already saved.

## 8. Reply

Open with the analysis time from `record`, the skipped count, and the Slack
List link:

```markdown
Analyzed at <last_run>. Skipped <N> previously analyzed messages.
Slack List: <list Link>

## Action items added to Slack List (N)
- **<title>** — <sender>, "<subject>" — due <date or "no deadline"> ([mail](https://mail.google.com/mail/u/0/#inbox/<Thread ID>))
- **<title>** — already in list

## Waiting on others (N)
- <sender>, "<subject>" — <one-line reason>

## No action needed (N)
- <sender>, "<subject>" — <one-line reason>
```

Do not list skipped messages individually. When `analyze` is empty, say no new
mail was found since the previous run and stop after the opening line. On a
dry run, title the first section `Would add to Slack List (N)` and state that
nothing was added or recorded. Use the `Thread ID` from `read_email` for the
mail link. Report only the records actually added or skipped; never claim an
item was added when it was skipped or the call failed.
