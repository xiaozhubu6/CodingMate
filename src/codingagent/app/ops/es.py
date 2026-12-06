"""Elasticsearch 会话：httpx REST 客户端（集群健康、索引、查询、文档）。"""

from __future__ import annotations

import json
from urllib.parse import quote

import httpx

from codingagent.app import ops
from codingagent.app.ops.store import ConnectionProfile

TIMEOUT = 15
SEARCH_SIZE = 20
MAX_SIZE = 200
ALL_INDEX_ALIASES = {"*", "_all", "*:*", ""}


def _index_path(index: str) -> str:
    name = (index or "").strip()
    if name in ALL_INDEX_ALIASES:
        raise RuntimeError("请指定具体索引（或前缀通配），不允许全集群扫描")
    if any(ch.isspace() for ch in name) or "/" in name or len(name) > 255:
        raise RuntimeError(f"非法索引名：{name!r}")
    return quote(name, safe="*,")


class EsSession:
    def __init__(self, profile: ConnectionProfile):
        self.profile = profile
        self._client: httpx.Client | None = None

    @property
    def connected(self) -> bool:
        return self._client is not None

    @property
    def base_url(self) -> str:
        url = str(self.profile.extra.get("url") or "").strip()
        if url:
            return url.rstrip("/")
        return f"http://{self.profile.host}:{self.profile.effective_port}"

    def connect(self) -> None:
        headers = {}
        api_key = str(self.profile.extra.get("api_key") or "").strip()
        if api_key:
            headers["Authorization"] = f"ApiKey {api_key}"
        auth = (
            (self.profile.username, self.profile.password)
            if self.profile.username and not api_key
            else None
        )
        self._client = httpx.Client(
            base_url=self.base_url,
            auth=auth,
            headers=headers,
            timeout=TIMEOUT,
            verify=bool(self.profile.extra.get("verify_tls", True)),
        )
        try:
            self.health()
        except Exception:
            self.close()
            raise
        ops.track(self)

    def _request(self, method: str, path: str, **kwargs) -> dict:
        if self._client is None:
            raise RuntimeError("ES 未连接")
        try:
            response = self._client.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:500]
            raise RuntimeError(f"ES 返回 {exc.response.status_code}：{detail}") from exc
        except httpx.HTTPError as exc:
            raise RuntimeError(f"ES 请求失败：{exc}") from exc

    def health(self) -> dict:
        data = self._request("GET", "/_cluster/health")
        return {
            "status": data.get("status", "?"),
            "cluster": data.get("cluster_name", "?"),
            "nodes": data.get("number_of_nodes", "?"),
            "shards": data.get("active_shards", "?"),
        }

    def indices(self) -> list[dict]:
        data = self._request("GET", "/_cat/indices", params={"format": "json"})
        rows = [
            {
                "index": item.get("index", ""),
                "health": item.get("health", "?"),
                "status": item.get("status", "?"),
                "docs": item.get("docs.count", "0"),
                "size": item.get("store.size", "?"),
            }
            for item in data
        ]
        return sorted(rows, key=lambda r: r["index"])

    def search(self, index: str, query_text: str = "", size: int = SEARCH_SIZE) -> dict:
        limit = max(1, min(int(size or SEARCH_SIZE), MAX_SIZE))
        text = (query_text or "").strip()
        if not text:
            body: dict = {"query": {"match_all": {}}, "size": limit}
        else:
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"查询不是合法 JSON：{exc}") from exc
            if not isinstance(parsed, dict):
                raise RuntimeError("查询必须是 JSON 对象")
            if "query" in parsed:
                body = parsed
            else:
                body = {"query": parsed}
            # 请求体里的 size 不能突破上限
            body["size"] = max(1, min(int(body.get("size") or limit), limit))
        data = self._request(
            "POST", f"/{_index_path(index)}/_search", json=body
        )
        hits = data.get("hits", {})
        total = hits.get("total", {})
        return {
            "total": total.get("value", 0) if isinstance(total, dict) else total,
            "took_ms": data.get("took", 0),
            "hits": [
                {
                    "id": hit.get("_id", ""),
                    "score": hit.get("_score"),
                    "source": hit.get("_source", {}),
                }
                for hit in hits.get("hits", [])
            ],
        }

    def get_doc(self, index: str, doc_id: str) -> dict:
        return self._request(
            "GET", f"/{_index_path(index)}/_doc/{quote(doc_id, safe='')}"
        )

    def close(self) -> None:
        ops.untrack(self)
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None