"use strict";

const dateInput = document.getElementById("date");
const prevDay = document.getElementById("prev-day");
const nextDay = document.getElementById("next-day");
const onlyGaps = document.getElementById("only-gaps");
const practSelect = document.getElementById("practitioner");
const errorBox = document.getElementById("error");
const saveError = document.getElementById("save-error");
const board = document.getElementById("board");
const statScheduled = document.getElementById("stat-scheduled");
const statGaps = document.getElementById("stat-gaps");
const statOpen = document.getElementById("stat-open");

const GAP_LABELS = {
  awv_due: "AWV due",
  a1c_overdue: "A1c overdue",
  recent_acute_visit: "Recent ER/hospital visit",
};

const CHECK_SVG =
  '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">' +
  '<path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" stroke-width="3" ' +
  'stroke-linecap="round" stroke-linejoin="round"/></svg>';

let current = [];
let loadToken = 0;

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = false;
}

// Unknown rule ids fall back to the id itself.
function gapLabel(ruleId) {
  return GAP_LABELS[ruleId] || ruleId;
}

function gapChip(ruleId) {
  const known = Object.prototype.hasOwnProperty.call(GAP_LABELS, ruleId);
  return el("span", gapLabel(ruleId), "chip" + (known ? " chip-" + ruleId : ""));
}

function timeOf(iso) {
  return iso.length >= 16 ? iso.slice(11, 16) : iso;
}

function isOpen(item) {
  return item.status !== "done";
}

async function markDone(item, box, label, onChange) {
  box.disabled = true;
  saveError.hidden = true;
  try {
    const res = await fetch("/items/" + item.id + "/done", { method: "POST" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    item.status = "done";
    label.classList.add("done");
    onChange();
    updateStats();
  } catch (err) {
    box.checked = false;
    box.disabled = false;
    saveError.textContent = "Couldn't save. Try again.";
    saveError.hidden = false;
  }
}

// Counts cover every loaded appointment, whatever the filters show.
function updateStats() {
  const withGaps = current.filter((a) => a.items.some(isOpen)).length;
  const open = current.reduce((n, a) => n + a.items.filter(isOpen).length, 0);
  statScheduled.textContent = String(current.length);
  statGaps.textContent = String(withGaps);
  statOpen.textContent = String(open);
}

function clearStats() {
  statScheduled.textContent = statGaps.textContent = statOpen.textContent = "–";
}

function actionRow(item, onChange) {
  const label = el("label", undefined, "action" + (item.status === "done" ? " done" : ""));
  const box = el("input");
  box.type = "checkbox";
  box.checked = item.status === "done";
  box.disabled = box.checked;
  box.addEventListener("change", () => {
    if (box.checked) markDone(item, box, label, onChange);
  });
  label.appendChild(box);
  label.appendChild(el("span", item.action, "action-text"));
  const tag = el("span", undefined, "done-tag");
  tag.innerHTML = CHECK_SVG + "Done";
  label.appendChild(tag);
  return label;
}

function patientCard(appt) {
  const card = el("article", undefined, "patient-card" + (appt.items.length === 0 ? " no-gaps" : ""));
  card.appendChild(el("div", timeOf(appt.time), "time-block"));

  const who = el("div");
  who.appendChild(el("h2", appt.patient_name, "patient-name"));
  const demo = [];
  if (appt.age !== null && appt.age !== undefined) demo.push(appt.age + " yrs");
  if (appt.sex) demo.push(appt.sex);
  if (demo.length) who.appendChild(el("p", demo.join(" · "), "muted"));
  who.appendChild(el("p", "with " + appt.practitioner, "muted"));
  card.appendChild(who);

  const right = el("div");
  if (appt.items.length === 0) {
    right.appendChild(el("p", "No gaps", "none"));
  } else {
    const doneSlot = el("div");
    const refreshDone = () => {
      doneSlot.replaceChildren();
      if (!appt.items.some(isOpen)) doneSlot.appendChild(el("p", "All done", "all-done"));
    };
    const chips = el("div", undefined, "chips");
    for (const item of appt.items) chips.appendChild(gapChip(item.rule_id));
    right.appendChild(doneSlot);
    right.appendChild(chips);
    for (const item of appt.items) right.appendChild(actionRow(item, refreshDone));
    refreshDone();
  }
  card.appendChild(right);
  return card;
}

function renderBoard() {
  board.replaceChildren();
  if (current.length === 0) {
    board.appendChild(el("div", "No appointments on this day", "empty-card"));
    return;
  }
  const pract = practSelect.value;
  for (const appt of current) {
    if (onlyGaps.checked && appt.items.length === 0) continue;
    if (pract && appt.practitioner !== pract) continue;
    board.appendChild(patientCard(appt));
  }
}

function resetFilters() {
  onlyGaps.checked = false;
  practSelect.replaceChildren(new Option("All practitioners", ""));
  practSelect.value = "";
}

function render(data) {
  current = data.appointments;
  const names = [...new Set(current.map((a) => a.practitioner))].sort();
  for (const name of names) practSelect.appendChild(new Option(name, name));
  renderBoard();
  updateStats();
}

async function load() {
  const token = ++loadToken;
  errorBox.hidden = true;
  saveError.hidden = true;
  board.replaceChildren();
  current = [];
  resetFilters();
  clearStats();
  try {
    const res = await fetch("/huddle?date=" + encodeURIComponent(dateInput.value));
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    if (token !== loadToken) return;
    render(data);
  } catch (err) {
    if (token !== loadToken) return;
    showError("Could not load the huddle. Check the date and try again.");
  }
}

function shiftDay(delta) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateInput.value);
  if (!m) return;
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3] + delta));
  dateInput.value = d.toISOString().slice(0, 10);
  load();
}

prevDay.addEventListener("click", () => shiftDay(-1));
nextDay.addEventListener("click", () => shiftDay(1));
onlyGaps.addEventListener("change", renderBoard);
practSelect.addEventListener("change", renderBoard);
dateInput.addEventListener("change", load);
load();
