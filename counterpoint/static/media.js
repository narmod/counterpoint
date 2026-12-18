// « Les médias » : every outlet on one page — who owns it, how it is paid for, its independence score, the
// reader's stars, and what Counterpoint measured on its articles. Sortable, filterable, exportable.
import { api, esc, t, state, countryName, stars } from "./app.js";

const pct = (x) => x == null ? "–" : Math.round(x * 100) + " %";
const delay = (m) => m == null ? "–" : m < 1 ? t("bh.first") : m < 90 ? `+${m} min` : m < 2880 ? `+${Math.round(m / 60)} h` : `+${Math.round(m / 1440)} j`;
const sc = (s) => s == null ? "" : s >= 65 ? "s-high" : s >= 40 ? "s-mid" : "s-low";

// column: key, group, how to show it; "num" columns sort high to low (delay: low to high)
const COLS = [
  { k: "name", g: "who", show: (r) => `<a class="outlet ${esc(r.camp)}" href="#/source/${esc(r.id)}">${esc(r.name)}</a>` },
  { k: "country", nw: true, g: "who", show: (r) => esc(r.country ? countryName(r.country) : t("md.intl")) },
  { k: "camp", nw: true, g: "who", show: (r) => `<span class="camp-dot ${esc(r.camp)}"></span>${esc(t("camp." + (r.camp || "mainstream")))}` },
  { k: "scope", nw: true, g: "who", show: (r) => esc(r.scope ? t("scope." + r.scope) : "–") },
  { k: "owner", g: "pay", show: (r) => r.owner ? `${esc(r.owner)}${r.owners.length > 1 ? ` <span class="meta">+${r.owners.length - 1}</span>` : ""}${r.owner_kind ? `<br><span class="meta">${esc(t("md.kind." + r.owner_kind))}</span>` : ""}` : `<span class="meta">${esc(t("md.noowner"))}</span>` },
  { k: "statemedia", g: "pay", show: (r) => r.state_media ? `<span title="${esc(t("md.smm." + r.state_media))}">${esc(t("md.smm." + r.state_media))}</span>` : "" },
  { k: "funding", g: "pay", show: (r) => esc(r.funding ? t("md.fund." + r.funding) : "–") },
  { k: "paywall", nw: true, g: "pay", show: (r) => esc(t("paywall." + (r.paywall || "unknown"))) },
  { k: "score", g: "pay", num: true, show: (r) => r.score == null ? "–" : `<button class="score ${sc(r.score)}" data-score="${esc(r.id)}">${r.score}</button>` },
  { k: "trust", g: "me", num: true, show: (r) => stars(r.trust) || "–" },
  { k: "articles", g: "seen", num: true, show: (r) => r.articles || "–" },
  { k: "original_share", g: "seen", num: true, show: (r) => r.articles ? pct(r.original_share) : "–" },
  { k: "copied_from", g: "seen", num: true, show: (r) => r.copied_from || "" },
  { k: "wire_credit", g: "seen", num: true, show: (r) => r.wire_credit || "" },
  { k: "median_delay_min", g: "seen", num: true, asc: true, show: (r) => esc(delay(r.median_delay_min)) },
  { k: "coverage", g: "seen", num: true, show: (r) => pct(r.coverage) },
  { k: "title_changes", g: "seen", num: true, show: (r) => r.title_changes || "" },
  { k: "removed", g: "seen", num: true, show: (r) => r.removed ? `<a href="#/removed">${r.removed}</a>` : "" },
];
const GROUPS = ["who", "pay", "me", "seen"];

function csv(rows) {
  const keys = ["name", "site", "country", "camp", "scope", "lang", "owner", "owners", "owner_kind", "funding", "state_media", "owners_from", "paywall",
    "score", "confidence", "trust", "enabled", "articles", "original_share", "copied_from", "wire_credit",
    "median_delay_min", "topics", "coverage", "title_changes", "removed"];
  const cell = (v) => { const s = Array.isArray(v) ? v.join(" ; ") : String(v ?? ""); return /[",;\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  return "\ufeff" + [keys.join(","), ...rows.map((r) => keys.map((k) => cell(r[k])).join(","))].join("\n");
}

export async function viewMedia(el) {
  const all = await api("outlets/benchmark");
  const saved = JSON.parse(sessionStorage.getItem("cp.media") || "{}");
  const st = { sort: "articles", q: "", camp: "", country: "", followed: true, ...saved };
  const countries = [...new Set(all.map((r) => r.country || ""))].sort((a, b) => (a ? countryName(a) : "~").localeCompare(b ? countryName(b) : "~"));

  el.innerHTML = `<a class="back" href="#/explore">← ${esc(t("ex.title"))}</a>
    <h2 class="section-title">${esc(t("md.title"))}<small>${esc(t("md.sub", { n: all.length }))}</small></h2>
    <p class="intro">${esc(t("md.intro"))}</p>
    <form class="md-filters" onsubmit="return false">
      <input type="search" name="q" placeholder="${esc(t("md.search"))}" value="${esc(st.q)}">
      <select name="camp"><option value="">${esc(t("md.allcamps"))}</option>
        ${["mainstream", "independent"].map((c) => `<option value="${c}" ${st.camp === c ? "selected" : ""}>${esc(t("camp." + c))}</option>`).join("")}</select>
      <select name="country"><option value="">${esc(t("md.allcountries"))}</option>
        ${countries.map((c) => `<option value="${esc(c || "-")}" ${st.country === (c || "-") ? "selected" : ""}>${esc(c ? countryName(c) : t("md.intl"))}</option>`).join("")}</select>
      <label class="check"><input type="checkbox" name="followed" ${st.followed ? "checked" : ""}> ${esc(t("md.followed"))}</label>
      <button class="btn ghost" type="button" id="md-csv">${esc(t("md.csv"))}</button>
    </form>
    <div class="md-summary meta" id="md-summary"></div>
    <div class="table-wrap"><table class="admin-table outlets md-table" id="md-table"></table></div>
    <p class="meta">${esc(t("md.legend"))}</p>`;

  const visible = () => {
    const q = st.q.trim().toLowerCase();
    return all.filter((r) => (!st.followed || r.enabled) && (!st.camp || r.camp === st.camp)
      && (!st.country || (st.country === "-" ? !r.country : r.country === st.country))
      && (!q || [r.name, r.owner, ...(r.owners || []), r.site].some((x) => (x || "").toLowerCase().includes(q))));
  };
  const draw = () => {
    sessionStorage.setItem("cp.media", JSON.stringify(st));
    const col = COLS.find((c) => c.k === st.sort) || COLS[9];
    const rows = visible().sort((a, b) => {
      if (!col.num) return String(a[col.k] ?? "~").localeCompare(String(b[col.k] ?? "~"), state.lang);
      const x = a[col.k], y = b[col.k];
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      return col.asc ? x - y : y - x;
    });
    const scored = rows.filter((r) => r.score != null);
    const avg = (camp) => { const s = scored.filter((r) => r.camp === camp); return s.length ? Math.round(s.reduce((n, r) => n + r.score, 0) / s.length) : "–"; };
    const owners = new Set(rows.map((r) => r.owner).filter(Boolean));
    $("#md-summary").textContent = t("md.summary", { n: rows.length, o: owners.size, m: avg("mainstream"), i: avg("independent") });
    $("#md-table").innerHTML = `<thead>
        <tr class="groups">${GROUPS.map((g) => `<th colspan="${COLS.filter((c) => c.g === g).length}">${esc(t("md.g." + g))}</th>`).join("")}</tr>
        <tr>${COLS.map((c) => `<th><button data-sort="${c.k}" class="${c.k === st.sort ? "active" : ""}" title="${esc(t("md.col." + c.k + ".help"))}">${esc(t("md.col." + c.k))}</button></th>`).join("")}</tr></thead>
      <tbody>${rows.map((r) => `<tr class="${r.enabled ? "" : "off"}">${COLS.map((c) => `<td class="${c.num ? "num" : c.nw ? "nw" : ""}">${c.show(r)}</td>`).join("")}</tr>`).join("")
        || `<tr><td colspan="${COLS.length}" class="meta">${esc(t("md.none"))}</td></tr>`}</tbody>`;
  };
  const $ = (s) => el.querySelector(s);
  const form = $(".md-filters");
  form.addEventListener("input", () => {
    st.q = form.q.value; st.camp = form.camp.value; st.country = form.country.value; st.followed = form.followed.checked; draw();
  });
  el.addEventListener("click", (e) => {
    const b = e.target.closest("[data-sort]");
    if (b) { st.sort = b.dataset.sort; draw(); }
  });
  $("#md-csv").addEventListener("click", () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv(visible())], { type: "text/csv;charset=utf-8" }));
    a.download = `counterpoint-medias-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click(); URL.revokeObjectURL(a.href);
  });
  draw();
}
