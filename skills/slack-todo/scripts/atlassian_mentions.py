#!/usr/bin/env python3
"""Collect Jira mentions, assigned tickets due soon, and Confluence mentions."""

import argparse
import base64
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone


def env(name):
    value = os.environ.get(name)
    if not value:
        sys.exit(f"{name} is not set; see the jira skill setup for ATLASSIAN_* variables")
    return value


SITE = f"https://{env('ATLASSIAN_SITE')}.atlassian.net"
AUTH = base64.b64encode(f"{env('ATLASSIAN_EMAIL')}:{env('ATLASSIAN_API_TOKEN')}".encode()).decode()


def get(path, params=None):
    url = f"{SITE}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {AUTH}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        sys.exit(f"GET {path} failed: HTTP {err.code} {err.read().decode(errors='replace')[:300]}")
    except urllib.error.URLError as err:
        sys.exit(f"GET {path} failed: {err.reason}")


def parse_ts(value):
    try:
        return datetime.fromisoformat(re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", value.replace("Z", "+00:00")))
    except (AttributeError, ValueError):
        return None


def mentions(node, me):
    if isinstance(node, dict):
        if node.get("type") == "mention" and node.get("attrs", {}).get("id") == me:
            return True
        return any(mentions(v, me) for v in node.values())
    if isinstance(node, list):
        return any(mentions(v, me) for v in node)
    return False


def adf_text(node):
    if isinstance(node, list):
        return "".join(adf_text(n) for n in node)
    if not isinstance(node, dict):
        return ""
    if node.get("type") == "text":
        return node.get("text", "")
    if node.get("type") == "mention":
        return node.get("attrs", {}).get("text", "@?")
    text = adf_text(node.get("content", []))
    return text + "\n" if node.get("type") in ("paragraph", "heading", "listItem") else text


def is_human(user, me):
    return user and user.get("accountId") != me and user.get("accountType", "atlassian") == "atlassian"


def jira_items(me, cutoff, days):
    items, token = [], None
    while True:
        params = {
            "jql": f'text ~ "{me}" AND updated >= -{days}d ORDER BY updated DESC',
            "fields": "summary,status,description,comment,reporter,created",
            "maxResults": 50,
        }
        if token:
            params["nextPageToken"] = token
        page = get("/rest/api/3/search/jql", params)
        for issue in page.get("issues", []):
            key, f = issue["key"], issue["fields"]
            comments = f["comment"]["comments"]
            if f["comment"]["total"] > len(comments):
                comments = get(f"/rest/api/3/issue/{key}/comment", {"maxResults": 100, "orderBy": "-created"})["comments"]
            mine = [parse_ts(c["created"]) for c in comments if c["author"].get("accountId") == me]
            my_latest = max((t for t in mine if t), default=None)
            base = {"kind": "jira_mention", "key": key, "summary": f["summary"], "status": f["status"]["name"]}
            created = parse_ts(f["created"])
            if mentions(f.get("description"), me) and is_human(f.get("reporter"), me) and created and created >= cutoff:
                items.append({**base, "id": f"jira-description:{key}", "url": f"{SITE}/browse/{key}",
                              "author": f["reporter"]["displayName"], "created_at": f["created"],
                              "body": adf_text(f["description"]).strip()[:800]})
            for c in comments:
                ts = parse_ts(c["created"])
                if not (mentions(c["body"], me) and is_human(c["author"], me) and ts and ts >= cutoff):
                    continue
                if my_latest and ts <= my_latest:
                    continue
                items.append({**base, "id": f"jira-comment:{c['id']}",
                              "url": f"{SITE}/browse/{key}?focusedCommentId={c['id']}",
                              "author": c["author"]["displayName"], "created_at": c["created"],
                              "body": adf_text(c["body"]).strip()[:800]})
        token = page.get("nextPageToken")
        if not token:
            return items


def jira_due_items(days):
    items, token = [], None
    today = date.today()
    while True:
        params = {
            "jql": f'assignee = currentUser() AND resolution = Unresolved AND duedate >= startOfDay() AND duedate <= endOfDay("+{days}d") ORDER BY duedate ASC',
            "fields": "summary,status,duedate",
            "maxResults": 50,
        }
        if token:
            params["nextPageToken"] = token
        page = get("/rest/api/3/search/jql", params)
        for issue in page.get("issues", []):
            key, f = issue["key"], issue["fields"]
            due_date = date.fromisoformat(f["duedate"])
            priority_band = "high" if (due_date - today).days <= 3 else "medium"
            items.append({
                "id": f"jira-due:{key}:{f['duedate']}:{priority_band}",
                "kind": "jira_due",
                "key": key,
                "summary": f["summary"],
                "status": f["status"]["name"],
                "url": f"{SITE}/browse/{key}",
                "due_date": f["duedate"],
            })
        token = page.get("nextPageToken")
        if not token:
            return items


def storage_excerpt(storage, me):
    marked = re.sub(rf'<ac:link>\s*<ri:user ri:account-id="{re.escape(me)}"[^>]*/>\s*</ac:link>', " @me ", storage)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", marked))).strip()
    at = text.find("@me")
    return text[max(0, at - 300): at + 500] if at >= 0 else text[:800]


def confluence_items(me, days):
    items, start = [], 0
    cql = f'mention = currentUser() AND type in (page, blogpost, comment) AND lastmodified >= now("-{days}d")'
    while True:
        page = get("/wiki/rest/api/content/search", {
            "cql": cql, "limit": 50, "start": start,
            "expand": "version,space,body.storage,container",
        })
        for c in page.get("results", []):
            by = c["version"].get("by", {})
            if not is_human(by, me):
                continue
            title = c["container"]["title"] if c["type"] == "comment" else c["title"]
            items.append({
                "id": f"confluence-mention:{c['id']}",
                "kind": "confluence_mention",
                "content_type": c["type"],
                "title": title,
                "space": c.get("space", {}).get("name"),
                "url": f"{SITE}/wiki{c['_links']['webui']}",
                "author": by.get("displayName"),
                "modified_at": c["version"]["when"],
                "body": storage_excerpt(c["body"]["storage"]["value"], me),
            })
        if page.get("size", 0) < 50:
            return items
        start += 50


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=7, help="lookback and due-ahead window in days")
    args = parser.parse_args()
    me = get("/rest/api/3/myself")["accountId"]
    cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
    items = jira_items(me, cutoff, args.days) + jira_due_items(args.days) + confluence_items(me, args.days)
    print(json.dumps({"items": items}, indent=2))


if __name__ == "__main__":
    main()
