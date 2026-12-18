// A followed story over time: timeline by day, what changed, who still covers it.
import { api, esc, t, ago, toast, $ } from "./app.js";
import { aiBox, refreshBadge } from "./ai.js";

const day = (d) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });

export async function viewStory(el, id) {
  const s = await api("stories/" + id);
  const max = Math.max(1, ...s.timeline.map((d) => d.count));
  const outlets = (status) => s.outlets.filter((o) => o.status === status);
  el.innerHTML = `<div class="story">
    <div class="topic-head"><a class="back" href="#/watch">← ${esc(t("story.followed"))}</a>
      <div class="kicker" style="margin-top:12px">${esc(t(s.active ? "story.active" : "story.quiet"))}</div>
      <h1>${esc(s.title)}</h1>
      <div class="meta">${esc(t("story.count", { n: s.total, o: s.outlets.length }))}
        ${s.first_ts ? ` · ${esc(t("story.since"))} ${new Date(s.first_ts * 1000).toLocaleDateString()}` : ""}
        ${s.new ? ` · <b>${esc(t("story.new", { n: s.new }))}</b>` : ""}</div>
      <div class="row story-actions">
        <label class="check"><input type="checkbox" id="snotify" ${s.notify ? "checked" : ""}> 🔔 ${esc(t("watch.notify"))}</label>
        <button class="btn ghost" id="sstop">${esc(t("story.unfollow"))}</button></div></div>
    <div id="ai-story"></div>
    <div class="story-grid">
      <section><h3 class="section-title">${esc(t("story.timeline"))}</h3>
        ${s.timeline.map((d) => `<div class="sday">
          <div class="sday-h"><b>${esc(day(d.day))}</b>
            <span class="sbar"><i class="m" style="width:${(d.mainstream / max) * 100}%"></i><i class="i" style="width:${(d.independent / max) * 100}%"></i></span>
            <span class="meta">${d.count}</span></div>
          ${d.new_names.length ? `<div class="meta">${esc(t("story.newnames"))} ${d.new_names.map((n) => `<span class="tag">${esc(n)}</span>`).join(" ")}</div>` : ""}
          <ul>${d.articles.map((a) => `<li class="${esc(a.camp)}">${a.is_new ? `<span class="badge">${esc(t("watch.new"))}</span> ` : ""}
            <a href="#/read/${a.id}">${esc(a.title)}</a> <span class="meta">${esc(a.source_name || "")}</span></li>`).join("")}</ul></div>`).join("")}
      </section>
      <aside><h3 class="section-title">${esc(t("story.who"))}</h3>
        ${["active", "dropped", "quiet"].map((st) => outlets(st).length ? `<h5>${esc(t("story.o." + st))}</h5><ul class="souts">
          ${outlets(st).map((o) => `<li><span class="gdot ${o.camp === "independent" ? "independent" : "mainstream"}"></span>${esc(o.name || o.source_id)}
            <span class="meta">${o.count} · ${st === "active" ? ago(o.last) : esc(t("story.silent", { n: o.silent_days }))}</span></li>`).join("")}</ul>` : "").join("")}
        <p class="meta">${esc(t("story.how"))}</p></aside>
    </div></div>`;
  aiBox($("#ai-story", el), "story", "stories/" + id);
  $("#snotify", el).onchange = (e) => api("stories/" + id, { method: "PUT", body: { notify: e.target.checked } });
  $("#sstop", el).onclick = async () => {
    await api("stories/" + id, { method: "DELETE" });
    toast(t("story.unfollowed"));
    location.hash = "#/watch";
  };
  refreshBadge();
}
