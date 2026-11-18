"""Role-3 provider API, compatible with orchestration.graph_memory.load_provider."""
import os
from pathlib import Path

from .store import MemoryStore


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _store():
    # Resolve on each call so independent experiments can select their own DB.
    configured = os.getenv("AGENTLAB_MEMORY_DB", "").strip()
    path = Path(configured).expanduser() if configured else Path("runs/memory/experiences.sqlite")
    return MemoryStore(path if path.is_absolute() else PROJECT_ROOT / path)


def retrieve_memory(actor_id, role, query, limit=3):
    """Return relevant experience for the identity supplied by the trusted runtime."""
    return _store().retrieve_memory(actor_id, role, query, limit)


def record_experience(actor_id, experience):
    """Persist a curated terminal experience and return its stable memory ID."""
    return _store().record_experience(actor_id, experience)


__all__ = ["MemoryStore", "retrieve_memory", "record_experience"]
