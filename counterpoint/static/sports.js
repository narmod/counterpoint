// Sports page: the reader's teams (last results, live, next matches) and followed competitions
// (results and fixtures of the week, table). Data from ESPN's public endpoints, through the server.
import { $, api, esc, safeUrl, t, toast, state } from "./app.js";

const SPORTS = ["soccer", "rugby", "basketball", "tennis", "racing", "hockey", "football", "baseball", "mma", "golf"];
let timer = null;

const cfg = () => state.settings.sports || { leagues: [], teams: [] };
async function save(next) {
  state.settings = await api("settings", { method: "PUT", body: { sports: next } });
}
const when = (iso, opts) => new Intl.DateTimeFormat(state.lang, opts).format(new Date(iso));
const dayLabel = (iso) => {
  const d = new Date(iso); const today = new Date();
  const diff = Math.round((new Date(d.toDateString()) - new Date(today.toDateString())) / 86400000);
  if (diff === 0) return t("sports.today");
  if (diff === -1) return t("sports.yesterday");
  if (diff === 1) return t("sports.tomorrow");
  return when(iso, { weekday: "long", day: "numeric", month: "long" });
};
const logo = (u, cls = "") => u ? `<img class="tlogo ${cls}" src="${safeUrl(u)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : "";

function matchRow(e, { withDate = false, focus = null, mine = null } = {}) {
  const [a, b] = e.competitors;
  if (!a) return `<div class="match"><span>${esc(e.name)}</span></div>`;
  const score = e.state === "pre" ? when(e.date, { hour: "2-digit", minute: "2-digit" }) : `${esc(a.score ?? "")} – ${esc(b?.score ?? "")}`;
  let res = "";
  if (focus && e.state === "post") {
    const me = e.competitors.find((c) => c.id === focus);
    res = me?.winner ? "w" : e.competitors.some((c) => c.winner) ? "l" : "d";
  }
  const isMine = mine && e.competitors.some((c) => mine.has(c.id));
  return `<div class="match ${e.state} ${res ? "res-" + res : ""} ${isMine ? "mine" : ""}">
    ${withDate ? `<span class="mdate">${esc(when(e.date, { weekday: "short", day: "numeric", month: "short" }))}</span>` : ""}
    <span class="team home ${a.winner ? "win" : ""}">${esc(a.short && a.name?.length > 18 ? a.short : a.name)} ${logo(a.logo)}</span>
    <span class="score">${e.state === "in" ? `<i class="live">●</i> ` : ""}${score}</span>
    <span class="team away ${b?.winner ? "win" : ""}">${logo(b?.logo)} ${esc(b ? (b.short && b.name?.length > 18 ? b.short : b.name) : "")}</span>
    <span class="mdetail meta">${e._lg ? esc(e._lg) + (e.state === "pre" ? "" : " · ") : ""}${e.state === "pre" ? "" : esc(e.detail || "")}</span></div>`;
}

// filters: what to show (view), which sport, which competition, a team name
const VIEWS = ["all", "mine", "live", "results", "upcoming", "tables"];
const fstate = () => ({ view: "all", sport: "", league: "", q: "", ...JSON.parse(sessionStorage.getItem("cp.sportsF") || "{}") });
const saveF = (f) => sessionStorage.setItem("cp.sportsF", JSON.stringify(f));
const norm = (x) => (x || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

export async function viewSports(el, parts = []) {
  clearInterval(timer);
  if (parts[0] === "choose") return choose(el);
  const c = cfg();
  const f = fstate();
  const data = { mine: [], weeks: {} };   // weeks: league key -> week (name, logo, events)
  el.innerHTML = `<div class="sports">
    <h2 class="section-title">${esc(t("nav.sports"))}<small><a href="#/sports/choose">⚙ ${esc(t("sports.choose"))}</a></small></h2>
    ${c.teams.length || c.leagues.length ? `<div class="sp-filters">
      <nav class="sp-views" role="tablist">${VIEWS.map((v) => `<button data-view="${v}" class="${f.view === v ? "active" : ""}">${esc(t("sports.v." + v))}</button>`).join("")}</nav>
      <div class="sp-row"><div class="sp-chips" id="sp-sports"></div>
        <select id="sp-league"><option value="">${esc(t("sports.allcomps"))}</option></select>
        <input type="search" id="sp-q" placeholder="${esc(t("sports.findteam"))}" value="${esc(f.q)}"></div></div>` : ""}
    <div id="sp-body"><div class="skeleton"></div></div>
    <p class="meta credit">${esc(t("sports.credit"))}</p></div>`;
  if (!c.teams.length && !c.leagues.length) {
    $("#sp-body").innerHTML = `<p class="meta">${esc(t("sports.noteams"))} <a href="#/sports/choose">${esc(t("sports.choose"))}</a></p>`;
    return;
  }
  const sportOf = (key) => key.split("/")[0];
  const myIds = new Set(c.teams.map((x) => x.id));
  const sports = [...new Set([...c.leagues.map(sportOf), ...c.teams.map((x) => x.sport)])];

  const drawControls = () => {
    $("#sp-sports").innerHTML = sports.length > 1 ? [["", t("sports.allsports")], ...sports.map((x) => [x, t("sport." + x)])]
      .map(([v, l]) => `<button class="chip" data-fsport="${v}" aria-pressed="${f.sport === v}">${esc(l)}</button>`).join("") : "";
    const keys = c.leagues.filter((k) => !f.sport || sportOf(k) === f.sport);
    if (f.league && !keys.includes(f.league)) f.league = "";
    $("#sp-league").innerHTML = `<option value="">${esc(t("sports.allcomps"))}</option>` +
      keys.map((k) => `<option value="${esc(k)}" ${f.league === k ? "selected" : ""}>${esc(data.weeks[k]?.name || k.split("/")[1])}</option>`).join("");
    el.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === f.view));
  };
  const leagueKeys = () => c.leagues.filter((k) => (!f.sport || sportOf(k) === f.sport) && (!f.league || k === f.league));
  const teamOk = (tm) => (!f.sport || tm.sport === f.sport) && (!f.league || `${tm.sport}/${tm.league}` === f.league)
    && (!f.q || norm(tm.name).includes(norm(f.q)));
  const evOk = (e) => {
    if (f.q && !e.competitors.some((x) => norm(x.name).includes(norm(f.q)) || norm(x.short).includes(norm(f.q)))) return false;
    if (f.view === "mine" && !e.competitors.some((x) => myIds.has(x.id))) return false;
    if (f.view === "live" && e.state !== "in") return false;
    if (f.view === "results" && e.state !== "post") return false;
    if (f.view === "upcoming" && e.state !== "pre") return false;
    return true;
  };
  const days = (evs, desc = false) => {
    const by = {};
    for (const e of [...evs].sort((a, b) => desc ? new Date(b.date) - new Date(a.date) : new Date(a.date) - new Date(b.date)))
      (by[new Date(e.date).toDateString()] ||= []).push(e);
    return Object.values(by).map((list) => `<div class="mday"><div class="mday-h">${esc(dayLabel(list[0].date))}</div>
      ${list.map((e) => matchRow(e, { mine: myIds })).join("")}</div>`).join("");
  };

  const render = () => {
    saveF(f);
    drawControls();
    const body = $("#sp-body");
    if (!body) return;
    const teams = data.mine.filter(teamOk);
    const keys = leagueKeys();
    let html = "";
    if (f.view === "all" || f.view === "mine") {
      if (teams.length) html += `<h3 class="bs-h plain">${esc(t("sports.myteams"))}</h3><div class="team-cards">${teams.map(teamCard).join("")}</div>`;
      else if (f.view === "mine") html += `<p class="meta">${esc(c.teams.length ? t("sports.nofilter") : t("sports.noteams"))}</p>`;
    }
    if (f.view === "tables") {
      html += keys.filter((k) => !["tennis", "racing", "golf", "mma"].includes(sportOf(k))).map((k) => `<section class="league" data-league="${esc(k)}">
        <div class="league-h">${logo(data.weeks[k]?.logo, "big")}<h3>${esc(data.weeks[k]?.name || k)}</h3></div><div class="ltable"></div></section>`).join("")
        || `<p class="meta">${esc(t("sports.nofilter"))}</p>`;
    } else if (f.view === "all" || f.view === "mine") {
      html += keys.map((k) => {
        const wk = data.weeks[k];
        if (!wk) return "";
        const evs = wk.events.filter(evOk);
        if (!evs.length && (f.q || f.view === "mine")) return "";
        return `<section class="league" data-league="${esc(k)}"><div class="league-h">${logo(wk.logo, "big")}<h3>${esc(wk.name)}</h3>
          ${["tennis", "racing", "golf", "mma"].includes(sportOf(k)) ? "" : `<nav class="ltabs"><button data-ltab="matches" class="active">${esc(t("sports.matches"))}</button><button data-ltab="table">${esc(t("sports.table"))}</button></nav>`}</div>
          <div class="lbody">${days(evs) || `<p class="meta">${esc(t("sports.nomatch"))}</p>`}</div><div class="ltable" hidden></div></section>`;
      }).join("");
    } else {
      // live / results / upcoming: one list across the chosen competitions, with the competition named on each day
      const evs = keys.flatMap((k) => (data.weeks[k]?.events || []).filter(evOk).map((e) => ({ ...e, _lg: data.weeks[k].name })));
      for (const tm of teams) for (const e of [...(tm.live || []), ...(tm.past || []), ...(tm.upcoming || [])])
        if (evOk(e) && !evs.some((x) => x.id && x.id === e.id)) evs.push({ ...e, _lg: tm.league_name || "" });
      html += evs.length ? `<div class="sp-list">${days(evs, f.view === "results")}</div>`
        : `<p class="meta">${esc(t("sports.none." + f.view))}</p>`;
    }
    body.innerHTML = html || `<p class="meta">${esc(t("sports.nofilter"))}</p>`;
    if (f.view === "tables") body.querySelectorAll(".league").forEach((sec) => loadTable(sec));
  };

  const load = async () => {
    const [mine, ...weeks] = await Promise.all([
      c.teams.length ? api("sports/mine").catch(() => []) : [],
      ...c.leagues.map((k) => { const [sp, lg] = k.split("/"); return api(`sports/${sp}/${lg}/week`).catch(() => null); }),
    ]);
    data.mine = mine;
    c.leagues.forEach((k, i) => { if (weeks[i]) data.weeks[k] = weeks[i]; });
    // keep an open standings tab open across the 2-minute refresh
    if (f.view !== "tables" || !$("#sp-body .ltable[data-loaded]")) render();
  };
  await load();
  timer = setInterval(() => { if (location.hash.startsWith("#/sports") && !location.hash.includes("choose")) load(); else clearInterval(timer); }, 120000);

  el.onclick = (e) => {
    const v = e.target.closest("[data-view]");
    if (v) { f.view = v.dataset.view; return render(); }
    const sp = e.target.closest("[data-fsport]");
    if (sp) { f.sport = sp.dataset.fsport; f.league = ""; return render(); }
    const tab = e.target.closest("[data-ltab]");
    if (tab) {
      const sec = tab.closest(".league");
      sec.querySelectorAll("[data-ltab]").forEach((b) => b.classList.toggle("active", b === tab));
      sec.querySelector(".lbody").hidden = tab.dataset.ltab !== "matches";
      sec.querySelector(".ltable").hidden = tab.dataset.ltab !== "table";
      if (tab.dataset.ltab === "table" && !sec.querySelector(".ltable").dataset.loaded) loadTable(sec);
    }
  };
  $("#sp-league").onchange = (e) => { f.league = e.target.value; render(); };
  let deb;
  $("#sp-q").oninput = (e) => { clearTimeout(deb); deb = setTimeout(() => { f.q = e.target.value.trim(); render(); }, 200); };
}

function teamCard(tm) {
  if (tm.error) return `<div class="team-card"><b>${esc(tm.name)}</b><p class="meta">${esc(t("sports.unavailable"))}</p></div>`;
  const last = tm.past?.at(-1);
  const next = tm.upcoming?.[0];
  const live = tm.live?.[0];
  return `<div class="team-card">
    <div class="tc-h">${logo(tm.logo, "big")}<div><b>${esc(tm.name)}</b><div class="meta">${esc(tm.standing || "")}</div></div></div>
    ${live ? `<div class="tc-l"><span class="kicker live">${esc(t("sports.live"))}</span>${matchRow(live)}</div>` : ""}
    ${last ? `<div class="tc-l"><span class="kicker">${esc(t("sports.last"))}</span>${matchRow(last, { withDate: true, focus: tm.id })}</div>` : ""}
    ${next ? `<div class="tc-l"><span class="kicker">${esc(t("sports.next"))}</span>${matchRow(next, { withDate: true })}</div>` : ""}
    ${tm.past?.length > 1 ? `<div class="form-strip" title="${esc(t("sports.form"))}">${tm.past.map((e) => {
      const me = e.competitors.find((c) => c.id === tm.id);
      const r = me?.winner ? "w" : e.competitors.some((c) => c.winner) ? "l" : "d";
      return `<span class="f-${r}">${esc(t("sports.r." + r))}</span>`; }).join("")}</div>` : ""}
  </div>`;
}

async function loadTable(sec) {
  const [sport, league] = sec.dataset.league.split("/");
  const box = sec.querySelector(".ltable");
  box.innerHTML = '<div class="skeleton"></div>';
  try {
    const st = await api(`sports/${sport}/${league}/standings`);
    const mine = new Set(cfg().teams.map((x) => x.id));
    const draws = st.groups.some((g) => g.rows.some((r) => r.draws != null));
    const note = st.stale ? `<p class="meta warn">${esc(t("sports.stale").replace("{season}", st.season || ""))}</p>`
      : st.season ? `<p class="meta">${esc(t("sports.season"))} ${esc(st.season)}</p>` : "";
    box.innerHTML = note + st.groups.map((g) => `${st.groups.length > 1 ? `<h4>${esc(g.name)}</h4>` : ""}<table class="stand">
      <thead><tr><th>#</th><th>${esc(t("sports.team"))}</th><th>${esc(t("sports.p"))}</th><th>${esc(t("sports.w"))}</th>${draws ? `<th>${esc(t("sports.d"))}</th>` : ""}<th>${esc(t("sports.l"))}</th><th>${esc(t("sports.diff"))}</th><th>${esc(t("sports.pts"))}</th></tr></thead>
      <tbody>${g.rows.map((r) => `<tr class="${mine.has(r.id) ? "mine" : ""}" title="${esc(r.note || "")}"><td>${esc(r.rank ?? "")}</td>
        <td class="tn">${logo(r.logo)} ${esc(r.name)}</td><td>${esc(r.played ?? "")}</td><td>${esc(r.wins ?? "")}</td>${draws ? `<td>${esc(r.draws ?? "")}</td>` : ""}
        <td>${esc(r.losses ?? "")}</td><td>${esc(r.diff ?? "")}</td><td><b>${esc(r.points ?? "")}</b></td></tr>`).join("")}</tbody></table>`).join("")
      || `<p class="meta">${esc(t("sports.notable"))}</p>`;
    box.dataset.loaded = "1";
  } catch {
    box.innerHTML = `<p class="meta">${esc(t("sports.unavailable"))}</p>`;
  }
}

// ---------------------------------------------------------------- chooser
async function choose(el, sport = sessionStorage.getItem("cp.sport") || "soccer") {
  const c = cfg();
  el.innerHTML = `<div class="sports form wide">
    <h2 class="section-title">${esc(t("sports.choose"))}<small><a href="#/sports">← ${esc(t("nav.sports"))}</a></small></h2>
    <div class="sport-tabs">${SPORTS.map((s) => `<button class="chip" data-sport="${s}" aria-pressed="${s === sport}">${esc(t("sport." + s))}</button>`).join("")}</div>
    <div class="grid2"><div><h4>${esc(t("sports.competitions"))}</h4><input type="search" id="lq" placeholder="${esc(t("sports.search"))}">
      <div id="llist" class="pick-list"><div class="skeleton"></div></div></div>
      <div><h4>${esc(t("sports.myteams"))}</h4><div id="tsel">${c.teams.map((x) => `<div class="pick on">${logo(x.logo)} ${esc(x.name)}
        <button class="x" data-unteam="${esc(x.id)}">×</button></div>`).join("") || `<p class="meta">${esc(t("sports.noteams"))}</p>`}</div>
      <div id="tlist" class="pick-list"><p class="meta">${esc(t("sports.pickleague"))}</p></div></div></div></div>`;
  const ls = await api("sports/leagues?sport=" + sport).catch(() => []);
  const drawLeagues = (q = "") => {
    const f = q.toLowerCase();
    $("#llist").innerHTML = ls.filter((l) => !f || (l.name + " " + l.league).toLowerCase().includes(f)).map((l) => {
      const key = `${sport}/${l.league}`;
      return `<div class="pick ${c.leagues.includes(key) ? "on" : ""}"><label><input type="checkbox" data-follow="${esc(key)}" ${c.leagues.includes(key) ? "checked" : ""}>
        ${esc(l.name)}</label><button class="btn ghost small" data-teams="${esc(key)}">${esc(t("sports.teams"))}</button></div>`;
    }).join("") || `<p class="meta">${esc(t("sports.unavailable"))}</p>`;
  };
  drawLeagues();
  $("#lq").oninput = (e) => drawLeagues(e.target.value);
  el.onchange = async (e) => {
    const f = e.target.closest("[data-follow]");
    if (!f) return;
    const leagues = f.checked ? [...c.leagues, f.dataset.follow] : c.leagues.filter((x) => x !== f.dataset.follow);
    await save({ ...c, leagues }); c.leagues = cfg().leagues; toast(t("settings.saved"));
  };
  el.onclick = async (e) => {
    const sp = e.target.closest("[data-sport]");
    if (sp) { sessionStorage.setItem("cp.sport", sp.dataset.sport); return choose(el, sp.dataset.sport); }
    const tb = e.target.closest("[data-teams]");
    if (tb) {
      const [s, l] = tb.dataset.teams.split("/");
      $("#tlist").innerHTML = '<div class="skeleton"></div>';
      const list = await api(`sports/${s}/${l}/teams`).catch(() => []);
      $("#tlist").innerHTML = list.map((x) => `<div class="pick"><span>${logo(x.logo)} ${esc(x.name)}</span>
        <button class="btn ghost small" data-team='${esc(JSON.stringify({ sport: s, league: l, id: x.id, name: x.name, logo: x.logo }))}'>☆ ${esc(t("sports.follow"))}</button></div>`).join("")
        || `<p class="meta">${esc(t("sports.unavailable"))}</p>`;
    }
    const tf = e.target.closest("[data-team]");
    if (tf) {
      const tm = JSON.parse(tf.dataset.team);
      if (!c.teams.some((x) => x.id === tm.id && x.league === tm.league)) {
        const leagues = c.leagues.includes(`${tm.sport}/${tm.league}`) ? c.leagues : [...c.leagues, `${tm.sport}/${tm.league}`];
        await save({ leagues, teams: [...c.teams, tm] }); toast(t("settings.saved"));
      }
      return choose(el, sport);
    }
    const un = e.target.closest("[data-unteam]");
    if (un) { await save({ ...c, teams: c.teams.filter((x) => x.id !== un.dataset.unteam) }); return choose(el, sport); }
  };
}
