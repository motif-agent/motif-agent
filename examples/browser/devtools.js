const TystioDevtools = (() => {
  const runs = [];
  let options = null;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const t = (key) => options.labels[key] ?? key;

  function show(name, push = true) {
    if (!document.querySelector(`[data-tab="${name}"]`)) name = options.tabs[0];
    for (const button of document.querySelectorAll("[data-tab]")) {
      const on = button.dataset.tab === name;
      button.setAttribute("aria-selected", on ? "true" : "false");
      button.tabIndex = on ? 0 : -1;
    }
    for (const tab of options.tabs) $(`tab-${tab}`).hidden = tab !== name;
    if (name === "agent") openViewer();
    if (push && location.hash !== `#${name}`) history.replaceState(null, "", `#${name}`);
    window.scrollTo({ top: 0 });
  }

  let viewerOpened = false;
  function openViewer() {
    if (viewerOpened) return;
    viewerOpened = true;
    const frame = $("viewer-frame");
    frame.addEventListener("load", () => bridge(frame));
    frame.src = "viewer.html?manifest=manifest.json&run=__tystio_run";
  }

  function bridge(frame) {
    const w = frame.contentWindow, doc = frame.contentDocument;
    if (!w || !doc) return;
    const original = w.fetch.bind(w);
    w.fetch = async (url, init = {}) => {
      const target = new URL(String(url), w.location.href);
      if ((init.method || "GET").toUpperCase() === "POST" && target.pathname.endsWith("/__tystio_run")) {
        const request = JSON.parse(init.body || "{}");
        const response = await options.runAgent(request.agent, request.input || {});
        return new w.Response(JSON.stringify(response), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return original(url, init);
    };
    const filled = new Set();
    const fill = () => {
      const field = doc.getElementById("run-input");
      if (!field) return;
      const agent = (field.getAttribute("aria-label") || "").split(" ")[0];
      const sample = options.samples[agent];
      if (!sample || filled.has(agent)) return;
      filled.add(agent);
      field.value = JSON.stringify(sample(), null, 2);
      field.dispatchEvent(new w.Event("input", { bubbles: true }));
    };
    new w.MutationObserver(fill).observe(doc.body, { childList: true, subtree: true });
    fill();
  }

  function addRun(run) {
    runs.unshift({ ...run, at: new Date() });
    runs.length = Math.min(runs.length, 30);
    renderLog();
    const badge = $("log-count");
    if (badge) badge.textContent = String(runs.length);
  }

  function offset(events, e) {
    const start = Date.parse(events[0]?.at || e.at);
    return `+${Math.max(0, Date.parse(e.at) - start)}ms`;
  }

  function kind(type) {
    if (type.startsWith("verification")) return "verify";
    if (type.startsWith("release")) return "release";
    if (type.startsWith("operation")) return "op";
    if (type.startsWith("run")) return "run";
    return "block";
  }

  function eventRow(events, e) {
    const node = (e.node || "").split(".").pop();
    const verdict = e.decision ? `<b class="dt-${e.decision === "pass" || e.decision === "release" || e.decision === "allow" ? "ok" : e.decision === "fail" || e.decision === "block" || e.decision === "deny" ? "no" : "muted"}">${esc(e.decision)}</b>` : "";
    const attrs = Object.keys(e.attributes || {}).length ? `<pre>${esc(JSON.stringify(e.attributes, null, 2))}</pre>` : "";
    return `<details class="dt-event ev-${kind(e.type)}"><summary><span class="dt-time">${esc(offset(events, e))}</span><span class="dt-type">${esc(e.type)}</span>
      <span class="dt-what">${esc(e.target || node || "")}</span>${verdict}${e.reason ? `<code>${esc(e.reason)}</code>` : ""}</summary>
      <dl><dt>run</dt><dd>${esc(e.run)}</dd>${e.node ? `<dt>node</dt><dd>${esc(e.node)}</dd>` : ""}${e.operation ? `<dt>operation</dt><dd>${esc(e.operation)}</dd>` : ""}</dl>${attrs}</details>`;
  }

  function renderLog() {
    const host = $("log-list");
    if (!host) return;
    if (!runs.length) { host.innerHTML = `<p class="dt-empty">${esc(t("empty"))}</p>`; return; }
    host.innerHTML = runs.map((r, i) => {
      const events = r.events || [];
      const ms = events.length > 1 ? Date.parse(events[events.length - 1].at) - Date.parse(events[0].at) : 0;
      const good = r.decision === "release";
      return `<details class="dt-run"${i === 0 ? " open" : ""}><summary>
          <span class="dt-badge ${good ? "dt-ok" : r.decision ? "dt-no" : "dt-muted"}">${esc(r.decision || t("error"))}</span>
          <span class="dt-agent">${esc(r.agent)}</span>
          <span class="dt-meta">${esc(t(r.source))} · ${events.length} ${esc(t("events"))} · ${ms}ms · ${esc(r.at.toLocaleTimeString())}</span></summary>
        ${r.reason ? `<p class="dt-reason">reason <code>${esc(r.reason)}</code></p>` : ""}
        <div class="dt-events">${events.map((e) => eventRow(events, e)).join("")}</div>
        <details class="dt-io"><summary>${esc(t("input"))}</summary><pre>${esc(JSON.stringify(r.input, null, 2))}</pre></details>
        <details class="dt-io"><summary>${esc(t("output"))}</summary><pre>${esc(JSON.stringify(r.output, null, 2))}</pre></details>
      </details>`;
    }).join("");
  }

  function jsonl() {
    return runs.slice().reverse().flatMap((r) => (r.events || []).map((e) => JSON.stringify({ source: r.source, agent: r.agent, ...e }))).join("\n");
  }

  function init(config) {
    options = config;
    for (const button of document.querySelectorAll("[data-tab]")) {
      button.addEventListener("click", () => show(button.dataset.tab));
      button.addEventListener("keydown", (event) => {
        const i = options.tabs.indexOf(button.dataset.tab);
        const next = event.key === "ArrowRight" ? i + 1 : event.key === "ArrowLeft" ? i - 1 : null;
        if (next === null) return;
        const name = options.tabs[(next + options.tabs.length) % options.tabs.length];
        show(name);
        document.querySelector(`[data-tab="${name}"]`).focus();
      });
    }
    $("log-copy")?.addEventListener("click", () => {
      navigator.clipboard.writeText(jsonl()).then(() => ($("log-status").textContent = t("copied")), () => ($("log-status").textContent = t("copyFailed")));
    });
    $("log-clear")?.addEventListener("click", () => { runs.length = 0; renderLog(); $("log-count").textContent = "0"; });
    window.addEventListener("hashchange", () => show(location.hash.slice(1), false));
    renderLog();
    show(location.hash.slice(1) || options.tabs[0], false);
  }

  const style = document.createElement("style");
  style.textContent = `
  .dt-run{border:1px solid var(--line);border-radius:12px;background:var(--card,var(--bg));margin:0 0 10px;overflow:hidden}
  .dt-run>summary{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;padding:12px 14px;cursor:pointer;min-height:48px}
  .dt-agent{font:600 15px ui-monospace,SFMono-Regular,Menlo,monospace}
  .dt-meta{font-size:13px;color:var(--muted);width:100%}
  .dt-badge{font:600 12px ui-monospace,Menlo,monospace;padding:2px 8px;border-radius:999px;text-transform:uppercase}
  .dt-ok{color:#1d7a3a}.dt-badge.dt-ok{background:#dff5e6}.dt-no{color:#c23b28}.dt-badge.dt-no{background:#ffe3dd}.dt-muted{color:var(--muted)}.dt-badge.dt-muted{background:var(--field,#eee)}
  .dt-reason{margin:0;padding:0 14px 8px;font-size:13px;color:var(--muted)}
  .dt-events{border-top:1px solid var(--line)}
  .dt-event{border-bottom:1px solid var(--line);font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace}
  .dt-event>summary{display:grid;grid-template-columns:64px minmax(0,1fr) auto;gap:2px 8px;padding:8px 14px;cursor:pointer;list-style:none}
  .dt-event>summary::-webkit-details-marker{display:none}
  .dt-time{color:var(--muted);grid-row:span 2}
  .dt-type{font-weight:600;overflow-wrap:anywhere}
  .dt-what{grid-column:2;color:var(--muted);overflow-wrap:anywhere}
  .dt-event>summary>b{grid-column:3;grid-row:1}
  .dt-event>summary>code{grid-column:2/4;color:#c23b28;overflow-wrap:anywhere}
  .ev-verify .dt-type{color:#7a4bd6}.ev-release .dt-type{color:#0b6bcb}.ev-op .dt-type{color:#9a6400}
  .dt-event dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:2px 10px;margin:0;padding:0 14px 6px 86px;color:var(--muted)}
  .dt-event dd{margin:0;overflow-wrap:anywhere}
  .dt-run pre{margin:0 14px 10px;padding:10px;border-radius:8px;background:var(--field,#f4f4f4);font:12px/1.45 ui-monospace,Menlo,monospace;overflow-x:auto;max-height:280px}
  .dt-event pre{margin-left:86px}
  .dt-io>summary{padding:10px 14px;cursor:pointer;font-size:14px;color:var(--muted);min-height:44px}
  .dt-empty{color:var(--muted);border:1px dashed var(--line);border-radius:12px;padding:24px;text-align:center}
  @media(max-width:520px){.dt-event>summary{grid-template-columns:52px minmax(0,1fr) auto;padding:8px 12px}.dt-event dl,.dt-event pre{padding-left:12px;margin-left:12px}}
  `;
  document.head.append(style);
  return { init, addRun, show };
})();
