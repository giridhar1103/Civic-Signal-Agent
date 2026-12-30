"use strict";
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const num = (value, digits = 0) =>
  value == null
    ? "Unavailable"
    : Number(value).toLocaleString("en-US", { maximumFractionDigits: digits });
const signed = (v, digits = 0) => `${v > 0 ? "+" : ""}${num(v, digits)}`;
const dt = (
  day,
  options = { month: "short", day: "numeric", year: "numeric" },
) => new Date(day + "T12:00:00").toLocaleDateString("en-US", options);
const stamp = (value) =>
  value
    ? new Date(value).toLocaleString("en-US", {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
        timeZoneName: "short",
        timeZone: "America/New_York",
      })
    : "Not checked yet";
let overview,
  current,
  currentError,
  activeEvidence,
  evidenceSequence = 0,
  briefSequence = 0,
  evidenceCache = new Map(),
  briefCache = new Map();
let selectedDay = new URLSearchParams(location.search).get("day");
let currentBusy = false;
async function api(path, options = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 100000);
  try {
    const response = await fetch(`./api/${path}`, {
      ...options,
      signal: controller.signal,
    });
    const body = await response.json();
    if (!response.ok)
      throw new Error(body.error || "The request could not be completed.");
    return body;
  } catch (error) {
    if (error.name === "AbortError")
      throw new Error(
        "The source is taking longer than expected. Please try again shortly.",
      );
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}
function toast(message) {
  $("#toast").textContent = message;
  $("#toast").hidden = false;
  setTimeout(() => ($("#toast").hidden = true), 3500);
}
function loading(message) {
  return `<div class="loading"><span class="spinner" aria-hidden="true"></span>${esc(message)}</div>`;
}
function route() {
  const view = ["overview", "investigation", "freshness", "method"].includes(
    location.hash.slice(1),
  )
    ? location.hash.slice(1)
    : "overview";
  $$(".view").forEach((el) => (el.hidden = el.id !== view));
  $$("nav a").forEach((a) => {
    a.classList.toggle("active", a.dataset.view === view);
    if (a.dataset.view === view) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  $("#breadcrumb").textContent = {
    overview: "Overview",
    investigation: "Investigate a day",
    freshness: "Data & freshness",
    method: "How it works",
  }[view];
  if (view === "overview" && overview) renderChart(visibleDays());
  if (
    view === "investigation" &&
    overview &&
    selectedDay &&
    activeEvidence?.day !== selectedDay
  )
    loadEvidence(selectedDay);
  window.scrollTo({ top: 0, behavior: "instant" });
}
window.addEventListener("hashchange", route);
function pick(day) {
  selectedDay = day;
  const url = new URL(location.href);
  url.searchParams.set("day", day);
  url.hash = "investigation";
  history.pushState(null, "", url);
  $("#day-select").value = day;
  route();
}
window.addEventListener("popstate", () => {
  selectedDay = new URLSearchParams(location.search).get("day") || selectedDay;
  route();
});
function visibleDays() {
  return overview.days.slice(-Number($("#window").value));
}
function renderOverview() {
  const days = visibleDays(),
    total = days.reduce((s, d) => s + d.requests, 0),
    flags = days.filter((d) => d.flagged),
    latest = days.at(-1);
  const cards = [
    [
      "Reported requests",
      num(total),
      `Across ${days.length} eligible days`,
      "↗",
    ],
    [
      "Typical day",
      num(total / days.length, 1),
      "Mean daily reported requests",
      "≈",
    ],
    [
      "Days to look into",
      num(flags.length),
      "<b>Passed the unusual-rise screen</b>",
      "⌕",
    ],
    [
      "Latest eligible day",
      num(latest.requests),
      `${dt(latest.day, { month: "short", day: "numeric" })} · ${signed(latest.change_pct, 1)}% vs baseline`,
      "◷",
    ],
  ];
  $("#metrics").innerHTML = cards
    .map(
      ([label, value, foot, icon]) =>
        `<article class="metric"><div class="metric-label">${label}<span class="metric-icon">${icon}</span></div><div class="metric-value">${value}</div><div class="metric-foot">${foot}</div></article>`,
    )
    .join("");
  renderChart(days);
  renderSignals(flags);
  $("#daily-table").innerHTML =
    `<table><caption class="caption">Daily requests and same-weekday median baseline</caption><thead><tr><th>Date</th><th>Reports</th><th>Baseline</th><th>Change</th><th>Screen</th></tr></thead><tbody>${[
      ...days,
    ]
      .reverse()
      .map(
        (d) =>
          `<tr><td><button class="text-button" data-day="${d.day}">${dt(d.day)}</button></td><td>${num(d.requests)}</td><td>${num(d.expected, 1)}</td><td>${signed(d.change_pct, 1)}%</td><td>${d.flagged ? "Unusual rise" : "Within screen"}</td></tr>`,
      )
      .join("")}</tbody></table>`;
}
function renderSignals(flags) {
  const rows = [...flags].sort(
    $("#sort").value === "recent"
      ? (a, b) => b.day.localeCompare(a.day)
      : (a, b) => b.score - a.score,
  );
  $("#signals").innerHTML = rows.length
    ? rows
        .map(
          (d) =>
            `<button class="signal-card" data-day="${d.day}"><div class="card-top"><span>${dt(d.day, { weekday: "long" })}</span><span class="badge">${signed(d.change_pct, 0)}% above baseline</span></div><h3>${dt(d.day)}</h3><div class="signal-stat"><strong>${num(d.requests)}</strong><span>reports · ${num(d.expected, 1)} baseline</span></div><div class="mini-comparison"><i style="width:${Math.min(100, (d.expected / d.requests) * 100)}%"></i></div><div class="signal-bottom"><span>${num(d.difference, 1)} more than baseline</span><span>Explore ↗</span></div></button>`,
        )
        .join("")
    : '<div class="empty-state">No days passed the unusual-rise screen in this window. You can still explore any day in the chart.</div>';
}
function renderChart(days) {
  const width = Math.max(300, Math.round($("#chart").clientWidth)),
    height = 242,
    left = 37,
    right = 12,
    top = 15,
    bottom = 31,
    plotH = height - top - bottom;
  const max =
    Math.ceil(
      Math.max(...days.map((d) => Math.max(d.requests, d.expected || 0))) / 100,
    ) * 100 || 100;
  const x = (i) => left + (i * (width - left - right)) / (days.length - 1),
    y = (v) => top + (1 - v / max) * plotH;
  const points = days.map((d, i) => `${x(i)},${y(d.requests)}`).join(" ");
  const base = days.map((d, i) => `${x(i)},${y(d.expected || 0)}`).join(" ");
  const grid = Array.from({ length: 5 }, (_, i) => {
    const v = (max * i) / 4;
    return `<line class="chart-grid" x1="${left}" x2="${width - right}" y1="${y(v)}" y2="${y(v)}"/><text class="chart-label" x="${left - 9}" y="${y(v) + 3}" text-anchor="end">${num(v)}</text>`;
  }).join("");
  const labels = Array.from({ length: 5 }, (_, i) =>
    Math.round((i * (days.length - 1)) / 4),
  )
    .map(
      (i) =>
        `<text class="chart-label" x="${x(i)}" y="${height - 6}" text-anchor="${i === 0 ? "start" : i === days.length - 1 ? "end" : "middle"}">${dt(days[i].day, { month: "short", day: "numeric" })}</text>`,
    )
    .join("");
  $("#chart").innerHTML =
    `<svg viewBox="0 0 ${width} ${height}" role="img" aria-labelledby="chart-title chart-description"><title id="chart-title">Daily residential noise reports in Manhattan</title><desc id="chart-description">${days.length} days through ${dt(days.at(-1).day)}. Solid line shows reported requests, dashed line shows the weekday baseline. Orange points indicate unusual rises. A data table follows.</desc><defs><linearGradient id="area" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stop-color="#7eaa91" stop-opacity=".22"/><stop offset="100%" stop-color="#7eaa91" stop-opacity=".015"/></linearGradient></defs>${grid}<polygon points="${left},${y(0)} ${points} ${x(days.length - 1)},${y(0)}" fill="url(#area)"/><polyline points="${base}" fill="none" stroke="#acb5a2" stroke-width="1.7" stroke-dasharray="4 4"/><polyline points="${points}" fill="none" stroke="#438474" stroke-width="2" stroke-linejoin="round"/>${days.map((d, i) => (d.flagged ? `<circle class="chart-dot" cx="${x(i)}" cy="${y(d.requests)}" r="4.5"/>` : "")).join("")}${labels}${days.map((d, i) => `<rect class="chart-target" data-index="${i}" data-day="${d.day}" x="${x(i) - Math.max(3, (width - left - right) / days.length / 2)}" y="${top}" width="${Math.max(6, (width - left - right) / days.length)}" height="${plotH}" aria-label="${dt(d.day)}: ${d.requests} reports"/>`).join("")}</svg><div class="chart-tooltip" hidden></div>`;
  $$(".chart-target").forEach((el) => {
    el.addEventListener("pointerenter", () => {
      const d = days[Number(el.dataset.index)];
      $(".chart-tooltip").innerHTML =
        `${dt(d.day)}<br><strong>${num(d.requests)} reports</strong> · ${num(d.expected, 1)} baseline`;
      $(".chart-tooltip").hidden = false;
    });
    el.addEventListener(
      "pointerleave",
      () => ($(".chart-tooltip").hidden = true),
    );
  });
}
function renderCurrent() {
  if (!current) {
    $("#current-content").innerHTML =
      `<h2>${currentError ? "The feed is taking a moment." : "Checking the feed"}</h2><p>${esc(currentError || "Looking for the latest eligible day.")}</p>${currentError ? '<button class="button" id="retry-current">Try again</button>' : loading("Reading public data")}`;
    $("#retry-current")?.addEventListener("click", checkCurrent);
  } else {
    const d = current.latest;
    $("#current-content").innerHTML =
      `<span class="current-badge">${d.flagged ? "An unusual rise" : "Within the volume screen"}</span><h2>${dt(d.day, { month: "long", day: "numeric" })}</h2><div class="current-number">${num(d.requests)}<small>reports</small></div><p>${signed(d.change_pct, 1)}% compared with the ${num(d.expected, 1)} same-weekday baseline.</p><p class="caption">Checked ${stamp(current.checked_at)}.<br>Newest matching source date: ${dt(current.newest_source_day)}.</p>`;
  }
  renderFreshness();
}
function renderFreshness() {
  if (!overview) return;
  const m = overview.metadata;
  const items = [
    [
      "HISTORICAL STUDY",
      dt(m.analyzed_through),
      "Charts include eligible days through this date.",
      "Snapshot saved " + stamp(m.downloaded_at),
    ],
    [
      "NEWEST SOURCE DATE",
      current ? dt(current.newest_source_day) : "Waiting for check",
      "Latest date with matching reports. Held back from the screen.",
      current
        ? `${current.source_age_days} calendar day${current.source_age_days === 1 ? "" : "s"} before today in New York.`
        : "Checking the public feed.",
    ],
    [
      "CURRENT ANALYSIS",
      current ? dt(current.latest_complete_day) : "Not checked yet",
      "Latest eligible day in the current-data window.",
      current
        ? `${current.new_completed_days_since_snapshot} newer eligible days beyond the saved study.`
        : "Historical charts are still available.",
    ],
  ];
  $("#freshness-content").innerHTML =
    `${currentError ? `<div class="notice error">${esc(currentError)} The saved historical snapshot is still available.</div>` : ""}<div class="freshness-grid">${items.map(([title, value, description, foot]) => `<article class="panel"><p class="eyebrow">${title}</p><div class="freshness-value">${value}</div><p>${description}</p><p>${foot}</p></article>`).join("")}</div><div class="freshness-meta"><span><span class="dot"></span>Source schedule: daily publication</span><span>Last successful current check: ${stamp(current?.checked_at)}</span></div>`;
}
async function checkCurrent() {
  if (currentBusy) return;
  currentBusy = true;
  $("#refresh").disabled = true;
  $("#refresh").textContent = "Checking the source...";
  try {
    current = await api("current");
    currentError = null;
  } catch (error) {
    currentError = error.message;
  } finally {
    currentBusy = false;
    $("#refresh").disabled = false;
    $("#refresh").textContent = "Check published data ↻";
    renderCurrent();
  }
}
async function loadEvidence(day) {
  const seq = ++evidenceSequence;
  ++briefSequence;
  activeEvidence = null;
  $("#day-select").value = day;
  $("#evidence-body").innerHTML = "";
  $("#evidence-status").innerHTML = loading(
    "Comparing ZIP codes and problem details with earlier matching weekdays...",
  );
  try {
    const result =
      evidenceCache.get(day) ||
      (await api(`evidence?day=${encodeURIComponent(day)}`));
    evidenceCache.set(day, result);
    if (seq !== evidenceSequence) return;
    activeEvidence = result;
    $("#evidence-status").innerHTML = "";
    renderEvidence(result);
  } catch (error) {
    if (seq !== evidenceSequence) return;
    $("#evidence-status").innerHTML =
      `<div class="notice error">${esc(error.message)} <button id="retry-evidence" class="text-button">Try again</button></div>`;
    $("#retry-evidence").addEventListener("click", () => loadEvidence(day));
  }
}
function dimensionTable(dimension) {
  const rows = dimension.rows,
    max = Math.max(1, ...rows.map((r) => Math.abs(r.change)));
  return `<article class="panel"><p class="eyebrow">WHERE THE CHANGE APPEARS</p><h2>${esc(dimension.label === "ZIP code" ? "Reported ZIP codes" : "Reported problem details")}</h2><p class="dimension-intro">Sorted by increase over the average of eight earlier matching weekdays. Includes decreases and unrecorded values.</p><div class="table-wrap"><table><thead><tr><th>${esc(dimension.label)}</th><th>Reports</th><th>Prior mean</th><th>Change</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(r.label)}<div class="cell-bar" style="width:${(Math.abs(r.change) / max) * 100}%"></div></td><td>${num(r.requests)}</td><td>${num(r.baseline, 1)}</td><td class="${r.change > 0 ? "rise" : "fall"}">${signed(r.change, 1)}</td></tr>`).join("")}</tbody></table></div><p class="table-note">${rows.length} categories · ${num(rows.reduce((s, r) => s + r.requests, 0))} reports in this source query</p></article>`;
}
function renderEvidence(data) {
  const d = data.metrics;
  $("#evidence-body").innerHTML =
    `<div class="evidence-banner"><div><p class="eyebrow">${dt(data.day, { weekday: "long" }).toUpperCase()}</p><h2>${dt(data.day, { month: "long", day: "numeric", year: "numeric" })}</h2><small>${d.flagged ? "Passed the unusual-rise screen" : "Within the volume screen"}</small></div><div><small>Reported requests</small><div class="metric-value">${num(d.requests)}</div></div><div><small>Same-weekday baseline</small><div class="metric-value">${num(d.expected, 1)}</div></div><div><small>Above / below baseline</small><div class="metric-value">${signed(d.change_pct, 1)}%</div></div></div><div class="evidence-grid">${Object.values(data.dimensions).map(dimensionTable).join("")}</div><article class="panel brief-panel"><div class="brief-header"><div><p class="eyebrow">A SECOND LOOK</p><h2>Turn the evidence into a research brief.</h2><p>A focused reading of this day, with references and a practical next question.</p></div><button class="button primary" id="write-brief">Prepare a brief ↗</button></div><div id="brief-output" aria-live="polite"></div></article><details class="source-notes"><summary>Sources, comparison dates and limitations</summary><p>Breakdowns retrieved ${stamp(data.retrieved_at)}. Daily snapshot saved ${stamp(data.snapshot_at)}.</p><p>Comparison dates: ${d.baseline_days.map((day) => dt(day)).join("; ")}.</p>${data.notes.map((note) => `<p>${esc(note)}</p>`).join("")}<p><a class="text-link" href="${esc(data.source)}" target="_blank" rel="noreferrer">View the NYC 311 dataset ↗</a></p></details><button class="button" id="download-evidence">Download evidence ↓</button><div class="context-note"><span>↳</span><p>Category comparisons use a <strong>mean</strong>. The overall screen uses a <strong>median</strong>. Both are useful, but they answer slightly different questions.</p></div>`;
  $("#write-brief").addEventListener("click", writeBrief);
  $("#download-evidence").addEventListener("click", () =>
    download(
      `civic-signal-${data.day}.json`,
      JSON.stringify(
        { ...data, brief: briefCache.get(data.day) || null },
        null,
        2,
      ),
      "application/json",
    ),
  );
  if (briefCache.has(data.day)) renderBrief(briefCache.get(data.day));
}
async function writeBrief() {
  const day = activeEvidence.day,
    seq = ++briefSequence;
  const button = $("#write-brief");
  button.disabled = true;
  button.textContent = "Preparing your brief...";
  $("#brief-output").innerHTML = loading(
    "Choosing a line of inquiry. This can take a minute or two.",
  );
  try {
    let result = await api("brief", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ day }),
    });
    const id = result.id,
      start = Date.now();
    while (result.status === "running") {
      if (seq !== briefSequence) return;
      $("#brief-output").innerHTML = loading(
        result.stage + ". You can keep exploring the source tables.",
      );
      if (Date.now() - start > 300000)
        throw new Error(
          "The brief is taking longer than expected. Try again to check its progress.",
        );
      await new Promise((resolve) => setTimeout(resolve, 2200));
      result = await api(`brief/${id}`);
    }
    if (result.status !== "complete")
      throw new Error(result.error || "The brief could not be completed.");
    briefCache.set(day, result.brief);
    if (seq === briefSequence) renderBrief(result.brief);
  } catch (error) {
    if (seq === briefSequence)
      $("#brief-output").innerHTML =
        `<div class="notice error">${esc(error.message)}</div>`;
  } finally {
    if (seq === briefSequence) {
      button.disabled = false;
      button.textContent = briefCache.has(day)
        ? "Read the saved brief ↗"
        : "Try preparing the brief again ↗";
    }
  }
}
function renderBrief(brief) {
  const refs = new Map(brief.evidence.map((f) => [f.id, f.data]));
  $("#brief-output").innerHTML =
    `<div class="brief-copy"><p class="eyebrow">RESEARCH BRIEF · ${esc(brief.plan.dimension === "incident_zip" ? "LOCATION COMPARISON" : "PROBLEM DETAIL COMPARISON")}</p><h2>${esc(brief.title)}</h2><p>${esc(brief.summary)}</p>${brief.findings.map((f) => `<div class="brief-finding"><p>${esc(f.text)}</p>${f.evidence_ids.map((id) => `<details class="evidence-ref"><summary>Evidence: ${esc(refs.get(id)?.label || "Daily baseline")}</summary><pre>${esc(JSON.stringify(refs.get(id), null, 2))}</pre></details>`).join("")}</div>`).join("")}${brief.follow_up?.hours ? `<details class="source-notes"><summary>Hourly follow-up: ${esc(brief.follow_up.label)}</summary><p>Request creation time in New York. Retrieved ${stamp(brief.follow_up.retrieved_at)}. This does not establish when an incident occurred.</p><div class="table-wrap"><table><thead><tr><th>Hour</th><th>Reports</th><th>Prior mean</th><th>Change</th></tr></thead><tbody>${brief.follow_up.hours.map((h) => `<tr><td>${String(h.hour).padStart(2, "0")}:00</td><td>${num(h.requests)}</td><td>${num(h.baseline, 2)}</td><td>${signed(h.change, 2)}</td></tr>`).join("")}</tbody></table></div></details>` : brief.follow_up?.error ? `<p class="caption">${esc(brief.follow_up.error)}</p>` : ""}<h3>A useful next check</h3><p>${esc(brief.next_check)}</p><p class="brief-footer">${esc(brief.limitation)}</p><p class="brief-footer">Generated ${stamp(brief.generated_at)}. Written by a language model from the evidence above. Review the figures before relying on the interpretation.</p></div>`;
}
function download(name, content, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast("Your download is ready.");
}
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    if (overview && !$("#overview").hidden) renderChart(visibleDays());
  }, 150);
});
$("#window").addEventListener("change", () => overview && renderOverview());
$("#sort").addEventListener(
  "change",
  () => overview && renderSignals(visibleDays().filter((d) => d.flagged)),
);
$("#toggle-table").addEventListener("click", () => {
  const hidden = !$("#daily-table").hidden;
  $("#daily-table").hidden = hidden;
  $("#toggle-table").setAttribute("aria-expanded", String(!hidden));
  $("#toggle-table").textContent = hidden
    ? "View data table ↗"
    : "Hide data table ↑";
});
$("#day-select").addEventListener("change", (event) =>
  pick(event.target.value),
);
$("#refresh").addEventListener("click", checkCurrent);
$("#export").addEventListener("click", () => {
  if (!overview) return;
  const rows = visibleDays();
  download(
    "civic-signal-daily.csv",
    "date,reports,weekday_median,change_percent,flagged\n" +
      rows
        .map((d) =>
          [d.day, d.requests, d.expected, d.change_pct, d.flagged].join(","),
        )
        .join("\n"),
    "text/csv",
  );
});
document.addEventListener("click", (event) => {
  const target = event.target.closest("[data-day]");
  if (target) pick(target.dataset.day);
});
async function init() {
  route();
  try {
    overview = await api("overview");
    if (!overview.days.length)
      throw new Error(
        "The historical study is empty. Please check again after the next data refresh.",
      );
    $("#coverage").textContent =
      `Study through ${dt(overview.metadata.analyzed_through)}`;
    const days = [...overview.days].reverse();
    $("#day-select").innerHTML = days
      .map(
        (d) =>
          `<option value="${d.day}">${dt(d.day)}${d.flagged ? " · Unusual rise" : ""}</option>`,
      )
      .join("");
    if (!days.some((d) => d.day === selectedDay))
      selectedDay = overview.flagged[0]?.day || days[0].day;
    $("#day-select").value = selectedDay;
    renderOverview();
    renderFreshness();
    route();
    checkCurrent();
  } catch (error) {
    $("#app-error").hidden = false;
    $("#app-error").textContent = error.message;
    $("#metrics").innerHTML = "";
  }
}
init();
