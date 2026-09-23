"use strict";

const state = {
  runId: null,
  run: null,
  polling: null,
  submittedQuestion: "",
};

const $ = (id) => document.getElementById(id);
const terminalStatuses = new Set(["completed", "partial", "failed", "cancelled"]);
const activeStatuses = new Set(["queued", "running", "waiting_user", "waiting_ingestion"]);

function errorMessage(payload, fallback) {
  return payload?.error?.message || payload?.detail || fallback;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(errorMessage(payload, `请求失败 (${response.status})`));
  return payload;
}

function clearNode(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function textElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = text;
  return element;
}

function setServiceState(kind, text) {
  const node = $("service-state");
  node.className = `service-state ${kind}`;
  $("service-state-text").textContent = text;
}

async function checkHealth() {
  try {
    await api("/health", { headers: {} });
    setServiceState("online", "服务在线");
  } catch (_) {
    setServiceState("offline", "服务离线");
  }
}

function selectedMode() {
  return document.querySelector('input[name="entry-mode"]:checked').value;
}

function updateMode() {
  const component = selectedMode() === "component_code";
  $("entry-label").textContent = component ? "12 位器件代码" : "Document ID";
  $("entry-value").placeholder = component ? "000000000000" : "legacy:...";
  $("file-name-group").classList.toggle("hidden", !component);
}

function statusLabel(status) {
  const labels = {
    queued: "排队中", running: "运行中", waiting_user: "等待选择",
    waiting_ingestion: "等待入库", completed: "已完成", partial: "部分完成",
    failed: "失败", cancelled: "已取消",
  };
  return labels[status] || status || "未运行";
}

function addMessage(role, text, details = null) {
  $("empty-state")?.remove();
  const wrapper = document.createElement("article");
  wrapper.className = `message ${role}`;
  wrapper.appendChild(textElement("div", "message-label", role === "user" ? "问题" : role === "system" ? "错误" : "Agent"));
  wrapper.appendChild(textElement("div", "message-body", text));
  if (details) wrapper.appendChild(details);
  $("messages").appendChild(wrapper);
  wrapper.scrollIntoView({ behavior: "smooth", block: "end" });
}

function buildAnswerDetails(answer) {
  const container = document.createElement("div");
  container.className = "answer-details";

  if (answer.parameter_values?.length) {
    const section = document.createElement("section");
    section.className = "detail-section";
    section.appendChild(textElement("h3", "", "参数"));
    const table = document.createElement("table");
    table.className = "parameter-table";
    const head = document.createElement("thead");
    const headRow = document.createElement("tr");
    ["名称", "值", "限定", "来源"].forEach((value) => headRow.appendChild(textElement("th", "", value)));
    head.appendChild(headRow);
    table.appendChild(head);
    const body = document.createElement("tbody");
    answer.parameter_values.forEach((item) => {
      const row = document.createElement("tr");
      const source = item.kind === "derived" ? item.calculation_id : (item.evidence_ids || []).join(", ");
      [item.name, `${item.value}${item.unit ? ` ${item.unit}` : ""}`, item.qualifier, source || "-"].forEach((value) => row.appendChild(textElement("td", "", value)));
      body.appendChild(row);
    });
    table.appendChild(body);
    section.appendChild(table);
    container.appendChild(section);
  }

  if (answer.evidence?.length) {
    const section = document.createElement("section");
    section.className = "detail-section";
    section.appendChild(textElement("h3", "", `证据 (${answer.evidence.length})`));
    const list = document.createElement("ul");
    answer.evidence.forEach((item) => {
      list.appendChild(textElement("li", "", `${item.chunk_id} · ${item.section_title || "未标注章节"}${item.page ? ` · p.${item.page}` : ""}`));
    });
    section.appendChild(list);
    container.appendChild(section);
  }

  if (answer.warnings?.length) {
    const section = document.createElement("section");
    section.className = "detail-section warning";
    section.appendChild(textElement("h3", "", "风险提示"));
    const list = document.createElement("ul");
    answer.warnings.forEach((item) => list.appendChild(textElement("li", "", item)));
    section.appendChild(list);
    container.appendChild(section);
  }
  return container;
}

function renderRun(run) {
  state.run = run;
  $("run-status").textContent = statusLabel(run.status);
  $("run-id").textContent = run.run_id || "-";
  $("tool-calls").textContent = String(run.tool_calls || 0);
  $("cancel-button").classList.toggle("hidden", !activeStatuses.has(run.status));
  $("send-button").disabled = activeStatuses.has(run.status);
  renderInterrupt(run);

  if (run.answer && !$("messages").dataset.answerRendered) {
    addMessage("agent", run.answer.conclusion, buildAnswerDetails(run.answer));
    $("messages").dataset.answerRendered = "true";
  } else if (run.error && !$("messages").dataset.errorRendered) {
    addMessage("system", `${run.error.code}: ${run.error.message}`);
    $("messages").dataset.errorRendered = "true";
  }
}

function renderInterrupt(run) {
  const panel = $("interrupt-panel");
  clearNode(panel);
  if (run.status !== "waiting_user" || !run.interrupt) {
    panel.classList.add("hidden");
    return;
  }
  panel.classList.remove("hidden");
  panel.appendChild(textElement("h3", "", "需要选择手册"));
  panel.appendChild(textElement("p", "", run.interrupt.message || "请选择一个候选文件"));
  const actions = document.createElement("div");
  actions.className = "interrupt-actions";
  const select = document.createElement("select");
  select.className = "interrupt-select";
  select.id = "candidate-select";
  (run.interrupt.candidates || []).forEach((candidate) => {
    const option = document.createElement("option");
    option.value = candidate.file_name;
    option.textContent = `${candidate.file_name} · ${candidate.brand_style || candidate.item_name || ""}`;
    select.appendChild(option);
  });
  const button = textElement("button", "primary-button", "继续运行");
  button.type = "button";
  button.addEventListener("click", resumeRun);
  actions.append(select, button);
  panel.appendChild(actions);
}

function eventDetail(event) {
  const payload = event.payload || {};
  return payload.node || payload.tool || payload.schema || payload.waiting_reason || payload.code || "";
}

async function loadEvents() {
  if (!state.runId) return;
  try {
    const payload = await api(`/v1/agent/runs/${encodeURIComponent(state.runId)}/events?cursor=0&limit=500`);
    const list = $("event-list");
    clearNode(list);
    if (!payload.events.length) {
      list.appendChild(textElement("p", "muted", "暂无运行事件"));
      return;
    }
    payload.events.forEach((event) => {
      const row = document.createElement("div");
      row.className = "event-row";
      row.appendChild(textElement("span", "event-time", new Date(event.created_at).toLocaleTimeString()));
      row.appendChild(textElement("span", "event-type", event.type));
      row.appendChild(textElement("span", "event-detail", eventDetail(event)));
      list.appendChild(row);
    });
  } catch (error) {
    $("event-list").replaceChildren(textElement("p", "muted", error.message));
  }
}

async function refreshRun() {
  if (!state.runId) return;
  try {
    const run = await api(`/v1/agent/runs/${encodeURIComponent(state.runId)}`);
    renderRun(run);
    await loadEvents();
    if (!terminalStatuses.has(run.status)) schedulePoll();
  } catch (error) {
    addMessage("system", error.message);
  }
}

function schedulePoll() {
  clearTimeout(state.polling);
  state.polling = setTimeout(refreshRun, 1200);
}

async function submitRun(event) {
  event.preventDefault();
  if (state.run && activeStatuses.has(state.run.status)) return;
  const question = $("question").value.trim();
  const entry = $("entry-value").value.trim();
  if (!question || !entry) {
    addMessage("system", "请填写文档入口和问题。");
    return;
  }
  const mode = selectedMode();
  const body = {
    question,
    client_request_id: `ui-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
    [mode]: entry,
  };
  if (mode === "component_code" && $("file-name").value.trim()) body.file_name = $("file-name").value.trim();
  $("send-button").disabled = true;
  clearTimeout(state.polling);
  clearNode($("messages"));
  delete $("messages").dataset.answerRendered;
  delete $("messages").dataset.errorRendered;
  addMessage("user", question);
  try {
    const run = await api("/v1/agent/runs", { method: "POST", body: JSON.stringify(body) });
    state.runId = run.run_id;
    state.submittedQuestion = question;
    renderRun(run);
    schedulePoll();
  } catch (error) {
    $("send-button").disabled = false;
    addMessage("system", error.message);
  }
}

async function resumeRun() {
  const select = $("candidate-select");
  if (!state.runId || !select?.value) return;
  try {
    const run = await api(`/v1/agent/runs/${encodeURIComponent(state.runId)}/messages`, {
      method: "POST",
      body: JSON.stringify({ selected_file_name: select.value }),
    });
    renderRun(run);
    schedulePoll();
  } catch (error) {
    addMessage("system", error.message);
  }
}

async function cancelRun() {
  if (!state.runId) return;
  try {
    const run = await api(`/v1/agent/runs/${encodeURIComponent(state.runId)}/cancel`, { method: "POST", body: "{}" });
    renderRun(run);
    await loadEvents();
  } catch (error) {
    addMessage("system", error.message);
  }
}

function switchView(view) {
  document.querySelectorAll(".tab").forEach((tab) => {
    const active = tab.dataset.view === view;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  $("answer-view").classList.toggle("active", view === "answer");
  $("events-view").classList.toggle("active", view === "events");
  if (view === "events") loadEvents();
}

function resetSession() {
  clearTimeout(state.polling);
  state.runId = null;
  state.run = null;
  state.submittedQuestion = "";
  $("run-status").textContent = "未运行";
  $("run-id").textContent = "-";
  $("tool-calls").textContent = "0";
  $("cancel-button").classList.add("hidden");
  $("interrupt-panel").classList.add("hidden");
  $("send-button").disabled = false;
  clearNode($("messages"));
  $("messages").appendChild(textElement("div", "empty-state", "等待测试问题"));
  clearNode($("event-list"));
  $("event-list").appendChild(textElement("p", "muted", "暂无运行事件"));
  $("question").focus();
}

document.querySelectorAll('input[name="entry-mode"]').forEach((input) => input.addEventListener("change", updateMode));
document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => switchView(tab.dataset.view)));
$("question-form").addEventListener("submit", submitRun);
$("cancel-button").addEventListener("click", cancelRun);
$("refresh-button").addEventListener("click", () => { refreshRun(); loadEvents(); });
$("reset-button").addEventListener("click", resetSession);
$("question").addEventListener("keydown", (event) => {
  if (event.ctrlKey && event.key === "Enter") $("question-form").requestSubmit();
});

updateMode();
checkHealth();
