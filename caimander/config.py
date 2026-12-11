"""~/.config/caimander/config.json"""
import json
import os
import re
from typing import Dict, NamedTuple, Optional, Tuple

from .images import DEFAULT_MAX_KB
from .spec import NAME

DEFAULT_PATH = "~/.config/caimander/config.json"
DEFAULT_STATUS_DIR = "~/.caimander/status"
# No leading "-", so a host can never be taken as an ssh option.
HOST = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*")


class Remote(NamedTuple):
    machine: str
    host: str
    status_dirs: Tuple[str, ...]  # "~" is the home directory over there
    herdr: bool
    usage: bool = False  # needs caimander installed over there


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


def load(path=DEFAULT_PATH) -> Config:
    """A missing file gives the defaults; a broken one raises ValueError."""
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        doc = {}
    if not isinstance(doc, dict):
        raise ValueError("config: 最外層必須是物件")
    machine = _machine(doc.get("machine", "local"))
    dirs = [os.path.expanduser(d) for d in [DEFAULT_STATUS_DIR] + _dirs(doc.get("status_dirs", []))]
    herdr = doc.get("herdr")
    if herdr is not None and type(herdr) is not bool:
        raise ValueError("config: herdr 必須是 true 或 false")
    images, max_kb = _images(doc.get("images", {}))
    remotes = _remotes(doc.get("remotes", []))
    if len({machine, *(r.machine for r in remotes)}) != len(remotes) + 1:
        raise ValueError("config: machine 名稱不能重複")
    return Config(machine, tuple(dict.fromkeys(dirs)), _budgets(doc.get("budgets", {})), herdr, remotes,
                  _paths(doc.get("projects", {})), _agents(doc.get("agents", {})), images, max_kb)


def _images(value):
    if not isinstance(value, dict):
        raise ValueError('config: images 要寫成 {"enabled": true, "max_kb": 500}')
    enabled, max_kb = value.get("enabled", False), value.get("max_kb", DEFAULT_MAX_KB)
    if type(enabled) is not bool:
        raise ValueError("config: images.enabled 必須是 true 或 false")
    if type(max_kb) is not int or not 1 <= max_kb <= 10240:
        raise ValueError("config: images.max_kb 必須是 1 到 10240 的整數")
    return enabled, max_kb


def _named(value, field):
    if not isinstance(value, dict) or not all(
            NAME.fullmatch(k) and isinstance(v, dict) for k, v in value.items()):
        raise ValueError("config: %s 必須是 名稱 -> 物件" % field)
    return value.items()


def _paths(value):
    paths = []
    for project, item in _named(value, "projects"):
        for path in _dirs(item.get("paths", [])):
            paths.append((os.path.expanduser(path).rstrip("/"), project))
    return tuple(sorted(paths, key=lambda p: -len(p[0])))


def _agents(value):
    agents = {}
    for agent, item in _named(value, "agents"):
        project = item.get("project")
        if not isinstance(project, str) or not NAME.fullmatch(project):
            raise ValueError("config: agents.%s.project 不合法" % agent)
        agents[agent] = project
    return agents


def _machine(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError("config: machine 只能用 a-z 0-9 . _ -")
    return value


def _dirs(value):
    if not isinstance(value, list) or not all(isinstance(d, str) and d for d in value):
        raise ValueError("config: status_dirs 必須是字串陣列")
    return value


def _remotes(value):
    if not isinstance(value, list) or not all(isinstance(r, dict) for r in value):
        raise ValueError("config: remotes 必須是物件陣列")
    remotes = []
    for r in value:
        host, herdr, usage = r.get("host"), r.get("herdr", False), r.get("usage", False)
        if not isinstance(host, str) or not HOST.fullmatch(host):
            raise ValueError("config: remotes 的 host 不合法")
        if type(herdr) is not bool or type(usage) is not bool:
            raise ValueError("config: remotes 的 herdr 和 usage 必須是 true 或 false")
        dirs = _dirs(r.get("status_dirs", [DEFAULT_STATUS_DIR]))
        remotes.append(Remote(_machine(r.get("machine")), host, tuple(dirs), herdr, usage))
    return tuple(remotes)


def _budgets(value):
    if not isinstance(value, dict):
        raise ValueError("config: budgets 必須是物件")
    budgets = {}
    for project, budget in value.items():
        if not NAME.fullmatch(project):
            raise ValueError("config: budgets 的專案名稱只能用 a-z 0-9 . _ -")
        tokens = budget.get("weekly_tokens") if isinstance(budget, dict) else None
        if type(tokens) is not int or tokens <= 0:
            raise ValueError("config: budgets.%s.weekly_tokens 必須是正整數" % project)
        budgets[project] = tokens
    return budgets
