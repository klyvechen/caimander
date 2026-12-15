"""Skill use counts per card (SPEC 7.1): only the skill's name and when; no other text of a line is read or kept."""
import json
import re
from datetime import date
from typing import NamedTuple

from .common import BRANCH, ID, Event, timestamp
from ..spec import NAME, SKILL

TABLE = """CREATE TABLE IF NOT EXISTS skill_uses (id TEXT PRIMARY KEY, day TEXT, agent TEXT,
    project TEXT, feature TEXT, skill TEXT, at REAL)"""
# Only a message that begins with the tags was typed as a command; a pasted log or a summary only quotes them.
COMMAND = re.compile(r"\s*(?:<command-message>[^<]*</command-message>\s*)?<command-name>/([A-Za-z0-9_.:-]{1,64})</command-name>")
VERSION = 2  # raise it when what counts as a typed command changes
MARKERS = (b'"name":"Skill"', b"<command-name>")  # a line without one of these holds no skill use
# Commands of Claude Code itself (and aliases), typed as /name like a skill but not one. init, security-review
# and schedule are skills (they also run through the Skill tool).
# shortcut: goes stale as Claude Code adds commands; update it from https://code.claude.com/docs/en/commands
BUILTIN = frozenset("""access add-dir advisor agents allowed-tools android artifacts auto-mode-setup autocompact
    autofix-pr background bashes bg branch btw buddy bug cd changelog chrome clear color compact config context
    continue checkpoint copy cost design-login desktop app diff doctor effort exit export fast feedback focus fork
    goal heapdump help hooks ide import insights install-github-app install-slack-app ios keybindings list-agents
    login logout mcp memory mobile model new output-style passes peers permissions plan plugin plugins powerup
    pr-comments privacy-settings quit radio rate-limit-options rc recap release-notes reload-plugins reload-skills
    remote-control remote-env rename reset restart resume rewind sandbox scroll-speed settings setup-bedrock
    setup-vertex share skill-doctor skills stats status statusline stickers stop subtask tags tasks
    team-onboarding teleport terminal-setup theme todos tp tui ultrareview undo update upgrade usage
    usage-credits vim voice web-setup workflows""".split())


class Use(NamedTuple):
    id: str      # the tool call id or the message id: the same one twice counts once
    when: object
    skill: str
    agent: str = ""
    branch: str = ""
    cwd: str = ""


def parse(line):
    """[(session, Use)] for one log line: Skill tool calls, and /name typed by the user."""
    try:
        d = json.loads(line)
        session, when = d["sessionId"], timestamp(d["timestamp"])
        if not isinstance(session, str) or not NAME.fullmatch(session) or when is None:
            return []
        branch, cwd = d.get("gitBranch"), d.get("cwd")
        extra = {"branch": branch if isinstance(branch, str) and BRANCH.fullmatch(branch) else "",
                 "cwd": cwd if isinstance(cwd, str) else ""}
        found = []
        if d["type"] == "assistant":
            for block in d["message"]["content"]:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Skill":
                    skill, ident = (block.get("input") or {}).get("skill"), block.get("id")
                    if isinstance(skill, str) and SKILL.fullmatch(skill) and isinstance(ident, str) and ID.fullmatch(ident):
                        found.append((session, Use("t:" + ident, when, skill, **extra)))
        elif d["type"] == "user":
            content, ident = d["message"]["content"], d.get("uuid")
            texts = [content] if isinstance(content, str) else [
                b.get("text") for b in content if isinstance(b, dict) and b.get("type") == "text"]
            for text in texts:
                match = COMMAND.match(text) if isinstance(text, str) else None
                if match and match.group(1) not in BUILTIN and isinstance(ident, str) and ID.fullmatch(ident):
                    found.append((session, Use("u:" + ident, when, match.group(1), **extra)))
                    break
        return found
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return []


def store(db, uses, memo, feature_of, agent_project, project_paths, oldest):
    """Add what is new; a use already in the table is ignored, so reading a line twice counts once."""
    for use in uses:
        day = use.when.astimezone().date()
        if day < oldest:
            continue
        by_path = next((p for path, p in project_paths
                        if use.cwd == path or use.cwd.startswith(path + "/")), None)
        event = Event(id=use.id, source="skill", when=use.when, agent=use.agent, model="", input=0, output=0,
                      cache_write=0, cache_read=0, cwd=use.cwd, branch=use.branch)
        feature = feature_of(memo, agent_project.get(use.agent, by_path), event)
        db.execute("INSERT OR IGNORE INTO skill_uses VALUES (?,?,?,?,?,?,?)",
                   (use.id, day.isoformat(), use.agent, by_path, feature, use.skill, use.when.timestamp()))
    db.execute("DELETE FROM skill_uses WHERE day < ?", (oldest.isoformat(),))


def table(db, shown, agent_project, today, place):
    """project -> {feature or None: {skill: uses}} for the last 7 days.

    shown: "all", "none" or the skill names allowed. place(project, agent, at): the card of the commit that closes it."""
    result = {}
    if shown == "none":
        return result
    for day, agent, by_path, feature, skill, at in db.execute(
            "SELECT day, agent, project, feature, skill, at FROM skill_uses"):
        project = agent_project.get(agent, by_path)
        if not project or (today - date.fromisoformat(day)).days >= 7 or (shown != "all" and skill not in shown):
            continue
        row = result.setdefault(project, {}).setdefault(feature or place(project, agent, at), {})
        row[skill] = row.get(skill, 0) + 1
    return result
