"use strict";

const dateInput = document.getElementById("date");
const summary = document.getElementById("summary");
const errorBox = document.getElementById("error");
const rows = document.getElementById("rows");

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

// "a1c_overdue" -> "A1c overdue"
function gapLabel(ruleId) {
  const text = ruleId.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function timeOf(iso) {
  return iso.length >= 16 ? iso.slice(11, 16) : iso;
}

async function markDone(item, box, label) {
  box.disabled = true;
  try {
    const res = await fetch("/items/" + item.id + "/done", { method: "POST" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    item.status = "done";
    label.classList.add("done");
    errorBox.hidden = true;
    updateSummary();
  } catch (err) {
    box.checked = false;
    box.disabled = false;
    showError("Could not mark the action done. Please try again.");
  }
}

let current = [];

function updateSummary() {
  const withGaps = current.filter((a) => a.items.length > 0).length;
  const open = current.reduce((n, a) => n + a.items.filter((i) => i.status !== "done").length, 0);
  summary.textContent =
    current.length + " patients scheduled · " + withGaps + " with gaps · " + open + " open actions";
}

function render(data) {
  current = data.appointments;
  rows.replaceChildren();
  for (const appt of current) {
    const tr = el("tr");
    tr.appendChild(el("td", timeOf(appt.time)));
    tr.appendChild(el("td", appt.patient_name + (appt.age === null ? "" : ", " + appt.age)));
    tr.appendChild(el("td", appt.practitioner));
    const gaps = el("td");
    const actions = el("td");
    if (appt.items.length === 0) {
      gaps.appendChild(el("span", "No gaps", "none"));
    }
    for (const item of appt.items) {
      gaps.appendChild(el("span", gapLabel(item.rule_id), "gap"));
      const label = el("label", undefined, "action" + (item.status === "done" ? " done" : ""));
      const box = el("input");
      box.type = "checkbox";
      box.checked = item.status === "done";
      box.disabled = box.checked;
      box.addEventListener("change", () => {
        if (box.checked) markDone(item, box, label);
      });
      label.appendChild(box);
      label.appendChild(document.createTextNode(item.action));
      actions.appendChild(label);
    }
    tr.appendChild(gaps);
    tr.appendChild(actions);
    rows.appendChild(tr);
  }
  updateSummary();
}

async function load() {
  errorBox.hidden = true;
  rows.replaceChildren();
  summary.textContent = "Loading…";
  try {
    const res = await fetch("/huddle?date=" + encodeURIComponent(dateInput.value));
    if (!res.ok) throw new Error("HTTP " + res.status);
    render(await res.json());
  } catch (err) {
    summary.textContent = "";
    showError("Could not load the huddle. Check the date and try again.");
  }
}

dateInput.addEventListener("change", load);
load();
