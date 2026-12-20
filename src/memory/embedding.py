"""Optional local multilingual E5 retrieval. No model downloads or remote inference."""

import hashlib
import logging
import os
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from threading import Lock

_log = logging.getLogger(__name__)
_lock = Lock()
CACHE_LIMIT = 2048
MIN_SIMILARITY = 0.80


@lru_cache(maxsize=1)
def _load(path):
    if not Path(path).is_dir():
        raise FileNotFoundError("Local model directory missing")
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(path, device="cpu", local_files_only=True, trust_remote_code=False)
    return model, OrderedDict()


def similarities(query, passages):
    path = os.getenv("AGENTLAB_MEMORY_EMBEDDING_PATH", "").strip()
    if not path or not passages:
        return {}
    try:
        with _lock:
            model, cache = _load(path)
            texts = ["query: " + query] + ["passage: " + text for text in passages.values()]
            keys = [hashlib.sha256(t.encode()).digest() for t in texts]
            missing = {k: t for k, t in zip(keys, texts) if k not in cache}
            if missing:
                vectors = model.encode(
                    list(missing.values()),
                    batch_size=32,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                    convert_to_numpy=True,
                )
                cache.update(zip(missing, (v.copy() for v in vectors)))
            target = cache[keys[0]]
            scores = {mid: float(target @ cache[k]) for mid, k in zip(passages, keys[1:])}
            for key in keys:
                cache.move_to_end(key)
            while len(cache) > CACHE_LIMIT:
                cache.popitem(last=False)
            return {k: v for k, v in scores.items() if MIN_SIMILARITY <= v <= 1.00001}
    except Exception as exc:
        _log.warning("Local memory embeddings unavailable (%s). Using lexical search.", type(exc).__name__)
        return {}
