"""WebFetch: fetch a public URL and return readable text."""

from __future__ import annotations

import ipaddress
import os
import socket
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema, truncate

MAX_BYTES = 2_000_000


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.SKIP:
            self._skip_depth += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self._skip_depth:
            self._skip_depth -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data.strip()
        elif not self._skip_depth:
            self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        lines = [line.strip() for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


def _is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
        ):
            return False
    return True


class WebFetchTool(BaseTool):
    name = "WebFetch"
    read_only = True
    description = "抓取一个公开网址并把 HTML 转成可读文本。"
    input_schema = schema(
        {"url": {"type": "string", "description": "http 或 https 网址"}}, ["url"]
    )

    def validate(self, args: dict[str, Any]) -> str | None:
        parsed = urlparse(str(args.get("url", "")))
        if parsed.scheme not in ("http", "https"):
            return "只支持 http/https"
        if not parsed.hostname:
            return "网址缺少主机名"
        if not _is_public_host(parsed.hostname):
            return "拒绝访问内网或本地地址"
        return None

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        url = str(args["url"])
        try:
            with httpx.Client(
                follow_redirects=True, timeout=30.0, headers={"User-Agent": "codingagent/0.1"}
            ) as client:
                with client.stream("GET", url) as response:
                    if response.status_code >= 400:
                        return ToolResult(
                            f"HTTP {response.status_code}：{url}", is_error=True
                        )
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in response.iter_bytes():
                        chunks.append(chunk)
                        total += len(chunk)
                        if total >= MAX_BYTES or ctx.stopped():
                            break
                    content_type = response.headers.get("content-type", "")
        except httpx.HTTPError as exc:
            return ToolResult(f"抓取失败：{exc}", is_error=True)

        raw = b"".join(chunks).decode("utf-8", "replace")
        if "html" in content_type.lower():
            parser = _TextExtractor()
            parser.feed(raw)
            body = parser.text()
            header = f"# {parser.title}\n{url}\n\n" if parser.title else f"{url}\n\n"
        else:
            header = f"{url}\n\n"
            body = raw
        return ToolResult(truncate(header + body) or "页面没有可读文本")


DDG_ENDPOINT = "https://html.duckduckgo.com/html/"


class _DdgParser(HTMLParser):
    """Extract result titles/links/snippets from DuckDuckGo's HTML results."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._in_title = False
        self._in_snippet = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        data = dict(attrs)
        classes = (data.get("class") or "").split()
        if "result__a" in classes:
            self.results.append({"title": "", "url": _clean_ddg_url(data.get("href") or ""), "snippet": ""})
            self._in_title = True
            self._buf = []
        elif "result__snippet" in classes and self.results:
            self._in_snippet = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag != "a":
            return
        text = " ".join("".join(self._buf).split())
        if self._in_title and self.results:
            self.results[-1]["title"] = text
            self._in_title = False
        elif self._in_snippet and self.results:
            self.results[-1]["snippet"] = text
            self._in_snippet = False
        self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_title or self._in_snippet:
            self._buf.append(data)


def _clean_ddg_url(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if parsed.netloc.endswith("duckduckgo.com") and parsed.query:
        target = parse_qs(parsed.query).get("uddg")
        if target:
            return unquote(target[0])
    return href


def parse_ddg_results(html: str) -> list[dict[str, str]]:
    parser = _DdgParser()
    parser.feed(html)
    return parser.results


class WebSearchTool(BaseTool):
    name = "WebSearch"
    read_only = True
    description = (
        "搜索网页。优先使用 TAVILY_API_KEY（若配置），否则使用 DuckDuckGo HTML 结果。"
    )
    input_schema = schema(
        {
            "query": {"type": "string"},
            "max_results": {"type": "integer", "description": "1-10，默认 5"},
        },
        ["query"],
    )

    def validate(self, args: dict[str, Any]) -> str | None:
        if not str(args.get("query", "")).strip():
            return "query 不能为空"
        return None

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        query = str(args["query"]).strip()
        limit = max(1, min(int(args.get("max_results") or 5), 10))

        tavily_key = os.environ.get("TAVILY_API_KEY")
        if tavily_key:
            try:
                response = httpx.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": tavily_key,
                        "query": query,
                        "max_results": limit,
                        "search_depth": "basic",
                    },
                    timeout=30.0,
                )
                response.raise_for_status()
                results = response.json().get("results") or []
                hits = [
                    {
                        "title": item.get("title", ""),
                        "url": item.get("url", ""),
                        "snippet": item.get("content", ""),
                    }
                    for item in results[:limit]
                ]
            except (httpx.HTTPError, ValueError) as exc:
                return ToolResult(f"Tavily 搜索失败：{exc}", is_error=True)
        else:
            try:
                response = httpx.get(
                    DDG_ENDPOINT,
                    params={"q": query},
                    timeout=30.0,
                    headers={"User-Agent": "codingagent/0.1"},
                    follow_redirects=True,
                )
                response.raise_for_status()
            except httpx.HTTPError as exc:
                return ToolResult(f"搜索失败：{exc}", is_error=True)
            hits = parse_ddg_results(response.text)[:limit]

        if not hits:
            return ToolResult("没有搜索结果")
        lines = []
        for index, hit in enumerate(hits, 1):
            lines.append(f"{index}. {hit['title']}\n   {hit['url']}")
            if hit["snippet"]:
                lines.append(f"   {hit['snippet']}")
        return ToolResult(truncate("\n".join(lines)))
