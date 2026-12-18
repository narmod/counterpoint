"""Reader mode: show an article inside the app.

The page is fetched from the NAS, like a browser would, and its main text is extracted with
trafilatura (Apache 2.0, no AI). Only what the site serves publicly is shown: for a paywalled
article that is usually the first paragraphs, and the reader is sent to the site for the rest.
The text is returned as a list of plain blocks (paragraph, heading, quote, list item, image),
never as HTML, so nothing from the page can run inside the app.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
from urllib.parse import urljoin, urlparse

import httpx

log = logging.getLogger(__name__)

BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0 Safari/537.36")
PAYWALL_HINTS = ("réservé aux abonnés", "reserve aux abonnes", "article réservé", "abonnez-vous pour lire",
                 "pour lire la suite", "lire la suite de l'article", "subscribe to continue", "subscribers only",
                 "this article is for subscribers", "déjà abonné", "il vous reste", "la suite est réservée")
VERSION = 2       # bump when extraction changes, so cached texts are redone
SHORT_TEXT = 900   # characters: below this, the article is probably cut by a paywall
# Bits of pages that are not the article: consent banners, sign-up forms, app prompts, newsletters.
JUNK = ("cookie", "javascript", "j'accepte", "j’accepte", "newsletter", "responsable de traitement",
        "responsable du traitement", "ce contenu est bloqué", "lire dans l'application", "ajoutez-nous",
        "données personnelles", "mot de passe", "adresse e-mail", "adresse email", "je souhaite recevoir",
        "consentement", "traceurs", "technologies similaires", "abonnez-vous à notre", "s'inscrire à la",
        "accept all", "we use cookies", "sign up for", "privacy policy", "politique de confidentialité",
        "téléchargez l'application", "partager sur", "share this", "publicité")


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


def _fold(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in t if c.isalnum() or c == " ").strip()


def _clean(blocks: list[dict], title: str | None) -> list[dict]:
    # 1. everything before the headline is page furniture (menus, forms, banners)
    if title:
        ft = _fold(title)[:60]
        for i, b in enumerate(blocks[:15]):
            if b["t"] in ("h", "p") and ft and _fold(b.get("text", ""))[:60] == ft:
                blocks = blocks[i + 1:]
                break
    out = []
    for b in blocks:
        text = b.get("text", "")
        low = text.lower()
        if b["t"] != "img" and any(j in low for j in JUNK) and len(text) < 600:
            continue
        # form labels and buttons: two or three words without a sentence ending
        if b["t"] in ("p", "li") and len(text.split()) <= 3 and not text.rstrip().endswith((".", "!", "?", "»", '"')):
            continue
        out.append(b)
    return out


def _run(html: str, url: str, recall: bool) -> str | None:
    import trafilatura
    return trafilatura.extract(html, url=url, output_format="xml", include_images=True, include_formatting=True,
                               include_links=False, include_tables=False, include_comments=False,
                               favor_recall=recall, favor_precision=not recall, with_metadata=True)


def extract(html: str, url: str, title: str | None = None) -> dict:
    import trafilatura

    meta = trafilatura.extract_metadata(html, default_url=url)
    title = title or getattr(meta, "title", None)
    blocks = []
    for recall in (False, True):   # precise first; if that finds almost nothing, try harder
        xml = _run(html, url, recall)
        blocks = _clean(_blocks(xml, url), title) if xml else []
        if sum(len(b.get("text", "")) for b in blocks) >= 400:
            break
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
        "v": VERSION,
        "empty": not blocks,
    }


class Blocked(Exception):
    """Address on the home network: the reader only opens public web pages."""


async def _check_public(request: httpx.Request) -> None:
    host = request.url.host
    if request.url.scheme not in ("http", "https") or not host:
        raise Blocked(str(request.url))
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, None)
    except socket.gaierror as exc:
        raise httpx.ConnectError(str(exc), request=request)
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            raise Blocked(host)


async def read(url: str, title: str | None = None, public_only: bool = False) -> dict:
    """public_only: for any address typed or found by a search (not from our own feeds), refuse
    private and local addresses, also after redirects, so the reader cannot be used to probe the home network."""
    host = urlparse(url).netloc
    if host.endswith("news.google.com"):
        # Google News links only redirect with JavaScript: open them on the site.
        raise Unsupported("google news link")
    headers = {"User-Agent": BROWSER_UA, "Accept": "text/html,application/xhtml+xml",
               "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"}
    hooks = {"request": [_check_public]} if public_only else {}
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0), follow_redirects=True,
                                 headers=headers, event_hooks=hooks) as client:
        r = await client.get(url)
    if r.status_code >= 400:
        return {"url": url, "error": f"HTTP {r.status_code}", "blocks": [], "empty": True}
    if "html" not in r.headers.get("content-type", "html"):
        raise Unsupported(r.headers.get("content-type"))
    return await asyncio.to_thread(extract, r.text, str(r.url), title)
