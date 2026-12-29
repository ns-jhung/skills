#!/usr/bin/env python3
"""Track analyzed Gmail messages and GitHub items so reruns skip them."""

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

BUCKETS = {"action", "waiting", "fyi"}
RETENTION_DAYS = 30


def state_path():
    return Path(os.environ.get("SLACK_TODO_STATE", "~/.claude/slack-todo-state.json")).expanduser()


def load():
    path = state_path()
    if not path.exists():
        return {"last_run": None, "messages": {}}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as err:
        sys.exit(f"invalid state file {path}: {err}")
    if not isinstance(data.get("messages"), dict):
        sys.exit(f"invalid state file {path}: missing messages object")
    data.setdefault("last_run", None)
    return data


def save(state):
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".slack-todo-", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(state, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def read_messages(raw):
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as err:
        sys.exit(f"invalid JSON input: {err}")
    if isinstance(data, dict):
        messages = data.get("messages", data.get("items"))
    else:
        messages = data
    if not isinstance(messages, list):
        sys.exit("input must be a JSON list or an object with a messages list")
    for message in messages:
        if not isinstance(message, dict) or not message.get("id"):
            sys.exit("every message needs an id")
    return messages


def filter_messages(raw):
    state = load()
    analyze, skipped = [], []
    for message in read_messages(raw):
        seen = state["messages"].get(message["id"])
        if seen is None:
            analyze.append(message)
        else:
            skipped.append(
                {
                    "id": message["id"],
                    "analyzed_at": seen.get("analyzed_at"),
                    "bucket": seen.get("bucket"),
                }
            )
    return {"last_run": state["last_run"], "analyze": analyze, "skipped": skipped}


def prune(state, now):
    cutoff = now - timedelta(days=RETENTION_DAYS)
    kept = {}
    for message_id, entry in state["messages"].items():
        try:
            analyzed_at = datetime.fromisoformat(entry.get("analyzed_at", ""))
        except ValueError:
            kept[message_id] = entry
            continue
        if analyzed_at >= cutoff:
            kept[message_id] = entry
    state["messages"] = kept


def record(raw):
    messages = read_messages(raw)
    state = load()
    now = datetime.now().astimezone()
    stamp = now.isoformat(timespec="seconds")
    for message in messages:
        bucket = message.get("bucket")
        if bucket not in BUCKETS:
            sys.exit(f"message {message['id']} has invalid bucket: {bucket!r}")
        state["messages"][message["id"]] = {
            "bucket": bucket,
            "title": message.get("title"),
            "record_id": message.get("record_id"),
            "analyzed_at": stamp,
        }
    prune(state, now)
    state["last_run"] = stamp
    save(state)
    return {"recorded": len(messages), "last_run": stamp}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("filter", help="print messages that have not been analyzed")
    sub.add_parser("record", help="record analyzed messages with the current time")
    args = parser.parse_args()

    raw = sys.stdin.read()
    if args.command == "filter":
        print(json.dumps(filter_messages(raw), indent=2))
    else:
        print(json.dumps(record(raw), indent=2))


if __name__ == "__main__":
    main()
