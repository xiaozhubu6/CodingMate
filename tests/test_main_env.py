from __future__ import annotations

import os

from codingagent.__main__ import _sanitize_proxy_env


def test_strips_ipv6_keeps_ipv4_and_hosts(monkeypatch) -> None:
    monkeypatch.setenv("NO_PROXY", "localhost,.localhost,127.0.0.1,127.0.0.0/8,[::1],::1")
    monkeypatch.setenv("no_proxy", "[::1],example.com")
    _sanitize_proxy_env()
    assert os.environ["NO_PROXY"] == "localhost,.localhost,127.0.0.1,127.0.0.0/8"
    assert os.environ["no_proxy"] == "example.com"


def test_missing_and_empty(monkeypatch) -> None:
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.setenv("no_proxy", "")
    _sanitize_proxy_env()
    assert "NO_PROXY" not in os.environ
    assert os.environ["no_proxy"] == ""


def test_all_ipv6_becomes_empty(monkeypatch) -> None:
    monkeypatch.setenv("NO_PROXY", "[::1],::1")
    _sanitize_proxy_env()
    assert os.environ["NO_PROXY"] == ""