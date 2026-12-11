"""All configured sources, merged by (machine, agent)."""
import shutil
from datetime import datetime, timezone
from typing import List, NamedTuple, Tuple

from .sources.base import AgentSnapshot, Unavailable
from .sources.files import FilesSource
from .sources.herdr import HerdrSource
from .sources.ssh import SshSource


class Collected(NamedTuple):
    agents: List[AgentSnapshot]
    problems: Tuple[str, ...]  # sources that could not be read, as shown to the user
    machines: int              # machines that were read
    at: datetime


def collect(config):
    local_herdr = config.herdr if config.herdr is not None else bool(shutil.which("herdr"))
    plan = [(config.machine, FilesSource(config.status_dirs, config.machine),
             HerdrSource(config.machine) if local_herdr else None)]
    for r in config.remotes:
        plan.append((r.machine, SshSource(r.host, r.status_dirs, r.machine),
                     HerdrSource(r.machine, r.host) if r.herdr else None))
    agents, problems, machines = [], [], 0
    # shortcut: machines are read one after another (up to 10 s each); go parallel with many remotes.
    for machine, files, herdr in plan:
        try:
            found = files.collect()
        except Unavailable:
            problems.append("讀不到 %s" % machine)
            continue
        if isinstance(files, FilesSource) and files.failed_dirs:
            problems.append("%s 有 %d 個狀態目錄無法讀取" % (machine, files.failed_dirs))
            machines += int(files.read_dirs > 0)
        else:
            machines += 1
        if herdr:
            try:
                found = merge(found, herdr.collect())
            except Unavailable:
                problems.append("%s 的 agent 狀態無法取得" % machine)
        agents += found
    return Collected(agents, tuple(problems), machines, datetime.now(timezone.utc))


def merge(files, states):
    """The outside state wins; tasks only ever come from the file."""
    states = {s.agent: s for s in states}
    merged = []
    for snap in files:
        outside = states.pop(snap.agent, None)
        if outside and outside.state:
            snap = snap._replace(state=outside.state)
        merged.append(snap)
    return merged + [s._replace(error="missing") for s in states.values()]
