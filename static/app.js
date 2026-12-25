"use strict";

const find = (id) => document.getElementById(id);

const ui = {
  documents: find("document-list"),
  libraryNotice: find("library-notice"),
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
  conversationSelect: find("conversation-select"),
  newConversation: find("new-conversation"),
  conversationNote: find("conversation-note"),
  mode: find("mode"),
  modeNote: find("mode-note"),
  modelIndicator: find("model-indicator"),
  scope: find("scope-value"),
  clearScope: find("clear-scope"),
  askSubmit: find("ask-submit"),
  answerHeading: find("answer-heading"),
  answerStatus: find("answer-status"),
  answer: find("answer-content"),
  pageTitle: find("page-title"),
  shelf: find("demo-shelf"),
  demoArticles: find("demo-articles"),
  demoIntro: find("demo-intro"),
  demoProvenance: find("demo-provenance"),
  passageDialog: find("passage-dialog"),
  passage: find("passage-content"),
};

const state = {
  documents: [],
  pinned: null,
  modelConfigured: false,
  cloudConfigured: false,
  modeChosen: false,
  answerPending: false,
  libraryMutation: false,
  libraryRequest: 0,
  passageRequest: 0,
  conversations: [],
  conversationId: null,
  conversationDetail: null,
  conversationRequest: 0,
  conversationPending: false,
  expanded: new Set(),
};

const defaultScope = "自动（默认当前版）";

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

function scopeForVersion(versionId) {
  for (const document of state.documents) {
    for (const version of document.versions) {
      if (version.id === versionId) return `${version.title || document.title} / ${version.version}`;
    }
  }
  return versionId ? "已绑定的文档版本" : defaultScope;
}

function renderScope() {
  ui.scope.textContent = scopeLabel();
  ui.clearScope.hidden = !state.pinned;
}

function renderConversationNote() {
  if (state.conversationId && !state.conversationDetail) {
    ui.conversationNote.classList.remove("is-error");
    ui.conversationNote.textContent = "正在读取对话记录…";
    return;
  }
  const detail = state.conversationDetail;
  if (!detail) {
    ui.conversationNote.classList.remove("is-error");
    ui.conversationNote.textContent = "在同一对话里可以追问；有证据的首轮回答会把对话绑定到它的文档版本。";
    return;
  }
  if (!detail.versionId) {
    ui.conversationNote.classList.remove("is-error");
    ui.conversationNote.textContent = detail.turns.length
      ? "这个对话还没有绑定版本；下一条有证据的回答会绑定当前范围。"
      : "这是新对话；首次有证据的回答会绑定当前范围，之后可以继续追问。";
    return;
  }
  const label = scopeForVersion(detail.versionId);
  const conflict = Boolean(state.pinned && state.pinned.id !== detail.versionId);
  ui.conversationNote.classList.toggle("is-error", conflict);
  ui.conversationNote.textContent = conflict
    ? `此对话绑定 ${label}；当前固定了另一个版本，请点“新对话”或清除固定范围后再追问。`
    : `此对话绑定 ${label}；追问沿用这个版本。`;
}

function renderConversations() {
  const placeholder = element("option", "", "新对话（首次提问后保存）");
  placeholder.value = "";
  const options = state.conversations.map((conversation) => {
    const option = element("option", "", `${conversation.title} · ${conversation.turnCount} 轮`);
    option.value = conversation.id;
    return option;
  });
  ui.conversationSelect.replaceChildren(placeholder, ...options);
  ui.conversationSelect.value = state.conversationId || "";
  renderConversationNote();
}

function syncConversationControls() {
  const busy = state.answerPending || state.conversationPending;
  ui.conversationSelect.disabled = busy;
  ui.newConversation.disabled = busy;
  ui.askSubmit.disabled = busy;
}

function rememberConversation(detail) {
  state.conversationDetail = detail;
  const summary = {
    id: detail.id,
    title: detail.title,
    versionId: detail.versionId || null,
    createdAt: detail.createdAt,
    updatedAt: detail.updatedAt,
    turnCount: detail.turns.length,
  };
  state.conversations = [summary, ...state.conversations.filter((conversation) => conversation.id !== detail.id)];
  state.conversations.sort((left, right) => String(right.updatedAt).localeCompare(String(left.updatedAt)));
  renderConversations();
}

function setPinned(pinned) {
  state.pinned = pinned;
  renderScope();
  for (const button of ui.documents.querySelectorAll("[data-version-id]")) {
    const selected = pinned?.id === button.dataset.versionId;
    button.setAttribute("aria-pressed", String(selected));
    button.textContent = selected ? "已选" : "仅查此版";
    button.parentElement.classList.toggle("is-selected", selected);
    if (selected) {
      const row = button.closest("details.document-row");
      if (row) row.open = true;
    }
  }
  renderConversationNote();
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

const cloudModes = {
  summary: "全文总结",
  synthesis: "多段综合",
  explain: "通俗解释",
};

function renderOverview(overview) {
  find("document-count").textContent = overview.documents;
  find("version-count").textContent = overview.versions;
  find("passage-count").textContent = overview.passages;
  state.modelConfigured = overview.modelConfigured;
  state.cloudConfigured = Boolean(overview.cloudConfigured);
  ui.modelIndicator.textContent = state.modelConfigured ? "离线摘录 · 本地模型可选" : "离线摘录";
  ui.modelIndicator.classList.toggle("is-configured", state.modelConfigured || overview.cloudConfigured);
  ui.mode.querySelector('option[value="model"]').disabled = !state.modelConfigured;
  for (const mode of Object.keys(cloudModes)) {
    ui.mode.querySelector('option[value="' + mode + '"]').disabled = !overview.cloudConfigured;
  }
  if (overview.cloudConfigured && state.modelConfigured) ui.modelIndicator.textContent = "离线默认 · 本地模型 / DeepSeek 可选";
  else if (overview.cloudConfigured) ui.modelIndicator.textContent = "离线默认 · DeepSeek 可选";
  // A configured key is not consent to upload a document. Keep the local extract
  // mode until the reader deliberately chooses a cloud mode in this browser.
  if (!state.modeChosen) ui.mode.value = "extract";
  if (ui.mode.selectedOptions[0].disabled) ui.mode.value = "extract";
  renderModeNote();
}

function renderModeNote() {
  const mode = ui.mode.value;
  ui.question.required = mode !== "summary";
  ui.question.placeholder = mode === "summary" ? "可留空，或指定总结重点，例如实验方法、结果和局限。" : "输入关于文章的问题，可指定文档名称和版本。";
  if (cloudModes[mode]) {
    ui.modeNote.textContent = "你已手动选择云端生成：点击提交后，才会把问题、所选版本的原文段落和本对话最近记录发送到 DeepSeek 官方 API。点击引文可核实 AI 生成的结论。";
  } else if (mode === "model") {
    ui.modeNote.textContent = "本地模型从检索结果中筛选摘录，系统逐条核对原文。";
  } else if (state.cloudConfigured) {
    ui.modeNote.textContent = "默认只在本机检索与摘录，不调用云端模型、不发送文档内容。只有手动切换到 DeepSeek 云端方式并提交，才会发送所选版本的原文段落和本对话最近记录。";
  } else if (state.modelConfigured) {
    ui.modeNote.textContent = "默认只在本机检索与摘录，不调用云端模型；也可手动切换到本地模型选段。";
  } else {
    ui.modeNote.textContent = "默认只在本机检索与摘录，不调用云端模型、不发送文档内容。配置本地模型接口或 DeepSeek 官方密钥后可按需切换。";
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
    ui.openImport.hidden = overview.articleDemo;
    if (overview.articleDemo) {
      ui.pageTitle.textContent = "公开论文试读";
      document.title = "Research Agent V3 · 公开论文试读";
      find("reading-guide").textContent = "试读真实 arXiv 公开论文的早期版与较新版：先确认页码范围，固定版本提问，再点引文核对原文。";
      libraryNotice("公开试读使用临时库，只载入清单列出的选读页码；不写入个人文档库，重启后清空。");
      await loadDemo(requestId);
    } else {
      ui.pageTitle.textContent = "本地文档问答";
      document.title = "Research Agent V3 · 本地文档问答";
      find("reading-guide").textContent = "导入文章或技术文档，提问后点击引文，核对原文和版本。";
      ui.shelf.hidden = true;
      find("examples").hidden = true;
      libraryNotice(message || (documents.length ? "" : "导入一篇 Markdown、TXT 或文字型 PDF 后即可提问。"));
    }
  } catch (error) {
    if (requestId !== state.libraryRequest) return;
    const prefix = message ? `${message} ` : "";
    libraryNotice(`${prefix}读取文档库失败。${describeError(error)}`, true);
    ui.reload.hidden = false;
    if (ui.modelIndicator.textContent === "正在检查模型配置") {
      ui.modelIndicator.textContent = "模型配置状态未知";
    }
  }
}

function httpsLink(url, text) {
  let safe = null;
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "https:") safe = parsed.href;
  } catch {
    safe = null;
  }
  if (!safe) return element("span", "source-link", text);
  const link = element("a", "source-link", text);
  link.href = safe;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function arxivLabel(sourceUrl) {
  const match = /arxiv\.org\/(?:abs|pdf)\/([^/?#]+)/i.exec(String(sourceUrl || ""));
  return match ? `arXiv:${match[1]}` : "来源页";
}

function renderDemo(info) {
  if (!Array.isArray(info.articles) || !info.articles.length) {
    throw new Error("来源清单为空。");
  }
  ui.demoIntro.textContent = info.description || "";
  const cards = info.articles.map((article) => {
    const card = element("article", "demo-article");
    card.append(
      element("h3", "demo-article-title", article.title),
      element("p", "demo-authors", `作者：${(article.authors || []).join("，")}`),
    );
    for (const version of article.versions || []) {
      const row = element("div", "source-version");
      const head = element("div", "source-version-head");
      const name = element("strong", "source-version-name", version.version);
      if (version.active) name.append(element("span", "sr-only", "（当前默认版）"));
      const source = httpsLink(version.sourceUrl, `${arxivLabel(version.sourceUrl)} ↗`);
      source.title = "在新窗口打开 arXiv 来源页";
      head.append(name, source);
      if (version.pdfUrl) {
        const pdf = httpsLink(version.pdfUrl, "PDF ↗");
        pdf.title = "在新窗口打开原版 PDF";
        head.append(pdf);
      }
      head.append(element(
        "span",
        "source-pages",
        `选读 ${version.selectedPagesLabel}（${version.selectedPages.length}/${version.pageCount} 页）`,
      ));
      const dates = element("p", "source-meta", `首次提交 ${version.firstSubmitted} · 本版 ${version.versionDate}`);
      const license = element("p", "source-meta");
      license.append("许可：", httpsLink(version.licenseUrl, version.license));
      row.append(
        head,
        element("p", "source-meta", `已索引 ${version.passageCount} 段，引文保留原 PDF 页码`),
        dates,
        license,
      );
      card.append(row);
    }
    return card;
  });
  ui.demoArticles.replaceChildren(...cards);
  ui.demoProvenance.textContent = info.provenance || "";
  renderDemoExamples(info.examples || []);
  ui.shelf.hidden = false;
  ui.reload.hidden = false;
}

function renderDemoExamples(examples) {
  const buttons = examples.filter((example) => example.question && example.versionId).map((example) => {
    const button = element("button", "example-question");
    button.type = "button";
    button.title = `固定到 ${example.documentTitle} / ${example.version}，仅检索${example.selectedPagesLabel || "该版本选页"}`;
    button.setAttribute("aria-label", `用 ${example.version} 版试问：${example.question}`);
    button.append(
      element("span", "example-version", example.version),
      element("span", "example-text", example.question),
    );
    button.addEventListener("click", () => {
      setPinned({ id: example.versionId, title: example.documentTitle, version: example.version });
      ui.question.value = example.question;
      ui.question.focus();
    });
    return button;
  });
  find("example-questions").replaceChildren(...buttons);
  find("examples").hidden = buttons.length === 0;
}

async function loadDemo(requestId) {
  ui.reload.hidden = true;
  try {
    const info = await request("/api/demo");
    if (requestId !== state.libraryRequest) return;
    renderDemo(info);
  } catch (error) {
    if (requestId !== state.libraryRequest) return;
    ui.shelf.hidden = true;
    find("examples").hidden = true;
    libraryNotice(`公开来源清单读取失败。${describeError(error)}`, true);
    ui.reload.hidden = false;
  }
}

function setLibraryMutation(pending) {
  state.libraryMutation = pending;
  ui.openImport.disabled = pending;
  ui.reload.disabled = pending;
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

const answerLabels = { answered: "已回答", insufficient: "证据不足", rejected: "未通过核验" };

function statusBadge(result) {
  const badge = element("span", "answer-status", answerLabels[result.status] || "检索完成");
  badge.dataset.state = result.status;
  return badge;
}

function answerMethod(result) {
  let method = "原文摘录";
  if (result.mode !== "extract") {
    const label = cloudModes[result.mode] ? "DeepSeek · " + cloudModes[result.mode] : "本地模型选段";
    method = result.modelInvoked ? label : "未调用模型";
  }
  return method;
}

function answerBody(result, scope) {
  const body = document.createDocumentFragment();
  const metadata = element("p", "result-meta", `问题：${result.question} ｜ 范围：${scope} ｜ ${answerMethod(result)}`);
  body.append(metadata);
  if (result.status === "answered") {
    if (cloudModes[result.mode]) {
      body.append(element("p", "result-note", result.reason));
    }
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
    body.append(claims);
  } else {
    body.append(element("p", "result-note", result.reason || "当前检索范围内没有足够的原文证据。"));
  }

  if (result.evidence.length) {
    const evidence = element("ul", "evidence-list");
    for (const resultSource of result.evidence) {
      const row = element("li", "evidence-row");
      const snippet = resultSource.text.length > 220 ? `${resultSource.text.slice(0, 220)}…` : resultSource.text;
      row.append(sourceButton(resultSource, "source-button", sourceLabel(resultSource)), element("p", "", snippet));
      evidence.append(row);
    }
    body.append(element("h3", "", "检索到的段落"), evidence);
  }
  return body;
}

function renderAnswer(result, scope) {
  answerStatus(result.status, answerLabels[result.status] || "检索完成");
  ui.answer.replaceChildren(answerBody(result, scope));
}

function renderTranscript(detail) {
  const turns = detail.turns || [];
  if (!turns.length) {
    ui.answer.replaceChildren(element("p", "result-note", "这是新对话。输入问题开始第一轮；有证据的回答会绑定所查版本。"));
    return;
  }
  const scope = scopeForVersion(detail.versionId);
  const list = element("ol", "conversation-turns");
  turns.forEach((turn, index) => {
    const item = element("li", "conversation-turn");
    const heading = element("div", "turn-head");
    heading.append(element("h3", "", `第 ${index + 1} 轮`), statusBadge(turn.result));
    item.append(heading, answerBody(turn.result, scope));
    list.append(item);
  });
  ui.answer.replaceChildren(list);
}

async function loadConversations() {
  try {
    const conversations = await request("/api/conversations");
    if (!Array.isArray(conversations)) return;
    state.conversations = conversations;
    renderConversations();
  } catch {
    // The welcome screen remains usable even if saved conversations cannot be listed right now.
  }
}

function createConversation() {
  const data = state.pinned ? { versionId: state.pinned.id } : {};
  return request("/api/conversations", { method: "POST", data });
}

async function selectConversation(conversationId) {
  if (state.answerPending || state.conversationPending) {
    ui.conversationSelect.value = state.conversationId || "";
    return;
  }
  const requestId = ++state.conversationRequest;
  state.conversationId = conversationId || null;
  state.conversationDetail = null;
  ui.answerStatus.hidden = true;
  if (!conversationId) {
    renderConversations();
    ui.answer.replaceChildren(element("p", "result-note", "选择一段历史对话即可查看并继续追问；也可以直接输入新问题，首次提问后会自动保存对话。"));
    return;
  }

  state.conversationPending = true;
  syncConversationControls();
  renderConversations();
  ui.answer.replaceChildren(element("p", "result-meta", "正在读取对话记录…"));
  try {
    const detail = await request(`/api/conversations/${encodeURIComponent(conversationId)}`);
    if (requestId !== state.conversationRequest) return;
    rememberConversation(detail);
    renderTranscript(detail);
  } catch (error) {
    if (requestId !== state.conversationRequest) return;
    state.conversationId = null;
    state.conversationDetail = null;
    renderConversations();
    ui.answer.replaceChildren(element("p", "result-note", describeError(error)));
  } finally {
    if (requestId === state.conversationRequest) {
      state.conversationPending = false;
      syncConversationControls();
    }
  }
}

async function newConversation() {
  if (state.answerPending || state.conversationPending) return;
  if (!state.conversationId) {
    ui.question.focus();
    return;
  }
  state.conversationPending = true;
  syncConversationControls();
  try {
    const detail = await createConversation();
    state.conversationId = detail.id;
    rememberConversation(detail);
    ui.answerStatus.hidden = true;
    renderTranscript(detail);
    ui.question.focus();
  } catch (error) {
    const notice = element("p", "result-note", `新建对话失败：${describeError(error)}`);
    if (state.conversationDetail) ui.answer.prepend(notice);
    else ui.answer.replaceChildren(notice);
  } finally {
    state.conversationPending = false;
    syncConversationControls();
  }
}

async function ask(event) {
  event.preventDefault();
  if (state.answerPending || state.conversationPending) return;
  const question = ui.question.value.trim() || (ui.mode.value === "summary" ? "请总结全文" : "");
  if (!question) {
    ui.question.focus();
    return;
  }

  const mode = ui.mode.value;
  const scope = state.conversationDetail?.versionId ? scopeForVersion(state.conversationDetail.versionId) : scopeLabel();
  const data = { question, mode };
  if (state.pinned) data.versionIds = [state.pinned.id];

  state.answerPending = true;
  syncConversationControls();
  ui.askSubmit.textContent = "正在检索…";
  answerStatus("pending", cloudModes[mode] ? "生成与核对引用中" : "检索中");
  ui.answer.setAttribute("aria-busy", "true");
  if (state.conversationDetail?.turns?.length) renderTranscript(state.conversationDetail);
  else ui.answer.replaceChildren(element("p", "result-meta", `正在检索：${scope}`));
  try {
    let conversationId = state.conversationId;
    if (!conversationId) {
      const created = await createConversation();
      conversationId = created.id;
      state.conversationId = conversationId;
      rememberConversation(created);
    }
    data.conversationId = conversationId;
    const result = await request("/api/ask", { method: "POST", data });
    if (result.conversationId) {
      const detail = await request(`/api/conversations/${encodeURIComponent(result.conversationId)}`);
      rememberConversation(detail);
      ui.answerStatus.hidden = true;
      renderTranscript(detail);
    } else {
      renderAnswer(result, scope);
    }
  } catch (error) {
    answerStatus("error", "检索失败");
    const notice = element("p", "result-note", describeError(error));
    if (state.conversationDetail) {
      renderTranscript(state.conversationDetail);
      ui.answer.prepend(notice);
    } else {
      ui.answer.replaceChildren(notice);
    }
  } finally {
    state.answerPending = false;
    syncConversationControls();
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
ui.openImport.addEventListener("click", openImport);
ui.closeImport.addEventListener("click", () => ui.importDialog.close());
ui.importDialog.addEventListener("cancel", (event) => {
  if (state.libraryMutation) event.preventDefault();
});
ui.importFile.addEventListener("change", fillFileFields);
ui.importForm.addEventListener("submit", importDocument);
ui.askForm.addEventListener("submit", ask);
ui.mode.addEventListener("change", () => {
  state.modeChosen = true;
  renderModeNote();
});
ui.conversationSelect.addEventListener("change", () => selectConversation(ui.conversationSelect.value));
ui.newConversation.addEventListener("click", newConversation);
ui.clearScope.addEventListener("click", () => {
  setPinned(null);
  ui.question.focus();
});

refreshLibrary();
loadConversations();
