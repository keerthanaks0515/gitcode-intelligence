"""Tests for unauthenticated public GitHub repository metadata integration."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient


def _mock_github_client(
    monkeypatch: pytest.MonkeyPatch,
    handler,
) -> list[dict]:
    """Patch httpx.Client used by github_service and record outgoing requests."""
    recorded_requests: list[dict] = []

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            self.timeout = kwargs.get("timeout")

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *_args) -> None:
            return None

        def get(self, url: str, headers: dict | None = None) -> httpx.Response:
            recorded_requests.append({"url": url, "headers": headers or {}})
            return handler(url, headers or {})

    monkeypatch.setattr("app.services.github_service.httpx.Client", FakeClient)
    return recorded_requests


def test_fetch_public_github_metadata_success(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(url: str, _headers: dict) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "name": "Hello-World",
                "private": False,
                "owner": {"login": "octocat"},
                "description": "My first repository on GitHub!",
                "language": "Python",
                "stargazers_count": 2540,
                "forks_count": 1820,
                "default_branch": "main",
                "created_at": "2011-01-26T19:01:12Z",
                "updated_at": "2026-12-20T08:30:00Z",
                "html_url": "https://github.com/octocat/Hello-World",
            },
        )

    recorded = _mock_github_client(monkeypatch, handler)

    resp = client.post(
        "/api/v1/github/metadata",
        json={"url": "https://github.com/octocat/Hello-World.git/"},
    )
    assert resp.status_code == 200
    body = resp.json()

    assert body["name"] == "Hello-World"
    assert body["owner"] == "octocat"
    assert body["description"] == "My first repository on GitHub!"
    assert body["primary_language"] == "Python"
    assert body["stars"] == 2540
    assert body["forks"] == 1820
    assert body["default_branch"] == "main"
    assert body["created_at"].startswith("2011-01-26T19:01:12")
    assert body["updated_at"].startswith("2026-12-20T08:30:00")
    assert body["html_url"] == "https://github.com/octocat/Hello-World"

    assert len(recorded) == 1
    assert recorded[0]["url"] == "https://api.github.com/repos/octocat/Hello-World"
    # Verify no Authorization header / Personal Access Token is sent.
    header_keys = {k.lower() for k in recorded[0]["headers"]}
    assert "authorization" not in header_keys


@pytest.mark.parametrize(
    "invalid_url",
    [
        "http://github.com/octocat/Hello-World",
        "https://gitlab.com/octocat/Hello-World",
        "https://user:token@github.com/octocat/Hello-World",
        "https://github.com/octocat/Hello-World?tab=readme",
        "https://github.com/octocat/Hello-World/tree/main",
        "not-a-url",
    ],
)
def test_fetch_github_metadata_rejects_invalid_urls(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, invalid_url: str
) -> None:
    recorded = _mock_github_client(
        monkeypatch,
        lambda *_args: pytest.fail("GitHub API should not be called for invalid URLs"),
    )

    resp = client.post("/api/v1/github/metadata", json={"url": invalid_url})
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert recorded == []


def test_fetch_github_metadata_not_found_or_private_returns_404(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_github_client(
        monkeypatch,
        lambda *_args: httpx.Response(404, json={"message": "Not Found"}),
    )

    resp = client.post(
        "/api/v1/github/metadata",
        json={"url": "https://github.com/octocat/does-not-exist"},
    )
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert "not found" in body["error"]["message"].lower()


def test_fetch_github_metadata_private_flag_returns_404(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_github_client(
        monkeypatch,
        lambda *_args: httpx.Response(200, json={"name": "secret", "private": True}),
    )

    resp = client.post(
        "/api/v1/github/metadata",
        json={"url": "https://github.com/octocat/secret"},
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_fetch_github_metadata_rate_limit_returns_429(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_github_client(
        monkeypatch,
        lambda *_args: httpx.Response(
            403,
            headers={"X-RateLimit-Remaining": "0"},
            json={"message": "API rate limit exceeded"},
        ),
    )

    resp = client.post(
        "/api/v1/github/metadata",
        json={"url": "https://github.com/octocat/Hello-World"},
    )
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"


def test_fetch_github_metadata_timeout_returns_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raise_timeout(*_args) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    _mock_github_client(monkeypatch, raise_timeout)

    resp = client.post(
        "/api/v1/github/metadata",
        json={"url": "https://github.com/octocat/Hello-World"},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "EXTERNAL_SERVICE_UNAVAILABLE"


def test_fetch_github_metadata_upstream_500_returns_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_github_client(
        monkeypatch,
        lambda *_args: httpx.Response(500, json={"message": "Internal Error"}),
    )

    resp = client.post(
        "/api/v1/github/metadata",
        json={"url": "https://github.com/octocat/Hello-World"},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "EXTERNAL_SERVICE_UNAVAILABLE"
