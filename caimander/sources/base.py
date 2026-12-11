from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, NamedTuple, Optional, Tuple


class AgentSnapshot(NamedTuple):
    machine: str
    agent: str
    project: Optional[str] = None
    state: Optional[str] = None
    tasks: Tuple[dict, ...] = ()  # {"id", "title", "desc", "status"}; only spec.py makes these
    updated: Optional[datetime] = None
    error: Optional[str] = None   # "bad" | "unsupported" | "missing" (running, no file)
    stale: bool = False
    legacy: bool = False
    directory: str = ""           # local status dir it came from; screenshots live beside it


class Unavailable(Exception):
    """The source as a whole could not be read (command failed, timed out, bad output)."""


class Source(ABC):
    @abstractmethod
    def collect(self) -> List[AgentSnapshot]:
        """Bad input goes in AgentSnapshot.error; only Unavailable may be raised."""
