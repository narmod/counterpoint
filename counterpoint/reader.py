"""Reader mode: show an article inside the app.

The page is fetched from the NAS, like a browser would, and its main text is extracted with
trafilatura (Apache 2.0, no AI). Only what the site serves publicly is shown: for a paywalled
article that is usually the first paragraphs, and the reader is sent to the site for the rest.
The text is returned as a list of plain blocks (paragraph, heading, quote, list item, image),
never as HTML, so nothing from the page can run inside the app.
"""
from __future__ import annotations

import asyncio
import logging
from urllib.parse import urljoin, urlparse

import httpx

log = logging.getLogger(__name__)

BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0 Safari/537.36")
PAYWALL_HINTS = ("réservé aux abonnés", "reserve aux abonnes", "article réservé", "abonnez-vous pour lire",
                 "pour lire la suite", "lire la suite de l'article", "subscribe to continue", "subscribers only",
                 "this article is for subscribers", "déjà abonné", "il vous reste", "la suite est réservée")
SHORT_TEXT = 900   # characters: below this, the article is probably cut by a paywall


class Unsupported(Exception):
    pass


def _text(el) -> str:
    return " ".join("".join(el.itertext()).split())


def _blocks(xml: str, base_url: str) -> list[dict]:
    from lxml import etree

    root = etree.fromstring(xml.encode("utf-8"), parser=etree.XMLParser(recover=True))
    main = root.find("main")
    if main is None:
        main = root
    out: list[dict] = []
    for el in main.iter():
        tag = el.tag if isinstance(el.tag, str) else ""
        if tag == "p":
            # paragraphs inside list items or quotes are handled by their parent
            if el.getparent() is not None and el.getparent().tag in ("item", "quote", "cell"):
                continue
            txt = _text(el)
            if txt:
                out.append({"t": "p", "text": txt})
        elif tag == "head":
            txt = _text(el)
            if txt:
                out.append({"t": "h", "text": txt})
        elif tag == "quote":
            txt = _text(el)
            if txt:
                out.append({"t": "quote", "text": txt})
        elif tag == "item":
            txt = _text(el)
            if txt:
                out.append({"t": "li", "text": txt})
        elif tag == "graphic":
            src = el.get("src") or ""
            if src and not src.startswith("data:"):
                src = urljoin(base_url, src)
                if src.startswith(("http://", "https://")):
                    out.append({"t": "img", "src": src, "alt": el.get("alt") or el.get("title") or ""})
    # drop consecutive duplicates (captions repeated as paragraphs, etc.)
    clean: list[dict] = []
    for b in out:
        if clean and clean[-1] == b:
            continue
        clean.append(b)
    return clean


def extract(html: str, url: str) -> dict:
    import trafilatura

    xml = trafilatura.extract(html, url=url, output_format="xml", include_images=True, include_formatting=True,
                              include_links=False, include_tables=False, include_comments=False,
                              favor_recall=True, with_metadata=True)
    meta = trafilatura.extract_metadata(html, default_url=url)
    blocks = _blocks(xml, url) if xml else []
    text = " ".join(b["text"] for b in blocks if "text" in b)
    lower = html.lower()
    hinted = any(h in lower for h in PAYWALL_HINTS)
    return {
        "url": url,
        "title": getattr(meta, "title", None),
        "author": getattr(meta, "author", None),
        "date": getattr(meta, "date", None),
        "sitename": getattr(meta, "sitename", None),
        "image": getattr(meta, "image", None),
        "blocks": blocks,
        "words": len(text.split()),
        # the page itself says the rest is for subscribers
        "partial": bool(blocks) and hinted and len(text) < 4 * SHORT_TEXT,
        "chars": len(text),
        "empty": not blocks,
    }


async def read(url: str) -> dict:
    host = urlparse(url).netloc
    if host.endswith("news.google.com"):
        # Google News links only redirect with JavaScript: open them on the site.
        raise Unsupported("google news link")
    headers = {"User-Agent": BROWSER_UA, "Accept": "text/html,application/xhtml+xml",
               "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"}
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0), follow_redirects=True,
                                 headers=headers) as client:
        r = await client.get(url)
    if r.status_code >= 400:
        return {"url": url, "error": f"HTTP {r.status_code}", "blocks": [], "empty": True}
    if "html" not in r.headers.get("content-type", "html"):
        raise Unsupported(r.headers.get("content-type"))
    return await asyncio.to_thread(extract, r.text, str(r.url))
