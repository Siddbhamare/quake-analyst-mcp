// Runs the server's own guard and query code in the browser. The page ends this worker when a query takes too long.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

// When its .wasm file does not arrive in one piece, Pyodide only writes this warning, and then waits for ever.
const { warn } = console;
console.warn = (...texts) => {
  warn(...texts);
  if (texts[0] === "wasm instantiation failed!") reportError(new Error(texts[0]));
};

const [python, files] = await Promise.all([
  loadPyodide({ packages: ["duckdb", "pytz"], env: { TZ: "UTC" } }), // DuckDB 1.5 needs pytz for a time with a zone
  fetch("python.zip").then((response) => response.arrayBuffer()),
]);
python.unpackArchive(files, "zip");
const answer = python.runPython(`
import json
from quake_analyst.warehouse import SNAPSHOT
from quake_analyst.worker import answer, connect

database = connect(str(SNAPSHOT))
answer(database, "SELECT count(*) FROM suppliers")  # the first query is slow, and a visitor's has 5 seconds
lambda sql: json.dumps(answer(database, sql))
`);

onmessage = ({ data }) => postMessage(answer(data));
postMessage("ready");
