import time
from abc import ABC, abstractmethod
from typing import Dict, Any, List

class StateStore(ABC):
    """Abstract interface for session state management."""
    @abstractmethod
    def set(self, session_id: str, state: Dict[str, Any]): ...
    
    @abstractmethod
    def get(self, session_id: str) -> Dict[str, Any]: ...
    
    @abstractmethod
    def delete(self, session_id: str): ...
    
    @abstractmethod
    def list_active(self) -> List[str]: ...
    
    @abstractmethod
    def heartbeat(self, session_id: str): ...
    
    @abstractmethod
    def cleanup(self): ...


class InMemoryStateStore(StateStore):
    """Current implementation with TTL to prevent memory leaks."""
    def __init__(self, ttl_seconds: int = 600): # 10 minute TTL
        self._store: Dict[str, Dict[str, Any]] = {}
        self._last_active: Dict[str, float] = {}
        self.ttl_seconds = ttl_seconds

    def set(self, session_id: str, state: Dict[str, Any]):
        self._store[session_id] = state
        self.heartbeat(session_id)

    def get(self, session_id: str) -> Dict[str, Any]:
        self.heartbeat(session_id)
        return self._store.get(session_id)

    def delete(self, session_id: str):
        self._store.pop(session_id, None)
        self._last_active.pop(session_id, None)

    def list_active(self) -> List[str]:
        self.cleanup()
        return list(self._store.keys())

    def heartbeat(self, session_id: str):
        if session_id in self._store:
            self._last_active[session_id] = time.time()

    def cleanup(self):
        """Removes dead sessions that haven't heartbeated within TTL."""
        now = time.time()
        expired = [sid for sid, last in self._last_active.items() if now - last > self.ttl_seconds]
        for sid in expired:
            self.delete(sid)
