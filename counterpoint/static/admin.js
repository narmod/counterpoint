// Admin page: edit every source (identity, feeds, owners, funding), advanced settings,
// the independence scale, and save / restore the whole configuration.
import { $, esc, safeUrl, t, toast, ago, countryName, state, loadSources } from "./app.js";

const THEMES = ["", "politics", "geopolitics", "economy", "health", "tech", "science", "environment",
  "society", "crime", "sport", "culture"];
const CAMPS = ["mainstream", "independent"];
const SCOPES = ["local", "regional", "national", "international"];
const PAYWALLS = ["none", "partial", "full", "unknown"];
const MODELS = ["reader_funded", "donation_funded", "mixed", "ad_funded", "public_service", "unknown"];
const SHARES = ["readers", "donations", "foundation", "advertising", "state", "owner", "other"];

async function aapi(path, opts = {}) {
  const res = await fetch("api/admin/" + path, {
    ...opts,
    headers: { "Content-Type": "application/json", "X-Admin-Password": sessionStorage.getItem("cp.admin") || "" },
    body: opts.body && typeof opts.body !== "string" ? JSON.stringify(opts.body) : opts.body,
  });
  if (res.status === 401) { sessionStorage.removeItem("cp.admin"); throw new Error(t("admin.auth.wrong")); }
  if (!res.ok) {
    let msg = await res.text();
    try { msg = JSON.parse(msg).detail || msg; } catch { /* plain text */ }
    throw new Error(msg || res.statusText);
  }
  return res.json();
}

const opt = (v, cur, label) => `<option value="${esc(v)}" ${String(v) === String(cur ?? "") ? "selected" : ""}>${esc(label)}</option>`;
const field = (label, html, help = "") => `<label>${esc(label)}${html}${help ? `<span class="help">${esc(help)}</span>` : ""}</label>`;
const input = (name, value, type = "text", extra = "") => `<input type="${type}" name="${name}" value="${esc(value ?? "")}" ${extra}>`;

function feedStatus(f) {
  const st = f.state;
  if (!st) return `<span class="fstate unk">${esc(t("admin.feed.never"))}</span>`;
  if (st.last_error) return `<span class="fstate bad" title="${esc(st.last_error)}">${esc(t("admin.feed.error"))} · ${esc(st.last_error)}</span>`;
  return `<span class="fstate ok">${esc(t("admin.feed.ok", { n: st.last_count ?? 0 }))}${st.last_ok ? " · " + ago(st.last_ok) : ""}</span>`;
}

// ---------------------------------------------------------------- entry point
export async function viewAdmin(el, tab = "sources") {
  const auth = await aapi("auth").catch(() => ({ required: true, ok: false }));
  if (!auth.ok) return askPassword(el, tab, auth.required);
  el.innerHTML = `<div class="admin">
    <h2 class="section-title">${esc(t("admin.title"))}<small>${esc(t("admin.subtitle"))}</small></h2>
    <nav class="admin-tabs">${["sources", "settings", "scale", "translator", "ai", "notify", "users", "backup"].map((k) =>
      `<a href="#/admin/${k}" class="${k === tab ? "active" : ""}">${esc(t("admin.tab." + k))}</a>`).join("")}</nav>
    <div id="admin-body">${'<div class="skeleton"></div>'}</div></div>`;
  const body = $("#admin-body");
  try {
    if (tab === "settings") await tabSettings(body);
    else if (tab === "scale") await tabScale(body);
    else if (tab === "backup") tabBackup(body);
    else if (tab === "users") await tabUsers(body);
    else if (tab === "translator") await tabTranslator(body);
    else if (tab === "ai") await tabAI(body);
    else if (tab === "notify") await tabNotify(body);
    else await tabSources(body);
  } catch (err) {
    body.innerHTML = `<p class="empty">${esc(err.message)}</p>`;
  }
}

function askPassword(el, tab) {
  el.innerHTML = `<form class="form" id="pw"><h2 class="section-title">${esc(t("admin.title"))}</h2>
    ${field(t("admin.auth.password"), input("pw", "", "password", 'autocomplete="current-password" required'), t("admin.auth.help"))}
    <div><button class="btn" type="submit">${esc(t("admin.auth.enter"))}</button></div></form>`;
  $("#pw").addEventListener("submit", (e) => {
    e.preventDefault();
    sessionStorage.setItem("cp.admin", e.target.pw.value);
    viewAdmin(el, tab).catch((err) => toast(err.message));
  });
}

// ---------------------------------------------------------------- sources
async function tabSources(body) {
  const sources = await aapi("sources");
  const row = (s) => {
    const bad = s.feeds.filter((f) => f.state?.last_error).length;
    const ok = s.feeds.filter((f) => f.state && !f.state.last_error).length;
    const flag = !s.feeds.length ? `<span class="fstate unk">${esc(t("sources.nofeed"))}</span>`
      : bad ? `<span class="fstate bad">${esc(t("admin.feeds.bad", { n: bad, total: s.feeds.length }))}</span>`
      : ok ? `<span class="fstate ok">${esc(t("admin.feeds.count", { n: ok }))}</span>`
      : `<span class="fstate unk">${esc(t("admin.feeds.unread", { n: s.feeds.length }))}</span>`;
    return `<tr data-name="${esc((s.name + " " + s.id).toLowerCase())}" data-cc="${esc(s.country || "?")}">
      <td><b>${esc(s.name)}</b>${s.custom ? ` <span class="pill">${esc(t("admin.custom"))}</span>` : ""}${s.overridden ? ` <span class="pill">${esc(t("admin.modified"))}</span>` : ""}
        <div class="meta">${s.country ? esc(countryName(s.country)) + " · " : ""}${esc(t("camp." + s.camp + ".short"))} · ${esc(t("scope." + s.scope))}${s.enabled ? "" : " · " + esc(t("admin.disabled"))}</div></td>
      <td>${flag}</td>
      <td class="num">${s.articles}</td>
      <td class="num">${s.independence?.score ?? ""}</td>
      <td><button class="btn ghost" data-edit="${esc(s.id)}">${esc(t("admin.edit"))}</button></td></tr>`;
  };
  const ccs = [...new Set(sources.map((s) => s.country || "?"))].sort((a, b) => countryName(a).localeCompare(countryName(b), state.lang));
  body.innerHTML = `<div class="admin-bar"><input class="search" type="search" id="filter" placeholder="${esc(t("admin.search"))}">
      <select id="fcountry"><option value="">${esc(t("sources.allcountries"))}</option>${ccs.map((c) => `<option value="${esc(c)}">${c === "?" ? "?" : esc(countryName(c))}</option>`).join("")}</select>
      <button class="btn ghost" id="check">${esc(t("admin.check"))}</button>
      <button class="btn" id="new">${esc(t("admin.new"))}</button></div>
    <table class="admin-table"><thead><tr><th>${esc(t("admin.col.source"))}</th><th>${esc(t("admin.col.feeds"))}</th>
      <th class="num">${esc(t("admin.col.articles"))}</th><th class="num">${esc(t("admin.col.score"))}</th><th></th></tr></thead>
      <tbody>${sources.map(row).join("")}</tbody></table>`;
  const applyFilter = () => {
    const q = $("#filter").value.trim().toLowerCase();
    const cc = $("#fcountry").value;
    body.querySelectorAll("tbody tr").forEach((tr) => (tr.hidden = (q && !tr.dataset.name.includes(q)) || (cc && tr.dataset.cc !== cc)));
  };
  $("#filter").addEventListener("input", applyFilter);
  $("#fcountry").addEventListener("change", applyFilter);
  $("#new").addEventListener("click", () => editSource(null, body));
  $("#check").addEventListener("click", async (e) => {
    e.target.disabled = true; e.target.textContent = t("admin.checking");
    const r = await aapi("feeds/check", { method: "POST" }).catch((err) => ({ error: err.message }));
    toast(r.error || t("admin.checked", { ok: r.ok, n: r.feeds }));
    tabSources(body);
  });
  body.onclick = (e) => {   // one handler only: this tab is re-rendered after each save
    const b = e.target.closest("[data-edit]");
    if (b) editSource(sources.find((s) => s.id === b.dataset.edit), body);
  };
}

function editSource(src, body) {
  const s = src || { name: "", camp: "independent", scope: "national", paywall: "unknown", default: true,
    funding: { model: "unknown" }, feeds: [], ownership: {} };
  const fd = s.funding || {};
  const own = s.ownership || {};
  const chain = s.owners?.ultimate?.length
    ? s.owners.ultimate.map((o) => `${esc(o.name)} <span class="meta">(${esc(t("admin.kind." + o.kind))}${o.share != null ? ", " + Math.round(o.share * 100) + " %" : ""})</span>`).join(", ")
    : esc(t("admin.owners.none"));
  const dlg = document.createElement("dialog");
  dlg.className = "admin-dialog";
  dlg.innerHTML = `<button class="close" aria-label="close">×</button>
    <form class="form wide" id="src-form">
    <h3>${esc(src ? s.name : t("admin.new"))}</h3>
    <fieldset><legend>${esc(t("admin.sec.identity"))}</legend><div class="grid2">
      ${field(t("admin.f.name"), input("name", s.name, "text", "required"))}
      ${field(t("admin.f.site"), input("site", s.site, "url"))}
      ${field(t("admin.f.camp"), `<select name="camp">${CAMPS.map((c) => opt(c, s.camp, t("camp." + c))).join("")}</select>`)}
      ${field(t("admin.f.scope"), `<select name="scope">${SCOPES.map((c) => opt(c, s.scope, t("scope." + c))).join("")}</select>`)}
      ${field(t("admin.f.country"), input("country", s.country, "text", 'maxlength="2" placeholder="FR"'), s.country ? countryName(s.country) : "")}
      ${field(t("admin.f.lang"), input("lang", s.lang, "text", 'maxlength="5" placeholder="fr"'))}
      ${field(t("admin.f.region"), input("region", s.region, "text", 'placeholder="84"'), t("admin.f.region.help"))}
      ${field(t("admin.f.dept"), input("dept", s.dept, "text", 'placeholder="38"'))}
      ${field(t("admin.f.paywall"), `<select name="paywall">${PAYWALLS.map((c) => opt(c, s.paywall, t("paywall." + c))).join("")}</select>`)}
      <label class="check"><input type="checkbox" name="default" ${s.default ? "checked" : ""}> ${esc(t("admin.f.default"))}</label>
    </div>${field(t("admin.f.notes"), `<textarea name="notes">${esc(s.notes || "")}</textarea>`)}</fieldset>

    <fieldset><legend>${esc(t("admin.sec.feeds"))}</legend>
      <div id="feeds">${(s.feeds || []).map((f) => feedRow(f)).join("")}</div>
      <div class="line"><input type="url" id="feed-new" placeholder="${esc(t("admin.feed.placeholder"))}">
        <button type="button" class="btn ghost" id="feed-find">${esc(t("admin.feed.find"))}</button></div>
      <div id="feed-found"></div></fieldset>

    <fieldset><legend>${esc(t("admin.sec.owners"))}</legend>
      ${field(t("admin.f.ownership_name"), input("ownership_name", s.ownership_name), t("admin.f.ownership_name.help"))}
      <p class="meta">${esc(t("admin.owners.found"))} : ${chain}</p>
      <label class="check"><input type="checkbox" name="own_independent" ${own.independent ? "checked" : ""}> ${esc(t("admin.f.independent"))}</label>
      ${field(t("admin.f.evidence"), input("own_evidence", own.evidence, "url"))}</fieldset>

    <fieldset><legend>${esc(t("admin.sec.funding"))}</legend>
      ${field(t("admin.f.model"), `<select name="model">${MODELS.map((m) => opt(m, fd.model || "unknown", t("score.reason.model_" + m))).join("")}</select>`)}
      <p class="meta">${esc(t("admin.f.shares.help"))}</p>
      <div class="grid4">${SHARES.map((k) => field(t("admin.share." + k), input("share_" + k, fd.shares?.[k], "number", 'min="0" max="100" step="1"'))).join("")}</div>
      ${field(t("admin.f.evidence"), input("fund_evidence", fd.evidence, "url"), t("admin.f.evidence.help"))}
      <div class="grid2">${field(t("admin.f.aid"), input("press_aid_eur", fd.press_aid_eur, "number", 'min="0" step="1000"'))}
      ${field(t("admin.f.aid_evidence"), input("press_aid_evidence", fd.press_aid_evidence, "url"))}</div></fieldset>

    <div class="actions">
      <button class="btn" type="submit">${esc(t("settings.save"))}</button>
      ${src?.overridden ? `<button class="btn ghost" type="button" id="reset">${esc(t("admin.reset"))}</button>` : ""}
      ${src?.custom ? `<button class="btn ghost danger" type="button" id="delete">${esc(t("sources.delete"))}</button>` : ""}
      ${src ? `<span class="meta">${esc(t("admin.score.now", { n: s.independence?.score ?? "?" }))}</span>` : ""}
    </div></form>`;
  document.body.append(dlg);
  dlg.showModal();
  const close = () => dlg.close();
  dlg.addEventListener("close", () => dlg.remove());
  dlg.addEventListener("click", async (e) => {
    if (e.target === dlg || e.target.closest(".close")) return close();
    const rm = e.target.closest("[data-rm]");
    if (rm) rm.closest(".feed-row").remove();
    const test = e.target.closest("[data-test]");
    if (test) {
      const r = test.closest(".feed-row");
      const out = r.querySelector(".fstate");
      out.className = "fstate unk"; out.textContent = t("admin.feed.testing");
      const res = await aapi("feeds/test", { method: "POST", body: { url: r.querySelector("[name=furl]").value } }).catch((err) => ({ error: err.message }));
      const hit = res.feeds?.[0];
      out.className = "fstate " + (hit ? "ok" : "bad");
      out.textContent = hit ? t("admin.feed.ok", { n: hit.items }) + (hit.url !== r.querySelector("[name=furl]").value ? " → " + hit.url : "") : (res.error || t("sources.add.none"));
      if (hit) r.querySelector("[name=furl]").value = hit.url;
    }
    const add = e.target.closest("[data-add]");
    if (add) { $("#feeds", dlg).insertAdjacentHTML("beforeend", feedRow({ url: add.dataset.add })); add.remove(); }
  });
  $("#feed-find", dlg).addEventListener("click", async () => {
    const url = $("#feed-new", dlg).value.trim() || $("[name=site]", dlg).value.trim();
    if (!url) return;
    const box = $("#feed-found", dlg);
    box.innerHTML = `<p class="meta">${esc(t("sources.add.searching"))}</p>`;
    const res = await aapi("feeds/test", { method: "POST", body: { url } }).catch((err) => ({ feeds: [], error: err.message }));
    box.innerHTML = res.feeds?.length
      ? res.feeds.map((f) => `<button type="button" class="chip" data-add="${esc(f.url)}">+ ${esc(f.title || f.url)} · ${esc(t("sources.add.items", { n: f.items }))}</button>`).join("")
      : `<p class="meta">${esc(res.error || t("sources.add.none"))} ${esc(t("admin.feed.google"))}</p>`;
  });
  $("#reset", dlg)?.addEventListener("click", async () => {
    await aapi(`sources/${src.id}/override`, { method: "DELETE" });
    toast(t("settings.saved")); close(); reload(body);
  });
  $("#delete", dlg)?.addEventListener("click", async () => {
    if (!confirmInline($("#delete", dlg))) return;
    await aapi(`sources/${src.id}`, { method: "DELETE" });
    toast(t("settings.saved")); close(); reload(body);
  });
  $("#src-form", dlg).addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    const shares = {};
    for (const k of SHARES) { const v = f["share_" + k].value; if (v !== "") shares[k] = +v; }
    const data = {
      name: f.name.value, site: f.site.value, camp: f.camp.value, scope: f.scope.value,
      country: f.country.value.toUpperCase(), lang: f.lang.value.toLowerCase(), region: f.region.value, dept: f.dept.value,
      paywall: f.paywall.value, default: f.default.checked, notes: f.notes.value,
      ownership_name: f.ownership_name.value,
      ownership: { independent: f.own_independent.checked, evidence: f.own_evidence.value || undefined },
      funding: { model: f.model.value, shares: Object.keys(shares).length ? shares : undefined,
        evidence: f.fund_evidence.value || undefined,
        press_aid_eur: f.press_aid_eur.value ? +f.press_aid_eur.value : undefined,
        press_aid_evidence: f.press_aid_evidence.value || undefined },
      feeds: [...dlg.querySelectorAll(".feed-row")].map((r) => ({
        url: r.querySelector("[name=furl]").value.trim(), theme: r.querySelector("[name=ftheme]").value,
        scope: r.querySelector("[name=fscope]").value })).filter((x) => x.url),
    };
    try {
      if (src) await aapi("sources/" + src.id, { method: "PUT", body: data });
      else await aapi("sources", { method: "POST", body: data });
      toast(t("settings.saved")); close(); reload(body);
    } catch (err) { toast(err.message); }
  });
}

function confirmInline(btn) {
  if (btn.dataset.armed) return true;
  btn.dataset.armed = "1"; btn.textContent = t("admin.confirm");
  setTimeout(() => { delete btn.dataset.armed; btn.textContent = t("sources.delete"); }, 4000);
  return false;
}

function feedRow(f) {
  return `<div class="feed-row">
    <input type="url" name="furl" value="${esc(f.url || "")}" aria-label="URL">
    <select name="ftheme" aria-label="${esc(t("admin.feed.theme"))}">${THEMES.map((x) => opt(x, f.theme, x ? t("theme." + x) : t("admin.feed.anytheme"))).join("")}</select>
    <select name="fscope" aria-label="${esc(t("admin.f.scope"))}">${["", ...SCOPES].map((x) => opt(x, f.scope, x ? t("scope." + x) : t("admin.feed.samescope"))).join("")}</select>
    <button type="button" class="btn ghost" data-test>${esc(t("admin.feed.test"))}</button>
    <button type="button" class="btn ghost" data-rm aria-label="${esc(t("sources.delete"))}">×</button>
    <div class="feed-state">${feedStatus(f)}${f.url ? ` <a class="meta" href="${safeUrl(f.url)}" target="_blank" rel="noopener">↗</a>` : ""}</div></div>`;
}

async function reload(body) {
  await loadSources();
  await tabSources(body);
}

// ---------------------------------------------------------------- advanced settings
async function tabSettings(body) {
  const cfg = await aapi("settings");
  const v = cfg.values; const d = cfg.defaults;
  const num = (k, step, help) => field(t("admin.set." + k), input(k, v[k], "number", `step="${step}"`),
    `${t("admin.set." + k + ".help")} ${t("admin.default", { v: d[k] })}`);
  body.innerHTML = `<form class="form" id="adv">
    ${num("refresh_minutes", 1)}${num("retention_days", 1)}${num("archive_months", 1)}
    <h4>${esc(t("admin.set.grouping"))}</h4>
    ${num("topic_hours", 1)}${num("cluster_threshold", 0.01)}${num("event_threshold", 0.01)}${num("min_sources", 1)}
    <div class="actions"><button class="btn" type="submit">${esc(t("settings.save"))}</button>
      <button class="btn ghost" type="button" id="defaults">${esc(t("admin.defaults"))}</button>
      <button class="btn ghost" type="button" id="rebuild">${esc(t("admin.rebuild"))}</button></div></form>`;
  const form = $("#adv");
  const save = async (values) => {
    await aapi("settings", { method: "PUT", body: { values } });
    toast(t("settings.saved")); tabSettings(body);
  };
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    save(Object.fromEntries(Object.keys(v).map((k) => [k, +form[k].value])));
  });
  $("#defaults").addEventListener("click", () => save(d));
  $("#rebuild").addEventListener("click", async () => {
    const r = await aapi("rebuild", { method: "POST" });
    toast(t("admin.rebuilt", { n: r.topics }));
  });
}

// ---------------------------------------------------------------- independence scale
async function tabScale(body) {
  const cfg = await aapi("settings");
  const s = cfg.scoring; const d = cfg.scoring_defaults;
  const table = (key, label, keyLabel, step) => `<h4>${esc(t("admin.scale." + key))}</h4><p class="meta">${esc(t("admin.scale." + key + ".help"))}</p>
    <div class="grid4">${Object.keys(d[key]).map((k) => field(keyLabel(k),
      input(`${key}.${k}`, s[key][k], "number", `step="${step}"`), t("admin.default", { v: d[key][k] }))).join("")}</div>`;
  body.innerHTML = `<form class="form wide" id="scale"><p class="meta">${esc(t("admin.scale.intro"))}</p>
    ${table("model_base", "", (k) => t("score.reason.model_" + k), 1)}
    ${table("owner_penalty", "", (k) => t("admin.kind." + k), 1)}
    ${table("funding_weights", "", (k) => t("admin.share." + k), 0.05)}
    ${d.state_media ? table("state_media", "", (k) => t("score.reason.smm_" + k), 1) : ""}
    <div class="grid4">
      ${field(t("admin.scale.independent_bonus"), input("independent_bonus", s.independent_bonus, "number", 'step="1"'), t("admin.default", { v: d.independent_bonus }))}
      ${field(t("admin.scale.press_aid_points_per_meur"), input("press_aid_points_per_meur", s.press_aid_points_per_meur, "number", 'step="0.1"'), t("admin.default", { v: d.press_aid_points_per_meur }))}
      ${field(t("admin.scale.press_aid_max"), input("press_aid_max", s.press_aid_max, "number", 'step="1"'), t("admin.default", { v: d.press_aid_max }))}
    </div>
    <div class="actions"><button class="btn" type="submit">${esc(t("settings.save"))}</button>
      <button class="btn ghost" type="button" id="defaults">${esc(t("admin.defaults"))}</button></div></form>`;
  const form = $("#scale");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = {};
    for (const el of form.querySelectorAll("input[type=number]")) {
      const [a, b] = el.name.split(".");
      if (el.value === "") continue;
      if (b) (out[a] ||= {})[b] = +el.value; else out[a] = +el.value;
    }
    await aapi("settings", { method: "PUT", body: { scoring: out } });
    await loadSources(); toast(t("settings.saved")); tabScale(body);
  });
  $("#defaults").addEventListener("click", async () => {
    await aapi("settings", { method: "PUT", body: { scoring: {} } });
    await loadSources(); toast(t("settings.saved")); tabScale(body);
  });
}

// ---------------------------------------------------------------- profiles (Home Assistant users)
async function tabUsers(body) {
  const list = await aapi("users");
  const name = (u) => u.id ? (u.display || u.id) : t("admin.users.home");
  const opts = list.map((u) => `<option value="${esc(u.id)}">${esc(name(u))}</option>`).join("");
  body.innerHTML = `<div class="form"><p class="meta">${esc(t("admin.users.help"))}</p>
    <table class="admin-table"><thead><tr><th>${esc(t("admin.users.who"))}</th><th>${esc(t("admin.users.favorites"))}</th>
      <th>${esc(t("admin.users.reads"))}</th><th>${esc(t("admin.users.watches"))}</th><th>${esc(t("admin.users.stories"))}</th>
      <th>${esc(t("admin.users.last"))}</th></tr></thead>
    <tbody>${list.map((u) => `<tr><td>${esc(name(u))}</td><td>${u.favorites}</td><td>${u.reads}</td><td>${u.watches}</td>
      <td>${u.stories}</td><td>${u.last ? esc(ago(u.last)) : "—"}</td></tr>`).join("")}</tbody></table>
    <form id="copy-profile"><h4>${esc(t("admin.users.copy"))}</h4><p class="meta">${esc(t("admin.users.copy.help"))}</p>
      <div class="row"><select name="from">${opts}</select> → <select name="to">${opts}</select>
      <button class="btn" type="submit">${esc(t("admin.users.copy.go"))}</button></div></form></div>`;
  $("#copy-profile").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    if (f.from.value === f.to.value) return;
    try {
      const n = await aapi("users/copy", { method: "POST", body: { from: f.from.value, to: f.to.value } });
      toast(t("admin.users.copy.done", n)); tabUsers(body);
    } catch (err) { toast(err.message); }
  });
}

// ---------------------------------------------------------------- backup
function tabBackup(body) {
  body.innerHTML = `<div class="form">
    <div><h4>${esc(t("admin.backup.export"))}</h4><p class="meta">${esc(t("admin.backup.export.help"))}</p>
      <button class="btn" id="export">${esc(t("admin.backup.download"))}</button></div>
    <div><h4>${esc(t("admin.backup.import"))}</h4><p class="meta">${esc(t("admin.backup.import.help"))}</p>
      <input type="file" id="import" accept="application/json,.json"></div>
    <form id="admin-pw"><h4>${esc(t("admin.pw.title"))}</h4><p class="meta" id="admin-pw-state"></p>
      ${field(t("admin.pw.new"), input("pw", "", "password", 'autocomplete="new-password" minlength="6"'), t("admin.pw.help"))}
      <div><button class="btn" type="submit">${esc(t("admin.pw.save"))}</button>
        <button class="btn ghost" type="button" id="admin-pw-off">${esc(t("admin.pw.remove"))}</button></div></form></div>`;
  aapi("auth").then((a) => {
    $("#admin-pw-state").textContent = t(a.from_env ? "admin.pw.env" : a.required ? "admin.pw.on" : "admin.pw.off");
    if (a.from_env) $("#admin-pw").querySelectorAll("input, button").forEach((x) => (x.disabled = true));
  });
  const savePw = async (pw) => {
    await aapi("password", { method: "PUT", body: { password: pw } });
    if (pw) sessionStorage.setItem("cp.admin", pw); else sessionStorage.removeItem("cp.admin");
    toast(t(pw ? "admin.pw.saved" : "admin.pw.removed")); tabBackup(body);
  };
  $("#admin-pw").addEventListener("submit", (e) => { e.preventDefault(); if (e.target.pw.value.length >= 6) savePw(e.target.pw.value).catch((err) => toast(err.message)); });
  $("#admin-pw-off").addEventListener("click", () => { if (confirm(t("admin.pw.remove.confirm"))) savePw("").catch((err) => toast(err.message)); });
  $("#export").addEventListener("click", async () => {
    const cfg = await aapi("export");
    const blob = new Blob([JSON.stringify(cfg, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `counterpoint-config-${new Date().toISOString().slice(0, 10)}.json`;
    a.click(); URL.revokeObjectURL(a.href);
  });
  $("#import").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    try {
      await aapi("import", { method: "POST", body: await file.text() });
      state.settings = await (await fetch("api/settings")).json();
      await loadSources(); toast(t("admin.backup.done"));
    } catch (err) { toast(err.message); }
  });
}

// ---------------------------------------------------------------- translation engine
async function tabAI(body) {
  const c = await aapi("ai");
  body.innerHTML = `<form class="form" id="aif">
    <div><h4>${esc(t("admin.ai.title"))}</h4><p class="meta">${esc(t("admin.ai.help"))}</p></div>
    ${field(t("admin.ai.engine"), `<select name="engine">${c.engines.map((e) => opt(e, c.engine, t("admin.ai.e." + e))).join("")}</select>`)}
    <div data-for="mistral claude openai gemini compatible ollama">${field(t("admin.ai.model"), input("model", c.model, "text", 'list="aimodels"'), t("admin.ai.model.help"))}
      <datalist id="aimodels"></datalist><button class="btn ghost" type="button" id="ailist">${esc(t("admin.ai.list"))}</button> <span id="ailistres" class="meta"></span></div>
    <div data-for="ollama compatible">${field(t("admin.ai.url"), input("url", c.url, "url"), t("admin.ai.url.help"))}</div>
    <div data-for="mistral claude openai gemini compatible">${field(t("admin.tr.key"), input("key", "", "password", 'autocomplete="off"'),
      c.has_key ? t("admin.tr.key.keep") : t("admin.ai.key.where"))}
      ${c.has_key ? `<label class="check"><input type="checkbox" name="clear_key"> ${esc(t("admin.tr.key.clear"))}</label>` : ""}</div>
    <p class="meta">${esc(t("admin.ai.privacy"))}</p>
    ${c.last_error ? `<p class="meta">${esc(t("admin.tr.last_error"))} ${esc(c.last_error)}</p>` : ""}
    <div class="row"><button class="btn" type="submit">${esc(t("settings.save"))}</button>
      <button class="btn ghost" type="button" id="aitest">${esc(t("admin.tr.test"))}</button> <span id="aires" class="meta"></span></div>
  </form>`;
  const form = $("#aif");
  const sync = () => form.querySelectorAll("[data-for]").forEach((d) =>
    d.classList.toggle("hidden", !d.dataset.for.split(" ").includes(form.engine.value)));
  form.engine.onchange = () => {
    form.model.value = c.models[form.engine.value] || "";
    form.url.value = c.urls[form.engine.value] || "";
    sync();
  };
  $("#ailist").onclick = async () => {
    $("#ailistres").textContent = "…";
    try {
      await save();
      const r = await aapi("ai/models");
      $("#aimodels").innerHTML = r.models.map((m) => `<option value="${esc(m)}">`).join("");
      $("#ailistres").textContent = r.error ? "⚠ " + r.error : t("admin.ai.listed", { n: r.models.length });
    } catch (err) { $("#ailistres").textContent = "⚠ " + err.message; }
  };
  sync();
  const save = async () => aapi("ai", { method: "PUT", body: {
    engine: form.engine.value, model: form.model.value, url: form.url.value, key: form.key.value,
    clear_key: form.clear_key?.checked || false } });
  form.onsubmit = async (e) => {
    e.preventDefault();
    try { await save(); toast(t("admin.tr.saved")); tabAI(body); } catch (err) { toast(err.message); }
  };
  $("#aitest").onclick = async () => {
    $("#aires").textContent = "…";
    try {
      await save();
      const r = await aapi("ai/check", { method: "POST" });
      $("#aires").textContent = r.ok ? t("admin.ai.ok", { s: r.seconds, model: r.model }) : "⚠ " + r.error;
    } catch (err) { $("#aires").textContent = "⚠ " + err.message; }
  };
}

async function tabNotify(body) {
  const c = await aapi("notify");
  body.innerHTML = `<form class="form" id="nf">
    <div><h4>${esc(t("admin.nt.title"))}</h4><p class="meta">${esc(t("admin.nt.help"))}</p></div>
    ${field(t("admin.nt.kind"), `<select name="kind">${["ntfy", "json"].map((k) => opt(k, c.kind, t("admin.nt.k." + k))).join("")}</select>`)}
    ${field(t("admin.nt.url"), input("url", c.url, "url", 'placeholder="https://ntfy.sh/mon-sujet-secret"'), t("admin.nt.url.help"))}
    ${field(t("admin.nt.base"), input("base_url", c.base_url || location.origin, "url"), t("admin.nt.base.help"))}
    <div class="row"><button class="btn" type="submit">${esc(t("settings.save"))}</button>
      <button class="btn ghost" type="button" id="nttest">${esc(t("admin.tr.test"))}</button> <span id="ntres" class="meta"></span></div>
  </form>`;
  const form = $("#nf");
  const save = () => aapi("notify", { method: "PUT", body: { kind: form.kind.value, url: form.url.value, base_url: form.base_url.value } });
  form.onsubmit = async (e) => {
    e.preventDefault();
    try { await save(); toast(t("admin.tr.saved")); } catch (err) { toast(err.message); }
  };
  $("#nttest").onclick = async () => {
    $("#ntres").textContent = "…";
    try {
      await save();
      const r = await aapi("notify/test", { method: "POST" });
      $("#ntres").textContent = r.ok ? t("admin.nt.ok") : "⚠ " + r.error;
    } catch (err) { $("#ntres").textContent = "⚠ " + err.message; }
  };
}

async function tabTranslator(body) {
  const c = await aapi("translator");
  body.innerHTML = `<form class="form" id="trf">
    <div><h4>${esc(t("admin.tr.title"))}</h4><p class="meta">${esc(t("admin.tr.help"))}</p></div>
    ${field(t("admin.tr.engine"), `<select name="engine">${c.engines.map((e) => opt(e, c.engine, t("admin.tr.e." + e))).join("")}</select>`)}
    <div data-for="libretranslate">${field(t("admin.tr.url"), input("url", c.url, "url"))}</div>
    <div data-for="libretranslate deepl microsoft">${field(t("admin.tr.key"), input("key", "", "password", 'autocomplete="off"'),
      c.has_key ? t("admin.tr.key.keep") : "")}
      ${c.has_key ? `<label class="check"><input type="checkbox" name="clear_key"> ${esc(t("admin.tr.key.clear"))}</label>` : ""}</div>
    <div data-for="microsoft">${field(t("admin.tr.region"), input("region", c.region))}</div>
    ${c.last_error ? `<p class="meta">${esc(t("admin.tr.last_error"))} ${esc(c.last_error)}</p>` : ""}
    <div class="row"><button class="btn" type="submit">${esc(t("settings.save"))}</button>
      <button class="btn ghost" type="button" id="trtest">${esc(t("admin.tr.test"))}</button> <span id="trres" class="meta"></span></div>
  </form>`;
  const form = $("#trf");
  const sync = () => form.querySelectorAll("[data-for]").forEach((d) =>
    d.classList.toggle("hidden", !d.dataset.for.split(" ").includes(form.engine.value)));
  form.engine.onchange = sync; sync();
  const save = async () => aapi("translator", { method: "PUT", body: {
    engine: form.engine.value, url: form.url.value, region: form.region.value, key: form.key.value,
    clear_key: form.clear_key?.checked || false } });
  form.onsubmit = async (e) => {
    e.preventDefault();
    try { await save(); toast(t("admin.tr.saved")); tabTranslator(body); } catch (err) { toast(err.message); }
  };
  $("#trtest").onclick = async () => {
    $("#trres").textContent = "…";
    try {
      await save();
      const r = await aapi("translator/check", { method: "POST" });
      $("#trres").textContent = r.ok ? t("admin.tr.ok", { s: r.seconds, sample: r.sample }) : "⚠ " + r.error;
    } catch (err) { $("#trres").textContent = "⚠ " + err.message; }
  };
}
