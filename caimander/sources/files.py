"""Local status directories."""
import os

from .. import spec
from .base import AgentSnapshot, Source


class FilesSource(Source):
    def __init__(self, dirs, machine="local"):
        self.dirs = dirs
        self.machine = machine

    def collect(self):
        found, invalid = {}, 0
        for directory in self.dirs:
            try:
                names = sorted(os.listdir(directory))
            except OSError:
                continue
            for name in names:
                if name.startswith(".") or not name.endswith(".json"):
                    continue  # temp files of atomic writes, and anything else
                snap = self._read(directory, name)
                if snap is None:
                    continue
                if snap.agent is None:  # numbered, so each shows; the raw name never does
                    invalid += 1
                    snap = snap._replace(agent="無效檔名 #%d" % invalid)
                # Same agent in two directories: readable beats broken, then newest wins.
                old = found.get(snap.agent)
                if old is None or _rank(snap) > _rank(old):
                    found[snap.agent] = snap
        return [found[agent] for agent in sorted(found)]

    def _read(self, directory, name):
        result = spec.load(os.path.join(directory, name))
        if result.status == "none":
            return None
        if result.status == "ok":
            d = result.data
            return AgentSnapshot(self.machine, d["agent"], d["project"], d["state"],
                                 tuple(d["tasks"]), d["updated"], stale=d["stale"])
        stem = name[:-5]
        return AgentSnapshot(self.machine, stem if spec.NAME.fullmatch(stem) else None,
                             error=result.status)


def _rank(snap):
    return (snap.error is None, snap.updated.timestamp() if snap.updated else 0)
