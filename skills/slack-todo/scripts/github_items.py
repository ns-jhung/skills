#!/usr/bin/env python3
"""Collect GitHub action items: review requests and recent comments on my PRs."""

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone

BOT_LOGINS = {"cicd-bot", "renovator", "renovate", "dependabot", "github-actions"}


def gh(args):
    proc = subprocess.run(["gh", *args], capture_output=True, text=True)
    if proc.returncode != 0:
        sys.exit(f"gh {' '.join(args[:2])} failed: {proc.stderr.strip()[:300]}")
    return proc.stdout


def gh_json(args):
    return json.loads(gh(args))


def parse_ts(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def review_thread_state(repo, number):
    owner, name = repo.split("/", 1)
    query = (
        "query($owner:String!,$name:String!,$number:Int!){"
        "repository(owner:$owner,name:$name){pullRequest(number:$number){"
        "reviewThreads(first:100){nodes{isResolved comments(first:100){"
        "nodes{databaseId}}}}}}}"
    )
    data = gh_json(
        ["api", "graphql", "-f", f"query={query}", "-F", f"owner={owner}",
         "-F", f"name={name}", "-F", f"number={number}"]
    )
    threads = data["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
    resolved = set()
    for thread in threads:
        if thread["isResolved"]:
            resolved.update(c["databaseId"] for c in thread["comments"]["nodes"])
    all_resolved = bool(threads) and all(t["isResolved"] for t in threads)
    return resolved, all_resolved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--exclude-repo",
        action="append",
        default=["netSkope/infrastructure"],
        help="repo to exclude from review requests (repeatable)",
    )
    parser.add_argument("--days", type=int, default=7, help="comment lookback window in days")
    args = parser.parse_args()

    me = gh(["api", "user", "--jq", ".login"]).strip()
    cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
    excluded = set(args.exclude_repo)
    items = []

    prs = gh_json(
        [
            "search", "prs", "--review-requested=@me", "--state=open", "--limit", "100",
            "--json", "repository,number,title,url,author,updatedAt,isDraft",
        ]
    )
    for pr in prs:
        repo = pr["repository"]["nameWithOwner"]
        author = pr["author"]["login"]
        if repo in excluded or author in BOT_LOGINS or pr["title"].startswith("Renovator"):
            continue
        reviews = gh_json(["api", f"repos/{repo}/pulls/{pr['number']}/reviews?per_page=100"])
        if any(r["user"]["login"] == me and r["state"] == "APPROVED" for r in reviews):
            continue
        items.append(
            {
                "id": f"gh-review-request:{repo}#{pr['number']}",
                "kind": "review_request",
                "repo": repo,
                "number": pr["number"],
                "title": pr["title"],
                "url": pr["url"],
                "author": pr["author"]["login"],
                "updated_at": pr["updatedAt"],
                "draft": pr.get("isDraft", False),
            }
        )

    my_prs = gh_json(
        [
            "search", "prs", "--author=@me", "--state=open", "--limit", "50",
            "--json", "repository,number,title,url",
        ]
    )
    for pr in my_prs:
        repo = pr["repository"]["nameWithOwner"]
        number = pr["number"]
        base = f"repos/{repo}"
        comments = []
        for c in gh_json(["api", f"{base}/issues/{number}/comments?per_page=100"]):
            comments.append(
                ("issue_comment", c["id"], c["user"]["login"], c["user"]["type"],
                 c["created_at"], c["html_url"], c.get("body") or "")
            )
        for c in gh_json(["api", f"{base}/pulls/{number}/comments?per_page=100"]):
            comments.append(
                ("review_comment", c["id"], c["user"]["login"], c["user"]["type"],
                 c["created_at"], c["html_url"], c.get("body") or "")
            )
        for r in gh_json(["api", f"{base}/pulls/{number}/reviews?per_page=100"]):
            body = r.get("body") or ""
            if not body.strip():
                continue
            comments.append(
                ("review", r["id"], r["user"]["login"], r["user"]["type"],
                 r["submitted_at"], r["html_url"], body)
            )
        my_latest = None
        for _, _, login, _, created, _, _ in comments:
            if login == me:
                ts = parse_ts(created)
                if ts and (my_latest is None or ts > my_latest):
                    my_latest = ts
        for c in gh_json(["api", f"{base}/pulls/{number}/commits?per_page=100"]):
            ts = parse_ts(c["commit"]["committer"]["date"])
            if ts and (my_latest is None or ts > my_latest):
                my_latest = ts
        resolved, all_resolved = None, False
        for kind, cid, login, utype, created, url, body in comments:
            if login == me or utype == "Bot" or login in BOT_LOGINS:
                continue
            if kind in ("review_comment", "review"):
                if resolved is None:
                    resolved, all_resolved = review_thread_state(repo, number)
                if kind == "review_comment" and cid in resolved:
                    continue
                if kind == "review" and all_resolved:
                    continue
            created_at = parse_ts(created)
            if created_at is None or created_at < cutoff:
                continue
            if my_latest is not None and created_at <= my_latest:
                continue
            items.append(
                {
                    "id": f"gh-{kind.replace('_', '-')}:{cid}",
                    "kind": "comment",
                    "comment_kind": kind,
                    "repo": repo,
                    "number": number,
                    "pr_title": pr["title"],
                    "pr_url": pr["url"],
                    "url": url,
                    "author": login,
                    "created_at": created,
                    "body": body.strip()[:800],
                }
            )

    print(json.dumps({"items": items}, indent=2))


if __name__ == "__main__":
    main()
