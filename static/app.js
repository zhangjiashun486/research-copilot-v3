"use strict";

const find = (id) => document.getElementById(id);

const ui = {
  documents: find("document-list"),
  libraryNotice: find("library-notice"),
  seed: find("seed-demo"),
  reload: find("reload-library"),
  openImport: find("open-import"),
  importDialog: find("import-dialog"),
  importForm: find("import-form"),
  importFile: find("import-file"),
  importTitle: find("import-title"),
  importKey: find("import-key"),
  importVersion: find("import-version"),
  importStatus: find("import-status"),
  importSubmit: find("import-submit"),
  closeImport: find("close-import"),
  askForm: find("ask-form"),
  question: find("question"),
  mode: find("mode"),
  modeNote: find("mode-note"),
  modelIndicator: find("model-indicator"),
  scope: find("scope-value"),
  clearScope: find("clear-scope"),
  askSubmit: find("ask-submit"),
  answerHeading: find("answer-heading"),
  answerStatus: find("answer-status"),
  answer: find("answer-content"),
  passageDialog: find("passage-dialog"),
  passage: find("passage-content"),
};

const state = {
  documents: [],
  pinned: null,
  modelConfigured: false,
  answerPending: false,
  libraryMutation: false,
  libraryRequest: 0,
  passageRequest: 0,
  expanded: new Set(),
};

const defaultScope = "各文档的当前版本";

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function request(path, { method = "GET", data } = {}) {
  const options = { method, headers: { Accept: "application/json" } };
  if (data !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }

  const response = await fetch(path, options);
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`服务返回了无法读取的响应（${response.status}）。`);
  }

  if (!response.ok) {
    const detail = typeof payload?.detail === "string" ? payload.detail : "";
    throw new Error(detail || `请求失败（${response.status}）。`);
  }
  return payload;
}

function describeError(error) {
  return error instanceof TypeError ? "无法连接服务，请确认本地服务正在运行。" : error.message;
}

function libraryNotice(message, isError = false) {
  ui.libraryNotice.textContent = message;
  ui.libraryNotice.classList.toggle("is-error", isError);
}

function scopeLabel() {
  return state.pinned ? `${state.pinned.title} / ${state.pinned.version}` : defaultScope;
}

function renderScope() {
  ui.scope.textContent = scopeLabel();
  ui.clearScope.hidden = !state.pinned;
}

function setPinned(pinned) {
  state.pinned = pinned;
  renderScope();
  for (const button of ui.documents.querySelectorAll("[data-version-id]")) {
    const selected = pinned?.id === button.dataset.versionId;
    button.setAttribute("aria-pressed", String(selected));
    button.textContent = selected ? "已选" : "仅查此版";
    button.parentElement.classList.toggle("is-selected", selected);
  }
}

function renderLibrary() {
  const rows = state.documents.map((document) => {
    const row = element("details", "document-row");
    row.open = state.expanded.has(document.key);
    row.addEventListener("toggle", () => {
      if (row.open) state.expanded.add(document.key);
      else state.expanded.delete(document.key);
    });

    const summary = element("summary");
    summary.append(element("span", "document-title", document.title));
    const list = element("ul", "version-list");
    for (const version of document.versions) {
      const title = version.title || document.title;
      const entry = element("li", "version-row");
      const main = element("div", "version-main");
      const name = element("span", "version-name", version.version);
      if (version.active) name.append(element("span", "version-status", "当前"));
      const format = String(version.format).toUpperCase();
      const metadata = element("span", "version-meta", `${format} · ${version.passages} 段`);
      metadata.title = version.filename;
      main.append(name);
      if (title !== document.title) main.append(element("span", "version-meta", title));
      main.append(metadata);

      const select = element("button", "pin-button");
      select.type = "button";
      select.dataset.versionId = version.id;
      select.setAttribute("aria-label", `仅检索 ${title} 的 ${version.version} 版`);
      select.addEventListener("click", () => {
        const sameVersion = state.pinned?.id === version.id;
        setPinned(sameVersion ? null : { id: version.id, title, version: version.version });
      });
      entry.append(main, select);
      list.append(entry);
    }
    row.append(summary, element("p", "document-key", document.key), list);
    return row;
  });
  ui.documents.replaceChildren(...rows);
  setPinned(state.pinned);
}

function renderOverview(overview) {
  find("document-count").textContent = overview.documents;
  find("version-count").textContent = overview.versions;
  find("passage-count").textContent = overview.passages;
  state.modelConfigured = overview.modelConfigured;
  ui.modelIndicator.textContent = state.modelConfigured ? "Qwen 接口已配置" : "Qwen 接口待配置";
  ui.modelIndicator.classList.toggle("is-configured", state.modelConfigured);
  ui.mode.querySelector('option[value="model"]').disabled = !state.modelConfigured;
  if (!state.modelConfigured) ui.mode.value = "extract";
  renderModeNote();
}

function renderModeNote() {
  if (ui.mode.value === "model") {
    ui.modeNote.textContent = "Qwen 从检索结果中筛选摘录，系统逐条核对原文。";
  } else {
    ui.modeNote.textContent = state.modelConfigured
      ? "原文摘录可离线运行。"
      : "原文摘录可离线运行。配置本地 Qwen 接口后可切换回答方式。";
  }
}

async function refreshLibrary(message = "") {
  const requestId = ++state.libraryRequest;
  ui.reload.hidden = true;
  try {
    const [overview, documents] = await Promise.all([request("/api/overview"), request("/api/documents")]);
    if (requestId !== state.libraryRequest) return;

    if (state.documents.length === 0 && documents.length) state.expanded.add(documents[0].key);
    state.documents = documents;
    if (state.pinned && !documents.some((document) => document.versions.some((version) => version.id === state.pinned.id))) {
      state.pinned = null;
    }
    renderOverview(overview);
    renderLibrary();
    libraryNotice(message || (documents.length ? "" : "导入你的文档，或载入示例文档开始体验。"));
  } catch (error) {
    if (requestId !== state.libraryRequest) return;
    const prefix = message ? `${message} ` : "";
    libraryNotice(`${prefix}读取文档库失败。${describeError(error)}`, true);
    ui.reload.hidden = false;
    if (ui.modelIndicator.textContent === "正在检查本地模型") {
      ui.modelIndicator.textContent = "本地模型状态未知";
    }
  }
}

async function loadExamples() {
  try {
    const examples = await request("/api/examples");
    const buttons = examples.map(({ question }) => {
      const button = element("button", "example-question", question);
      button.type = "button";
      button.addEventListener("click", () => {
        ui.question.value = question;
        ui.question.focus();
      });
      return button;
    });
    find("example-questions").replaceChildren(...buttons);
    find("examples").hidden = buttons.length === 0;
  } catch {
    find("examples").hidden = true;
  }
}

function setLibraryMutation(pending) {
  state.libraryMutation = pending;
  ui.seed.disabled = pending;
  ui.openImport.disabled = pending;
  ui.reload.disabled = pending;
}

async function seedDemo() {
  if (state.libraryMutation) return;
  setLibraryMutation(true);
  ui.seed.textContent = "正在载入…";
  try {
    await request("/api/demo/seed", { method: "POST" });
    await Promise.all([refreshLibrary("示例文档已载入。"), loadExamples()]);
  } catch (error) {
    libraryNotice(describeError(error), true);
  } finally {
    ui.seed.textContent = "载入示例文档";
    setLibraryMutation(false);
  }
}

function openImport() {
  if (state.libraryMutation) return;
  ui.importForm.reset();
  ui.importStatus.textContent = "";
  ui.importStatus.classList.remove("is-error");
  ui.importDialog.showModal();
}

function fillFileFields() {
  const file = ui.importFile.files[0];
  if (!file) return;
  const stem = file.name.replace(/.[^.]+$/, "");
  if (!ui.importTitle.value.trim()) ui.importTitle.value = stem;
  if (!ui.importKey.value.trim()) {
    const slug = stem.normalize("NFKD").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    const suffix = () => Array.from(crypto.getRandomValues(new Uint8Array(5)), (byte) => byte.toString(16).padStart(2, "0")).join("");
    ui.importKey.value = slug.slice(0, 48).replace(/-$/, "") || `document-${suffix()}`;
  }
}

function readBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener("error", () => reject(new Error("读取文件失败，请重新选择文件。")));
    reader.addEventListener("load", () => resolve(String(reader.result).split(",", 2)[1]));
    reader.readAsDataURL(file);
  });
}

async function importDocument(event) {
  event.preventDefault();
  if (state.libraryMutation) return;

  const file = ui.importFile.files[0];
  const key = ui.importKey.value.trim();
  const title = ui.importTitle.value.trim();
  const version = ui.importVersion.value.trim();
  ui.importStatus.classList.add("is-error");
  if (!file || !/\.(md|txt|pdf)$/i.test(file.name) || file.size > 8 * 1024 * 1024 || file.size === 0) {
    ui.importStatus.textContent = "请选择大小在 1 字节至 8 MiB 之间的 Markdown、TXT 或 PDF 文件。";
    return;
  }
  if (!/^[a-z0-9][a-z0-9-]{0,47}$/.test(key)) {
    ui.importStatus.textContent = "文档标识需以小写字母或数字开头，可包含连字符，长度为 1 至 48 个字符。";
    return;
  }
  if (!title || Array.from(title).length > 120 || !version || Array.from(version).length > 40) {
    ui.importStatus.textContent = "文档名称须为 1 至 120 个字符，版本号须为 1 至 40 个字符。";
    return;
  }

  ui.importStatus.classList.remove("is-error");
  ui.importStatus.textContent = "正在读取并导入文档…";
  ui.importSubmit.disabled = true;
  ui.closeImport.disabled = true;
  setLibraryMutation(true);
  try {
    const dataBase64 = await readBase64(file);
    const result = await request("/api/documents", {
      method: "POST",
      data: { key, title, version, filename: file.name, dataBase64 },
    });
    state.expanded.add(key);
    ui.importDialog.close();
    const notice = result.reused ? `${title} 的 ${version} 版已在文档库中。` : `已导入 ${title} 的 ${version} 版。`;
    await refreshLibrary(notice);
  } catch (error) {
    ui.importStatus.classList.add("is-error");
    ui.importStatus.textContent = describeError(error);
  } finally {
    ui.importSubmit.disabled = false;
    ui.closeImport.disabled = false;
    setLibraryMutation(false);
  }
}

function answerStatus(stateName, label) {
  ui.answerStatus.hidden = false;
  ui.answerStatus.dataset.state = stateName;
  ui.answerStatus.textContent = label;
}

function sourceLabel(source) {
  return `${source.document} / ${source.version} / ${source.location}`;
}

function sourceButton(source, className, label) {
  const button = element("button", className, label);
  button.type = "button";
  button.title = sourceLabel(source);
  button.addEventListener("click", () => showPassage(source.id, source.quote));
  return button;
}

function renderAnswer(result, scope) {
  const labels = { answered: "已回答", insufficient: "证据不足", rejected: "未通过核验" };
  answerStatus(result.status, labels[result.status] || "检索完成");
  const method = result.mode === "model" ? (result.modelInvoked ? "Qwen 筛选" : "Qwen 未调用") : "原文摘录";
  const metadata = element("p", "result-meta", `问题：${result.question} ｜ 范围：${scope} ｜ ${method}`);
  ui.answer.replaceChildren(metadata);
  if (result.status === "answered") {
    const claims = element("ul", "claims");
    for (const claim of result.claims) {
      const row = element("li", "claim");
      const citations = element("div", "citations");
      for (const citation of claim.citations) {
        citations.append(sourceButton(citation, "citation", sourceLabel(citation)));
      }
      row.append(element("p", "", claim.text), citations);
      claims.append(row);
    }
    ui.answer.append(claims);
  } else {
    ui.answer.append(element("p", "result-note", result.reason || "当前检索范围内没有足够的原文证据。"));
  }

  if (result.evidence.length) {
    const evidence = element("ul", "evidence-list");
    for (const resultSource of result.evidence) {
      const row = element("li", "evidence-row");
      const snippet = resultSource.text.length > 220 ? `${resultSource.text.slice(0, 220)}…` : resultSource.text;
      row.append(sourceButton(resultSource, "source-button", sourceLabel(resultSource)), element("p", "", snippet));
      evidence.append(row);
    }
    ui.answer.append(element("h3", "", "检索到的段落"), evidence);
  }
}

async function ask(event) {
  event.preventDefault();
  if (state.answerPending) return;
  const question = ui.question.value.trim();
  if (!question) {
    ui.question.focus();
    return;
  }

  const mode = ui.mode.value;
  const scope = scopeLabel();
  const data = { question, mode };
  if (state.pinned) data.versionIds = [state.pinned.id];

  state.answerPending = true;
  ui.askSubmit.disabled = true;
  ui.askSubmit.textContent = "正在检索…";
  answerStatus("pending", mode === "model" ? "检索与核验中" : "检索中");
  ui.answer.setAttribute("aria-busy", "true");
  ui.answer.replaceChildren(element("p", "result-meta", `正在检索：${scope}`));
  try {
    const result = await request("/api/ask", { method: "POST", data });
    renderAnswer(result, scope);
  } catch (error) {
    answerStatus("error", "检索失败");
    ui.answer.replaceChildren(element("p", "result-note", describeError(error)));
  } finally {
    state.answerPending = false;
    ui.askSubmit.disabled = false;
    ui.askSubmit.textContent = "检索并回答";
    ui.answer.setAttribute("aria-busy", "false");
    if (document.activeElement === document.body || document.activeElement === ui.askSubmit) {
      ui.answerHeading.focus();
    }
  }
}

async function showPassage(id, quote) {
  const requestId = ++state.passageRequest;
  ui.passage.replaceChildren(element("p", "passage-meta", "正在读取原文…"));
  if (!ui.passageDialog.open) ui.passageDialog.showModal();

  try {
    const passage = await request(`/api/passages/${encodeURIComponent(id)}`);
    if (requestId !== state.passageRequest || !ui.passageDialog.open) return;
    const original = element("blockquote", "passage-text");
    const start = quote ? passage.text.indexOf(quote) : -1;
    if (start >= 0) {
      original.append(passage.text.slice(0, start), element("mark", "", quote), passage.text.slice(start + quote.length));
    } else {
      original.textContent = passage.text;
    }
    ui.passage.replaceChildren(
      element("p", "passage-meta", `${sourceLabel(passage)} ｜ ${passage.filename}`),
      original,
      element("p", "passage-hash", `文件 SHA-256：${passage.sha256}`),
    );
  } catch (error) {
    if (requestId === state.passageRequest && ui.passageDialog.open) {
      ui.passage.replaceChildren(element("p", "result-note", describeError(error)));
    }
  }
}

ui.reload.addEventListener("click", () => refreshLibrary());
ui.seed.addEventListener("click", seedDemo);
ui.openImport.addEventListener("click", openImport);
ui.closeImport.addEventListener("click", () => ui.importDialog.close());
ui.importDialog.addEventListener("cancel", (event) => {
  if (state.libraryMutation) event.preventDefault();
});
ui.importFile.addEventListener("change", fillFileFields);
ui.importForm.addEventListener("submit", importDocument);
ui.askForm.addEventListener("submit", ask);
ui.mode.addEventListener("change", renderModeNote);
ui.clearScope.addEventListener("click", () => {
  setPinned(null);
  ui.question.focus();
});

refreshLibrary();
loadExamples();
