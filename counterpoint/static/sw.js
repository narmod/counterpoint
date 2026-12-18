// Counterpoint service worker: the interface opens without a network, and pages already
// seen (topics, articles read, saved articles) stay readable offline.
// Served at /sw.js by the app, which fills in the version below.
const VERSION = "__VERSION__";
const SHELL = "cp-shell-" + VERSION;
const DATA = "cp-data";
const MAX_DATA = 600;
const SHELL_FILES = [
  "./", "manifest.webmanifest", "api/languages",
  "static/app.css", "static/app.js", "static/ai.js", "static/admin.js", "static/investigate.js",
  "static/sports.js", "static/story.js", "static/blindspots.js", "static/behind.js", "static/digest.js", "static/explore.js", "static/media.js", "static/favicon.ico", "static/mascot-160.png",
  "static/icons/icon-192.png", "static/icons/icon-512.png", "static/icons/apple-touch-180.png",
];
// never kept: admin, live status, anything with side effects or secrets
const NO_STORE = /\/api\/(admin|status|refresh|ai$|ai\/|watches\/unread|reads|diet)/;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith("cp-shell-") && k !== SHELL) await caches.delete(k);
    await self.clients.claim();
  })());
});

function timeout(ms) { return new Promise((_, rej) => setTimeout(() => rej(new Error("timeout")), ms)); }

async function trim() {
  const c = await caches.open(DATA);
  const keys = await c.keys();
  for (const k of keys.slice(0, Math.max(0, keys.length - MAX_DATA))) await c.delete(k);
}

// network first; the stored copy is used when the server cannot be reached
async function networkFirst(req, cacheName, wait) {
  const cache = await caches.open(cacheName);
  try {
    const res = await Promise.race([fetch(req), timeout(wait)]);
    if (res.ok && !NO_STORE.test(new URL(req.url).pathname)) {
      await cache.delete(req);  // re-insert so the newest entries are kept by trim()
      await cache.put(req, res.clone());
      if (cacheName === DATA) trim();
    }
    return res;
  } catch (err) {
    const hit = await cache.match(req) || await caches.match(req);
    if (hit) {
      const h = new Headers(hit.headers);
      h.set("X-Counterpoint-Offline", hit.headers.get("date") || "1");
      return new Response(hit.body, { status: hit.status, statusText: hit.statusText, headers: h });
    }
    if (req.mode === "navigate") return (await caches.match("./")) || Response.error();
    return new Response(JSON.stringify({ detail: "offline" }), {
      status: 503, headers: { "Content-Type": "application/json", "X-Counterpoint-Offline": "none" } });
  }
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  const path = url.pathname;
  if (path.includes("/api/")) e.respondWith(networkFirst(req, DATA, 8000));
  else if (req.mode === "navigate") e.respondWith(networkFirst(new Request("./"), SHELL, 4000));
  else e.respondWith(networkFirst(req, SHELL, 4000));
});

// "prepare for offline": the page sends a list of API paths to fetch and keep
self.addEventListener("message", (e) => {
  if (e.data?.type !== "prefetch") return;
  e.waitUntil((async () => {
    let n = 0;
    for (const u of e.data.urls) {
      try { const r = await networkFirst(new Request(u), DATA, 30000); if (r.ok && !r.headers.get("X-Counterpoint-Offline")) n++; } catch {}
    }
    e.source?.postMessage({ type: "prefetched", n, total: e.data.urls.length });
  })());
});
