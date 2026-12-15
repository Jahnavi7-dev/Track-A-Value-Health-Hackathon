// Expense Claim Checker UI. Talks only to the public API (the endpoints in /docs).
// Every value from the server is shown with textContent, never innerHTML, so bill text can't inject markup.
"use strict";

const FORM_FIELDS = [
  "employee_id", "grade", "trip_purpose", "travel_start", "travel_end", "submitted_on", "prior_approval_id", "manager_note",
];
const SAMPLES = [
  "mock_01_approve_meal.json",
  "mock_02_reject_meal_cap.json",
  "mock_03_reject_cab_daytime.json",
  "mock_04_needs_info_hotel_no_approval.json",
  "mock_05_needs_info_missing_field.json",
  "mock_06_reject_duplicate.json",
];
// Rule names from policy/POLICY.md (our numbering, Version T). Unknown IDs are shown as the ID alone.
const RULES = {
  R0: "All rules passed", R1: "Complete claim form", R2: "Readable bills", R3: "Bills within the trip",
  R4: "Submit on time", R5: "No duplicate bills", R6: "Daily meal cap", R7: "No alcohol",
  R8: "When cabs are allowed", R9: "Cab ride cap", R10: "Hotel rate needs approval",
  R11: "Train class by grade", R12: "GST invoice for hotels", R13: "Unclear total",
  R14: "Weekend manager note", R15: "Claims in INR only", R16: "Hotel nights within the trip",
};
const BILL_COLUMNS = [
  ["vendor", "Vendor"], ["category", "Category"], ["bill_date", "Date"], ["bill_time", "Time"],
  ["amount", "Amount", "num"], ["gst_number", "GST"],
];

const $ = (sel, root = document) => root.querySelector(sel);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  for (const child of children.flat()) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return node;
};
const ruleLabel = (id) => (RULES[id] ? `${id} · ${RULES[id]}` : id);
const sampleCache = new Map();

// ------------------------------------------------------------------ API

class ApiError extends Error {
  constructor(status, body, requestId) {
    super(body?.error || `HTTP ${status}`);
    Object.assign(this, { status, body, requestId });
  }
}

async function api(method, path, body) {
  const response = await fetch(path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const requestId = response.headers.get("X-Request-ID");
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data, requestId);
  return { data, requestId };
}

async function submitAndDecide(submission) {
  const created = await api("POST", "/claims", submission);
  const decided = await api("POST", `/claims/${created.data.claim_id}/decide`);
  const view = await api("GET", `/claims/${created.data.claim_id}`);
  return { decision: decided.data, claim: view.data.claim, requestId: decided.requestId };
}

// ------------------------------------------------------------------ status bar

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// /health, retried: right after a deploy, or while a sleeping free-plan service wakes up, the host's
// proxy can answer with an HTML error page for a few seconds. Returns null if it never answers JSON.
async function fetchHealth(attempts = 6) {
  for (let i = 0; i < attempts; i += 1) {
    try {
      const response = await fetch("/health", { cache: "no-store" });
      if (response.headers.get("content-type")?.includes("application/json")) {
        return { ok: response.ok, body: await response.json() };
      }
    } catch {
      // network error: retry below
    }
    if (i < attempts - 1) {
      $("#chip-health").textContent = "API starting…";
      await sleep(2000 * (i + 1)); // 2, 4, 6, 8, 10 s: about 30 s in all
    }
  }
  return null;
}

async function loadHealth() {
  const health = $("#chip-health");
  const result = await fetchHealth();
  if (!result) {
    health.textContent = "health unreachable";
    health.className = "chip bad";
    return;
  }
  const { ok, body } = result;
  health.textContent = `API ${body.status}`;
  health.className = `chip ${ok ? "ok" : "bad"}`;
  // With in-memory storage the database isn't used, so its state is information, not an alarm.
  const db = body.storage === "memory" && body.db !== "ok" ? "no database yet" : `db ${body.db}`;
  $("#chip-storage").textContent = `storage ${body.storage} · ${db}`;
}

async function loadStatus() {
  await loadHealth();
  try {
    const { data } = await api("GET", "/version");
    $("#chip-version").textContent = `${data.commit_sha} · ${data.model_version}`;
  } catch {
    $("#chip-version").textContent = "version unknown";
  }
}

// ------------------------------------------------------------------ form

function addBill({ filename = "", raw_text = "", pdf_base64 = null } = {}) {
  const item = $("#bill-template").content.firstElementChild.cloneNode(true);
  $(".bill-filename", item).value = filename;
  const text = $(".bill-text", item);
  if (pdf_base64) {
    item.dataset.pdf = pdf_base64;
    text.value = "(PDF: the server extracts the text)";
    text.disabled = true;
    $(".bill-kind", item).textContent = "PDF";
  } else {
    text.value = raw_text;
    $(".bill-kind", item).textContent = "text";
  }
  $(".remove", item).addEventListener("click", () => item.remove());
  $("#bills").append(item);
}

function readForm() {
  const form = $("#claim-form");
  const body = {};
  for (const field of FORM_FIELDS) {
    const value = form.elements[field].value.trim();
    body[field] = value === "" ? null : value; // missing form fields are allowed: R1 answers NEEDS_INFO
  }
  if (body.submitted_on === null) delete body.submitted_on; // required: let the API say so
  body.bills = [...document.querySelectorAll("#bills .bill")].map((item) => {
    const filename = $(".bill-filename", item).value.trim() || "bill.txt";
    return item.dataset.pdf
      ? { filename, pdf_base64: item.dataset.pdf }
      : { filename, raw_text: $(".bill-text", item).value };
  });
  return body;
}

function fillForm(submission) {
  const form = $("#claim-form");
  for (const field of FORM_FIELDS) form.elements[field].value = submission[field] ?? "";
  $("#bills").replaceChildren();
  submission.bills.forEach(addBill);
  showErrors(null);
}

function resetForm() {
  $("#claim-form").reset();
  $("#bills").replaceChildren();
  addBill();
  showErrors(null);
}

function showErrors(error) {
  const box = $("#form-errors");
  if (!error) { box.hidden = true; box.replaceChildren(); return; }
  const title = error instanceof ApiError
    ? `${error.status} ${error.body?.error ?? "error"}${error.requestId ? ` · request ${error.requestId}` : ""}`
    : `Could not reach the API: ${error.message}`;
  const detail = error.body?.detail;
  const items = Array.isArray(detail)
    ? detail.map((p) => el("li", {}, el("code", {}, p.loc ?? "body"), " ", p.message ?? JSON.stringify(p)))
    : detail ? [el("li", {}, String(detail))] : [];
  box.replaceChildren(el("strong", {}, title), items.length ? el("ul", {}, items) : "");
  box.hidden = false;
}

async function fileToBill(file) {
  const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
  if (!isPdf) return { filename: file.name, raw_text: await file.text() };
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return { filename: file.name, pdf_base64: btoa(binary) };
}

// ------------------------------------------------------------------ samples

async function loadSample(name) {
  if (!sampleCache.has(name)) {
    const response = await fetch(`/ui/samples/${name}`);
    if (!response.ok) throw new Error(`sample ${name}: HTTP ${response.status}`);
    sampleCache.set(name, await response.json());
  }
  return sampleCache.get(name);
}

// A contract sample (claim.schema.json) -> the POST /claims body a client would send.
function asSubmission(claim) {
  const body = Object.fromEntries(FORM_FIELDS.map((f) => [f, claim[f] ?? null]));
  body.bills = claim.bills.map((b) => ({ filename: b.source_file.split("/").pop(), raw_text: b.raw_text }));
  return body;
}

async function loadExpected() {
  const text = await (await fetch("/ui/samples/expected_decisions.csv")).text();
  const [header, ...rows] = text.trim().split(/\r?\n/);
  const cols = header.split(",");
  return Object.fromEntries(rows.map((row) => {
    const cells = row.split(",");
    const record = Object.fromEntries(cols.map((c, i) => [c, cells[i]]));
    return [record.claim_id, record];
  }));
}

// ------------------------------------------------------------------ rendering

function renderDecision({ decision, claim, requestId }) {
  $("#request-id").textContent = requestId ? `request ${requestId}` : "";
  const hits = decision.all_rule_hits?.length ? decision.all_rule_hits : ["R0"];
  const billRows = claim.bills.map((bill) => {
    const x = bill.extracted || {};
    const cells = BILL_COLUMNS.map(([key, , cls]) => {
      const value = x[key];
      const shown = value === null || value === undefined ? "–" : key === "amount" ? `₹${Number(value).toLocaleString("en-IN")}` : value;
      return el("td", { className: cls || "" }, shown);
    });
    const flags = bill.is_duplicate ? el("span", { className: "tag dup", title: `duplicate of ${bill.duplicate_of}` }, "duplicate") : "";
    return el("tr", {}, el("td", { className: "mono" }, bill.bill_id), cells, el("td", {}, flags));
  });

  $("#result").className = "result";
  $("#result").replaceChildren(
    el("div", { className: `verdict ${decision.decision}` },
      el("span", { className: "badge" }, decision.decision.replace("_", " ")),
      el("span", { className: "rule" }, ruleLabel(decision.rule_id))),
    el("p", { className: "reason" }, decision.reason),
    el("h3", {}, "Rules that fired"),
    el("ul", { className: `hits tone-${decision.decision}` },
      hits.map((id, i) => el("li", { className: i === 0 ? "top" : "", title: RULES[id] || "" }, id))),
    el("dl", { className: "meta" },
      el("dt", {}, "Claim"), el("dd", { className: "mono" }, decision.claim_id),
      el("dt", {}, "Employee"), el("dd", {}, claim.employee_id ?? "– (missing)"),
      el("dt", {}, "Model"), el("dd", { className: "mono" }, decision.model_version),
      el("dt", {}, "Decided at"), el("dd", {}, decision.decided_at ?? "–")),
    el("h3", {}, "Fields read from each bill"),
    el("div", { className: "table-wrap" },
      el("table", {},
        el("thead", {}, el("tr", {}, el("th", {}, "Bill"), BILL_COLUMNS.map(([, label]) => el("th", {}, label)), el("th", {}, ""))),
        el("tbody", {}, billRows))),
  );
}

function addToHistory(result) {
  const list = $("#history");
  if (list.querySelector(".muted")) list.replaceChildren();
  const { decision } = result;
  const button = el("button", { type: "button" },
    el("span", { className: "mono" }, decision.claim_id),
    el("span", { className: `tag ${decision.decision}` }, `${decision.decision} · ${decision.rule_id}`));
  button.addEventListener("click", () => renderDecision(result));
  list.prepend(el("li", {}, button));
}

// ------------------------------------------------------------------ actions

async function onSubmit(event) {
  event.preventDefault();
  const submit = $("#submit-claim");
  submit.disabled = true;
  showErrors(null);
  try {
    const result = await submitAndDecide(readForm());
    renderDecision(result);
    addToHistory(result);
  } catch (error) {
    showErrors(error);
  } finally {
    submit.disabled = false;
  }
}

async function runAllSamples() {
  const button = $("#run-samples");
  button.disabled = true;
  const table = $("#demo-table");
  const tbody = $("tbody", table);
  tbody.replaceChildren();
  table.hidden = false;
  const summary = $("#demo-summary");
  summary.hidden = false;
  summary.textContent = "Running…";
  try {
    const [expected, claims] = await Promise.all([loadExpected(), Promise.all(SAMPLES.map(loadSample))]);
    // Submission order, as the batch pipeline does: the earlier claim keeps the original bill.
    claims.sort((a, b) => (a.submitted_on + a.claim_id).localeCompare(b.submitted_on + b.claim_id));
    const created = [];
    for (const claim of claims) {
      const { data } = await api("POST", "/claims", asSubmission(claim));
      created.push({ sample: claim, claimId: data.claim_id });
    }
    let correct = 0;
    for (const { sample, claimId } of created) {
      const decided = await api("POST", `/claims/${claimId}/decide`);
      const view = await api("GET", `/claims/${claimId}`);
      const result = { decision: decided.data, claim: view.data.claim, requestId: decided.requestId };
      const want = expected[sample.claim_id];
      const ok = want && want.decision === result.decision.decision && want.rule_id === result.decision.rule_id;
      correct += ok ? 1 : 0;
      const show = el("button", { type: "button", className: "ghost" }, "View");
      show.addEventListener("click", () => renderDecision(result));
      tbody.append(el("tr", {},
        el("td", { className: "mono" }, sample.claim_id),
        el("td", { className: "mono" }, claimId),
        el("td", {}, want ? `${want.decision} · ${want.rule_id}` : "–"),
        el("td", { className: ok ? "pass" : "fail" }, `${ok ? "✓" : "✗"} ${result.decision.decision} · ${result.decision.rule_id}`),
        el("td", {}, result.decision.reason),
        el("td", {}, show)));
      addToHistory(result);
      if (created.at(-1).claimId === claimId) renderDecision(result);
    }
    const repeat = correct < created.length && tbody.textContent.includes("R5");
    summary.textContent = `${correct} / ${created.length} decisions and cited rules match expected_decisions.csv` +
      (repeat ? " · these bills were already submitted to this server, so R5 (duplicate) is the correct answer;" +
        " run `make db-reset` (or restart an in-memory API) for a clean run" : "");
    summary.className = `demo-summary ${correct === created.length ? "pass" : "fail"}`;
  } catch (error) {
    summary.textContent = error instanceof ApiError ? `API error ${error.status}: ${error.body?.error}` : `Failed: ${error.message}`;
    summary.className = "demo-summary fail";
  } finally {
    button.disabled = false;
    loadHealth();
  }
}

function init() {
  const select = $("#sample-select");
  SAMPLES.forEach((name) => {
    const label = name.replace(/^mock_(\d+)_/, "$1 · ").replace(/\.json$/, "").replaceAll("_", " ");
    select.append(el("option", { value: name }, label));
  });
  select.addEventListener("change", async () => {
    if (!select.value) return;
    try {
      fillForm(asSubmission(await loadSample(select.value)));
    } catch (error) {
      showErrors(error);
    }
    select.value = "";
  });
  $("#claim-form").addEventListener("submit", onSubmit);
  $("#add-bill").addEventListener("click", () => addBill());
  $("#clear-form").addEventListener("click", resetForm);
  $("#upload-bill").addEventListener("change", async (event) => {
    for (const file of event.target.files) addBill(await fileToBill(file));
    event.target.value = "";
  });
  $("#run-samples").addEventListener("click", runAllSamples);
  resetForm();
  loadStatus();
  setInterval(loadHealth, 60000); // keep the chip true while the page stays open
  // /ui/?demo runs every sample on load: handy for presenting, and for a headless smoke check.
  if (new URLSearchParams(location.search).has("demo")) runAllSamples();
}

init();
