// Investigation mode: search a subject everywhere, then read the results in order
// (timeline, events, outlets, countries, names quoted). Results are kept as case files.
import { $, api, esc, safeUrl, t, toast, ago, countryName, state, scoreBadge, stars, renderReader } from "./app.js";

const GROUPS = ["mainstream", "independent", "foreign", "other", "social"];
const ALL_COUNTRIES = ["FR", "US", "GB", "DE", "ES", "IT", "BE", "CH", "CA", "UA", "RU", "IL", "PS", "LB", "IR", "SY", "TR",
  "CN", "TW", "JP", "KR", "IN", "BR", "AR", "MX", "VE", "DZ", "MA", "TN", "SN", "CI", "ML", "EG", "SA", "PL",
  "NL", "PT", "GR", "HU", "AU", "ZA"];
const DEFAULT_FOREIGN = ["US", "GB", "DE", "ES", "IT", "FR"];
const cache = {};          // id -> finished investigation
let poller = null;

const iso = (d) => d.toISOString().slice(0, 10);
const daysAgo = (n) => iso(new Date(Date.now() - n * 86400000));
const fmtDay = (ts, opts = { day: "numeric", month: "short" }) => new Intl.DateTimeFormat(state.lang, opts).format(new Date(ts * 1000));
const fmtDate = (s) => new Intl.DateTimeFormat(state.lang, { day: "numeric", month: "short", year: "numeric" }).format(new Date(s + "T12:00:00Z"));
const flag = (code) => code && code.length === 2 ? String.fromCodePoint(...[...code.toUpperCase()].map((c) => 0x1f1a5 + c.charCodeAt(0))) : "🌐";
const title = (a) => a.title_tr || a.title;

export async function viewInvestigate(el, parts) {
  clearInterval(poller);
  const [id, sub, aid] = parts;
  if (id && sub === "a") return viewArticle(el, +id, +aid);
  el.innerHTML = `<div class="inv">
    <aside class="inv-side"><h3>${esc(t("inv.files"))}</h3><div id="inv-files"><div class="skeleton"></div></div></aside>
    <section class="inv-main" id="inv-main"></section></div>`;
  loadFiles(id);
  if (id) await showInvestigation($("#inv-main"), +id);
  else renderForm($("#inv-main"));
}

// ---------------------------------------------------------------- case files
async function loadFiles(current) {
  const list = await api("investigations").catch(() => []);
  const box = $("#inv-files");
  if (!box) return;
  box.innerHTML = list.length ? list.map((f) => `<div class="inv-file ${String(f.id) === String(current) ? "active" : ""}">
      <a href="#/investigate/${f.id}"><b>${esc(f.name)}</b>
      <span class="meta">${esc(fmtDate(f.params.date_from))} → ${esc(fmtDate(f.params.date_to))} ·
        ${f.status === "running" ? esc(t("inv.running")) : f.status === "done" ? esc(t("inv.count", { n: f.kept ?? 0 })) : esc(t("inv.failed"))}</span></a>
      <button class="x" data-del="${f.id}" title="${esc(t("inv.delete"))}">×</button></div>`).join("")
    : `<p class="meta">${esc(t("inv.files.empty"))}</p>`;
  box.insertAdjacentHTML("afterbegin", `<a class="btn inv-new" href="#/investigate">＋ ${esc(t("inv.new"))}</a>`);
  box.onclick = async (e) => {
    const del = e.target.closest("[data-del]");
    if (!del) return;
    e.preventDefault();
    if (!confirm(t("inv.delete.confirm"))) return;
    await api("investigations/" + del.dataset.del, { method: "DELETE" });
    delete cache[del.dataset.del];
    if (String(current) === del.dataset.del) location.hash = "#/investigate";
    else loadFiles(current);
  };
}

// ---------------------------------------------------------------- search form
function renderForm(el, p = {}) {
  const home = state.settings.country || "FR";
  const FOREIGN = ALL_COUNTRIES.filter((c) => c !== home);
  const countries = new Set(p.countries?.length ? p.countries : DEFAULT_FOREIGN.filter((c) => c !== home).slice(0, 5));
  const chk = (name, on = true) => `<input type="checkbox" name="${name}" ${p[name] ?? on ? "checked" : ""}>`;
  el.innerHTML = `<form class="form inv-form" id="inv-form">
    <h2 class="section-title">${esc(t("inv.title"))}<small>${esc(t("inv.subtitle"))}</small></h2>
    <div class="grid2">
      <label>${esc(t("inv.all"))}<input name="all" value="${esc(p.all || "")}" placeholder="${esc(t("inv.all.ph"))}" autofocus></label>
      <label>${esc(t("inv.exact"))}<input name="exact" value="${esc(p.exact || "")}" placeholder="${esc(t("inv.exact.ph"))}"></label>
      <label>${esc(t("inv.any"))}<input name="any" value="${esc(p.any || "")}" placeholder="${esc(t("inv.any.ph"))}"></label>
      <label>${esc(t("inv.none"))}<input name="none" value="${esc(p.none || "")}" placeholder="${esc(t("inv.none.ph"))}"></label>
    </div>
    <div class="inv-dates">
      <label>${esc(t("inv.from"))}<input type="date" name="date_from" value="${esc(p.date_from || daysAgo(30))}" max="${iso(new Date())}"></label>
      <label>${esc(t("inv.to"))}<input type="date" name="date_to" value="${esc(p.date_to || iso(new Date()))}" max="${iso(new Date())}"></label>
      <div class="quick">${[[7, "inv.d7"], [30, "inv.d30"], [90, "inv.d90"], [365, "inv.d365"]].map(([n, k]) =>
        `<button type="button" class="chip" data-days="${n}">${esc(t(k))}</button>`).join("")}</div>
    </div>
    <fieldset><legend>${esc(t("inv.where"))}</legend>
      <label class="check">${chk("local")} ${esc(t("inv.src.local"))}</label>
      <label class="check">${chk("google")} ${esc(t("inv.src.google"))}</label>
      <label class="check">${chk("gdelt")} ${esc(t("inv.src.gdelt"))}</label>
      <label class="check">${chk("wikipedia")} ${esc(t("inv.src.wikipedia"))}</label>
      <label class="check">${chk("searx")} ${esc(t("inv.src.searx"))}</label>
      <label class="check">${chk("outlets")} ${esc(t("inv.src.outlets"))}</label>
      <label class="check">${chk("social")} ${esc(t("inv.src.social"))}</label>
      <label class="check">${chk("foreign")} ${esc(t("inv.src.foreign"))}</label>
      <div class="inv-countries" id="inv-countries">${FOREIGN.map((c) =>
        `<button type="button" class="chip" data-country="${c}" aria-pressed="${countries.has(c)}">${flag(c)} ${esc(countryName(c))}</button>`).join("")}</div>
      <label class="check">${chk("auto_countries")} ${esc(t("inv.auto_countries"))}</label>
      <label class="check">${chk("translate")} ${esc(t("inv.translate", { lang: new Intl.DisplayNames([state.lang], { type: "language" }).of(state.lang) }))}</label>
    </fieldset>
    <label>${esc(t("inv.name"))}<input name="name" value="${esc(p.name || "")}" placeholder="${esc(t("inv.name.ph"))}"></label>
    <div><button class="btn" type="submit">🔎 ${esc(t("inv.run"))}</button></div>
    <p class="meta">${esc(t("inv.note"))}</p>
  </form>`;
  const form = $("#inv-form", el);
  form.onclick = (e) => {
    const d = e.target.closest("[data-days]");
    if (d) { form.date_from.value = daysAgo(+d.dataset.days); form.date_to.value = iso(new Date()); }
    const c = e.target.closest("[data-country]");
    if (c) c.setAttribute("aria-pressed", c.getAttribute("aria-pressed") !== "true");
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const body = { lang: state.lang, countries: [...form.querySelectorAll("[data-country][aria-pressed=true]")].map((b) => b.dataset.country) };
    for (const k of ["all", "exact", "any", "none", "date_from", "date_to", "name"]) body[k] = form[k].value;
    for (const k of ["local", "google", "gdelt", "wikipedia", "searx", "outlets", "social", "foreign", "auto_countries", "translate"]) body[k] = form[k].checked;
    if (!body.all.trim() && !body.exact.trim() && !body.any.trim()) return toast(t("inv.need_words"));
    try {
      const r = await api("investigations", { method: "POST", body });
      if (r.reused) sessionStorage.setItem("cp.invReused", JSON.stringify({ id: r.id, body }));
      location.hash = "#/investigate/" + r.id;
    } catch (err) { toast(err.message); }
  };
}

// ---------------------------------------------------------------- progress and results
async function showInvestigation(el, id) {
  let inv = cache[id] || await api("investigations/" + id);
  const reused = JSON.parse(sessionStorage.getItem("cp.invReused") || "null");
  if (reused && String(reused.id) === String(id)) {
    sessionStorage.removeItem("cp.invReused");
    setTimeout(() => {
      const bar = document.createElement("p");
      bar.className = "inv-reused meta";
      bar.innerHTML = `${esc(t("inv.reused"))} <button class="btn ghost small" type="button">${esc(t("inv.reused.force"))}</button>`;
      bar.querySelector("button").onclick = async () => {
        const r = await api("investigations", { method: "POST", body: { ...reused.body, force: true } });
        location.hash = "#/investigate/" + r.id;
      };
      el.prepend(bar);
    }, 0);
  }
  if (inv.status === "running") {
    renderProgress(el, inv);
    poller = setInterval(async () => {
      if (location.hash !== "#/investigate/" + id) return clearInterval(poller);
      inv = await api("investigations/" + id).catch(() => inv);
      if (inv.status === "running") renderProgress(el, inv);
      else { clearInterval(poller); cache[id] = inv; renderResult(el, inv); loadFiles(id); }
    }, 1500);
    return;
  }
  if (inv.status === "done") cache[id] = inv;
  renderResult(el, inv);
}

function stepLabel(s) {
  const [kind, country] = s.label.split(":");
  if (kind === "google") return `Google ${t("inv.news")} · ${flag(country)} ${countryName(country)}`;
  return t("inv.step." + kind);
}
function stepsHtml(steps) {
  const icon = { running: "⏳", done: "✓", error: "⚠", skipped: "–" };
  return `<ul class="inv-steps">${(steps || []).map((s) => `<li class="${esc(s.status)}">${icon[s.status] || ""} ${esc(stepLabel(s))}
    <span class="meta">${s.status === "done" || s.count ? esc(t("inv.count", { n: s.count })) : ""}${s.query && s.label !== "google:" ? ` · « ${esc(s.query)} »` : ""}${s.error ? ` · ${esc(s.error)}` : ""}${s.note ? ` · ${esc(t("inv.gdelt.limit"))}` : ""}${s.networks ? ` · ${esc(Object.entries(s.networks).map(([k, v]) => `${k} ${v}`).concat(Object.keys(s.errors || {}).map((k) => `${k} ⚠`)).join(", "))}` : ""}${s.outlets ? ` · ${esc(t("inv.outlets.answered", { n: s.outlets }))}` : ""}</span></li>`).join("")}</ul>`;
}
function renderProgress(el, inv) {
  el.innerHTML = `<div class="inv-progress"><h2 class="section-title">${esc(inv.name)}<small>${esc(t("inv.searching", { s: inv.seconds || 0 }))}</small></h2>
    ${stepsHtml(inv.steps)}<p class="meta">${esc(t("inv.found", { n: inv.found || 0 }))}</p><div class="skeleton"></div></div>`;
}

function renderResult(el, inv) {
  if (inv.status !== "done") {
    el.innerHTML = `<h2 class="section-title">${esc(inv.name)}</h2>${stepsHtml(inv.steps)}
      <p class="empty">${esc(inv.status === "lost" ? t("inv.lost") : inv.error || t("inv.failed"))}</p>
      <button class="btn" id="inv-again">${esc(t("inv.rerun"))}</button>`;
    $("#inv-again", el).onclick = () => rerun(inv.params);
    return;
  }
  const p = inv.params;
  const arts = inv.articles;
  const outlets = inv.outlets.length;
  const countries = inv.countries.filter((c) => c.code !== "?").length;
  const view = { tab: "events", group: "", country: "", day: "", text: "", sort: "desc", minScore: 0, expanded: false };
  el.innerHTML = `<div class="inv-result">
    <h2 class="section-title">${esc(inv.name)}<small>${esc(fmtDate(p.date_from))} → ${esc(fmtDate(p.date_to))}</small></h2>
    <div class="inv-kpis">
      <div><b>${arts.length}</b><span>${esc(t("inv.k.articles"))}</span></div>
      <div><b>${outlets}</b><span>${esc(t("inv.k.outlets"))}</span></div>
      <div><b>${countries}</b><span>${esc(t("inv.k.countries"))}</span></div>
      <div><b>${inv.events.length}</b><span>${esc(t("inv.k.events"))}</span></div>
      <div class="inv-actions">
        <button class="btn ghost" id="inv-edit">${esc(t("inv.edit"))}</button>
        <button class="btn ghost" id="inv-rerun">${esc(t("inv.rerun"))}</button>
        <button class="btn ghost" id="inv-rename">${esc(t("inv.rename"))}</button>
        <button class="btn ghost" id="inv-md">${esc(t("inv.export"))} .md</button>
        <button class="btn ghost" id="inv-csv">.csv</button>
      </div>
    </div>
    ${refineHtml(inv)}
    <details class="inv-how"><summary>${esc(t("inv.how", { n: inv.found, s: inv.seconds }))}</summary>${stepsHtml(inv.steps)}</details>
    ${inv.context ? contextCard(inv.context) : ""}
    <div id="inv-ai"></div>
    <div class="inv-timeline" id="inv-tl">${timeline(inv)}</div>
    <div class="inv-legend">${GROUPS.filter((g) => inv.groups[g]).map((g) =>
      `<button class="chip g-${g}" data-group="${g}"><span class="gdot ${g}"></span>${esc(t("inv.g." + g))} · ${inv.groups[g]}</button>`).join("")}</div>
    <nav class="admin-tabs inv-tabs">${["events", "articles", "outlets", "countries", "names"].map((k) =>
      `<a href="javascript:void 0" data-tab="${k}">${esc(t("inv.tab." + k))}</a>`).join("")}</nav>
    <div id="inv-body"></div></div>`;

  import("./ai.js").then((m) => m.aiBox($("#inv-ai", el), "investigation", "investigations/" + inv.id));
  const draw = () => {
    el.querySelectorAll("[data-tab]").forEach((a) => a.classList.toggle("active", a.dataset.tab === view.tab));
    el.querySelectorAll("[data-group]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.group === view.group));
    el.querySelectorAll("[data-day]").forEach((b) => b.classList.toggle("sel", b.dataset.day === view.day));
    const body = $("#inv-body", el);
    if (view.tab === "events") body.innerHTML = eventsHtml(inv, view);
    else if (view.tab === "articles") body.innerHTML = articlesHtml(inv, view);
    else if (view.tab === "outlets") body.innerHTML = outletsHtml(inv);
    else if (view.tab === "countries") body.innerHTML = countriesHtml(inv);
    else body.innerHTML = namesHtml(inv);
  };
  el.onclick = (e) => {
    const tab = e.target.closest("[data-tab]");
    const grp = e.target.closest("[data-group]");
    const day = e.target.closest("[data-day]");
    const ctry = e.target.closest("[data-ctry]");
    const name = e.target.closest("[data-name]");
    const more = e.target.closest("[data-more]");
    if (tab) { view.tab = tab.dataset.tab; draw(); }
    else if (grp) { view.group = view.group === grp.dataset.group ? "" : grp.dataset.group; view.tab = view.tab === "events" || view.tab === "articles" ? view.tab : "articles"; draw(); }
    else if (day) { view.day = view.day === day.dataset.day ? "" : day.dataset.day; view.tab = "articles"; draw(); }
    else if (ctry) { view.country = ctry.dataset.ctry; view.tab = "articles"; draw(); }
    else if (name) { view.text = name.dataset.name; view.tab = "articles"; draw(); }
    else if (more) { view.expanded = true; draw(); }
    else if (e.target.id === "inv-clear") { Object.assign(view, { group: "", country: "", day: "", text: "" }); draw(); }
  };
  el.oninput = (e) => {
    if (e.target.id === "inv-q") { view.text = e.target.value; const pos = e.target.selectionStart; draw(); const q = $("#inv-q", el); q.focus(); q.setSelectionRange(pos, pos); }
  };
  el.onchange = (e) => {
    if (e.target.id === "inv-sort") { view.sort = e.target.value; draw(); }
    if (e.target.id === "inv-ctry") { view.country = e.target.value; draw(); }
    if (e.target.id === "inv-min") { view.minScore = +e.target.value; draw(); }
  };
  $("#inv-edit", el).onclick = () => renderForm(el, p);
  $("#inv-rerun", el).onclick = () => rerun(p);
  el.querySelector(".inv-refine")?.addEventListener("click", (e) => {
    const b = e.target.closest("[data-word],[data-from]"); if (!b) return;
    if (b.dataset.word) rerun({ ...p, all: `${p.all} "${b.dataset.word}"`.trim(), name: `${inv.name} · ${b.dataset.word}` });
    else rerun({ ...p, date_from: b.dataset.from, date_to: b.dataset.to, name: `${inv.name} · ${fmtDate(b.dataset.from)}` });
  });
  $("#inv-rename", el).onclick = async () => {
    const name = prompt(t("inv.rename"), inv.name);
    if (!name) return;
    await api("investigations/" + inv.id, { method: "PUT", body: { name } });
    inv.name = name; renderResult(el, inv); loadFiles(inv.id);
  };
  $("#inv-md", el).onclick = () => download(`${slug(inv.name)}.md`, markdown(inv), "text/markdown");
  $("#inv-csv", el).onclick = () => download(`${slug(inv.name)}.csv`, csv(inv), "text/csv");
  draw();
}

function refineHtml(inv) {
  const r = inv.refine;
  if (!r) return "";
  return `<div class="inv-refine"><p><b>${esc(t("inv.refine.title", { n: r.total }))}</b>
    ${r.trimmed ? esc(t("inv.refine.trimmed", { n: r.trimmed })) : ""} ${esc(t("inv.refine.help"))}</p>
    ${r.words.length ? `<div><span class="meta">${esc(t("inv.refine.words"))}</span> ${r.words.map((w) => `<button class="chip" data-word="${esc(w)}">+ ${esc(w)}</button>`).join(" ")}</div>` : ""}
    ${r.periods.length ? `<div><span class="meta">${esc(t("inv.refine.periods"))}</span> ${r.periods.map((x) => `<button class="chip" data-from="${esc(x.from)}" data-to="${esc(x.to)}">${esc(fmtDate(x.from))} → ${esc(fmtDate(x.to))} (${x.count})</button>`).join(" ")}</div>` : ""}
  </div>`;
}

async function rerun(p) {
  const r = await api("investigations", { method: "POST", body: { ...p, lang: state.lang } });
  location.hash = "#/investigate/" + r.id;
}

function contextCard(c) {
  return `<div class="inv-context">${c.image ? `<img src="${safeUrl(c.image)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}
    <div><div class="kicker">${esc(t("inv.context"))}</div><h3><a href="${safeUrl(c.url)}" target="_blank" rel="noopener">${esc(c.title)}</a></h3>
    <p>${esc(c.extract.length > 600 ? c.extract.slice(0, 597) + "…" : c.extract)}</p>
    ${c.others?.length ? `<p class="meta">${esc(t("inv.context.more"))} ${c.others.map((o) => `<a href="${safeUrl(o.url)}" target="_blank" rel="noopener">${esc(o.title)}</a>`).join(" · ")}</p>` : ""}</div></div>`;
}

function timeline(inv) {
  let days = inv.timeline;
  // more than ~4 months: one bar per week
  if (days.length > 120) {
    const weeks = [];
    for (let i = 0; i < days.length; i += 7) {
      const chunk = days.slice(i, i + 7);
      const w = { day: chunk[0].day, to: chunk[chunk.length - 1].day };
      for (const g of GROUPS) w[g] = chunk.reduce((n, d) => n + d[g], 0);
      weeks.push(w);
    }
    days = weeks;
  }
  const max = Math.max(1, ...days.map((d) => GROUPS.reduce((n, g) => n + d[g], 0)));
  const bars = days.map((d) => {
    const total = GROUPS.reduce((n, g) => n + d[g], 0);
    const segs = GROUPS.map((g) => d[g] ? `<span class="seg ${g}" style="height:${(100 * d[g]) / max}%"></span>` : "").join("");
    const label = d.to ? `${fmtDate(d.day)} → ${fmtDate(d.to)}` : fmtDate(d.day);
    return `<button class="bar" data-day="${d.to ? "" : d.day}" title="${esc(label)} · ${total}">${segs}</button>`;
  }).join("");
  return `<div class="tl-bars" style="--n:${days.length}">${bars}</div>
    <div class="tl-axis"><span>${esc(fmtDate(days[0].day))}</span><span>${esc(t("inv.tl.max", { n: max }))}</span><span>${esc(fmtDate((days.at(-1).to || days.at(-1).day)))}</span></div>`;
}

function line(inv, a, { showGroup = true } = {}) {
  const src = a.source_id ? state.sourceMap[a.source_id] : null;
  const href = a.local_id ? `#/read/${a.local_id}` : a.via_google || a.social ? a.url : `#/investigate/${inv.id}/a/${a.id}`;
  const ext = (a.via_google || a.social) && !a.local_id;
  return `<div class="inv-art">
    <div class="src">${showGroup ? `<span class="gdot ${esc(a.group)}"></span>` : ""}${a.country ? `<span title="${esc(countryName(a.country))}">${flag(a.country)}</span>` : ""}
      <b>${esc(a.source_name)}</b>${scoreBadge(src)}${stars(src?.trust)}<span class="meta">${a.date_unknown ? "" : esc(fmtDay(a.published, { day: "numeric", month: "short", year: "numeric" }))}${a.via ? ` · ${esc(t("inv.via", { e: a.via }))}` : ""}</span></div>
    <a href="${ext ? safeUrl(href) : href}" ${ext ? 'target="_blank" rel="noopener"' : ""}>${esc(title(a))}${ext ? " ↗" : ""}</a>
    ${a.title_tr ? `<div class="meta orig">${esc(a.title)}</div>` : ""}
    ${a.summary ? `<p>${esc(a.summary.length > 220 ? a.summary.slice(0, 217) + "…" : a.summary)}</p>` : ""}</div>`;
}

function eventsHtml(inv, view) {
  const byId = inv.articles;
  let events = inv.events;
  if (view.group) events = events.filter((e) => e.groups[view.group]);
  const shown = view.expanded ? events : events.slice(0, 25);
  if (!events.length) return `<p class="empty">${esc(t("inv.events.none"))}</p>`;
  return `<p class="meta">${esc(t("inv.events.note"))}</p>` + shown.map((ev) => {
    const cols = GROUPS.filter((g) => ev.groups[g]).map((g) => `<div class="inv-col ${g}"><div class="pv-h">${esc(t("inv.g." + g))} · ${ev.groups[g]}</div>
      ${ev.articles.map((i) => byId[i]).filter((a) => a.group === g).slice(0, 6).map((a) => line(inv, a, { showGroup: false })).join("")}</div>`).join("");
    const span = fmtDay(ev.first_ts) === fmtDay(ev.last_ts) ? fmtDay(ev.first_ts) : `${fmtDay(ev.first_ts)} → ${fmtDay(ev.last_ts)}`;
    return `<section class="inv-event"><div class="inv-event-h"><span class="date">${esc(span)}</span>
      <h3>${esc(ev.title)}</h3><span class="meta">${esc(t("inv.event.meta", { a: ev.articles.length, o: ev.outlets }))} ${ev.countries.map(flag).join(" ")}</span></div>
      <div class="inv-cols">${cols}</div></section>`;
  }).join("") + (shown.length < events.length ? `<button class="btn ghost" data-more>${esc(t("inv.more", { n: events.length - shown.length }))}</button>` : "");
}

function articlesHtml(inv, view) {
  let list = inv.articles;
  if (view.group) list = list.filter((a) => a.group === view.group);
  if (view.country) list = list.filter((a) => (a.country || "?") === view.country);
  if (view.day) list = list.filter((a) => new Date(a.published * 1000).toISOString().slice(0, 10) === view.day);
  if (view.text) {
    const q = view.text.toLowerCase();
    list = list.filter((a) => (title(a) + " " + a.title + " " + (a.summary || "") + " " + a.source_name).toLowerCase().includes(q));
  }
  const trustOf = (a) => (a.source_id && state.sourceMap[a.source_id]?.trust) || 0;
  if (view.minScore) list = list.filter((a) => (a.score || 0) >= view.minScore);
  list = [...list].sort((a, b) => view.sort === "asc" ? a.published - b.published
    : view.sort === "independence" ? (b.score || 0) - (a.score || 0) || b.published - a.published
    : view.sort === "trust" ? trustOf(b) - trustOf(a) || b.published - a.published
    : b.published - a.published);
  const filters = [view.group && t("inv.g." + view.group), view.country && countryName(view.country), view.day && fmtDate(view.day)].filter(Boolean);
  const ctry = inv.countries.map((c) => `<option value="${esc(c.code)}" ${view.country === c.code ? "selected" : ""}>${c.code === "?" ? "?" : esc(countryName(c.code))} (${c.count})</option>`).join("");
  const shown = view.expanded ? list : list.slice(0, 150);
  return `<div class="inv-filters"><input id="inv-q" type="search" placeholder="${esc(t("inv.filter"))}" value="${esc(view.text)}">
      <select id="inv-ctry"><option value="">${esc(t("inv.allcountries"))}</option>${ctry}</select>
      <select id="inv-sort"><option value="desc" ${view.sort === "desc" ? "selected" : ""}>${esc(t("inv.sort.desc"))}</option><option value="asc" ${view.sort === "asc" ? "selected" : ""}>${esc(t("inv.sort.asc"))}</option>
        <option value="independence" ${view.sort === "independence" ? "selected" : ""}>${esc(t("sort.independence"))}</option>
        <option value="trust" ${view.sort === "trust" ? "selected" : ""}>${esc(t("sort.trust"))}</option></select>
      <select id="inv-min">${[0, 40, 50, 65, 80].map((n) => `<option value="${n}" ${view.minScore === n ? "selected" : ""}>${esc(n ? t("sort.min.n", { n }) : t("sort.min.all"))}</option>`).join("")}</select>
      ${filters.length ? `<button class="chip" id="inv-clear">✕ ${esc(filters.join(" · "))}</button>` : ""}
      <span class="meta">${esc(t("inv.count", { n: list.length }))}</span></div>
    <div class="inv-list">${shown.map((a) => line(inv, a)).join("") || `<p class="empty">${esc(t("inv.none.found"))}</p>`}</div>
    ${shown.length < list.length ? `<button class="btn ghost" data-more>${esc(t("inv.more", { n: list.length - shown.length }))}</button>` : ""}`;
}

function outletsHtml(inv) {
  return `<table class="inv-table"><thead><tr><th>${esc(t("inv.col.outlet"))}</th><th>${esc(t("inv.col.side"))}</th><th>${esc(t("inv.col.country"))}</th>
    <th>${esc(t("inv.col.score"))}</th><th>${esc(t("inv.col.articles"))}</th><th>${esc(t("inv.col.period"))}</th></tr></thead><tbody>
    ${inv.outlets.map((o) => `<tr><td><b>${esc(o.name)}</b>${o.domain && o.domain !== o.name ? `<div class="meta">${esc(o.domain)}</div>` : ""}</td>
      <td><span class="gdot ${esc(o.group)}"></span>${esc(t("inv.g." + o.group))}</td>
      <td>${o.country ? `${flag(o.country)} ${esc(countryName(o.country))}` : "–"}</td>
      <td>${o.source_id ? scoreBadge(state.sourceMap[o.source_id]) : "–"}</td><td>${o.count}</td>
      <td class="meta">${esc(fmtDay(o.first_ts))}${o.first_ts !== o.last_ts ? " → " + esc(fmtDay(o.last_ts)) : ""}</td></tr>`).join("")}</tbody></table>`;
}

function countriesHtml(inv) {
  const max = Math.max(1, ...inv.countries.map((c) => c.count));
  return `<div class="inv-bars">${inv.countries.map((c) => `<button class="inv-hbar" data-ctry="${esc(c.code)}">
    <span class="lbl">${flag(c.code === "?" ? "" : c.code)} ${c.code === "?" ? esc(t("inv.unknown")) : esc(countryName(c.code))}</span>
    <span class="track"><span style="width:${(100 * c.count) / max}%"></span></span><span class="n">${c.count}</span></button>`).join("")}</div>`;
}

function namesHtml(inv) {
  if (!inv.names.length) return `<p class="empty">${esc(t("inv.names.none"))}</p>`;
  const max = Math.max(...inv.names.map((n) => n.count));
  return `<p class="meta">${esc(t("inv.names.note"))}</p><div class="inv-names">${inv.names.map((n) =>
    `<button class="chip" data-name="${esc(n.name)}" style="font-size:${13 + (10 * n.count) / max}px">${esc(n.name)} <span class="meta">${n.count}</span></button>`).join("")}</div>`;
}

// ---------------------------------------------------------------- export
const slug = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 50) || "enquete";
function download(name, text, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: type + ";charset=utf-8" }));
  a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function markdown(inv) {
  const p = inv.params;
  const d = (ts) => new Date(ts * 1000).toISOString().slice(0, 10);
  let md = `# ${inv.name}\n\n${t("inv.k.articles")} : ${inv.articles.length} · ${t("inv.k.outlets")} : ${inv.outlets.length} · ${p.date_from} → ${p.date_to}\n\n`;
  if (inv.context) md += `> ${inv.context.extract}\n> — [${inv.context.title}](${inv.context.url})\n\n`;
  md += `## ${t("inv.tab.events")}\n\n`;
  for (const ev of inv.events) {
    md += `### ${d(ev.first_ts)} · ${ev.title}\n\n`;
    for (const i of ev.articles) {
      const a = inv.articles[i];
      md += `- ${t("inv.g." + a.group)} · **${a.source_name}** · [${title(a)}](${a.url})${a.title_tr ? ` _(${a.title})_` : ""}\n`;
    }
    md += "\n";
  }
  md += `## ${t("inv.tab.articles")}\n\n`;
  for (const a of [...inv.articles].sort((x, y) => y.published - x.published)) {
    md += `- ${d(a.published)} · **${a.source_name}**${a.country ? ` (${a.country})` : ""} · [${title(a)}](${a.url})\n`;
  }
  return md;
}
function csv(inv) {
  const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const rows = [["date", "outlet", "domain", "side", "country", "lang", "score", "title", "translated_title", "url"].join(",")];
  for (const a of inv.articles) {
    rows.push([new Date(a.published * 1000).toISOString(), a.source_name, a.domain, a.group, a.country, a.lang, a.score,
      a.title, a.title_tr, a.url].map(q).join(","));
  }
  return rows.join("\n");
}

// ---------------------------------------------------------------- reader for a result
async function viewArticle(el, id, aid) {
  const inv = cache[id] || (cache[id] = await api("investigations/" + id));
  const a = inv.articles?.[aid];
  if (!a) throw new Error("not found");
  const src = a.source_id ? state.sourceMap[a.source_id] : null;
  const qs = new URLSearchParams({ url: a.url, title: a.title });
  if (a.lang) qs.set("lang", a.lang);
  const extra = `<a class="btn" href="#/investigate/${id}">${esc(t("inv.back"))}</a>`;
  const r = await api("read?" + qs);
  renderReader(el, a, r, { src, extra });
  const wantTr = localStorage.getItem("cp.translate") !== "0" && a.lang !== state.lang && !r.empty;
  if (wantTr) {
    qs.set("translate", state.lang);
    const tr = await api("read?" + qs).catch(() => null);
    if (tr && location.hash === `#/investigate/${id}/a/${aid}`) renderReader(el, a, tr, { src, extra });
  }
}
