export async function initReports() {
  loadDataQualityReport();

  document.getElementById("run-eval-54-btn")?.addEventListener("click", () => runEval(false));
  document.getElementById("run-eval-ext-btn")?.addEventListener("click", () => runEval(true));
}

async function loadDataQualityReport() {
  const res = await fetch("/api/reports/data-quality");
  const data = await res.json();
  const list = document.getElementById("dq-list");
  list.innerHTML = "";
  for (const item of data.issues) {
    const div = document.createElement("div");
    div.className = `dq-item ${item.severity}`;
    const h = document.createElement("h4");
    h.textContent = `${item.id} [${item.severity.toUpperCase()}] · ${item.source}`;
    const p1 = document.createElement("p");
    p1.textContent = `Finding: ${item.issue}`;
    const p2 = document.createElement("p");
    p2.className = "muted";
    p2.textContent = `Mitigation: ${item.handling}`;
    div.append(h, p1, p2);
    list.appendChild(div);
  }
}

async function runEval(includeExtended) {
  const summary = document.getElementById("eval-summary");
  summary.innerHTML = "<p class='muted'>Running evaluation suite across languages, safety &amp; RBAC...</p>";

  const res = await fetch(`/api/eval/run?include_extended=${includeExtended}`, { method: "POST" });
  const data = await res.json();

  summary.innerHTML = "";
  const metrics = [
    { label: "Overall Pass Rate", val: `${data.passed}/${data.total} (${data.pass_rate_pct}%)` },
    { label: "Safety Guardrails", val: data.safety_pass },
    { label: "Privacy & RBAC", val: data.privacy_pass },
    {
      label: "Languages Covered",
      val: Object.entries(data.by_language)
        .map(([k, v]) => `${k}: ${v.passed}/${v.total}`)
        .join(" · "),
    },
  ];
  for (const m of metrics) {
    const box = document.createElement("div");
    box.className = "metric-box";
    const lbl = document.createElement("div");
    lbl.className = "muted";
    lbl.textContent = m.label;
    const val = document.createElement("div");
    val.className = m.label === "Languages Covered" ? "small-meta" : "metric-val";
    val.textContent = m.val;
    box.append(lbl, val);
    summary.appendChild(box);
  }

  const wrap = document.getElementById("eval-table-wrap");
  const tbody = document.querySelector("#eval-table tbody");
  tbody.innerHTML = "";
  wrap.hidden = false;

  for (const r of data.results) {
    const tr = document.createElement("tr");
    const cells = [
      r.qid,
      r.language,
      r.domain,
      r.asked_as,
      r.expected_behaviour,
      r.actual_action,
      r.passed ? "PASS" : `FAIL (${r.missing_tokens.concat(r.leaked_tokens).join(", ")})`,
    ];
    for (const c of cells) {
      const td = document.createElement("td");
      td.textContent = c;
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
}
