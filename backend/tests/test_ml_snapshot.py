import asyncio
from hashlib import sha256
from unittest.mock import AsyncMock

import pytest

from backend.ml import snapshot


class Response:
    def __init__(self, data):
        self.data = data
        self.content = self

    def raise_for_status(self):
        pass

    async def iter_chunked(self, size):
        yield self.data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass


def test_snapshot_install_and_reuse(tmp_path, monkeypatch):
    calls = []
    data = b"model"
    monkeypatch.setattr(snapshot, "FILES", {"model.onnx": sha256(data).hexdigest()})
    monkeypatch.setattr(snapshot, "default_directory", lambda: tmp_path)
    monkeypatch.setattr(snapshot, "find_spec", lambda name: True)

    def get(self, url):
        calls.append(url)
        return Response(data)

    monkeypatch.setattr(snapshot.aiohttp.ClientSession, "get", get)
    asyncio.run(snapshot.prepare_snapshot({}))
    assert (tmp_path / "model.onnx").read_bytes() == data
    asyncio.run(snapshot.prepare_snapshot({"ML2_MODEL_DIR": ""}))
    assert calls == [snapshot.BASE + "/onnx/model.onnx"]


def test_invalid_snapshot_and_network_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "default_directory", lambda: tmp_path)
    monkeypatch.setattr(snapshot, "find_spec", lambda name: True)
    monkeypatch.setattr(
        snapshot.aiohttp.ClientSession, "get", lambda self, url: Response(b"invalid")
    )
    asyncio.run(snapshot.prepare_snapshot({}))
    assert not list(tmp_path.iterdir())
    failed = AsyncMock(side_effect=OSError)
    monkeypatch.setattr(snapshot, "download_file", failed)
    asyncio.run(snapshot.prepare_snapshot({}))
    failed.assert_awaited_once()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "settings",
    [
        {"ML2_MODEL_DIR": "off"},
        {"ML2_MODEL_DIR": "custom"},
        {"ML2_FEED_ENABLED": "0"},
        {},
    ],
)
def test_no_download(settings, monkeypatch):
    monkeypatch.setattr(snapshot, "find_spec", lambda name: bool(settings))
    monkeypatch.setattr(
        snapshot, "default_directory", lambda: pytest.fail("unexpected installation")
    )
    asyncio.run(snapshot.prepare_snapshot(settings))
