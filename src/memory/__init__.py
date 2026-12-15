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


def retrieve_memory(actor_id, role, query, limit=3, **kwargs):
    """Return relevant experience for the identity supplied by the trusted runtime."""
    return _store().retrieve_memory(actor_id, role, query, limit, **kwargs)


def record_experience(actor_id, experience):
    """Persist a curated terminal experience and return its stable memory ID."""
    return _store().record_experience(actor_id, experience)


def record_outcome_feedback(memory_ids, *, succeeded):
    """Record run-level outcome feedback for previously injected memories."""
    return _store().record_outcome_feedback(memory_ids, succeeded=succeeded)


def distill_semantic_lessons(*, min_evidence=3, min_helped=2):
    """Distill verified episodic experiences into topic-scoped semantic playbooks."""
    return _store().distill_semantic_lessons(min_evidence=min_evidence, min_helped=min_helped)


def archive_low_utility(*, min_injections=3, max_success_rate=0.0):
    """Move persistently unhelpful memories from hot retrieval to cold archive."""
    return _store().archive_low_utility(min_injections=min_injections, max_success_rate=max_success_rate)


__all__ = [
    "MemoryStore", "retrieve_memory", "record_experience",
    "record_outcome_feedback", "distill_semantic_lessons", "archive_low_utility",
]
