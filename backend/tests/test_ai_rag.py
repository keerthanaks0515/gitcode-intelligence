"""Automated tests for Phase 4 AI provider, semantic chunking, embeddings, hybrid RAG, and chat."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.exceptions import AIConfigurationError, RateLimitError
from app.models.ai import RepositoryChunk
from app.services.ai.base import AIProvider, ModelInformation
from app.services.ai.chunker import chunk_repository_file, is_file_eligible_for_rag
from app.services.ai.embedding_service import _compute_backoff_delay
from app.services.ai.gemini_provider import GeminiProvider
from app.services.github_service import GitHubRepoSnapshot, compute_sha256


class FakeAIProvider(AIProvider):
    """Deterministic test double for AIProvider (no real API calls or keys)."""

    def __init__(self, *, configured: bool = True, fail_embedding: bool = False) -> None:
        self.configured = configured
        self.fail_embedding = fail_embedding
        self.embed_calls: list[list[str]] = []
        self.answer_calls: list[dict] = []

    def generate_answer(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_output_tokens: int,
    ) -> str:
        self.answer_calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "max_output_tokens": max_output_tokens,
            }
        )
        return "Verified answer based on `src/risk.py:L1-L5` (`calculateRisk`)."

    def generate_embedding(self, texts: list[str]) -> list[list[float]]:
        if self.fail_embedding:
            from app.core.exceptions import RateLimitError

            raise RateLimitError("Embedding rate limit reached.")
        self.embed_calls.append(list(texts))
        # Deterministic 4-dim vectors distinguishing risk vs readme vs query
        vectors: list[list[float]] = []
        for t in texts:
            lower = t.lower()
            if "calculaterisk" in lower or "risk" in lower:
                vectors.append([0.9, 0.1, 0.0, 0.0])
            elif "readme" in lower or "purpose" in lower:
                vectors.append([0.1, 0.9, 0.0, 0.0])
            else:
                vectors.append([0.2, 0.2, 0.8, 0.0])
        return vectors

    def validate_connection(self) -> bool:
        return self.configured

    def get_model_information(self) -> ModelInformation:
        return ModelInformation(
            provider="gemini",
            llm_model="gemini-3.5-flash-lite",
            embedding_provider="gemini",
            embedding_model="gemini-embedding-001",
            embedding_dimensions=768,
            configured=self.configured,
        )


def _register_and_analyze_repo(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    slug: str = "rag-repo",
    files: dict[str, str] | None = None,
) -> dict:
    resp = client.post("/api/v1/repositories", json={"url": f"https://github.com/acme/{slug}"})
    assert resp.status_code == 201
    repo = resp.json()

    repo_files = files or {
        "README.md": "# Risk Engine\n\n## Overview\nCalculates repository risk scores.\n",
        "src/risk.py": "import math\n\ndef calculateRisk(score: int) -> int:\n    return score * 2\n",
        "requirements.txt": "fastapi>=0.115.0\n",
    }

    tree_entries = [
        {
            "path": p,
            "type": "blob",
            "size": len(c.encode("utf-8")),
            "sha": hashlib.sha1(c.encode("utf-8")).hexdigest(),
        }
        for p, c in sorted(repo_files.items())
    ]
    snap = GitHubRepoSnapshot(
        owner="acme",
        name=slug,
        url=f"https://github.com/acme/{slug}",
        visibility="public",
        description="Risk calculation service",
        primary_language="Python",
        default_branch="main",
        stars=5,
        forks=1,
        watchers=5,
        open_issues_count=0,
        size_kb=32,
        license_name="MIT",
        topics=["rag"],
        repo_created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        repo_updated_at=datetime(2026, 12, 24, tzinfo=timezone.utc),
        languages={"Python": 500},
        tree_entries=tree_entries,
        tree_truncated=False,
        readme_text=repo_files.get("README.md"),
        commit_sha="commit_rag_1",
    )

    monkeypatch.setattr(
        "app.services.analysis_service.github_service.fetch_repository_snapshot",
        lambda _u: snap,
    )
    monkeypatch.setattr(
        "app.services.analysis_service.github_service.fetch_raw_file_contents",
        lambda _o, _r, _b, paths: {p: repo_files[p] for p in paths if p in repo_files},
    )
    monkeypatch.setattr(
        "app.services.ai.embedding_service.github_service.fetch_raw_files_with_hashes",
        lambda _o, _r, _b, paths: (
            {p: repo_files[p] for p in paths if p in repo_files},
            {p: compute_sha256(repo_files[p].encode("utf-8")) for p in paths if p in repo_files},
        ),
    )

    assert client.post(f"/api/v1/repositories/{repo['id']}/analyze").status_code == 200
    return repo


def test_ingestion_filtering_excludes_secrets_keys_binaries_and_generated() -> None:
    assert is_file_eligible_for_rag("src/main.py", 500, 200_000) is True
    assert is_file_eligible_for_rag("README.md", 500, 200_000) is True
    assert is_file_eligible_for_rag(".env", 100, 200_000) is False
    assert is_file_eligible_for_rag(".env.production", 100, 200_000) is False
    assert is_file_eligible_for_rag("certs/private.pem", 100, 200_000) is False
    assert is_file_eligible_for_rag("keys/server.key", 100, 200_000) is False
    assert is_file_eligible_for_rag("node_modules/pkg/index.js", 100, 200_000) is False
    assert is_file_eligible_for_rag("package-lock.json", 100, 200_000) is False
    assert is_file_eligible_for_rag("assets/logo.png", 100, 200_000) is False
    assert is_file_eligible_for_rag("src/huge.py", 300_000, 200_000) is False


def test_semantic_python_and_markdown_chunking_preserves_symbols_and_lines() -> None:
    py_code = (
        "import os\n\n"
        "def calculateRisk(val: int) -> int:\n"
        "    return val + 1\n\n"
        "class Engine:\n"
        "    def run(self):\n"
        "        return True\n"
    )
    py_chunks = chunk_repository_file(
        file_path="src/risk.py",
        content=py_code,
        content_sha256="a" * 64,
    )
    assert len(py_chunks) == 2
    assert py_chunks[0].symbol_name == "calculateRisk"
    assert py_chunks[0].line_start == 3
    assert py_chunks[0].imports == ["os"]
    assert py_chunks[1].symbol_name == "Engine"

    md_doc = "# Title\n\nIntro\n\n## Architecture\nFastAPI + Postgres\n"
    md_chunks = chunk_repository_file(
        file_path="README.md",
        content=md_doc,
        content_sha256="b" * 64,
    )
    assert len(md_chunks) == 2
    assert md_chunks[0].heading == "Title"
    assert md_chunks[1].heading == "Title > Architecture"


def test_ai_status_when_unconfigured_never_exposes_secrets(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AI_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()

    resp = client.get("/api/v1/ai/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ai_enabled"] is False
    assert body["configured"] is False
    assert "gemini_api_key" not in body
    assert "disabled" in body["message"].lower()

    get_settings.cache_clear()


def test_knowledge_index_reuse_and_rag_chat_with_conversation_isolation(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_provider = FakeAIProvider(configured=True)
    monkeypatch.setattr("app.services.ai.embedding_service.get_ai_provider", lambda: fake_provider)
    monkeypatch.setattr("app.services.ai.rag_service.get_ai_provider", lambda: fake_provider)

    repo1 = _register_and_analyze_repo(client, monkeypatch, slug="repo-one")
    repo2 = _register_and_analyze_repo(client, monkeypatch, slug="repo-two")

    # 1. Build AI index for repo1
    idx1 = client.post(f"/api/v1/repositories/{repo1['id']}/ai/index")
    assert idx1.status_code == 200
    idx1_body = idx1.json()
    assert idx1_body["status"] == "ready"
    assert idx1_body["chunk_count"] >= 2
    assert idx1_body["embedded_chunk_count"] == idx1_body["chunk_count"]
    assert idx1_body["reused_chunks_count"] == 0
    assert len(fake_provider.embed_calls) == 1

    # 2. Refresh index with unchanged files -> reuses embeddings without calling provider again
    idx1_refresh = client.post(f"/api/v1/repositories/{repo1['id']}/ai/index")
    assert idx1_refresh.status_code == 200
    assert idx1_refresh.json()["reused_chunks_count"] == idx1_body["chunk_count"]
    assert len(fake_provider.embed_calls) == 1

    # 3. Ask question on repo1 -> hybrid retrieval + source citations + anti-injection prompt
    chat1 = client.post(
        f"/api/v1/repositories/{repo1['id']}/ai/chat",
        json={"question": "Explain the function named calculateRisk"},
    )
    assert chat1.status_code == 200
    chat1_body = chat1.json()
    conv_id = chat1_body["conversation"]["id"]
    assert chat1_body["assistant_message"]["retrieval_mode"] == "hybrid_vector_and_keyword"
    assert any(
        s["file_path"] == "src/risk.py" for s in chat1_body["assistant_message"]["sources"]
    )
    assert "UNTRUSTED DATA" in fake_provider.answer_calls[0]["system_prompt"]

    # 4. Continue conversation on repo1
    chat1_followup = client.post(
        f"/api/v1/repositories/{repo1['id']}/ai/chat",
        json={"question": "What dependencies does it use?", "conversation_id": conv_id},
    )
    assert chat1_followup.status_code == 200
    assert chat1_followup.json()["conversation"]["id"] == conv_id

    msgs = client.get(
        f"/api/v1/repositories/{repo1['id']}/ai/conversations/{conv_id}/messages"
    )
    assert msgs.status_code == 200
    assert msgs.json()["total"] == 4

    # 5. Conversation isolation: repo2 cannot access repo1's conversation
    cross_repo = client.post(
        f"/api/v1/repositories/{repo2['id']}/ai/chat",
        json={"question": "Hi", "conversation_id": conv_id},
    )
    assert cross_repo.status_code == 404
    assert client.get(f"/api/v1/repositories/{repo2['id']}/ai/conversations").json()["total"] == 0


def test_embedding_rate_limit_falls_back_to_keyword_indexing_without_fake_vectors(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_provider = FakeAIProvider(configured=True, fail_embedding=True)
    monkeypatch.setattr("app.services.ai.embedding_service.get_ai_provider", lambda: fake_provider)

    repo = _register_and_analyze_repo(client, monkeypatch, slug="keyword-fallback-repo")
    idx = client.post(f"/api/v1/repositories/{repo['id']}/ai/index")
    assert idx.status_code == 200
    body = idx.json()
    assert body["status"] == "keyword_only"
    assert body["chunk_count"] >= 2
    assert body["embedded_chunk_count"] == 0
    assert "rate limit" in body["error_message"].lower()

    with session_factory() as db:
        chunks = db.query(RepositoryChunk).all()
        assert all(c.has_embedding is False and c.embedding_vector is None for c in chunks)


def test_chat_returns_503_when_ai_not_configured(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unconfigured = FakeAIProvider(configured=False)
    monkeypatch.setattr("app.services.ai.rag_service.get_ai_provider", lambda: unconfigured)

    repo = _register_and_analyze_repo(client, monkeypatch, slug="no-ai-key")
    resp = client.post(
        f"/api/v1/repositories/{repo['id']}/ai/chat",
        json={"question": "What does this repo do?"},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "AI_NOT_CONFIGURED"


def test_backoff_respects_retry_after_and_exponential_growth() -> None:
    d0 = _compute_backoff_delay(0, 2.0, None)
    d1 = _compute_backoff_delay(1, 2.0, None)
    d_retry = _compute_backoff_delay(0, 2.0, 12.5)
    assert 2.0 <= d0 <= 3.0
    assert 4.0 <= d1 <= 5.0
    assert d_retry == 12.5


def test_gemini_provider_extracts_retry_after_and_distinguishes_auth_error() -> None:
    settings = get_settings()
    provider = GeminiProvider(settings)

    class FakeResp:
        headers = {"Retry-After": "9"}

    class Fake429(Exception):
        code = 429
        response = FakeResp()

    translated_429 = provider._translate_sdk_error(Fake429("Too Many Requests"), "embedding generation")
    assert isinstance(translated_429, RateLimitError)
    assert translated_429.retry_after_seconds == 9.0

    class Fake401(Exception):
        code = 401

    translated_401 = provider._translate_sdk_error(Fake401("Invalid API key"), "embedding generation")
    assert isinstance(translated_401, AIConfigurationError)


def test_429_retry_then_succeed_and_partial_resume_without_overwriting_completed(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Speed up sleep & set batch size = 1 so we test multi-batch partial persistence + resume
    sleep_calls: list[float] = []
    monkeypatch.setattr("app.services.ai.embedding_service.time.sleep", lambda s: sleep_calls.append(s))
    monkeypatch.setenv("AI_EMBEDDING_BATCH_SIZE", "1")
    monkeypatch.setenv("AI_EMBEDDING_RETRY_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("AI_EMBEDDING_RETRY_BASE_SECONDS", "0.5")
    monkeypatch.setenv("AI_EMBEDDING_RPM_LIMIT", "600")
    get_settings.cache_clear()

    class FlakyProvider(FakeAIProvider):
        def __init__(self) -> None:
            super().__init__(configured=True)
            self.calls = 0

        def generate_embedding(self, texts: list[str]) -> list[list[float]]:
            self.calls += 1
            # Call 1: transient 429 with Retry-After=1.5 -> retries and succeeds!
            if self.calls == 1:
                raise RateLimitError("Rate limited", retry_after_seconds=1.5)
            # Calls 3 & 4 (second batch): fail twice to trigger partial stop after batch 1 succeeded
            if self.calls in {3, 4}:
                raise RateLimitError("Daily quota reached", retry_after_seconds=2.0)
            return super().generate_embedding(texts)

    provider = FlakyProvider()
    monkeypatch.setattr("app.services.ai.embedding_service.get_ai_provider", lambda: provider)

    repo = _register_and_analyze_repo(client, monkeypatch, slug="resume-repo")
    # First run: batch 1 succeeds after 1 retry, batch 2 fails -> status == "partial"
    r1 = client.post(f"/api/v1/repositories/{repo['id']}/ai/index")
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["status"] == "partial"
    assert b1["embedded_chunk_count"] == 1
    assert b1["failed_chunk_count"] == 1
    assert b1["pending_chunk_count"] >= 1
    assert any(s >= 1.5 for s in sleep_calls)

    # Verify DB persisted the 1 completed chunk immediately
    with session_factory() as db:
        completed = (
            db.query(RepositoryChunk)
            .filter(RepositoryChunk.embedding_status == "completed")
            .all()
        )
        assert len(completed) == 1
        completed_id = completed[0].id

    # Resume run: batch 1 is reused (not re-embedded), remaining pending/failed chunks complete!
    calls_before_resume = provider.calls
    r2 = client.post(f"/api/v1/repositories/{repo['id']}/ai/index")
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["status"] == "ready"
    assert b2["reused_chunks_count"] == 1
    assert b2["embedded_chunk_count"] == b2["chunk_count"]
    assert b2["pending_chunk_count"] == 0
    assert b2["failed_chunk_count"] == 0
    assert provider.calls > calls_before_resume

    # Confirm original completed chunk row was preserved (not overwritten)
    with session_factory() as db:
        still_same = db.get(RepositoryChunk, completed_id)
        assert still_same is not None
        assert still_same.embedding_status == "completed"

    get_settings.cache_clear()


def test_authentication_failure_is_not_retried(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.services.ai.embedding_service.time.sleep", lambda _s: None)
    monkeypatch.setenv("AI_EMBEDDING_RETRY_MAX_ATTEMPTS", "5")
    get_settings.cache_clear()

    class AuthFailProvider(FakeAIProvider):
        def __init__(self) -> None:
            super().__init__(configured=True)
            self.calls = 0

        def generate_embedding(self, texts: list[str]) -> list[list[float]]:
            self.calls += 1
            raise AIConfigurationError("Invalid GEMINI_API_KEY")

    provider = AuthFailProvider()
    monkeypatch.setattr("app.services.ai.embedding_service.get_ai_provider", lambda: provider)

    repo = _register_and_analyze_repo(client, monkeypatch, slug="auth-fail-repo")
    resp = client.post(f"/api/v1/repositories/{repo['id']}/ai/index")
    assert resp.status_code == 200
    body = resp.json()
    # Must fail immediately on attempt 1 without retrying 5 times
    assert provider.calls == 1
    assert body["failed_chunk_count"] >= 1
    assert body["embedded_chunk_count"] == 0
    assert "Invalid GEMINI_API_KEY" in body["error_message"]

    get_settings.cache_clear()


def test_default_models_and_provider_model_separation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder-key")
    get_settings.cache_clear()

    settings = get_settings()
    assert settings.gemini_model == "gemini-3.5-flash-lite"
    assert settings.embedding_model == "gemini-embedding-001"

    provider = GeminiProvider(settings)
    info = provider.get_model_information()
    assert info.llm_model == "gemini-3.5-flash-lite"
    assert info.embedding_model == "gemini-embedding-001"

    recorded_gen: list[str] = []
    recorded_emb: list[str] = []

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            recorded_gen.append(model)
            return type("Resp", (), {"text": "ok"})()

        def embed_content(self, *, model, contents, config):
            recorded_emb.append(model)
            emb = type("Emb", (), {"values": [0.1, 0.2]})()
            return type("Resp", (), {"embeddings": [emb for _ in contents]})()

    provider._client = type("FakeClient", (), {"models": FakeModels()})()

    import sys
    import types as py_types

    fake_genai_types = py_types.SimpleNamespace(
        GenerateContentConfig=lambda **kwargs: kwargs,
        EmbedContentConfig=lambda **kwargs: kwargs,
    )
    fake_genai_mod = py_types.SimpleNamespace(types=fake_genai_types)
    fake_google_mod = py_types.SimpleNamespace(genai=fake_genai_mod)
    monkeypatch.setitem(sys.modules, "google", fake_google_mod)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai_mod)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_genai_types)

    assert provider.generate_answer(system_prompt="sys", user_prompt="hi", max_output_tokens=32) == "ok"
    assert provider.generate_embedding(["hello"]) == [[0.1, 0.2]]
    assert recorded_gen == ["gemini-3.5-flash-lite"]
    assert recorded_emb == ["gemini-embedding-001"]

    get_settings.cache_clear()


def test_gemini_provider_handles_404_and_503_safely() -> None:
    from app.core.exceptions import ExternalServiceError

    provider = GeminiProvider(get_settings())

    class Fake404(Exception):
        code = 404

    err_404 = provider._translate_sdk_error(Fake404("model not found"), "text generation")
    assert isinstance(err_404, ExternalServiceError)
    assert err_404.status_code == 503
    assert "unavailable or not found" in err_404.message.lower()

    class Fake503(Exception):
        code = 503

    err_503 = provider._translate_sdk_error(Fake503("Service unavailable"), "text generation")
    assert isinstance(err_503, ExternalServiceError)
    assert err_503.status_code == 503
