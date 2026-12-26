let currentScenario = "nominal";

// Track previous panel health so auto-refreshes preserve user-toggled open/closed drawers
// while still auto-expanding a panel if its status flips to unhealthy.
const lastPanelHealth = {};

const ICONS = {
  ok: `<svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="8"/><path d="M6.5 10.3 8.8 12.6 13.7 7.6"/></svg>`,
  bad: `<svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="8"/><path d="m7.2 7.2 5.6 5.6M12.8 7.2l-5.6 5.6"/></svg>`,
  neutral: `<svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="8"/><path d="M10 9v4M10 6.5h.01"/></svg>`,
  okSm: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 8.5 6.5 11.5 12.5 4.8"/></svg>`,
  badSm: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m4.5 4.5 7 7M11.5 4.5l-7 7"/></svg>`,
  chevron: `<svg class="chevron-icon" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m4 6 4 4 4-4"/></svg>`,
};

function statusGlyph(kind) {
  const icon = ICONS[kind] || ICONS.neutral;
  return `<span class="status-glyph ${kind}" aria-hidden="true">${icon}</span>`;
}

function tallyPills(okCount, failCount, total, neutralLabel) {
  if (neutralLabel) {
    return `<span class="tally-pill neutral">${escapeHtml(neutralLabel)}</span>`;
  }
  const okNum = Number.isFinite(Number(okCount)) ? Number(okCount) : 0;
  const failNum = Number.isFinite(Number(failCount)) ? Number(failCount) : 0;
  const totalNum = Number.isFinite(Number(total)) ? Number(total) : 0;

  if (failNum === 0) {
    return `<span class="tally-pill ok">${ICONS.okSm}<span>${okNum}/${totalNum}</span></span>`;
  }
  const parts = [];
  if (okNum > 0) {
    parts.push(`<span class="tally-pill ok">${ICONS.okSm}<span>${okNum}/${totalNum}</span></span>`);
  }
  parts.push(`<span class="tally-pill bad">${ICONS.badSm}<span>${failNum}/${totalNum}</span></span>`);
  return parts.join("");
}

function resolvePanelOpen(container, panelKey, isHealthy) {
  const existing = container.querySelector(`details.group-panel[data-panel="${panelKey}"]`);
  const prevHealth = lastPanelHealth[panelKey];
  const shouldOpen =
    existing && prevHealth === isHealthy
      ? existing.open
      : !isHealthy;
  lastPanelHealth[panelKey] = isHealthy;
  return shouldOpen;
}

function captureOpenItemKeys(container) {
  const openKeys = new Set();
  container.querySelectorAll("details[data-item-key]").forEach(el => {
    if (el.open) openKeys.add(el.getAttribute("data-item-key"));
  });
  return openKeys;
}

async function fetchStatus() {
  try {
    const url = `/api/status?scenario=${encodeURIComponent(currentScenario)}`;
    const res = await fetch(url);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderDashboard(data);
  } catch (err) {
    console.error("Fetch error:", err);
    document.getElementById("master-status-text").textContent = "API CONNECTION FAILED";
    document.getElementById("master-status-pill").className = "status-pill degraded";
  }
}

function setScenario(scen) {
  currentScenario = scen;
  document.getElementById("btn-nominal").classList.toggle("active", scen === "nominal");
  document.getElementById("btn-degraded").classList.toggle("active", scen === "degraded");
  fetchStatus();
}

function renderDashboard(data) {
  if (data.is_mock) {
    document.getElementById("preview-bar").style.display = "flex";
  }

  // Master Status Pill
  const pill = document.getElementById("master-status-pill");
  const pillText = document.getElementById("master-status-text");
  if (data.overall_healthy) {
    pill.className = "status-pill nominal";
    pillText.textContent = "ALL SYSTEMS NOMINAL";
  } else {
    pill.className = "status-pill degraded";
    pillText.textContent = `${data.attention_count} ATTENTION ITEMS`;
  }

  // Attention box
  const attnBox = document.getElementById("attention-box");
  const attnList = document.getElementById("attention-list");
  const exportBtn = document.getElementById("export-btn");
  if (data.attention_count > 0 && data.attention_items) {
    attnBox.style.display = "block";
    attnList.innerHTML = data.attention_items.map(it => `<li>${escapeHtml(it)}</li>`).join("");
    if (exportBtn) exportBtn.classList.add("has-issues");
  } else {
    attnBox.style.display = "none";
    if (exportBtn) exportBtn.classList.remove("has-issues");
  }

  // System Vitals
  const sys = data.system || {};
  document.getElementById("system-meta").textContent =
    `${sys.hostname || "nuc"} • ${sys.os_name || "Linux"} • ${sys.uptime_text || ""}`;

  // CPU
  const cpuVal = sys.cpu_percent != null ? `${sys.cpu_percent}%` : "--%";
  document.getElementById("cpu-val").textContent = cpuVal;
  document.getElementById("cpu-bar").style.width = `${Math.min(100, sys.cpu_percent || 0)}%`;
  const load = sys.load_avg ? sys.load_avg.join(", ") : "--";
  document.getElementById("load-val").textContent = `Load avg: ${load}`;

  // RAM
  if (sys.memory) {
    document.getElementById("ram-val").textContent = `${sys.memory.used_gb} GB / ${sys.memory.total_gb} GB`;
    document.getElementById("ram-bar").style.width = `${sys.memory.percent}%`;
    document.getElementById("ram-percent").textContent = `${sys.memory.percent}% used`;
  }

  // Disk
  if (sys.disk) {
    document.getElementById("disk-val").textContent = `${sys.disk.free_gb} GB Free`;
    document.getElementById("disk-bar").style.width = `${sys.disk.percent}%`;
    document.getElementById("disk-percent").textContent = `${sys.disk.total_gb} GB total (${sys.disk.percent}% used)`;
  }

  // Updates & Net
  if (sys.updates) {
    const ub = document.getElementById("updates-badge");
    ub.textContent = sys.updates.summary || "Updates OK";
    ub.className = `badge ${sys.updates.security_updates > 0 ? "danger" : "nominal"}`;
  }
  const rb = document.getElementById("reboot-badge");
  rb.style.display = sys.reboot_required ? "inline-flex" : "none";
  rb.className = "badge warning";

  document.getElementById("inet-dot").className = `indicator-dot ${sys.internet_ok ? "online" : ""}`;
  document.getElementById("tailscale-dot").className = `indicator-dot ${sys.tailscale_ok ? "online" : ""}`;

  // One-Look Collapsible Health Panels
  renderUps(data.ups || null);
  renderPipelines(data.backups || {});
  renderCoreApps((data.apps || {}).core_apps || []);
  renderWatchtowers((data.apps || {}).watchtowers || []);
  renderContainers((data.apps || {}).containers || []);

  document.getElementById("last-updated-text").textContent = new Date().toLocaleTimeString();
}

function renderUps(ups) {
  const container = document.getElementById("ups-container");
  if (!container) return;

  if (!ups || !ups.configured) {
    lastPanelHealth.ups = true;
    const msg = (ups && ups.status_text) || "No UPS configured on this server.";
    container.innerHTML = `
      <details class="group-panel" data-panel="ups">
        <summary class="group-summary">
          <div class="group-title-wrap">
            ${statusGlyph("neutral")}
            <div class="group-heading-text">
              <div class="group-name">Power &amp; UPS Protection</div>
              <div class="group-sub">Not configured on this host</div>
            </div>
          </div>
          <div class="group-right">
            ${tallyPills(0, 0, 0, "Optional")}
            ${ICONS.chevron}
          </div>
        </summary>
        <div class="group-body">
          <div class="pipeline-sub">${escapeHtml(msg)}</div>
        </div>
      </details>
    `;
    return;
  }

  const healthy = Boolean(ups.healthy);
  const shouldOpen = resolvePanelOpen(container, "ups", healthy);

  const chargeRaw = ups.battery_charge != null ? Number(ups.battery_charge) : NaN;
  const chargePct = Number.isFinite(chargeRaw) ? Math.max(0, Math.min(100, chargeRaw)) : null;
  let chargeBarClass = "ups-bar-good";
  if (chargePct != null) {
    if (!healthy && (ups.status_raw || "").includes("OB")) {
      chargeBarClass = chargePct < 20 ? "ups-bar-danger" : "ups-bar-warn";
    } else if (chargePct < 20) {
      chargeBarClass = "ups-bar-danger";
    } else if (chargePct < 50) {
      chargeBarClass = "ups-bar-warn";
    }
  }

  const loadRaw = ups.load_percent != null ? Number(ups.load_percent) : NaN;
  const loadPct = Number.isFinite(loadRaw) ? loadRaw : null;
  const loadSub = ups.load_watts != null
    ? (ups.nominal_power_w != null ? `~${ups.load_watts} W of ${ups.nominal_power_w} W` : `~${ups.load_watts} W`)
    : (loadPct != null ? "Current UPS load" : "Not reported");

  const thresholdParts = [];
  if (ups.low_battery_charge != null) thresholdParts.push(`${ups.low_battery_charge}%`);
  if (ups.low_battery_runtime != null) thresholdParts.push(`${ups.low_battery_runtime}s`);
  const thresholdText = thresholdParts.length ? `Shutdown at ${thresholdParts.join(" / ")}` : "Estimated backup time";

  const checks = ups.checks || [];
  const checksPassedRaw = ups.checks_passed != null ? Number(ups.checks_passed) : checks.filter(c => c.passed).length;
  const checksTotalRaw = ups.checks_total != null ? Number(ups.checks_total) : checks.length;
  const checksPassed = Number.isFinite(checksPassedRaw) ? checksPassedRaw : 0;
  const checksTotal = Number.isFinite(checksTotalRaw) ? checksTotalRaw : 0;
  const checksFailed = Math.max(0, checksTotal - checksPassed);
  const allChecksPassed = checksTotal > 0 && checksFailed === 0;

  const summaryBits = [ups.state_label || "UPS"];
  if (chargePct != null) summaryBits.push(`${chargePct}% battery`);
  if (ups.runtime_text && ups.runtime_text !== "—") summaryBits.push(`${ups.runtime_text} runtime`);
  if (loadPct != null) summaryBits.push(`${loadPct}% load`);
  const summaryLine = summaryBits.join(" · ");

  const showErrorNote = !healthy && (ups.state_label === "Unreachable" || ups.state_label === "Target Needed");

  const specs = [];
  if (ups.input_voltage != null) specs.push({ label: "Input Voltage", value: `${ups.input_voltage} V` });
  if (ups.battery_voltage != null) specs.push({ label: "Battery Voltage", value: `${ups.battery_voltage} V` });
  if (thresholdParts.length) specs.push({ label: "Low-Battery Cutoff", value: thresholdParts.join(" or ") });
  if (ups.test_result) specs.push({ label: "Last Self-Test", value: ups.test_result });
  if (ups.model) specs.push({ label: "UPS Model", value: ups.model });
  if (ups.status_raw) specs.push({ label: "NUT Status", value: ups.status_raw });

  const checksHtml = checks.map(c => `
    <div class="ups-check-item ${c.passed ? "passed" : "failed"}">
      ${statusGlyph(c.passed ? "ok" : "bad")}
      <div class="ups-check-body">
        <div class="ups-check-label">${escapeHtml(c.label)}</div>
        <div class="ups-check-detail">${escapeHtml(c.detail)}</div>
      </div>
    </div>
  `).join("");

  const specsHtml = specs.length ? `
    <div class="ups-specs">
      ${specs.map(s => `
        <div class="ups-spec-item">
          <span class="ups-spec-label">${escapeHtml(s.label)}</span>
          <span class="ups-spec-value">${escapeHtml(s.value)}</span>
        </div>
      `).join("")}
    </div>
  ` : "";

  const headerPills = healthy
    ? tallyPills(checksPassed, 0, checksTotal)
    : `${tallyPills(checksPassed, checksFailed, checksTotal)}${!healthy && checksFailed === 0 ? `<span class="tally-pill bad">${ICONS.badSm}<span>${escapeHtml(ups.state_label || "Alert")}</span></span>` : ""}`;

  container.innerHTML = `
    <details class="group-panel ${healthy ? "healthy" : "unhealthy"}" data-panel="ups" ${shouldOpen ? "open" : ""}>
      <summary class="group-summary">
        <div class="group-title-wrap">
          ${statusGlyph(healthy ? "ok" : "bad")}
          <div class="group-heading-text">
            <div class="group-name">Power &amp; UPS Protection</div>
            <div class="group-sub">${escapeHtml(summaryLine)}</div>
          </div>
        </div>
        <div class="group-right">
          ${headerPills}
          ${ICONS.chevron}
        </div>
      </summary>
      <div class="group-body">
        ${showErrorNote ? `<div class="ups-error-banner">${escapeHtml(ups.status_text)}</div>` : ""}

        <div class="ups-metrics">
          <div class="ups-metric">
            <div class="card-label">Battery Charge</div>
            <div class="ups-metric-val">${chargePct != null ? `${chargePct}%` : "—"}</div>
            <div class="progress-bar-bg" role="progressbar" aria-label="UPS battery charge" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${chargePct != null ? chargePct : 0}">
              <div class="progress-bar ${chargeBarClass}" style="width: ${chargePct != null ? chargePct : 0}%;"></div>
            </div>
            <div class="card-sub">${healthy ? "Ready for failover" : escapeHtml(ups.state_label || "Check battery")}</div>
          </div>

          <div class="ups-metric">
            <div class="card-label">Est. Runtime</div>
            <div class="ups-metric-val">${escapeHtml(ups.runtime_text || "—")}</div>
            <div class="card-sub">${escapeHtml(thresholdText)}</div>
          </div>

          <div class="ups-metric">
            <div class="card-label">Power Load</div>
            <div class="ups-metric-val">${loadPct != null ? `${loadPct}%` : "—"}</div>
            <div class="card-sub">${escapeHtml(loadSub)}</div>
          </div>

          <div class="ups-metric">
            <div class="card-label">Failover Setup</div>
            <div class="ups-metric-val">${checksPassed} / ${checksTotal}</div>
            <div class="card-sub">${allChecksPassed ? "NUC ↔ Synology verified" : "Check items below"}</div>
          </div>
        </div>

        <div class="ups-checks-heading">Setup Verification</div>
        <div class="ups-checks-grid">${checksHtml}</div>
        ${specsHtml}
      </div>
    </details>
  `;
}

function renderPipelines(backups) {
  const localContainer = document.getElementById("local-pipelines-container");
  const offsiteContainer = document.getElementById("offsite-pipelines-container");

  const localItems = (backups.local_pipelines || []).map(item => ({
    key: `local:${item.name || item.display_name}`,
    title: item.display_name || item.name,
    healthy: Boolean(item.healthy),
    status_text: `${item.status_text} • ${item.version_count} versions stored`,
    badge: `Retained: ${item.version_count}`,
    log: `Latest archive: ${item.latest_file} (${formatBytes(item.latest_size_bytes)})`,
  }));

  const offsiteItems = (backups.offsite || []).map(item => ({
    key: `offsite:${item.name}`,
    title: item.name,
    healthy: Boolean(item.healthy),
    status_text: item.status_text,
    badge: "Sync log",
    log: item.log_tail,
  }));

  renderCollapsiblePipelineGroup(localContainer, "local_backups", "Local App & Database Archives", localItems, {
    emptyText: "No local backup pipelines detected.",
    okSub: n => `All ${n} archives fresh & non-empty`,
    badSub: (ok, bad) => `${bad} archive${bad === 1 ? "" : "s"} stale or empty`,
  });

  renderCollapsiblePipelineGroup(offsiteContainer, "offsite_sync", "Offsite Sync Copies (NAS & Google)", offsiteItems, {
    emptyText: "No offsite sync jobs detected.",
    okSub: n => `All ${n} offsite mirrors synced`,
    badSub: (ok, bad, items) => {
      const failedNames = items.filter(i => !i.healthy).map(i => i.title).join(", ");
      return `Failed: ${failedNames}`;
    },
  });
}

function renderCollapsiblePipelineGroup(container, panelKey, heading, items, copy) {
  if (!container) return;
  const openItemKeys = captureOpenItemKeys(container);
  const total = items.length;
  const okCount = items.filter(i => i.healthy).length;
  const failCount = total - okCount;
  const healthy = failCount === 0;
  const shouldOpen = resolvePanelOpen(container, panelKey, healthy);

  const subText = total === 0
    ? copy.emptyText
    : (healthy ? copy.okSub(total) : copy.badSub(okCount, failCount, items));

  const bodyHtml = total === 0
    ? `<div class="pipeline-sub">${escapeHtml(copy.emptyText)}</div>`
    : `<div class="grid-two-col">${items.map(p => {
        const itemOpen = openItemKeys.has(p.key) || !p.healthy;
        return `
          <div class="pipeline-row ${p.healthy ? "healthy" : "unhealthy"}">
            <details data-item-key="${escapeHtml(p.key)}" ${itemOpen ? "open" : ""}>
              <summary class="pipeline-header">
                <div class="pipeline-title-wrap">
                  ${statusGlyph(p.healthy ? "ok" : "bad")}
                  <div>
                    <div class="pipeline-name">${escapeHtml(p.title)}</div>
                    <div class="pipeline-sub">${escapeHtml(p.status_text)}</div>
                  </div>
                </div>
                <span class="pipeline-badge">${escapeHtml(p.badge)} ${ICONS.chevron}</span>
              </summary>
              <div class="pipeline-drawer">
                <div class="log-box">${escapeHtml(p.log || "No log details available.")}</div>
              </div>
            </details>
          </div>
        `;
      }).join("")}</div>`;

  container.innerHTML = `
    <details class="group-panel ${healthy ? "healthy" : "unhealthy"}" data-panel="${panelKey}" ${shouldOpen ? "open" : ""}>
      <summary class="group-summary">
        <div class="group-title-wrap">
          ${statusGlyph(total === 0 ? "neutral" : (healthy ? "ok" : "bad"))}
          <div class="group-heading-text">
            <div class="group-name">${escapeHtml(heading)}</div>
            <div class="group-sub">${escapeHtml(subText)}</div>
          </div>
        </div>
        <div class="group-right">
          ${total === 0 ? tallyPills(0, 0, 0, "None") : tallyPills(okCount, failCount, total)}
          ${ICONS.chevron}
        </div>
      </summary>
      <div class="group-body">${bodyHtml}</div>
    </details>
  `;
}

function renderCoreApps(apps) {
  const container = document.getElementById("apps-container");
  if (!container) return;

  const total = apps.length;
  const okCount = apps.filter(a => a.healthy).length;
  const failCount = total - okCount;
  const healthy = failCount === 0;
  const shouldOpen = resolvePanelOpen(container, "core_apps", healthy);

  const failedNames = apps.filter(a => !a.healthy).map(a => a.name).join(", ");
  const subText = total === 0
    ? "No core applications detected."
    : (healthy ? `All ${total} core apps responding` : `Needs attention: ${failedNames}`);

  const bodyHtml = total === 0
    ? `<div class="pipeline-sub">No core applications detected.</div>`
    : `<div class="apps-grid">${apps.map(app => `
        <div class="app-card ${app.healthy ? "healthy" : "unhealthy"}">
          <div class="app-body">
            <div class="app-name">${escapeHtml(app.name)}</div>
            <div class="app-sub">${escapeHtml(app.status_text)}</div>
            ${app.container_name ? `<div class="app-sub app-checked">Checked ${escapeHtml(app.container_name)}${app.probe_target ? ` at ${escapeHtml(app.probe_target)}` : ""}</div>` : ""}
            ${(app.notes || []).map(note => `<div class="app-note">${escapeHtml(note)}</div>`).join("")}
          </div>
          ${statusGlyph(app.healthy ? "ok" : "bad")}
        </div>
      `).join("")}</div>`;

  container.innerHTML = `
    <details class="group-panel ${healthy ? "healthy" : "unhealthy"}" data-panel="core_apps" ${shouldOpen ? "open" : ""}>
      <summary class="group-summary">
        <div class="group-title-wrap">
          ${statusGlyph(total === 0 ? "neutral" : (healthy ? "ok" : "bad"))}
          <div class="group-heading-text">
            <div class="group-name">Core Applications &amp; Live Probes</div>
            <div class="group-sub">${escapeHtml(subText)}</div>
          </div>
        </div>
        <div class="group-right">
          ${total === 0 ? tallyPills(0, 0, 0, "None") : tallyPills(okCount, failCount, total)}
          ${ICONS.chevron}
        </div>
      </summary>
      <div class="group-body">${bodyHtml}</div>
    </details>
  `;
}

function renderWatchtowers(wts) {
  const container = document.getElementById("watchtowers-container");
  if (!container) return;

  const openItemKeys = captureOpenItemKeys(container);
  const total = wts.length;
  const okCount = wts.filter(w => w.healthy).length;
  const failCount = total - okCount;
  const healthy = failCount === 0;
  const shouldOpen = resolvePanelOpen(container, "watchtowers", healthy);

  const failedNames = wts.filter(w => !w.healthy).map(w => w.name).join(", ");
  const subText = total === 0
    ? "No Watchtower instances found."
    : (healthy ? `All ${total} Watchtower instances scanning` : `Needs attention: ${failedNames}`);

  const bodyHtml = total === 0
    ? `<div class="pipeline-sub">No Watchtower instances found.</div>`
    : `<div class="watchtower-grid">${wts.map(wt => {
        const key = `wt:${wt.id || wt.name}`;
        const itemOpen = openItemKeys.has(key) || !wt.healthy;
        return `
          <div class="pipeline-row ${wt.healthy ? "healthy" : "unhealthy"}">
            <details data-item-key="${escapeHtml(key)}" ${itemOpen ? "open" : ""}>
              <summary class="pipeline-header">
                <div class="pipeline-title-wrap">
                  ${statusGlyph(wt.healthy ? "ok" : "bad")}
                  <div>
                    <div class="pipeline-name">${escapeHtml(wt.name)}</div>
                    <div class="pipeline-sub">Scope: ${escapeHtml(wt.scope)} • ${escapeHtml(wt.status_text)}</div>
                    <div class="pipeline-sub">Watching: ${escapeHtml((wt.watching || []).join(", ") || "none")}</div>
                  </div>
                </div>
                <span class="pipeline-badge">Logs ${ICONS.chevron}</span>
              </summary>
              <div class="pipeline-drawer">
                <div class="log-box">${escapeHtml(wt.log_tail || "No recent Watchtower logs.")}</div>
              </div>
            </details>
          </div>
        `;
      }).join("")}</div>`;

  container.innerHTML = `
    <details class="group-panel ${healthy ? "healthy" : "unhealthy"}" data-panel="watchtowers" ${shouldOpen ? "open" : ""}>
      <summary class="group-summary">
        <div class="group-title-wrap">
          ${statusGlyph(total === 0 ? "neutral" : (healthy ? "ok" : "bad"))}
          <div class="group-heading-text">
            <div class="group-name">Watchtower Auto-Update Fleet</div>
            <div class="group-sub">${escapeHtml(subText)}</div>
          </div>
        </div>
        <div class="group-right">
          ${total === 0 ? tallyPills(0, 0, 0, "None") : tallyPills(okCount, failCount, total)}
          ${ICONS.chevron}
        </div>
      </summary>
      <div class="group-body">${bodyHtml}</div>
    </details>
  `;
}

function renderContainers(containers) {
  const container = document.getElementById("containers-container");
  if (!container) return;

  const total = containers.length;
  const okCount = containers.filter(c => c.healthy).length;
  const failCount = total - okCount;
  const healthy = failCount === 0;
  const shouldOpen = resolvePanelOpen(container, "containers", healthy);

  const subText = total === 0
    ? "No containers reported."
    : (healthy ? `All ${total} Docker containers running` : `${failCount} container${failCount === 1 ? "" : "s"} unhealthy`);

  const rowsHtml = containers.map(c => `
    <tr>
      <td><strong>${escapeHtml(c.name)}</strong></td>
      <td><code>${escapeHtml(c.image || "—")}</code></td>
      <td><span class="table-status-cell">${statusGlyph(c.healthy ? "ok" : "bad")}<span>${escapeHtml(c.status || c.state || "")}</span></span></td>
      <td>${c.ports && c.ports.length ? escapeHtml(c.ports.join(", ")) : "—"}</td>
    </tr>
  `).join("");

  container.innerHTML = `
    <details class="group-panel ${healthy ? "healthy" : "unhealthy"}" data-panel="containers" ${shouldOpen ? "open" : ""}>
      <summary class="group-summary">
        <div class="group-title-wrap">
          ${statusGlyph(total === 0 ? "neutral" : (healthy ? "ok" : "bad"))}
          <div class="group-heading-text">
            <div class="group-name">Full Docker Container Inventory</div>
            <div class="group-sub">${escapeHtml(subText)}</div>
          </div>
        </div>
        <div class="group-right">
          ${total === 0 ? tallyPills(0, 0, 0, "0") : tallyPills(okCount, failCount, total)}
          ${ICONS.chevron}
        </div>
      </summary>
      <div class="group-body">
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Container Name</th>
                <th>Image</th>
                <th>Status</th>
                <th>Public Ports</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      </div>
    </details>
  `;
}

function escapeHtml(str) {
  if (str == null || str === "") return "";
  return str.toString()
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function formatBytes(bytes) {
  if (!bytes || bytes === 0) return "0 Bytes";
  const k = 1024;
  const sizes = ["Bytes", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + " " + sizes[i];
}

async function openDiagnosticReport() {
  const modal = document.getElementById("report-modal");
  const textarea = document.getElementById("report-textarea");
  const feedback = document.getElementById("copy-feedback");
  if (feedback) feedback.textContent = "";
  textarea.value = "Generating diagnostic report...";
  if (modal && typeof modal.showModal === "function") {
    modal.showModal();
  } else if (modal) {
    modal.setAttribute("open", "");
  }

  try {
    const res = await fetch(`/api/report?scenario=${encodeURIComponent(currentScenario)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    textarea.value = data.markdown || "No report generated.";
  } catch (err) {
    textarea.value = `Failed to load diagnostic report: ${err.message}`;
  }
}

function closeModal(modalId) {
  const modal = document.getElementById(modalId);
  if (modal && typeof modal.close === "function") {
    modal.close();
  } else if (modal) {
    modal.removeAttribute("open");
  }
}

async function copyDiagnosticReport() {
  const textarea = document.getElementById("report-textarea");
  const feedback = document.getElementById("copy-feedback");
  try {
    await navigator.clipboard.writeText(textarea.value);
    if (feedback) feedback.textContent = "Copied to clipboard — ready to paste.";
  } catch {
    textarea.select();
    document.execCommand("copy");
    if (feedback) feedback.textContent = "Copied to clipboard.";
  }
}

function downloadDiagnosticReport() {
  const textarea = document.getElementById("report-textarea");
  const blob = new Blob([textarea.value], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `nuc-pulse-diagnostic-${new Date().toISOString().slice(0, 10)}.md`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function formatReleaseDate(iso) {
  const d = new Date(`${iso}T00:00:00Z`);
  if (isNaN(d)) return iso || "";
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

async function loadRelease() {
  try {
    const res = await fetch("/api/release");
    if (!res.ok) return;
    const data = await res.json();
    if (!data.version) return;

    document.getElementById("release-version").textContent = `v${data.version}`;
    document.getElementById("release-title").textContent = `What's new in v${data.version}`;
    document.getElementById("release-date").textContent = data.date ? `Released ${formatReleaseDate(data.date)}` : "";
    document.getElementById("release-changes").innerHTML = (data.changes || [])
      .map(change => `<li>${escapeHtml(change)}</li>`)
      .join("");
    document.getElementById("release-line").hidden = false;
  } catch (e) {
    console.error(e);
  }
}

function openReleaseNotes() {
  const modal = document.getElementById("release-modal");
  if (modal && typeof modal.showModal === "function") {
    modal.showModal();
  } else if (modal) {
    modal.setAttribute("open", "");
  }
}

function wireEventListeners() {
  document.getElementById("refresh-btn")?.addEventListener("click", async () => {
    try {
      await fetch("/api/refresh", {
        method: "POST",
        headers: { "X-Requested-With": "fetch" },
      });
      fetchStatus();
    } catch (e) {
      console.error(e);
    }
  });

  document.getElementById("btn-nominal")?.addEventListener("click", () => setScenario("nominal"));
  document.getElementById("btn-degraded")?.addEventListener("click", () => setScenario("degraded"));

  document.getElementById("export-btn")?.addEventListener("click", openDiagnosticReport);
  document.getElementById("attention-export-btn")?.addEventListener("click", openDiagnosticReport);
  document.getElementById("close-report-btn")?.addEventListener("click", () => closeModal("report-modal"));
  document.getElementById("copy-report-btn")?.addEventListener("click", copyDiagnosticReport);
  document.getElementById("download-report-btn")?.addEventListener("click", downloadDiagnosticReport);

  document.getElementById("whats-new-btn")?.addEventListener("click", openReleaseNotes);
  document.getElementById("close-release-btn")?.addEventListener("click", () => closeModal("release-modal"));

  // Light-dismiss dialogs when clicking on the backdrop
  ["report-modal", "release-modal"].forEach(id => {
    const dialog = document.getElementById(id);
    dialog?.addEventListener("click", event => {
      if (event.target === dialog) closeModal(id);
    });
  });
}

// Initial load and periodic timer
wireEventListeners();
loadRelease();
fetchStatus();
setInterval(fetchStatus, 30000);
