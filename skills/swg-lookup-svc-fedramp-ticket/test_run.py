import contextlib
import datetime
import importlib.util
import io
import json
import pathlib
import unittest
from unittest import mock

MODULE_PATH = pathlib.Path(__file__).with_name("run.py")
SPEC = importlib.util.spec_from_file_location("fedramp_ticket", MODULE_PATH)
fedramp_ticket = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fedramp_ticket)


def promotion():
    return {"fields": {"issuelinks": [
        link("EP-112658", "Distribute swg-lookup-svc:v1.0.2405 to fedramp-prod, pbmm-prod"),
        link("EP-112659", "Distribute swg-lookup-svc-pdv:v1.0.164 to fedramp-prod, pbmm-prod"),
    ]}}


def deployment(links=None, version="v1.0.2405"):
    return {"fields": {        "issuetype": {"name": "Deployment"},
        "summary": f"[swg-lookup-svc] deploy {version}",
        "customfield_20823": version,
        "issuelinks": links or [],
        "description": {"type": "doc", "version": 1, "content": [
            {"type": "table", "content": [
                {"type": "tableRow", "content": [
                    {"type": "tableCell", "content": [
                        {"type": "paragraph", "content": [{"type": "text", "text": "Batch 1 (09:00, UTC+8)"}]}]},
                    {"type": "tableCell", "content": [
                        {"type": "paragraph", "content": [
                            {"type": "date", "attrs": {"timestamp": "1795996800000"}}]}]}]},
                {"type": "tableRow", "content": [
                    {"type": "tableCell", "content": [
                        {"type": "paragraph", "content": [{"type": "text", "text": "Fed"}]}]},
                    {"type": "tableCell", "content": [
                        {"type": "date", "attrs": {"timestamp": "1796601600000"}}]}]},
            ]},
        ]},
    }}


def link(key, summary, direction="outwardIssue"):
    return {direction: {"key": key, "fields": {"summary": summary}}}


class FedrampTicketTest(unittest.TestCase):
    def test_collect_reads_version_and_promotion_story(self):
        issue = deployment([
            link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405 to fed-preprod"),
            link("ENG-1", "unrelated"),
        ])
        with mock.patch.object(fedramp_ticket, "jira", side_effect=[issue, promotion()]):
            result = fedramp_ticket.collect("ENG-1358185")
        self.assertEqual(result["version"], "v1.0.2405")
        self.assertEqual(result["promotion_ticket"], "ENG-1409938")
        self.assertEqual(result["ep_tickets"], ["EP-112658", "EP-112659"])
        self.assertEqual(result["deployment_day"], "2026-12-07")
        self.assertIsNone(result["existing_ngs_ticket"])

    def test_collect_rejects_non_deployment_ticket(self):
        issue = deployment()
        issue["fields"]["issuetype"]["name"] = "Story"
        with mock.patch.object(fedramp_ticket, "jira", return_value=issue):
            with self.assertRaisesRegex(ValueError, "Deployment"):
                fedramp_ticket.collect("ENG-1358185")

    def test_collect_requires_promotion_story(self):
        with mock.patch.object(fedramp_ticket, "jira", return_value=deployment()):
            with self.assertRaisesRegex(ValueError, "promotion Story"):
                fedramp_ticket.collect("ENG-1358185")

    def test_collect_detects_existing_ngs_link(self):
        issue = deployment([
            link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405"),
            link("NGS-11351", "Deploy Swg-lookup-svc helm (v1.0.2405) to [FedRAMP|PBMM]"),
        ])
        with mock.patch.object(fedramp_ticket, "jira", side_effect=[issue, promotion()]):
            result = fedramp_ticket.collect("ENG-1358185")
        self.assertEqual(result["existing_ngs_ticket"], "NGS-11351")

    def test_collect_requires_fed_deployment_date(self):
        issue = deployment([link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405")])
        issue["fields"]["description"] = {"type": "doc", "version": 1, "content": []}
        with mock.patch.object(fedramp_ticket, "jira", return_value=issue):
            with self.assertRaisesRegex(ValueError, "Fed deployment date"):
                fedramp_ticket.collect("ENG-1358185")

    def test_dry_run_matches_original_ngs_ticket_without_later_automation(self):
        with mock.patch.object(fedramp_ticket, "jira", side_effect=[
                deployment([link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405")]),
                promotion()]):
            payload = fedramp_ticket.create("ENG-1358185", "v1.0.2405", "ENG-1409938", True)
        fields = payload["fields"]
        self.assertEqual(fields["project"], {"key": "NGS"})
        self.assertEqual(fields["issuetype"], {"name": "Task"})
        self.assertEqual(fields["summary"], "Deploy Swg-lookup-svc helm (v1.0.2405) to [FedRAMP|PBMM]")
        self.assertEqual(fields["components"], [{"id": "35248"}])
        self.assertEqual(fields["customfield_17280"], [{"value": dc} for dc in ["IAD3", "DFW2", "YYZ2", "YMQ2"]])
        self.assertNotIn("duedate", fields)
        self.assertNotIn("then_set_due_date", payload)
        deployment_day = fields["description"]["content"][2]
        self.assertEqual(deployment_day["content"][0]["text"], "Deployment day :")
        self.assertEqual(deployment_day["content"][1]["text"], " 2026-12-07")
        self.assertEqual(fields["customfield_18406"], {"value": "Systems", "child": {"value": "Deployments"}})
        self.assertEqual(fields["customfield_18408"], {"value": "Kubernetes"})
        self.assertEqual(fields["customfield_22697"], {"value": "FedRAMP", "child": {"value": "Production"}})
        self.assertNotIn("reporter", fields)
        self.assertNotIn("assignee", fields)
        self.assertNotIn("labels", fields)
        text = json.dumps(fields["description"])
        for stack in ("fed01-mp-prod", "fed02-mp-prod", "pbmm01-mp-prod", "pbmm02-mp-prod"):
            self.assertIn(stack, text)
        self.assertIn("one_button_swg-lookup-svc_helm", text)
        self.assertIn("Rollback Version", text)
        self.assertIn("N/A", text)
        self.assertIn("EP-112658", text)
        self.assertIn("EP-112659", text)
        self.assertNotIn("ENG-1409938", text)
        self.assertIn(fedramp_ticket.PREPROD_HELM_JOB, text)
        link_marks = [mark for node in fields["description"]["content"][3]["content"]
                      if node.get("text") == fedramp_ticket.PREPROD_HELM_JOB
                      for mark in node.get("marks", [])]
        self.assertIn({"type": "link", "attrs": {"href": fedramp_ticket.PREPROD_HELM_JOB}}, link_marks)
        self.assertIn({"type": "underline"}, link_marks)
        self.assertNotIn("Triage IQ", text)
        self.assertNotIn("AI Analysis", text)
        self.assertNotIn("Scoped to", text)
        self.assertEqual([entry["add"]["outwardIssue"]["key"] for entry in payload["update"]["issuelinks"]],
                         ["ENG-1358185", "EP-112658", "EP-112659"])

    def test_collect_rejects_multiple_promotion_stories(self):
        issue = deployment([
            link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405"),
            link("ENG-1409999", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2406"),
        ])
        with mock.patch.object(fedramp_ticket, "jira", return_value=issue):
            with self.assertRaisesRegex(ValueError, "multiple promotion Stories"):
                fedramp_ticket.collect("ENG-1358185")

    def test_collect_reports_all_existing_ngs_links(self):
        issue = deployment([
            link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405"),
            link("NGS-11351", "Deploy Swg-lookup-svc helm (v1.0.2405) to [FedRAMP|PBMM]"),
            link("NGS-12000", "Deploy Swg-lookup-svc helm (v1.0.2405) to [FedRAMP|PBMM]", "inwardIssue"),
        ])
        with mock.patch.object(fedramp_ticket, "jira", side_effect=[issue, promotion()]):
            result = fedramp_ticket.collect("ENG-1358185")
        self.assertEqual(result["existing_ngs_ticket"], "NGS-11351")
        self.assertEqual(result["existing_ngs_tickets"], ["NGS-11351", "NGS-12000"])

    def test_create_revalidates_inputs_and_refuses_duplicate_without_writes(self):
        issue = deployment([
            link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405"),
            link("NGS-11351", "Deploy Swg-lookup-svc helm (v1.0.2405) to [FedRAMP|PBMM]"),
        ])
        with mock.patch.object(fedramp_ticket, "jira", return_value=issue) as jira:
            with self.assertRaisesRegex(ValueError, "already has NGS-11351"):
                fedramp_ticket.create("ENG-1358185", "v1.0.2405", "ENG-1409938", False)
        self.assertFalse(any(call.args[0] == "POST" for call in jira.call_args_list))

    def test_create_rejects_mismatched_confirmation_without_writes(self):
        issue = deployment([link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405")])
        with mock.patch.object(fedramp_ticket, "jira", side_effect=[issue, promotion()]) as jira:
            with self.assertRaisesRegex(ValueError, "does not match"):
                fedramp_ticket.create("ENG-1358185", "v9.9.9", "ENG-1409938", False)
        self.assertFalse(any(call.args[0] == "POST" for call in jira.call_args_list))

    def test_create_links_ticket_without_any_due_date_edit(self):
        calls = []

        def fake_jira(method, path, body=None):
            calls.append((method, path, body))
            if path.startswith("/rest/api/3/issue/ENG-1409938"):
                return promotion()
            if path.startswith("/rest/api/3/issue/ENG-"):
                return deployment([link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405")])
            if path == "/rest/api/3/issue":
                return {"key": "NGS-12000"}
            return {}

        output = io.StringIO()
        with mock.patch.object(fedramp_ticket, "jira", side_effect=fake_jira), contextlib.redirect_stdout(output):
            fedramp_ticket.create("ENG-1358185", "v1.0.2405", "ENG-1409938", False)
        self.assertFalse(any(method == "PUT" for method, _, _ in calls))
        self.assertEqual(calls[-1][1], "/rest/api/3/issue")
        self.assertIn("now relates to ENG-1358185, EP-112658, EP-112659", output.getvalue())

    def test_create_reports_created_key_when_create_response_is_invalid(self):
        def fake_jira(method, path, body=None):
            if path.startswith("/rest/api/3/issue/ENG-1409938"):
                return promotion()
            if path.startswith("/rest/api/3/issue/ENG-"):
                return deployment([link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405")])
            if path == "/rest/api/3/myself":
                return {"accountId": "me"}
            if path == "/rest/api/3/issue":
                raise RuntimeError("create failed")

        output = io.StringIO()
        with mock.patch.object(fedramp_ticket, "jira", side_effect=fake_jira), contextlib.redirect_stdout(output):
            with self.assertRaisesRegex(RuntimeError, "create failed"):
                fedramp_ticket.create("ENG-1358185", "v1.0.2405", "ENG-1409938", False)
        self.assertNotIn("https://netskope.atlassian.net/browse/NGS-12000", output.getvalue())

    def test_create_creates_ticket_with_deployment_and_ep_links(self):
        calls = []

        def fake_jira(method, path, body=None):
            calls.append((method, path, body))
            if path.startswith("/rest/api/3/issue/ENG-1409938"):
                return promotion()
            if path.startswith("/rest/api/3/issue/ENG-"):
                return deployment([link("ENG-1409938", "[swg-lookup-svc] promote swg-lookup-svc:v1.0.2405")])
            if path == "/rest/api/3/myself":
                return {"accountId": "me"}
            if path == "/rest/api/3/issue":
                return {"key": "NGS-12000"}
            return {}

        output = io.StringIO()
        with mock.patch.object(fedramp_ticket, "jira", side_effect=fake_jira), contextlib.redirect_stdout(output):
            fedramp_ticket.create("ENG-1358185", "v1.0.2405", "ENG-1409938", False)
        self.assertEqual(calls[-1][0:2], ("POST", "/rest/api/3/issue"))
        self.assertEqual([entry["add"]["outwardIssue"]["key"]
                          for entry in calls[-1][2]["update"]["issuelinks"]],
                         ["ENG-1358185", "EP-112658", "EP-112659"])
        self.assertIn("https://netskope.atlassian.net/browse/NGS-12000", output.getvalue())


if __name__ == "__main__":
    unittest.main()
