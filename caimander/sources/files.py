"""Local status directories."""
import os

from .. import spec
from ..config import DEFAULT_STATUS_DIR
from ..i18n import t
from .base import AgentSnapshot, Source


class FilesSource(Source):
    def __init__(self, dirs, machine="local"):
        self.dirs = dirs
        self.machine = machine
        self.failed_dirs = 0  # of the last collect: directories that exist but cannot be read
        self.read_dirs = 0

    def collect(self):
        snaps = []
        self.failed_dirs = self.read_dirs = 0
        for directory in self.dirs:
            try:
                names = sorted(os.listdir(directory))
            except FileNotFoundError:
                if directory != os.path.expanduser(DEFAULT_STATUS_DIR):  # the default may not exist yet
                    self.failed_dirs += 1
                continue
            except OSError:
                self.failed_dirs += 1
                continue
            self.read_dirs += 1
            for name in filter(is_status_name, names):
                result = spec.load(os.path.join(directory, name))
                if result.status != "none":
                    snaps.append(snapshot(self.machine, name[:-5], result)._replace(directory=directory))
        return newest_per_agent(snaps)


def is_status_name(name):
    # Leaves out the temp files of atomic writes, and anything else.
    return name.endswith(".json") and not name.startswith(".")


def snapshot(machine, stem, result):
    """agent is None for a bad file whose name is not a legal agent name."""
    if result.status == "ok":
        d = result.data
        return AgentSnapshot(machine, d["agent"], d["project"], d["state"], tuple(d["tasks"]),
                             d["updated"], stale=d["stale"], legacy=d["legacy"])
    return AgentSnapshot(machine, stem if spec.NAME.fullmatch(stem) else None, error=result.status)


def newest_per_agent(snaps):
    """Same agent in two directories: readable beats broken, then newest wins."""
    found, invalid = {}, 0
    for snap in snaps:
        if snap.agent is None:  # numbered, so each shows; the raw name never does
            invalid += 1
            snap = snap._replace(agent=t("invalid_file_name", n=invalid))
        old = found.get(snap.agent)
        if old is None or _rank(snap) > _rank(old):
            found[snap.agent] = snap
    return [found[agent] for agent in sorted(found)]


def _rank(snap):
    return (snap.error is None, snap.updated.timestamp() if snap.updated else 0)
