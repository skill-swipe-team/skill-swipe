"""Local-only sentence embeddings. Cache keys never contain raw text."""

from collections import OrderedDict
from hashlib import sha256
from math import hypot, isfinite
from pathlib import Path
from threading import Lock

REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
FILES = {
    "tokenizer.json": "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8",
    "model_quint8_avx2.onnx": "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f",
}


def default_directory():
    return Path.home() / ".cache" / "skillswipe" / f"minilm-{REVISION}"


def model_directory(settings):
    """Use only the configured snapshot or the documented local installation."""
    value = (settings.get("ML2_MODEL_DIR") or "").strip()
    if value.lower() == "off":
        return None
    if value:
        return str(Path(value).expanduser())
    default = default_directory()
    return str(default) if all((default / name).is_file() for name in FILES) else None


class LocalEncoder:
    dimension = 384
    version = f"paraphrase-multilingual-MiniLM-L12-v2-quint8@{REVISION}"

    def __init__(self, path: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        for name, expected in FILES.items():
            digest = sha256()
            with (path / name).open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != expected:
                raise ValueError("Invalid ML2 snapshot")
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding(
            pad_id=self.tokenizer.token_to_id("<pad>"), pad_token="<pad>"
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(
            str(path / "model_quint8_avx2.onnx"),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )

    def encode(self, texts):
        import numpy as np

        for start in range(0, len(texts), 16):
            tokens = self.tokenizer.encode_batch(texts[start : start + 16])
            mask = np.asarray([t.attention_mask for t in tokens], dtype=np.int64)
            inputs = {
                "input_ids": np.asarray([t.ids for t in tokens], dtype=np.int64),
                "attention_mask": mask,
                "token_type_ids": np.zeros_like(mask),
            }
            hidden = self.session.run(
                None, {i.name: inputs[i.name] for i in self.session.get_inputs()}
            )[0]
            pooled = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(
                axis=1, keepdims=True
            )
            yield from pooled / np.maximum(
                np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12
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
