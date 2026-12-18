// Explore: trends, names in the news, the words of each camp, dates to come, my news diet, and the
// "share as an image" of a story. No AI.
import { api, esc, t, ago, state, safeUrl, toast } from "./app.js";

const pct = (x) => Math.round((x || 0) * 100) + " %";
const back = `<a class="back" href="#/explore">← ${esc(t("ex.title"))}</a>`;

function spark(values, w = 120, h = 26) {
  const max = Math.max(1, ...values);
  const step = w / Math.max(1, values.length - 1);
  const pts = values.map((v, i) => `${(i * step).toFixed(1)},${(h - (v / max) * (h - 2) - 1).toFixed(1)}`).join(" ");
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>`;
}

// ---------- hub ----------
export function viewExplore(el) {
  const card = (href, k) => `<a class="ex-card" href="${href}"><b>${esc(t("ex." + k))}</b><span>${esc(t("ex." + k + ".help"))}</span></a>`;
  el.innerHTML = `<h2 class="section-title">${esc(t("ex.title"))}</h2>
    <div class="ex-grid">
      ${card("#/media", "media")}${card("#/trends", "trends")}${card("#/people", "people")}${card("#/words", "words")}${card("#/agenda", "agenda")}
      ${card("#/diet", "diet")}${card("#/removed", "removed")}${card("#/blindspots", "blindspots")}${card("#/behind", "behind")}${card("#/archive", "archive")}
    </div>`;
}

// ---------- trends ----------
export async function viewTrends(el) {
  const d = await api("trends");
  const row = (r) => `<li class="trend"><a href="#/topic/${r.id}">${esc(r.title)}</a>
      <span class="trend-meta">${spark(r.spark)} <span class="meta">${esc(t("ex.tr.last3h", { n: r.last3h }))} · ${esc(t("topic.sources", { n: r.sources }))}</span></span></li>`;
  const col = (k) => `<section><h3 class="bs-h plain">${esc(t("ex.tr." + k))}</h3>
      <ol class="trends">${d[k].map(row).join("") || `<li class="meta">${esc(t("ex.none"))}</li>`}</ol></section>`;
  el.innerHTML = `${back}<h2 class="section-title">${esc(t("ex.trends"))}<small>${esc(t("ex.tr.window", { h: d.hours }))}</small></h2>
    <p class="intro">${esc(t("ex.tr.intro"))}</p>
    <div class="grid2">${col("rising")}${col("falling")}</div>${col("busiest")}`;
}

// ---------- names in the news / one person ----------
export async function viewPeople(el) {
  const rows = await api("names");
  const max = Math.max(1, ...rows.map((r) => r.outlets));
  el.innerHTML = `${back}<h2 class="section-title">${esc(t("ex.people"))}<small>${esc(t("ex.pp.window"))}</small></h2>
    <form id="pp-form" class="pp-form"><input type="search" name="n" placeholder="${esc(t("ex.pp.placeholder"))}" autocomplete="off">
      <button class="btn" type="submit">${esc(t("ex.pp.open"))}</button></form>
    <p class="intro">${esc(t("ex.pp.intro"))}</p>
    <ol class="names">${rows.map((r) => `<li><a href="#/person/${encodeURIComponent(r.name)}">${esc(r.name)}</a>
      <span class="name-bar"><span class="m" style="width:${100 * r.mainstream / max}%"></span><span class="i" style="width:${100 * r.independent / max}%"></span></span>
      <span class="meta">${esc(t("bs.outlets", { n: r.outlets }))}</span></li>`).join("") || `<li class="meta">${esc(t("ex.none"))}</li>`}</ol>`;
  el.querySelector("#pp-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const n = e.target.n.value.trim();
    if (n.length >= 3) location.hash = "#/person/" + encodeURIComponent(n);
  });
}

export async function viewPerson(el, name) {
  const d = await api("person?name=" + encodeURIComponent(name));
  const day = (ts) => new Date(ts * 1000).toLocaleDateString(state.lang, { day: "numeric", month: "short", year: "numeric" });
  const maxW = Math.max(1, ...d.weeks.map((w) => (w.mainstream || 0) + (w.independent || 0) + (w.other || 0)));
  const words = (c) => (d.words[c] || []).map((w) => `<span class="chip">${esc(w)}</span>`).join(" ") || `<span class="meta">–</span>`;
  el.innerHTML = `<a class="back" href="#/people">← ${esc(t("ex.people"))}</a>
    <h1 class="src-title">${esc(d.name)}</h1>
    <p class="meta">${esc(t("arc.total", { n: d.total }))}${d.first ? ` · ${esc(t("arc.first", { d: day(d.first), s: d.first_outlets.join(", ") }))}` : ""}</p>
    ${d.weeks.length > 1 ? `<div class="weeks">${d.weeks.map((w) => `<span title="${esc(w.week)}">
        <i class="m" style="height:${Math.round(100 * (w.mainstream || 0) / maxW)}%"></i><i class="i" style="height:${Math.round(100 * (w.independent || 0) / maxW)}%"></i></span>`).join("")}</div>
      <div class="hours-axis meta"><span>${esc(d.weeks[0].week)}</span><span>${esc(t("arc.weeks"))}</span><span>${esc(d.weeks[d.weeks.length - 1].week)}</span></div>` : ""}
    <div class="grid2">
      <section><h3 class="bs-h plain mainstream-h">${esc(t("ex.pp.words.mainstream"))}</h3><p class="words">${words("mainstream")}</p></section>
      <section><h3 class="bs-h plain independent-h">${esc(t("ex.pp.words.independent"))}</h3><p class="words">${words("independent")}</p></section>
    </div>
    ${d.with.length ? `<p><b>${esc(t("ex.pp.with"))}</b> ${d.with.map((n) => `<a href="#/person/${encodeURIComponent(n)}">${esc(n)}</a>`).join(", ")}</p>` : ""}
    ${d.topics.length ? `<h3 class="bs-h plain">${esc(t("ex.pp.topics"))}</h3><ul>${d.topics.map((x) => `<li><a href="#/topic/${x.id}">${esc(x.title)}</a> <span class="meta">${esc(t("bs.outlets", { n: x.sources }))}</span></li>`).join("")}</ul>` : ""}
    ${d.outlets.length ? `<p class="meta">${esc(t("arc.outlets"))} ${d.outlets.map(([n, c]) => `${esc(n)} (${c})`).join(", ")}</p>` : ""}
    <h3 class="bs-h plain">${esc(t("ex.pp.latest"))}</h3>
    ${d.results.slice(0, 30).map((r) => `<article class="arc-row"><span class="meta">${esc(day(r.published))}</span>
      <a class="outlet ${esc(r.camp || "")}" href="#/source/${esc(r.source_id)}">${esc(r.source_name)}</a>
      <a class="arc-title" href="${safeUrl(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a></article>`).join("") || `<p class="empty">${esc(t("arc.none"))}</p>`}
    <p><a href="#/archive/${new URLSearchParams({ q: '"' + d.name + '"' }).toString()}">${esc(t("arc.link"))} →</a></p>`;
}

// ---------- words of each camp ----------
export async function viewWords(el) {
  const d = await api("words");
  const chips = (ws) => ws.map((w) => `<span class="chip">${esc(w)}</span>`).join(" ");
  el.innerHTML = `${back}<h2 class="section-title">${esc(t("ex.words"))}<small>${esc(t("ex.wd.window", { d: d.days }))}</small></h2>
    <p class="intro">${esc(t("ex.wd.intro"))}</p>
    <div class="bs-cols">
      <section class="bs-col mainstream"><h3 class="bs-h">${esc(t("camp.mainstream"))} <span class="count">${d.articles.mainstream}</span></h3><p class="words">${chips(d.overall.mainstream)}</p></section>
      <section class="bs-col independent"><h3 class="bs-h">${esc(t("camp.independent"))} <span class="count">${d.articles.independent}</span></h3><p class="words">${chips(d.overall.independent)}</p></section>
    </div>
    <h3 class="bs-h plain">${esc(t("ex.wd.topics"))}</h3>
    ${d.topics.map((x) => `<div class="wd-topic"><a href="#/topic/${x.id}">${esc(x.title)}</a>
      <div class="wd-pair"><span class="m">${chips(x.mainstream)}</span><span class="vs">↔</span><span class="i">${chips(x.independent)}</span></div></div>`).join("") || `<p class="meta">${esc(t("ex.none"))}</p>`}`;
}

// ---------- dates to come ----------
export async function viewAgenda(el) {
  const rows = await api("agenda");
  let kind = sessionStorage.getItem("cp.agKind") || "";
  const draw = () => {
    const list = rows.filter((r) => !kind || r.kind === kind);
    const byDay = {};
    for (const r of list) (byDay[r.date] ||= []).push(r);
    el.querySelector("#ag-list").innerHTML = Object.entries(byDay).map(([d, items]) => {
      const date = new Date(d + "T12:00:00");
      return `<section class="ag-day"><h3>${esc(date.toLocaleDateString(state.lang, { weekday: "long", day: "numeric", month: "long", year: date.getFullYear() !== new Date().getFullYear() ? "numeric" : undefined }))}</h3>
        ${items.map((r) => `<div class="ag-item">${r.kind ? `<span class="mark">${esc(t("ex.ag.kind." + r.kind))}</span> ` : ""}
          <span>${esc(r.sentence)}</span>
          <div class="meta">${r.topic_id ? `<a href="#/topic/${r.topic_id}">${esc(r.topic)}</a> · ` : ""}${esc(r.outlets.join(", "))}</div></div>`).join("")}</section>`;
    }).join("") || `<p class="empty">${esc(t("ex.none"))}</p>`;
  };
  const kinds = ["", "vote", "justice", "meeting", "strike", "release", "deadline"];
  el.innerHTML = `${back}<h2 class="section-title">${esc(t("ex.agenda"))}</h2>
    <p class="intro">${esc(t("ex.ag.intro"))}</p>
    <div class="subnav">${kinds.map((k) => `<a href="#" data-kind="${k}" class="${k === kind ? "active" : ""}">${esc(k ? t("ex.ag.kind." + k) : t("ex.ag.all"))}</a>`).join("")}</div>
    <div id="ag-list"></div>`;
  el.querySelector(".subnav").addEventListener("click", (e) => {
    const a = e.target.closest("[data-kind]"); if (!a) return;
    e.preventDefault(); kind = a.dataset.kind; sessionStorage.setItem("cp.agKind", kind);
    el.querySelectorAll("[data-kind]").forEach((x) => x.classList.toggle("active", x.dataset.kind === kind)); draw();
  });
  draw();
}

// ---------- my news diet ----------
export async function viewDiet(el) {
  const days = +(sessionStorage.getItem("cp.dietDays") || 30);
  const d = await api("diet?days=" + days);
  const m = d.camps.mainstream || 0, i = d.camps.independent || 0;
  const maxO = Math.max(1, ...d.outlets.map(([, c]) => c));
  const maxT = Math.max(1, ...d.themes.map(([, c]) => c));
  el.innerHTML = `${back}<h2 class="section-title">${esc(t("ex.diet"))}
      <small><select id="diet-days">${[7, 30, 90, 365].map((n) => `<option value="${n}" ${n === days ? "selected" : ""}>${esc(t("ex.dt.days", { n }))}</option>`).join("")}</select></small></h2>
    <p class="intro">${esc(t("ex.dt.intro"))}</p>
    ${!d.reads ? `<p class="empty">${esc(t("ex.dt.empty"))}</p>` : `
    ${d.bubble ? `<div class="bubble-alert"><b>${esc(t("ex.dt.bubble." + d.bubble, { p: pct(d.bubble === "mainstream" ? d.mainstream_share : 1 - d.mainstream_share) }))}</b>
      ${d.suggest.length ? `<p>${esc(t("ex.dt.suggest"))}</p><ul>${d.suggest.map((x) => `<li><a href="#/topic/${x.id}">${esc(x.title)}</a></li>`).join("")}</ul>` : ""}</div>` : ""}
    <div class="kpis">
      <div><b>${d.reads}</b><span>${esc(t("ex.dt.reads"))}</span></div>
      <div><b>${pct(d.mainstream_share)} / ${pct(1 - d.mainstream_share)}</b><span>${esc(t("ex.dt.split"))}</span></div>
      <div><b>${d.distinct_outlets}</b><span>${esc(t("ex.dt.outlets"))}</span></div>
      <div><b>${d.avg_independence ?? "–"}</b><span>${esc(t("ex.dt.independence"))}</span></div>
    </div>
    <div class="balance"><span class="m" style="width:${100 * m / ((m + i) || 1)}%"></span><span class="i" style="width:${100 * i / ((m + i) || 1)}%"></span></div>
    <div class="grid2">
      <section><h3 class="bs-h plain">${esc(t("ex.dt.top"))}</h3><table class="themes-table">${d.outlets.map(([n, c]) => `<tr><td>${esc(n)}</td><td><span class="hbar"><span style="width:${100 * c / maxO}%"></span></span> ${c}</td></tr>`).join("")}</table></section>
      <section><h3 class="bs-h plain">${esc(t("ex.dt.themes"))}</h3><table class="themes-table">${d.themes.map(([k, c]) => `<tr><td>${esc(t("theme." + k))}</td><td><span class="hbar"><span style="width:${100 * c / maxT}%"></span></span> ${c}</td></tr>`).join("")}</table></section>
    </div>`}
    <p class="meta">${esc(t("ex.dt.privacy"))} <button class="btn ghost" id="diet-clear">${esc(t("ex.dt.clear"))}</button></p>`;
  el.querySelector("#diet-days").addEventListener("change", (e) => { sessionStorage.setItem("cp.dietDays", e.target.value); viewDiet(el); });
  el.querySelector("#diet-clear").addEventListener("click", async () => {
    if (!confirm(t("ex.dt.clear.confirm"))) return;
    await api("reads", { method: "DELETE" }); toast(t("ex.dt.cleared")); viewDiet(el);
  });
}

// ---------- articles taken down ----------
export async function viewRemoved(el) {
  const d = await api("removed");
  const day = (ts) => new Date(ts * 1000).toLocaleString(state.lang, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  el.innerHTML = `${back}<h2 class="section-title">${esc(t("ex.removed"))}<small>${esc(t("ex.rm.window", { d: d.days }))}</small></h2>
    <p class="intro">${esc(t("ex.rm.intro"))}</p>
    <p class="meta">${esc(t("ex.rm.checked", { n: d.checked }))}</p>
    ${d.by_outlet.length ? `<p class="meta">${esc(t("ex.rm.outlets"))} ${d.by_outlet.map(([n, c]) => `${esc(n)} (${c})`).join(", ")}</p>` : ""}
    ${d.results.map((r) => `<article class="arc-row rm-row">
      <span class="meta">${esc(t("ex.rm.published", { d: day(r.published) }))} · ${esc(t("ex.rm.detected", { d: day(r.detected) }))}</span>
      <a class="outlet ${esc(r.camp || "")}" href="#/source/${esc(r.source_id)}">${esc(r.source_name)}</a>
      <span class="mark removed">${esc(t("ex.rm.reason." + r.reason))}</span>
      <div class="arc-title">${esc(r.title)}</div>
      ${r.summary ? `<p class="meta">${esc(r.summary.replace(/<[^>]+>/g, "").slice(0, 280))}</p>` : ""}
      <div class="meta">${r.wayback ? `<a href="${safeUrl(r.wayback)}" target="_blank" rel="noopener">${esc(t("ex.rm.wayback"))} ↗</a>` : esc(t("ex.rm.nowayback"))}
        · <a href="${safeUrl(r.url)}" target="_blank" rel="noopener">${esc(t("ex.rm.original"))} ↗</a></div>
    </article>`).join("") || `<p class="empty">${esc(t("ex.rm.none"))}</p>`}`;
}

// ---------- share a story as an image ----------
function wrap(ctx, text, maxW) {
  const words = String(text || "").split(/\s+/); const lines = []; let line = "";
  for (const w of words) {
    const test = line ? line + " " + w : w;
    if (ctx.measureText(test).width > maxW && line) { lines.push(line); line = w; } else line = test;
  }
  if (line) lines.push(line);
  return lines;
}
export async function shareImage(tp) {
  const W = 1080, H = 1350, P = 64;
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const x = c.getContext("2d");
  const css = getComputedStyle(document.documentElement);
  const col = (v, d) => (css.getPropertyValue(v) || d).trim() || d;
  const paper = "#f6f1e7", ink = "#1c1a16", main = col("--main", "#2f4b7c"), indie = col("--indie", "#a85a17");
  x.fillStyle = paper; x.fillRect(0, 0, W, H);
  x.fillStyle = ink; x.font = "700 64px Georgia, serif"; x.textAlign = "center"; x.fillText("Counterpoint", W / 2, 110);
  x.font = "italic 28px Georgia, serif"; x.fillText(t("app.tagline"), W / 2, 152);
  x.fillRect(P, 182, W - 2 * P, 3); x.fillRect(P, 190, W - 2 * P, 1);
  x.textAlign = "left"; x.font = "700 50px Georgia, serif";
  let y = 270;
  for (const l of wrap(x, tp.title, W - 2 * P).slice(0, 4)) { x.fillText(l, P, y); y += 62; }
  // balance bar
  const m = tp.mainstream_count, i = tp.independent_count, tot = (m + i) || 1;
  y += 10; x.fillStyle = main; x.fillRect(P, y, (W - 2 * P) * m / tot, 18); x.fillStyle = indie; x.fillRect(P + (W - 2 * P) * m / tot, y, (W - 2 * P) * i / tot, 18);
  y += 52; x.font = "600 24px Helvetica, Arial, sans-serif";
  x.fillStyle = main; x.fillText(`${t("camp.mainstream")} · ${m}`, P, y);
  x.fillStyle = indie; x.textAlign = "right"; x.fillText(`${i} · ${t("camp.independent")}`, W - P, y); x.textAlign = "left";
  y += 40;
  const colW = (W - 3 * P) / 2;
  const column = (arts, x0, color) => {
    let yy = y;
    for (const a of arts.slice(0, 4)) {
      x.fillStyle = color; x.font = "700 22px Helvetica, Arial, sans-serif"; x.fillText((a.source_name || "").toUpperCase(), x0, yy); yy += 32;
      x.fillStyle = ink; x.font = "30px Georgia, serif";
      for (const l of wrap(x, a.title, colW).slice(0, 4)) { x.fillText(l, x0, yy); yy += 38; }
      yy += 22;
      if (yy > H - 200) break;
    }
  };
  column(tp.mainstream || [], P, main);
  column(tp.independent || [], P * 2 + colW, indie);
  const words = tp.digest?.camp_words || {};
  x.fillStyle = ink; x.fillRect(P, H - 150, W - 2 * P, 1);
  x.font = "22px Helvetica, Arial, sans-serif";
  if (words.mainstream?.length) { x.fillStyle = main; x.fillText(words.mainstream.slice(0, 5).join(" · "), P, H - 110); }
  if (words.independent?.length) { x.fillStyle = indie; x.textAlign = "right"; x.fillText(words.independent.slice(0, 5).join(" · "), W - P, H - 110); x.textAlign = "left"; }
  x.fillStyle = "#7a7468"; x.font = "20px Helvetica, Arial, sans-serif";
  x.fillText(new Date().toLocaleDateString(state.lang, { day: "numeric", month: "long", year: "numeric" }) + " · " + t("ex.sh.footer", { n: tp.source_count }), P, H - 60);
  const blob = await new Promise((r) => c.toBlob(r, "image/png"));
  const file = new File([blob], "counterpoint.png", { type: "image/png" });
  if (navigator.canShare?.({ files: [file] })) {
    try { await navigator.share({ files: [file], title: tp.title }); return; } catch { /* cancelled: download instead */ }
  }
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "counterpoint-" + tp.id + ".png";
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  toast(t("ex.sh.saved"));
}
