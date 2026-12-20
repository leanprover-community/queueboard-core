#!/usr/bin/env python3

"""
Every third-party script and stylesheet the dashboards load must be pinned to one exact release.

An SRI hash only holds if the bytes behind the URL never change. The dependency graph loaded
d3 from "https://d3js.org/d3.v7.min.js", which always serves the newest 7.x release: when d3 7.9.2
came out, the URL's content changed, the browser refused the script as an integrity mismatch, and
the page stopped loading. A URL that names an exact version (x.y.z) on a versioned CDN is immutable,
so its hash stays valid until someone deliberately bumps both together.
"""

import re
from html.parser import HTMLParser
from importlib.resources import files

from queueboard.dashboard import _make_html_header

# An exact x.y.z release, not part of a longer dotted run such as 1.2.3.4.
EXACT_VERSION = re.compile(r"(?<![\d.])\d+\.\d+\.\d+(?![\d.])")


class _ExternalAssetParser(HTMLParser):
    """Collect (tag, url, attrs) for every <script src> and <link href> that leaves the site."""

    def __init__(self) -> None:
        super().__init__()
        self.assets: list[tuple[str, str, dict[str, str | None]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        url = attributes.get("src") if tag == "script" else attributes.get("href") if tag == "link" else None
        if url and url.startswith(("http://", "https://", "//")):
            self.assets.append((tag, url, attributes))


def _external_assets(html: str) -> list[tuple[str, str, dict[str, str | None]]]:
    parser = _ExternalAssetParser()
    parser.feed(html)
    return parser.assets


def _pages() -> dict[str, str]:
    """Every page that ships to gh-pages with its own <head>: the static files and the generated header."""
    pages = {"dashboard.py header": _make_html_header()}
    for entry in files("queueboard").joinpath("static").iterdir():
        if entry.name.endswith(".html"):
            pages[f"static/{entry.name}"] = entry.read_text(encoding="utf-8")
    return pages


def check_asset(tag: str, url: str, attributes: dict[str, str | None]) -> list[str]:
    """Return the problems with one external asset; an empty list means it is pinned properly."""
    problems = []
    if not attributes.get("integrity"):
        problems.append(f"<{tag}> {url} has no integrity attribute")
    if attributes.get("crossorigin") is None:
        problems.append(f"<{tag}> {url} has no crossorigin attribute, so its integrity cannot be checked")
    if not EXACT_VERSION.search(url):
        problems.append(f"<{tag}> {url} does not name an exact x.y.z version, so its content can change under the hash")
    return problems


def test_check_asset_rejects_floating_urls() -> None:
    pinned = {"integrity": "sha384-x", "crossorigin": "anonymous"}
    # The URL that broke the dependency graph, and the same mistake on other CDNs.
    assert check_asset("script", "https://d3js.org/d3.v7.min.js", pinned)
    assert check_asset("script", "https://cdn.jsdelivr.net/npm/d3@7/dist/d3.min.js", pinned)
    assert check_asset("script", "https://cdn.jsdelivr.net/npm/d3@7.9/dist/d3.min.js", pinned)
    assert check_asset("script", "https://cdn.jsdelivr.net/npm/d3/dist/d3.min.js", pinned)
    # Exact releases pass.
    assert not check_asset("script", "https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js", pinned)
    assert not check_asset("script", "https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js", pinned)
    assert not check_asset("link", "https://cdn.datatables.net/2.1.8/css/dataTables.dataTables.css", pinned)
    # A pinned URL without SRI, or with SRI but no CORS mode, is still flagged.
    assert check_asset("script", "https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js", {"crossorigin": "anonymous"})
    assert check_asset("script", "https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js", {"integrity": "sha384-x"})


def test_parser_finds_external_assets_only() -> None:
    html = """<head>
    <script src="https://cdn.example.com/lib/1.2.3/lib.js"
        integrity="sha384-x" crossorigin="anonymous"></script>
    <link rel="stylesheet" href="style.css">
    <script src="queueboard.js"></script>
    <script>var inline = true;</script>
    </head>"""
    assets = _external_assets(html)
    assert [(tag, url) for tag, url, _ in assets] == [("script", "https://cdn.example.com/lib/1.2.3/lib.js")]


def test_every_external_asset_is_pinned() -> None:
    pages = _pages()
    # Guard the test itself: if the static pages stop being found, it would pass vacuously.
    assert "static/dependency_dashboard.html" in pages
    problems = [
        f"{page}: {problem}"
        for page, html in pages.items()
        for tag, url, attributes in _external_assets(html)
        for problem in check_asset(tag, url, attributes)
    ]
    assert not problems, "\n".join(problems)


if __name__ == "__main__":
    test_check_asset_rejects_floating_urls()
    test_parser_finds_external_assets_only()
    test_every_external_asset_is_pinned()
    print("test_cdn_pins: all checks passed")
