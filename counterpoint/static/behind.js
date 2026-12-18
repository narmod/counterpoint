// Behind the news: copies of the same text, headlines changed after publication, outlets compared,
// and one outlet's page. No AI: computed from the articles collected.
import { api, esc, t, ago, state, safeUrl, countryName } from "./app.js";

let fq = () => "";

const name = (id, fallback) => state.sourceMap[id]?.name || fallback || id;
const camp = (id) => state.sourceMap[id]?.camp || "";
const when = (ts) => new Date(ts * 1000).toLocaleString(state.lang, { weekday: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const pct = (x) => Math.round((x || 0) * 100) + " %";
const delay = (m) => m == null ? "–" : m < 1 ? t("bh.first") : m < 90 ? `+${m} min` : m < 2880 ? `+${Math.round(m / 60)} h` : `+${Math.round(m / 1440)} j`;
const outletLink = (id, label) => `<a class="outlet ${esc(camp(id))}" href="#/source/${esc(id)}">${esc(label || name(id))}</a>`;

function tabs(active) {
  return `<nav class="subnav">${["copies", "changes", "outlets"].map((k) =>
    `<a href="#/behind/${k}" class="${k === active ? "active" : ""}">${esc(t("bh.tab." + k))}</a>`).join("")}</nav>`;
}

async function viewCopies(el) {
  const groups = await api("copies?" + fq());
  const total = groups.reduce((n, g) => n + g.articles.length - 1, 0);
  el.insertAdjacentHTML("beforeend", `<p class="intro">${esc(t("bh.copies.intro"))}</p>
    <p class="meta">${esc(t("bh.copies.count", { g: groups.length, n: total }))}</p>
    ${groups.map((g) => `<article class="copy-group">
      <div class="kicker">${esc(t("bh.copies.outlets", { n: g.outlets }))}${g.wire ? ` · ${esc(t("bh.copies.wire", { w: g.wire }))}` : ""}</div>
      <h3><a href="${safeUrl(g.articles[0].url)}" target="_blank" rel="noopener">${esc(g.articles[0].title)}</a></h3>
      <ol class="copy-list">${g.articles.map((a, i) => `<li>
        ${outletLink(a.source_id, a.source_name)} <span class="meta">${esc(when(a.published))}${i === 0 ? ` · ${esc(t("bh.copies.firstseen"))}` : ` · ${Math.round(a.similarity * 100)} % ${esc(t("bh.copies.same"))}`}${a.wire ? ` · ${esc(t("bh.copies.credit", { w: a.wire }))}` : ""}</span>
        ${i ? `<div class="copy-title"><a href="${safeUrl(a.url)}" target="_blank" rel="noopener">${esc(a.title)}</a></div>` : ""}</li>`).join("")}</ol>
    </article>`).join("") || `<p class="empty">${esc(t("bh.none"))}</p>`}`);
}

function diffTitle(a, b) {
  // words removed (struck) and added (marked) between two versions of a headline
  const wa = (a || "").split(/\s+/), wb = (b || "").split(/\s+/);
  const sa = new Set(wa), sb = new Set(wb);
  return {
    before: wa.map((w) => sb.has(w) ? esc(w) : `<del>${esc(w)}</del>`).join(" "),
    after: wb.map((w) => sa.has(w) ? esc(w) : `<ins>${esc(w)}</ins>`).join(" "),
  };
}

async function viewChanges(el, source) {
  const rows = await api("headline-changes?" + (source ? "source=" + encodeURIComponent(source) : fq()));
  el.insertAdjacentHTML("beforeend", `${source ? "" : `<p class="intro">${esc(t("bh.changes.intro"))}</p>`}
    ${rows.map((r) => `<article class="change">
      <div class="meta">${outletLink(r.source_id, r.source_name)} · ${esc(t("bh.changes.published", { d: when(r.published) }))} · <a href="${safeUrl(r.url)}" target="_blank" rel="noopener">${esc(t("bh.changes.open"))} ↗</a></div>
      <ol class="versions">${r.versions.map((v, i) => {
        const prev = r.versions[i - 1];
        const d = prev ? diffTitle(prev.title, v.title) : null;
        return `<li><span class="meta">${esc(i ? when(v.ts) : t("bh.changes.original"))}</span>
          <div class="v-title">${d ? d.after : esc(v.title)}</div>
          ${v.summary && i ? `<div class="v-sum">${esc(v.summary)}</div>` : ""}</li>`;
      }).join("")}</ol></article>`).join("") || `<p class="empty">${esc(t("bh.changes.none"))}</p>`}`);
}

async function viewOutlets(el) {
  const rows = await api("outlets");
  let sort = sessionStorage.getItem("cp.bhSort") || "articles";
  const keys = ["articles", "original_share", "copied_from", "wire_credit", "median_delay_min", "title_changes", "score"];
  const draw = () => {
    const sorted = [...rows].sort((a, b) => sort === "median_delay_min" ? (a[sort] ?? 1e9) - (b[sort] ?? 1e9) : (b[sort] ?? -1) - (a[sort] ?? -1));
    el.querySelector("#outlets-table").innerHTML = `<thead><tr><th>${esc(t("bh.col.name"))}</th>${keys.map((k) =>
      `<th><button data-sort="${k}" class="${k === sort ? "active" : ""}" title="${esc(t("bh.col." + k + ".help"))}">${esc(t("bh.col." + k))}</button></th>`).join("")}</tr></thead>
      <tbody>${sorted.map((r) => `<tr><td>${outletLink(r.id, r.name)}</td><td>${r.articles}</td><td>${pct(r.original_share)}</td>
        <td>${r.copied_from || ""}</td><td>${r.wire_credit || ""}</td><td>${esc(delay(r.median_delay_min))}</td>
        <td>${r.title_changes || ""}</td><td>${r.score ?? ""}</td></tr>`).join("")}</tbody>`;
  };
  el.insertAdjacentHTML("beforeend", `<p class="intro">${esc(t("bh.outlets.intro"))}</p>
    <div class="table-wrap"><table class="admin-table outlets" id="outlets-table"></table></div>`);
  draw();
  el.addEventListener("click", (e) => {
    const b = e.target.closest("[data-sort]");
    if (!b) return;
    sort = b.dataset.sort; sessionStorage.setItem("cp.bhSort", sort); draw();
  });
}

export async function viewBehind(el, args, filterQuery) {
  if (filterQuery) fq = filterQuery;
  const tab = ["copies", "changes", "outlets"].includes(args[0]) ? args[0] : "copies";
  el.innerHTML = `<h2 class="section-title">${esc(t("bh.title"))}</h2>${tabs(tab)}`;
  if (tab === "copies") await viewCopies(el);
  else if (tab === "changes") await viewChanges(el);
  else await viewOutlets(el);
}

// ---------- one outlet ----------
function whoPays(src, furtherList) {
  const ind = src.independence || {};
  const o = src.owners || {};
  const chain = (o.chain || []).map((c) => `<li>${esc(c.owner)} → ${esc(c.owned)}${c.share != null ? ` <span class="meta">${c.share} %</span>` : ""}${c.kind ? ` <span class="meta">· ${esc(t("md.kind." + c.kind))}</span>` : ""}</li>`).join("");
  const facts = [
    [t("md.col.country"), src.country ? countryName(src.country) : t("md.intl")],
    [t("md.col.scope"), src.scope ? t("scope." + src.scope) : "–"],
    [t("md.col.funding"), src.funding?.model ? t("md.fund." + src.funding.model) : "–"],
    [t("md.col.paywall"), t("paywall." + (src.paywall || "unknown"))],
    [t("md.col.score"), ind.score != null ? `${ind.score} / 100 · ${t("score.confidence." + ind.confidence)}` : "–"],
  ];
  return `<section class="who-pays"><h3 class="bs-h plain">${esc(t("md.whopays"))}</h3>
    <dl class="facts">${facts.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
    ${(o.ultimate || []).length ? `<p><b>${esc(t("score.owners"))}</b> : ${o.ultimate.map((u) => `${esc(u.name)} <span class="meta">(${esc(t("md.kind." + u.kind))}${u.share < 1 ? `, ${Math.round(u.share * 100)} %` : ""})</span>`).join(", ")}</p>` : `<p class="meta">${esc(t("md.noowner.long"))}</p>`}
    ${o.from === "wikidata" ? `<p class="meta">${esc(t("md.fromwd"))}</p>` : ""}
    ${src.state_media ? `<p>${esc(t("md.smm", { y: src.state_media.year, c: t("md.smm." + src.state_media.class) }))} · <a href="${safeUrl(src.state_media.url)}" target="_blank" rel="noopener">${esc(src.state_media.entity)} ↗</a></p>` : ""}
    ${chain ? `<details><summary>${esc(t("md.chain"))}</summary><ul class="chain">${chain}</ul>${o.credit ? `<p class="meta">${typeof o.credit === "object" ? (o.credit.url ? `<a href="${esc(o.credit.url)}" target="_blank" rel="noopener">${esc(o.credit.name || o.credit.url)}</a>` : esc(o.credit.name || "")) : esc(o.credit)}</p>` : ""}</details>` : ""}
    ${(ind.reasons || []).length ? `<details><summary>${esc(t("md.reasons"))}</summary><ul>${ind.reasons.map((r) => `<li>${esc(t("score.reason." + r.key))}${typeof r.value === "number" && (r.key.startsWith("owner") || r.key.startsWith("smm") || r.key === "press_aid") ? ` <b>${r.value > 0 ? "+" : ""}${r.value}</b>` : ""}</li>`).join("")}</ul></details>` : ""}
    ${(furtherList || []).length ? `<h4>${esc(t("md.more"))}</h4><ul class="further">${furtherList.map((f) => `<li><a href="${safeUrl(f.url)}" target="_blank" rel="noopener">${esc(t("md.src." + f.key))} ↗</a></li>`).join("")}</ul>` : ""}
  </section>`;
}

export async function viewSource(el, id) {
  const s = await api(`sources/${encodeURIComponent(id)}/stats`);
  const src = s.source;
  const bar = (v, max) => `<span class="hbar"><span style="width:${Math.round(100 * v / (max || 1))}%"></span></span>`;
  const themes = (s.themes || []).filter((x) => x.share || x.others).slice(0, 11);
  const maxShare = Math.max(0.01, ...themes.map((x) => Math.max(x.share, x.others)));
  const maxH = Math.max(1, ...(s.hours || []));
  el.innerHTML = `<a class="back" href="#/media">← ${esc(t("md.title"))}</a>
    <div class="kicker" style="margin-top:12px">${esc(t("camp." + (src.camp || "mainstream")))}</div>
    <h1 class="src-title">${esc(src.name)} ${src.independence ? `<button class="score" data-score="${esc(src.id)}">${src.independence.score}</button>` : ""}</h1>
    <p class="meta"><a href="${safeUrl(src.site)}" target="_blank" rel="noopener">${esc((src.site || "").replace(/^https?:\/\//, ""))} ↗</a> · ${esc(t("bh.src.window", { d: s.days }))}</p>
    ${whoPays(src, s.further)}
    ${!s.articles ? `<p class="empty">${esc(t("bh.src.empty"))}</p>` : `
    <div class="kpis">
      <div><b>${s.articles}</b><span>${esc(t("bh.src.articles", { n: s.per_day }))}</span></div>
      <div><b>${pct(s.original_share)}</b><span>${esc(t("bh.src.original", { n: s.copies }))}</span></div>
      <div><b>${s.wire_credit}</b><span>${esc(t("bh.src.wire"))}</span></div>
      <div><b>${esc(delay(s.median_delay_min))}</b><span>${esc(t("bh.src.delay", { n: s.first_count || 0 }))}</span></div>
      <div><b>${s.topics_covered} / ${s.topics_total}</b><span>${esc(t("bh.src.topics"))}</span></div>
      <div><b>${s.title_changes}</b><span>${esc(t("bh.src.changes"))}</span></div>
    </div>
    <div class="grid2">
      <section><h3 class="bs-h plain">${esc(t("bh.src.themes"))}</h3>
        <table class="themes-table">${themes.map((x) => `<tr><td>${esc(t("theme." + x.theme))}</td>
          <td>${bar(x.share, maxShare)} ${pct(x.share)}</td><td class="meta">${esc(t("bh.src.others"))} ${pct(x.others)}</td></tr>`).join("")}</table></section>
      <section><h3 class="bs-h plain">${esc(t("bh.src.words"))}</h3>
        <p class="words">${(s.words || []).map((w) => `<span class="chip">${esc(w)}</span>`).join(" ") || `<span class="meta">–</span>`}</p>
        <h3 class="bs-h plain">${esc(t("bh.src.hours"))}</h3>
        <div class="hours">${(s.hours || []).map((n, h) => `<span title="${h} h : ${n}" style="height:${Math.round(100 * n / maxH)}%"></span>`).join("")}</div>
        <div class="hours-axis meta"><span>0 h</span><span>6 h</span><span>12 h</span><span>18 h</span><span>23 h</span></div></section>
    </div>
    ${s.ignored ? `<section><h3 class="bs-h plain">${esc(t("bh.src.ignored"))}</h3><ul class="ignored">${s.ignored.map((x) =>
      `<li><a href="#/topic/${x.id}">${esc(x.title)}</a> <span class="meta">${esc(t("bs.outlets", { n: x.outlets }))}</span></li>`).join("") || `<li class="meta">–</li>`}</ul></section>` : ""}
    <section id="src-changes"><h3 class="bs-h plain">${esc(t("bh.tab.changes"))}</h3></section>`}`;
  if (s.articles) await viewChanges(el.querySelector("#src-changes"), id);
}
