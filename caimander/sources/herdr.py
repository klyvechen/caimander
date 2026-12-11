"""Agent states from "herdr agent list". Only supplies state, never tasks."""
import json

from ..spec import NAME, STATES
from . import command
from .base import AgentSnapshot, Source, Unavailable
from .ssh import remote_path, ssh_args


class HerdrSource(Source):
    def __init__(self, machine, host=None, program="herdr"):
        self.machine, self.host, self.program = machine, host, program

    def collect(self):
        args = ["herdr", "agent", "list"]
        if self.host:
            args = ssh_args(self.host, "%s agent list" % remote_path(self.program))
        return self.parse(command.run(args))

    def parse(self, out):
        try:
            agents = json.loads(out.decode("utf-8"))["result"]["agents"]
            snaps = []
            for item in agents:
                name, state = item.get("name"), item.get("agent_status")
                if isinstance(name, str) and NAME.fullmatch(name):
                    snaps.append(AgentSnapshot(self.machine, name,
                                               state=state if state in STATES else None))
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise Unavailable()
        return snaps
