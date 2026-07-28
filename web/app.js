const queryForm = document.querySelector("#queryForm");
const queryInput = document.querySelector("#queryInput");
const runButton = document.querySelector("#runButton");
const formStatus = document.querySelector("#formStatus");
const resultSection = document.querySelector("#resultSection");
const resultGrid = document.querySelector("#resultGrid");
const resultMeta = document.querySelector("#resultMeta");
const emptyState = document.querySelector("#emptyState");
const historyList = document.querySelector("#historyList");
const refreshHistoryButton = document.querySelector("#refreshHistory");
const serverStatus = document.querySelector("#serverStatus");

let traces = [];

const modeNames = {
  baseline: "Baseline Chatbot",
  react: "ReAct Agent",
  compare: "So sánh",
};

function selectedMode() {
  return document.querySelector('input[name="mode"]:checked').value;
}

function formatDate(isoDate) {
  return new Intl.DateTimeFormat("vi-VN", {
    dateStyle: "short",
    timeStyle: "medium",
  }).format(new Date(isoDate));
}

function setServerStatus(isOnline) {
  serverStatus.classList.toggle("online", isOnline);
  serverStatus.classList.toggle("offline", !isOnline);
  serverStatus.querySelector("span:last-child").textContent = isOnline
    ? "Server sẵn sàng"
    : "Mất kết nối";
}

function setFormStatus(message, isError = false) {
  formStatus.textContent = message;
  formStatus.classList.toggle("error", isError);
}

function createTextElement(tagName, className, text) {
  const element = document.createElement(tagName);
  if (className) {
    element.className = className;
  }
  element.textContent = text;
  return element;
}

function renderEvent(event) {
  const wrapper = document.createElement("article");
  wrapper.className = `trace-event ${event.type}`;
  wrapper.append(createTextElement("strong", "", `${event.sequence}. ${event.title}`));

  const isStructured = event.type === "action" || event.type === "observation";
  wrapper.append(createTextElement(isStructured ? "pre" : "p", "", event.content));
  return wrapper;
}

function renderResultCard(result) {
  const card = document.createElement("article");
  card.className = "result-card";

  const header = document.createElement("header");
  header.className = "result-card-header";
  header.append(
    createTextElement("h3", "", modeNames[result.mode]),
    createTextElement("span", "duration", `${result.duration_ms} ms`),
  );

  const answerBlock = document.createElement("div");
  answerBlock.className = "answer-block";
  answerBlock.append(
    createTextElement("h4", "", "Câu trả lời"),
    createTextElement("p", "", result.answer),
  );

  const traceBlock = document.createElement("div");
  traceBlock.className = "trace-block";
  traceBlock.append(createTextElement("h4", "", "Execution trace"));
  result.events.forEach((event) => traceBlock.append(renderEvent(event)));

  card.append(header, answerBlock, traceBlock);
  return card;
}

function renderTrace(trace) {
  emptyState.hidden = true;
  resultSection.hidden = false;
  resultGrid.replaceChildren();
  resultGrid.classList.toggle("single", trace.results.length === 1);
  resultMeta.textContent = `${formatDate(trace.created_at)} · ${trace.provider} · ${trace.model}`;
  trace.results.forEach((result) => resultGrid.append(renderResultCard(result)));
  resultSection.scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderHistory() {
  historyList.replaceChildren();
  if (!traces.length) {
    historyList.append(createTextElement("p", "muted", "Chưa có trace nào được lưu."));
    return;
  }

  traces.forEach((trace) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "history-item";
    button.append(
      createTextElement("strong", "", trace.query),
      createTextElement(
        "small",
        "",
        `${modeNames[trace.mode]} · ${formatDate(trace.created_at)}`,
      ),
    );
    button.addEventListener("click", () => renderTrace(trace));
    historyList.append(button);
  });
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error("Server trả về dữ liệu không hợp lệ.");
  }
  if (!response.ok) {
    throw new Error(payload.error || "Yêu cầu thất bại.");
  }
  return payload;
}

async function loadHistory() {
  refreshHistoryButton.disabled = true;
  try {
    traces = await fetchJson("/api/traces?limit=50");
    renderHistory();
    setServerStatus(true);
  } catch (error) {
    historyList.replaceChildren(createTextElement("p", "muted", error.message));
    setServerStatus(false);
  } finally {
    refreshHistoryButton.disabled = false;
  }
}

queryForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const query = queryInput.value.trim();
  if (!query) {
    setFormStatus("Vui lòng nhập câu hỏi.", true);
    queryInput.focus();
    return;
  }

  runButton.disabled = true;
  setFormStatus("Đang chạy mô hình và tạo trace…");
  try {
    const trace = await fetchJson("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, mode: selectedMode() }),
    });
    renderTrace(trace);
    traces = [trace, ...traces.filter((item) => item.id !== trace.id)];
    renderHistory();
    setFormStatus("Đã tạo và lưu trace thành công.");
    setServerStatus(true);
  } catch (error) {
    setFormStatus(error.message, true);
    setServerStatus(false);
  } finally {
    runButton.disabled = false;
  }
});

document.querySelectorAll(".sample-chip").forEach((button) => {
  button.addEventListener("click", () => {
    queryInput.value = button.dataset.query;
    queryInput.focus();
  });
});

refreshHistoryButton.addEventListener("click", loadHistory);

loadHistory();
