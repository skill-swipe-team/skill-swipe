"""Optional, local MiniLM installation on application startup."""

import asyncio
import logging
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

import aiohttp

from backend.ml.embeddings import FILES, REVISION, default_directory

logger = logging.getLogger(__name__)
BASE = f"https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/resolve/{REVISION}"


async def download_file(session, path, expected):
    remote = "onnx/" + path.name if path.suffix == ".onnx" else path.name
    digest = sha256()
    async with session.get(f"{BASE}/{remote}") as response:
        response.raise_for_status()
        with TemporaryDirectory(dir=path.parent) as folder:
            temporary = Path(folder) / path.name
            with temporary.open("wb") as stream:
                async for chunk in response.content.iter_chunked(256 * 1024):
                    if stream.tell() + len(chunk) > 128 * 1024 * 1024:
                        raise ValueError("Oversized model file")
                    digest.update(chunk)
                    stream.write(chunk)
                if digest.hexdigest() != expected:
                    raise ValueError("Invalid snapshot")
            temporary.replace(path)


async def prepare_snapshot(settings):
    """Leave explicit directories alone. Missing assets never block the feed."""
    if (
        settings.get("ML2_FEED_ENABLED", "1") != "1"
        or (settings.get("ML2_MODEL_DIR") or "").strip()
    ):
        return
    try:
        if not all(find_spec(name) for name in ("numpy", "onnxruntime", "tokenizers")):
            return
        directory = default_directory()
        missing = [name for name in FILES if not (directory / name).is_file()]
        if not missing:
            return
        directory.mkdir(parents=True, exist_ok=True)
        logger.info("Downloading local MiniLM snapshot")
        timeout = aiohttp.ClientTimeout(total=1800, sock_connect=15, sock_read=90)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            for name in missing:
                await download_file(session, directory / name, FILES[name])
        logger.info("MiniLM snapshot ready")
    except (  # noqa: UP041 - asyncio.TimeoutError is distinct on Python 3.10
        aiohttp.ClientError,
        OSError,
        ValueError,
        asyncio.TimeoutError,
        RuntimeError,
    ) as exc:
        logger.warning(
            "MiniLM download failed (%s), using skill ranking", type(exc).__name__
        )
