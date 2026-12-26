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
const SECONDS = 5; // the server allows 15
let question = "A query from the web page";
let engine;

function startEngine() {
  engine = new Worker("worker.js", { type: "module" });
  engine.ready = new Promise((resolve, reject) => {
    engine.onmessage = resolve;
    engine.onerror = reject;
    setTimeout(reject, 120_000); // when its .wasm file cannot be loaded, Pyodide says nothing and waits for ever
  });
}

// What Worker.run() in warehouse.py does: a status, and rows or an error. Only ending the worker stops every query.
function ask(sql) {
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      engine.terminate();
      startEngine();
      resolve({ status: "timeout", error: `stopped after ${SECONDS} seconds: filter or join less` });
    }, SECONDS * 1000);
    engine.onmessage = ({ data }) => {
      clearTimeout(timer);
      resolve(JSON.parse(data));
    };
    engine.postMessage(sql);
  });
}

// The server writes the same line to its trace table before the answer goes out.
function log(...values) {
  const id = `q_${crypto.randomUUID().slice(0, 8)}`;
  const row = $("log").tBodies[0].insertRow(0);
  for (const value of [id, ...values]) row.insertCell().textContent = value;
  return id;
}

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
  if (!engine) startEngine();
  const sql = $("sql").value;
  show("Starting…", "Your browser loads Python and DuckDB, about 16 MB the first time.", "");
  try {
    await engine.ready;
    show("Running…", "", "");
    const started = performance.now();
    const { status, error, columns, rows, truncated } = await ask(sql);
    const ms = Math.round(performance.now() - started);
    const logged = `Logged as ${log(status, rows?.length ?? "", ms, question, sql)}`;
    if (status === "ok") {
      const count = `${rows.length.toLocaleString("en-US")} ${rows.length === 1 ? "row" : "rows"}`;
      const cut = truncated ? " (there are more, 1,000 is the limit)" : "";
      show(status, `${count}${cut} in ${ms} ms.`, logged, toTable({ columns, rows }));
    } else {
      show(status, error, logged);
    }
  } catch {
    show("No answer.", "Python and DuckDB come from cdn.jsdelivr.net, and could not be loaded. Try again in a moment.", "");
    engine = null;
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
