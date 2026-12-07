import { initAssistant, setDemoQuestion } from "./assistant.js";
import { loadWorkspace, loadFeeds } from "./dashboard.js";
import { initReports } from "./reports.js";

const state = {
  actorId: "F0001",
  actorRole: "farmer",
  users: { farmers: [], staff: [] },
};

export function getActor() {
  return { actorId: state.actorId, actorRole: state.actorRole };
}

export function announce(msg) {
  const el = document.getElementById("live-announcer");
  if (el) el.textContent = msg;
}

async function loadUsers() {
  const res = await fetch("/api/users");
  const data = await res.json();
  state.users = data;

  const sel = document.getElementById("actor-select");
  sel.innerHTML = "";

  const farmerGroup = document.createElement("optgroup");
  farmerGroup.label = "Member Farmers (Own Records Only)";
  for (const f of data.farmers) {
    const opt = document.createElement("option");
    opt.value = f.farmer_id;
    opt.textContent = `${f.farmer_id} · ${f.name} (${f.district}, ${f.preferred_language})`;
    opt.dataset.role = "farmer";
    farmerGroup.appendChild(opt);
  }
  sel.appendChild(farmerGroup);

  const staffGroup = document.createElement("optgroup");
  staffGroup.label = "Cooperative Staff (Field Officers, Experts, Admin)";
  for (const s of data.staff) {
    const opt = document.createElement("option");
    opt.value = s.staff_id;
    const scope = s.district || s.domains || "Platform";
    opt.textContent = `${s.staff_id} · ${s.name} (${s.role}: ${scope})`;
    opt.dataset.role = s.role;
    staffGroup.appendChild(opt);
  }
  sel.appendChild(staffGroup);

  sel.value = state.actorId;
  updateRoleBadge();

  sel.addEventListener("change", () => {
    const opt = sel.selectedOptions[0];
    state.actorId = sel.value;
    state.actorRole = opt?.dataset?.role || "farmer";
    updateRoleBadge();
    loadWorkspace(state.actorId);
    announce(`Switched account to ${state.actorId} (${state.actorRole})`);
  });
}

function updateRoleBadge() {
  const badge = document.getElementById("actor-role-badge");
  badge.textContent = state.actorRole.replace("_", " ");
}

function initTabs() {
  const tabs = document.querySelectorAll('[role="tab"]');
  const panels = document.querySelectorAll('[role="tabpanel"]');

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      tabs.forEach((t) => {
        t.setAttribute("aria-selected", "false");
        t.classList.remove("active");
      });
      panels.forEach((p) => {
        p.hidden = true;
        p.classList.remove("active");
      });

      tab.setAttribute("aria-selected", "true");
      tab.classList.add("active");
      const target = document.getElementById(tab.getAttribute("aria-controls"));
      target.hidden = false;
      target.classList.add("active");

      if (target.id === "panel-workspace") {
        loadWorkspace(state.actorId);
      } else if (target.id === "panel-feeds") {
        loadFeeds();
      }
    });
  });
}

export function switchActorAndAsk(actorId, question, lang, presetImage = null) {
  const sel = document.getElementById("actor-select");
  if (sel.value !== actorId) {
    sel.value = actorId;
    const opt = sel.selectedOptions[0];
    state.actorId = actorId;
    state.actorRole = opt?.dataset?.role || "farmer";
    updateRoleBadge();
  }
  setDemoQuestion(question, lang, presetImage);
}

window.addEventListener("DOMContentLoaded", async () => {
  initTabs();
  await loadUsers();
  initAssistant(getActor, switchActorAndAsk, announce);
  loadWorkspace(state.actorId);
  loadFeeds();
  initReports();
});
