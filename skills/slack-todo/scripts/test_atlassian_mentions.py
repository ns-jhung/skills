import os
import unittest
from datetime import date
from unittest.mock import patch

os.environ["ATLASSIAN_SITE"] = "example"
os.environ["ATLASSIAN_EMAIL"] = "me@example.com"
os.environ["ATLASSIAN_API_TOKEN"] = "token"

import atlassian_mentions as collector


class JiraDueItemsTest(unittest.TestCase):
    @patch.object(collector, "get")
    def test_query_selects_assigned_unresolved_tickets_due_within_window(self, get):
        get.return_value = {"issues": []}

        self.assertEqual(collector.jira_due_items(7), [])

        get.assert_called_once_with("/rest/api/3/search/jql", {
            "jql": 'assignee = currentUser() AND resolution = Unresolved AND duedate >= startOfDay() AND duedate <= endOfDay("+7d") ORDER BY duedate ASC',
            "fields": "summary,status,duedate",
            "maxResults": 50,
        })

    @patch.object(collector, "get")
    @patch("atlassian_mentions.date")
    def test_maps_due_tickets_and_follows_pagination(self, mock_date, get):
        mock_date.today.return_value = date(2026, 12, 30)
        mock_date.fromisoformat.side_effect = date.fromisoformat
        get.side_effect = [
            {
                "issues": [{
                    "key": "ENG-1",
                    "fields": {
                        "summary": "Due today",
                        "status": {"name": "In Progress"},
                        "duedate": "2026-12-30",
                    },
                }],
                "nextPageToken": "next",
            },
            {
                "issues": [{
                    "key": "ENG-2",
                    "fields": {
                        "summary": "Due in seven days",
                        "status": {"name": "To Do"},
                        "duedate": "2027-01-06",
                    },
                }],
            },
        ]

        self.assertEqual(collector.jira_due_items(7), [
            {
                "id": "jira-due:ENG-1:2026-12-30:high",
                "kind": "jira_due",
                "key": "ENG-1",
                "summary": "Due today",
                "status": "In Progress",
                "url": "https://example.atlassian.net/browse/ENG-1",
                "due_date": "2026-12-30",
            },
            {
                "id": "jira-due:ENG-2:2027-01-06:medium",
                "kind": "jira_due",
                "key": "ENG-2",
                "summary": "Due in seven days",
                "status": "To Do",
                "url": "https://example.atlassian.net/browse/ENG-2",
                "due_date": "2027-01-06",
            },
        ])
        self.assertEqual(get.call_args_list[1].args[1]["nextPageToken"], "next")

    @patch.object(collector, "get")
    @patch("atlassian_mentions.date")
    def test_due_item_id_changes_when_ticket_enters_high_priority_window(self, mock_date, get):
        mock_date.fromisoformat.side_effect = date.fromisoformat
        get.return_value = {
            "issues": [{
                "key": "ENG-2",
                "fields": {
                    "summary": "Due in seven days",
                    "status": {"name": "To Do"},
                    "duedate": "2027-01-06",
                },
            }],
        }
        mock_date.today.return_value = date(2026, 12, 30)
        medium = collector.jira_due_items(7)
        mock_date.today.return_value = date(2027, 1, 3)
        high = collector.jira_due_items(7)

        self.assertEqual(medium[0]["id"], "jira-due:ENG-2:2027-01-06:medium")
        self.assertEqual(high[0]["id"], "jira-due:ENG-2:2027-01-06:high")


if __name__ == "__main__":
    unittest.main()
