// Frontend: talks only to the API Gateway (same origin).
const $ = (sel) => document.querySelector(sel);

async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const served = res.headers.get("X-Served-By");
  if (served) $("#served-by").textContent = `served by ${served} · request ${res.headers.get("X-Request-ID")}`;
  const data = res.status === 204 ? null : await res.json();
  if (!res.ok) throw new Error(data?.error || res.statusText);
  return data;
}

function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " error" : "");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => t.classList.add("hidden"), 3500);
}

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function loadStats() {
  const s = await api("GET", "/api/stats");
  $("#s-open").textContent = s.open;
  $("#s-progress").textContent = s.in_progress;
  $("#s-closed").textContent = s.closed;
  $("#s-total").textContent = s.total;
}

async function loadBugs() {
  const params = new URLSearchParams();
  if ($("#f-status").value) params.set("status", $("#f-status").value);
  if ($("#f-priority").value) params.set("priority", $("#f-priority").value);
  const bugs = await api("GET", "/api/bugs?" + params);
  $("#empty").classList.toggle("hidden", bugs.length > 0);
  $("#bug-rows").innerHTML = bugs.map((b) => `
    <tr>
      <td>${b.id}</td>
      <td><strong>${esc(b.title)}</strong><br><span class="muted">${esc(b.description)}</span></td>
      <td><span class="prio ${b.priority}">${b.priority}</span></td>
      <td><select data-status="${b.id}">
        ${["Open", "In Progress", "Closed"].map((s) => `<option ${s === b.status ? "selected" : ""}>${s}</option>`).join("")}
      </select></td>
      <td>
        <span class="badge ${b.validity}">${b.validity}</span>
        <button class="small secondary" data-validity="${b.id}" data-value="valid">real bug</button>
        <button class="small secondary" data-validity="${b.id}" data-value="invalid">not a bug</button>
      </td>
    </tr>`).join("");
}

function drawGraph(g) {
  const svg = $("#graph");
  if (!g.nodes.length) { svg.innerHTML = `<text x="20" y="40" fill="#6b7280">No bugs yet</text>`; return; }
  // Layout: x = depth level (longest blocker chain), y = position inside the level.
  const byLevel = {};
  g.nodes.forEach((n) => (byLevel[n.level] ||= []).push(n));
  const levels = Object.keys(byLevel).length;
  const pos = {};
  Object.entries(byLevel).forEach(([lvl, nodes]) => {
    nodes.forEach((n, i) => {
      pos[n.id] = { x: 50 + (lvl * 420) / Math.max(1, levels - 1), y: ((i + 1) * 240) / (nodes.length + 1) };
    });
  });
  const color = { high: "#c62828", medium: "#b26a00", low: "#2e7d32" };
  const edges = g.edges.map((e) => {
    const a = pos[e.from], b = pos[e.to];
    return `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="#9aa3b2" stroke-width="1.5" marker-end="url(#arrow)"/>`;
  }).join("");
  const nodes = g.nodes.map((n) => {
    const p = pos[n.id];
    const closed = n.status === "Closed";
    return `<g><title>#${n.id} ${esc(n.title)} (${n.status}, ${n.priority}, unblocks ${n.impact})</title>
      <circle cx="${p.x}" cy="${p.y}" r="17" fill="${closed ? "#e5e7eb" : "#fff"}" stroke="${color[n.priority]}" stroke-width="2.5"/>
      <text x="${p.x}" y="${p.y + 4}" text-anchor="middle" font-size="12" fill="#1d2330">${n.id}</text></g>`;
  }).join("");
  svg.innerHTML = `<defs><marker id="arrow" viewBox="0 0 10 10" refX="27" refY="5" markerWidth="7" markerHeight="7" orient="auto">
    <path d="M0,0 L10,5 L0,10 z" fill="#9aa3b2"/></marker></defs>${edges}${nodes}`;
  $("#fix-order").textContent = g.fix_order.length ? g.fix_order.map((id) => "#" + id).join(" → ") : "nothing to fix";
}

async function loadGraph() { drawGraph(await api("GET", "/api/graph")); }

async function loadSystem() {
  const s = await fetch("/gateway/status").then((r) => r.json());
  $("#system").textContent =
    s.backends.map((b) => `${b.name.padEnd(10)} ${b.healthy ? "UP  " : "DOWN"} served=${b.served}`).join("\n") +
    `\ncache: size=${s.cache.size} hits=${s.cache.hits} misses=${s.cache.misses} hit_rate=${s.cache.hit_rate}` +
    `\nrate limiter: ${s.rate_limiter.rate_per_sec}/s, burst ${s.rate_limiter.capacity}, rejected=${s.rate_limiter.rejected}` +
    `\nwrite DB: ${s.databases.primary}\nread DB : ${s.databases.replica}`;
}

async function refresh() {
  try { await Promise.all([loadStats(), loadBugs(), loadGraph()]); await loadSystem(); }
  catch (e) { toast(e.message, true); }
}

$("#bug-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = new FormData(ev.target);
  try {
    const bug = await api("POST", "/api/bugs", Object.fromEntries(f));
    ev.target.reset();
    $("#analysis").classList.add("hidden");
    toast(`Bug #${bug.id} added`);
    refresh();
  } catch (e) { toast(e.message, true); }
});

$("#analyze-btn").addEventListener("click", async () => {
  const f = new FormData($("#bug-form"));
  try {
    const r = await api("POST", "/api/analyze", { title: f.get("title"), description: f.get("description") });
    const dups = r.duplicates.length
      ? r.duplicates.map((d) => `#${d.id} “${esc(d.title)}” (${Math.round(d.similarity * 100)}% similar)`).join("<br>")
      : "none found";
    $("#analysis").innerHTML = `
      <div>Verdict: <span class="verdict ${r.verdict}">${r.verdict === "valid" ? "Looks like a real bug" : "Probably not a bug"}</span>
        (${Math.round(r.confidence * 100)}% confidence)</div>
      <div class="muted">Key words: ${r.reasons.length ? r.reasons.map(esc).join(", ") : "-"}</div>
      <div>Suggested priority: <span class="prio ${r.suggested_priority}">${r.suggested_priority}</span>
        <button type="button" class="small secondary" id="use-prio">use it</button></div>
      <div>Possible duplicates:<br>${dups}</div>
      <div class="muted">Model trained on ${r.training_size} examples (Naive Bayes + TF-IDF)</div>`;
    $("#analysis").classList.remove("hidden");
    $("#use-prio").onclick = () => ($("#bug-form").priority.value = r.suggested_priority);
  } catch (e) { toast(e.message, true); }
});

$("#dep-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = Object.fromEntries(new FormData(ev.target));
  try {
    await api("POST", "/api/dependencies", { blocker_id: +f.blocker_id, blocked_id: +f.blocked_id });
    ev.target.reset();
    toast(`#${f.blocker_id} now blocks #${f.blocked_id}`);
    refresh();
  } catch (e) { toast(e.message, true); }
});

$("#bug-rows").addEventListener("change", async (ev) => {
  const id = ev.target.dataset.status;
  if (!id) return;
  try { await api("PATCH", `/api/bugs/${id}/status`, { status: ev.target.value }); toast(`Bug #${id} → ${ev.target.value}`); }
  catch (e) { toast(e.message, true); }
  refresh();
});

$("#bug-rows").addEventListener("click", async (ev) => {
  const id = ev.target.dataset.validity;
  if (!id) return;
  try { await api("PATCH", `/api/bugs/${id}/validity`, { validity: ev.target.dataset.value }); toast("Saved. The ML model will learn from it."); refresh(); }
  catch (e) { toast(e.message, true); }
});

$("#f-status").addEventListener("change", loadBugs);
$("#f-priority").addEventListener("change", loadBugs);
refresh();
