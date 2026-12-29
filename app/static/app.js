"use strict";

const dateInput = document.getElementById("date");
const errorBox = document.getElementById("error");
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

function markDoneUi(label) {
  label.classList.add("done");
}

async function markDone(item, box, label) {
  box.disabled = true;
  try {
    const res = await fetch("/items/" + item.id + "/done", { method: "POST" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    item.status = "done";
    markDoneUi(label);
    errorBox.hidden = true;
    updateStats();
  } catch (err) {
    box.checked = false;
    box.disabled = false;
    showError("Could not mark the action done. Please try again.");
  }
}

let current = [];

function updateStats() {
  const withGaps = current.filter((a) => a.items.length > 0).length;
  const open = current.reduce((n, a) => n + a.items.filter((i) => i.status !== "done").length, 0);
  statScheduled.textContent = String(current.length);
  statGaps.textContent = String(withGaps);
  statOpen.textContent = String(open);
}

function clearStats() {
  statScheduled.textContent = statGaps.textContent = statOpen.textContent = "–";
}

function actionRow(item) {
  const label = el("label", undefined, "action" + (item.status === "done" ? " done" : ""));
  const box = el("input");
  box.type = "checkbox";
  box.checked = item.status === "done";
  box.disabled = box.checked;
  box.addEventListener("change", () => {
    if (box.checked) markDone(item, box, label);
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
    const chips = el("div", undefined, "chips");
    for (const item of appt.items) chips.appendChild(gapChip(item.rule_id));
    right.appendChild(chips);
    for (const item of appt.items) right.appendChild(actionRow(item));
  }
  card.appendChild(right);
  return card;
}

function render(data) {
  current = data.appointments;
  board.replaceChildren();
  for (const appt of current) board.appendChild(patientCard(appt));
  updateStats();
}

async function load() {
  errorBox.hidden = true;
  board.replaceChildren();
  clearStats();
  try {
    const res = await fetch("/huddle?date=" + encodeURIComponent(dateInput.value));
    if (!res.ok) throw new Error("HTTP " + res.status);
    render(await res.json());
  } catch (err) {
    showError("Could not load the huddle. Check the date and try again.");
  }
}

dateInput.addEventListener("change", load);
load();
