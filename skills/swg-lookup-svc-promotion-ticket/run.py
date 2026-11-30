#!/usr/bin/env python3
"""Collect the version from a swg-lookup-svc deploy ticket and create its fed-preprod promotion Story.

  run.py collect --deploy-ticket ENG-XXXXXX
      -> JSON: deploy_ticket, version, pdv_version, existing_promotion_link
  run.py create --deploy-ticket ENG-XXXXXX --version V --pdv-version P [--fix-version FV] [--dry-run]
  run.py distribute --promotion-ticket ENG-YYYYYY --version V --pdv-version P [--dry-run]
      Create the EP "Distribute ... to fedramp-prod, pbmm-prod" Tasks for both images
      (modeled on EP-109736 / EP-109737) and link them from the promotion Story.
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

REPO = "netSkope/swg-lookup-svc"
PDV_REPO = "netSkope/swg-lookup-svc-pdv"
JIRA = "https://netskope.atlassian.net"
VERSION_RE = re.compile(r"\bv?\d+\.\d+\.\d+\b")

COMPONENT_ID = "28059"  # URL Security (URLSec)
EP_COMPONENT_ID = "27945"  # govskope-distribution
EP_PROMOTER = "712020:ef473689-cbbd-4b07-887e-5eef813fe673"  # EP Artifact Promoter
PREPROD_HELM_JOB = ("https://cdjenkinsfedh.fed02-mp-preprod.nc1.dfw2.usnssgovcloud.net"
                    "/job/one_button_swg-lookup-svc_helm/")


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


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


def latest_pdv_tag():
    r = sh(["gh", "release", "view", "-R", PDV_REPO, "--json", "tagName", "--jq", ".tagName"])
    if r.returncode != 0:
        sys.exit(f"gh release view failed for {PDV_REPO}: {r.stderr.strip()}")
    return r.stdout.strip()


def description_texts(node, out):
    for c in (node.get("content") or []):
        if c.get("type") == "text":
            out.append(c.get("text", ""))
        description_texts(c, out)


def pdv_from_description(description):
    texts = []
    description_texts(description or {}, texts)
    for i, t in enumerate(texts):
        if "pdv" in t.lower():
            # the version tag sits in the bullet right after the "PDV Version" heading
            for nxt in texts[i + 1:]:
                m = VERSION_RE.search(nxt)
                if m:
                    return m.group(0)
    return None


def existing_ep_tickets(promotion_ticket):
    issue = jira("GET", f"/rest/api/3/issue/{promotion_ticket}?fields=issuelinks")
    eps = {}
    for l in issue["fields"].get("issuelinks", []):
        other = l.get("outwardIssue") or l.get("inwardIssue")
        if other and other["key"].startswith("EP-"):
            m = VERSION_RE.search(other["fields"]["summary"])
            if m:
                eps[m.group(0)] = other["key"]
    return eps


def collect(deploy_ticket):
    issue = jira("GET", f"/rest/api/3/issue/{deploy_ticket}"
                        "?fields=summary,issuelinks,customfield_20823,description")
    f = issue["fields"]
    version = f.get("customfield_20823")
    if not version:
        m = VERSION_RE.search(f.get("summary", ""))
        version = m.group(0) if m else None
    pdv = pdv_from_description(f.get("description")) or latest_pdv_tag()
    existing = None
    for l in f.get("issuelinks", []):
        for side in ("outwardIssue", "inwardIssue"):
            other = l.get(side)
            if other and other["fields"]["summary"].lower().startswith("[swg-lookup-svc] promote "):
                existing = other["key"]
    print(json.dumps({"deploy_ticket": deploy_ticket, "version": version,
                      "pdv_version": pdv, "existing_promotion_link": existing}, indent=2))


def create(deploy_ticket, version, pdv_version, fix_version, dry_run):
    me = jira("GET", "/rest/api/3/myself")["accountId"]
    text = f"promote swg-lookup-svc:{version}, swg-lookup-svc-pdv:{pdv_version} to fed-preprod"
    fields = {
        "project": {"key": "ENG"},
        "issuetype": {"name": "Story"},
        "summary": f"[swg-lookup-svc] {text}",
        "description": {"type": "doc", "version": 1, "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": text}]}]},
        "components": [{"id": COMPONENT_ID}],
        "assignee": {"accountId": me},
    }
    if fix_version:
        fields["fixVersions"] = [{"name": fix_version}]
    if dry_run:
        print(json.dumps({"create": {"fields": fields},
                          "then_link_on_deploy_ticket": {
                              "type": {"name": "Relates"},
                              "outwardIssue": {"key": deploy_ticket},
                              "inwardIssue": {"key": "PLACEHOLDER promotion key"}}}, indent=2))
        return
    key = jira("POST", "/rest/api/3/issue", {"fields": fields})["key"]
    # the deploy ticket links out to the promotion Story, not the other way round
    jira("POST", "/rest/api/3/issueLink",
         {"type": {"name": "Relates"},
          "outwardIssue": {"key": deploy_ticket},
          "inwardIssue": {"key": key}})
    print(f"created {key}: {JIRA}/browse/{key}; {deploy_ticket} now relates to it")


def ep_description(image, deploy_type, version, email, pdv_signoff):
    yaml = ("---\n####### this part not required ######\nservices:\n"
            f"  - name: {image}\n    deployment-type: {deploy_type}\n    version: {version}\n"
            "destination:\n  - name: fedramp\n    type: prod\n  - name: pbmm\n    type: prod\n"
            f"notification:\n  email:\n    - {email}")
    bullets = [
        {"type": "listItem", "content": [{"type": "paragraph", "content": [
            {"type": "text", "text": "This version has already been deployed to Fed Preprod "
                                     "in swg-lookup-svc fed02-mp-preprod: "},
            {"type": "text", "text": PREPROD_HELM_JOB,
             "marks": [{"type": "link", "attrs": {"href": PREPROD_HELM_JOB}},
                        {"type": "underline"}]}]}]}]
    if pdv_signoff:
        bullets.append({"type": "listItem", "content": [{"type": "paragraph", "content": [
            {"type": "text", "text": "PDV sign-off: Done"}]}]})
    return {"type": "doc", "version": 1, "content": [
        {"type": "codeBlock", "attrs": {"wrap": True},
         "content": [{"type": "text", "text": yaml}]},
        {"type": "paragraph"},
        {"type": "bulletList", "content": bullets}]}


def distribute(promotion_ticket, version, pdv_version, dry_run):
    me = jira("GET", "/rest/api/3/myself")
    email = me.get("emailAddress") or os.environ["ATLASSIAN_EMAIL"]
    images = [("swg-lookup-svc", "helm", version, True),
              ("swg-lookup-svc-pdv", "docker", pdv_version, True)]
    existing = existing_ep_tickets(promotion_ticket)
    plan = []
    for image, deploy_type, ver, signoff in images:
        fields = {
            "project": {"key": "EP"},
            "issuetype": {"name": "Task"},
            "summary": f"Distribute {image}:{ver} to fedramp-prod, pbmm-prod",
            "description": ep_description(image, deploy_type, ver, email, signoff),
            "components": [{"id": EP_COMPONENT_ID}],
            "assignee": {"accountId": EP_PROMOTER},
            "customfield_10004": 1,  # Story Points, required on EP create
        }
        plan.append({"image": image, "fields": fields, "already_exists": existing.get(ver)})
    if dry_run:
        print(json.dumps({"tickets": plan,
                          "then_link_on_promotion_ticket": {
                              "type": {"name": "Relates"},
                              "outwardIssue": {"key": promotion_ticket},
                              "inwardIssue": {"key": "PLACEHOLDER EP key"}}}, indent=2))
        return
    for p in plan:
        if p["already_exists"]:
            print(f"skipped {p['image']}: {p['already_exists']} already distributes it")
            continue
        key = jira("POST", "/rest/api/3/issue", {"fields": p["fields"]})["key"]
        # the promotion Story links out to the EP tickets, mirroring EP-109736/EP-109737
        jira("POST", "/rest/api/3/issueLink",
             {"type": {"name": "Relates"},
              "outwardIssue": {"key": promotion_ticket},
              "inwardIssue": {"key": key}})
        print(f"created {key}: {JIRA}/browse/{key}; {promotion_ticket} now relates to it")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--deploy-ticket", required=True)
    cr = sub.add_parser("create")
    cr.add_argument("--deploy-ticket", required=True)
    cr.add_argument("--version", required=True)
    cr.add_argument("--pdv-version", required=True)
    cr.add_argument("--fix-version", default=None)
    cr.add_argument("--dry-run", action="store_true")
    d = sub.add_parser("distribute")
    d.add_argument("--promotion-ticket", required=True)
    d.add_argument("--version", required=True)
    d.add_argument("--pdv-version", required=True)
    d.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if a.cmd == "collect":
        collect(a.deploy_ticket)
    elif a.cmd == "create":
        create(a.deploy_ticket, a.version, a.pdv_version, a.fix_version, a.dry_run)
    else:
        distribute(a.promotion_ticket, a.version, a.pdv_version, a.dry_run)


if __name__ == "__main__":
    main()
