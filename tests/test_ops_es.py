from __future__ import annotations

import httpx
import pytest

from codingagent.app.ops import es as es_mod
from codingagent.app.ops.es import EsSession
from codingagent.app.ops.store import ConnectionProfile


def make_session(handler) -> EsSession:
    profile = ConnectionProfile(id="t", kind="es", name="test", host="es.local")
    session = EsSession(profile)
    session._client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://es.local:9200"
    )
    return session


def test_health_and_indices() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/_cluster/health":
            return httpx.Response(200, json={"status": "green", "cluster_name": "c1", "number_of_nodes": 3, "active_shards": 10})
        assert request.url.path == "/_cat/indices"
        return httpx.Response(200, json=[
            {"index": "logs", "health": "green", "status": "open", "docs.count": "5", "store.size": "1kb"},
            {"index": "app", "health": "yellow", "status": "open", "docs.count": "2", "store.size": "2kb"},
        ])

    session = make_session(handler)
    assert session.health()["status"] == "green"
    rows = session.indices()
    assert [r["index"] for r in rows] == ["app", "logs"]
    session.close()


def test_search_wraps_query_and_full_body() -> None:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"took": 3, "hits": {"total": {"value": 1}, "hits": [{"_id": "1", "_score": 1.0, "_source": {"a": 1}}]}})

    session = make_session(handler)
    result = session.search("logs", '{"match": {"msg": "hi"}}', size=5)
    assert bodies[-1] == {"query": {"match": {"msg": "hi"}}, "size": 5}
    assert result["total"] == 1 and result["hits"][0]["id"] == "1"
    session.search("logs", '{"query": {"term": {"x": 1}}, "sort": [{"x": "desc"}]}')
    assert bodies[-1]["sort"] == [{"x": "desc"}]
    session.search("logs", "")
    assert bodies[-1]["query"] == {"match_all": {}}
    session.close()


def test_search_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "bad query"})

    session = make_session(handler)
    with pytest.raises(RuntimeError, match="查询不是合法 JSON"):
        session.search("logs", "{oops")
    with pytest.raises(RuntimeError, match="400"):
        session.search("logs", '{"match_all": {}}')
    session.close()


def test_connect_uses_url_and_api_key(monkeypatch) -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("Authorization")
        captured["host"] = request.url.host
        return httpx.Response(200, json={"status": "green"})

    real_client = httpx.Client

    def factory(**kwargs):
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(es_mod.httpx, "Client", factory)
    profile = ConnectionProfile(
        id="t", kind="es", name="remote",
        extra={"url": "https://secure.example.com", "api_key": "KEY"},
    )
    session = EsSession(profile)
    session.connect()
    assert captured["auth"] == "ApiKey KEY"
    assert captured["host"] == "secure.example.com"
    assert session.connected
    session.close()
    assert not session.connected