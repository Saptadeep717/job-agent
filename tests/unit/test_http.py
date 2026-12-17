"""Retries with backoff for idempotent GETs (no network: httpx.MockTransport)."""

from collections.abc import Callable

import httpx
import pytest

from job_agent.sources.http import backoff_delay, get_json, retry_after_s


def _client(responses: list[httpx.Response | Exception]) -> tuple[httpx.Client, list[str]]:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        nxt = responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    return httpx.Client(transport=httpx.MockTransport(handler)), calls


def _sleeps() -> tuple[list[float], Callable[[float], None]]:
    waited: list[float] = []
    return waited, waited.append


def test_retries_temporary_errors_then_succeeds() -> None:
    client, calls = _client(
        [httpx.Response(503), httpx.Response(429), httpx.Response(200, json=[1])]
    )
    waited, sleep = _sleeps()
    assert get_json(client, "https://api.example/jobs", sleep=sleep) == [1]
    assert len(calls) == 3
    assert len(waited) == 2


def test_honours_retry_after_but_caps_it() -> None:
    client, _ = _client(
        [httpx.Response(429, headers={"Retry-After": "120"}), httpx.Response(200, json={})]
    )
    waited, sleep = _sleeps()
    get_json(client, "https://api.example/jobs", sleep=sleep, cap_s=8)
    assert waited == [8]  # 120 s asked, capped at 8 s


def test_does_not_retry_client_errors() -> None:
    client, calls = _client([httpx.Response(404)])
    waited, sleep = _sleeps()
    with pytest.raises(httpx.HTTPStatusError):
        get_json(client, "https://api.example/missing", sleep=sleep)
    assert len(calls) == 1
    assert waited == []


def test_gives_up_after_the_last_attempt() -> None:
    client, calls = _client([httpx.Response(503), httpx.Response(503), httpx.Response(503)])
    with pytest.raises(httpx.HTTPStatusError):
        get_json(client, "https://api.example/jobs", attempts=3, sleep=lambda _s: None)
    assert len(calls) == 3


def test_retries_timeouts() -> None:
    client, calls = _client([httpx.ReadTimeout("slow"), httpx.Response(200, json={"ok": True})])
    assert get_json(client, "https://api.example/jobs", sleep=lambda _s: None) == {"ok": True}
    assert len(calls) == 2


def test_backoff_is_exponential_jittered_and_capped() -> None:
    assert backoff_delay(0, 1, 8, rng=lambda: 1.0) == 1
    assert backoff_delay(2, 1, 8, rng=lambda: 1.0) == 4
    assert backoff_delay(10, 1, 8, rng=lambda: 1.0) == 8  # capped
    assert backoff_delay(3, 1, 8, rng=lambda: 0.0) == 0  # full jitter


def test_retry_after_parsing() -> None:
    assert retry_after_s(httpx.Response(429, headers={"Retry-After": "3"}), 8) == 3
    assert retry_after_s(httpx.Response(429, headers={"Retry-After": "soon"}), 8) is None
    assert retry_after_s(httpx.Response(429), 8) is None
