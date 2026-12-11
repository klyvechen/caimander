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
    error: Optional[str] = None   # "bad" | "unsupported"
    stale: bool = False


class Source(ABC):
    @abstractmethod
    def collect(self) -> List[AgentSnapshot]:
        """Must not raise for bad input; report it in AgentSnapshot.error."""
