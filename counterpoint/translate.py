"""Machine translation, so the foreign press reads in the interface language.

The engine is a setting (admin page):
- "libretranslate": a LibreTranslate server (open source, runs next to Counterpoint, nothing leaves home).
  This is the default: http://libretranslate:5000, the service of the docker-compose file.
- "deepl": DeepL API with your own key (free plan: 500,000 characters a month).
- "microsoft": Microsoft Translator with your own key (free tier: 2 million characters a month).
- "google": the free Google Translate endpoint used by browsers. No key, unofficial: may stop working.
- "none": no translation.

Translations are cached in the database, so a title is translated only once.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time

import httpx

log = logging.getLogger(__name__)
ENGINES = ("libretranslate", "deepl", "microsoft", "google", "none")
DEFAULT_URL = os.environ.get("COUNTERPOINT_TRANSLATE_URL", "http://libretranslate:5000")
DEFAULTS = {"engine": "libretranslate", "url": DEFAULT_URL, "key": "", "region": ""}
BATCH = 25


class TranslationError(Exception):
    pass


def _key(text: str, source: str, target: str) -> str:
    return hashlib.sha1(f"{source}|{target}|{text}".encode()).hexdigest()


class Translator:
    def __init__(self, db, settings_getter):
        self.db = db
        self._settings = settings_getter
        self.db.execute("CREATE TABLE IF NOT EXISTS translations (k TEXT PRIMARY KEY, text TEXT, ts REAL)")
        self._lock = asyncio.Lock()
        self.last_error: str | None = None

    @property
    def config(self) -> dict:
        return {**DEFAULTS, **(self._settings().get("translator") or {})}

    @property
    def enabled(self) -> bool:
        return self.config["engine"] != "none"

    async def translate(self, texts: list[str], target: str, source: str | None = None) -> list[str | None]:
        """Translate texts into target. None where a text is already in target or could not be translated.

        source: language code if known (faster, better), else detected by the engine.
        """
        out: list[str | None] = [None] * len(texts)
        if not self.enabled or not texts:
            return out
        src = (source or "auto").split("-")[0].lower()
        if src == target:
            return out
        todo: dict[str, list[int]] = {}
        for i, text in enumerate(texts):
            text = (text or "").strip()
            if not text:
                continue
            k = _key(text, src, target)
            row = self.db.query("SELECT text FROM translations WHERE k=?", (k,))
            if row:
                out[i] = row[0]["text"] or None
            else:
                todo.setdefault(text, []).append(i)
        pending = list(todo)
        for start in range(0, len(pending), BATCH):
            chunk = pending[start:start + BATCH]
            try:
                async with self._lock:   # one request at a time: a small server translates on one core
                    done = await self._call(chunk, src, target)
                self.last_error = None
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"[:300]
                log.warning("translation failed (%s): %s", self.config["engine"], self.last_error)
                if isinstance(exc, TranslationError) and "HTTP 400" in str(exc):
                    continue   # e.g. a language this engine does not know: try the other texts
                break
            now = time.time()
            rows = []
            for text, tr in zip(chunk, done):
                tr = (tr or "").strip()
                same = tr.casefold() == text.casefold()
                rows.append((_key(text, src, target), "" if same else tr, now))
                for i in todo[text]:
                    out[i] = None if same or not tr else tr
            self.db.executemany("INSERT OR REPLACE INTO translations(k, text, ts) VALUES(?,?,?)", rows)
        return out

    async def _call(self, texts: list[str], source: str, target: str) -> list[str]:
        cfg = self.config
        engine = cfg["engine"]
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=10.0)) as client:
            if engine == "libretranslate":
                body = {"q": texts, "source": source, "target": target, "format": "text"}
                if cfg.get("key"):
                    body["api_key"] = cfg["key"]
                r = await client.post(cfg["url"].rstrip("/") + "/translate", json=body)
                if r.status_code >= 400:
                    raise TranslationError(f"HTTP {r.status_code} {r.text[:120]}")
                res = r.json().get("translatedText")
                return res if isinstance(res, list) else [res]
            if engine == "deepl":
                key = cfg.get("key") or ""
                host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
                data = {"text": texts, "target_lang": target.upper()}
                if source != "auto":
                    data["source_lang"] = source.upper()
                r = await client.post(f"https://{host}/v2/translate", json=data,
                                      headers={"Authorization": f"DeepL-Auth-Key {key}"})
                if r.status_code >= 400:
                    raise TranslationError(f"HTTP {r.status_code}")
                return [x["text"] for x in r.json()["translations"]]
            if engine == "microsoft":
                params = {"api-version": "3.0", "to": target}
                if source != "auto":
                    params["from"] = source
                headers = {"Ocp-Apim-Subscription-Key": cfg.get("key") or ""}
                if cfg.get("region"):
                    headers["Ocp-Apim-Subscription-Region"] = cfg["region"]
                r = await client.post("https://api.cognitive.microsofttranslator.com/translate", params=params,
                                      json=[{"text": x} for x in texts], headers=headers)
                if r.status_code >= 400:
                    raise TranslationError(f"HTTP {r.status_code}")
                return [x["translations"][0]["text"] for x in r.json()]
            if engine == "google":
                out = []
                for text in texts:
                    r = await client.get("https://translate.googleapis.com/translate_a/single",
                                         params={"client": "gtx", "sl": source, "tl": target, "dt": "t", "q": text})
                    if r.status_code >= 400:
                        raise TranslationError(f"HTTP {r.status_code}")
                    out.append("".join(part[0] for part in r.json()[0] if part and part[0]))
                return out
        raise TranslationError(f"unknown engine {engine}")

    async def check(self) -> dict:
        """Translate a test sentence: tells the admin page whether the engine answers."""
        try:
            started = time.time()
            res = await self._call(["The government announced new measures on Tuesday."], "en", "fr")
            return {"ok": True, "sample": res[0], "seconds": round(time.time() - started, 1)}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
