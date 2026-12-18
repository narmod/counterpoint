// Blind spots: stories covered by one camp only.
import { api, esc, t, ago, state } from "./app.js";

function item(x, other) {
  const themes = (x.themes || []).map((k) => t("theme." + k)).join(" · ");
  return `<article class="bs-item">
    ${themes ? `<div class="kicker">${esc(themes)}</div>` : ""}
    <h3><a href="#/topic/${x.id}">${esc(x.title)}</a></h3>
    ${x.summary ? `<p>${esc(x.summary)}</p>` : ""}
    <div class="meta">${esc(t("bs.outlets", { n: x.outlets }))} : ${esc(x.names.join(", "))} · ${ago(x.last_ts)}</div>
    <div class="bs-silent">${esc(t("bs.silent." + other, { n: state.bsEnabled?.[other] ?? "" }))}${x.silent.length ? ` <span class="meta">(${esc(x.silent.join(", "))}…)</span>` : ""}</div>
  </article>`;
}

export async function viewBlindspots(el, filterQuery) {
  const min = +(localStorage.getItem("cp.bsMin") || 2);
  const d = await api(`blindspots?min_outlets=${min}&${filterQuery()}`);
  state.bsEnabled = d.enabled;
  const col = (side, other) => `<section class="bs-col ${side}">
      <h3 class="bs-h">${esc(t("bs.only." + side))} <span class="count">${d[side].length}</span></h3>
      <p class="help">${esc(t("bs.only." + side + ".help"))}</p>
      ${d[side].map((x) => item(x, other)).join("") || `<p class="empty">${esc(t("bs.none"))}</p>`}
    </section>`;
  el.innerHTML = `<h2 class="section-title">${esc(t("bs.title"))}
      <small><label>${esc(t("bs.min"))} <select id="bs-min">${[2, 3, 4, 5].map((n) =>
        `<option ${n === min ? "selected" : ""}>${n}</option>`).join("")}</select></label></small></h2>
    <p class="intro">${esc(t("bs.intro"))}</p>
    <div class="bs-cols">${col("mainstream", "independent")}${col("independent", "mainstream")}</div>`;
  el.querySelector("#bs-min").addEventListener("change", (e) => {
    localStorage.setItem("cp.bsMin", e.target.value); viewBlindspots(el, filterQuery);
  });
}
