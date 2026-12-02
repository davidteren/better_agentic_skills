#!/usr/bin/env python3
"""Print one helper's turns and billed tokens from its Claude Code transcript.

Usage:

  helper_usage.py <helper id>

It finds the helper's transcript under the Claude Code config folder
($CLAUDE_CONFIG_DIR/projects, else ~/.claude/projects): a helper started with
the Agent tool (<project>/<session>/subagents/agent-<id>.jsonl, or
subagents/workflows/<run>/agent-<id>.jsonl inside a workflow) or a helper that
ran as its own session (<project>/<id>.jsonl). It counts each model request one
time, also across files (a forked child repeats its parent's requests), and adds
the token counts of the helper and of the child agents it started.
It reads only the token counts and the meta files. It never prints message text,
and it writes nothing. handback.py record calls it.

It prints one JSON object: turns (the helper's own requests), billed_input_tokens,
billed_cache_read_tokens, billed_cache_write_tokens, billed_output_tokens (the
helper and its child agents) and child_agents (their count).

Workflow agents carry no parent id. For a helper started with the Agent tool,
the workflow agents of its session are not counted: a note goes to stderr and
child_agents is null, because the count is not complete.

Exit codes: 0 the numbers are printed (a note may go to stderr). 1 no numbers: the id is not allowed, no
transcript or more than one was found, or the transcript holds no model request.
2 wrong use, or an unexpected failure.

Python 3.9 or later, standard library only.
"""

import json
import os
import re
import sys
from pathlib import Path

SAFE_ID = re.compile(r"[A-Za-z0-9_-]+")
BILLED_KEYS = (
    ("billed_input_tokens", "input_tokens"),
    ("billed_cache_read_tokens", "cache_read_input_tokens"),
    ("billed_cache_write_tokens", "cache_creation_input_tokens"),
    ("billed_output_tokens", "output_tokens"),
)


def projects_dir():
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    if config:
        return Path(config) / "projects"
    return Path.home() / ".claude" / "projects"


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def read_requests(path):
    """Return {message.id: usage}, with the usage of the last line of each request."""
    usages = {}
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            message = entry.get("message") if isinstance(entry, dict) else None
            if not isinstance(message, dict) or not isinstance(message.get("usage"), dict):
                continue
            if message.get("model") == "<synthetic>" or not isinstance(message.get("id"), str) \
                    or not message["id"]:
                continue
            usages[message["id"]] = message["usage"]
    return usages


def totals(usages):
    result = {"turns": len(usages)}
    for field, key in BILLED_KEYS:
        result[field] = sum(_count(usage.get(key)) for usage in usages.values())
    return result


def read_usage(path):
    """Count each message.id one time, with the usage of its last line."""
    return totals(read_requests(path))


def find_transcript(helper_id, root=None):
    """Return (path, kind) with kind "subagent" or "session", or (None, reason)."""
    root = projects_dir() if root is None else Path(root)
    if not isinstance(helper_id, str) or SAFE_ID.fullmatch(helper_id) is None:
        return None, "the helper id has characters that are not allowed"
    matches = []
    for pattern, kind in (("*/*/subagents/agent-%s.jsonl", "subagent"),
                          ("*/*/subagents/workflows/*/agent-%s.jsonl", "subagent"), ("*/%s.jsonl", "session")):
        matches += [(path, kind) for path in sorted(root.glob(pattern % helper_id))]
    if len(matches) > 1:
        return None, "more than one transcript for helper id %s under %s" % (helper_id, root)
    if matches:
        return matches[0]
    return None, "no transcript for helper id %s under %s" % (helper_id, root)


def child_transcripts(path, kind, helper_id):
    """Return the transcripts of the child agents the helper started, at any depth."""
    if kind == "session":
        folder = path.with_suffix("") / "subagents"
        return sorted(list(folder.glob("agent-*.jsonl")) + list(folder.glob("workflows/*/agent-*.jsonl")))
    parents = {}
    for meta in path.parent.glob("agent-*.meta.json"):
        try:
            data = json.loads(meta.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("parentAgentId"):
            parents[meta.name[len("agent-"):-len(".meta.json")]] = data["parentAgentId"]
    children = []
    for agent_id in sorted(parents):
        seen, current = set(), parents.get(agent_id)
        while current is not None and current not in seen:
            if current == helper_id:
                children.append(path.parent / ("agent-%s.jsonl" % agent_id))
                break
            seen.add(current)
            current = parents.get(current)
    return [p for p in children if p.exists()]


def unattributed_workflow_agents(path, kind):
    """Workflow agents of a subagent helper's session: they have no parent id, so they cannot be tied to it."""
    if kind == "session":
        return []
    subagents = path.parent if path.parent.name == "subagents" else path.parent.parent.parent
    return [p for p in subagents.glob("workflows/*/agent-*.jsonl") if p != path]


def usage_for(helper_id, root=None):
    """Return (usage, note) or (None, reason). The note is None when the numbers are complete."""
    path, kind = find_transcript(helper_id, root)
    if path is None:
        return None, kind
    requests = read_requests(path)
    if not requests:
        return None, "the transcript for helper id %s holds no model request with usage" % helper_id
    children = child_transcripts(path, kind, helper_id)
    every = dict(requests)
    for child in children:
        for message_id, usage in read_requests(child).items():
            every.setdefault(message_id, usage)  # a forked child repeats its parent's requests
    usage = totals(every)
    usage["turns"] = len(requests)
    usage["child_agents"] = len(children)
    note = None
    workflow_agents = unattributed_workflow_agents(path, kind)
    if workflow_agents:
        usage["child_agents"] = None
        note = ("%d workflow agents in the session of helper id %s have no parent id and are not counted; "
                "child_agents is not recorded" % (len(workflow_agents), helper_id))
    return usage, note


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if len(argv) != 1 or argv[0].startswith("-"):
            print("error: helper_usage.py takes one helper id and no flags. "
                  "Usage: helper_usage.py <helper id>", file=sys.stderr)
            return 2
        usage, reason = usage_for(argv[0])
        if usage is None:
            print("error: %s" % reason, file=sys.stderr)
            return 1
        if reason:
            print("note: %s" % reason, file=sys.stderr)
        print(json.dumps(usage, sort_keys=True))
        return 0
    except Exception as error:  # a crash must never look like exit 1
        print("error: unexpected failure in helper_usage: %r" % (error,), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
