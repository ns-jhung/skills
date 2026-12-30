---
name: performance-review
description: Draft Netskope quarterly or annual performance reviews from Jira tickets, merged PRs, commits, and local artifacts. Use whenever the user asks to write, draft, or prepare a quarterly review, annual review, year-end review, self-assessment, performance review, or summary from their work. Requires a quarter (e.g. "2026Q3") or year (e.g. "2026"); accept "this year" for an annual review. Output is a dark-mode HTML file under ~/netskope/note/performence/ answering the standard 3 quarterly or 6 annual review questions in bullet points.
disable-model-invocation: false
allowed-tools: Read Write AskUserQuestion Bash(~/.claude/plugins/eng-skills@netskope/skills/jira/scripts/jira *) Bash(~/.claude/plugins/cache/netskope/eng-skills/*/skills/jira/scripts/jira *)
---

# Performance review drafter

Drafts the standard Netskope quarterly or annual self-review from the user's
resolved Jira tickets, merged PRs, commits, and local artifacts. Writes a
dark-mode HTML file in `~/netskope/note/performence/` (note the spelling; the
directory is the user's existing convention).

## Workflow

1. **Parse the review period.** For a quarterly review, accept `2026Q3`,
   `Q3 2026`, or `last quarter`. Use an inclusive start and an exclusive
   next-period start: Q1 uses `>= YYYY-01-01` and `< YYYY-04-01`, Q2 uses
   `>= YYYY-04-01` and `< YYYY-07-01`, Q3 uses `>= YYYY-07-01` and
   `< YYYY-10-01`, and Q4 uses `>= YYYY-10-01` and `< YYYY+1-01-01`.
   For an annual review, accept `2026`, `annual 2026`, or `this year` and use
   `>= YYYY-01-01` and `< YYYY+1-01-01`. If the user gives neither a quarter
   nor a year, ask. Do not default to the current quarter because reviews
   usually cover the quarter that just ended.

2. **Fetch the tickets for the period** with the jira CLI (setup documented in the `jira`
   skill — if it fails with auth errors, point the user there):
   ```bash
   jira search "assignee = currentUser() AND statusCategory = Done AND resolutiondate >= YYYY-MM-DD AND resolutiondate < YYYY-MM-DD ORDER BY resolutiondate ASC" 100
   ```
   `resolutiondate` (not `updated` or `resolved`) is what pins a ticket to the
   period it was actually finished in. If the result is empty or suspiciously
   small, say so and confirm the range with the user before going further.

   **`jira search` silently caps at 100 results**. A busy quarter can exceed
   that, and an annual review usually will. For an annual review, use the raw
   API from the start. Otherwise, when the search returns exactly 100,
   paginate with the raw API until `isLast`:
   ```bash
   jira get "search/jql?jql=<url-encoded JQL>&maxResults=100&fields=summary,labels,status,resolutiondate,components,issuelinks,issuetype,resolution[&nextPageToken=<token>]"
   ```

   **Filter out auto-generated noise before grouping.** X-ray scan-defect
   tickets (summary starts with `[Xray Scan Defect in`, label
   `AUTO_GENERATED_JIRA_BY_XRAY_SCAN`), auto-created CM feature-flag tickets
   (label `ff-cli-created`), and similar bot/filed-by-automation tickets are
   bulk process artifacts, not review-worthy contributions — exclude them
   from the ticket list entirely rather than summarizing them as a bullet.
   Exclude FF automation tickets only when explicit automation labels or the
   resolution history verify the auto-close. A linked `CM-` ticket alone is
   not enough because genuine customer escalations can link to CMs. Exclude
   generated dependency tickets whose summary starts with `Renovate Update
   for`, generated CI-failure tickets, and bulk promotion or distribution
   tickets. Keep the manually authored tickets that created or fixed that
   automation.

2b. **Fetch merged PRs and commits** for the same window. Jira tickets miss
   work that never got a ticket (small fixes, repo scaffolding) and hide the
   actual code footprint; PRs fill both gaps. `gh search prs` covers the
   private `netSkope` org:
   ```bash
   gh search prs --author @me --merged-at YYYY-MM-DD..YYYY-MM-DD --limit 1000 \
     --json repository,number,title,closedAt
   ```
   If the result equals the limit, split the period into smaller windows and
   merge the results. For annual reviews, count bulk artifact-distribution PRs
   as release automation, not as individual accomplishments.
   Some work lands as **direct commits to master** with no PR (repo
   scaffolding, small config fixes) — PR search alone misses it. List commits
   per repo the PR search surfaced (plus any repo the user mentions):
   ```bash
   gh api "repos/netSkope/<repo>/commits?author=<github-login>&since=...&until=...&per_page=100"
   ```
   (`author` must be the GitHub login from `gh api user --jq .login`, not the
   git author name.) Direct commits are the ones whose message has no
   `(#NNNN)` PR suffix and isn't a merge commit; subtract commits already
   covered by the merged-PR list.

   Exclude bot/dependency PRs the same way as auto-generated tickets. Use
   PRs to (a) back Q1 claims with concrete code changes (repo#number reads
   well next to a ticket key), and (b) spot work with no ticket at all —
   those belong in the evidence list shown to the user in step 5, marked as
   PR-only. Don't enumerate every PR in the report; cite the ones behind
   each theme.

   **Not all impact lives in Jira or GitHub.** Non-code artifacts the user
   built during the period — Claude Code skills, runbooks, Confluence
   pages, dashboards — are legitimate Q1 material but invisible to both
   sources. The user works on Claude Code skills under
   `~/netskope/skills/skills/` (`git log --since/--until` there shows what
   changed in the window). When the period includes such work, give it its
   own bullet rather than burying it inside a code theme.

   **Evidence table**: for a quarterly review, render every kept ticket right
   under the statistics block. Group by repo/area, infer the group from summary
   keywords and components, use a rowspan first column, and link each key to
   `https://netskope.atlassian.net/browse/<KEY>`. For an annual review, render
   a **Selected evidence** table instead. Include only the tickets and PRs
   behind the review's main claims, grouped by accomplishment. Collapse bulk
   automation into the statistics block rather than adding hundreds of rows.


3. **Select the main contributions.** For a quarterly review, group tickets
   by repo/area and combine them with per-repo commit counts. The largest
   groups usually supply the Q1 topics and their order. Fold groups of one or
   two tickets into a larger topic. For an annual review, select 2–3
   accomplishments by customer impact, scope, and sustained ownership. Do not
   let bulk release volume outrank a smaller feature with greater customer
   impact. Keep the Summary bullets in plain prose because the tables already
   carry the numbers.

4. **Read the evidence behind each theme.** Read each ticket's summary, issue
   type, components, and resolution. Fetch `jira issue KEY` when the summary
   does not explain the work. Group quarterly tickets into 2–4 themes and
   annual tickets into 2–3 accomplishments. Read the key PRs and local
   artifacts needed to support claims about impact, collaboration, or AI use.

5. **Draft the evidence-based answers, then confirm the personal answers.**
   Show the grouped evidence and draft accomplishments for approval or edits.
   For a quarterly review, suggest Q2 from visible learning and ask Q3 because
   only the user knows what support they need. For an annual review, draft
   Q1–Q3 from Jira, GitHub, and local AI artifacts. Suggest Q4–Q6 from that
   evidence, mark them as suggestions, and ask the user to confirm or edit
   them. Never infer a skill from a ticket label alone. Wait for the user's
   answers before writing the file.

6. **Write the HTML.** Use
   `~/netskope/note/performence/quarterly-review-<YYYY>Q<N>.html` for a
   quarterly review or `~/netskope/note/performence/annual-review-<YYYY>.html`
   for an annual review. Bulleted answers are mandatory because the user
   pastes them into the review system. Use the dark-mode style the user's
   other notes use:

   ```html
   body { font: 15px/1.6 -apple-system, system-ui, "PingFang TC", "Microsoft JhengHei", sans-serif; max-width: 1040px; margin: 2rem auto; padding: 0 1rem; color: #d4d4d4; background: #1e1e1e; }
   ```

## Output format

Exactly this structure — keep the question text as headings so the file is
self-explanatory when revisited:

```html
<h1>Quarterly Review — 2026 Q3 (Johnny Hung)</h1>

<h2>Summary</h2>
<ul>
  <li>One bullet per Q1 theme, in plain prose without ticket keys — the
      highlight reel a reader can absorb in 20 seconds before the detail
      below.</li>
</ul>

<h2>1. What are 1-2 contributions or achievements that you're really proud of this quarter? How did these make an impact on your team, department, or Netskope as a whole?</h2>
<ul>
  <li><strong>Theme name</strong> — what was done and the impact (who it
      unblocked, what it improved). One bullet per theme, sub-bullets for
      individual tickets when the theme has several.</li>
</ul>

<h2>2. What new skills, knowledge, or habits did you develop this quarter? As you look ahead, what are 1-2 areas you're excited to keep growing or learning in?</h2>
<ul>
  <li>…</li>
</ul>

<h2>3. Heading into the next quarter, what kind of support from your People Leader would be most helpful to you?</h2>
<ul>
  <li>…</li>
</ul>
```

## Annual output format

Use the same Summary and evidence sections, followed by these six headings:

```html
<h1>Annual Review — 2026 (Johnny Hung)</h1>

<h2>1. What are 2-3 accomplishments you're most proud of this year, and what impact did they make for your team, our customers, or Netskope?</h2>
<ul>
  <li>One bullet per accomplishment. Name the work and its impact.</li>
</ul>

<h2>2. How did you contribute to Netskope's broader success by demonstrating collaboration, transparency, or innovation? Share 1-2 examples.</h2>
<ul>
  <li>Give 1-2 examples with the people or teams affected and the result.</li>
</ul>

<h2>3. How have you used AI to elevate your work this year? Share a specific example, including the problem you wanted to solve, how you applied AI and your own judgment, and the impact or lessons learned.</h2>
<ul>
  <li>Name the problem, the AI workflow, the judgment and verification applied,
      the observed impact, and the lesson. Do not invent time savings.</li>
</ul>

<h2>4. What was your development goal(s) for this year? What progress did you make and what insights or challenges shaped your learning?</h2>
<ul>
  <li>Use the confirmed goals, progress, insights, and challenges.</li>
</ul>

<h2>5. Looking ahead to FY28, where do you most want to grow? Which 2-3 skills or behaviors will help you get there?</h2>
<ul>
  <li>Use the confirmed growth area and 2-3 skills or behaviors.</li>
</ul>

<h2>6. What support do you need from your People Leader in FY28?</h2>
<ul>
  <li>Use the confirmed support request. Make it specific and actionable.</li>
</ul>
```

Write the content in English. Keep bullets concrete, but **never put ticket
keys or PR numbers in the question sections**. Name the customer, feature,
and impact instead. The evidence table carries the keys. Close with the file
path so the user can open it.
