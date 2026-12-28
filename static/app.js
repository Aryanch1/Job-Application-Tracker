"use strict";
const STAGES = ["saved", "applied", "screening", "interview", "offer", "rejected", "withdrawn"];
const $ = (id) => document.getElementById(id);

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function salary(app) {
  if (app.salary_min == null && app.salary_max == null) return "";
  const fmt = (n) => "$" + Number(n).toLocaleString();
  if (app.salary_min != null && app.salary_max != null)
    return `${fmt(app.salary_min)} to ${fmt(app.salary_max)}`;
  return fmt(app.salary_min ?? app.salary_max);
}

async function loadStats() {
  const s = await api("/api/stats");
  const cards = [
    [s.total, "Total applications"],
    [s.applied_total, "Applied or beyond"],
    [s.response_rate_percent + "%", "Response rate"],
    [s.interview_rate_percent + "%", "Interview rate"],
    [s.offers_total, "Offers"],
    [s.followups_overdue, "Overdue follow ups"],
  ];
  $("stats").innerHTML = cards
    .map(([v, label]) => `<div class="stat"><b>${esc(v)}</b><span>${esc(label)}</span></div>`)
    .join("");
  $("pipeline").innerHTML = STAGES
    .map((stage) => `<span class="chip">${esc(stage)}: ${s.counts_per_stage[stage] ?? 0}</span>`)
    .join("");
}

async function loadApps() {
  const params = new URLSearchParams({
    search: $("search").value, stage: $("stageFilter").value, sort: $("sort").value,
    order: $("sort").value === "company" ? "asc" : "desc",
  });
  const { items } = await api("/api/applications?" + params);
  $("empty").hidden = items.length > 0;
  $("apps").innerHTML = items.map((app) => `
    <article class="app-card">
      <div class="app-top">
        <h3>${esc(app.role)} <span class="meta">at ${esc(app.company)}</span></h3>
        <span class="stage ${esc(app.stage)}">${esc(app.stage)}</span>
      </div>
      <div class="meta">${[app.location, salary(app), app.source,
        app.applied_date ? "Applied " + app.applied_date : ""].filter(Boolean).map(esc).join(" · ")}</div>
      ${app.notes ? `<div>${esc(app.notes)}</div>` : ""}
      <div class="card-actions">
        <select data-stage-for="${app.id}" aria-label="Move stage">
          ${STAGES.map((s) => `<option ${s === app.stage ? "selected" : ""}>${s}</option>`).join("")}
        </select>
        <button class="small" data-followup="${app.id}">Add follow up</button>
        ${app.job_url ? `<a class="small" href="${esc(app.job_url)}" target="_blank" rel="noopener">Job post</a>` : ""}
        <button class="small" data-delete="${app.id}">Delete</button>
      </div>
    </article>`).join("");

  document.querySelectorAll("[data-stage-for]").forEach((select) => {
    select.addEventListener("change", async () => {
      await api(`/api/applications/${select.dataset.stageFor}/stage`, {
        method: "POST", body: JSON.stringify({ stage: select.value }),
      });
      refresh();
    });
  });
  document.querySelectorAll("[data-delete]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Delete this application and its history?")) return;
      await api(`/api/applications/${btn.dataset.delete}`, { method: "DELETE" });
      refresh();
    });
  });
  document.querySelectorAll("[data-followup]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const due = prompt("Follow up date (YYYY-MM-DD):", new Date().toISOString().slice(0, 10));
      if (!due) return;
      const note = prompt("Note:", "Send a polite check in message.") || "";
      try {
        await api(`/api/applications/${btn.dataset.followup}/followups`, {
          method: "POST", body: JSON.stringify({ due_date: due, note }),
        });
        refresh();
      } catch (err) { alert(err.message); }
    });
  });
}

async function loadFollowups() {
  const { items } = await api("/api/followups?status=" + $("followupFilter").value);
  $("followups").innerHTML = items.length ? items.map((f) => `
    <div class="followup ${esc(f.status)}">
      <b>${esc(f.company)}</b> <span class="meta">${esc(f.role)}</span><br>
      <span class="meta">${esc(f.status)} · due ${esc(f.due_date)}</span>
      ${f.note ? `<div>${esc(f.note)}</div>` : ""}
      ${f.completed_at ? "" : `<button class="small" data-complete="${f.id}">Mark done</button>`}
    </div>`).join("")
    : '<p class="hint">Nothing here. You are all caught up.</p>';
  document.querySelectorAll("[data-complete]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/followups/${btn.dataset.complete}/complete`, { method: "POST" });
      refresh();
    });
  });
}

async function refresh() {
  await Promise.all([loadStats(), loadApps(), loadFollowups()]);
}

$("addForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const payload = Object.fromEntries(form.entries());
  for (const key of ["salary_min", "salary_max"]) {
    payload[key] = payload[key] === "" ? null : Number(payload[key]);
  }
  try {
    await api("/api/applications", { method: "POST", body: JSON.stringify(payload) });
    event.target.reset();
    $("formError").textContent = "";
    refresh();
  } catch (err) {
    $("formError").textContent = err.message;
  }
});

$("seedBtn").addEventListener("click", async () => {
  const result = await api("/api/seed", { method: "POST" });
  alert(result.created ? `Added ${result.created} demo applications.` : "Demo data is already loaded.");
  refresh();
});

$("importBtn").addEventListener("click", async () => {
  try {
    let payload;
    const file = $("importFile").files[0];
    if (file) {
      const text = await file.text();
      payload = file.name.endsWith(".csv") ? { format: "csv", content: text } : JSON.parse(text);
    } else {
      payload = JSON.parse($("importText").value);
    }
    const result = await api("/api/import", { method: "POST", body: JSON.stringify(payload) });
    $("importResult").textContent =
      `Imported ${result.imported}, skipped ${result.skipped_duplicates} duplicates, ${result.errors.length} errors.`;
    refresh();
  } catch (err) {
    $("importResult").textContent = err.message;
  }
});

for (const id of ["search", "stageFilter", "sort"]) $(id).addEventListener("input", loadApps);
$("followupFilter").addEventListener("change", loadFollowups);
refresh().catch((err) => { $("empty").hidden = false; $("empty").textContent = err.message; });
