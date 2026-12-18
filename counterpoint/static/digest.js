// "In brief": the news of the day (or of the last days) summarised without AI, and the archive search.
import { api, esc, t, ago, state, safeUrl } from "./app.js";

const pct = (a, b) => Math.round((100 * a) / ((a + b) || 1));

function sides(x) {
  if (!x.mainstream && x.independent) return `<span class="mark changed">${esc(t("sum.only.independent"))}</span>`;
  if (x.mainstream && !x.independent) return `<span class="mark">${esc(t("sum.only.mainstream"))}</span>`;
  return `<span class="meta">${esc(t("sum.split", { m: pct(x.mainstream, x.independent), i: 100 - pct(x.mainstream, x.independent) }))}</span>`;
}
function item(x, lead = false) {
  return `<li class="sum-item">
    <a class="sum-title" href="#/topic/${x.id}">${esc(x.title)}</a>
    ${x.text.map((s) => `<p>${esc(s)}</p>`).join("")}
    ${lead && x.facts?.length ? `<p class="meta">${esc(t("sum.facts"))} ${esc(x.facts.join(", "))}</p>` : ""}
    <div class="meta">${esc(t("topic.sources", { n: x.sources }))} · ${sides(x)} · ${ago(x.last_ts)}</div></li>`;
}

export async function viewSummary(el, args, filterQuery) {
  const period = args[0] === "topics" ? "topics" : "day";
  const d = await api(`summary?period=${period}&${filterQuery()}`);
  const date = new Date().toLocaleDateString(state.lang, { weekday: "long", day: "numeric", month: "long" });
  el.innerHTML = `<div class="summary">
    <h2 class="section-title">${esc(t("sum.title"))}<small>${esc(date)}</small></h2>
    <nav class="subnav">${["day", "topics"].map((p) => `<a href="#/summary/${p}" class="${p === period ? "active" : ""}">${esc(t("sum.period." + p, { h: d.hours }))}</a>`).join("")}
      <a href="#" id="sum-print" class="ghost">${esc(t("sum.print"))}</a></nav>
    <p class="meta">${esc(t("sum.counts", { a: d.counts.articles, o: d.counts.outlets, s: d.counts.topics }))}</p>
    <div id="ai-brief"></div>
    ${d.main.length ? `<section><h3 class="bs-h plain">${esc(t("sum.main"))}</h3><ol class="sum-list lead">${d.main.map((x) => item(x, true)).join("")}</ol></section>`
      : `<p class="empty">${esc(t("today.empty"))}</p>`}
    ${d.local.length ? `<section><h3 class="bs-h plain">${esc(t("sum.local"))}</h3><ul class="sum-list">${d.local.map((x) => item(x)).join("")}</ul></section>` : ""}
    <div class="sum-sections">${d.sections.map((s) => `<section><h3 class="bs-h plain">${esc(t("theme." + s.theme))}</h3>
      <ul class="sum-list">${s.topics.map((x) => item(x)).join("")}</ul></section>`).join("")}</div>
    <p class="meta">${esc(t("sum.method"))}</p></div>`;
  el.querySelector("#sum-print").addEventListener("click", (e) => { e.preventDefault(); print(); });
  if (period === "day" && !state.zone && !state.theme) import("./ai.js").then((m) => m.aiBox(el.querySelector("#ai-brief"), "brief", "brief"));
}

// ---------- archives ----------
const day = (ts) => new Date(ts * 1000).toLocaleDateString(state.lang, { day: "numeric", month: "short", year: "numeric" });

export async function viewArchive(el, args) {
  const params = new URLSearchParams(args.slice(0).join("/").replace(/^\?/, ""));
  const q = params.get("q") || "";
  const f = { since: params.get("since") || "", until: params.get("until") || "", camp: params.get("camp") || "",
    source: params.get("source") || "", sort: params.get("sort") || "date" };
  const sources = state.sources.filter((s) => s.enabled).sort((a, b) => a.name.localeCompare(b.name, state.lang));
  el.innerHTML = `<h2 class="section-title">${esc(t("arc.title"))}<small id="arc-status"></small></h2>
    <form id="arc" class="arc-form">
      <input type="search" name="q" value="${esc(q)}" placeholder="${esc(t("arc.placeholder"))}" autocomplete="off">
      <div class="arc-filters">
        <label>${esc(t("arc.since"))} <input type="date" name="since" value="${esc(f.since)}"></label>
        <label>${esc(t("arc.until"))} <input type="date" name="until" value="${esc(f.until)}"></label>
        <select name="camp"><option value="">${esc(t("arc.allcamps"))}</option>
          ${["mainstream", "independent"].map((c) => `<option value="${c}" ${f.camp === c ? "selected" : ""}>${esc(t("camp." + c))}</option>`).join("")}</select>
        <select name="source"><option value="">${esc(t("arc.allsources"))}</option>
          ${sources.map((s) => `<option value="${esc(s.id)}" ${f.source === s.id ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select>
        <select name="sort">${["date", "oldest", "relevance"].map((s) => `<option value="${s}" ${f.sort === s ? "selected" : ""}>${esc(t("arc.sort." + s))}</option>`).join("")}</select>
        <button class="btn" type="submit">${esc(t("arc.search"))}</button>
      </div>
      <p class="help">${esc(t("arc.help"))}</p>
    </form>
    <div id="arc-results"></div>`;
  const form = el.querySelector("#arc");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const p = new URLSearchParams();
    for (const k of ["q", "since", "until", "camp", "source", "sort"]) if (form[k].value) p.set(k, form[k].value);
    location.hash = "#/archive/" + p.toString();
  });
  const box = el.querySelector("#arc-results");
  let offset = 0;
  const load = async (more) => {
    const p = new URLSearchParams({ q, sort: f.sort, offset, limit: 50 });
    for (const k of ["since", "until", "camp", "source"]) if (f[k]) p.set(k, f[k]);
    const d = await api("archive?" + p.toString());
    el.querySelector("#arc-status").textContent = t("arc.status", { n: d.archive.articles.toLocaleString(state.lang),
      d: d.archive.since ? day(d.archive.since) : "–", m: d.months });
    if (!q && !f.source && !f.since && !f.until) { box.innerHTML = `<p class="meta">${esc(t("arc.start"))}</p>`; return; }
    const rows = d.results.map((r) => `<article class="arc-row">
        <span class="meta">${esc(day(r.published))}</span>
        <a class="outlet ${esc(r.camp || "")}" href="#/source/${esc(r.source_id)}">${esc(r.source_name)}</a>
        <a class="arc-title" href="${safeUrl(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a>
        ${r.summary ? `<p>${esc(r.summary)}</p>` : ""}</article>`).join("");
    if (more) { box.querySelector("#arc-more")?.remove(); box.insertAdjacentHTML("beforeend", rows); }
    else {
      const maxW = Math.max(1, ...d.weeks.map((w) => (w.mainstream || 0) + (w.independent || 0) + (w.other || 0)));
      box.innerHTML = `<p><b>${esc(t("arc.total", { n: d.total.toLocaleString(state.lang) }))}</b>${d.first ? ` · ${esc(t("arc.first", { d: day(d.first), s: d.first_outlets.join(", ") }))}` : ""}</p>
        ${d.weeks.length > 1 ? `<div class="weeks" aria-label="${esc(t("arc.weeks"))}">${d.weeks.map((w) => `<span title="${esc(w.week)} : ${(w.mainstream || 0) + (w.independent || 0)}">
            <i class="m" style="height:${Math.round(100 * (w.mainstream || 0) / maxW)}%"></i><i class="i" style="height:${Math.round(100 * (w.independent || 0) / maxW)}%"></i></span>`).join("")}</div>
          <div class="hours-axis meta"><span>${esc(d.weeks[0].week)}</span><span>${esc(d.weeks[d.weeks.length - 1].week)}</span></div>` : ""}
        ${d.outlets.length ? `<p class="meta">${esc(t("arc.outlets"))} ${d.outlets.map(([n, c]) => `${esc(n)} (${c})`).join(", ")}</p>` : ""}
        ${rows || `<p class="empty">${esc(t("arc.none"))}</p>`}`;
    }
    if (offset + 50 < d.total) {
      box.insertAdjacentHTML("beforeend", `<button class="btn ghost" id="arc-more">${esc(t("latest.more"))}</button>`);
      box.querySelector("#arc-more").addEventListener("click", () => { offset += 50; load(true); });
    }
  };
  await load(false);
}
