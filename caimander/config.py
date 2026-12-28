"""~/.config/caimander/config.json"""
import json
import os
import re
from urllib.parse import quote, urlsplit
from typing import Dict, NamedTuple, Optional, Tuple, Union

from .i18n import LANGS, t
from .images import DEFAULT_MAX_KB
from .files import write_atomic
from .guard.core import MAX_AGE, Thresholds, valid
from .spec import MAX_BUDGET, NAME, SKILL, clean_text

DEFAULT_PATH = "~/.config/caimander/config.json"
DEFAULT_STATUS_DIR = "~/.caimander/status"
# No leading "-", so a host can never be taken as an ssh option.
# A program path that goes into the command ssh runs over there: nothing but these characters, no "..".
BIN = re.compile(r"(/|~/)[A-Za-z0-9._/-]{1,200}")
HOST = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*")


LINK_KEYS = ("github", "qa", "staging", "live")  # shown first, in this order
MAX_OWN_LINKS = 4
MAX_URL = 300
MAX_DESCRIPTION = 500
DEFAULT_REQUIRED = ("*-pm", "ceo")
PATTERN = re.compile(r"[a-z0-9._*?-]{1,64}")  # a name, with * and ? as wildcards
PLACEHOLDERS = ("{project}", "{owner}", "{task}")


class Info(NamedTuple):
    """What the project page says about a project. Only ever from this config."""
    description: str = ""
    links: Tuple[Tuple[str, str, str], ...] = ()  # (key, domain, url)


class Remote(NamedTuple):
    machine: str
    host: str
    status_dirs: Tuple[str, ...]  # "~" is the home directory over there
    herdr: bool
    usage: bool = False  # needs caimander installed over there
    herdr_bin: str = "herdr"          # or an absolute path (or ~/...) over there
    caimander_bin: str = "caimander"


class Guard(NamedTuple):
    """The usage guard (SPEC 11). Off unless the user turns it on."""
    enabled: bool = False
    thresholds: Thresholds = Thresholds()
    max_age: int = MAX_AGE            # seconds; the guard lets everything through when its data is older
    exempt: Tuple[str, ...] = ()      # agents that are never stopped; "tool:codex" for a tool whose sessions have no agent
    agent_budgets: Tuple[Tuple[str, int], ...] = ()  # (agent, weekly tokens): an agent limited with no status file (the chef)
    read_only_agents: Tuple[str, ...] = ()           # agents whose tools are cut down to a read-only list (guard/chef.py)
    pm_agents: Tuple[str, ...] = ()   # besides "<project>-pm", the agents a read-only agent may send a message to


class Route(NamedTuple):
    prefix: str                       # a card id starts with this
    ai: Optional[str] = None          # suggested tool or model
    budget: Optional[int] = None      # default tokens for the card


MAX_POOLS = 8


class ChefWatch(NamedTuple):
    """The optional check that wakes the chef when a rule fires (SPEC 14). Off unless the user turns it on."""
    enabled: bool = False
    agent: str = "chef"               # the local agent to wake
    every: int = 600                  # seconds between two checks of the serve loop
    max_per_hour: int = 2
    max_per_day: int = 6
    waiting_min: int = 3              # this many cards waiting for the user is a pile
    waiting_hours: int = 24           # a card waiting this long, as seen by this check
    unassigned_percent: int = 30      # share of this week's tokens that is on no card
    blocked_minutes: int = 30         # an agent blocked this long
    stalled_hours: int = 6            # a status file with a card doing that has not been written for this long
    quiet: Optional[Tuple[int, int]] = None  # (from, to) minute of the day: only urgent events wake the chef then


class Notify(NamedTuple):
    """The optional notice that an agent is blocked on a prompt (SPEC 14.5). Only tells; never answers the prompt."""
    enabled: bool = False
    blocked_minutes: int = 5          # an agent blocked this long, seen by this check
    ntfy_topic_file: Optional[str] = None  # the user's own file holding the ntfy topic address (https); the address is never in the config


class Pool(NamedTuple):
    """A real weekly allowance at one provider or account: the user's own estimate, in counted tokens (SPEC 12)."""
    name: str
    weekly_tokens: int
    models: Tuple[str, ...]           # a model name starts with one of these; a model belongs to the first pool it fits
    window_hours: Optional[int] = None   # a rolling window that starts at the first use after the last one ended (SPEC 12)
    window_tokens: Optional[int] = None  # the user's estimate of one window


BOARD_VIEWS = ("projects", "list", "one")


class Config(NamedTuple):
    machine: str
    status_dirs: Tuple[str, ...]  # the default directory first, then the configured ones
    budgets: Dict[str, int]       # project -> weekly tokens
    herdr: Optional[bool] = None  # None: use it if installed
    remotes: Tuple[Remote, ...] = ()
    project_paths: Tuple[Tuple[str, str], ...] = ()  # (directory, project), longest first
    agent_projects: Dict[str, str] = {}              # agent name -> project
    images: bool = False                             # show task screenshots
    image_max_kb: int = DEFAULT_MAX_KB
    project_info: Dict[str, Info] = {}
    lang: str = "en"
    local_no_token: bool = False                    # serve this machine without the token link
    owners: Dict[str, str] = {}                      # project -> the agent to talk to
    status_required: Tuple[str, ...] = DEFAULT_REQUIRED  # agents that must have a status file
    reply_url: str = ""                              # address template of an outside messenger
    skills: Union[str, Tuple[str, ...]] = "all"       # skills shown per card: "all", "none" or these names
    tailnet_logins: Tuple[str, ...] = ()             # Tailscale accounts let in by Serve without a token
    guard: Guard = Guard()
    routing: Tuple[Route, ...] = ()                  # first match wins
    pools: Tuple[Pool, ...] = ()                     # independent: tokens of different providers are not comparable
    chef_watch: ChefWatch = ChefWatch()
    notify: Notify = Notify()
    board_view: str = "projects"


def load(path=DEFAULT_PATH) -> Config:
    """A missing file gives the defaults; a broken one raises ValueError."""
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        doc = {}
    return parse(doc)


def read_doc(path=DEFAULT_PATH) -> dict:
    """The file as a plain dict ({} when missing), for a program that edits and saves it; see save()."""
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        return {}
    if not isinstance(doc, dict):
        raise ValueError(t("config.top"))
    return doc


def save(doc, path=DEFAULT_PATH) -> Config:
    """Check doc with the same rules as load(), then write it atomically (mode 0600). Raises ValueError, writing nothing."""
    settings = parse(doc)
    path = os.path.expanduser(path)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    write_atomic(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    return settings


def parse(doc) -> Config:
    """A config dict checked and turned into a Config: the one place the rules live."""
    if not isinstance(doc, dict):
        raise ValueError(t("config.top"))
    machine = _machine(doc.get("machine", "local"))
    dirs = [os.path.expanduser(d) for d in [DEFAULT_STATUS_DIR] + _dirs(doc.get("status_dirs", []))]
    herdr = doc.get("herdr")
    if herdr is not None and type(herdr) is not bool:
        raise ValueError(t("config.bool", field="herdr"))
    local_no_token = doc.get("local_no_token", False)
    if type(local_no_token) is not bool:
        raise ValueError(t("config.bool", field="local_no_token"))
    images, max_kb = _images(doc.get("images", {}))
    board_view = doc.get("board_view", "projects")
    if board_view not in BOARD_VIEWS:
        raise ValueError(t("config.board_view"))
    lang = doc.get("lang", "en")
    if lang not in LANGS:
        raise ValueError(t("config.lang"))
    remotes = _remotes(doc.get("remotes", []))
    if len({machine, *(r.machine for r in remotes)}) != len(remotes) + 1:
        raise ValueError(t("config.machines"))
    # by name: positional arguments here were silently swapped once when two branches each added a field
    return Config(board_view=board_view, machine=machine, status_dirs=tuple(dict.fromkeys(dirs)), budgets=_budgets(doc.get("budgets", {})),
                  herdr=herdr, remotes=remotes, project_paths=_paths(doc.get("projects", {})),
                  agent_projects=_agents(doc.get("agents", {})), images=images, image_max_kb=max_kb,
                  project_info=_info(doc.get("projects", {})), lang=lang, local_no_token=local_no_token,
                  owners=_owners(doc.get("projects", {})), reply_url=_template(doc.get("reply_url", "")),
                  status_required=_required(doc.get("status_required", DEFAULT_REQUIRED)),
                  skills=_skills(doc.get("skills", "all")),
                  tailnet_logins=_logins(doc.get("tailnet_logins", [])),
                  guard=_guard(doc.get("guard", {})), routing=_routing(doc.get("routing", [])),
                  pools=_pools(doc.get("pools", {})), chef_watch=_chef_watch(doc.get("chef_watch", {})), notify=_notify(doc.get("notify", {})))


def _images(value):
    if not isinstance(value, dict):
        raise ValueError(t("config.images"))
    enabled, max_kb = value.get("enabled", False), value.get("max_kb", DEFAULT_MAX_KB)
    if type(enabled) is not bool:
        raise ValueError(t("config.bool", field="images.enabled"))
    if type(max_kb) is not int or not 1 <= max_kb <= 10240:
        raise ValueError(t("config.max_kb"))
    return enabled, max_kb


def _named(value, field):
    if not isinstance(value, dict) or not all(
            NAME.fullmatch(k) and isinstance(v, dict) for k, v in value.items()):
        raise ValueError(t("config.named", field=field))
    return value.items()


def _paths(value):
    paths = []
    for project, item in _named(value, "projects"):
        for path in _dirs(item.get("paths", [])):
            paths.append((os.path.expanduser(path).rstrip("/"), project))
    return tuple(sorted(paths, key=lambda p: -len(p[0])))


def _info(value):
    found = {}
    for project, item in _named(value, "projects"):
        description = clean_text(item.get("description", ""), MAX_DESCRIPTION,
                                 "config: projects.%s.description" % project)
        links = _links(item.get("links", {}), "config: projects.%s.links" % project)
        if description or links:
            found[project] = Info(description, links)
    return found


def _required(value):
    if not isinstance(value, (list, tuple)) or not all(isinstance(p, str) and PATTERN.fullmatch(p) for p in value):
        raise ValueError(t("config.status_required"))
    return tuple(value)


def _skills(value):
    if value in ("all", "none"):
        return value
    if not isinstance(value, list) or len(value) > 200 or not all(
            isinstance(v, str) and SKILL.fullmatch(v) for v in value):
        raise ValueError(t("config.skills"))
    return tuple(value)


def _guard(value):
    known = {"enabled", "warn", "block_prompt", "block_tool", "max_age", "exempt", "agent_budgets", "read_only_agents", "pm_agents"}
    if not isinstance(value, dict) or not set(value) <= known:
        raise ValueError(t("config.guard"))
    base = Thresholds()
    levels = Thresholds(*(value.get(name, getattr(base, name)) for name in Thresholds._fields))
    max_age, exempt = value.get("max_age", MAX_AGE), value.get("exempt", [])
    if (type(value.get("enabled", False)) is not bool or not valid(levels)
            or type(max_age) is not int or not 1 <= max_age <= 86400
            or not isinstance(exempt, list) or len(exempt) > 50
            or not all(isinstance(a, str) and NAME.fullmatch(a[5:] if a.startswith("tool:") else a) for a in exempt)):
        raise ValueError(t("config.guard"))
    budgets, read_only, pms = value.get("agent_budgets", {}), value.get("read_only_agents", []), value.get("pm_agents", [])
    if (not isinstance(pms, list) or len(pms) > 50 or not all(isinstance(a, str) and NAME.fullmatch(a) for a in pms)
            or not isinstance(budgets, dict) or len(budgets) > 20 or not isinstance(read_only, list) or len(read_only) > 20
            or not all(isinstance(a, str) and NAME.fullmatch(a) for a in list(budgets) + read_only)
            or not all(type(b) is int and 1 <= b <= MAX_BUDGET for b in budgets.values())
            or set(budgets) & set(exempt) or set(read_only) & set(exempt)):  # an agent that is limited is never also exempt
        raise ValueError(t("config.guard"))
    return Guard(value.get("enabled", False), levels, max_age, tuple(exempt), tuple(sorted(budgets.items())),
                 tuple(dict.fromkeys(read_only)), tuple(dict.fromkeys(pms)))


def _routing(value):
    routes = []
    for item in value if isinstance(value, list) and len(value) <= 100 else [None]:
        ai, budget = (item.get("ai"), item.get("budget")) if isinstance(item, dict) else (None, None)
        if not (isinstance(item, dict) and set(item) <= {"prefix", "ai", "budget"}
                and isinstance(item.get("prefix"), str) and re.fullmatch(r"[a-z0-9._-]{1,64}", item["prefix"])
                and (ai is None or isinstance(ai, str) and re.fullmatch(r"[A-Za-z0-9._:/-]{1,64}", ai))
                and (budget is None or type(budget) is int and 1 <= budget <= MAX_BUDGET)
                and (ai or budget)):
            raise ValueError(t("config.routing"))
        routes.append(Route(item["prefix"], ai, budget))
    return tuple(routes)


def _pools(value):
    pools = []
    for name, item in value.items() if isinstance(value, dict) and len(value) <= MAX_POOLS else [(None, None)]:
        weekly, models = (item.get("weekly_tokens"), item.get("models")) if isinstance(item, dict) else (None, None)
        hours, window = (item.get("window_hours"), item.get("window_tokens")) if isinstance(item, dict) else (None, None)
        if not (isinstance(name, str) and NAME.fullmatch(name) and isinstance(item, dict)
                and set(item) <= {"weekly_tokens", "models", "window_hours", "window_tokens"}
                and type(weekly) is int and 1 <= weekly <= MAX_BUDGET
                and isinstance(models, list) and 1 <= len(models) <= 10
                and all(isinstance(m, str) and re.fullmatch(r"[A-Za-z0-9._:/-]{1,64}", m) for m in models)
                and (hours is None or (type(hours) is int and 1 <= hours <= 168))
                and (window is None or (hours is not None and type(window) is int and 1 <= window <= MAX_BUDGET))):
            raise ValueError(t("config.pools"))
        pools.append(Pool(name, weekly, tuple(models), hours, window))
    return tuple(pools)


_WATCH = {"enabled": (bool,), "agent": (str,), "every": (300, 86400), "max_per_hour": (1, 12), "max_per_day": (1, 48),
          "waiting_min": (1, 100), "waiting_hours": (1, 720), "unassigned_percent": (5, 100), "blocked_minutes": (5, 1440), "stalled_hours": (1, 720),
          "quiet_hours": (list,)}


def _chef_watch(value):
    if not isinstance(value, dict) or not set(value) <= set(_WATCH):
        raise ValueError(t("config.chef_watch"))
    out = {}
    for key, limit in _WATCH.items():
        if key not in value:
            continue
        item = value[key]
        if limit == (bool,):
            ok = type(item) is bool
        elif limit == (str,):
            ok = isinstance(item, str) and NAME.fullmatch(item)
        elif limit == (list,):  # ["23:00", "07:00"]
            ok = (isinstance(item, list) and len(item) == 2
                  and all(isinstance(x, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", x) for x in item))
            item = tuple(int(x[:2]) * 60 + int(x[3:]) for x in item) if ok else None
            key = "quiet"
        else:
            ok = type(item) is int and limit[0] <= item <= limit[1]
        if not ok:
            raise ValueError(t("config.chef_watch"))
        out[key] = item
    if out.get("quiet") and out["quiet"][0] == out["quiet"][1]:
        raise ValueError(t("config.chef_watch"))
    return ChefWatch(**out)


def _notify(value):
    if not isinstance(value, dict) or not set(value) <= {"enabled", "blocked_minutes", "ntfy_topic_file"}:
        raise ValueError(t("config.notify"))
    out = {}
    if "enabled" in value:
        if type(value["enabled"]) is not bool:
            raise ValueError(t("config.notify"))
        out["enabled"] = value["enabled"]
    if "blocked_minutes" in value:
        if type(value["blocked_minutes"]) is not int or not 1 <= value["blocked_minutes"] <= 1440:
            raise ValueError(t("config.notify"))
        out["blocked_minutes"] = value["blocked_minutes"]
    path = value.get("ntfy_topic_file")
    if path is not None:
        if not (isinstance(path, str) and 1 <= len(path) <= 1024 and "\0" not in path and (path[0] == "/" or path.startswith("~/"))):
            raise ValueError(t("config.notify"))  # an absolute path or one under ~; the message never repeats it
        out["ntfy_topic_file"] = path
    return Notify(**out)


def _logins(value):
    ok = (isinstance(value, list) and len(value) <= 8
          and all(isinstance(v, str) and re.fullmatch(r"[\x21-\x7e]{1,254}", v) for v in value))
    if not ok:
        raise ValueError(t("config.tailnet_logins"))  # never repeats the value: it is usually an email
    return tuple(value)


def _owners(value):
    owners = {}
    for project, item in _named(value, "projects"):
        if "owner" in item:
            owner = item["owner"]
            if not isinstance(owner, str) or not NAME.fullmatch(owner):
                raise ValueError(t("config.owner", project=project))
            owners[project] = owner
    return owners


def _fill(template, values):
    """The template with each ?key={name} filled in; a parameter with no value is left out whole."""
    # the fragment first: a "?" after "#" is not a query, so placeholders there stay unfilled and are refused
    head, hashmark, fragment = template.partition("#")
    base, mark, query = head.partition("?")
    parts = []
    for part in query.split("&"):
        key, equals, value = part.partition("=")
        if equals and value in PLACEHOLDERS:
            value = values.get(value[1:-1])
            if not value or not NAME.fullmatch(value):
                continue
            part = key + "=" + quote(value, safe="")
        parts.append(part)
    query = "&".join(parts)
    return base + (mark if query else "") + query + hashmark + fragment


def _template(value):
    """Placeholders may only be whole query values, so nothing from a status file can reach the host or path."""
    if value == "":
        return value
    filled = _fill(value, dict.fromkeys(("project", "owner", "task"), "x")) if isinstance(value, str) else value
    if isinstance(filled, str) and ("{" in filled or "}" in filled):
        raise ValueError(t("config.reply_url"))
    _domain(filled, "config: reply_url")
    return value


def reply_link(settings, project, task=None):
    """The address for writing to a project's owner, or None when none is configured."""
    owner = settings.owners.get(project)
    if not (settings.reply_url and owner):
        return None
    return _fill(settings.reply_url, {"project": project, "owner": owner, "task": task})


def _links(value, field):
    if not isinstance(value, dict) or not all(NAME.fullmatch(k) for k in value):
        raise ValueError(t("config.link_keys", field=field))
    if len(set(value) - set(LINK_KEYS)) > MAX_OWN_LINKS:
        raise ValueError(t("config.own_links", field=field, limit=MAX_OWN_LINKS))
    order = [k for k in LINK_KEYS if k in value] + [k for k in value if k not in LINK_KEYS]
    return tuple((k, _domain(value[k], "%s.%s" % (field, k)), value[k]) for k in order)


def _domain(url, field):
    """The host of an acceptable https URL. The message never repeats the URL."""
    error = ValueError(t("config.url", field=field, limit=MAX_URL))
    # Visible ASCII only: no spaces, controls or look-alike letters. Browsers read "\" as "/".
    if (not isinstance(url, str) or len(url) > MAX_URL or not url.startswith("https://")
            or not all("!" <= c <= "~" and c not in "\"'<>`\\" for c in url)):
        raise error
    try:
        parts = urlsplit(url)
        parts.port  # raises for a port that is not a number
    except ValueError:
        raise error
    port = parts.netloc.rpartition("]")[2].partition(":")[2]  # after an IPv6 address, if any
    if not (port.isascii() and (port == "" or port.isdigit())):  # urlsplit takes "+80" and "8_0"; browsers do not
        raise error
    if "@" in parts.netloc or not re.fullmatch(r"[a-z0-9._-]+|[0-9a-f:.]+", parts.hostname or ""):
        raise error
    return parts.hostname


def _agents(value):
    agents = {}
    for agent, item in _named(value, "agents"):
        project = item.get("project")
        if not isinstance(project, str) or not NAME.fullmatch(project):
            raise ValueError(t("config.agent_project", agent=agent))
        agents[agent] = project
    return agents


def _machine(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError(t("config.machine"))
    return value


def _dirs(value):
    if not isinstance(value, list) or not all(isinstance(d, str) and d for d in value):
        raise ValueError(t("config.status_dirs"))
    return value


def _remotes(value):
    if not isinstance(value, list) or not all(isinstance(r, dict) for r in value):
        raise ValueError(t("config.remotes"))
    remotes = []
    for r in value:
        host, herdr, usage = r.get("host"), r.get("herdr", False), r.get("usage", False)
        if not isinstance(host, str) or not HOST.fullmatch(host):
            raise ValueError(t("config.host"))
        if type(herdr) is not bool or type(usage) is not bool:
            raise ValueError(t("config.remote_bool"))
        dirs = _dirs(r.get("status_dirs", [DEFAULT_STATUS_DIR]))
        remotes.append(Remote(machine=_machine(r.get("machine")), host=host, status_dirs=tuple(dirs),
                              herdr=herdr, usage=usage, herdr_bin=_bin(r, "herdr_bin", "herdr"),
                              caimander_bin=_bin(r, "caimander_bin", "caimander")))
    return tuple(remotes)


def _bin(remote, key, default):
    value = remote.get(key, default)
    if value != default and not (isinstance(value, str) and BIN.fullmatch(value) and ".." not in value):
        raise ValueError(t("config.bin", field="remotes.%s" % key))
    return value


def _budgets(value):
    if not isinstance(value, dict):
        raise ValueError(t("config.budgets"))
    budgets = {}
    for project, budget in value.items():
        if not NAME.fullmatch(project):
            raise ValueError(t("config.budget_name"))
        tokens = budget.get("weekly_tokens") if isinstance(budget, dict) else None
        if type(tokens) is not int or tokens <= 0:
            raise ValueError(t("config.weekly", project=project))
        budgets[project] = tokens
    return budgets
