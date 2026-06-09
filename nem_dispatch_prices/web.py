from __future__ import annotations

import argparse
import json
import re
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse

from .autoload import auto_load_for_question
from .maintenance import sync_recent_operational_data
from .metadata import import_closure_workbook, import_power_plants_workbook
from .qa import _find_duid, answer_question
from .schema import connect, init_db


STATE_SHAPES_JSON = (Path(__file__).with_name("state_shapes.json")).read_text(encoding="utf-8")


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>NEM MMS Assistant</title>
  <style>
    :root { color-scheme: light; font-family: Arial, sans-serif; }
    body { margin: 0; background: #eef8ff; color: #17202a; }
    header { background: #0ea5e9; color: white; }
    .header-inner { max-width: 1800px; margin: 0 auto; padding: 18px 20px; }
    header p { margin: 6px 0 0; color: #e0f2fe; }
    main { width: min(1800px, calc(100vw - 32px)); margin: 0 auto; padding: 16px 0 24px; }
    section { background: white; border: 1px solid #bae6fd; border-radius: 6px; padding: 16px; margin-bottom: 16px; }
    .layout > div, .main-column, .sidebar, section, .chart-card { min-width: 0; }
    h1 { margin: 0; }
    h2 { margin-top: 0; }
    label { display: block; font-size: 13px; font-weight: 700; margin-bottom: 6px; }
    input, textarea { box-sizing: border-box; width: 100%; border: 1px solid #7dd3fc; border-radius: 4px; padding: 9px; font: inherit; }
    textarea { min-height: 74px; resize: vertical; }
    button { border: 0; border-radius: 4px; background: #0284c7; color: white; padding: 9px 12px; font-weight: 700; cursor: pointer; }
    button.secondary { background: #64748b; }
    button:disabled { opacity: 0.55; cursor: wait; }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .layout { display: grid; grid-template-columns: 260px minmax(520px, 1fr) minmax(640px, 1.25fr); gap: 16px; align-items: start; }
    .sidebar { display: grid; grid-template-rows: minmax(360px, auto) minmax(360px, auto); gap: 16px; }
    .sidebar section { margin-bottom: 0; }
    .main-column { display: grid; grid-template-rows: auto minmax(580px, auto); gap: 16px; }
    .main-column section { margin-bottom: 0; }
    .actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
    .examples { display: flex; gap: 8px; flex-wrap: wrap; }
    .example { background: #e0f2fe; color: #075985; }
    .status { min-height: 22px; color: #44505e; margin-top: 10px; }
    .muted { color: #617080; font-size: 13px; }
    .table-wrap { overflow: auto; max-width: 100%; border: 1px solid #bae6fd; border-radius: 4px; }
    table { border-collapse: collapse; width: 100%; min-width: 720px; }
    th, td { border-bottom: 1px solid #e6e9ee; padding: 8px; text-align: left; white-space: nowrap; }
    th { background: #e0f2fe; position: sticky; top: 0; }
    td.duid-cell { color: #0369a1; font-weight: 700; cursor: pointer; text-decoration: underline; text-underline-offset: 2px; }
    .chart-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 12px; }
    #dashboardView .chart-grid { grid-template-columns: 1fr; }
    .chart-card { border: 1px solid #bae6fd; border-radius: 4px; padding: 10px; background: #f8fcff; }
    .chart-card h3 { margin: 0 0 8px; font-size: 14px; }
    .chart-note { color: #617080; font-size: 12px; margin-top: 6px; }
    .insight { border-left: 4px solid #0284c7; background: #eef9ff; padding: 10px 12px; margin: 8px 0; color: #334155; }
    .warning { border-left-color: #f59e0b; background: #fffbeb; }
    .ok { border-left-color: #10b981; background: #ecfdf5; }
    .mini-table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
    .mini-table th, .mini-table td { border-bottom: 1px solid #d8edf8; padding: 5px 6px; text-align: right; }
    .mini-table th:first-child, .mini-table td:first-child { text-align: left; }
    .dashboard-summary { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-bottom: 10px; }
    .metric { background: #f0f9ff; border: 1px solid #bae6fd; border-radius: 4px; padding: 10px; }
    .metric strong { display: block; font-size: 20px; color: #075985; }
    .legend { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 8px; font-size: 12px; color: #617080; }
    .legend span::before { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 4px; vertical-align: -1px; background: var(--c); }
    .dashboard-map { min-height: 640px; }
    .fuel-filter { display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0 10px; }
    .fuel-filter button { background: #e0f2fe; color: #075985; border: 1px solid #bae6fd; padding: 6px 8px; }
    .fuel-filter button.active { background: #0284c7; color: white; border-color: #0284c7; }
    .period-actions { display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0; }
    .period-actions button { background: #e0f2fe; color: #075985; border: 1px solid #bae6fd; padding: 6px 8px; }
    .generator-point { cursor: pointer; }
    .generator-point:hover { stroke: #0f172a; stroke-width: 2.2; fill-opacity: 0.92; }
    svg { width: 100%; height: auto; display: block; }
    pre { white-space: pre-wrap; background: #101820; color: #d9f7ef; padding: 12px; border-radius: 4px; }
    @media (max-width: 1180px) { .grid, .layout, .chart-grid { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <header>
    <div class="header-inner">
      <h1>NEM MMS Assistant</h1>
      <p>Natural-language access to MMS price, bid, dispatch, demand, and generator foundation data.</p>
    </div>
  </header>
  <main>
    <div class="layout">
      <div class="sidebar">
        <section>
          <h2>Data Setup</h2>
          <label for="db">SQLite database</label>
          <input id="db" value="data/nem_prices.sqlite">
          <label for="cache" style="margin-top:12px;">AEMO cache</label>
          <input id="cache" value="data/cache">
          <label for="limit" style="margin-top:12px;">Row limit</label>
          <input id="limit" type="number" min="1" value="200">
          <label style="margin-top:12px;"><input id="autoLoad" type="checkbox" checked> Auto-load operational MMS data</label>
          <div class="actions">
            <button class="secondary" id="init">Initialise DB</button>
            <button class="secondary" id="syncRecent">Sync Latest MMS</button>
          </div>
        </section>
        <section>
          <h2>Generator Foundation</h2>
          <label for="closure">Closure workbook</label>
          <input id="closure" value="C:\\Users\\DELL\\Desktop\\NEM\\Generating Unit Expected Closure Year - Apr 2026.xlsx">
          <label for="plants" style="margin-top:12px;">Power plant workbook</label>
          <input id="plants" value="C:\\Users\\DELL\\Desktop\\NEM\\Australian_Power_Plants_Data_Updated.xlsx">
          <div class="actions">
            <button class="secondary" id="importClosure">Import Closure</button>
            <button class="secondary" id="importPlants">Import Plant Metadata</button>
          </div>
        </section>
      </div>
      <div class="main-column">
        <section>
          <h2>Ask MMS</h2>
          <label for="question">Question</label>
          <textarea id="question">all generators information in NSW1</textarea>
          <div class="actions">
            <button id="ask">Ask</button>
          </div>
          <div class="status" id="status"></div>
          <div class="examples">
            <button class="example" data-q="all generators information in NSW1">NSW generator list</button>
            <button class="example" data-q="all generators information in QLD1">QLD generator list</button>
            <button class="example" data-q="all generators information in VIC1">VIC generator list</button>
            <button class="example" data-q="all generators information in SA1">SA generator list</button>
            <button class="example" data-q="all generators information in TAS1">TAS generator list</button>
            <button class="example" data-q="all generators information">All NEM generators</button>
            <button class="example" data-q="generator snapshot for HPRG1 last 7 days">Generator snapshot</button>
            <button class="example" data-q="daily bids for HPRG1 last 7 days">Daily bid monitor</button>
            <button class="example" data-q="unit quantity for HPRG1 last 7 days">Dispatch quantity</button>
            <button class="example" data-q="total demand in NSW1 last 7 days">Regional demand</button>
            <button class="example" data-q="average price in SA1 from 2024/01/01 to 2024/01/31">Average SA price</button>
            <button class="example" data-q="what tables are available?">Data catalog</button>
          </div>
        </section>
        <section>
          <h2>Answer</h2>
          <div id="answer"></div>
        </section>
      </div>
      <div>
        <section>
          <h2>Dashboard</h2>
          <div id="dashboardView" class="muted">Ask a question to visualise generator locations, capacity, prices, quantities, and regional market context.</div>
        </section>
      </div>
    </div>
  </main>
  <script>
    const $ = (id) => document.getElementById(id);
    const status = $("status");
    const answer = $("answer");
    const dashboardView = $("dashboardView");
    const REAL_STATE_OUTLINES = __STATE_SHAPES_JSON__;
    const AUSTRALIA_CONTEXT_OUTLINES = [
      [
        [129.0,-31.7],[127.7,-32.2],[126.0,-32.9],[124.2,-33.5],[122.0,-33.9],[120.0,-34.6],[118.2,-35.1],[116.1,-35.0],
        [114.9,-34.4],[115.2,-33.2],[114.8,-32.1],[115.1,-30.7],[114.2,-29.0],[113.5,-26.4],[113.8,-24.0],[114.9,-22.1],
        [116.1,-21.0],[118.0,-20.7],[119.6,-19.6],[121.1,-18.6],[122.0,-17.2],[123.4,-16.2],[124.3,-15.1],[126.0,-14.1],
        [127.8,-14.0],[129.0,-14.8],[129.0,-31.7]
      ],
      [
        [129.0,-26.0],[138.0,-26.0],[138.0,-17.0],[137.4,-16.4],[136.7,-15.5],[136.2,-14.4],[135.2,-13.6],[134.0,-12.9],
        [132.9,-12.2],[131.8,-11.7],[130.7,-12.1],[129.8,-13.0],[129.0,-14.8],[129.0,-26.0]
      ],
    ];
    let lastAnswerPayload = null;
    let lastDashboardPayload = null;
    let activeFuelFilter = "All";
    function setBusy(busy, text) {
      for (const button of document.querySelectorAll("button")) button.disabled = busy;
      status.textContent = text || "";
    }
    function renderTable(payload, target = answer) {
      if (!payload.rows || payload.rows.length === 0) {
        if (payload.diagnostics && payload.diagnostics.duid) {
          target.innerHTML = renderCoverageDiagnostics(payload.diagnostics);
          return;
        }
        target.innerHTML = "<p>No rows matched that question.</p>";
        return;
      }
      const head = payload.columns.map(c => `<th>${escapeHtml(c)}</th>`).join("");
      const duidIndex = payload.columns.indexOf("duid");
      const rows = payload.rows.map(row => `<tr>${row.map((v, i) => {
        const value = escapeHtml(v ?? "");
        return i === duidIndex && value ? `<td class="duid-cell" data-duid="${value}">${value}</td>` : `<td>${value}</td>`;
      }).join("")}</tr>`).join("");
      target.innerHTML = `<div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
      for (const cell of document.querySelectorAll(".duid-cell")) {
        cell.onclick = () => selectDuid(cell.dataset.duid);
      }
    }
    function filterPayloadByFuel(payload, fuelFilter) {
      if (!payload || fuelFilter === "All") return payload;
      const fuelIndex = payload.columns.indexOf("fuel_type");
      const techIndex = payload.columns.indexOf("technology");
      if (fuelIndex === -1 && techIndex === -1) return payload;
      return {
        ...payload,
        rows: payload.rows.filter(row => {
          const value = row[fuelIndex] || row[techIndex] || "Unknown";
          return fuelGroup(value) === fuelFilter;
        }),
      };
    }
    function answerSupportsFuelFilter(payload) {
      return Boolean(payload && (payload.columns.includes("fuel_type") || payload.columns.includes("technology")));
    }
    function renderCoverageDiagnostics(diag) {
      const rows = [
        ["Requested DUID", diag.requested_duid || diag.duid || ""],
        ["Foundation rows", diag.foundation_rows || 0],
        ["BIDPEROFFER_D rows", diag.bid_per_offer_rows || 0],
        ["BIDDAYOFFER_D rows", diag.bid_day_offer_rows || 0],
        ["DISPATCHLOAD rows", diag.dispatch_load_rows || 0],
        ["SCADA rows", diag.dispatch_unit_scada_rows || 0],
        ["Latest regional price", diag.latest_region_price_interval || "none"],
        ["Suggested operational DUID", diag.suggested_operational_duid || "none"],
      ];
      const related = diag.related_duids && diag.related_duids.length ? diag.related_duids.join(", ") : "none";
      return `<p class="muted">This DUID exists in foundation data but no matching recent operational rows were found in the local MMS tables.</p>
        <div class="table-wrap"><table><tbody>
        ${rows.map(row => `<tr><th>${escapeHtml(row[0])}</th><td>${escapeHtml(row[1])}</td></tr>`).join("")}
        <tr><th>Related DUIDs</th><td>${escapeHtml(related)}</td></tr>
        </tbody></table></div>`;
    }
    function renderDashboard(payload) {
      if (!payload.rows || payload.rows.length === 0) {
        const diag = payload.diagnostics || {};
        dashboardView.innerHTML = diag.duid
          ? renderGeneratorDashboard(payload, diag.duid)
          : "<p>No data to visualise yet.</p>";
        return;
      }
      const rows = payload.rows.map(row => Object.fromEntries(payload.columns.map((col, idx) => [col, row[idx]])));
      const cols = new Set(payload.columns);
      const hasGeo = cols.has("longitude") && cols.has("latitude") && rows.some(row => Number.isFinite(Number(row.longitude)) && Number.isFinite(Number(row.latitude)));
      const hasTime = ["interval_datetime", "settlementdate", "day"].some(col => cols.has(col));
      const hasMarket = rows.some(row => ["regional_rrp", "rrp", "avg_region_rrp", "weighted_bid_price", "avg_weighted_bid_price", "bid_available_mw", "avg_bid_availability_mw", "dispatch_target_mw", "avg_dispatch_target_mw", "regional_totaldemand_mw", "avg_region_totaldemand_mw", "totaldemand"].some(col => Number.isFinite(Number(row[col]))));
      if (["daily_bid_monitor", "generator_bid_detail", "generator_snapshot"].includes(payload.intent)) {
        const duidIndex = payload.columns.indexOf("duid");
        const duid = duidIndex >= 0 ? payload.rows[0][duidIndex] : "";
        lastDashboardPayload = null;
        activeFuelFilter = "All";
        dashboardView.innerHTML = renderGeneratorDashboard(payload, duid);
      } else if (hasGeo) {
        lastDashboardPayload = payload;
        dashboardView.innerHTML = renderGeneratorMap(rows, activeFuelFilter);
      } else if (hasTime && hasMarket) {
        lastDashboardPayload = null;
        activeFuelFilter = "All";
        dashboardView.innerHTML = renderResultTimeSeries(rows);
      } else {
        lastDashboardPayload = null;
        activeFuelFilter = "All";
        dashboardView.innerHTML = renderSimpleSummary(rows, payload.columns);
      }
    }
    function renderSimpleSummary(rows, columns) {
      return `<div class="dashboard-summary">
        <div class="metric"><span>Rows</span><strong>${rows.length}</strong></div>
        <div class="metric"><span>Columns</span><strong>${columns.length}</strong></div>
        <div class="metric"><span>Result type</span><strong>Table</strong></div>
      </div><p class="muted">This result is best read as a table. Ask for generator lists, daily bids, price, quantity, or demand to see charts.</p>`;
    }
    function renderGeneratorMap(rows, fuelFilter = "All") {
      const allPoints = rows.filter(row => Number.isFinite(Number(row.longitude)) && Number.isFinite(Number(row.latitude)));
      const fuelGroups = [...new Set(allPoints.map(row => fuelGroup(row.fuel_type || row.technology || "Unknown")))].sort();
      const points = fuelFilter === "All" ? allPoints : allPoints.filter(row => fuelGroup(row.fuel_type || row.technology || "Unknown") === fuelFilter);
      const width = 1100, height = 780, pad = 54;
      const regions = [...new Set(allPoints.map(row => row.regionid).filter(Boolean))];
      const region = regions.length > 1 ? "NEM" : ((allPoints.find(row => row.regionid) || points.find(row => row.regionid) || {}).regionid || "");
      const mapSpec = stateMapSpec(region, allPoints.length ? allPoints : points);
      const centerLat = (mapSpec.minLat + mapSpec.maxLat) / 2;
      const lonScale = Math.cos(centerLat * Math.PI / 180);
      const projectLon = lon => lon * lonScale;
      const minX = projectLon(mapSpec.minLon);
      const maxX = projectLon(mapSpec.maxLon);
      const minY = mapSpec.minLat;
      const maxY = mapSpec.maxLat;
      const mapW = Math.max(maxX - minX, 0.0001);
      const mapH = Math.max(maxY - minY, 0.0001);
      const scale = Math.min((width - pad * 2) / mapW, (height - pad * 2) / mapH);
      const offsetX = (width - mapW * scale) / 2;
      const offsetY = (height - mapH * scale) / 2;
      const caps = points.map(row => Number(row.capacity_mw)).filter(Number.isFinite);
      const maxCap = Math.max(...caps, 1);
      const x = lon => offsetX + (projectLon(lon) - minX) * scale;
      const y = lat => offsetY + (maxY - lat) * scale;
      const projectPath = coords => coords.map(([lon, lat], idx) => `${idx === 0 ? "M" : "L"}${x(lon).toFixed(1)} ${y(lat).toFixed(1)}`).join(" ") + " Z";
      const totalCapacity = points.reduce((sum, row) => sum + (Number(row.capacity_mw) || 0), 0);
      const fuelCount = new Set(points.map(row => fuelGroup(row.fuel_type || row.technology || "Unknown"))).size;
      const topLabels = [...points].sort((a, b) => (Number(b.capacity_mw) || 0) - (Number(a.capacity_mw) || 0)).slice(0, 10);
      const coordCounts = {};
      for (const row of points) {
        const key = `${Number(row.longitude).toFixed(4)},${Number(row.latitude).toFixed(4)}`;
        coordCounts[key] = (coordCounts[key] || 0) + 1;
      }
      const coordSeen = {};
      const circles = points.map(row => {
        const cap = Number(row.capacity_mw) || 0;
        const radius = Math.max(4, Math.min(24, 4 + Math.sqrt(cap / maxCap) * 20));
        const color = fuelColor(row.fuel_type || row.technology || "");
        const name = row.site_name || row.duid || row.plant_name || "";
        const key = `${Number(row.longitude).toFixed(4)},${Number(row.latitude).toFixed(4)}`;
        const index = coordSeen[key] || 0;
        coordSeen[key] = index + 1;
        const count = coordCounts[key] || 1;
        const angle = (index / Math.max(count, 1)) * Math.PI * 2;
        const spread = count > 1 ? Math.min(26, 5 + count * 1.8) : 0;
        const cx = x(Number(row.longitude)) + Math.cos(angle) * spread;
        const cy = y(Number(row.latitude)) + Math.sin(angle) * spread;
        return `<circle class="generator-point" data-duid="${escapeHtml(row.duid || "")}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${radius.toFixed(1)}" fill="${color}" fill-opacity="0.72" stroke="#075985" stroke-width="0.8">
          <title>${escapeHtml(row.duid || "")} ${escapeHtml(name)} ${fmt(cap)} MW ${escapeHtml(row.fuel_type || row.technology || "")}. Click for recent trading view.</title>
        </circle>`;
      }).join("");
      const labels = topLabels.map(row => `<text x="${(x(Number(row.longitude)) + 7).toFixed(1)}" y="${(y(Number(row.latitude)) - 7).toFixed(1)}" font-size="11" fill="#0f172a">${escapeHtml(row.duid || row.site_name || "")}</text>`).join("");
      const fuels = [...new Set(points.map(row => fuelGroup(row.fuel_type || row.technology || "Unknown")))].slice(0, 8);
      const contextShape = (mapSpec.context || []).map(outline =>
        `<path d="${projectPath(outline)}" fill="#eefaff" stroke="#93c5fd" stroke-width="1.1" stroke-dasharray="5 4"></path>`
      ).join("");
      const stateShape = mapSpec.shapes.map(shape => {
        const labelX = x(shape.labelLon);
        const labelY = y(shape.labelLat);
        return `<path d="${projectPath(shape.outline)}" fill="#dff3ff" stroke="#38bdf8" stroke-width="${shape.stroke || 1.8}"></path>
          ${(shape.extra || []).map(extra => `<path d="${projectPath(extra)}" fill="#dff3ff" stroke="#38bdf8" stroke-width="1.2"></path>`).join("")}
          <text x="${labelX.toFixed(1)}" y="${labelY.toFixed(1)}" font-size="11" font-weight="700" fill="#075985">${escapeHtml(shape.label)}</text>`;
      }).join("");
      return `<div class="dashboard-summary">
        <div class="metric"><span>Generators</span><strong>${points.length}</strong></div>
        <div class="metric"><span>Visible capacity</span><strong>${fmt(totalCapacity)} MW</strong></div>
        <div class="metric"><span>Fuel groups</span><strong>${fuelCount}</strong></div>
      </div>
      <div class="fuel-filter">
        ${["All", ...fuelGroups].map(fuel => `<button type="button" class="${fuel === fuelFilter ? "active" : ""}" data-fuel="${escapeHtml(fuel)}">${escapeHtml(fuel)}</button>`).join("")}
      </div>
      <div class="chart-card dashboard-map">
        <h3>Generator Location And Capacity</h3>
        <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Generator locations by latitude longitude and capacity">
          <rect x="1" y="1" width="${width - 2}" height="${height - 2}" fill="#f8fcff" stroke="#bae6fd"></rect>
          ${contextShape}
          ${stateShape}
          ${circles}${labels}
        </svg>
        <div class="legend">${fuels.map(fuel => `<span style="--c:${fuelColor(fuel)}">${escapeHtml(fuel)}</span>`).join("")}</div>
        <div class="chart-note">Generator bubbles use fixed longitude/latitude projection. The all-NEM view includes light WA/NT context; operating data shown is for NEM regions.</div>
      </div>`;
    }
    function stateMapSpec(region, points) {
      const stateShape = (code, label, labelLon, labelLat) => ({ label, labelLon, labelLat, outline: REAL_STATE_OUTLINES[code][0], extra: REAL_STATE_OUTLINES[code].slice(1) });
      const specs = {
        NSW1: { label: "NSW", minLon: 140.5, maxLon: 154.2, minLat: -38.1, maxLat: -27.6, shapes: [stateShape("NSW1", "NSW", 142.1, -29.2)] },
        QLD1: { label: "QLD", minLon: 137.5, maxLon: 154.4, minLat: -29.6, maxLat: -9.2, shapes: [stateShape("QLD1", "QLD", 139.1, -12.2)] },
        VIC1: { label: "VIC", minLon: 140.7, maxLon: 150.1, minLat: -39.35, maxLat: -33.85, shapes: [stateShape("VIC1", "VIC", 141.35, -34.45)] },
        SA1: { label: "SA", minLon: 128.4, maxLon: 141.4, minLat: -38.4, maxLat: -25.8, shapes: [stateShape("SA1", "SA", 130.0, -27.2)] },
        TAS1: { label: "TAS", minLon: 143.5, maxLon: 148.7, minLat: -43.9, maxLat: -40.1, shapes: [stateShape("TAS1", "TAS", 144.25, -40.95)] },
        NEM: { label: "NEM", minLon: 112.0, maxLon: 154.8, minLat: -44.2, maxLat: -9.0, context: AUSTRALIA_CONTEXT_OUTLINES, shapes: [
          stateShape("SA1", "SA", 130.0, -27.2),
          stateShape("QLD1", "QLD", 139.1, -12.2),
          stateShape("NSW1", "NSW", 142.1, -29.2),
          stateShape("VIC1", "VIC", 141.35, -34.45),
          stateShape("TAS1", "TAS", 144.25, -40.95),
        ] },
      };
      if (specs[region]) return specs[region];
      const lons = points.map(row => Number(row.longitude));
      const lats = points.map(row => Number(row.latitude));
      const minLon = Math.min(...lons), maxLon = Math.max(...lons);
      const minLat = Math.min(...lats), maxLat = Math.max(...lats);
      return { label: region || "NEM", minLon: minLon - 0.4, maxLon: maxLon + 0.4, minLat: minLat - 0.4, maxLat: maxLat + 0.4, shapes: [{ label: region || "NEM", labelLon: minLon, labelLat: maxLat, outline: [[minLon,minLat],[maxLon,minLat],[maxLon,maxLat],[minLon,maxLat]], extra: [] }] };
    }
    function renderResultTimeSeries(rows) {
      const timeCol = ["interval_datetime", "settlementdate", "day"].find(col => rows.some(row => row[col] !== undefined));
      const ordered = rows.slice().sort((a, b) => String(a[timeCol]).localeCompare(String(b[timeCol])));
      const priceFields = ["regional_rrp", "rrp", "avg_region_rrp", "weighted_bid_price", "avg_weighted_bid_price"].filter(field => ordered.some(row => Number.isFinite(Number(row[field]))));
      const quantityFields = ["bid_available_mw", "avg_bid_availability_mw", "dispatch_target_mw", "avg_dispatch_target_mw", "actual_scada_mw", "avg_actual_output_mw", "regional_totaldemand_mw", "avg_region_totaldemand_mw", "totaldemand"].filter(field => ordered.some(row => Number.isFinite(Number(row[field]))));
      const firstPrice = firstFinite(ordered, priceFields);
      const lastPrice = lastFinite(ordered, priceFields);
      const firstQty = firstFinite(ordered, quantityFields);
      const lastQty = lastFinite(ordered, quantityFields);
      return `<div class="dashboard-summary">
        <div class="metric"><span>Intervals</span><strong>${ordered.length}</strong></div>
        <div class="metric"><span>Latest price</span><strong>${lastPrice === null ? "" : "$" + fmt(lastPrice)}</strong></div>
        <div class="metric"><span>Latest quantity</span><strong>${lastQty === null ? "" : fmt(lastQty) + " MW"}</strong></div>
      </div>
      <div class="chart-grid">
        <div class="chart-card"><h3>Price Curve</h3>${renderMultiLineChart(ordered, timeCol, priceFields, "$")}<div class="chart-note">${trendNote(firstPrice, lastPrice, "$")}</div></div>
        <div class="chart-card"><h3>Quantity Curve</h3>${renderMultiLineChart(ordered, timeCol, quantityFields, " MW")}<div class="chart-note">${trendNote(firstQty, lastQty, " MW")}</div></div>
      </div>`;
    }
    function renderMultiLineChart(rows, timeCol, fields, unit) {
      if (!fields.length || rows.length < 2) return "<p class='muted'>Not enough observations for this curve.</p>";
      const width = 860, height = 340, left = 72, right = 26, top = 22, bottom = 76;
      const values = rows.flatMap(row => fields.map(field => Number(row[field]))).filter(Number.isFinite);
      const minY = Math.min(...values), maxY = Math.max(...values);
      const pad = Math.max((maxY - minY) * 0.12, 1);
      const yMin = minY - pad, yMax = maxY + pad;
      const x = idx => left + (idx / Math.max(rows.length - 1, 1)) * (width - left - right);
      const y = value => top + ((yMax - value) / Math.max(yMax - yMin, 1)) * (height - top - bottom);
      const tickCount = Math.min(6, rows.length);
      const tickIndexes = [...new Set(Array.from({ length: tickCount }, (_, idx) => Math.round(idx * (rows.length - 1) / Math.max(tickCount - 1, 1))))];
      const ticks = tickIndexes.map(idx => {
        const label = compactDateLabel(rows[idx]?.[timeCol]);
        const tx = x(idx);
        return `<line x1="${tx.toFixed(1)}" y1="${height-bottom}" x2="${tx.toFixed(1)}" y2="${height-bottom+6}" stroke="#8d99a6"></line>
          <text x="${tx.toFixed(1)}" y="${height-bottom+22}" font-size="12" text-anchor="middle" fill="#475569">${escapeHtml(label)}</text>`;
      }).join("");
      const lines = fields.map((field, fieldIdx) => {
        const coords = rows.map((row, idx) => ({ value: Number(row[field]), idx })).filter(p => Number.isFinite(p.value)).map(p => `${x(p.idx).toFixed(1)},${y(p.value).toFixed(1)}`);
        return coords.length > 1 ? `<polyline points="${coords.join(" ")}" fill="none" stroke="${seriesColor(fieldIdx)}" stroke-width="2"></polyline>` : "";
      }).join("");
      const legend = fields.map((field, idx) => `<text x="${left + (idx % 3) * 230}" y="${height - 12 - Math.floor(idx / 3) * 16}" font-size="12" fill="${seriesColor(idx)}">${escapeHtml(shortMetricLabel(field))}</text>`).join("");
      return `<svg viewBox="0 0 ${width} ${height}" role="img">
        <line x1="${left}" y1="${height-bottom}" x2="${width-right}" y2="${height-bottom}" stroke="#8d99a6"></line>
        <line x1="${left}" y1="${top}" x2="${left}" y2="${height-bottom}" stroke="#8d99a6"></line>
        <text x="6" y="${top+4}" font-size="12">${unit === "$" ? "$" : ""}${fmt(yMax)}${unit !== "$" ? unit : ""}</text>
        <text x="6" y="${height-bottom}" font-size="12">${unit === "$" ? "$" : ""}${fmt(yMin)}${unit !== "$" ? unit : ""}</text>
        ${ticks}${lines}${legend}
      </svg>`;
    }
    function compactDateLabel(value) {
      const text = String(value || "");
      if (/^[0-9]{4}[-/][0-9]{2}[-/][0-9]{2}/.test(text)) return text.slice(5, 10).replace("-", "/");
      return text.slice(0, 10);
    }
    function shortMetricLabel(field) {
      const labels = {
        avg_region_rrp: "Regional RRP",
        avg_weighted_bid_price: "Bid price",
        avg_in_market_bid_price: "In-market bid price",
        avg_bid_spread_to_rrp: "Bid spread",
        avg_bid_availability_mw: "Bid MW",
        avg_in_market_bid_mw: "In-market bid MW",
        avg_dispatch_target_mw: "Dispatch MW",
        avg_actual_output_mw: "SCADA MW",
      };
      return labels[field] || field;
    }
    function fuelColor(value) {
      const text = String(value || "").toLowerCase();
      if (text.includes("battery") || text.includes("storage")) return "#0ea5e9";
      if (text.includes("solar")) return "#f59e0b";
      if (text.includes("wind")) return "#22c55e";
      if (text.includes("coal")) return "#64748b";
      if (text.includes("gas")) return "#ef4444";
      if (text.includes("hydro")) return "#2563eb";
      return "#8b5cf6";
    }
    function fuelGroup(value) {
      const text = String(value || "").toLowerCase();
      if (text.includes("battery") || text.includes("storage")) return "Battery";
      if (text.includes("wind")) return "Wind";
      if (text.includes("solar")) return "Solar";
      if (text.includes("coal")) return "Coal";
      if (text.includes("gas")) return "Gas";
      if (text.includes("hydro") || text.includes("water")) return "Hydro";
      if (text.includes("bio")) return "Bioenergy";
      return value || "Unknown";
    }
    function seriesColor(index) {
      return ["#0284c7", "#c44747", "#16a34a", "#f59e0b", "#7c3aed", "#0f766e"][index % 6];
    }
    function firstFinite(rows, fields) {
      for (const row of rows) for (const field of fields) {
        const value = Number(row[field]);
        if (Number.isFinite(value)) return value;
      }
      return null;
    }
    function lastFinite(rows, fields) {
      for (const row of rows.slice().reverse()) for (const field of fields) {
        const value = Number(row[field]);
        if (Number.isFinite(value)) return value;
      }
      return null;
    }
    function average(rows, field) {
      const values = rows.map(row => Number(row[field])).filter(Number.isFinite);
      return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
    }
    function trendNote(first, last, unit) {
      if (first === null || last === null) return "No comparable values in this result.";
      const diff = last - first;
      const prefix = unit === "$" ? "$" : "";
      const suffix = unit === "$" ? "" : unit;
      return `Latest moved ${prefix}${fmt(diff)}${suffix} from the first visible observation.`;
    }
    function renderGeneratorCharts(payload) {
      const rows = payload.rows.map(row => Object.fromEntries(payload.columns.map((col, idx) => [col, row[idx]])));
      const latestTime = rows[0]?.interval_datetime;
      const latestRows = rows.filter(row => row.interval_datetime === latestTime);
      const impact = latestRows.map(row => {
        const spread = Number(row.bid_spread_to_rrp);
        const pct = Number(row.bid_available_pct_demand);
        return `${escapeHtml(row.direction || "")}: spread $${fmt(spread)}, ${fmt(pct)}% of regional demand`;
      }).join(" | ");
      return `<div class="chart-grid">
        <div class="chart-card"><h3>Latest Bid Stack</h3>${renderBidStack(latestRows)}<div class="chart-note">Band width is MW offered in each price band. Dashed line is regional RRP.</div></div>
        <div class="chart-card"><h3>Bid Price vs Regional RRP</h3>${renderMarketLine(rows)}<div class="chart-note">Weighted bid price is compared against regional RRP over the returned intervals.</div><div class="chart-note">${impact}</div></div>
      </div>`;
    }
    function renderGeneratorDashboard(payload, duid) {
      if (payload.intent === "daily_bid_monitor") return renderDailyGeneratorDashboard(payload, duid);
      if (!payload.rows || payload.rows.length === 0) {
        const diag = payload.diagnostics || {};
        const latestBid = diag.latest_bid_interval || "none";
        const latestDispatch = diag.latest_dispatch_interval || "none";
        const latestScada = diag.latest_scada_interval || "none";
        const related = diag.related_duids && diag.related_duids.length
          ? `<p class="muted">Related DUIDs found in foundation data: ${diag.related_duids.map(escapeHtml).join(", ")}.</p>`
          : "";
        const suggested = diag.suggested_operational_duid
          ? `<p class="muted">Best operational DUID candidate in local MMS data: <strong>${escapeHtml(diag.suggested_operational_duid)}</strong>. Click it in a generator list, or ask “daily bids for ${escapeHtml(diag.suggested_operational_duid)} last 7 days”.</p>`
          : "";
        const reason = diag.foundation_rows
          ? "This DUID is present in generator foundation data, but recent operational MMS rows were not found for the requested window."
          : "This DUID is not present in the imported generator foundation tables yet.";
        return `<div class="dashboard-summary">
          <div class="metric"><span>Generator</span><strong>${escapeHtml(duid)}</strong></div>
          <div class="metric"><span>Recent bid rows</span><strong>0</strong></div>
          <div class="metric"><span>Cached bid rows</span><strong>${fmt(diag.bid_per_offer_rows || 0)}</strong></div>
        </div>
        <div class="chart-card">
          <h3>No Recent Trading View In Local Cache</h3>
          <p class="muted">${reason}</p>
          <p class="muted">Latest cached bid: ${escapeHtml(latestBid)}. Latest dispatch target: ${escapeHtml(latestDispatch)}. Latest SCADA: ${escapeHtml(latestScada)}.</p>
          ${related}
          ${suggested}
          <p class="muted">For a fully accurate daily trading view, load BIDDAYOFFER_D, BIDPEROFFER_D, DISPATCHLOAD, DISPATCH_UNIT_SCADA, DISPATCHPRICE, and DISPATCHREGIONSUM for the target days, then click the DUID again.</p>
        </div>`;
      }
      const rows = payload.rows.map(row => Object.fromEntries(payload.columns.map((col, idx) => [col, row[idx]])));
      const latest = rows[0] || {};
      const region = latest.regionid || "";
      const site = latest.site_name || duid;
      const latestRrp = firstFinite(rows, ["regional_rrp"]);
      const latestDispatch = firstFinite(rows, ["dispatch_target_mw", "actual_scada_mw"]);
      const latestBid = firstFinite(rows, ["bid_available_mw"]);
      const latestSpread = firstFinite(rows, ["bid_spread_to_rrp"]);
      return `<div class="dashboard-summary">
        <div class="metric"><span>Generator</span><strong>${escapeHtml(duid)}</strong></div>
        <div class="metric"><span>Latest RRP</span><strong>${latestRrp === null ? "" : "$" + fmt(latestRrp)}</strong></div>
        <div class="metric"><span>Dispatch / bid</span><strong>${fmt(latestDispatch)} / ${fmt(latestBid)} MW</strong></div>
      </div>
      <div class="chart-card" style="margin-bottom:10px;">
        <h3>${escapeHtml(site)} ${region ? "(" + escapeHtml(region) + ")" : ""}</h3>
        <div class="chart-note">Latest spread to regional RRP: ${latestSpread === null ? "n/a" : "$" + fmt(latestSpread)}. Data shown from the latest rows currently imported in the local MMS database.</div>
      </div>
      ${renderGeneratorCharts(payload)}`;
    }
    function renderDailyGeneratorDashboard(payload, duid) {
      if (!payload.rows || payload.rows.length === 0) {
        return renderGeneratorDashboard({ ...payload, intent: "generator_bid_detail" }, duid);
      }
      const rows = payload.rows.map(row => Object.fromEntries(payload.columns.map((col, idx) => [col, row[idx]])));
      const ordered = rows.slice().sort((a, b) => String(a.day).localeCompare(String(b.day)));
      const site = rows[0]?.site_name || duid;
      const region = rows[0]?.regionid || "";
      const fuelType = rows.find(row => row.fuel_type)?.fuel_type || "";
      const days = new Set(rows.map(row => row.day)).size;
      const latestRrp = lastFinite(ordered, ["avg_region_rrp"]);
      const avgBid = average(rows, "avg_bid_availability_mw");
      const avgInMarket = average(rows, "avg_in_market_bid_mw");
      const avgInMarketPrice = average(rows, "avg_in_market_bid_price");
      const avgInMarketPct = average(rows, "in_market_bid_pct");
      const avgSpread = average(rows, "avg_bid_spread_to_rrp");
      const avgVariableCost = average(rows, "assumed_variable_cost");
      const revenue = rows.reduce((sum, row) => sum + (Number(row.estimated_energy_revenue) || 0), 0);
      const grossMargin = rows.reduce((sum, row) => sum + (Number(row.estimated_gross_margin) || 0), 0);
      const proxyGrossMargin = rows.reduce((sum, row) => sum + (Number(row.bid_proxy_gross_margin) || 0), 0);
      const bidExposure = rows.reduce((sum, row) => sum + (Number(row.bid_exposure_value) || 0), 0);
      const inMarketExposure = rows.reduce((sum, row) => sum + (Number(row.in_market_exposure_value) || 0), 0);
      const negativePriceIntervals = rows.reduce((sum, row) => sum + (Number(row.negative_price_intervals) || 0), 0);
      const highPriceIntervals = rows.reduce((sum, row) => sum + (Number(row.high_price_intervals) || 0), 0);
      const totalIntervals = rows.reduce((sum, row) => sum + (Number(row.intervals) || 0), 0);
      const dispatchCoverage = rows.reduce((sum, row) => sum + (Number(row.dispatch_intervals) || 0), 0);
      const scadaCoverage = rows.reduce((sum, row) => sum + (Number(row.scada_intervals) || 0), 0);
      const priceCoverage = rows.reduce((sum, row) => sum + (Number(row.price_intervals) || 0), 0);
      const actualCoverage = dispatchCoverage + scadaCoverage;
      const dispatchCoveragePct = totalIntervals ? (100 * actualCoverage / totalIntervals) : 0;
      const priceCoveragePct = totalIntervals ? (100 * priceCoverage / totalIntervals) : 0;
      const actualAvailable = actualCoverage > 0;
      const reliability = actualAvailable && priceCoveragePct > 90 ? "High"
        : priceCoveragePct > 80 ? "Bid-only"
        : "Incomplete";
      const decision = avgSpread === null ? "Import price bands/RRP for a bid-versus-market signal."
        : avgSpread <= 0 ? "Bid stack is generally priced at or below regional RRP; likely in-market when capacity is available."
        : "Weighted bid is generally above regional RRP; dispatch depends on lower bands, constraints, or scarcity pricing.";
      return `<div class="dashboard-summary">
        <div class="metric"><span>Generator</span><strong>${escapeHtml(duid)}</strong></div>
        <div class="metric"><span>Latest avg RRP</span><strong>${latestRrp === null ? "" : "$" + fmt(latestRrp)}</strong></div>
        <div class="metric"><span>Actual P/L status</span><strong>${actualAvailable ? "$" + fmt(grossMargin) : "Not available"}</strong></div>
      </div>
      <div class="chart-card" style="margin-bottom:10px;">
        <h3>${escapeHtml(site)} ${region ? "(" + escapeHtml(region) + ")" : ""}</h3>
        <div class="period-actions">
          <button data-duid-period="7" data-duid="${escapeHtml(duid)}">7 days</button>
          <button data-duid-period="30" data-duid="${escapeHtml(duid)}">30 days</button>
        </div>
        <div class="insight ${actualAvailable ? "ok" : "warning"}">${tradingViewExplanation(actualAvailable, priceCoveragePct, dispatchCoveragePct, reliability)}</div>
        <div class="chart-note">Trading window: ${days} days${fuelType ? ` for ${escapeHtml(fuelType)}` : ""}. Price coverage ${priceCoverage}/${totalIntervals} intervals (${fmt(priceCoveragePct)}%). Dispatch/SCADA coverage ${actualCoverage}/${totalIntervals} intervals (${fmt(dispatchCoveragePct)}%).</div>
      </div>
      <div class="chart-card" style="margin-bottom:10px;">
        <h3>Trading Decision Signals</h3>
        <div class="dashboard-summary">
          <div class="metric"><span>Avg bid MW</span><strong>${fmt(avgBid)} MW</strong></div>
          <div class="metric"><span>In-market %</span><strong>${fmt(avgInMarketPct)}%</strong></div>
          <div class="metric"><span>In-market bid price</span><strong>${avgInMarketPrice === null ? "n/a" : "$" + fmt(avgInMarketPrice)}</strong></div>
        </div>
        <div class="chart-note">${bidStrategyNarrative(avgInMarketPct, avgSpread, avgInMarketPrice, avgVariableCost)} In-market MW means bid volume offered at or below regional RRP, not necessarily dispatched MW.</div>
        <div class="chart-note">Price stress: ${negativePriceIntervals} negative intervals, ${highPriceIntervals} intervals at or above $300/MWh. Indicative SRMC: $${fmt(avgVariableCost)}/MWh.</div>
      </div>
      <div class="chart-grid">
        <div class="chart-card"><h3>Market-Clearing Price View</h3>${renderMultiLineChart(ordered, "day", ["avg_region_rrp", "avg_in_market_bid_price"], "$")}<div class="chart-note">This chart compares RRP with the average price of bid volume that was actually in-market. High price cap bands are excluded from this line and shown in the bid stack table.</div></div>
        <div class="chart-card"><h3>${actualAvailable ? "Daily Dispatch And Bid MW" : "Daily Bid Position MW"}</h3>${renderMultiLineChart(ordered, "day", actualAvailable ? ["avg_bid_availability_mw", "avg_in_market_bid_mw", "avg_dispatch_target_mw", "avg_actual_output_mw"] : ["avg_bid_availability_mw", "avg_in_market_bid_mw"], " MW")}<div class="chart-note">${actualAvailable ? "Dispatch/SCADA lines show observed operation. Bid lines show offered volume." : "Only bid and RRP data are present. There is no dispatch/SCADA line, so this chart is not actual generation."}</div></div>
      </div>
      <div class="chart-card">
        <h3>Daily Bid Stack And Volume</h3>
        ${renderDailyBidStack(ordered)}
        <div class="chart-note">This is the offered energy bid stack by day: price bands are averaged and volume is summed as MWh over the visible intervals. It is the clearest view of how the unit positioned capacity into the market.</div>
      </div>
      <div class="chart-card">
        <h3>Trading And Profitability Interpretation</h3>
        ${renderProfitabilityPanel(ordered, actualAvailable, revenue, grossMargin, proxyGrossMargin, inMarketExposure, bidExposure, avgVariableCost)}
        <div class="dashboard-summary" style="margin-top:10px;">
          <div class="metric"><span>Actual revenue</span><strong>$${fmt(revenue)}</strong></div>
          <div class="metric"><span>Actual gross margin</span><strong>${actualAvailable ? "$" + fmt(grossMargin) : "Needs dispatch"}</strong></div>
          <div class="metric"><span>Bid-position value</span><strong>$${fmt(proxyGrossMargin)}</strong></div>
        </div>
        <div class="chart-note">Actual revenue requires dispatch target or SCADA MW. Bid-position value uses in-market offered MWh and RRP, so it describes bidding behaviour and market exposure, not settled profit.</div>
        <div class="chart-note">${profitabilityNote(grossMargin, proxyGrossMargin, actualCoverage)}</div>
        ${renderDailyTradingSummary(ordered, actualAvailable)}
      </div>`;
    }
    function tradingViewExplanation(actualAvailable, priceCoveragePct, dispatchCoveragePct, reliability) {
      if (actualAvailable) {
        return `Data confidence: ${reliability}. This view combines price, bids, and dispatch/SCADA, so the profitability estimate can be treated as a directional operating margin for the visible period.`;
      }
      if (priceCoveragePct > 80) {
        return `Data confidence: bid-only. The platform has bid price bands, bid volume, and RRP, but no dispatch/SCADA for this unit in the local database. Profitability is therefore shown as a bid-position signal, not actual P/L. Run Sync Latest MMS to complete dispatch and SCADA coverage.`;
      }
      return `Data confidence: incomplete. Price and/or dispatch coverage is sparse, so use this as a data-quality warning rather than a trading conclusion.`;
    }
    function bidStrategyNarrative(inMarketPct, avgSpread, avgInMarketPrice, variableCost) {
      if (inMarketPct === null) return "Bid strategy cannot be classified because price-band coverage is incomplete.";
      const priceText = avgInMarketPrice === null ? "" : ` Average in-market bid price is $${fmt(avgInMarketPrice)}/MWh.`;
      if (inMarketPct < 10) {
        return `Scarcity/price-setting posture: only ${fmt(inMarketPct)}% of offered volume is priced at or below RRP, so most capacity is held in higher price bands.${priceText}`;
      }
      if (inMarketPct < 50) {
        return `Partly in-market posture: ${fmt(inMarketPct)}% of offered volume is priced at or below RRP. This often indicates a peaking or risk-managed strategy rather than baseload-style price taking.${priceText}`;
      }
      if (avgInMarketPrice !== null && variableCost !== null && avgInMarketPrice < variableCost) {
        return `Aggressive in-market posture: ${fmt(inMarketPct)}% of offered volume is priced at or below RRP, with in-market bids below indicative SRMC.${priceText}`;
      }
      return `Broadly in-market posture: ${fmt(inMarketPct)}% of offered volume is priced at or below RRP.${priceText}`;
    }
    function profitabilityNote(actualMargin, proxyMargin, actualCoverage) {
      const value = actualCoverage > 0 ? actualMargin : proxyMargin;
      const basis = actualCoverage > 0 ? "dispatch/SCADA-based" : "bid proxy";
      if (value > 0 && actualCoverage > 0) return `Positive dispatch/SCADA-based gross margin over the visible period. This suggests the station was economically positioned against spot prices, subject to constraints and contracts.`;
      if (value < 0 && actualCoverage > 0) return `Negative dispatch/SCADA-based gross margin over the visible period. Review negative-price exposure, rebids, constraints, and contract-backed operation.`;
      if (value < 0) return `Negative bid-position value over the visible period. This says the offered in-market volume was often priced against low RRP after assumed variable cost; it does not prove the station lost money because dispatch/SCADA is missing.`;
      if (actualCoverage === 0 && value > 0) return `Positive bid-position value over the visible period. This means the unit offered meaningful volume below RRP after indicative variable cost; it is a bidding signal, not actual profit.`;
      return `Flat ${basis} signal. Import dispatch/SCADA for a stronger actual profit/loss estimate.`;
    }
    function renderProfitabilityPanel(rows, actualAvailable, revenue, grossMargin, proxyGrossMargin, inMarketExposure, bidExposure, avgVariableCost) {
      if (actualAvailable) {
        return `${renderRevenueBars(rows, "estimated_gross_margin", "Estimated Daily Gross Margin")}
          <div class="insight ok">Actual dispatch or SCADA data is available, so the chart estimates daily operating gross margin: generated MWh x regional RRP minus indicative variable cost. This is still directional because it excludes contracts, FCAS, constraints, and private fuel costs.</div>`;
      }
      return `<div class="insight warning">
          <strong>Actual profit/loss cannot be calculated yet.</strong>
          This local database has bid and regional price data, but no dispatch target or SCADA for this unit in the selected period.
          The platform can therefore explain the station's bid posture, but it should not claim the unit made or lost money.
        </div>
        <div class="dashboard-summary">
          <div class="metric"><span>Bid exposure at RRP</span><strong>$${fmt(bidExposure)}</strong></div>
          <div class="metric"><span>In-market exposure</span><strong>$${fmt(inMarketExposure)}</strong></div>
          <div class="metric"><span>Indicative SRMC</span><strong>$${fmt(avgVariableCost)}/MWh</strong></div>
        </div>
        <div class="chart-note">Bid-position value: $${fmt(proxyGrossMargin)}. This is calculated from bid volume that was priced at or below RRP, less indicative variable cost. Treat it as a trading signal only.</div>`;
    }
    function renderDailyTradingSummary(rows, actualAvailable) {
      if (!rows.length) return "";
      const byDay = new Map();
      for (const row of rows) {
        const day = row.day || "";
        if (!byDay.has(day)) byDay.set(day, {
          day,
          rrp: null,
          bidMwh: 0,
          inMarketMwh: 0,
          revenue: 0,
          margin: 0,
          dispatchIntervals: 0,
          scadaIntervals: 0,
          priceIntervals: 0,
        });
        const item = byDay.get(day);
        item.rrp = Number.isFinite(Number(row.avg_region_rrp)) ? Number(row.avg_region_rrp) : item.rrp;
        item.bidMwh += Number(row.bid_volume_mwh) || 0;
        item.inMarketMwh += Number(row.in_market_bid_mwh) || 0;
        item.revenue += Number(row.estimated_energy_revenue) || 0;
        item.margin += actualAvailable ? (Number(row.estimated_gross_margin) || 0) : (Number(row.bid_proxy_gross_margin) || 0);
        item.dispatchIntervals += Number(row.dispatch_intervals) || 0;
        item.scadaIntervals += Number(row.scada_intervals) || 0;
        item.priceIntervals += Number(row.price_intervals) || 0;
      }
      const days = Array.from(byDay.values()).sort((a, b) => String(b.day).localeCompare(String(a.day))).slice(0, 10);
      return `<h3 style="margin-top:14px;">Daily Trading Summary</h3>
        <table class="mini-table">
          <thead><tr><th>Day</th><th>RRP</th><th>Bid volume</th><th>In-market bid</th><th>${actualAvailable ? "Revenue" : "Actual revenue"}</th><th>${actualAvailable ? "Gross margin" : "Bid signal"}</th><th>Data status</th></tr></thead>
          <tbody>${days.map(row => {
            const hasActual = row.dispatchIntervals + row.scadaIntervals > 0;
            const status = hasActual ? "Actual data" : "Bid only";
            return `<tr>
              <td>${escapeHtml(row.day)}</td>
              <td>${row.rrp === null ? "" : "$" + fmt(row.rrp)}</td>
              <td>${fmt(row.bidMwh)} MWh</td>
              <td>${fmt(row.inMarketMwh)} MWh</td>
              <td>${hasActual ? "$" + fmt(row.revenue) : "n/a"}</td>
              <td>$${fmt(row.margin)}</td>
              <td>${status}</td>
            </tr>`;
          }).join("")}</tbody>
        </table>`;
    }
    function renderDailyBidStack(rows) {
      if (!rows.length) return "<p class='muted'>No daily price band data available.</p>";
      const latestDay = rows[rows.length - 1]?.day;
      const latestRows = rows.filter(row => row.day === latestDay);
      const rowsHtml = [];
      for (const row of latestRows) {
        for (let i = 1; i <= 10; i++) {
          const price = Number(row[`avg_priceband${i}`]);
          const mwh = Number(row[`band${i}_mwh`]);
          if (Number.isFinite(price) && Number.isFinite(mwh) && mwh > 0) {
            rowsHtml.push({ direction: row.direction || "", band: i, price, mwh });
          }
        }
      }
      if (!rowsHtml.length) return "<p class='muted'>No non-zero bid band volume on the latest visible day.</p>";
      rowsHtml.sort((a, b) => a.direction.localeCompare(b.direction) || a.price - b.price || a.band - b.band);
      const maxMwh = Math.max(...rowsHtml.map(row => row.mwh), 1);
      return `<div class="chart-note">Latest visible bid day: ${escapeHtml(latestDay || "")}</div>
        <table class="mini-table">
          <thead><tr><th>Direction</th><th>Band</th><th>Avg price</th><th>Volume</th><th>Share</th></tr></thead>
          <tbody>
            ${rowsHtml.map(row => `<tr>
              <td>${escapeHtml(row.direction)}</td>
              <td>B${row.band}</td>
              <td>$${fmt(row.price)}</td>
              <td>${fmt(row.mwh)} MWh</td>
              <td><div style="height:8px;background:#bae6fd;border-radius:99px;"><span style="display:block;height:8px;width:${Math.max(2, 100 * row.mwh / maxMwh).toFixed(1)}%;background:#0284c7;border-radius:99px;"></span></div></td>
            </tr>`).join("")}
          </tbody>
        </table>`;
    }
    function renderRevenueBars(rows, field, label) {
      const values = rows.map(row => Number(row[field]) || 0);
      if (!rows.length || values.every(value => value === 0)) {
        return `<p class='muted'>No ${escapeHtml(label.toLowerCase())} yet because the required MMS fields are missing.</p>`;
      }
      const width = 720, height = 220, left = 72, right = 16, top = 18, bottom = 42;
      const minY = Math.min(0, ...values), maxY = Math.max(...values, 1);
      const x = idx => left + (idx / Math.max(rows.length, 1)) * (width - left - right);
      const barW = Math.max(8, (width - left - right) / Math.max(rows.length, 1) * 0.65);
      const y = value => top + ((maxY - value) / Math.max(maxY - minY, 1)) * (height - top - bottom);
      const zeroY = y(0);
      const bars = rows.map((row, idx) => {
        const value = values[idx];
        const yValue = y(Math.max(value, 0));
        const h = Math.abs(zeroY - y(value));
        const xValue = x(idx);
        return `<rect x="${xValue.toFixed(1)}" y="${yValue.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" fill="#0284c7" opacity="0.78"></rect>
          <text x="${xValue.toFixed(1)}" y="${height - 18}" font-size="10" transform="rotate(35 ${xValue.toFixed(1)} ${height - 18})">${escapeHtml(String(row.day).slice(5))}</text>`;
      }).join("");
      return `<svg viewBox="0 0 ${width} ${height}" role="img">
        <line x1="${left}" y1="${zeroY}" x2="${width-right}" y2="${zeroY}" stroke="#8d99a6"></line>
        <line x1="${left}" y1="${top}" x2="${left}" y2="${height-bottom}" stroke="#8d99a6"></line>
        <text x="4" y="${top+4}" font-size="11">$${fmt(maxY)}</text>
        <text x="${left}" y="14" font-size="12">${escapeHtml(label)}</text>
        ${bars}
      </svg>`;
    }
    function renderBidStack(rows) {
      const width = 520, height = 220, left = 64, right = 18, top = 18, rowH = 15;
      const bands = [];
      for (const row of rows) {
        for (let i = 1; i <= 10; i++) {
          const mw = Number(row[`bandavail${i}_mw`] || 0);
          const price = Number(row[`priceband${i}`]);
          if (mw > 0) bands.push({ direction: row.direction || "", band: i, mw, price, rrp: Number(row.regional_rrp) });
        }
      }
      if (bands.length === 0) return "<p class='muted'>No price band quantities available.</p>";
      const maxMw = Math.max(...bands.map(b => b.mw), 1);
      const maxPrice = Math.max(...bands.map(b => Math.abs(b.price || 0)), 1);
      const rrp = bands.find(b => Number.isFinite(b.rrp))?.rrp;
      const bars = bands.map((b, idx) => {
        const y = top + idx * (rowH + 5);
        const barW = (b.mw / maxMw) * (width - left - right - 112);
        const color = b.direction === "LOAD" ? "#38bdf8" : "#0284c7";
        return `<text x="4" y="${y + 11}" font-size="11">${escapeHtml(b.direction)} B${b.band}</text>
          <rect x="${left}" y="${y}" width="${barW.toFixed(1)}" height="${rowH}" fill="${color}" opacity="0.82"></rect>
          <text x="${left + barW + 6}" y="${y + 11}" font-size="11">${fmt(b.mw)} MW @ $${fmt(b.price)}</text>`;
      }).join("");
      const rrpX = Number.isFinite(rrp) ? left + Math.min(Math.abs(rrp) / maxPrice, 1) * (width - left - right - 112) : null;
      const rrpLine = rrpX ? `<line x1="${rrpX}" y1="8" x2="${rrpX}" y2="${height - 12}" stroke="#c44747" stroke-dasharray="4 3"></line><text x="${rrpX + 4}" y="14" font-size="11" fill="#a83232">RRP $${fmt(rrp)}</text>` : "";
      return `<svg viewBox="0 0 ${width} ${height}" role="img">${rrpLine}${bars}</svg>`;
    }
    function renderMarketLine(rows) {
      const width = 520, height = 220, left = 44, right = 16, top = 16, bottom = 30;
      const points = rows.slice().reverse().filter(row => row.regional_rrp !== null || row.weighted_bid_price !== null);
      if (points.length < 2) return "<p class='muted'>Not enough price observations for a time-series chart.</p>";
      const values = points.flatMap(row => [Number(row.regional_rrp), Number(row.weighted_bid_price)]).filter(Number.isFinite);
      const minY = Math.min(...values), maxY = Math.max(...values);
      const pad = Math.max((maxY - minY) * 0.12, 1);
      const yMin = minY - pad, yMax = maxY + pad;
      const x = (idx) => left + (idx / Math.max(points.length - 1, 1)) * (width - left - right);
      const y = (value) => top + ((yMax - value) / Math.max(yMax - yMin, 1)) * (height - top - bottom);
      const lineFor = (field, direction, color) => {
        const coords = points.map((row, idx) => ({ row, idx })).filter(p => (!direction || p.row.direction === direction) && Number.isFinite(Number(p.row[field]))).map(p => `${x(p.idx).toFixed(1)},${y(Number(p.row[field])).toFixed(1)}`);
        return coords.length > 1 ? `<polyline points="${coords.join(" ")}" fill="none" stroke="${color}" stroke-width="2"></polyline>` : "";
      };
      const axes = `<line x1="${left}" y1="${height-bottom}" x2="${width-right}" y2="${height-bottom}" stroke="#8d99a6"></line>
        <line x1="${left}" y1="${top}" x2="${left}" y2="${height-bottom}" stroke="#8d99a6"></line>
        <text x="4" y="${top+4}" font-size="11">$${fmt(yMax)}</text>
        <text x="4" y="${height-bottom}" font-size="11">$${fmt(yMin)}</text>`;
      const legend = `<text x="${left}" y="${height-8}" font-size="11" fill="#c44747">RRP</text>
        <text x="${left+52}" y="${height-8}" font-size="11" fill="#0284c7">GEN bid</text>
        <text x="${left+124}" y="${height-8}" font-size="11" fill="#38bdf8">LOAD bid</text>`;
      return `<svg viewBox="0 0 ${width} ${height}" role="img">${axes}
        ${lineFor("regional_rrp", null, "#c44747")}
        ${lineFor("weighted_bid_price", "GEN", "#0284c7")}
        ${lineFor("weighted_bid_price", "LOAD", "#38bdf8")}
        ${legend}</svg>`;
    }
    function fmt(value) {
      const number = Number(value);
      if (!Number.isFinite(number)) return "";
      const decimals = Math.abs(number) >= 100 ? 0 : 2;
      return number.toLocaleString("en-AU", {
        minimumFractionDigits: 0,
        maximumFractionDigits: decimals,
      });
    }
    function escapeHtml(value) {
      return String(value).replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
    }
    async function post(path, payload) {
      setBusy(true, "Working...");
      try {
        const response = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || response.statusText);
        status.textContent = data.message || "Done";
        return data;
      } catch (error) {
        answer.innerHTML = `<pre>${escapeHtml(error.message)}</pre>`;
        status.textContent = "Error";
      } finally {
        setBusy(false, status.textContent);
      }
    }
    $("ask").onclick = async () => {
      const data = await post("/api/ask", {
        db: $("db").value,
        cache: $("cache").value,
        autoLoad: $("autoLoad").checked,
        question: $("question").value,
        limit: Number($("limit").value || 50)
      });
      if (data) {
        activeFuelFilter = "All";
        lastAnswerPayload = data;
        renderTable(data);
        const dashboardPayload = data.dashboardRows ? { ...data, rows: data.dashboardRows } : data;
        renderDashboard(dashboardPayload);
      }
    };
    dashboardView.onclick = (event) => {
      const periodButton = event.target.closest("button[data-duid-period]");
      if (periodButton && periodButton.dataset.duid) {
        loadGeneratorPanel(periodButton.dataset.duid, Number(periodButton.dataset.duidPeriod || 7));
        return;
      }
      const point = event.target.closest ? event.target.closest("[data-duid]") : null;
      if (point && point.dataset.duid) {
        selectDuid(point.dataset.duid);
        return;
      }
      const button = event.target.closest("button[data-fuel]");
      if (!button || !lastDashboardPayload) return;
      activeFuelFilter = button.dataset.fuel;
      const rows = lastDashboardPayload.rows.map(row => Object.fromEntries(lastDashboardPayload.columns.map((col, idx) => [col, row[idx]])));
      dashboardView.innerHTML = renderGeneratorMap(rows, activeFuelFilter);
      if (answerSupportsFuelFilter(lastAnswerPayload)) {
        renderTable(filterPayloadByFuel(lastAnswerPayload, activeFuelFilter));
      }
    };
    $("init").onclick = async () => { await post("/api/init", { db: $("db").value }); };
    $("syncRecent").onclick = async () => {
      status.textContent = "Syncing latest MMS for all known generators...";
      dashboardView.innerHTML = "<p>Refreshing recent bid, dispatch target, SCADA, regional price, and regional demand data. This can take a few minutes the first time.</p>";
      const data = await post("/api/sync-recent", { db: $("db").value, cache: $("cache").value, days: 7 });
      if (data) {
        status.textContent = data.message || "Latest MMS sync complete.";
        dashboardView.innerHTML = renderSyncSummary(data.result || {});
      }
    };
    $("importClosure").onclick = async () => { await post("/api/import-closure", { db: $("db").value, path: $("closure").value }); };
    $("importPlants").onclick = async () => { await post("/api/import-plants", { db: $("db").value, path: $("plants").value }); };
    for (const button of document.querySelectorAll(".example")) {
      if (button.dataset.q) button.onclick = () => {
        $("question").value = button.dataset.q;
        if (button.dataset.q === "all generators information") $("ask").click();
      };
    }
    function selectDuid(duid) {
      loadGeneratorPanel(duid, 7);
    }
    async function loadGeneratorPanel(duid, days = 7) {
      const preservedQuestion = $("question").value;
      status.textContent = `Loading daily trading view for ${duid}...`;
      dashboardView.innerHTML = `<p>Checking local trading view for ${escapeHtml(duid)}...</p>`;
      let data = await post("/api/ask", {
        db: $("db").value,
        cache: $("cache").value,
        autoLoad: false,
        question: `daily bids for ${duid} last ${days} days`,
        limit: Math.max(Number($("limit").value || 50), days * 8)
      });
      if (data && (!data.rows || data.rows.length === 0) && $("autoLoad").checked) {
        status.textContent = `No local trading view for ${duid}; loading latest MMS now...`;
        dashboardView.innerHTML = `<p>Loading latest bid, RRP, dispatch, SCADA, demand, and loss factor data for ${escapeHtml(duid)}...</p>`;
        data = await post("/api/ask", {
          db: $("db").value,
          cache: $("cache").value,
          autoLoad: true,
          question: `daily bids for ${duid} last ${days} days`,
          limit: Math.max(Number($("limit").value || 50), days * 8)
        });
      }
      $("question").value = preservedQuestion;
      if (data) {
        lastDashboardPayload = null;
        activeFuelFilter = "All";
        if (data.rows && data.rows.length) {
          lastAnswerPayload = data;
          renderTable(data);
        }
        status.textContent = data.rows && data.rows.length
          ? `Showing ${duid} daily bid, price, generation, demand, and profitability signals where imported.`
          : `No recent trading rows for ${duid}; dashboard shows data coverage diagnostics.`;
        dashboardView.innerHTML = renderGeneratorDashboard(data, duid);
      }
    }
    function renderSyncSummary(result) {
      const imported = (result.bid_rows_imported || 0) + (result.price_rows_imported || 0) + (result.core_rows_imported || 0) + (result.dudetail_rows_imported || 0);
      const missing = result.missing_coverage || [];
      const missingRows = missing.map(row => `<tr>
        <td class="duid-cell" data-duid="${escapeHtml(row.duid || "")}">${escapeHtml(row.duid || "")}</td>
        <td>${escapeHtml(row.site_name || "")}</td>
        <td>${escapeHtml(row.regionid || "")}</td>
        <td>${fmt(row.bid_rows || 0)}</td>
        <td>${fmt(row.dispatch_rows || 0)}</td>
        <td>${fmt(row.scada_rows || 0)}</td>
        <td>${fmt(row.dudetail_rows || 0)}</td>
        <td>${escapeHtml(row.missing || "")}</td>
      </tr>`).join("");
      return `<div class="dashboard-summary">
        <div class="metric"><span>Known generators</span><strong>${fmt(result.known_duids || 0)}</strong></div>
        <div class="metric"><span>Bid coverage</span><strong>${fmt(result.duids_with_bid_after || 0)}</strong></div>
        <div class="metric"><span>Dispatch coverage</span><strong>${fmt(result.duids_with_dispatch_after || 0)}</strong></div>
        <div class="metric"><span>SCADA coverage</span><strong>${fmt(result.duids_with_scada_after || 0)}</strong></div>
        <div class="metric"><span>Imported rows</span><strong>${fmt(imported)}</strong></div>
      </div>
      <div class="chart-card">
        <h3>Latest MMS Sync</h3>
        <p>Window: ${escapeHtml(result.start_time || "")} to ${escapeHtml(result.end_time || "")}</p>
        <p>Imported by table: BID ${fmt(result.bid_rows_imported || 0)}, RRP ${fmt(result.price_rows_imported || 0)}, DISPATCHLOAD ${fmt(result.dispatchload_rows_imported || 0)}, SCADA ${fmt(result.dispatch_unit_scada_rows_imported || 0)}, DISPATCHREGIONSUM ${fmt(result.dispatchregionsum_rows_imported || 0)}, DUDETAIL ${fmt(result.dudetail_rows_imported || 0)}.</p>
        <p>DUID coverage: bid ${fmt(result.duids_with_bid_before || 0)} -> ${fmt(result.duids_with_bid_after || 0)}, dispatch ${fmt(result.duids_with_dispatch_before || 0)} -> ${fmt(result.duids_with_dispatch_after || 0)}, SCADA ${fmt(result.duids_with_scada_before || 0)} -> ${fmt(result.duids_with_scada_after || 0)}, DUDETAIL ${fmt(result.duids_with_dudetail_before || 0)} -> ${fmt(result.duids_with_dudetail_after || 0)}.</p>
        <p>Regional market coverage: ${fmt(result.region_price_intervals || 0)} price intervals, ${fmt(result.region_sum_intervals || 0)} regional demand intervals.</p>
        <div class="chart-note">Rows are upserted by MMS primary keys, so repeated syncs refresh facts instead of duplicating them.</div>
      </div>
      <div class="chart-card">
        <h3>Coverage Gaps To Fix First</h3>
        ${missingRows ? `<div class="table-wrap"><table><thead><tr><th>DUID</th><th>Site</th><th>Region</th><th>Bid</th><th>Dispatch</th><th>SCADA</th><th>DUDETAIL</th><th>Missing</th></tr></thead><tbody>${missingRows}</tbody></table></div>` : "<p>No top coverage gaps found in this window.</p>"}
        <div class="chart-note">Professional profitability needs at least RRP plus dispatch target or SCADA. Bid-only rows describe market posture, not settled revenue.</div>
      </div>`;
    }
  </script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "NEMMMSAssistant/0.1"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_text(
                INDEX_HTML.replace("__STATE_SHAPES_JSON__", STATE_SHAPES_JSON),
                "text/html; charset=utf-8",
            )
            return
        self._send_json({"error": "Not found"}, status=404)

    def do_POST(self) -> None:
        try:
            payload = self._read_json()
            if self.path == "/api/init":
                self._init_db(payload)
            elif self.path == "/api/ask":
                self._ask(payload)
            elif self.path == "/api/sync-recent":
                self._sync_recent(payload)
            elif self.path == "/api/import-closure":
                self._import_closure(payload)
            elif self.path == "/api/import-plants":
                self._import_plants(payload)
            else:
                self._send_json({"error": "Not found"}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=400)

    def _init_db(self, payload: dict) -> None:
        db = _db_path(payload)
        with closing(connect(str(db))) as conn:
            init_db(conn)
        self._send_json({"message": f"Initialised {db}"})

    def _sync_recent(self, payload: dict) -> None:
        db = _db_path(payload)
        cache_dir = Path(str(payload.get("cache") or "data/cache"))
        days = int(payload.get("days") or 7)
        with closing(connect(str(db))) as conn:
            result = sync_recent_operational_data(conn, cache_dir, days=days, include_dudetail=bool(payload.get("includeDudetail", False)))
        self._send_json({"message": "Latest MMS sync complete", "result": result})

    def _ask(self, payload: dict) -> None:
        db = _db_path(payload)
        question = str(payload.get("question", "")).strip()
        limit = int(payload.get("limit") or 50)
        with closing(connect(str(db))) as conn:
            init_db(conn)
            loaded = 0
            warning = ""
            result = answer_question(conn, question, limit)
            generator_intents = {
                "generator_bid_detail",
                "generator_snapshot",
                "daily_bid_monitor",
            }
            diagnostics = _generator_diagnostics(conn, question) if result.intent in generator_intents else None
            if payload.get("autoLoad", False) and result.intent not in generator_intents:
                try:
                    loaded = auto_load_for_question(conn, question, Path(str(payload.get("cache") or "data/cache")))
                except (HTTPError, URLError) as exc:
                    warning = _friendly_autoload_error(exc)
                result = answer_question(conn, question, limit)
                diagnostics = None
            elif payload.get("autoLoad", False) and result.intent in generator_intents and not result.rows:
                warning = "generator-specific auto-load deferred; use Sync Latest MMS for complete recent bid/dispatch/SCADA coverage"
            resolved_from = None
            if diagnostics and not result.rows and diagnostics.get("suggested_operational_duid"):
                requested_duid = diagnostics.get("duid")
                suggested_duid = diagnostics["suggested_operational_duid"]
                if requested_duid and suggested_duid != requested_duid:
                    alias_question = _replace_duid(question, requested_duid, suggested_duid)
                    alias_result = answer_question(conn, alias_question, limit)
                    if alias_result.rows:
                        resolved_from = requested_duid
                        result = alias_result
                        diagnostics = _generator_diagnostics(conn, alias_question)
                        diagnostics["requested_duid"] = requested_duid
                        diagnostics["resolved_from"] = requested_duid
        message = f"Answered as {result.intent}" + (f"; auto-loaded {loaded} rows" if loaded else "")
        if resolved_from:
            message += f"; resolved {resolved_from} to operational DUID {diagnostics.get('duid')}"
        if warning:
            message += f"; {warning}"
        response = {
            "message": message,
            "intent": result.intent,
            "columns": result.columns,
            "rows": result.rows[:limit],
        }
        if result.intent == "generator_info":
            response["dashboardRows"] = result.rows
        if diagnostics:
            response["diagnostics"] = diagnostics
        self._send_json(response)

    def _import_closure(self, payload: dict) -> None:
        db = _db_path(payload)
        path = Path(str(payload.get("path", "")))
        with closing(connect(str(db))) as conn:
            rows = import_closure_workbook(conn, path)
        self._send_json({"message": f"Imported {rows} closure rows"})

    def _import_plants(self, payload: dict) -> None:
        db = _db_path(payload)
        path = Path(str(payload.get("path", "")))
        with closing(connect(str(db))) as conn:
            rows = import_power_plants_workbook(conn, path)
        self._send_json({"message": f"Imported {rows} plant metadata rows"})

    def _read_json(self) -> dict:
        length = int(self.headers.get("content-length", "0"))
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8") or "{}")

    def _send_text(self, body: str, content_type: str) -> None:
        encoded = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.end_headers()
        self.wfile.write(encoded)

    def _send_json(self, payload: dict, status: int = 200) -> None:
        encoded = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format: str, *args) -> None:
        return


def _db_path(payload: dict) -> Path:
    path = Path(str(payload.get("db") or "data/nem_prices.sqlite"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _friendly_autoload_error(exc: Exception) -> str:
    if isinstance(exc, HTTPError):
        return f"auto-load skipped because AEMO returned HTTP {exc.code} for one source file"
    return "auto-load skipped because the AEMO source could not be reached"


def _generator_diagnostics(conn, question: str) -> dict:
    duid = _find_duid(question)
    if not duid:
        return {}

    def scalar(sql: str, params: tuple[object, ...] = ()) -> object:
        return conn.execute(sql, params).fetchone()[0]

    def max_date(table: str, date_col: str) -> object:
        return scalar(f"SELECT MAX({date_col}) FROM {table} WHERE duid = ?", (duid,))

    region = scalar(
        """
        SELECT COALESCE(
            (SELECT regionid FROM generator_closure WHERE duid = ? AND regionid IS NOT NULL AND regionid != '' LIMIT 1),
            (SELECT regionid FROM dudetail WHERE duid = ? AND regionid IS NOT NULL AND regionid != '' ORDER BY effectivedate DESC LIMIT 1),
            (SELECT regionid FROM unit_watchlist WHERE duid = ? AND regionid IS NOT NULL AND regionid != '' LIMIT 1),
            ''
        )
        """,
        (duid, duid, duid),
    )
    price_rows = 0
    latest_region_price = None
    if region:
        price_rows = scalar("SELECT COUNT(*) FROM dispatch_price_effective WHERE regionid = ?", (region,))
        latest_region_price = scalar("SELECT MAX(settlementdate) FROM dispatch_price_effective WHERE regionid = ?", (region,))
    foundation_rows = scalar(
        """
        SELECT
            (SELECT COUNT(*) FROM generator_closure WHERE duid = ?)
          + (SELECT COUNT(*) FROM unit_watchlist WHERE duid = ?)
          + (SELECT COUNT(*) FROM dudetail WHERE duid = ?)
        """,
        (duid, duid, duid),
    )
    site_name = scalar(
        """
        SELECT COALESCE(
            (SELECT site_name FROM generator_closure WHERE duid = ? AND site_name IS NOT NULL AND site_name != '' LIMIT 1),
            (SELECT unit_name FROM unit_watchlist WHERE duid = ? AND unit_name IS NOT NULL AND unit_name != '' LIMIT 1),
            ''
        )
        """,
        (duid, duid),
    )
    related_duids: list[str] = []
    if site_name:
        related_rows = conn.execute(
            """
            SELECT duid FROM generator_closure
            WHERE duid != ? AND site_name = ?
            UNION
            SELECT duid FROM unit_watchlist
            WHERE duid != ? AND unit_name LIKE ?
            ORDER BY duid
            LIMIT 8
            """,
            (duid, site_name, duid, f"{site_name.split()[0]}%"),
        ).fetchall()
        related_duids = [row[0] for row in related_rows]
    suggested_operational_duid = _suggest_operational_duid(conn, duid, region, site_name, related_duids)

    return {
        "duid": duid,
        "regionid": region,
        "site_name": site_name,
        "foundation_rows": foundation_rows,
        "related_duids": related_duids,
        "bid_per_offer_rows": scalar("SELECT COUNT(*) FROM bid_per_offer WHERE duid = ?", (duid,)),
        "bid_day_offer_rows": scalar("SELECT COUNT(*) FROM bid_day_offer WHERE duid = ?", (duid,)),
        "dispatch_load_rows": scalar("SELECT COUNT(*) FROM dispatch_load WHERE duid = ?", (duid,)),
        "dispatch_unit_scada_rows": scalar("SELECT COUNT(*) FROM dispatch_unit_scada WHERE duid = ?", (duid,)),
        "regional_price_rows": price_rows,
        "latest_bid_interval": max_date("bid_per_offer", "interval_datetime"),
        "latest_bid_day": max_date("bid_day_offer", "settlementdate"),
        "latest_dispatch_interval": max_date("dispatch_load", "settlementdate"),
        "latest_scada_interval": max_date("dispatch_unit_scada", "settlementdate"),
        "latest_region_price_interval": latest_region_price,
        "suggested_operational_duid": suggested_operational_duid,
    }


def _replace_duid(question: str, old: str, new: str) -> str:
    return re.sub(rf"\b{re.escape(old)}\b", new, question, flags=re.IGNORECASE)


def _site_tokens(value: str) -> set[str]:
    stop_words = {
        "a",
        "b",
        "c",
        "unit",
        "stage",
        "connection",
        "station",
        "project",
        "system",
        "energy",
        "storage",
        "farm",
    }
    words = re.findall(r"[a-z0-9]+", (value or "").lower())
    return {word for word in words if len(word) > 1 and word not in stop_words}


def _suggest_operational_duid(
    conn,
    duid: str,
    region: str,
    site_name: str,
    related_duids: list[str],
) -> str:
    own_rows = conn.execute("SELECT COUNT(*) FROM bid_per_offer WHERE duid = ?", (duid,)).fetchone()[0]
    if own_rows:
        return ""
    tokens = _site_tokens(site_name)
    if not tokens and not related_duids:
        return ""
    candidates = conn.execute(
        """
        WITH known AS (
            SELECT duid, site_name AS name, regionid, 2 AS source_rank FROM generator_closure
            UNION
            SELECT duid, unit_name AS name, regionid, 1 AS source_rank FROM unit_watchlist
            UNION
            SELECT duid, '' AS name, regionid, 0 AS source_rank FROM dudetail
        ),
        bid AS (
            SELECT duid, COUNT(*) AS bid_rows, MAX(interval_datetime) AS latest_bid
            FROM bid_per_offer
            GROUP BY duid
        )
        SELECT known.duid, known.name, known.regionid, known.source_rank, COALESCE(bid.bid_rows, 0) AS bid_rows, bid.latest_bid
        FROM known
        LEFT JOIN bid ON bid.duid = known.duid
        WHERE known.duid != ?
        """,
        (duid,),
    ).fetchall()
    best: tuple[int, int, str] | None = None
    related_set = set(related_duids)
    for candidate_duid, candidate_name, candidate_region, source_rank, bid_rows, _latest in candidates:
        if region and candidate_region and candidate_region != region:
            continue
        candidate_tokens = _site_tokens(candidate_name or "")
        overlap = len(tokens & candidate_tokens)
        related_score = 1 if candidate_duid in related_set else 0
        score = overlap * 2 + related_score + int(source_rank or 0) * 3
        if score < 4:
            continue
        ranked = (score, int(bid_rows or 0), candidate_duid)
        if best is None or ranked > best:
            best = ranked
    return best[2] if best else ""


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the local browser UI for NEM MMS questions.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}/"
    try:
        print(f"Serving NEM MMS Assistant at {url}", flush=True)
    except OSError:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
