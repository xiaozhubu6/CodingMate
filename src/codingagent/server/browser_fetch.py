"""Server-side page fetch + text extraction for the built-in browser.

iframes cannot read cross-origin DOM (and many sites send X-Frame-Options),
so external pages are fetched here and reduced to title + plain text with a
stdlib HTMLParser. Downloaded markup is treated as data, never executed.
"""

from __future__ import annotations

import codecs
import ipaddress
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import httpx

MAX_BYTES = 2 * 1024 * 1024
MAX_TEXT = 200_000
FETCH_TIMEOUT = 10.0

# Non-content chrome: skipped together with everything nested inside.
_SKIP_TAGS = frozenset({
    "script", "style", "noscript", "template", "svg",
    "head", "header", "footer", "nav", "aside", "form",
})
_BLOCK_TAGS = frozenset({
    "p", "div", "section", "article", "main", "br", "li", "tr",
    "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre",
    "table", "ul", "ol", "hr", "figure", "figcaption",
})


class FetchError(Exception):
    """User-facing fetch failure; the API layer maps it to HTTP 400."""


def _is_private_host(hostname: str) -> bool:
    """Loopback/RFC1918/link-local targets: env proxies cannot reach them."""
    if hostname in ("localhost",):
        return True
    try:
        return ipaddress.ip_address(hostname).is_private
    except ValueError:
        return False


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._chunks: list[str] = []
        self._skip_depth = 0
        self._in_title = False
        self._length = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self._in_title = True
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if tag in _SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:  # title lives inside <head>, which is otherwise skipped
            self.title += data
            return
        if self._skip_depth or self._length >= MAX_TEXT:
            return
        self._chunks.append(data)
        self._length += len(data)

    def text(self) -> str:
        lines: list[str] = []
        for raw in "".join(self._chunks).splitlines():
            line = " ".join(raw.split())
            if line:
                lines.append(line)
        return "\n".join(lines)[:MAX_TEXT]


async def fetch_page(raw_url: str) -> dict[str, Any]:
    """Fetch one http(s) page and return title + extracted plain text."""
    url = (raw_url or "").strip()
    try:
        parsed = urlparse(url)
    except ValueError as exc:
        raise FetchError("URL 无法解析") from exc
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise FetchError("仅支持 http/https 网址")
    # System proxies can't reach loopback/private targets (they answer 502);
    # only honor env proxy settings for public hosts.
    trust_env = not _is_private_host(parsed.hostname)
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(FETCH_TIMEOUT),
            trust_env=trust_env,
            headers={"User-Agent": "CodeMateBuiltinBrowser/0.1 (+loopback)"},
        ) as client:
            async with client.stream("GET", url) as resp:
                content_type = resp.headers.get("content-type", "")
                base = {
                    "url": url,
                    "final_url": str(resp.url),
                    "status": resp.status_code,
                    "content_type": content_type,
                }
                # Binary/JSON assets carry no extractable HTML text.
                if content_type and "html" not in content_type and "xml" not in content_type:
                    return {**base, "title": "", "text": ""}
                parser = _TextExtractor()
                # Incremental decoder keeps multibyte chars intact across chunks.
                decoder = codecs.getincrementaldecoder(
                    resp.charset_encoding or "utf-8"
                )(errors="replace")
                total = 0
                async for chunk in resp.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise FetchError("页面超过 2MB 上限，已停止抓取")
                    parser.feed(decoder.decode(chunk))
                parser.feed(decoder.decode(b"", final=True))
                parser.close()
                return {**base, "title": parser.title.strip(), "text": parser.text()}
    except FetchError:
        raise
    except httpx.HTTPError as exc:  # connect/timeout/protocol errors
        raise FetchError(f"抓取失败：{type(exc).__name__}") from exc
