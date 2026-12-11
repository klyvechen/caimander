"""~/.config/caimander/config.json"""
import json
import os
from typing import Dict, NamedTuple, Tuple

from .spec import NAME

DEFAULT_PATH = "~/.config/caimander/config.json"
DEFAULT_STATUS_DIR = "~/.caimander/status"


class Config(NamedTuple):
    machine: str
    status_dirs: Tuple[str, ...]  # the default directory first, then the configured ones
    budgets: Dict[str, int]       # project -> weekly tokens


def load(path=DEFAULT_PATH) -> Config:
    """A missing file gives the defaults; a broken one raises ValueError."""
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        doc = {}
    if not isinstance(doc, dict):
        raise ValueError("config: 最外層必須是物件")
    machine = doc.get("machine", "local")
    if not isinstance(machine, str) or not NAME.fullmatch(machine):
        raise ValueError("config: machine 只能用 a-z 0-9 . _ -")
    extra = doc.get("status_dirs", [])
    if not isinstance(extra, list) or not all(isinstance(d, str) and d for d in extra):
        raise ValueError("config: status_dirs 必須是字串陣列")
    dirs = [os.path.expanduser(d) for d in [DEFAULT_STATUS_DIR] + extra]
    return Config(machine, tuple(dict.fromkeys(dirs)), _budgets(doc.get("budgets", {})))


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
