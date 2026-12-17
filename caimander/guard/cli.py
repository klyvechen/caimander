"""caimander guard ...  Starts fast: nothing here imports the board or the usage reader (except `allow`, which writes)."""
import json
import math
import os
import sys
import time
from datetime import datetime

from .. import i18n
from ..files import write_atomic
from ..i18n import t
from . import agy, chef, claude, codex, core, install, judge, limits

TOOLS = {"claude": claude, "codex": codex, "agy": agy}  # the next tool is one more entry (and its own module)


READ_LIMIT = 32 << 20  # a hook's input is read up to this much; bigger is read as far as this


def hook(tool, raw, now, limits_path=limits.LIMITS, override_path=limits.OVERRIDE, logs=chef.LOGS, env=None):
    """The answer to one hook call. Anything unexpected is a plain allow: the guard never breaks the tool,
    except that input it cannot read, from a session it knows is limited, is refused."""
    quiet = tool.respond("allow", "", "")  # each tool says "nothing to say" in its own way
    doc = limits.read(limits_path)
    # a session started as the chef (CAIMANDER_ROLE=chef, inherited from the tool): read-only, with or without a limits file
    role = (os.environ if env is None else env).get(chef.ROLE_ENV)
    unknown = role is not None and role not in chef.ROLES   # set to something else (Chef, "chef ", dev, ""): never taken as unset
    role = role if role in chef.ROLES else None
    if role and (len(raw) > chef.BIG or chef.duplicate_keys(raw)):
        return tool.respond("deny", "", t("guard.chef_denied"))   # which of two values a key has is not for the guard to guess
    try:
        event = tool.parse(raw)
    except ValueError:  # not readable: refused only when it is from a session we know is limited, which we cannot check
        if role or unknown:
            return tool.respond("deny", "", t("guard.role_unknown" if unknown else "guard.chef_denied"))
        session = tool.session_of(raw)
        if session and session in ((doc or {}).get("sessions") or {}):
            return tool.respond("deny", "", t("guard.unreadable"))
        if not getattr(tool, "BY_CWD", False):
            return quiet
        event = tool.parse_partial(raw)  # a tool known by its directory: if that can still be read, judge by it
        if not event["cwd"] and not event.get("cwds"):
            return quiet
    if event is None:
        return quiet
    event.update(by_cwd=getattr(tool, "BY_CWD", False), source=tool.NAME)
    if unknown and event["kind"] == "tool":
        return tool.respond("deny", "tool", t("guard.role_unknown"))  # the value itself is not repeated
    if event["kind"] == "tool" and core.touches_limits(event["tool"], event["input"]):
        return tool.respond("deny", "tool", t("guard.protected"))  # even when the data is old or missing
    if role:
        event["agent"] = role  # the budget of that name counts too, for a session no scan or log has named
    if role and event["kind"] == "tool" and not chef.check(event["tool"], event["input"], (doc or {}).get("chef_pms")):
        if doc and doc.get("lang") in i18n.LANGS:
            i18n.set_lang(doc["lang"])
        return tool.respond("deny", "tool", t("guard.chef_denied"))  # whatever the file, the scan or the session's name say
    if not doc:
        return quiet
    if doc.get("lang") in i18n.LANGS:
        i18n.set_lang(doc["lang"])
    named = set(doc.get("read_only") or ()) | set(doc.get("agent_budgets") or ())
    if (named and event.get("transcript") and not event["by_cwd"] and doc.get("enabled") is not False and not event.get("agent")
            and event.get("session") not in (doc.get("sessions") or {})):
        # a session the scan has not met yet: its log says who it is (only a name the user limits is taken from it)
        found = chef.name_in_log(event["transcript"], event.get("session"), logs)
        event["agent"] = found if found in named else None
    if event["kind"] == "tool" and not event["by_cwd"] and doc.get("enabled") is not False:
        agent = event.get("agent") or (doc.get("sessions") or {}).get(event.get("session"))
        if agent in (doc.get("read_only") or ()) and not chef.check(event["tool"], event["input"], doc.get("chef_pms")):
            return tool.respond("deny", "tool", t("guard.chef_denied"))  # the call itself is never repeated back
    overrides = limits.read(override_path)
    # a tool that can work in several folders at once (agy, no working directory): the strictest of them counts
    verdicts = [judge(dict(event, cwd=cwd), doc, overrides, now) for cwd in event.get("cwds") or [event["cwd"]]]
    verdict = max(verdicts, key=lambda v: core.ORDER.index(v.decision))
    todo = core.action(verdict.decision, event["kind"])
    if todo == "allow":
        return quiet
    key = ("guard.say_wrapup" if todo == "wrapup" else
           "guard.say_warn" if todo == "warn" and verdict.decision == core.WARN else "guard.say_deny")
    # The name comes from a file the agent could have written to: only a plain id is repeated to the model.
    subject = verdict.subject if limits.KEY.fullmatch(verdict.subject or "") else t("guard.subject_unknown")
    return tool.respond(todo, event["kind"], t(key, subject=subject, percent=verdict.percent))


def allow(key, tokens, now, override_path=limits.OVERRIDE, limits_path=limits.LIMITS):
    """Add tokens to a card ("project/card") or a project. {ok, code, params}; prints nothing."""
    def fail(code, **params):
        return {"ok": False, "code": code, "params": params}

    if not core.at_terminal():
        return fail("guard.terminal_only")
    if not limits.KEY.fullmatch(key):
        return fail("guard.bad_key")
    if type(tokens) is not int or not 1 <= tokens <= limits.MAX_EXTRA:
        return fail("guard.bad_tokens", limit=limits.MAX_EXTRA)
    doc = limits.read(limits_path)
    if doc and key not in (doc.get("cards") or {}) and key not in (doc.get("projects") or {}):
        return fail("guard.unknown_key")
    path = os.path.expanduser(override_path)
    current = limits.read(path) if os.path.lexists(path) else {}
    if current is None or not isinstance(current.get("allow", {}), dict):
        return fail("guard.override_unreadable")  # not overwritten: it is not ours to guess at
    allowed = dict(current.get("allow", {}))
    total = min(limits.extra(current, key, now) + tokens, limits.MAX_EXTRA)
    allowed[key] = {"tokens": total, "at": int(now)}
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        write_atomic(path, json.dumps({"version": 1, "allow": allowed}, separators=(",", ":")))
    except OSError:
        return fail("guard.io_error")
    return {"ok": True, "code": "guard.allowed", "params": {"key": key, "tokens": tokens}, "total": total}


def status(now, limits_path=limits.LIMITS):
    """{tools: {name: {installed, alongside, error, effective, slow_seconds, mismatch, mismatch_commands}}, data: {updated_minutes_ago, fresh}}; prints nothing."""
    tools = {}
    for name, tool in TOOLS.items():
        try:
            settings = install.read(os.path.expanduser(tool.SETTINGS))[1]
            installed, others = tool.side_by_side(settings)
            # Written is not the same as working: run what is written, the way the tool will.
            # Only what install writes (or wrote before) is run; anything else in that place is somebody's, and is only named.
            commands = tool.commands(settings) if installed else []
            known = (install.command_for(name), tool.MARK)
            odd = [c for c in commands if c not in known]
            took = [install.selftest(c) for c in commands if c in known]
            effective = None if not installed else not odd and all(s is not None for s in took)
            slow = max(took) if effective and took and max(took) > install.SLOW_SECONDS else None
            tools[name] = {"installed": installed, "alongside": installed and others, "error": None, "effective": effective,
                           "slow_seconds": None if slow is None else math.ceil(slow),
                           "mismatch": bool(odd), "mismatch_commands": odd}
        except ValueError as error:
            tools[name] = {"installed": False, "alongside": False, "error": str(error), "effective": None,
                           "slow_seconds": None, "mismatch": False, "mismatch_commands": []}
    doc = limits.read(limits_path) or {}
    generated = doc.get("generated")
    if type(generated) is not int:
        return {"tools": tools, "data": {"minutes_ago": None, "fresh": False}}
    return {"tools": tools, "data": {"minutes_ago": max(0, int((now - generated) // 60)),
                                     "fresh": now - generated <= doc.get("max_age", core.MAX_AGE),
                                     "enabled": doc.get("enabled") is not False}}


def say(result):
    """The words for a result of install, uninstall or allow."""
    return t(result["code"], **result["params"])


def say_status(info):
    lines = []
    for name, item in info["tools"].items():
        if item["error"]:
            line = t("guard.unknown_format", error=item["error"])
        else:
            line = t("guard.on" if item["installed"] else "guard.off")
            if item["installed"]:
                line += t("guard.alongside" if item["alongside"] else "guard.alone")
                if item.get("mismatch"):
                    line = t("guard.mismatch", commands="; ".join(item["mismatch_commands"]))
                elif item["effective"] is False:
                    line = t("guard.ineffective")
                elif item.get("slow_seconds"):
                    line += t("guard.slow", n=item["slow_seconds"])
                if getattr(TOOLS[name], "NOTE", None):
                    line += t(TOOLS[name].NOTE)
        lines.append("%s: %s" % (name, line))
    data = info["data"]
    lines.append(t("guard.data_off") if data.get("enabled") is False else
                 t("guard.data_none") if data["minutes_ago"] is None else
                 t("guard.data_fresh" if data["fresh"] else "guard.data_stale", minutes=data["minutes_ago"]))
    return "\n".join(lines)


def main(argv, stdin=None, out=None, err=None, now=None,
         limits_path=limits.LIMITS, override_path=limits.OVERRIDE):
    """argv is what follows "guard"; a thin shell round the functions above. --json prints the result as JSON.
    install, uninstall and allow check for a terminal themselves (core.at_terminal), not here."""
    out, err = out or sys.stdout, err or sys.stderr
    now = time.time() if now is None else now
    i18n.set_lang(i18n.from_env())
    argv = list(argv)
    as_json = "--json" in argv
    if as_json:
        argv.remove("--json")
    command, rest = (argv[0], argv[1:]) if argv else ("", [])
    tool = TOOLS.get(rest[0]) if rest else None
    if command in TOOLS and not rest:
        try:
            answer = hook(TOOLS[command], (stdin or sys.stdin.buffer).read(READ_LIMIT), now, limits_path, override_path)
        except Exception:  # never a reason to stop the tool
            return 0
        if answer.out:
            print(answer.out, file=out)
        if answer.err:
            print(answer.err, file=err)
        return answer.code
    if command in TOOLS and rest == ["--snippet"]:
        print(TOOLS[command].install_snippet(), file=out)
        return 0
    if command == "status" and not rest:
        info = status(now, limits_path)
        print(json.dumps(info) if as_json else say_status(info), file=out)
        return 0
    result = None
    if command in ("install", "uninstall") and tool and rest[1:] in ([], ["--apply"]):
        result = install.change(tool, tool.SETTINGS, command == "uninstall", bool(rest[1:]),
                                datetime.fromtimestamp(now))
    elif command == "allow" and len(rest) == 3 and rest[1] == "--tokens" and rest[2].isdigit():
        result = allow(rest[0], int(rest[2]), now, override_path, limits_path)
    if result is None:
        print(t("guard.usage"), file=err)
        return 2
    if as_json:
        print(json.dumps(result), file=out)
    else:
        print(say(result), file=err if not result["ok"] else out)
        if result.get("diff"):
            print(result["diff"], end="", file=out)
        if result.get("backup"):
            print(t("guard.backup", name=result["backup"]), file=out)
        if result.get("changed") and not result["applied"]:
            print(t("guard.dry_run"), file=out)
    return 0 if result["ok"] else 1
