from collections.abc import Generator
from html import unescape
from ipaddress import ip_address
import re
import socket
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, OpenerDirector, Request, build_opener
from xml.etree import ElementTree

from dify_plugin import Tool
from dify_plugin.entities.tool import ToolInvokeMessage


MAX_FEED_BYTES = 2 * 1024 * 1024
REQUEST_TIMEOUT_SECONDS = 15
USER_AGENT = "dify-rss-reader-plugin/0.0.1"


class RssReaderError(ValueError):
    pass


class NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RssReaderError("Feed redirects are not allowed.")


def _get_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _parse_limit(value: Any) -> int:
    if value in (None, ""):
        return 30
    try:
        limit = int(value)
    except (TypeError, ValueError) as exc:
        raise RssReaderError("limit must be a number.") from exc
    if limit < 1:
        raise RssReaderError("limit must be greater than 0.")
    return min(limit, 50)


def _parse_bool(value: Any, default: bool) -> bool:
    if value in (None, ""):
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n"}:
        return False
    return default


def _validate_public_feed_url(feed_url: str) -> str:
    if not feed_url:
        raise RssReaderError("feed_url is required.")

    parsed = urlparse(feed_url)
    if parsed.scheme not in {"http", "https"}:
        raise RssReaderError("feed_url must use http or https.")
    if not parsed.hostname:
        raise RssReaderError("feed_url must include a hostname.")

    hostname = parsed.hostname
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise RssReaderError("feed_url includes an invalid port.") from exc
    try:
        addresses = socket.getaddrinfo(
            hostname,
            port,
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise RssReaderError(f"Unable to resolve feed hostname: {hostname}") from exc

    for address in addresses:
        host = address[4][0]
        try:
            resolved_ip = ip_address(host)
        except ValueError:
            continue
        if (
            resolved_ip.is_private
            or resolved_ip.is_loopback
            or resolved_ip.is_link_local
            or resolved_ip.is_multicast
            or resolved_ip.is_reserved
            or resolved_ip.is_unspecified
        ):
            raise RssReaderError("feed_url resolves to a private or local network address.")

    return feed_url


def _safe_opener() -> OpenerDirector:
    return build_opener(NoRedirectHandler)


def _fetch_feed(feed_url: str) -> bytes:
    request = Request(
        feed_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        },
    )
    try:
        with _safe_opener().open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            content = response.read(MAX_FEED_BYTES + 1)
    except HTTPError as exc:
        raise RssReaderError(f"Feed request returned HTTP {exc.code}.") from exc
    except URLError as exc:
        raise RssReaderError(f"Feed request failed: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RssReaderError("Feed request timed out.") from exc

    if len(content) > MAX_FEED_BYTES:
        raise RssReaderError("Feed response is too large.")
    if not content:
        raise RssReaderError("Feed response is empty.")
    return content


def _strip_namespace(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _children_by_name(element: ElementTree.Element, name: str) -> list[ElementTree.Element]:
    return [child for child in list(element) if _strip_namespace(child.tag) == name]


def _first_child(element: ElementTree.Element, names: list[str]) -> ElementTree.Element | None:
    for name in names:
        children = _children_by_name(element, name)
        if children:
            return children[0]
    return None


def _element_text(element: ElementTree.Element | None) -> str:
    if element is None:
        return ""
    text = "".join(element.itertext()).strip()
    text = unescape(text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _element_attr(element: ElementTree.Element | None, name: str) -> str:
    if element is None:
        return ""
    return _get_text(element.attrib.get(name))


def _atom_link(entry: ElementTree.Element) -> str:
    links = _children_by_name(entry, "link")
    for link in links:
        rel = link.attrib.get("rel", "alternate")
        href = _get_text(link.attrib.get("href"))
        if href and rel == "alternate":
            return href
    for link in links:
        href = _get_text(link.attrib.get("href"))
        if href:
            return href
    return ""


def _categories(element: ElementTree.Element) -> list[str]:
    values: list[str] = []
    for child in list(element):
        name = _strip_namespace(child.tag)
        if name == "category":
            value = _element_attr(child, "term") or _element_text(child)
            if value:
                values.append(value)
    return values


def _author(element: ElementTree.Element) -> str:
    author = _first_child(element, ["author", "creator"])
    if author is None:
        return ""
    name = _first_child(author, ["name"])
    return _element_text(name) or _element_text(author)


def _feed_type(root: ElementTree.Element) -> str:
    root_name = _strip_namespace(root.tag).lower()
    if root_name == "rss":
        return "rss"
    if root_name == "feed":
        return "atom"
    if root_name == "rdf":
        return "rdf"
    raise RssReaderError("Unsupported feed format. Expected RSS or Atom.")


def _rss_channel(root: ElementTree.Element) -> ElementTree.Element:
    channel = _first_child(root, ["channel"])
    return channel if channel is not None else root


def _parse_rss(root: ElementTree.Element, limit: int, include_summary: bool) -> dict[str, Any]:
    channel = _rss_channel(root)
    items = _children_by_name(channel, "item")
    if not items:
        items = _children_by_name(root, "item")

    articles = []
    for item in items[:limit]:
        article = {
            "title": _element_text(_first_child(item, ["title"])),
            "link": _element_text(_first_child(item, ["link"])),
            "published": _element_text(_first_child(item, ["pubDate", "date", "published", "updated"])),
            "author": _author(item),
            "id": _element_text(_first_child(item, ["guid", "id"])),
            "categories": _categories(item),
        }
        if include_summary:
            article["summary"] = _element_text(_first_child(item, ["description", "summary", "encoded"]))
        articles.append(article)

    return {
        "feed": {
            "type": "rss",
            "title": _element_text(_first_child(channel, ["title"])),
            "link": _element_text(_first_child(channel, ["link"])),
            "description": _element_text(_first_child(channel, ["description", "subtitle"])),
            "updated": _element_text(_first_child(channel, ["lastBuildDate", "pubDate", "updated"])),
        },
        "articles": articles,
    }


def _parse_atom(root: ElementTree.Element, limit: int, include_summary: bool) -> dict[str, Any]:
    entries = _children_by_name(root, "entry")
    articles = []
    for entry in entries[:limit]:
        article = {
            "title": _element_text(_first_child(entry, ["title"])),
            "link": _atom_link(entry),
            "published": _element_text(_first_child(entry, ["published", "updated", "created"])),
            "author": _author(entry),
            "id": _element_text(_first_child(entry, ["id"])),
            "categories": _categories(entry),
        }
        if include_summary:
            article["summary"] = _element_text(_first_child(entry, ["summary", "content"]))
        articles.append(article)

    return {
        "feed": {
            "type": "atom",
            "title": _element_text(_first_child(root, ["title"])),
            "link": _atom_link(root),
            "description": _element_text(_first_child(root, ["subtitle"])),
            "updated": _element_text(_first_child(root, ["updated"])),
        },
        "articles": articles,
    }


def parse_feed(content: bytes, limit: int, include_summary: bool) -> dict[str, Any]:
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as exc:
        raise RssReaderError("Feed XML could not be parsed.") from exc

    kind = _feed_type(root)
    if kind == "atom":
        return _parse_atom(root, limit, include_summary)
    return _parse_rss(root, limit, include_summary)


def fetch_and_parse_feed(feed_url: str, limit: int, include_summary: bool) -> dict[str, Any]:
    validated_url = _validate_public_feed_url(feed_url)
    content = _fetch_feed(validated_url)
    return parse_feed(content, limit, include_summary)


class RssReaderTool(Tool):
    def _invoke(self, tool_parameters: dict[str, Any]) -> Generator[ToolInvokeMessage]:
        try:
            feed_url = _get_text(tool_parameters.get("feed_url"))
            limit = _parse_limit(tool_parameters.get("limit"))
            include_summary = _parse_bool(tool_parameters.get("include_summary"), True)
            result = fetch_and_parse_feed(feed_url, limit, include_summary)
        except RssReaderError as exc:
            yield self.create_json_message(
                {
                    "ok": False,
                    "error": str(exc),
                }
            )
            return

        articles = result["articles"]
        yield self.create_variable_message("articles", articles)
        yield self.create_json_message({"articles": articles})
