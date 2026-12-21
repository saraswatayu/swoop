"""One timeout covers every attempt of a request and the waits between them."""
import random
import time

import pytest

from swoop import rpc
from swoop.exceptions import SwoopHTTPError, SwoopRateLimitError
from swoop.models import TransportConfig
from tests.factories import FakeHTTPResponse


class _Server:
    """A fake clock and client: each reply takes some seconds and has a status."""

    def __init__(self, *replies):
        self.replies, self.now, self.timeouts, self.waits = list(replies), 0.0, [], []

    def post(self, _url, *, timeout, **_kw):
        self.timeouts.append(timeout)
        seconds, status = self.replies.pop(0)
        self.now += seconds
        return FakeHTTPResponse(status, "ok")

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


@pytest.fixture
def post(monkeypatch):
    def run(server, **transport):
        monkeypatch.setattr(time, "monotonic", lambda: server.now)
        monkeypatch.setattr(time, "sleep", server.sleep)
        monkeypatch.setattr(random, "uniform", lambda *_: 0)
        return rpc._post_with_retry(
            server, "https://example.invalid/rpc", b"", {}, transport=TransportConfig(**transport)
        )

    return run


def test_retry_gets_only_the_time_that_is_left(post):
    server = _Server((2, 429), (1, 200))
    assert post(server, timeout=8).text == "ok"
    assert server.timeouts == [8, 5] and server.waits == [1]


def test_no_wait_when_a_retry_would_not_fit(post):
    server = _Server((0.75, 429))
    with pytest.raises(SwoopRateLimitError):
        post(server, timeout=2)
    assert server.waits == []


def test_repeated_429_stops_at_the_timeout(post):
    server = _Server(*[(0.2, 429)] * 9)
    with pytest.raises(SwoopRateLimitError):
        post(server, timeout=5, retries=8)
    assert server.waits == [1, 2] and server.now <= 5


def test_other_http_errors_are_not_retried(post):
    server = _Server((0.1, 503))
    with pytest.raises(SwoopHTTPError) as caught:
        post(server, timeout=5, retries=5)
    assert caught.value.status_code == 503 and len(server.timeouts) == 1


def test_wait_that_overruns_never_gives_a_negative_timeout(post):
    server = _Server((0, 429), (0, 429))
    server.sleep = lambda _seconds: setattr(server, "now", 99)
    with pytest.raises(SwoopRateLimitError):
        post(server, timeout=5, retries=1)
    assert server.timeouts == [5, 0]
