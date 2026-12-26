"use strict";

const $ = (id) => document.getElementById(id);
const OUTCOMES = {
  ok: "Answered:",
  rejected: "Refused by the guard:",
  timeout: "Allowed by the guard, but",
  error: "The database says:",
};
// 2026 stays 2026 and 0.00001 does not become 0.
const NUMBER = { useGrouping: "min2", maximumFractionDigits: 4, maximumSignificantDigits: 6, roundingPriority: "morePrecision" };
let question = "A query from the web page";

// aria-disabled and not disabled: a disabled button loses the keyboard focus.
const isBusy = () => $("run").getAttribute("aria-disabled") === "true";
const setBusy = (busy) => document.querySelectorAll("button").forEach((button) => button.setAttribute("aria-disabled", busy));

function show(status, message, logged, table) {
  const title = document.createElement("strong");
  title.textContent = OUTCOMES[status] ?? status;
  $("outcome").replaceChildren(title, message ? ` ${message}` : "");
  $("logged").textContent = logged;
  $("rows").replaceChildren(...(table ? [table] : []));
  $("rows").hidden = !table;
}

function toTable({ columns, rows }) {
  const table = document.createElement("table");
  const isNumber = columns.map((_, i) => rows.length > 0 && rows.every((row) => row[i] === null || typeof row[i] === "number"));
  const addRow = (parent, tag, values) => {
    const tr = parent.insertRow();
    values.forEach((value, i) => {
      const cell = document.createElement(tag);
      cell.textContent = typeof value === "number" ? value.toLocaleString("en-US", NUMBER) : (value ?? "null");
      if (isNumber[i]) cell.className = "n";
      tr.append(cell);
    });
  };
  addRow(table.createTHead(), "th", columns);
  const body = table.createTBody();
  rows.forEach((row) => addRow(body, "td", row));
  return table;
}

async function run() {
  if (isBusy()) return;
  setBusy(true);
  show("Running…", "", "");
  try {
    const response = await fetch("/api/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sql: $("sql").value, question }),
    });
    const reply = await response.json();
    if (response.ok) {
      const count = `${reply.row_count.toLocaleString("en-US")} ${reply.row_count === 1 ? "row" : "rows"}`;
      const cut = reply.truncated ? " (there are more, 1,000 is the limit)" : "";
      show("ok", `${count}${cut} in ${reply.elapsed_ms} ms.`, `Logged as ${reply.query_id}`, toTable(reply));
    } else {
      const [, status, message, id] = reply.error.match(/(rejected|timeout|error): (.*) \[(q_\w+)\]$/s) ?? [];
      show(status ?? (response.status < 500 ? "Not sent." : "No answer."), message ?? reply.error, id ? `Logged as ${id}` : "");
    }
  } catch {
    show("No answer.", "The server could not be reached. Try again in a moment.", "");
  }
  setBusy(false);
}

async function runAndShow() {
  await run();
  $("result").scrollIntoView({ block: "nearest" });
}

function select(button, example) {
  document.querySelectorAll(".chips button").forEach((other) => other.setAttribute("aria-pressed", other === button));
  $("sql").value = example.sql;
  question = example.label;
}

function addButtons(parent, examples) {
  for (const example of examples) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = example.label;
    button.addEventListener("click", () => {
      if (isBusy()) return;
      select(button, example);
      runAndShow();
    });
    parent.append(button);
  }
}

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  runAndShow();
});
$("sql").addEventListener("input", () => {
  question = "A query from the web page";
  document.querySelectorAll(".chips button").forEach((button) => button.setAttribute("aria-pressed", false));
});

fetch("examples.json")
  .then((response) => response.json())
  .then(({ questions, attacks }) => {
    addButtons($("questions"), questions);
    addButtons($("attacks"), attacks);
    select($("questions").firstChild, questions[0]);
    run();
  });
