#!/usr/bin/env python3
"""Create the NGS FedRAMP/PBMM deployment Task for a swg-lookup-svc release.

  run.py collect --deploy-ticket ENG-XXXXXX
  run.py create --deploy-ticket ENG-XXXXXX --version V --promotion-ticket ENG-YYYYYY [--dry-run]
"""
import argparse
import base64
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

JIRA = "https://netskope.atlassian.net"
VERSION_RE = re.compile(r"\bv?\d+\.\d+\.\d+\b")
NGS_COMPONENT_ID = "35248"  # deployments
PREPROD_HELM_JOB = ("https://cdjenkinsfedh.fed02-mp-preprod.nc1.dfw2.usnssgovcloud.net"
                    "/job/one_button_swg-lookup-svc_helm/")
STACKS = ["fed01-mp-prod", "fed02-mp-prod", "pbmm01-mp-prod", "pbmm02-mp-prod"]
DATACENTERS = ["IAD3", "DFW2", "YYZ2", "YMQ2"]


def jira(method, path, body=None):
    auth = base64.b64encode(
        f"{os.environ['ATLASSIAN_EMAIL']}:{os.environ['ATLASSIAN_API_TOKEN']}".encode()).decode()
    req = urllib.request.Request(
        JIRA + path, method=method, data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json",
                 "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            data = resp.read()
            return json.loads(data) if data else {}
    except urllib.error.HTTPError as e:
        sys.exit(f"Jira {method} {path} -> {e.code}: {e.read().decode()[:1000]}")


def event_text(node):
    if isinstance(node, dict):
        return (node.get("text", "") if node.get("type") == "text" else "") + \
            "".join(event_text(value) for value in node.get("content", []))
    if isinstance(node, list):
        return "".join(event_text(value) for value in node)
    return ""


def deployment_date(description):
    def find_date(node):
        if isinstance(node, dict):
            if node.get("type") == "date":
                return int(node["attrs"]["timestamp"])
            for value in node.values():
                found = find_date(value)
                if found is not None:
                    return found
        elif isinstance(node, list):
            for value in node:
                found = find_date(value)
                if found is not None:
                    return found
        return None

    for table in description.get("content", []):
        if table.get("type") != "table":
            continue
        for row in table.get("content", []):
            cells = row.get("content", [])
            if cells and event_text(cells[0]).strip() == "Fed":
                timestamp = find_date(cells[1:])
                if timestamp is not None:
                    return datetime.datetime.fromtimestamp(timestamp / 1000, datetime.timezone.utc).date().isoformat()
    raise ValueError("Deployment ticket has no Fed deployment date in its Events table")


def collect(deploy_ticket, emit=True):
    issue = jira("GET", f"/rest/api/3/issue/{deploy_ticket}"
                        "?fields=summary,issuetype,issuelinks,customfield_20823,description")
    fields = issue["fields"]
    if fields["issuetype"]["name"] != "Deployment":
        raise ValueError(f"{deploy_ticket} is not a Deployment ticket")
    version = fields.get("customfield_20823")
    if not version:
        match = VERSION_RE.search(fields.get("summary", ""))
        version = match.group(0) if match else None
    if not version:
        raise ValueError(f"{deploy_ticket} has no release version")
    promotion_tickets = []
    existing_ngs_tickets = []
    for issue_link in fields.get("issuelinks", []):
        for side in ("outwardIssue", "inwardIssue"):
            other = issue_link.get(side)
            if not other:
                continue
            summary = other["fields"]["summary"]
            if summary.lower().startswith("[swg-lookup-svc] promote "):
                promotion_tickets.append(other["key"])
            if other["key"].startswith("NGS-") and summary.startswith("Deploy Swg-lookup-svc helm "):
                existing_ngs_tickets.append(other["key"])
    if len(promotion_tickets) > 1:
        raise ValueError(f"{deploy_ticket} has multiple promotion Stories: {', '.join(promotion_tickets)}")
    if not promotion_tickets:
        raise ValueError(f"{deploy_ticket} has no linked swg-lookup-svc promotion Story")
    result = {"deploy_ticket": deploy_ticket, "version": version,
              "promotion_ticket": promotion_tickets[0],
              "deployment_day": deployment_date(fields.get("description") or {}),
              "existing_ngs_ticket": existing_ngs_tickets[0] if existing_ngs_tickets else None,
              "existing_ngs_tickets": existing_ngs_tickets}
    if existing_ngs_tickets:
        if emit:
            print(json.dumps(result, indent=2))
        return result
    promotion = jira("GET", f"/rest/api/3/issue/{promotion_tickets[0]}?fields=issuelinks")
    ep_tickets = []
    for issue_link in promotion["fields"].get("issuelinks", []):
        for side in ("outwardIssue", "inwardIssue"):
            other = issue_link.get(side)
            if other and other["key"].startswith("EP-") and \
                    other["fields"]["summary"].startswith("Distribute swg-lookup-svc"):
                ep_tickets.append(other["key"])
    if len(ep_tickets) != 2:
        raise ValueError(f"{promotion_tickets[0]} must link to exactly two swg-lookup-svc EP distribution tickets")
    result["ep_tickets"] = ep_tickets
    if emit:
        print(json.dumps(result, indent=2))
    return result


def text(value, bold=False):
    node = {"type": "text", "text": value}
    if bold:
        node["marks"] = [{"type": "strong"}]
    return node


def paragraph(*content):
    return {"type": "paragraph", "content": list(content)}


def cell(*content, header=False):
    return {"type": "tableHeader" if header else "tableCell", "content": list(content)}


def description(version, ep_tickets, deployment_day):
    headers = ["Pipeline Name", "Build Version", "Rollback Version", "FedRAMP/PBMM Stacks"]
    stacks = {"type": "bulletList", "content": [
        {"type": "listItem", "content": [paragraph(text(stack))]} for stack in STACKS]}
    table = {"type": "table", "attrs": {"isNumberColumnEnabled": False, "layout": "default"},
             "content": [
                 {"type": "tableRow", "content": [cell(paragraph(text(h, True)), header=True) for h in headers]},
                 {"type": "tableRow", "content": [
                     cell(paragraph(text("one_button_swg-lookup-svc_helm"))),
                     cell(paragraph(text(version))), cell(paragraph(text("N/A"))), cell(stacks)]}]}
    ep_links = [node for key in ep_tickets for node in
                ({"type": "inlineCard", "attrs": {"url": f"{JIRA}/browse/{key}"}}, text(" "))]
    return {"type": "doc", "version": 1, "content": [
        paragraph(text(f"Deploy Swg-lookup-svc helm ({version}) to [FedRAMP|PBMM].")),
        table,
        paragraph(text("Deployment day :", True), text(f" {deployment_day}")),
        paragraph(text("Promotion Completion confirmation :", True), text(" "), *ep_links,
                  {"type": "hardBreak"}, text("Fed-Preprod Deployment Validation :", True), text(" "),
                  {"type": "text", "text": PREPROD_HELM_JOB,
                   "marks": [{"type": "link", "attrs": {"href": PREPROD_HELM_JOB}},
                             {"type": "underline"}]}),
    ]}


def create(deploy_ticket, version, promotion_ticket, dry_run):
    current = collect(deploy_ticket, emit=False)
    if current["existing_ngs_tickets"]:
        raise ValueError(f"{deploy_ticket} already has {', '.join(current['existing_ngs_tickets'])}")
    if version != current["version"] or promotion_ticket != current["promotion_ticket"]:
        raise ValueError("confirmed version or promotion ticket does not match the Deployment ticket")
    fields = {
        "project": {"key": "NGS"},
        "issuetype": {"name": "Task"},
        "summary": f"Deploy Swg-lookup-svc helm ({version}) to [FedRAMP|PBMM]",
        "description": description(version, current["ep_tickets"], current["deployment_day"]),
        "components": [{"id": NGS_COMPONENT_ID}],
        "customfield_17280": [{"value": dc} for dc in DATACENTERS],
        "customfield_18406": {"value": "Systems", "child": {"value": "Deployments"}},
        "customfield_18408": {"value": "Kubernetes"},
        "customfield_22697": {"value": "FedRAMP", "child": {"value": "Production"}},
    }
    update = {"issuelinks": [{"add": {"type": {"name": "Relates"},
                                      "outwardIssue": {"key": key}}}
                             for key in [deploy_ticket] + current["ep_tickets"]]}
    if dry_run:
        payload = {"fields": fields, "update": update}
        print(json.dumps(payload, indent=2))
        return payload
    key = jira("POST", "/rest/api/3/issue", {"fields": fields, "update": update})["key"]
    print(f"created {key}: {JIRA}/browse/{key}", flush=True)
    print(f"{key} now relates to {', '.join([deploy_ticket] + current['ep_tickets'])}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    collect_parser = sub.add_parser("collect")
    collect_parser.add_argument("--deploy-ticket", required=True)
    create_parser = sub.add_parser("create")
    create_parser.add_argument("--deploy-ticket", required=True)
    create_parser.add_argument("--version", required=True)
    create_parser.add_argument("--promotion-ticket", required=True)
    create_parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.cmd == "collect":
        collect(args.deploy_ticket)
    else:
        create(args.deploy_ticket, args.version, args.promotion_ticket, args.dry_run)


if __name__ == "__main__":
    main()
