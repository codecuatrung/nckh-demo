/** Khung chat Trợ lý AI nổi (góc dưới phải) — kết nối /api/v1/ai/chat (Gemini + dự phòng nội bộ). */

import { apiGet, apiPost } from "/js/api.js";

const DEFAULT_SUGGESTIONS = [
  "Tóm tắt ngân sách dự trù kỳ này",
  "Lô nào có nguy cơ hết hạn cao nhất?",
  "So sánh phương án nhập hàng A, B, C",
  "Vật tư nào cần ưu tiên đặt hàng ngay?",
];

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatMessageHtml(text) {
  const escaped = escapeHtml(text);
  return escaped
    .split("\n")
    .map((line) => {
      const formatted = line
        .replace(/`([^`]+)`/g, '<code class="ai-inline-code">$1</code>')
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s.,;:)!?]|$)/g, "$1<em>$2</em>");
      if (/^\s*[-•*]\s+/.test(line)) {
        return `<div class="ai-bullet">${formatted.replace(/^\s*[-•*]\s+/, "")}</div>`;
      }
      if (!line.trim()) return '<div class="ai-spacer"></div>';
      return `<div class="ai-line">${formatted}</div>`;
    })
    .join("");
}

export function initAiChat({ getContext }) {
  if (document.getElementById("ai-chat-root")) return { refreshContext() {} };

  const root = document.createElement("div");
  root.id = "ai-chat-root";
  root.className = "ai-chat-root";
  root.innerHTML = `
    <button type="button" class="ai-chat-fab" id="ai-chat-fab" aria-label="Mở khung tra cứu nhanh" title="Tra cứu nhanh dữ liệu kho">
      <i class="bi bi-chat-left-text ai-chat-fab-icon"></i>
      <span class="ai-chat-fab-label d-none d-sm-inline">Tra cứu nhanh</span>
    </button>

    <section class="ai-chat-panel d-none" id="ai-chat-panel" role="dialog" aria-label="Tra cứu nhanh dữ liệu kho">
      <header class="ai-chat-header">
        <div class="d-flex align-items-center gap-2 min-w-0">
          <div class="ai-chat-avatar"><i class="bi bi-chat-left-text"></i></div>
          <div class="min-w-0">
            <div class="fw-bold small text-truncate">Tra cứu dữ liệu kho</div>
            <div class="ai-chat-mode" id="ai-chat-mode">
              <span class="ai-mode-dot" id="ai-mode-dot"></span>
              <span id="ai-mode-text">Đang kiểm tra…</span>
            </div>
          </div>
        </div>
        <div class="d-flex align-items-center gap-1">
          <button type="button" class="btn btn-sm ai-header-btn" id="ai-chat-clear" title="Làm mới hội thoại" aria-label="Làm mới hội thoại">
            <i class="bi bi-arrow-counterclockwise"></i>
          </button>
          <button type="button" class="btn btn-sm ai-header-btn" id="ai-chat-close" title="Thu gọn" aria-label="Đóng khung chat">
            <i class="bi bi-x-lg"></i>
          </button>
        </div>
      </header>

      <div class="ai-chat-context" id="ai-chat-context">
        <i class="bi bi-database"></i>
        <span class="text-truncate" id="ai-chat-context-text">Đang đồng bộ dữ liệu kho…</span>
      </div>

      <div class="ai-chat-messages" id="ai-chat-messages" aria-live="polite"></div>

      <div class="ai-chat-suggestions" id="ai-chat-suggestions"></div>

      <form class="ai-chat-form" id="ai-chat-form">
        <textarea
          class="form-control form-control-sm ai-chat-input"
          id="ai-chat-input"
          rows="1"
          maxlength="2000"
          placeholder="Hỏi về tồn kho, lô cận hạn, dự trù kinh phí…"
          aria-label="Nhập câu hỏi cho Trợ lý AI"
        ></textarea>
        <button type="submit" class="btn btn-primary btn-sm ai-chat-send" id="ai-chat-send" aria-label="Gửi câu hỏi">
          <i class="bi bi-send-fill"></i>
        </button>
      </form>
    </section>
  `;
  document.body.append(root);

  const fab = root.querySelector("#ai-chat-fab");
  const panel = root.querySelector("#ai-chat-panel");
  const closeBtn = root.querySelector("#ai-chat-close");
  const clearBtn = root.querySelector("#ai-chat-clear");
  const modeDot = root.querySelector("#ai-mode-dot");
  const modeText = root.querySelector("#ai-mode-text");
  const contextText = root.querySelector("#ai-chat-context-text");
  const messagesEl = root.querySelector("#ai-chat-messages");
  const suggestionsEl = root.querySelector("#ai-chat-suggestions");
  const form = root.querySelector("#ai-chat-form");
  const input = root.querySelector("#ai-chat-input");
  const sendBtn = root.querySelector("#ai-chat-send");

  let isOpen = false;
  let isBusy = false;
  let history = [];
  let currentSuggestions = [...DEFAULT_SUGGESTIONS];

  function updateModeBadge(mode, model) {
    if (mode === "gemini") {
      modeDot.className = "ai-mode-dot is-gemini";
      modeText.textContent = `Gemini (${model || "gemini-2.5-flash"})`;
    } else {
      modeDot.className = "ai-mode-dot is-local";
      modeText.textContent = "Chế độ nội bộ";
    }
  }

  function refreshContext() {
    const ctx = getContext();
    const parts = [ctx.datasetLabel || ctx.dataset || "Kho chuẩn"];
    if (ctx.selectedItem) parts.push(`Mã: ${ctx.selectedItem}`);
    contextText.textContent = `Ngữ cảnh: ${parts.join(" · ")}`;
  }

  function renderSuggestions(list) {
    currentSuggestions = Array.isArray(list) && list.length ? list : DEFAULT_SUGGESTIONS;
    suggestionsEl.replaceChildren();
    for (const prompt of currentSuggestions.slice(0, 4)) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ai-chip";
      btn.textContent = prompt;
      btn.disabled = isBusy;
      btn.addEventListener("click", () => sendMessage(prompt));
      suggestionsEl.append(btn);
    }
  }

  function appendMessage(role, text, note = "") {
    const wrapper = document.createElement("div");
    wrapper.className = `ai-msg ai-msg-${role}`;
    const bubble = document.createElement("div");
    bubble.className = "ai-msg-bubble";
    if (role === "assistant") {
      bubble.innerHTML = formatMessageHtml(text);
      if (note) {
        const noteEl = document.createElement("div");
        noteEl.className = "ai-msg-note";
        noteEl.textContent = note;
        bubble.append(noteEl);
      }
    } else {
      bubble.textContent = text;
    }
    wrapper.append(bubble);
    messagesEl.append(wrapper);
    messagesEl.scrollTop = messagesEl.scrollHeight;
    return wrapper;
  }

  function appendTyping() {
    const wrapper = document.createElement("div");
    wrapper.className = "ai-msg ai-msg-assistant";
    wrapper.innerHTML = `
      <div class="ai-msg-bubble ai-typing">
        <span></span><span></span><span></span>
        <span class="ai-typing-label">Đang phân tích dữ liệu kho…</span>
      </div>
    `;
    messagesEl.append(wrapper);
    messagesEl.scrollTop = messagesEl.scrollHeight;
    return wrapper;
  }

  function renderWelcome() {
    messagesEl.replaceChildren();
    history = [];
    appendMessage(
      "assistant",
      "Nhập câu hỏi về bộ dữ liệu đang mở (ví dụ: ngân sách dự trù, lô cận hạn/tồn dư, gợi ý nhập theo mã `VT01`) hoặc chọn nhanh bên dưới."
    );
    renderSuggestions(DEFAULT_SUGGESTIONS);
  }

  function setBusy(busy) {
    isBusy = busy;
    sendBtn.disabled = busy;
    input.disabled = busy;
    for (const chip of suggestionsEl.querySelectorAll(".ai-chip")) {
      chip.disabled = busy;
    }
  }

  async function sendMessage(rawText) {
    const text = String(rawText || "").trim();
    if (!text || isBusy) return;

    refreshContext();
    const ctx = getContext();

    appendMessage("user", text);
    input.value = "";
    input.style.height = "auto";
    setBusy(true);
    const typingEl = appendTyping();

    try {
      const response = await apiPost("ai/chat", {
        message: text,
        dataset: ctx.dataset || "demo",
        selectedItem: ctx.selectedItem || null,
        currentRoute: ctx.currentRoute || null,
        configurations: ctx.configurations || {},
        history: history.slice(-8),
      });
      typingEl.remove();
      updateModeBadge(response.mode, response.model);
      appendMessage("assistant", response.reply, response.fallbackReason || "");
      history.push({ role: "user", text });
      history.push({ role: "assistant", text: response.reply });
      if (history.length > 12) history = history.slice(-12);
      renderSuggestions(response.suggestions);
    } catch (err) {
      typingEl.remove();
      appendMessage(
        "assistant",
        `Chưa xử lý được câu hỏi lúc này: **${err.message || "Lỗi kết nối máy chủ"}**. Bạn hãy thử lại nhé.`
      );
    } finally {
      setBusy(false);
      if (isOpen) input.focus();
    }
  }

  let closeTimer = 0;
  function toggle(forceState) {
    const next = typeof forceState === "boolean" ? forceState : !isOpen;
    if (next === isOpen) return;
    isOpen = next;
    if (closeTimer) {
      clearTimeout(closeTimer);
      closeTimer = 0;
    }
    const reduced = Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
    if (isOpen) {
      panel.classList.remove("d-none", "is-closing");
      fab.classList.add("is-open");
      refreshContext();
      if (!messagesEl.childElementCount) renderWelcome();
      setTimeout(() => input.focus(), 60);
    } else if (reduced) {
      panel.classList.add("d-none");
      panel.classList.remove("is-closing");
      fab.classList.remove("is-open");
    } else {
      panel.classList.add("is-closing");
      fab.classList.remove("is-open");
      closeTimer = setTimeout(() => {
        panel.classList.add("d-none");
        panel.classList.remove("is-closing");
        closeTimer = 0;
      }, 170);
    }
  }

  fab.addEventListener("click", () => toggle());
  closeBtn.addEventListener("click", () => toggle(false));
  clearBtn.addEventListener("click", () => {
    renderWelcome();
    input.focus();
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage(input.value);
  });

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage(input.value);
    } else if (e.key === "Escape") {
      toggle(false);
    }
  });

  input.addEventListener("input", () => {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 96) + "px";
  });

  apiGet("ai/status")
    .then((res) => updateModeBadge(res?.mode, res?.model))
    .catch(() => updateModeBadge("local", "local-rules"));

  refreshContext();
  return { refreshContext };
}
