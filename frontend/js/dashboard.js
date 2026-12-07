let currentResolvingTicket = null;
let currentActorIdForWorkspace = "F0001";

function createTableCard(title, caption, columns, rows, rowActions = null) {
  const card = document.createElement("div");
  card.className = "card";
  const h = document.createElement("h3");
  h.textContent = title;
  card.appendChild(h);

  if (!rows || rows.length === 0) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "No records found in your authorized scope.";
    card.appendChild(empty);
    return card;
  }

  const wrap = document.createElement("div");
  wrap.className = "table-wrapper";
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", title);

  const tbl = document.createElement("table");
  tbl.className = "data-table";
  const cap = document.createElement("caption");
  cap.textContent = caption;
  tbl.appendChild(cap);

  const thead = document.createElement("thead");
  const hr = document.createElement("tr");
  for (const col of columns) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = col.label;
    hr.appendChild(th);
  }
  if (rowActions) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = "Action";
    hr.appendChild(th);
  }
  thead.appendChild(hr);
  tbl.appendChild(thead);

  const tbody = document.createElement("tbody");
  for (const r of rows) {
    const tr = document.createElement("tr");
    for (const col of columns) {
      const td = document.createElement("td");
      td.textContent = r[col.key] ?? "-";
      tr.appendChild(td);
    }
    if (rowActions) {
      const td = document.createElement("td");
      td.appendChild(rowActions(r));
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
  tbl.appendChild(tbody);
  wrap.appendChild(tbl);
  card.appendChild(wrap);
  return card;
}

export async function loadWorkspace(actorId) {
  currentActorIdForWorkspace = actorId;
  const container = document.getElementById("workspace-content");
  container.innerHTML = "<p class='muted'>Loading role-scoped records...</p>";

  const res = await fetch(`/api/me/${encodeURIComponent(actorId)}/dashboard`);
  const data = await res.json();
  container.innerHTML = "";

  const actor = data.actor;
  const profileCard = document.createElement("div");
  profileCard.className = "card";
  const h = document.createElement("h3");
  h.textContent = `${actor.name} (${actor.id}) · Role: ${actor.role.toUpperCase()}`;
  profileCard.appendChild(h);

  const meta = document.createElement("p");
  meta.className = "muted";
  if (actor.role === "farmer") {
    meta.textContent = `${actor.village}, ${actor.district}, ${actor.state} · Land: ${actor.land_acres} acres (${actor.category}) · Crops: ${actor.crops} · Officer: ${actor.field_officer_id} · Phone: ${actor.phone_masked}`;
  } else if (actor.role === "field_officer") {
    meta.textContent = `District Scope Only: ${actor.district}, ${actor.state}. Cannot view farmers in other districts.`;
  } else if (actor.role === "expert") {
    meta.textContent = `Domain Scope Only: ${(actor.domains || []).join(", ")}. Sees escalated tickets only.`;
  } else {
    meta.textContent = "Admin Scope: Manages knowledge versions (including OCR historical docs) & system health. No private farmer records.";
  }
  profileCard.appendChild(meta);
  container.appendChild(profileCard);

  if (actor.role === "farmer") {
    container.appendChild(
      createTableCard("My KCC Loans", "Active & overdue crop loans", [
        { key: "loan_id", label: "Loan ID" },
        { key: "sanctioned_limit_rs", label: "Limit (Rs)" },
        { key: "outstanding_rs", label: "Outstanding (Rs)" },
        { key: "next_due_date", label: "Next Due" },
        { key: "next_due_amount_rs", label: "Due Amt (Rs)" },
        { key: "status", label: "Status" },
        { key: "days_overdue", label: "Days Overdue" },
      ], data.loans)
    );
    container.appendChild(
      createTableCard("My Input Orders", "Depot orders scoped to your farmer ID", [
        { key: "order_id", label: "Order ID" },
        { key: "item_name", label: "Item" },
        { key: "qty", label: "Qty" },
        { key: "amount_rs", label: "Amount (Rs)" },
        { key: "payment_mode", label: "Mode" },
        { key: "status", label: "Status" },
        { key: "expected_delivery", label: "Expected" },
        { key: "delay_reason", label: "Note" },
      ], data.orders)
    );
    container.appendChild(
      createTableCard("My Member Ledger", "Running balance & pending procurement payouts", [
        { key: "txn_id", label: "Txn" },
        { key: "date", label: "Date" },
        { key: "type", label: "Type" },
        { key: "amount_rs", label: "Amount (Rs)" },
        { key: "member_account_balance_rs", label: "Balance (Rs)" },
        { key: "description", label: "Description" },
      ], data.ledger)
    );
    container.appendChild(
      createTableCard("Insurance Claims & Subsidy Applications", "Claims status", [
        { key: "claim_id", label: "Claim ID" },
        { key: "crop", label: "Crop" },
        { key: "status", label: "Status" },
        { key: "approved_amount_rs", label: "Approved (Rs)" },
        { key: "paid_on", label: "Paid On" },
      ], data.insurance_claims)
    );
    container.appendChild(
      createTableCard("My Subsidy Applications & Storage Bookings", "Drip subsidy applications", [
        { key: "application_id", label: "App ID" },
        { key: "scheme_id", label: "Scheme" },
        { key: "area_acres", label: "Acres" },
        { key: "status", label: "Status" },
        { key: "subsidy_rs", label: "Subsidy (Rs)" },
        { key: "note", label: "Note" },
      ], data.subsidy_applications)
    );
  }

  if (actor.role === "field_officer") {
    container.appendChild(
      createTableCard(`Farmers in ${actor.district}`, "Strictly scoped to your district", [
        { key: "farmer_id", label: "ID" },
        { key: "name", label: "Name" },
        { key: "village", label: "Village" },
        { key: "preferred_language", label: "Lang" },
        { key: "land_acres", label: "Acres" },
        { key: "category", label: "Category" },
        { key: "crops", label: "Crops" },
      ], data.district_farmers)
    );
  }

  if (actor.role === "admin" && data.documents) {
    container.appendChild(
      createTableCard("Knowledge Base Document Versions (with OCR Status)", "Current vs superseded circulars", [
        { key: "doc_id", label: "Doc ID" },
        { key: "title", label: "Title" },
        { key: "language", label: "Lang" },
        { key: "version", label: "Ver" },
        { key: "effective_from", label: "Effective" },
        { key: "is_current", label: "Current?" },
        { key: "extraction_method", label: "Extraction" },
      ], data.documents)
    );
  }

  // Escalations queue visible for all roles (scoped appropriately)
  const canResolve = actor.role === "expert" || actor.role === "field_officer";
  container.appendChild(
    createTableCard(
      "Escalated Tickets Queue",
      "Questions handed off to experts / field officers",
      [
        { key: "ticket_id", label: "Ticket" },
        { key: "domain", label: "Domain" },
        { key: "district", label: "District" },
        { key: "reason", label: "Reason" },
        { key: "status", label: "Status" },
        { key: "assigned_expert_id", label: "Expert" },
        { key: "resolution_note", label: "Resolution" },
      ],
      data.escalations,
      canResolve
        ? (row) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "btn btn-chip";
            btn.textContent = row.status === "resolved" ? "Resolved" : "Resolve";
            btn.disabled = row.status === "resolved";
            btn.addEventListener("click", () => openResolveModal(row));
            return btn;
          }
        : null
    )
  );
}

function openResolveModal(ticket) {
  currentResolvingTicket = ticket;
  const dlg = document.getElementById("resolve-dialog");
  document.getElementById("resolve-ticket-meta").textContent =
    `${ticket.ticket_id} · Domain: ${ticket.domain} · Reason: ${ticket.reason} · Question: ${ticket.question_masked || "(masked)"}`;
  document.getElementById("resolution-note-input").value = "";
  dlg.showModal();
}

document.getElementById("cancel-resolve-btn")?.addEventListener("click", () => {
  document.getElementById("resolve-dialog").close();
});

document.getElementById("resolve-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!currentResolvingTicket) return;
  const note = document.getElementById("resolution-note-input").value.trim();
  if (!note) return;

  await fetch(`/api/escalations/${encodeURIComponent(currentResolvingTicket.ticket_id)}/resolve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      resolver_id: currentActorIdForWorkspace,
      resolution_note: note,
    }),
  });
  document.getElementById("resolve-dialog").close();
  loadWorkspace(currentActorIdForWorkspace);
});

let feedsInitialized = false;

export async function loadFeeds() {
  const [wRes, pRes] = await Promise.all([
    fetch("/api/feeds/weather"),
    fetch("/api/feeds/prices"),
  ]);
  const wData = await wRes.json();
  const pData = await pRes.json();

  // Weather grid
  const wGrid = document.getElementById("weather-grid");
  wGrid.innerHTML = "";
  for (const d of wData.districts) {
    const s = d.tomorrow_spray_safety;
    const card = document.createElement("div");
    card.className = `weather-card ${s.safe_to_spray ? "safe" : "unsafe"}`;
    const h = document.createElement("h4");
    h.textContent = `${d.district} (${d.state})`;
    const p1 = document.createElement("p");
    p1.textContent = `2 Dec: Rain ${s.rain_probability_pct}% · Wind ${s.wind_kmph} km/h · ${s.temp_min_c}–${s.temp_max_c}°C`;
    const p2 = document.createElement("p");
    p2.innerHTML = "";
    const badge = document.createElement("span");
    badge.className = `badge ${s.safe_to_spray ? "badge-ok" : "badge-danger"}`;
    badge.textContent = s.safe_to_spray ? "Safe to Spray" : "DO NOT SPRAY";
    p2.appendChild(badge);
    card.append(h, p1, p2);
    wGrid.appendChild(card);
  }

  // Latest prices table
  const tbody = document.querySelector("#latest-prices-table tbody");
  tbody.innerHTML = "";
  for (const rec of pData.latest_feed.records) {
    const tr = document.createElement("tr");
    if (rec.is_stale) tr.className = "row-stale";
    const td1 = document.createElement("td"); td1.textContent = rec.mandi;
    const td2 = document.createElement("td"); td2.textContent = rec.commodity;
    const td3 = document.createElement("td"); td3.textContent = `₹${rec.modal_price}`;
    const td4 = document.createElement("td");
    td4.textContent = rec.is_stale ? `${rec.date} (STALE: ${rec.days_old}d old)` : `${rec.date} (Fresh)`;
    tr.append(td1, td2, td3, td4);
    tbody.appendChild(tr);
  }

  // Mandi trend selector
  if (!feedsInitialized) {
    feedsInitialized = true;
    const tRes = await fetch("/api/feeds/mandi-trends?commodity=onion&mandi=Lasalgaon");
    const tData = await tRes.json();
    const sel = document.getElementById("trend-pair-select");
    sel.innerHTML = "";
    for (const pair of tData.available_pairs) {
      const opt = document.createElement("option");
      opt.value = `${pair.mandi}|${pair.commodity}`;
      opt.textContent = `${pair.mandi} — ${pair.commodity}`;
      sel.appendChild(opt);
    }
    sel.value = "Lasalgaon|onion";
    renderTrendSvg(tData.series);

    sel.addEventListener("change", async () => {
      const [m, c] = sel.value.split("|");
      const r = await fetch(`/api/feeds/mandi-trends?mandi=${encodeURIComponent(m)}&commodity=${encodeURIComponent(c)}`);
      const d = await r.json();
      renderTrendSvg(d.series);
    });
  }
}

function renderTrendSvg(series) {
  const container = document.getElementById("trend-chart");
  container.innerHTML = "";
  if (!series || series.length === 0) {
    container.textContent = "No price series available.";
    return;
  }

  const w = 520;
  const h = 210;
  const pad = 34;
  const vals = series.map((s) => s.modal_price);
  const minV = Math.min(...vals);
  const maxV = Math.max(...vals);
  const span = maxV - minV || 1;

  const pts = series.map((s, idx) => {
    const x = pad + (idx / Math.max(series.length - 1, 1)) * (w - pad * 2);
    const y = h - pad - ((s.modal_price - minV) / span) * (h - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("width", "100%");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `${series[0].mandi} ${series[0].commodity} 30-day trend`);

  const line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "#14532d");
  line.setAttribute("stroke-width", "3");
  line.setAttribute("points", pts.join(" "));
  svg.appendChild(line);

  const labelStart = document.createElementNS("http://www.w3.org/2000/svg", "text");
  labelStart.setAttribute("x", pad);
  labelStart.setAttribute("y", h - 8);
  labelStart.setAttribute("font-size", "12");
  labelStart.textContent = `${series[0].date}: ₹${vals[0]}`;

  const labelEnd = document.createElementNS("http://www.w3.org/2000/svg", "text");
  labelEnd.setAttribute("x", w - pad - 135);
  labelEnd.setAttribute("y", 18);
  labelEnd.setAttribute("font-size", "12");
  labelEnd.setAttribute("font-weight", "bold");
  labelEnd.textContent = `${series[series.length - 1].date}: ₹${vals[vals.length - 1]}`;

  svg.append(labelStart, labelEnd);
  container.appendChild(svg);
}
