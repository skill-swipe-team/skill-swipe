"""Local-only sentence embeddings. Cache keys never contain raw text."""

from collections import OrderedDict
from hashlib import sha256
from math import hypot, isfinite
from pathlib import Path
from threading import Lock


class LocalEncoder:
    def __init__(self, path: Path, revision: str):
        from sentence_transformers import SentenceTransformer

        if not path.is_dir() or not revision.strip():
            raise ValueError("Provide a local snapshot and its revision")
        self.model = SentenceTransformer(
            str(path.resolve()),
            local_files_only=True,
            trust_remote_code=False,
            device="cpu",
        )
        self.version = f"paraphrase-multilingual-MiniLM-L12-v2@{revision}"
        self.dimension = 384

    def encode(self, texts):
        return self.model.encode(
            texts, normalize_embeddings=True, show_progress_bar=False
        )


class Embeddings:
    """One bounded cache per worker. A batch uses one model revision."""

    def __init__(self, encoder, limit=1024):
        if limit < 1:
            raise ValueError("Cache limit must be positive")
        self.encoder = encoder
        self.limit = limit
        self.cache = OrderedDict()
        self.lock = Lock()

    def vectors(self, texts):
        with self.lock:
            encoder = self.encoder
            keys = [
                (encoder.version, sha256(t.encode()).digest()) if t.strip() else None
                for t in texts
            ]
            found = {None: ()}
            pending = {}
            for key, text in zip(keys, texts, strict=True):
                if key is None:
                    continue
                if key in self.cache:
                    found[key] = self.cache[key]
                    self.cache.move_to_end(key)
                else:
                    pending[key] = text
            if pending:
                rows = encoder.encode(list(pending.values()))
                for key, row in zip(pending, rows, strict=True):
                    vector = tuple(map(float, row))
                    if (
                        len(vector) != encoder.dimension
                        or not all(map(isfinite, vector))
                        or not hypot(*vector)
                    ):
                        raise ValueError("Invalid embedding")
                    found[key] = vector
                for key in pending:
                    self.cache[key] = found[key]
                    if len(self.cache) > self.limit:
                        self.cache.popitem(last=False)
            return [found[key] for key in keys]
