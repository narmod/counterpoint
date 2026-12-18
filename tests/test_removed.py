import asyncio
import os
import tempfile
import time

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

import httpx  # noqa: E402

from counterpoint import app as appmod, removed as rm  # noqa: E402

engine = appmod.engine


def test_verdict():
    u = "https://site.fr/politique/2026/12/18/un-article-long"
    assert rm.verdict(u, 404, u) == "gone" and rm.verdict(u, 451, u) == "legal"
    assert rm.verdict(u, 200, "https://site.fr/") == "home"
    assert rm.verdict(u, 200, u) is None and rm.verdict(u, 403, u) is None and rm.verdict(u, 0, "") is None
    assert rm.verdict(u, 200, "https://site.fr/politique/2026/12/18/un-article-long-maj") is None


def test_removed_needs_two_failures(monkeypatch):
    sm = engine.source_map()
    sid = next(s for s, v in sm.items() if v.get("enabled"))
    old = time.time() - 7 * 3600
    engine._store([{"guid": "rm-1", "url": "https://gone.example/a/article-retire", "title": "Article retiré Xyzzor",
                    "summary": "s", "image": None, "author": None, "published": old},
                   {"guid": "rm-2", "url": "https://ok.example/a/article-reste", "title": "Article qui reste Xyzzor",
                    "summary": "s", "image": None, "author": None, "published": old}], sm[sid], {"url": "x"}, {})

    def handler(req: httpx.Request):
        if "wayback" in str(req.url):
            return httpx.Response(200, json={"archived_snapshots": {"closest": {"available": True, "url": "https://web.archive.org/x"}}})
        return httpx.Response(404 if "gone" in req.url.host else 200)

    real = httpx.AsyncClient
    monkeypatch.setattr(rm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), follow_redirects=True))
    r = engine.removed
    asyncio.run(r.check())
    assert not r.list()["results"]                       # one failure is not enough
    engine.db.execute("UPDATE url_checks SET next=0, suspect_at=suspect_at-7200")
    asyncio.run(r.check())
    res = r.list()["results"]
    assert [x["title"] for x in res] == ["Article retiré Xyzzor"] and res[0]["wayback"] == "https://web.archive.org/x"
    aid = res[0]["article_id"]
    assert aid in r.ids()
