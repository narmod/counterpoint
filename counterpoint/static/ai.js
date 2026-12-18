// Optional AI analysis boxes (topic, investigation, daily brief) and the alerts page.
import { api, esc, t, ago, toast, state } from "./app.js";

let status = null;
export async function aiStatus() {
  if (!status) status = await api("ai").catch(() => ({ enabled: false }));
  return status;
}

const list = (items) => (items || []).length ? `<ul>${items.map((x) => `<li>${cite(x)}</li>`).join("")}</ul>` : "";
// "[Le Monde, Mediapart]" -> small source chips
const cite = (s) => esc(s).replace(/\[([^\]]{2,120})\]/g, (_, n) => `<span class="ai-cite">${n}</span>`);

const ENGINE_NAMES = { mistral: "Mistral AI", claude: "Claude", openai: "ChatGPT (OpenAI)", gemini: "Gemini", compatible: "", ollama: "Ollama" };
function meta(m) {
  if (!m) return "";
  return `<p class="meta ai-meta">${esc(t("ai.by", { engine: ENGINE_NAMES[m.engine] || m.model, model: m.model }))} · ${ago(m.ts)}
    · ${esc(t("ai.disclaimer"))}</p>`;
}

function renderTopic(r) {
  return `<div class="ai-sum">${cite(r.summary)}</div>
    ${r.agreed?.length ? `<h5>${esc(t("ai.agreed"))}</h5>${list(r.agreed)}` : ""}
    ${r.divergences?.length ? `<h5>${esc(t("ai.divergences"))}</h5><table class="ai-div"><thead><tr><th></th>
      <th class="m">${esc(t("camp.mainstream"))}</th><th class="i">${esc(t("camp.independent"))}</th></tr></thead><tbody>
      ${r.divergences.map((d) => `<tr><td><b>${cite(d.point)}</b></td><td>${cite(d.mainstream)}</td><td>${cite(d.independent)}</td></tr>`).join("")}
      </tbody></table>` : ""}
    ${r.angles?.length ? `<h5>${esc(t("ai.angles"))}</h5>${list(r.angles)}` : ""}
    ${r.questions?.length ? `<h5>${esc(t("ai.questions"))}</h5>${list(r.questions)}` : ""}`;
}

function renderInvestigation(r) {
  return `<div class="ai-sum">${cite(r.summary)}</div>
    ${r.key_points?.length ? `<h5>${esc(t("ai.keypoints"))}</h5>${list(r.key_points)}` : ""}
    ${r.timeline?.length ? `<h5>${esc(t("ai.timeline"))}</h5><ul class="ai-tl">${r.timeline.map((x) =>
      `<li><b>${esc(x.date)}</b> ${cite(x.event)}</li>`).join("")}</ul>` : ""}
    ${r.contradictions?.length ? `<h5>${esc(t("ai.contradictions"))}</h5>${list(r.contradictions)}` : ""}
    ${r.foreign_view ? `<h5>${esc(t("ai.foreign"))}</h5><p>${cite(r.foreign_view)}</p>` : ""}
    ${r.questions?.length ? `<h5>${esc(t("ai.questions"))}</h5>${list(r.questions)}` : ""}`;
}

function renderBrief(r) {
  return `${r.intro ? `<p class="ai-sum">${cite(r.intro)}</p>` : ""}<ol class="ai-brief">${(r.items || []).map((x) =>
    `<li><a href="#/topic/${Number(x.topic_id)}"><b>${esc(x.headline)}</b></a> ${cite(x.text)}</li>`).join("")}</ol>`;
}

function renderStory(r) {
  return `<div class="ai-sum">${cite(r.summary)}</div>
    ${r.changes?.length ? `<h5>${esc(t("ai.changes"))}</h5><ul class="ai-tl">${r.changes.map((x) =>
      `<li><b>${esc(x.date)}</b> ${cite(x.change)}</li>`).join("")}</ul>` : ""}
    ${r.coverage ? `<h5>${esc(t("ai.coverage"))}</h5><p>${cite(r.coverage)}</p>` : ""}
    ${r.next?.length ? `<h5>${esc(t("ai.next"))}</h5>${list(r.next)}` : ""}`;
}

const RENDER = { topic: renderTopic, investigation: renderInvestigation, brief: renderBrief, story: renderStory };

/** Fill box with the AI analysis of path ("topics/12", "investigations/3", "brief"), on demand. */
export async function aiBox(box, kind, path, { title = t("ai.title." + kind) } = {}) {
  const st = await aiStatus();
  if (!st.enabled) {
    box.innerHTML = kind === "brief" ? "" : `<p class="meta ai-off">${esc(t("ai.off"))} <a href="#/admin/ai">${esc(t("ai.setup"))}</a></p>`;
    return;
  }
  const lang = localStorage.getItem("cp.lang") || state.settings?.language || "en";
  const get = path === "brief" ? "brief" : path + "/ai";
  const show = (r) => {
    const has = r && r._meta;
    box.innerHTML = `<section class="ai-box"><div class="ai-h"><h4>✦ ${esc(title)}</h4>
        <button class="btn ${has ? "ghost" : ""}" data-ai>${esc(t(has ? "ai.redo" : "ai.run"))}</button></div>
      ${has ? RENDER[kind](r) + meta(r._meta) : `<p class="meta">${esc(t("ai.hint." + kind))}</p>`}</section>`;
    box.querySelector("[data-ai]").onclick = run.bind(null, has);
  };
  const run = async (refresh) => {
    const btn = box.querySelector("[data-ai]");
    btn.disabled = true;
    btn.textContent = t("ai.running");
    try {
      show(await api(`${get}?lang=${encodeURIComponent(lang)}${refresh ? "&refresh=true" : ""}`, { method: "POST" }));
    } catch (err) {
      toast(err.message);
      btn.disabled = false;
      btn.textContent = t("ai.run");
    }
  };
  show(await api(get).catch(() => ({})));
}

// ---------------------------------------------------------------- alerts
export async function viewWatch(el, args = []) {
  if (args[0]) return viewOne(el, Number(args[0]));
  const [ws, ss] = await Promise.all([api("watches"), api("stories")]);
  el.innerHTML = `<div class="form wide watch">
    <h2 class="section-title">${esc(t("story.followed"))}<small>${esc(t("story.followed.sub"))}</small></h2>
    <div class="watch-list">${ss.map((s) => `<div class="watch-row">
      <a href="#/story/${s.id}"><b>${esc(s.title)}</b> ${s.new ? `<span class="badge">${s.new}</span>` : ""}</a>
      <span class="meta">${esc(t("story.count", { n: s.total, o: s.outlets }))} · ${esc(t("story.last"))} ${ago(s.last_ts)}</span>
      <span></span><span></span></div>`).join("") || `<p class="empty">${esc(t("story.none"))}</p>`}</div>
    <h2 class="section-title" style="margin-top:28px">${esc(t("watch.title"))}<small>${esc(t("watch.sub"))}</small></h2>
    <form id="wf" class="row"><input name="q" placeholder="${esc(t("watch.placeholder"))}" required style="flex:1">
      <label class="check"><input type="checkbox" name="notify"> ${esc(t("watch.notify"))}</label>
      <button class="btn">${esc(t("watch.add"))}</button></form>
    <p class="meta">${esc(t("watch.help"))}</p>
    <div class="watch-list">${ws.map((w) => `<div class="watch-row">
      <a href="#/watch/${w.id}"><b>${esc(w.query)}</b> ${w.new ? `<span class="badge">${w.new}</span>` : ""}</a>
      <span class="meta">${esc(t("watch.count", { n: w.total }))}${w.latest ? " · " + esc(w.latest) : ""}</span>
      <label class="check" title="${esc(t("watch.notify"))}"><input type="checkbox" data-notify="${w.id}" ${w.notify ? "checked" : ""}> 🔔</label>
      <button class="x" data-del="${w.id}" title="${esc(t("watch.delete"))}">×</button></div>`).join("")
      || `<p class="empty">${esc(t("watch.none"))}</p>`}</div></div>`;
  const f = el.querySelector("#wf");
  f.onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("watches", { method: "POST", body: { query: f.q.value, notify: f.notify.checked } });
      viewWatch(el);
      refreshBadge();
    } catch (err) { toast(err.message); }
  };
  el.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
    await api("watches/" + b.dataset.del, { method: "DELETE" });
    viewWatch(el);
    refreshBadge();
  }));
  el.querySelectorAll("[data-notify]").forEach((c) => (c.onchange = () =>
    api("watches/" + c.dataset.notify, { method: "PUT", body: { notify: c.checked } })));
}

async function viewOne(el, id) {
  const w = await api("watches/" + id);
  el.innerHTML = `<div class="form wide watch"><h2 class="section-title">🔔 ${esc(w.query)}
      <small><a href="#/watch">← ${esc(t("watch.title"))}</a></small></h2>
    <p class="meta">${esc(t("watch.count", { n: w.total }))}</p>
    <div class="watch-arts">${w.articles.map((a) => `<div class="watch-art ${a.is_new ? "new" : ""}">
      ${a.is_new ? `<span class="badge">${esc(t("watch.new"))}</span>` : ""}
      <a href="#/read/${a.id}"><b>${esc(a.title)}</b></a>
      <div class="meta">${esc(a.source_name || "")} · ${ago(a.published)}${a.topic_id ? ` · <a href="#/topic/${a.topic_id}">${esc(t("watch.topic"))}</a>` : ""}</div></div>`).join("")
      || `<p class="empty">${esc(t("watch.empty"))}</p>`}</div></div>`;
  refreshBadge();
}

export async function refreshBadge() {
  const a = document.querySelector('#mainnav a[data-route="watch"]');
  if (!a) return;
  const { new: n } = await api("watches/unread").catch(() => ({ new: 0 }));
  a.querySelector(".badge")?.remove();
  if (n) a.insertAdjacentHTML("beforeend", ` <span class="badge">${n > 99 ? "99+" : n}</span>`);
}
