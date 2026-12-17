import os
import secrets
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from backend.auth.jwt import issue_token
from backend.database import get_connection
from backend.main import app
from backend.ml import api as ml_api
from backend.ml.evaluation import ExtractedSkill
from backend.ml.openrouter import LLMResult, LLMUsage
from backend.services import resume_processing, skill_extraction
from backend.services.resume_parser import MAX_FILE_BYTES
from backend.tests.test_resume_parser import docx_bytes, pdf_bytes

URL = "/api/v1/resumes/me/extract"
ME = "/api/v1/users/me/skills"


@pytest.mark.parametrize(
    "filename,create_file", [("mine.pdf", pdf_bytes), ("mine.docx", docx_bytes)]
)
def test_personal_upload_runs_ml_with_consent(api, monkeypatch, filename, create_file):
    client, headers, save = api
    route = "/api/v1/resumes/test/extract"
    model = Mock()
    model.extract.return_value = LLMResult(
        skills=[ExtractedSkill(name="Python", importance=0.9)],
        model_version="test-model",
        usage=LLMUsage(),
        latency_ms=1,
    )
    monkeypatch.setitem(app.dependency_overrides, ml_api.llm_client, lambda: model)
    text = "My experience includes Python and Docker."
    files = {"file": (filename, create_file(text))}
    assert client.post(route, files=files).status_code == 401
    rejected = client.post(
        route,
        headers=headers,
        files=files,
    )
    assert (
        rejected.status_code == 403
        and rejected.json()["detail"] == "LLM_PROCESSING_CONSENT_REQUIRED"
    )
    model.extract.assert_not_called()
    result = client.post(
        route, params={"llm_processing": "true"}, files=files, headers=headers
    )
    assert result.json() == {
        "skills": [{"name": "Python", "importance": 0.9}],
        "model_version": "test-model",
    }
    model.extract.assert_called_once()
    assert model.extract.call_args.args == (text,)
    save.assert_not_awaited()


def test_maps_only_known_extraction_results(monkeypatch):
    def fake_extract(text, dictionary):
        assert (
            text == "synthetic" and dictionary.normalize("local-alias") == "Local Skill"
        )
        return [
            ExtractedSkill(name=name, importance=0.5)
            for name in ("Unknown", "Local Skill", "Local Skill")
        ]

    monkeypatch.setattr(skill_extraction, "fallback_extract_skills", fake_extract)
    rows = [{"id": 72, "name": "Local Skill", "synonym": "local-alias"}]
    assert skill_extraction._match_skill_ids("synthetic", rows) == [72]


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "resume-test-" * 4)
    db = AsyncMock()
    db.fetchrow.return_value = {"id": 9, "consent_at": True}
    db.fetch.return_value = [
        {"id": 314, "name": "Custom Skill", "synonym": "custom-alias"}
    ]
    save = AsyncMock(return_value=[{"id": 314, "name": "Custom Skill"}])
    monkeypatch.setattr(resume_processing, "replace_user_skills", save)
    monkeypatch.setitem(app.dependency_overrides, get_connection, lambda: db)
    client = TestClient(app)
    yield client, {"Authorization": "Bearer " + issue_token(9)[0]}, save
    client.close()


def test_local_upload(api, monkeypatch):
    client, headers, save = api
    monkeypatch.setenv("OPENROUTER_TOKEN", "unused-test-token")
    result = client.post(
        URL + "?user_id=44",
        headers=headers,
        files={"file": ("a.docx", docx_bytes("custom-alias; Custom Skill, Unlisted."))},
    )
    assert result.json() == {
        "skills": [{"id": 314, "name": "Custom Skill"}],
        "model_version": "dictionary-fallback-v1",
    }
    assert save.await_args.args[1:] == (9, [314])


@pytest.mark.parametrize("token", ["", "Bearer invalid"])
def test_auth(api, token):
    client, _, save = api
    assert client.post(URL, headers={"Authorization": token}).status_code == 401
    save.assert_not_awaited()


@pytest.mark.parametrize(
    "files,status,detail",
    [
        ({}, 422, "FILE_REQUIRED"),
        ({"file": ("r.pdf", b"x" * (MAX_FILE_BYTES + 1))}, 413, "FILE_TOO_LARGE"),
        ({"file": ("r.pdf", b"x" * (MAX_FILE_BYTES + 65536))}, 413, "FILE_TOO_LARGE"),
        ({"file": ("r.txt", b"Python")}, 415, "UNSUPPORTED_FILE_TYPE"),
        ({"file": ("r.pdf", b"broken")}, 422, "TEXT_EXTRACTION_FAILED"),
        ({"file": ("r.pdf", pdf_bytes("Unlisted"))}, 422, "NO_SKILLS_FOUND"),
    ],
    ids=["missing", "large-file", "large-body", "extension", "broken", "unknown"],
)
def test_invalid_upload(api, files, status, detail):
    client, headers, save = api
    response = client.post(URL, headers=headers, files=files)
    assert response.status_code == status and response.json()["detail"] == detail
    save.assert_not_awaited()


@pytest.mark.skipif(
    os.getenv("SSK7_TEST_POSTGRES") != "1", reason="requires migrated PostgreSQL"
)
def test_postgres_upload(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "resume-test-" * 4)
    with TestClient(app) as client:
        pool = app.state.db_pool
        call = client.portal.call
        uid = call(
            pool.fetchval,
            "INSERT INTO users(telegram_id,consent_at) VALUES($1,now()) RETURNING id",
            -1 - secrets.randbits(60),
        )
        headers = {"Authorization": "Bearer " + issue_token(uid)[0]}
        try:
            for name, file, expected in [
                ("r.pdf", pdf_bytes("Python"), {"Python"}),
                (
                    "r.docx",
                    docx_bytes("Postgres and Docker, Docker"),
                    {"PostgreSQL", "Docker"},
                ),
                ("r.docx", docx_bytes("Docker and Postgres"), {"PostgreSQL", "Docker"}),
            ]:
                response = client.post(
                    URL, headers=headers, files={"file": (name, file)}
                )
                assert response.status_code == 200
                saved = response.json()["skills"]
                assert {s["name"] for s in saved} == expected
                assert len(saved) == len(expected)
                assert client.get(ME, headers=headers).json()["skills"] == saved
            assert (
                client.post(
                    URL,
                    headers=headers,
                    files={"file": ("r.pdf", pdf_bytes("Unlisted"))},
                ).status_code
                == 422
            )
            assert client.get(ME, headers=headers).json()["skills"] == saved
            assert (
                call(
                    pool.fetchval, "SELECT count(*) FROM resumes WHERE user_id=$1", uid
                )
                == 0
            )
        finally:
            call(pool.execute, "DELETE FROM users WHERE id=$1", uid)
