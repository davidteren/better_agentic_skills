#!/usr/bin/env python3
"""Record one session's usage stats as a JSON line in ~/.agent-stats/sessions.jsonl.

Only the /ba-session-end skill runs this. Nothing writes the file automatically.
Works for Claude Code and Grok. Reads the agent's own session log, so no API keys.

  session_stats.py --agent claude [--session-id ID] [--name NAME] [--summary TEXT]
  session_stats.py --agent grok   [--session-id ID] [--name NAME] [--summary TEXT]

Running it twice for one session appends a second line. Readers keep the LAST line
per (agent, session_id), so a re-run is an update, not a duplicate.
"""
import argparse, collections, glob, json, os, re, sys
from datetime import datetime, timezone

HOME = os.path.expanduser("~")
OUT = os.environ.get("AGENT_STATS_FILE", os.path.join(HOME, ".agent-stats", "sessions.jsonl"))

# USD per 1M tokens: input, output, cache read. Cache writes: 5m = 1.25x input, 1h = 2x input.
# Source: claude-api skill model table (cached 2026-09-25). Unknown models cost 0 and are
# listed under "unpriced_models" so you can add them here.
# ponytail: static table, update when Anthropic changes prices.
CLAUDE_PRICES = {
    "claude-fable-5-1": (10, 50, 0.25), "claude-fable-5": (10, 50, 1.0),
    "claude-mythos-5-1": (10, 50, 0.25),
    "claude-opus-5-5": (4, 20, 0.20), "claude-opus-5": (5, 25, 0.50),
    "claude-opus-4-8": (5, 25, 0.50), "claude-opus-4-7": (5, 25, 0.50), "claude-opus-4-6": (5, 25, 0.50),
    "claude-sonnet-5-5": (2, 10, 0.20), "claude-sonnet-5": (2, 10, 0.20),
    "claude-sonnet-4-6": (3, 15, 0.30), "claude-haiku-4-5": (1, 5, 0.10),
}
GROK_TICKS_PER_USD = 1e10  # Grok logs costUsdTicks; 1 tick = 1e-10 USD.


def price_for(model):
    for key in sorted(CLAUDE_PRICES, key=len, reverse=True):
        if model.startswith(key):
            return CLAUDE_PRICES[key]
    return None


def new_model_row():
    return dict(calls=0, input=0, output=0, cache_read=0, cache_write=0, cost_usd=0.0)


def claude_stats(session_id):
    session_id = session_id or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session_id:
        sys.exit("No session id: pass --session-id or run inside Claude Code.")
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")
    main = glob.glob(os.path.join(config, "projects", "*", session_id + ".jsonl"))
    if not main:
        sys.exit(f"No Claude transcript for session {session_id}.")
    files = main + glob.glob(os.path.join(main[0][:-6], "subagents", "*.jsonl"))

    models = collections.defaultdict(new_model_row)
    tools, skills, mcp, agents, commands = (collections.Counter() for _ in range(5))
    seen, unpriced, stamps = set(), set(), []
    prompts, title, ai_title, cwd, branch, version = 0, None, None, None, None, None

    for path in files:
        is_main = path == main[0]
        for line in open(path, encoding="utf-8"):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("timestamp"):
                stamps.append(o["timestamp"])
            if is_main:
                cwd = cwd or o.get("cwd")
                branch = branch or o.get("gitBranch")
                version = o.get("version") or version
                if o.get("type") == "custom-title":
                    title = o.get("customTitle") or title
                if o.get("type") == "ai-title" and not title:
                    ai_title = o.get("aiTitle")
                # Slash commands the user typed (/rename, /some-skill) start the entry text.
                text = o.get("content") if o.get("type") == "system" else o.get("message", {}).get("content")
                if isinstance(text, str) and text.lstrip().startswith("<command-"):
                    commands.update(re.findall(r"<command-name>/?([^<\s]+)</command-name>", text)[:1])
                if o.get("type") == "user" and not o.get("isMeta") and isinstance(
                        o.get("message", {}).get("content"), str):
                    prompts += 1
            if o.get("type") != "assistant":
                continue
            m = o.get("message", {})
            for block in m.get("content") or []:
                if block.get("type") != "tool_use":
                    continue
                name, inp = block.get("name", ""), block.get("input") or {}
                tools[name] += 1
                if name == "Skill" and inp.get("skill"):
                    skills[inp["skill"]] += 1
                if name == "Agent":
                    agents[inp.get("subagent_type") or "general-purpose"] += 1
                if name.startswith("mcp__"):
                    mcp[name.split("__")[1]] += 1
            # Streaming writes one line per content block with the same usage; count once.
            # A line with no id and no request id is counted on its own.
            key = m.get("id") or o.get("requestId")
            if key in seen or not m.get("usage"):
                continue
            if key:
                seen.add(key)
            u, model = m["usage"], m.get("model", "unknown")
            if model == "<synthetic>":
                continue
            cw = u.get("cache_creation") or {}
            w5, w1 = cw.get("ephemeral_5m_input_tokens", 0), cw.get("ephemeral_1h_input_tokens", 0)
            if not cw:
                w5 = u.get("cache_creation_input_tokens", 0)
            row = models[model]
            row["calls"] += 1
            row["input"] += u.get("input_tokens", 0)
            row["output"] += u.get("output_tokens", 0)
            row["cache_read"] += u.get("cache_read_input_tokens", 0)
            row["cache_write"] += w5 + w1
            p = price_for(model)
            if not p:
                unpriced.add(model)
                continue
            fast = 2 if u.get("speed") == "fast" else 1
            pin, pout, pread = p
            row["cost_usd"] += fast * (u.get("input_tokens", 0) * pin + u.get("output_tokens", 0) * pout
                                       + u.get("cache_read_input_tokens", 0) * pread
                                       + w5 * pin * 1.25 + w1 * pin * 2) / 1e6

    plugins = collections.Counter()
    for s, n in skills.items():
        if ":" in s:
            plugins[s.split(":")[0]] += n
    for server, n in mcp.items():
        if server.startswith("plugin_"):
            plugins[server.split("_")[1]] += n

    return dict(session_id=session_id, title=title or ai_title, cwd=cwd, git_branch=branch,
                agent_version=version, user_prompts=prompts, stamps=stamps, models=models,
                tools=tools, skills=skills, mcp_servers=mcp, subagents=agents, plugins=plugins,
                commands=commands,
                unpriced_models=sorted(unpriced), cost_source="computed from claude-api price table")


def grok_stats(session_id):
    root = os.path.join(HOME, ".grok", "sessions")
    if not session_id:
        try:
            active = json.load(open(os.path.join(HOME, ".grok", "active_sessions.json")))
            session_id = next(s["session_id"] for s in active if s.get("cwd") == os.getcwd())
        except (OSError, ValueError, StopIteration):
            sys.exit("No Grok session for this folder: pass --session-id.")
    dirs = glob.glob(os.path.join(root, "*", session_id))
    if not dirs:
        sys.exit(f"No Grok session folder for {session_id}.")
    d = dirs[0]
    summary = json.load(open(os.path.join(d, "summary.json")))

    models = collections.defaultdict(new_model_row)
    tools, skills, mcp, agents = (collections.Counter() for _ in range(4))
    stamps, prompts, incomplete, sub_tokens = [], 0, False, 0
    for line in open(os.path.join(d, "updates.jsonl"), encoding="utf-8"):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        u = o.get("params", {}).get("update", {})
        kind = u.get("sessionUpdate")
        if o.get("timestamp"):
            stamps.append(datetime.fromtimestamp(o["timestamp"], timezone.utc).isoformat())
        if kind == "turn_completed":
            prompts += 1
            usage = u.get("usage") or {}
            incomplete |= bool(usage.get("usageIsIncomplete"))
            for model, mu in (usage.get("modelUsage") or {}).items():
                row = models[model]
                row["calls"] += mu.get("modelCalls", 0)
                row["input"] += mu.get("inputTokens", 0) - mu.get("cachedReadTokens", 0)
                row["output"] += mu.get("outputTokens", 0)
                row["cache_read"] += mu.get("cachedReadTokens", 0)
                row["cache_write"] += mu.get("cacheCreationTokens", 0)
                row["cost_usd"] += mu.get("costUsdTicks", 0) / GROK_TICKS_PER_USD
        elif kind == "tool_call":
            tools[u.get("title", "unknown")] += 1
            target = str((u.get("rawInput") or {}).get("target_file", ""))
            if target.endswith("/SKILL.md"):
                skills[os.path.basename(os.path.dirname(target))] += 1
        elif kind == "subagent_finished":
            agents["subagent"] += 1
            sub_tokens += u.get("tokens_used", 0)
    for line in open(os.path.join(d, "events.jsonl"), encoding="utf-8"):
        if '"mcp_tool_call_started"' in line:
            mcp[json.loads(line).get("server_name", "unknown")] += 1

    return dict(session_id=session_id, title=summary.get("generated_title"),
                cwd=summary.get("info", {}).get("cwd"), git_branch=summary.get("head_branch"),
                agent_version=None, user_prompts=prompts, stamps=stamps, models=models,
                tools=tools, skills=skills, mcp_servers=mcp, subagents=agents,
                plugins=collections.Counter(), commands=collections.Counter(), unpriced_models=[],
                subagent_tokens=sub_tokens, usage_incomplete=incomplete,
                cost_source="grok costUsdTicks (missing on some turns)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True, choices=["claude", "grok"])
    ap.add_argument("--session-id")
    ap.add_argument("--name", help="session name, e.g. 20261007-Topic_Name")
    ap.add_argument("--summary", help="one-line summary of the session")
    a = ap.parse_args()

    s = claude_stats(a.session_id) if a.agent == "claude" else grok_stats(a.session_id)
    stamps = sorted(s.pop("stamps"))
    models = {k: dict(v, cost_usd=round(v["cost_usd"], 4)) for k, v in s["models"].items()}
    total = lambda f: sum(m[f] for m in models.values())
    record = {
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "written_by": "/ba-session-end skill (ba-utils plugin, session_stats.py), run by hand at session end; not automatic. Cost is an estimate from a price table, not a bill. Safe to delete.",
        "agent": a.agent,
        **{k: s[k] for k in ("session_id", "cwd", "git_branch", "agent_version", "user_prompts")},
        "name": a.name or s["title"],
        "summary": a.summary,
        "started_at": stamps[0] if stamps else None,
        "ended_at": stamps[-1] if stamps else None,
        "cost_usd": round(total("cost_usd"), 4),
        "tokens": {f: total(f) for f in ("input", "output", "cache_read", "cache_write")},
        "models": models,
        **{k: dict(s[k].most_common()) for k in ("tools", "skills", "commands", "plugins", "mcp_servers", "subagents")},
        **{k: s[k] for k in ("unpriced_models", "cost_source", "subagent_tokens", "usage_incomplete") if k in s},
    }
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    with open(OUT, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    print(json.dumps({"written_to": OUT, "cost_usd": record["cost_usd"], "tokens": record["tokens"],
                      "models": list(models), "skills": record["skills"]}, indent=2))


if __name__ == "__main__":
    main()
