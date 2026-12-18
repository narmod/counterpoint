"""Download and parse RSS / Atom feeds, and find the feed of any website."""
from __future__ import annotations

import asyncio
import calendar
import hashlib
import logging
import re
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, urlunparse, parse_qsl, urlencode

import feedparser
import httpx

from .text import clean_html

log = logging.getLogger(__name__)
USER_AGENT = "Counterpoint/0.1 (+https://github.com/narmod/counterpoint) news reader"
TRACKING = ("utm_", "xtor", "at_", "fbclid", "gclid", "ns_", "mc_")


def normalise_url(url: str) -> str:
    p = urlparse(url)
    query = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(TRACKING)]
    return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip("/"), "", urlencode(query), ""))


def _entry_time(entry) -> float | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        t = entry.get(key)
        if t:
            return float(calendar.timegm(t))
    return None


def _entry_image(entry) -> str | None:
    for key in ("media_content", "media_thumbnail"):
        for m in entry.get(key) or []:
            if m.get("url") and (m.get("medium") in (None, "image") or "image" in (m.get("type") or "image")):
                return m["url"]
    for link in entry.get("links") or []:
        if link.get("rel") == "enclosure" and (link.get("type") or "").startswith("image"):
            return link.get("href")
    match = re.search(r'<img[^>]+src="([^"]+)"', entry.get("summary") or "")
    return match.group(1) if match else None


def parse_feed(content: bytes, feed_url: str, max_summary: int = 600) -> tuple[dict, list[dict]]:
    parsed = feedparser.parse(content)
    now = time.time()
    google = "news.google.com" in feed_url
    items = []
    for e in parsed.entries:
        link = e.get("link")
        title = clean_html(e.get("title"))
        if not link or not title:
            continue
        link = urljoin(feed_url, link)
        summary = clean_html(e.get("summary") or e.get("description") or "")
        outlet = None
        if google and " - " in title:
            # Google News titles end with " - Outlet"; its summary only repeats title and outlet.
            head, _, outlet = title.rpartition(" - ")
            title = head.strip() or title
            summary = ""
        if summary.startswith(title):
            summary = summary[len(title):].strip(" -–:")
        if len(summary) > max_summary:
            summary = summary[:max_summary].rsplit(" ", 1)[0] + "…"
        published = _entry_time(e) or now
        guid = e.get("id") or link
        items.append({
            "guid": hashlib.sha1(normalise_url(guid if guid.startswith("http") else link).encode()).hexdigest(),
            "url": link,
            "title": title,
            "summary": summary,
            "image": _entry_image(e),
            "author": clean_html(e.get("author")) or None,
            "published": min(published, now),
            "source_name": outlet,
            # Google News also says where the article comes from (<source url="https://outlet">)
            "source_url": (e.get("source") or {}).get("href") if google else None,
        })
    meta = {"title": clean_html(parsed.feed.get("title")), "lang": (parsed.feed.get("language") or "")[:2] or None,
            "bozo": bool(parsed.bozo and not parsed.entries)}
    return meta, items


async def fetch_feed(client: httpx.AsyncClient, url: str, etag: str | None = None,
                     modified: str | None = None) -> dict:
    headers = {}
    if etag:
        headers["If-None-Match"] = etag
    if modified:
        headers["If-Modified-Since"] = modified
    try:
        r = await client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        return {"url": url, "error": f"{type(exc).__name__}: {exc}"}
    if r.status_code == 304:
        return {"url": url, "not_modified": True}
    if r.status_code >= 400:
        out = {"url": url, "error": f"HTTP {r.status_code}", "status": r.status_code}
        ra = r.headers.get("retry-after", "")
        if ra.isdigit():
            out["retry_after"] = int(ra)
        return out
    meta, items = await asyncio.to_thread(parse_feed, r.content, str(r.url))
    if meta["bozo"]:
        return {"url": url, "error": "not a valid RSS/Atom feed"}
    return {"url": url, "items": items, "meta": meta,
            "etag": r.headers.get("etag"), "modified": r.headers.get("last-modified")}


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0), follow_redirects=True,
                             headers={"User-Agent": USER_AGENT,
                                      "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"},
                             limits=httpx.Limits(max_connections=8))


PER_HOST = 2          # at most this many requests at once to one site
HOST_GAP = 1.0        # seconds between two requests to the same site


async def fetch_many(feeds: list[dict], state: dict[str, dict]) -> list[dict]:
    """Fetch the feeds, 8 at a time overall but gently per site: 2 at once at most and a pause between two
    requests to the same site, so that a site with many feeds (Google News…) is not hammered."""
    async with make_client() as client:
        sem = asyncio.Semaphore(8)
        hosts: dict[str, asyncio.Semaphore] = {}
        last: dict[str, float] = {}

        async def one(f):
            host = urlparse(f["url"]).hostname or ""
            hsem = hosts.setdefault(host, asyncio.Semaphore(PER_HOST))
            async with hsem, sem:
                gap = last.get(host, 0) + HOST_GAP - time.monotonic()
                last[host] = time.monotonic() + max(0, gap)
                if gap > 0:
                    await asyncio.sleep(gap)
                s = state.get(f["url"], {})
                res = await fetch_feed(client, f["url"], s.get("etag"), s.get("modified"))
                res["feed"] = f
                return res

        return await asyncio.gather(*(one(f) for f in feeds))


# -- feed discovery -------------------------------------------------------------------
class _LinkFinder(HTMLParser):
    def __init__(self):
        super().__init__()
        self.feeds: list[dict] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and "alternate" in (a.get("rel") or "").lower() and a.get("href"):
            if any(t in (a.get("type") or "") for t in ("rss", "atom", "xml")):
                self.feeds.append({"url": a["href"], "title": a.get("title") or ""})
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


COMMON_PATHS = ["/feed", "/rss", "/rss.xml", "/feed.xml", "/atom.xml", "/index.xml", "/feed/", "/rss/",
                "/spip.php?page=backend"]


async def discover(url: str) -> dict:
    """Return {"site_title", "feeds": [{"url", "title", "items"}]} for a website or a feed URL."""
    if not urlparse(url).scheme:
        url = "https://" + url
    async with make_client() as client:
        try:
            r = await client.get(url)
        except httpx.HTTPError as exc:
            return {"error": str(exc), "feeds": []}
        ctype = r.headers.get("content-type", "")
        if "xml" in ctype or "rss" in ctype or r.content.lstrip()[:5] in (b"<?xml", b"<rss ", b"<feed"):
            meta, items = parse_feed(r.content, str(r.url))
            if items:
                return {"site_title": meta["title"], "feeds": [{"url": str(r.url), "title": meta["title"],
                                                                 "items": len(items), "lang": meta["lang"]}]}
        finder = _LinkFinder()
        try:
            finder.feed(r.text)
        except Exception:
            pass
        candidates = [{"url": urljoin(str(r.url), f["url"]), "title": f["title"]} for f in finder.feeds]
        if not candidates:
            base = f"{urlparse(str(r.url)).scheme}://{urlparse(str(r.url)).netloc}"
            candidates = [{"url": base + p, "title": ""} for p in COMMON_PATHS]
        found, seen = [], set()
        for c in candidates[:12]:
            if c["url"] in seen:
                continue
            seen.add(c["url"])
            res = await fetch_feed(client, c["url"])
            if res.get("items"):
                found.append({"url": c["url"], "title": c["title"] or res["meta"]["title"],
                              "items": len(res["items"]), "lang": res["meta"]["lang"]})
        return {"site_title": finder.title.strip(), "feeds": found}
