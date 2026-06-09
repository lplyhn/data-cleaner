const fileInput = document.querySelector("#fileInput");
const dropZone = document.querySelector("#dropZone");
const filesList = document.querySelector("#files");
const fileCount = document.querySelector("#fileCount");
const clearFiles = document.querySelector("#clearFiles");
const clearPreview = document.querySelector("#clearPreview");
const previewMeta = document.querySelector("#previewMeta");
const previewBody = document.querySelector("#previewBody");
const processButton = document.querySelector("#processButton");
const resultsBody = document.querySelector("#results");
const message = document.querySelector("#message");
const downloadAll = document.querySelector("#downloadAll");
const doctorStatus = document.querySelector("#doctorStatus");
const workspaceView = document.querySelector("#workspaceView");
const aiConfigView = document.querySelector("#aiConfigView");
const workspaceTab = document.querySelector("#workspaceTab");
const aiConfigTab = document.querySelector("#aiConfigTab");
const activeModel = document.querySelector("#activeModel");
const activeBaseUrl = document.querySelector("#activeBaseUrl");
const activeApiMode = document.querySelector("#activeApiMode");
const apiKeyStatus = document.querySelector("#apiKeyStatus");
const apiKeySource = document.querySelector("#apiKeySource");
const configModelLabel = document.querySelector("#configModelLabel");
const configBaseUrlLabel = document.querySelector("#configBaseUrlLabel");
const configApiModeLabel = document.querySelector("#configApiModeLabel");
const settingsModel = document.querySelector("#settingsModel");
const settingsBaseUrl = document.querySelector("#settingsBaseUrl");
const settingsApiMode = document.querySelector("#settingsApiMode");
const settingsApiKey = document.querySelector("#settingsApiKey");
const clearApiKey = document.querySelector("#clearApiKey");
const saveAISettings = document.querySelector("#saveAISettings");
const settingsMessage = document.querySelector("#settingsMessage");

let selectedFiles = [];
let currentAIModel = "";
let currentBaseUrl = "";
let currentApiMode = "auto";
let previewObjectUrl = "";

async function loadDoctor() {
  try {
    const response = await fetch("/api/doctor");
    const data = await response.json();
    doctorStatus.textContent = data.openai_key ? "AI 已就绪" : "本地模式";
    doctorStatus.classList.add("ready");
  } catch {
    doctorStatus.textContent = "服务异常";
  }
}

async function loadSettings() {
  try {
    const response = await fetch("/api/settings");
    const data = await response.json();
    if (!response.ok || !data.ok) {
      throw new Error(data.error || "读取配置失败");
    }
    applySettings(data);
    settingsMessage.textContent = "配置会保存到本机，只在本地网站中使用。";
    settingsMessage.classList.remove("error");
  } catch (error) {
    settingsMessage.textContent = error.message;
    settingsMessage.classList.add("error");
  }
}

function applySettings(data) {
  currentAIModel = data.model || "";
  currentBaseUrl = data.base_url || "";
  currentApiMode = data.api_mode || "auto";
  activeModel.textContent = currentAIModel || "-";
  activeBaseUrl.textContent = currentBaseUrl || "-";
  activeApiMode.textContent = apiModeLabel(currentApiMode);
  settingsModel.value = currentAIModel;
  settingsBaseUrl.value = currentBaseUrl;
  settingsApiMode.value = currentApiMode;
  configModelLabel.textContent = currentAIModel || "-";
  configBaseUrlLabel.textContent = currentBaseUrl || "-";
  configApiModeLabel.textContent = apiModeLabel(currentApiMode);
  apiKeyStatus.textContent = data.api_key_configured ? data.masked_api_key || "已配置" : "未配置";
  apiKeySource.textContent = sourceLabel(data.api_key_source);
}

async function saveSettings() {
  saveAISettings.disabled = true;
  saveAISettings.textContent = "保存中";
  settingsMessage.textContent = "正在保存配置。";
  settingsMessage.classList.remove("error");

  try {
    const response = await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        model: settingsModel.value,
        base_url: settingsBaseUrl.value,
        api_mode: settingsApiMode.value,
        api_key: settingsApiKey.value,
        clear_api_key: clearApiKey.checked,
      }),
    });
    const data = await response.json();
    if (!response.ok || !data.ok) {
      throw new Error(data.error || "保存配置失败");
    }
    settingsApiKey.value = "";
    clearApiKey.checked = false;
    applySettings(data);
    loadDoctor();
    settingsMessage.textContent = "AI 配置已保存。";
  } catch (error) {
    settingsMessage.textContent = error.message;
    settingsMessage.classList.add("error");
  } finally {
    saveAISettings.disabled = false;
    saveAISettings.textContent = "保存配置";
  }
}

function sourceLabel(source) {
  if (source === "config") {
    return "本地配置";
  }
  if (source === "env") {
    return "环境变量";
  }
  return "未配置";
}

function apiModeLabel(mode) {
  if (mode === "responses") {
    return "Responses API";
  }
  if (mode === "chat_completions") {
    return "Chat Completions";
  }
  return "自动";
}

function setView(view) {
  const showConfig = view === "ai-config";
  workspaceView.classList.toggle("active", !showConfig);
  aiConfigView.classList.toggle("active", showConfig);
  workspaceTab.classList.toggle("active", !showConfig);
  aiConfigTab.classList.toggle("active", showConfig);
  if (showConfig) {
    loadSettings();
  }
}

function setFiles(files) {
  const incoming = Array.from(files).filter((file) => {
    const name = file.name.toLowerCase();
    return name.endsWith(".docx") || name.endsWith(".pdf") || name.endsWith(".pptx");
  });
  const known = new Set(selectedFiles.map((file) => `${file.name}:${file.size}`));
  for (const file of incoming) {
    const key = `${file.name}:${file.size}`;
    if (!known.has(key)) {
      selectedFiles.push(file);
      known.add(key);
    }
  }
  renderFiles();
}

function renderFiles() {
  filesList.innerHTML = "";
  fileCount.textContent = `${selectedFiles.length} 个文件`;
  if (!selectedFiles.length) {
    const empty = document.createElement("li");
    empty.textContent = "还没有导入 Word、PDF 或 PPT 文件";
    filesList.append(empty);
    clearPreviewPanel();
    return;
  }
  selectedFiles.forEach((file, index) => {
    const item = document.createElement("li");
    const name = document.createElement("span");
    const actions = document.createElement("div");
    const preview = document.createElement("button");
    const remove = document.createElement("button");
    name.textContent = file.name;
    actions.className = "file-actions";
    preview.type = "button";
    preview.className = "ghost-button";
    preview.textContent = "预览";
    preview.addEventListener("click", () => previewFile(index));
    remove.type = "button";
    remove.className = "ghost-button";
    remove.textContent = "移除";
    remove.addEventListener("click", () => {
      if (selectedFiles[index] === currentPreviewFile()) {
        clearPreviewPanel();
      }
      selectedFiles.splice(index, 1);
      renderFiles();
    });
    actions.append(preview, remove);
    item.append(name, actions);
    filesList.append(item);
  });
}

function currentPreviewFile() {
  return previewBody.dataset.fileIndex ? selectedFiles[Number(previewBody.dataset.fileIndex)] : null;
}

async function previewFile(index) {
  const file = selectedFiles[index];
  if (!file) {
    return;
  }

  previewBody.dataset.fileIndex = String(index);
  revokePreviewObjectUrl();
  previewMeta.textContent = `正在读取：${file.name}`;
  previewBody.innerHTML = '<div class="preview-empty">正在生成预览</div>';

  const lowerName = file.name.toLowerCase();
  if (lowerName.endsWith(".pdf")) {
    previewObjectUrl = URL.createObjectURL(file);
    previewBody.innerHTML = "";
    const frame = document.createElement("iframe");
    frame.className = "preview-frame";
    frame.title = `PDF 原文件预览：${file.name}`;
    frame.src = previewObjectUrl;
    previewBody.append(frame);
  }

  try {
    const data = new FormData();
    data.append("file", file);
    const response = await fetch("/api/preview", { method: "POST", body: data });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "预览失败");
    }
    if (payload.type === "pdf") {
      previewMeta.textContent = `${payload.input} / PDF / ${payload.pages || 0} 页 / ${payload.columns_detected || 1} 栏`;
      return;
    }
    previewMeta.textContent = payload.type === "pptx"
      ? `${payload.input} / PPT / ${payload.slides || 0} 页`
      : `${payload.input} / Word 原文`;
    previewBody.innerHTML = "";
    const text = document.createElement("pre");
    text.className = "preview-text";
    text.textContent = payload.text || "没有提取到文本。";
    previewBody.append(text);
  } catch (error) {
    previewMeta.textContent = error.message;
    if (!lowerName.endsWith(".pdf")) {
      previewBody.innerHTML = '<div class="preview-empty">预览失败</div>';
    }
  }
}

function clearPreviewPanel() {
  revokePreviewObjectUrl();
  delete previewBody.dataset.fileIndex;
  previewMeta.textContent = "选择文件后点击“预览”。";
  previewBody.innerHTML = '<div class="preview-empty">暂无预览</div>';
}

function revokePreviewObjectUrl() {
  if (previewObjectUrl) {
    URL.revokeObjectURL(previewObjectUrl);
    previewObjectUrl = "";
  }
}

function formDataFromState() {
  const data = new FormData();
  selectedFiles.forEach((file) => data.append("files", file));
  data.append("font", document.querySelector("#font").value);
  data.append("font_size", document.querySelector("#fontSize").value);
  data.append("line_spacing", document.querySelector("#lineSpacing").value);
  data.append("char_spacing", document.querySelector("#charSpacing").value);
  data.append("space_before", document.querySelector("#spaceBefore").value);
  data.append("space_after", document.querySelector("#spaceAfter").value);
  data.append("width", document.querySelector("#width").checked ? "half" : "keep");
  data.append("verify", document.querySelector("#verify").checked ? "true" : "false");
  data.append("ai", document.querySelector("#ai").checked ? "true" : "false");
  data.append("ocr", document.querySelector("#ocr").checked ? "true" : "false");
  data.append("model", currentAIModel);
  data.append("base_url", currentBaseUrl);
  data.append("api_mode", currentApiMode);
  return data;
}

async function processFiles() {
  if (!selectedFiles.length) {
    showMessage("请先导入 .docx、.pdf 或 .pptx 文件。", true);
    return;
  }

  processButton.disabled = true;
  processButton.textContent = "处理中";
  showMessage("正在统一格式、校对、转换并校验文本。");
  resultsBody.innerHTML = "";
  downloadAll.classList.add("disabled");

  try {
    const response = await fetch("/api/process", {
      method: "POST",
      body: formDataFromState(),
    });
    const data = await response.json();
    if (!response.ok || !data.ok) {
      throw new Error(data.error || "处理失败");
    }
    renderResults(data.results);
    downloadAll.href = data.archive;
    downloadAll.classList.remove("disabled");
    showMessage(`完成 ${data.results.length} 个文件，可导出 Markdown、Word 或整包 zip。`);
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    processButton.disabled = false;
    processButton.textContent = "开始清洗";
  }
}

function renderResults(results) {
  resultsBody.innerHTML = "";
  for (const result of results) {
    const row = document.createElement("tr");
    row.innerHTML = `
      <td>${escapeHtml(result.input)}</td>
      <td>${tag(result.ok ? "完成" : "失败", result.ok ? "ok" : "error")}</td>
      <td>${result.ok ? proofreadingCell(result) : "-"}</td>
      <td>${verificationCell(result)}</td>
      <td>${downloadCell(result)}</td>
    `;
    resultsBody.append(row);
  }
}

function proofreadingCell(result) {
  const changes = `${result.changes} 处`;
  const imageText = result.image_texts ? ` / 图片文字 ${result.image_texts} 段` : "";
  const images = result.images ? ` / 原图 ${result.images} 张` : "";
  if (result.type === "pdf") {
    return `${changes} / ${result.columns_detected || 1} 栏${imageText}${images}`;
  }
  if (result.type === "pptx") {
    return `${changes} / ${result.slides || 0} 页${imageText}${images}`;
  }
  return `${changes}${imageText}${images}`;
}

function tag(text, type) {
  return `<span class="tag ${type}">${escapeHtml(text)}</span>`;
}

function verificationCell(result) {
  if (!result.ok) {
    return `<span class="tag error">${escapeHtml(result.error || "处理失败")}</span>`;
  }
  if (result.verified === null) {
    return `<span class="tag">未校验</span>`;
  }
  return result.verified ? tag("一致", "ok") : tag(result.verification_message || "不一致", "error");
}

function downloadCell(result) {
  if (!result.ok) {
    return "-";
  }
  return `
    <div class="download-links">
      <a href="${result.downloads.markdown}" download>MD</a>
      ${result.downloads.docx ? `<a href="${result.downloads.docx}" download>Word</a>` : ""}
    </div>
  `;
}

function showMessage(text, isError = false) {
  message.textContent = text;
  message.classList.toggle("error", isError);
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

fileInput.addEventListener("change", () => setFiles(fileInput.files));
clearFiles.addEventListener("click", () => {
  selectedFiles = [];
  fileInput.value = "";
  clearPreviewPanel();
  renderFiles();
});
clearPreview.addEventListener("click", clearPreviewPanel);
processButton.addEventListener("click", processFiles);
saveAISettings.addEventListener("click", saveSettings);
workspaceTab.addEventListener("click", () => setView("workspace"));
aiConfigTab.addEventListener("click", () => setView("ai-config"));

for (const eventName of ["dragenter", "dragover"]) {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropZone.classList.add("dragging");
  });
}

for (const eventName of ["dragleave", "drop"]) {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropZone.classList.remove("dragging");
  });
}

dropZone.addEventListener("drop", (event) => {
  setFiles(event.dataTransfer.files);
});

renderFiles();
loadDoctor();
loadSettings();
