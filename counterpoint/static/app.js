// Counterpoint web interface. No framework, no build step: easy to read, easy to host.
const API = "api/";
export const state = {
  lang: "en", t: {}, settings: {}, sources: [], sourceMap: {},
  zone: localStorage.getItem("cp.zone") || "all",
  theme: localStorage.getItem("cp.theme") || "",
};
const ZONES = ["all", "around", "department", "region", "national", "international"];
const THEMES = ["politics", "geopolitics", "economy", "health", "tech", "science", "environment",
  "society", "crime", "sport", "culture"];

// ---------- helpers ----------
export const $ = (sel, root = document) => root.querySelector(sel);
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? esc(u) : "#");
export function t(key, vars = {}) {
  let s = state.t[key] ?? key;
  for (const [k, v] of Object.entries(vars)) s = s.replace(`{${k}}`, v);
  return s;
}
export async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" }, ...opts,
    body: opts.body && typeof opts.body !== "string" ? JSON.stringify(opts.body) : opts.body,
  });
  if (!opts.method || opts.method === "GET") offlineCopy(res.headers.get("X-Counterpoint-Offline"));
  if (res.status === 503 && res.headers.get("X-Counterpoint-Offline")) throw new Error(t("pwa.notStored"));
  if (!res.ok) throw new Error((await res.text()) || res.statusText);
  return res.json();
}
// banner shown while the pages come from the copy kept on the phone
function offlineCopy(flag) {
  const bar = document.getElementById("offline");
  if (!bar) return;
  if (!flag && navigator.onLine) { bar.hidden = true; return; }
  const when = flag && flag !== "1" && flag !== "none" ? new Date(flag) : null;
  bar.textContent = when && !isNaN(when)
    ? t("pwa.offlineSince", { when: when.toLocaleString(state.lang, { weekday: "short", hour: "2-digit", minute: "2-digit" }) })
    : t("pwa.offline");
  bar.hidden = false;
}
window.addEventListener("offline", () => offlineCopy("1"));
window.addEventListener("online", () => offlineCopy(null));
export function ago(ts) {
  const s = Date.now() / 1000 - ts;
  if (s < 90) return t("time.now");
  if (s < 3600) return t("time.min", { n: Math.round(s / 60) });
  if (s < 86400) return t("time.hour", { n: Math.round(s / 3600) });
  return t("time.day", { n: Math.round(s / 86400) });
}
export function toast(msg) {
  const el = document.createElement("div");
  el.className = "toast"; el.textContent = msg; document.body.append(el);
  setTimeout(() => el.remove(), 2200);
}
export const countryName = (code) => {
  try { return new Intl.DisplayNames([state.lang], { type: "region" }).of(code); } catch { return code; }
};
const zoneLabel = (z) => {
  const h = state.settings.home;
  if (z === "department" && h?.dept_name) return h.dept_name;
  if (z === "region" && h?.region_name) return h.region_name;
  if (z === "national") return countryName(state.settings.country || "FR");
  return t("zone." + z);
};

// ---------- i18n ----------
async function loadLang(lang) {
  state.lang = lang;
  state.t = await api("i18n/" + lang);
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
  const now = new Date();
  $("#today-date").textContent = new Intl.DateTimeFormat(lang, { weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(now);
  $("#edition").textContent = t(now.getHours() < 13 ? "ear.morning" : "ear.evening");
}

// ---------- filters ----------
function renderFilters() {
  const hasHome = !!state.settings.home;
  $("#zones").innerHTML = ZONES.filter((z) => hasHome || !["around", "department", "region"].includes(z))
    .map((z) => `<button class="chip" data-zone="${z}" aria-pressed="${state.zone === z}">${esc(zoneLabel(z))}</button>`).join("");
  $("#themes").innerHTML = [["", t("theme.all")], ...THEMES.map((x) => [x, t("theme." + x)])]
    .map(([v, l]) => `<button class="chip" data-theme="${v}" aria-pressed="${state.theme === v}">${esc(l)}</button>`).join("");
  const zone = state.zone !== "all", theme = !!state.theme;
  $("#dd-zone").innerHTML = `📍 <b>${esc(zoneLabel(state.zone))}</b> ▾`;
  $("#dd-zone").classList.toggle("on", zone);
  $("#dd-theme").innerHTML = `🗂 <b>${esc(theme ? t("theme." + state.theme) : t("theme.all"))}</b> ▾`;
  $("#dd-theme").classList.toggle("on", theme);
  const sec = $("#sections");
  sec.setAttribute("aria-label", t("sec.label"));
  sec.innerHTML = [["", t("sec.front")], ...THEMES.map((x) => [x, t("theme." + x)])]
    .map(([v, l]) => `<button type="button" data-theme="${v}" class="${state.theme === v ? "active" : ""}">${esc(l)}</button>`).join("");
  sec.querySelector(".active")?.scrollIntoView({ block: "nearest", inline: "center" });
  const n = zone + theme;
  $("#filter-btn").innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M7 12h10M10 18h4"/></svg> ${esc(t("filters.button"))}${n ? ` · ${n}` : ""}`;
}
const panel = () => $("#filter-panel");
function openPanel(show) {
  panel().hidden = !show;
  document.body.classList.toggle("panel-open", show);
}
document.addEventListener("click", (e) => {
  const z = e.target.closest("[data-zone]");
  const th = e.target.closest("[data-theme]");
  if (z) { state.zone = z.dataset.zone; localStorage.setItem("cp.zone", state.zone); renderFilters(); route(); }
  if (th) { state.theme = th.dataset.theme; localStorage.setItem("cp.theme", state.theme); renderFilters(); route(); }
  if ((z || th) && !matchMedia("(max-width: 760px)").matches) openPanel(false);
  if (e.target.closest("[data-open], #filter-btn")) { openPanel(panel().hidden); return; }
  if (e.target.closest("#fp-close")) { openPanel(false); return; }
  if (!panel().hidden && !e.target.closest("#filter-panel")) openPanel(false);
  // "More" menu (computer) and sheet (phone)
  const mb = e.target.closest("#more-btn");
  const menu = $("#more-menu");
  if (mb) { menu.hidden = !menu.hidden; mb.setAttribute("aria-expanded", String(!menu.hidden)); return; }
  if (!menu.hidden && !e.target.closest("#more-menu")) { menu.hidden = true; $("#more-btn").setAttribute("aria-expanded", "false"); }
  if (e.target.closest("#tab-more")) { $("#more-sheet").hidden = false; return; }
  if (e.target.closest("[data-close-sheet]") || e.target.id === "more-sheet" || e.target.closest("#more-sheet a")) $("#more-sheet").hidden = true;
  if (e.target.closest("#more-menu a")) menu.hidden = true;
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  openPanel(false); $("#more-menu").hidden = true; $("#more-sheet").hidden = true;
});
// ---------- sections: go from one section to the next, like turning the pages of a newspaper ----------
const SECTION_PAGES = ["today", "latest", "summary"];
const onSectionPage = () => SECTION_PAGES.includes((location.hash.replace(/^#\/?/, "").split("/")[0]) || "today");
const sectionList = () => ["", ...THEMES];
function nextSection(d) {
  const list = sectionList();
  const i = Math.max(0, list.indexOf(state.theme));
  return list[(i + d + list.length) % list.length];
}
function goSection(theme) {
  state.theme = theme; localStorage.setItem("cp.theme", theme);
  renderFilters(); route();
}
function sectionPager(view) {
  const name = (x) => x ? t("theme." + x) : t("sec.front");
  const prev = nextSection(-1), next = nextSection(1);
  if (state.theme === "sport") view.insertAdjacentHTML("afterbegin", `<p class="sec-sport"><a href="#/sports">${esc(t("sec.sports"))} →</a></p>`);
  view.insertAdjacentHTML("beforeend", `<nav class="sec-pager">
    <button type="button" data-theme="${prev}">‹ ${esc(name(prev))}</button>
    <span class="meta">${esc(t("sec.hint"))}</span>
    <button type="button" data-theme="${next}">${esc(name(next))} ›</button></nav>`);
}
let touch = null;
document.addEventListener("touchstart", (e) => {
  touch = null;
  if (e.touches.length !== 1 || !onSectionPage() || e.target.closest("input, textarea, select, .table-wrap, .sections, .sheet, .filter-panel, dialog")) return;
  touch = { x: e.touches[0].clientX, y: e.touches[0].clientY, t: Date.now() };
}, { passive: true });
document.addEventListener("touchend", (e) => {
  if (!touch) return;
  const dx = e.changedTouches[0].clientX - touch.x, dy = e.changedTouches[0].clientY - touch.y;
  const ok = Math.abs(dx) > 80 && Math.abs(dy) < 50 && Date.now() - touch.t < 700;
  touch = null;
  if (ok) goSection(nextSection(dx < 0 ? 1 : -1));
}, { passive: true });
document.addEventListener("keydown", (e) => {
  if (!["ArrowLeft", "ArrowRight"].includes(e.key) || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
  if (e.target.closest("input, textarea, select, [contenteditable]") || document.querySelector("dialog[open]") || !onSectionPage()) return;
  goSection(nextSection(e.key === "ArrowRight" ? 1 : -1));
});

const filterQuery = () => {
  const p = new URLSearchParams();
  if (state.zone !== "all") p.set("zone", state.zone);
  if (state.theme) p.set("theme", state.theme);
  return p.toString();
};

// ---------- components ----------
const readerOn = () => localStorage.getItem("cp.reader") !== "0";
// Link to an article: inside the app (reader mode) or straight to the site.
function articleLink(a, text) {
  if (readerOn() && a.id && !/news\.google\.com/.test(a.url || "")) return `<a href="#/read/${a.id}">${text}</a>`;
  return `<a href="${safeUrl(a.url)}" target="_blank" rel="noopener" ${a.id ? `data-aid="${a.id}"` : ""}>${text}</a>`;
}
// "My news diet": an article opened on its site counts as read (the reader mode records its own)
document.addEventListener("click", (e) => {
  const l = e.target.closest("a[data-aid]");
  if (l) navigator.sendBeacon?.(API + "reads/" + l.dataset.aid + "?how=site");
});
export const stars = (n) => n ? `<span class="trust" title="${esc(t("trust.title", { n }))}">${"★".repeat(n)}</span>` : "";
export function scoreBadge(src) {
  const ind = src?.independence;
  if (!ind) return "";
  const cls = ind.score >= 65 ? "s-high" : ind.score >= 40 ? "s-mid" : "s-low";
  return `<button class="score ${cls} ${ind.confidence === "low" ? "est" : ""}" data-score="${esc(src.id)}"
    title="${esc(t("score.title"))}">${ind.score}</button>`;
}
function articleCard(a, { image = true } = {}) {
  const src = state.sourceMap[a.source_id] || { name: a.source_name || "Google News" };
  const img = image && a.image ? `<img src="${safeUrl(a.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : "";
  const place = a.commune ? `<span class="place">📍 ${esc(a.commune)}${a.distance_km != null ? ` · ${a.distance_km} km` : ""}</span>` : "";
  return `<article class="article ${img ? "with-img" : ""}">
    <div class="src"><span class="camp-dot ${esc(a.camp)}"></span><b>${src.id ? `<a class="src-link" href="#/source/${esc(src.id)}">${esc(src.name)}</a>` : esc(src.name)}</b>${scoreBadge(src)}${stars(src.trust)}
      ${a.paywall === "full" ? `<span class="lock">${esc(t("article.paywall"))}</span>` : ""}
      <span class="meta">${ago(a.published)}</span></div>
    <h4>${articleLink(a, esc(a.title))}</h4>
    ${a.summary ? `<p>${esc(a.summary.length > 260 ? a.summary.slice(0, 257) + "…" : a.summary)}</p>` : ""}
    ${marks(a)}
    <div class="row">${place}<span></span><button class="star" data-fav="${a.id}" aria-pressed="${!!a.favorite}"
      title="${esc(t("article.save"))}">${a.favorite ? "★" : "☆"}</button></div>
    ${img}
  </article>`;
}
// the longest words of a headline: enough to find the same story in the archives
const archiveWords = (title) => [...new Set((title || "").match(/[\p{L}\p{N}]{5,}/gu) || [])]
  .sort((a, b) => b.length - a.length).slice(0, 3).join(" ");
// what "Behind the news" knows about this article: agency credit, reprint of an earlier text, changed headline
function marks(a) {
  const out = [];
  const c = a.copy;
  if (c?.copy_of) out.push(`<a class="mark copy" href="#/behind/copies" title="${esc(t("mark.copy.help", { n: Math.round((c.similarity || 0) * 100) }))}">≈ ${esc(t("mark.copy", { s: c.copy_of }))}</a>`);
  else if (c?.reprinted) out.push(`<a class="mark reprinted" href="#/behind/copies">${esc(t("mark.reprinted", { n: c.reprinted }))}</a>`);
  const wire = a.wire || c?.wire;
  if (wire) out.push(`<span class="mark wire">${esc(t("mark.wire", { w: wire }))}</span>`);
  if (a.removed) out.push(`<a class="mark removed" href="#/removed">${esc(t("mark.removed"))}</a>`);
  if (a.headline_changed) out.push(`<a class="mark changed" href="#/source/${esc(a.source_id)}">${esc(t("mark.changed"))}</a>`);
  return out.length ? `<div class="marks">${out.join("")}</div>` : "";
}
function balance(tp) {
  const total = tp.mainstream_count + tp.independent_count || 1;
  const m = (100 * tp.mainstream_count) / total;
  return `<div class="balance" aria-hidden="true"><span class="m" style="width:${m}%"></span><span class="i" style="width:${100 - m}%"></span></div>
    <div class="balance-legend"><span class="m">${esc(t("camp.mainstream.short"))} · ${tp.mainstream_count}</span>
    <span class="i">${tp.independent_count} · ${esc(t("camp.independent.short"))}</span></div>`;
}
function preview(tp) {
  const col = (camp) => `<div class="pv ${camp}"><div class="pv-h">${esc(t("camp." + camp))}</div>
    ${(tp.preview?.[camp] || []).map((a) => articleLink(a, `<b>${esc(a.source_name)}</b> ${esc(a.title)}`)).join("")
      || `<span class="meta">${esc(t("topic.none"))}</span>`}</div>`;
  return `<div class="preview">${col("mainstream")}${col("independent")}</div>`;
}
function storyBlock(tp, lead = false) {
  const first = tp.digest?.summary?.[0]?.text;
  const themes = (tp.themes || []).map((x) => t("theme." + x)).join(" · ");
  const tag = lead ? "h2" : "h3";
  return `<div class="${lead ? "lead" : "story"}">
    <div class="kicker">${esc(lead ? t("today.lead") : themes || t("topic.sources", { n: tp.source_count }))}</div>
    <${tag}><a href="#/topic/${tp.id}">${esc(tp.title)}</a></${tag}>
    ${first && lead ? `<p class="standfirst">${esc(first)}</p>` : first ? `<p>${esc(first)}</p>` : ""}
    ${lead ? preview(tp) : ""}
    ${balance(tp)}
    <div class="meta">${esc(t("topic.sources", { n: tp.source_count }))} · ${esc(t("topic.articles", { n: tp.article_count }))} · ${ago(tp.last_ts)}</div>
    <a class="compare-link" href="#/topic/${tp.id}">${esc(t("topic.open"))} →</a>
  </div>`;
}
const loading = () => `<div class="skeleton" style="width:60%"></div><div class="skeleton"></div><div class="skeleton" style="width:80%"></div>`;

// ---------- views ----------
async function viewToday(el) {
  const topics = await api("topics?limit=25&" + filterQuery());
  if (!topics.length) { el.innerHTML = `<p class="empty">${esc(t("today.empty"))}</p>`; return; }
  const [lead, ...rest] = topics;
  el.innerHTML = `<div id="ai-brief"></div><h2 class="section-title">${esc(t("today.title"))}<small>${esc(zoneLabel(state.zone))}${state.theme ? " · " + esc(t("theme." + state.theme)) : ""}</small></h2>
    <div class="front">${storyBlock(lead, true)}<div class="side">${rest.slice(0, 3).map((x) => storyBlock(x)).join("")}</div></div>
    <div class="columns">${rest.slice(3).map((x) => storyBlock(x)).join("")}</div>`;
  if (!state.zone && !state.theme) import("./ai.js").then((m) => m.aiBox($("#ai-brief"), "brief", "brief"));
}

async function viewTopic(el, id) {
  const tp = await api("topics/" + id);
  const d = tp.digest || {};
  const sumItems = (d.summary || []).map((s) => {
    const src = state.sourceMap[s.source_id] || { name: "Google News" };
    return `<li>${esc(s.text)}<a class="cite ${esc(s.camp)}" href="#a${s.article_id}">${esc(src.name)}</a></li>`;
  }).join("");
  const words = d.camp_words || {};
  el.innerHTML = `
    <div class="topic-head"><a class="back" href="#/">← ${esc(t("topic.back"))}</a>
      <div class="kicker" style="margin-top:12px">${esc((tp.themes || []).map((x) => t("theme." + x)).join(" · "))}</div>
      <h1>${esc(tp.title)}</h1>
      <div class="meta">${esc(t("topic.sources", { n: tp.source_count }))} · ${esc(t("topic.articles", { n: tp.article_count }))} · ${ago(tp.last_ts)}</div>
      <div style="max-width:420px">${balance(tp)}</div>
      <div id="follow" class="follow"></div>
      <p class="meta"><a href="#/archive/${new URLSearchParams({ q: archiveWords(tp.title) }).toString()}">${esc(t("arc.topic"))} →</a>
        · <a href="#" id="share-img">${esc(t("ex.sh.button"))}</a></p></div>
    <div class="digest">
      <div><h4>${esc(t("topic.summary"))}</h4><ol>${sumItems}</ol><p class="note">${esc(t("topic.summary.note"))}</p></div>
      <div>
        ${d.shared?.names?.length ? `<h4>${esc(t("topic.shared"))}</h4><div class="tags">${d.shared.names.map((n) => `<span class="tag">${esc(n)}</span>`).join("")}</div>` : ""}
        ${d.shared?.figures?.length ? `<h4>${esc(t("topic.figures"))}</h4><div class="tags">${d.shared.figures.map((n) => `<span class="tag">${esc(n)}</span>`).join("")}</div>` : ""}
        ${(words.mainstream?.length || words.independent?.length) ? `<h4>${esc(t("topic.words"))}</h4>
          <div class="meta">${esc(t("topic.words.mainstream"))}</div><div class="tags">${(words.mainstream || []).map((w) => `<span class="tag m">${esc(w)}</span>`).join("")}</div>
          <div class="meta">${esc(t("topic.words.independent"))}</div><div class="tags">${(words.independent || []).map((w) => `<span class="tag i">${esc(w)}</span>`).join("")}</div>` : ""}
      </div>
    </div>
    <div id="ai-topic"></div>
    <div class="sides" id="sides" style="--cols:2">
      <section class="side-col mainstream"><h3>${esc(t("camp.mainstream"))}</h3>
        ${tp.mainstream.map((a) => `<div id="a${a.id}">${articleCard(a)}</div>`).join("") || `<p class="empty">${esc(t("topic.none"))}</p>`}</section>
      <section class="side-col independent"><h3>${esc(t("camp.independent"))}</h3>
        ${tp.independent.map((a) => `<div id="a${a.id}">${articleCard(a)}</div>`).join("") || `<p class="empty">${esc(t("topic.none"))}</p>`}</section>
    </div>
    ${tp.silent_sources?.length ? `<p class="silent">${esc(t("topic.silent"))} : ${tp.silent_sources.map(esc).join(", ")}</p>` : ""}`;
  loadAbroad(id);
  import("./ai.js").then((m) => m.aiBox($("#ai-topic"), "topic", "topics/" + id));
  $("#share-img", el)?.addEventListener("click", async (e) => { e.preventDefault(); (await import("./explore.js")).shareImage(tp); });
  followButton(id);
}

async function followButton(id) {
  const box = $("#follow");
  const { story } = await api(`topics/${id}/follow`).catch(() => ({}));
  if (story) {
    box.innerHTML = `<a class="btn ghost" href="#/story/${story}">★ ${esc(t("story.following"))}</a>`;
    return;
  }
  box.innerHTML = `<button class="btn ghost" title="${esc(t("story.follow.help"))}">☆ ${esc(t("story.follow"))}</button>`;
  box.querySelector("button").onclick = async () => {
    const r = await api(`topics/${id}/follow`, { method: "POST" });
    toast(t("story.followed.toast"));
    location.hash = "#/story/" + r.id;
  };
}

async function loadAbroad(id) {
  const sides = $("#sides");
  if (!sides) return;
  const col = document.createElement("section");
  col.className = "side-col abroad";
  col.innerHTML = `<h3>…</h3><p class="meta">${esc(t("abroad.loading"))}</p>`;
  sides.append(col); sides.style.setProperty("--cols", 3);
  try {
    const ab = await api(`topics/${id}/abroad`);
    if (!ab.country) { col.remove(); sides.style.setProperty("--cols", 2); return; }
    const name = countryName(ab.country);
    const tr = (u) => `https://translate.google.com/translate?sl=auto&tl=${state.lang}&u=${encodeURIComponent(u)}`;
    col.innerHTML = `<h3>${esc(t("abroad.title", { country: name }))}</h3>
      <p class="meta">${esc(t("abroad.query"))} : ${ab.terms.map(esc).join(", ")}</p>
      ${ab.articles.map((a) => `<article class="article"><div class="src"><b>${esc(a.source_name || "")}</b><span class="meta">${ago(a.published)}</span></div>
        <h4><a href="${safeUrl(a.url)}" target="_blank" rel="noopener" lang="${esc(ab.lang)}">${esc(a.title)}</a></h4>
        <div class="row"><span></span><a class="meta" href="${tr(a.url)}" target="_blank" rel="noopener">${esc(t("abroad.translate"))} ↗</a></div></article>`).join("")
        || `<p class="empty">${esc(t("abroad.empty"))}</p>`}`;
  } catch {
    col.remove(); sides.style.setProperty("--cols", 2);
  }
}

async function viewLatest(el) {
  let offset = 0; let q = "";
  let sort = localStorage.getItem("cp.sort") || "date";
  let minScore = +(localStorage.getItem("cp.minScore") || 0);
  const opt = (v, cur, label) => `<option value="${v}" ${String(v) === String(cur) ? "selected" : ""}>${esc(label)}</option>`;
  el.innerHTML = `<div class="feed"><h2 class="section-title">${esc(t("latest.title"))}<small>${esc(zoneLabel(state.zone))}</small></h2>
    <input class="search" type="search" placeholder="${esc(t("latest.search"))}" id="q">
    <p class="meta"><a href="#/archive">${esc(t("arc.link"))} →</a></p>
    <div class="sortbar"><label>${esc(t("sort.label"))} <select id="sort">${opt("date", sort, t("sort.date"))}${opt("independence", sort, t("sort.independence"))}${opt("trust", sort, t("sort.trust"))}</select></label>
      <label>${esc(t("sort.min"))} <select id="minscore">${[0, 40, 50, 65, 80].map((n) => opt(n, minScore, n ? t("sort.min.n", { n }) : t("sort.min.all"))).join("")}</select></label></div>
    <div id="list"></div>
    <button class="btn ghost more" id="more">${esc(t("latest.more"))}</button></div>`;
  const load = async (reset) => {
    if (reset) { offset = 0; $("#list").innerHTML = loading(); }
    const rows = await api(`articles?limit=40&offset=${offset}&sort=${sort}&min_score=${minScore}&${filterQuery()}${q ? "&q=" + encodeURIComponent(q) : ""}`);
    const html = rows.map((a) => articleCard(a)).join("");
    if (reset) $("#list").innerHTML = html || `<p class="empty">${esc(t("latest.empty"))}</p>`;
    else $("#list").insertAdjacentHTML("beforeend", html);
    offset += rows.length;
    $("#more").hidden = rows.length < 40;
  };
  let timer;
  $("#q").addEventListener("input", (e) => { clearTimeout(timer); timer = setTimeout(() => { q = e.target.value.trim(); load(true); }, 300); });
  $("#more").addEventListener("click", () => load(false));
  $("#sort").addEventListener("change", (e) => { sort = e.target.value; localStorage.setItem("cp.sort", sort); load(true); });
  $("#minscore").addEventListener("change", (e) => { minScore = +e.target.value; localStorage.setItem("cp.minScore", minScore); load(true); });
  await load(true);
}

// Text of an article as plain blocks. With translations ("tr"), shows them unless the original is asked.
export function readerBlocks(blocks, original = false) {
  const txt = (b) => esc(!original && b.tr ? b.tr : b.text);
  return (blocks || []).map((b) => {
    if (b.t === "h") return `<h2>${txt(b)}</h2>`;
    if (b.t === "quote") return `<blockquote>${txt(b)}</blockquote>`;
    if (b.t === "li") return `<p class="li">${txt(b)}</p>`;
    if (b.t === "img") return `<figure><img src="${safeUrl(b.src)}" alt="${esc(b.alt)}" loading="lazy" referrerpolicy="no-referrer" onerror="this.parentNode.remove()">${b.alt ? `<figcaption>${esc(b.alt)}</figcaption>` : ""}</figure>`;
    return `<p>${txt(b)}</p>`;
  }).join("");
}
// Shared by the article reader and the investigation reader.
// a: {url, title, published, camp, source_name, image}; r: answer of the read API; extra: buttons HTML.
export function renderReader(el, a, r, { src = null, extra = "" } = {}) {
  const site = (() => { try { return new URL(a.url).hostname.replace(/^www\./, ""); } catch { return ""; } })();
  const words = r.words || 0;
  const minutes = Math.max(1, Math.round(words / 230));
  const date = r.date ? (() => { try { return new Intl.DateTimeFormat(state.lang, { day: "numeric", month: "long", year: "numeric" }).format(new Date(r.date)); } catch { return r.date; } })() : "";
  const hasImg = (r.blocks || []).some((b) => b.t === "img");
  const lead = !hasImg && (r.image || a.image) ? `<figure class="lead-img"><img src="${safeUrl(r.image || a.image)}" alt="" referrerpolicy="no-referrer" onerror="this.parentNode.remove()"></figure>` : "";
  const open = `<a class="btn ghost" href="${safeUrl(a.url)}" target="_blank" rel="noopener">${esc(t("reader.open", { site }))} ↗</a>`;
  let original = false;
  const titleTr = r.title_tr || a.title_tr;
  const body = () => r.empty
    ? `<div class="reader-note">${esc(t(r.unsupported ? "reader.unsupported" : "reader.failed"))}</div>
      ${a.summary ? `<p class="standfirst">${esc(a.summary)}</p>` : ""}`
    : readerBlocks(r.blocks, original) + (r.partial ? `<div class="reader-note">${esc(t("reader.partial"))}</div>` : "");
  const trBar = r.translated || titleTr
    ? `<div class="tr-bar"><span>🌐 ${esc(t("reader.translated"))}</span><button class="linkish" id="tr-toggle">${esc(t("reader.original"))}</button></div>`
    : r.translate_error ? `<div class="tr-bar"><span>🌐 ${esc(t("reader.translate.failed"))}</span></div>` : "";
  el.innerHTML = `<article class="reader">
    <a class="back" href="javascript:history.back()">← ${esc(t("topic.back"))}</a>
    <div class="src"><span class="camp-dot ${esc(a.camp || a.group)}"></span><b>${esc(src?.name || a.source_name || site)}</b>${scoreBadge(src)}<span class="meta">${ago(a.published)}</span></div>
    <h1 id="r-title">${esc(titleTr || a.title)}</h1>
    ${titleTr ? `<p class="meta orig-title" id="r-orig">${esc(a.title)}</p>` : ""}
    <div class="meta">${[r.author, date, words && !r.empty ? t("reader.minutes", { n: minutes }) : ""].filter(Boolean).map(esc).join(" · ")}</div>
    ${trBar}
    ${lead}
    <div class="reader-body" id="r-body">${body()}</div>
    <div class="reader-foot">${open}${extra}</div>
    <p class="meta reader-credit">${esc(t("reader.credit", { site }))}</p>
  </article>`;
  const tg = $("#tr-toggle", el);
  if (tg) tg.onclick = () => {
    original = !original;
    tg.textContent = t(original ? "reader.translation" : "reader.original");
    $("#r-body", el).innerHTML = body();
    if (titleTr) $("#r-title", el).textContent = original ? a.title : titleTr;
  };
}
const translateOn = () => localStorage.getItem("cp.translate") !== "0";

async function viewRead(el, id) {
  api(`reads/${id}?how=reader`, { method: "POST" }).catch(() => {});
  const first = await api(`articles/${id}/read`);
  const a = first.article;
  const src = state.sourceMap[a.source_id] || { name: a.source_name || "" };
  const lang = a.lang || src.lang;
  const extra = `${a.topic_id ? `<a class="btn" href="#/topic/${a.topic_id}">${esc(t("reader.compare"))}</a>` : ""}
      <button class="star" data-fav="${a.id}" aria-pressed="${!!a.favorite}" title="${esc(t("article.save"))}">${a.favorite ? "★" : "☆"}</button>`;
  renderReader(el, a, first, { src, extra });
  if (translateOn() && lang && lang !== state.lang && !first.empty) {
    const r = await api(`articles/${id}/read?translate=${state.lang}`).catch(() => null);
    if (r && location.hash === `#/read/${id}`) renderReader(el, a, r, { src, extra });
  }
}

async function viewSaved(el) {
  const rows = await api("favorites");
  el.innerHTML = `<div class="feed"><h2 class="section-title">${esc(t("saved.title"))}</h2>
    ${rows.map((a) => articleCard(a)).join("") || `<p class="empty">${esc(t("saved.empty"))}</p>`}</div>`;
}

async function viewSources(el, onlyCountry) {
  await loadSources();
  const home = state.settings.country || "FR";
  const byCountry = {};
  for (const s of state.sources) byCountry[s.country || "?"] = (byCountry[s.country || "?"] || 0) + 1;
  const codes = Object.keys(byCountry).sort((a, b) => (a === home ? -1 : b === home ? 1 : countryName(a).localeCompare(countryName(b), state.lang)));
  const pick = onlyCountry ?? sessionStorage.getItem("cp.srcCountry") ?? home;
  const shown = state.sources.filter((s) => pick === "all" || (s.country || "?") === pick);
  const groups = { local: [], regional: [], national: [], international: [], custom: [] };
  for (const s of shown) (s.custom ? groups.custom : groups[s.scope] || groups.national).push(s);
  const flag = (c) => c && c.length === 2 ? String.fromCodePoint(...[...c].map((x) => 0x1f1a5 + x.charCodeAt(0))) : "🌐";
  const chips = `<div class="country-chips">${[["all", `🌍 ${t("sources.allcountries")}`, state.sources.length],
    ...codes.map((c) => [c, `${flag(c)} ${c === "?" ? t("inv.unknown") : countryName(c)}`, byCountry[c]])].map(([c, label, n]) =>
    `<button class="chip" data-country="${esc(c)}" aria-pressed="${c === pick}">${esc(label)} <span class="meta">${n}</span></button>`).join("")}</div>`;
  const row = (s) => `<div class="source">
      <label class="switch"><input type="checkbox" data-toggle="${esc(s.id)}" ${s.enabled ? "checked" : ""} aria-label="${esc(s.name)}"><span></span></label>
      <div class="name"><a href="#/source/${esc(s.id)}">${esc(s.name)}</a> <a class="meta" href="${safeUrl(s.site)}" target="_blank" rel="noopener" aria-label="${esc(t("bh.src.site"))}">↗</a> ${scoreBadge(s)}
        <span class="trust-set" title="${esc(t("trust.set"))}">${[1, 2, 3, 4, 5].map((n) =>
          `<button data-trust="${esc(s.id)}" data-n="${n}" class="${(s.trust || 0) >= n ? "on" : ""}" aria-label="${esc(t("trust.title", { n }))}">★</button>`).join("")}</span></div>
      <div class="sub">${esc([s.country ? countryName(s.country) : "", t("paywall." + (s.paywall || "unknown")),
        s.feeds?.length ? "" : t("sources.nofeed")].filter(Boolean).join(" · "))}</div>
      <div class="controls">
        <select class="camp" data-camp="${esc(s.id)}" aria-label="${esc(t("sources.add.camp"))}">
          <option value="mainstream" ${s.camp === "mainstream" ? "selected" : ""}>${esc(t("camp.mainstream.short"))}</option>
          <option value="independent" ${s.camp === "independent" ? "selected" : ""}>${esc(t("camp.independent.short"))}</option>
        </select>
        ${s.custom ? `<button class="btn ghost" data-delete="${esc(s.id)}">${esc(t("sources.delete"))}</button>` : ""}
      </div></div>`;
  el.innerHTML = `<div class="panel"><h2 class="section-title">${esc(t("sources.title"))}</h2>
    <p class="meta">${esc(t("sources.intro"))}</p>
    <div class="add-box"><b>${esc(t("sources.add"))}</b><p class="meta">${esc(t("sources.add.help"))}</p>
      <div class="line"><input type="url" id="add-url" placeholder="${esc(t("sources.add.placeholder"))}">
      <button class="btn" id="add-find">${esc(t("sources.add.search"))}</button></div><div id="add-result"></div></div>
    <h3 class="by-country">${esc(t("sources.bycountry"))}</h3>${chips}
    ${Object.entries(groups).filter(([, v]) => v.length).map(([k, v]) =>
      `<div class="source-group"><h3>${esc(t("sources.group." + k))}</h3>${v.map(row).join("")}</div>`).join("")}</div>`;

  el.addEventListener("change", async (e) => {
    const tg = e.target.closest("[data-toggle]");
    const cp = e.target.closest("[data-camp]");
    if (tg) await api("sources/" + tg.dataset.toggle, { method: "PATCH", body: { enabled: tg.checked } });
    if (cp) await api("sources/" + cp.dataset.camp, { method: "PATCH", body: { camp: cp.value } });
    if (tg || cp) { await loadSources(); toast(t("settings.saved")); }
  });
  el.addEventListener("click", async (e) => {
    const tr = e.target.closest("[data-trust]");
    if (tr) {
      const cur = state.sourceMap[tr.dataset.trust]?.trust || 0;
      const n = +tr.dataset.n === cur ? 0 : +tr.dataset.n;   // clicking the same star again clears it
      await api("sources/" + tr.dataset.trust, { method: "PATCH", body: { trust: n } });
      await loadSources();
      tr.parentNode.querySelectorAll("button").forEach((b) => b.classList.toggle("on", +b.dataset.n <= n));
      return toast(t("settings.saved"));
    }
    const cc = e.target.closest("[data-country]");
    if (cc) { sessionStorage.setItem("cp.srcCountry", cc.dataset.country); const v = el.cloneNode(false); el.replaceWith(v); return viewSources(v, cc.dataset.country); }
    const del = e.target.closest("[data-delete]");
    if (del) { await api("sources/" + del.dataset.delete, { method: "DELETE" }); viewSources(el); }
  });
  $("#add-find").addEventListener("click", async () => {
    const url = $("#add-url").value.trim();
    if (!url) return;
    const box = $("#add-result");
    box.innerHTML = `<p class="meta">${esc(t("sources.add.searching"))}</p>`;
    const res = await api("sources/discover", { method: "POST", body: { url } }).catch(() => ({ feeds: [] }));
    if (!res.feeds?.length) { box.innerHTML = `<p class="meta">${esc(t("sources.add.none"))}</p>`; return; }
    box.innerHTML = `<div class="found">${res.feeds.map((f, i) => `<label><input type="checkbox" value="${esc(f.url)}" ${i === 0 ? "checked" : ""}>
        <span>${esc(f.title || f.url)} <span class="meta">${esc(t("sources.add.items", { n: f.items }))}</span></span></label>`).join("")}
      <div class="opts"><input type="text" id="add-name" value="${esc(res.site_title || res.feeds[0].title || "")}" aria-label="${esc(t("sources.add.name"))}">
        <select id="add-camp" class="camp"><option value="independent">${esc(t("camp.independent.short"))}</option><option value="mainstream">${esc(t("camp.mainstream.short"))}</option></select>
        <select id="add-scope" class="camp">${["national", "international", "regional", "local"].map((s) => `<option value="${s}">${esc(t("scope." + s))}</option>`).join("")}</select>
        <button class="btn" id="add-ok">${esc(t("sources.add.confirm"))}</button></div></div>`;
    $("#add-ok").addEventListener("click", async () => {
      const feeds = [...box.querySelectorAll("input[type=checkbox]:checked")].map((c) => c.value);
      await api("sources", { method: "POST", body: { name: $("#add-name").value, site: url, feeds,
        camp: $("#add-camp").value, scope: $("#add-scope").value, lang: res.feeds[0].lang } });
      toast(t("settings.saved")); viewSources(el);
    });
  });
}

async function viewSettings(el) {
  const s = state.settings;
  const langs = await api("languages");
  const countries = (await api("countries")).map((c) => ({ ...c, name: countryName(c.code) }))
    .sort((a, b) => a.name.localeCompare(b.name, state.lang));
  const home = s.country || "FR";
  el.innerHTML = `<form class="form" id="settings"><h2 class="section-title">${esc(t("settings.title"))}</h2>
    <label>${esc(t("settings.language"))}<select name="language">${langs.map((l) =>
      `<option value="${l}" ${l === state.lang ? "selected" : ""}>${esc(new Intl.DisplayNames([l], { type: "language" }).of(l))}</option>`).join("")}</select></label>
    <label>${esc(t("settings.country"))}<select name="country">${countries.map((c) =>
      `<option value="${c.code}" ${c.code === home ? "selected" : ""}>${esc(c.name)}${c.sources ? ` (${esc(t("settings.country.sources", { n: c.sources }))})` : ""}</option>`).join("")}</select>
      <span class="help">${esc(t("settings.country.help"))}</span></label>
    <label>${esc(t("settings.home"))}<input type="text" name="home" autocomplete="off" value="${esc(s.home?.name || "")}" placeholder="${esc(t("settings.home.placeholder"))}">
      <div class="suggest" id="suggest" hidden></div><span class="help">${esc(t("settings.home.help"))}</span></label>
    <label>${esc(t("settings.radius"))} : <output id="rv">${s.radius_km} km</output>
      <input type="range" name="radius_km" min="5" max="100" step="5" value="${s.radius_km}"></label>
    <label style="display:flex;gap:10px;align-items:center"><input type="checkbox" name="show_paywalled" ${s.show_paywalled ? "checked" : ""}> ${esc(t("settings.paywalled"))}</label>
    <label style="display:flex;gap:10px;align-items:center"><input type="checkbox" name="reader" ${readerOn() ? "checked" : ""}> ${esc(t("settings.reader"))}</label>
    <label style="display:flex;gap:10px;align-items:center"><input type="checkbox" name="translate" ${translateOn() ? "checked" : ""}> ${esc(t("settings.translate"))}</label>
    <label>${esc(t("settings.excluded"))}<textarea name="excluded">${esc((s.excluded_words || []).join("\n"))}</textarea>
      <span class="help">${esc(t("settings.excluded.help"))}</span></label>
    <div><button class="btn" type="submit">${esc(t("settings.save"))}</button></div></form>${appSection()}`;
  wireAppSection(el);
  const form = $("#settings");
  let homeTown = s.home;
  form.radius_km.addEventListener("input", (e) => ($("#rv").textContent = e.target.value + " km"));
  let timer;
  form.home.addEventListener("input", (e) => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const hits = await api("geo/search?q=" + encodeURIComponent(e.target.value));
      const box = $("#suggest");
      box.hidden = !hits.length;
      box.innerHTML = hits.map((c, i) => `<button type="button" data-i="${i}">${esc(c.name)} <span class="meta">${esc(c.dept_name || c.dept)}</span></button>`).join("");
      box.onclick = (ev) => {
        const b = ev.target.closest("button"); if (!b) return;
        const c = hits[+b.dataset.i];
        homeTown = { name: c.name, insee: c.insee, lat: c.lat, lon: c.lon, dept: c.dept, region: c.region };
        form.home.value = c.name; box.hidden = true;
      };
    }, 250);
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    state.settings = await api("settings", { method: "PUT", body: {
      language: form.language.value, country: form.country.value, home: homeTown, radius_km: +form.radius_km.value, show_paywalled: form.show_paywalled.checked,
      excluded_words: form.excluded.value.split("\n").map((x) => x.trim()).filter(Boolean) } });
    localStorage.setItem("cp.lang", form.language.value);
    localStorage.setItem("cp.reader", form.reader.checked ? "1" : "0");
    localStorage.setItem("cp.translate", form.translate.checked ? "1" : "0");
    if (form.language.value !== state.lang) await loadLang(form.language.value);
    await loadSources();
    renderFilters(); toast(t("settings.saved")); viewSettings(el);
  });
}

// ---------- installable app (PWA) ----------
let installPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installPrompt = e; document.body.classList.add("can-install"); });
window.addEventListener("appinstalled", () => { installPrompt = null; document.body.classList.remove("can-install"); toast(t("pwa.installed")); });
const standalone = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
if (standalone()) document.body.classList.add("standalone");
// Behind Home Assistant (ingress), HA owns the page: no service worker there.
const IN_HA = location.pathname.includes("/hassio_ingress/");
if ("serviceWorker" in navigator && window.isSecureContext && !IN_HA) {
  navigator.serviceWorker.register("sw.js", { scope: "./" }).catch(() => {});
  navigator.serviceWorker.addEventListener("message", (e) => {
    if (e.data?.type === "prefetched") toast(t("pwa.prepared", { n: e.data.n, total: e.data.total }));
  });
}
// ask the service worker to fetch and keep these pages (no-op without one)
function keepOffline(urls) {
  navigator.serviceWorker?.controller?.postMessage({ type: "prefetch", urls });
}
async function prepareOffline() {
  const urls = ["api/settings", "api/sources", "api/languages", `api/i18n/${state.lang}`, "api/favorites",
    "api/topics?limit=25&" + filterQuery(), "api/articles?limit=40&offset=0&sort=date&min_score=0&" + filterQuery()];
  const topics = await api("topics?limit=25&" + filterQuery()).catch(() => []);
  for (const tp of topics.slice(0, 20)) urls.push("api/topics/" + tp.id);
  const saved = await api("favorites").catch(() => []);
  for (const a of saved.slice(0, 40)) urls.push(`api/articles/${a.id}/read`);
  keepOffline(urls);
  toast(t("pwa.preparing", { n: urls.length }));
}
function appSection() {
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const sw = "serviceWorker" in navigator && window.isSecureContext && !IN_HA;
  let how;
  if (standalone()) how = t("pwa.isInstalled");
  else if (ios) how = t("pwa.ios");
  else how = t("pwa.android");
  return `<fieldset class="app-box"><legend>${esc(t("pwa.title"))}</legend>
    <p>${esc(how)}</p>
    <p class="install-only"><button class="btn" type="button" id="install">${esc(t("pwa.install"))}</button></p>
    ${sw
      ? `<p><button class="btn" type="button" id="prep-offline">${esc(t("pwa.prepare"))}</button></p>
         <p class="help">${esc(t("pwa.prepare.help"))}</p>`
      : `<p class="help">${esc(t("pwa.noHttps"))}</p>`}</fieldset>`;
}
function wireAppSection(el) {
  $("#install", el)?.addEventListener("click", async () => { if (installPrompt) { installPrompt.prompt(); await installPrompt.userChoice; installPrompt = null; document.body.classList.remove("can-install"); } });
  $("#prep-offline", el)?.addEventListener("click", prepareOffline);
}

// ---------- score dialog ----------
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-score]");
  if (!b) return;
  e.preventDefault();
  const s = state.sourceMap[b.dataset.score];
  const ind = s.independence;
  const dlg = document.createElement("dialog");
  const cls = ind.score >= 65 ? "s-high" : ind.score >= 40 ? "s-mid" : "s-low";
  const link = (ev) => typeof ev === "string" && /^https?:/.test(ev) ? ` <a href="${safeUrl(ev)}" target="_blank" rel="noopener">${esc(t("score.source"))} ↗</a>` : "";
  dlg.innerHTML = `<button class="close" aria-label="close">×</button>
    <div class="kicker">${esc(t("score.title"))}</div><h3>${esc(s.name)}</h3>
    <div class="score-big ${cls}"><span class="big">${ind.score}</span><span class="meta"> / 100 · ${esc(t("score.confidence." + ind.confidence))}</span>
    <div class="gauge ${cls}"><span style="width:${ind.score}%"></span></div></div>
    <p class="meta">${esc(t("score.help"))}</p>
    <ul>${ind.reasons.map((r) => `<li>${esc(t("score.reason." + r.key))} <b>${r.value > 0 && (r.key.startsWith("owner") || r.key.startsWith("smm")) ? "+" : ""}${r.key.startsWith("owner") || r.key.startsWith("smm") || r.key === "press_aid" ? r.value : ""}</b>${link(r.evidence)}</li>`).join("")}</ul>
    ${s.owners?.ultimate?.length ? `<p><b>${esc(t("score.owners"))}</b> : ${s.owners.ultimate.map((o) => esc(o.name)).join(", ")}</p>` : ""}
    <p><a class="btn" href="#/source/${esc(s.id)}">${esc(t("bh.src.open"))}</a></p>
    <p class="meta"><a href="https://github.com/narmod/counterpoint/issues/new?title=${encodeURIComponent("Score: " + s.name)}" target="_blank" rel="noopener">${esc(t("score.report"))} ↗</a></p>`;
  document.body.append(dlg);
  dlg.showModal();
  dlg.addEventListener("close", () => dlg.remove());
  dlg.addEventListener("click", (ev) => { if (ev.target === dlg || ev.target.closest(".close")) dlg.close(); });
});

// ---------- favourites ----------
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-fav]");
  if (!b) return;
  const on = b.getAttribute("aria-pressed") !== "true";
  await api("favorites/" + b.dataset.fav, { method: on ? "POST" : "DELETE" });
  b.setAttribute("aria-pressed", on); b.textContent = on ? "★" : "☆";
  if (on) { toast(t("article.saved")); keepOffline([`api/articles/${b.dataset.fav}/read`]); }
});

// ---------- status ----------
async function renderStatus() {
  const st = await api("status").catch(() => null);
  if (!st) return;
  $("#version").textContent = "v" + st.version;
  const day = Math.floor((Date.now() - new Date(new Date().getFullYear(), 0, 0)) / 864e5);
  const outlets = (state.sources || []).filter((x) => x.enabled).length;
  $("#issue").textContent = t("ear.issue", { n: day, s: outlets });
  $("#ear-stats").textContent = t("ear.stats", { a: (st.articles ?? 0).toLocaleString(state.lang), t: st.topics ?? 0 });
  if (state.me === undefined) state.me = await api("me").catch(() => null);
  const who = state.me?.display ? t("ear.reader", { name: state.me.display }) : "";
  $("#ear-home").textContent = [who, state.settings.home?.name].filter(Boolean).join(" · ");
  const when = st.last_refresh ? t("status.updated", { time: ago(st.last_refresh) }) : "";
  $("#status").innerHTML = `${when ? esc(when) + " · " : ""}<button id="refresh">${esc(st.refreshing ? t("status.refreshing") : t("status.refresh"))}</button>`;
  $("#refresh").onclick = async () => {
    $("#refresh").textContent = t("status.refreshing");
    await api("refresh", { method: "POST" }).catch(() => {});
    await renderStatus(); route();
  };
}

// ---------- router ----------
export async function loadSources() {
  state.sources = await api("sources");
  state.sourceMap = Object.fromEntries(state.sources.map((s) => [s.id, s]));
}
async function route() {
  const hash = location.hash.replace(/^#\/?/, "");
  const [page, arg] = hash.split("/");
  const name = page || "today";
  const navName = ["trends", "people", "person", "words", "agenda", "diet", "removed", "blindspots", "behind", "archive", "source", "media"].includes(name) ? "explore" : name;
  document.querySelectorAll("#mainnav a, #tabbar [data-route], #more-sheet a").forEach((a) => a.classList.toggle("active", a.dataset.route === navName));
  const inMore = ["latest", "watch", "sports", "saved", "sources", "settings", "admin", "story"].includes(navName);
  $("#tab-more").classList.toggle("active", inMore);
  $("#more-btn").classList.toggle("active", ["sports", "saved", "sources", "settings", "admin"].includes(navName));
  document.body.classList.toggle("is-admin", name === "admin");
  const filtered = ["today", "latest", "blindspots", "behind", "summary"].includes(name);
  $("#filters").classList.toggle("hidden", !filtered);
  $("#filter-btn").style.visibility = filtered ? "" : "hidden";
  document.body.classList.toggle("is-wide", name === "investigate" || name === "media");
  const el = $("#view");
  el.replaceWith(el.cloneNode(false)); // drop old listeners
  const view = $("#view");
  view.innerHTML = loading();
  try {
    if (name === "topic") await viewTopic(view, arg);
    else if (name === "latest") await viewLatest(view);
    else if (name === "saved") await viewSaved(view);
    else if (name === "read") await viewRead(view, arg);
    else if (name === "sources") await viewSources(view);
    else if (name === "settings") await viewSettings(view);
    else if (name === "admin") await (await import("./admin.js")).viewAdmin(view, arg || "sources");
    else if (name === "story") await (await import("./story.js")).viewStory(view, arg);
    else if (name === "watch") await (await import("./ai.js")).viewWatch(view, hash.split("/").slice(1));
    else if (name === "behind") await (await import("./behind.js")).viewBehind(view, hash.split("/").slice(1), filterQuery);
    else if (name === "source") await (await import("./behind.js")).viewSource(view, decodeURIComponent(arg));
    else if (name === "explore") (await import("./explore.js")).viewExplore(view);
    else if (name === "media") await (await import("./media.js")).viewMedia(view);
    else if (name === "trends") await (await import("./explore.js")).viewTrends(view);
    else if (name === "people") await (await import("./explore.js")).viewPeople(view);
    else if (name === "person") await (await import("./explore.js")).viewPerson(view, decodeURIComponent(arg || ""));
    else if (name === "words") await (await import("./explore.js")).viewWords(view);
    else if (name === "agenda") await (await import("./explore.js")).viewAgenda(view);
    else if (name === "diet") await (await import("./explore.js")).viewDiet(view);
    else if (name === "removed") await (await import("./explore.js")).viewRemoved(view);
    else if (name === "summary") await (await import("./digest.js")).viewSummary(view, hash.split("/").slice(1), filterQuery);
    else if (name === "archive") await (await import("./digest.js")).viewArchive(view, hash.split("/").slice(1));
    else if (name === "blindspots") await (await import("./blindspots.js")).viewBlindspots(view, filterQuery);
    else if (name === "sports") await (await import("./sports.js")).viewSports(view, hash.split("/").slice(1));
    else if (name === "investigate") await (await import("./investigate.js")).viewInvestigate(view, hash.split("/").slice(1));
    else await viewToday(view);
    if (SECTION_PAGES.includes(name)) sectionPager(view);
  } catch (err) {
    view.innerHTML = `<p class="empty">${esc(err.message)}</p>`;
  }
  window.scrollTo({ top: 0 });
}
window.addEventListener("hashchange", route);

(async function init() {
  state.settings = await api("settings");
  const browser = (navigator.language || "en").slice(0, 2);
  const langs = await api("languages");
  const lang = localStorage.getItem("cp.lang") || (langs.includes(browser) ? browser : state.settings.language);
  await loadLang(langs.includes(lang) ? lang : "en");
  await loadSources();
  renderFilters();
  renderStatus();
  setInterval(renderStatus, 60000);
  const badge = () => import("./ai.js").then((m) => m.refreshBadge());
  badge();
  setInterval(badge, 300000);
  route();
})();
