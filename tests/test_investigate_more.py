import asyncio
import json
import os
import tempfile
import time
from datetime import datetime, timezone

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

import httpx  # noqa: E402

from counterpoint import app as appmod, searx  # noqa: E402
from counterpoint.investigate import Investigation, clean_params  # noqa: E402

engine = appmod.engine


def test_searx_settings_written(tmp_path):
    p = searx.ensure_settings(tmp_path)
    text = p.read_text()
    assert "- json" in text and "secret_key" in text and "{key}" not in text
    assert searx.ensure_settings(tmp_path).read_text() == text   # kept as is the second time


def _inv():
    return Investigation(engine, appmod.translator, clean_params({"all": "Grumvald écluses", "searx": True}))


def test_search_searx_parses_results():
    now = datetime.now(timezone.utc).isoformat()

    def handler(req: httpx.Request):
        assert req.url.params["format"] == "json"
        if req.url.params["categories"] != "news" or req.url.params["pageno"] != "1":
            return httpx.Response(200, json={"results": []})
        return httpx.Response(200, json={"results": [
            {"url": "https://exemple.org/a", "title": "Grumvald : les écluses rouvrent", "content": "…",
             "publishedDate": now, "engines": ["bing news", "qwant news"]},
            {"url": "https://exemple.org/old", "title": "Grumvald écluses", "publishedDate": "2001-01-01T00:00:00"},
        ]})

    inv = _inv()

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            await inv.search_searx(c)
    asyncio.run(go())
    assert [i["url"] for i in inv.items] == ["https://exemple.org/a"]
    assert inv.items[0]["via"] == "bing news, qwant news" and inv.steps[0]["status"] == "done"


def test_search_searx_unreachable_is_an_error_step():
    def handler(req):
        raise httpx.ConnectError("no route")
    inv = _inv()

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            await inv.search_searx(c)
    asyncio.run(go())
    assert inv.steps[0]["status"] == "error" and inv.steps[0]["error"] == "unreachable" and not inv.items


def test_search_outlets_reads_wordpress_feeds():
    rss = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>
      <item><title>Grumvald : les écluses en question</title><link>https://site/a</link>
      <pubDate>{time.strftime('%a, %d %b %Y %H:%M:%S +0000', time.gmtime())}</pubDate><description>d</description></item>
    </channel></rss>"""
    first = {}

    def handler(req: httpx.Request):
        if "feed=rss2" in str(req.url) and not first:
            first["url"] = str(req.url)
            return httpx.Response(200, text=rss, headers={"content-type": "application/rss+xml"})
        return httpx.Response(404)
    inv = _inv()

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            await inv.search_outlets(c)
    asyncio.run(go())
    assert len(inv.items) == 1 and inv.items[0]["source_id"] and inv.steps[0]["outlets"] == 1
    assert "s=Grumvald" in first["url"]


def test_search_social_kept_apart():
    now = datetime.now(timezone.utc)
    iso = now.isoformat().replace("+00:00", "Z")

    def handler(req: httpx.Request):
        h = req.url.host
        if h == "public.api.bsky.app":
            return httpx.Response(200, json={"posts": [{"uri": "at://did/app.bsky.feed.post/abc", "author": {"handle": "x.bsky.social"},
                                                        "record": {"text": "Grumvald : les écluses fermées ce matin", "createdAt": iso}}]})
        if h == "hn.algolia.com":
            return httpx.Response(200, json={"hits": [{"objectID": "1", "title": "Grumvald locks", "author": "a",
                                                       "created_at_i": int(now.timestamp())}]})
        if h == "mastodon.social":
            return httpx.Response(200, json=[{"url": "https://mastodon.social/@a/1", "content": "<p>#Grumvald écluses</p>",
                                              "account": {"acct": "a"}, "created_at": iso}])
        return httpx.Response(403)
    inv = _inv()

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            await inv.search_social(c)
    asyncio.run(go())
    st = inv.steps[0]
    assert st["status"] == "done" and st["networks"]["Bluesky"] == 1 and st["networks"]["Mastodon"] == 1
    assert "Reddit" in st["errors"]
    inv.classify()
    assert all(i["group"] == "social" for i in inv.items) and inv.items[0]["url"].startswith("https://")


def test_trim_and_refine():
    from counterpoint import investigate as iv
    inv = Investigation(engine, appmod.translator, clean_params({"all": "Grumvald", "date_from": "2026-09-01"}))
    now = time.time()
    for i in range(900):
        inv.add({"url": f"https://x/{i}", "title": f"Grumvald {i}", "summary": "", "published": now - i * 3600,
                 "source_id": None, "source_name": "x", "social": "Bluesky" if i % 3 == 0 else None}, "searx")
    dropped = inv.trim()
    assert len(inv.items) == 600 + iv.MAX_SOCIAL and dropped == 150
    assert sum(1 for i in inv.items if i.get("social")) == iv.MAX_SOCIAL
    inv.classify()
    summary = inv.summary()
    r = inv.refine(summary, [], dropped)
    assert r["total"] == 750 and r["trimmed"] == 150 and r["periods"]
