/** Tiện ích dựng DOM an toàn, định dạng số/ngày/tiền tệ, bảng CoreProject, CSV & toast. */

const numberFmt = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const dateTimeFmt = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

export const format = (v) => (v == null ? "—" : numberFmt.format(v));
export const money = (v) => (v == null ? "—" : `${format(v)} ₫`);
export const formatDate = (v) => (v ? String(v).split("-").reverse().join("/") : "—");
export const formatDateTime = (v) => {
  if (!v) return "—";
  const iso = String(v).endsWith("Z") || String(v).includes("+") ? v : v.replace(" ", "T") + "Z";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(v) : dateTimeFmt.format(d);
};

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === "className") node.className = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2).toLowerCase(), v);
    else node.setAttribute(k, v === true ? "" : String(v));
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child);
  }
  return node;
}

export function icon(name, extra = "") {
  return el("i", { className: `bi ${name}${extra ? " " + extra : ""}`, "aria-hidden": "true" });
}

export function badge(text, variant = "secondary") {
  return el("span", { className: `badge text-bg-${variant}` }, text);
}

export function statTile({ label, value, iconName, iconBg = "bg-primary-subtle text-primary", sub = "" }) {
  return el(
    "div",
    { className: "lm-stat" },
    el("div", { className: `lm-stat-icon ${iconBg}` }, icon(iconName)),
    el(
      "div",
      { className: "min-w-0" },
      el("div", { className: "lm-stat-value lm-stat-value-enter text-truncate" }, String(value)),
      el("div", { className: "lm-stat-label" }, label),
      sub ? el("div", { className: "text-muted", style: "font-size:0.72rem" }, sub) : null
    )
  );
}

export function card({ title, subtitle = "", actions = null, body, footer = null, className = "" }) {
  const header = title
    ? el(
        "div",
        { className: "card-header d-flex flex-wrap align-items-center justify-content-between gap-2 py-2" },
        el(
          "div",
          {},
          el("h2", { className: "h6 mb-0 fw-semibold" }, title),
          subtitle ? el("div", { className: "text-muted small" }, subtitle) : null
        ),
        actions ? el("div", { className: "d-flex align-items-center gap-2" }, actions) : null
      )
    : null;
  const bodyEl = el("div", { className: "card-body" }, body);
  const footEl = footer ? el("div", { className: "card-footer bg-white small text-muted" }, footer) : null;
  return el("div", { className: `card ${className}`.trim() }, header, bodyEl, footEl);
}

export function emptyState(message, iconName = "bi-inbox") {
  return el("div", { className: "lm-empty" }, icon(iconName), el("div", {}, message));
}

export function dataTable(headers, rows, { emptyMessage = "Không có bản ghi.", numericCols = [] } = {}) {
  if (!rows.length) return emptyState(emptyMessage);
  const numSet = new Set(numericCols);
  const thead = el(
    "thead",
    {},
    el(
      "tr",
      {},
      headers.map((h, i) => el("th", { scope: "col", className: numSet.has(i) ? "text-end" : "" }, h))
    )
  );
  const tbody = el(
    "tbody",
    {},
    rows.map((r) =>
      el(
        "tr",
        {},
        r.map((cell, i) => el("td", { className: numSet.has(i) ? "text-end" : "" }, cell ?? "—"))
      )
    )
  );
  return el(
    "div",
    { className: "table-responsive" },
    el("table", { className: "table table-bordered table-hover table-sm align-middle mb-0" }, thead, tbody)
  );
}

export function resultTable(rows) {
  if (!rows || !rows.length) return emptyState("Không có dữ liệu.");
  const headers = Object.keys(rows[0]);
  const numericCols = headers
    .map((k, i) => (typeof rows[0][k] === "number" ? i : -1))
    .filter((i) => i >= 0);
  return dataTable(
    headers,
    rows.map((r) => headers.map((k) => (typeof r[k] === "number" ? format(r[k]) : r[k]))),
    { numericCols }
  );
}

export function csvButton(headers, rowsOrFn, filename, label = "Xuất CSV") {
  return el(
    "button",
    {
      type: "button",
      className: "btn btn-sm btn-outline-secondary",
      onClick: () => {
        const quote = (val) => {
          const text = typeof val === "string" && /^[\s]*[=+@-]/.test(val) ? "'" + val : String(val ?? "");
          return '"' + text.replaceAll('"', '""') + '"';
        };
        const records = typeof rowsOrFn === "function" ? rowsOrFn() : rowsOrFn;
        const csv = [headers, ...records].map((row) => row.map(quote).join(",")).join("\r\n");
        const url = URL.createObjectURL(new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }));
        el("a", { href: url, download: filename }).click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      },
    },
    icon("bi-download", "me-1"),
    label
  );
}

export function toast(message, variant = "success") {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const node = el(
    "div",
    { className: `toast align-items-center text-bg-${variant} border-0`, role: "status" },
    el(
      "div",
      { className: "d-flex" },
      el("div", { className: "toast-body" }, message),
      el("button", {
        type: "button",
        className: "btn-close btn-close-white me-2 m-auto",
        "data-bs-dismiss": "toast",
        "aria-label": "Đóng",
      })
    )
  );
  container.append(node);
  if (window.bootstrap?.Toast) {
    const t = new window.bootstrap.Toast(node, { delay: 3200 });
    node.addEventListener("hidden.bs.toast", () => node.remove());
    t.show();
  } else {
    setTimeout(() => node.remove(), 3500);
  }
}

export function itemLink(view, code, ...children) {
  const q = new URLSearchParams({ item: code });
  return el("a", { href: `#${view}?${q}`, className: "text-decoration-none fw-semibold" }, ...children);
}

export function downloadReportBtn(label, iconName, variant, onDownload) {
  const renderIdle = () => [icon(iconName, "me-1"), label];
  const btn = el(
    "button",
    { type: "button", className: `btn btn-sm btn-${variant}` },
    ...renderIdle()
  );
  btn.addEventListener("click", async () => {
    if (btn.disabled) return;
    btn.disabled = true;
    btn.setAttribute("aria-busy", "true");
    btn.replaceChildren(
      el("span", { className: "spinner-border spinner-border-sm me-1", role: "status", "aria-hidden": "true" }),
      "Đang xuất..."
    );
    try {
      await onDownload();
      toast(`Đã tải xuống: ${label}`);
    } catch (err) {
      toast(err.message, "danger");
    } finally {
      btn.disabled = false;
      btn.removeAttribute("aria-busy");
      btn.replaceChildren(...renderIdle());
    }
  });
  return btn;
}
