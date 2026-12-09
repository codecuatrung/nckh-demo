/** Các màn hình quản trị theo chuẩn LabMonitoring: Bộ dữ liệu, Người dùng, Vai trò & quyền, Nhật ký hệ thống. */

import { apiGet, apiPatch, apiPost } from "/js/api.js";
import {
  badge,
  card,
  dataTable,
  el,
  emptyState,
  formatDateTime,
  icon,
  toast,
} from "/js/ui.js";

function requireAccessBox(ctx, message) {
  return card({
    body: el(
      "div",
      { className: "text-center py-4" },
      icon("bi-shield-lock", "fs-1 text-muted d-block mb-2"),
      el("p", { className: "mb-3 text-muted" }, message),
      !ctx.isAuthenticated()
        ? el("button", { type: "button", className: "btn btn-primary", onClick: () => ctx.openLogin() }, "Đăng nhập")
        : null
    ),
  });
}

export async function renderDatasetsManage(ctx) {
  if (!ctx.hasPermission("datasets.manage")) {
    return [requireAccessBox(ctx, "Bạn không có quyền quản lý bộ dữ liệu.")];
  }

  const wrapper = el("div");
  const select = el("select", { className: "form-select form-select-sm", style: "max-width: 380px" });
  const demandArea = el("textarea", { className: "form-control mono small", rows: 10, name: "demand", required: true, spellcheck: "false" });
  const lotsArea = el("textarea", { className: "form-control mono small", rows: 10, name: "lots", required: true, spellcheck: "false" });
  const noteInput = el("input", { className: "form-control", name: "note", maxlength: 1000, placeholder: "Lý do thay đổi dữ liệu…" });
  const noteWrap = el("div", { className: "mb-3" }, el("label", { className: "form-label" }, "Lý do thay đổi"), noteInput);
  const historyHost = el("div");
  const feedback = el("span", { className: "small" });
  const saveBtn = el("button", { type: "submit", className: "btn btn-primary" }, icon("bi-save", "me-1"), "Lưu phiên bản");
  let creating = false;

  const editorForm = el(
    "form",
    {},
    el(
      "div",
      { className: "row g-3 mb-3" },
      el("div", { className: "col-lg-6" }, el("label", { className: "form-label" }, "Nhu cầu theo tuần ", el("code", {}, "week,item,demand")), demandArea),
      el("div", { className: "col-lg-6" }, el("label", { className: "form-label" }, "Tồn kho theo lô ", el("code", {}, "item,lot,quantity,expiry,unit_cost")), lotsArea)
    ),
    noteWrap,
    el("div", { className: "d-flex align-items-center gap-3" }, saveBtn, feedback)
  );

  async function loadSelected() {
    creating = false;
    noteWrap.classList.remove("d-none");
    noteInput.required = true;
    feedback.textContent = "";
    if (!select.value) {
      demandArea.value = "";
      lotsArea.value = "";
      historyHost.replaceChildren(emptyState("Chưa có bộ dữ liệu nào trong SQL Server."));
      return;
    }
    const data = await apiGet(`datasets/${select.value}/manage`);
    demandArea.value = data.demand;
    lotsArea.value = data.lots;
    noteInput.value = "";
    const rows = data.edits.map((e) => [
      formatDateTime(e.created),
      e.editor,
      el("code", {}, `${e.source.slice(0, 8)} → ${e.result.slice(0, 8)}`),
      e.note,
    ]);
    historyHost.replaceChildren(
      dataTable(["Thời điểm", "Người sửa", "Phiên bản", "Lý do"], rows, {
        emptyMessage: "Phiên bản này chưa có lịch sử chỉnh sửa.",
      })
    );
  }

  async function refreshCatalog(pickId) {
    const rows = await apiGet("datasets");
    select.replaceChildren(
      ...rows.map((r) => el("option", { value: r.id }, `${r.id.slice(0, 8)} · ${r.items} mã · ${r.weeks} tuần`))
    );
    if (pickId) select.value = pickId;
    await loadSelected();
  }

  select.addEventListener("change", () => loadSelected().catch((e) => toast(e.message, "danger")));
  editorForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    saveBtn.disabled = true;
    feedback.textContent = "";
    try {
      const result = creating
        ? await apiPost("datasets", { demand: demandArea.value, lots: lotsArea.value })
        : await apiPost(`datasets/${select.value}/manage`, {
            demand: demandArea.value,
            lots: lotsArea.value,
            note: noteInput.value,
          });
      toast(creating || result.changed ? "Đã lưu phiên bản bộ dữ liệu mới." : "Dữ liệu không thay đổi.");
      await refreshCatalog(result.id);
    } catch (err) {
      feedback.className = "small text-danger";
      feedback.textContent = err.message;
    } finally {
      saveBtn.disabled = false;
    }
  });

  const newBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-sm btn-outline-primary",
      onClick: () => {
        creating = true;
        demandArea.value = "";
        lotsArea.value = "";
        noteInput.value = "";
        noteWrap.classList.add("d-none");
        noteInput.required = false;
        historyHost.replaceChildren(emptyState("Đang tạo bộ dữ liệu mới.", "bi-plus-circle"));
      },
    },
    icon("bi-plus-lg", "me-1"),
    "Tạo mới"
  );

  try {
    await refreshCatalog();
  } catch (err) {
    wrapper.append(el("div", { className: "alert alert-warning" }, icon("bi-database-exclamation", "me-2"), err.message));
    return [wrapper];
  }

  wrapper.append(
    card({
      className: "mb-3",
      title: "Chọn & biên tập phiên bản dữ liệu",
      actions: el("div", { className: "d-flex align-items-center gap-2" }, select, newBtn),
      body: editorForm,
    }),
    card({
      title: "Lịch sử chỉnh sửa bộ dữ liệu",
      body: historyHost,
    })
  );
  return [wrapper];
}

export async function renderUsers(ctx) {
  if (!ctx.hasPermission("users.manage")) {
    return [requireAccessBox(ctx, "Chỉ Quản trị hệ thống mới có quyền quản lý người dùng.")];
  }

  const tableHost = el("div");
  const roleBadge = { admin: "danger", editor: "primary", viewer: "secondary" };

  async function reload() {
    const { items } = await apiGet("users");
    const rows = items.map((u) => {
      const roleSelect = el(
        "select",
        { className: "form-select form-select-sm", style: "width: auto" },
        [
          ["admin", "Quản trị hệ thống"],
          ["editor", "Thủ kho / Biên tập"],
          ["viewer", "Người xem"],
        ].map(([k, label]) => el("option", { value: k, selected: u.role === k }, label))
      );
      roleSelect.addEventListener("change", async () => {
        try {
          await apiPatch(`users/${encodeURIComponent(u.username)}`, { role: roleSelect.value });
          toast(`Đã đổi vai trò cho ${u.username}.`);
          await reload();
        } catch (err) {
          toast(err.message, "danger");
          roleSelect.value = u.role;
        }
      });

      const toggleBtn = el(
        "button",
        {
          type: "button",
          className: `btn btn-sm ${u.isActive ? "btn-outline-warning" : "btn-outline-success"}`,
          onClick: async () => {
            try {
              await apiPatch(`users/${encodeURIComponent(u.username)}`, { isActive: !u.isActive });
              toast(u.isActive ? `Đã khóa ${u.username}.` : `Đã kích hoạt ${u.username}.`);
              await reload();
            } catch (err) {
              toast(err.message, "danger");
            }
          },
        },
        u.isActive ? "Khóa" : "Mở khóa"
      );

      const resetBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-sm btn-outline-secondary",
          onClick: async () => {
            const pw = window.prompt(`Nhập mật khẩu mới cho ${u.username} (tối thiểu 8 ký tự):`);
            if (!pw) return;
            try {
              await apiPost(`users/${encodeURIComponent(u.username)}/reset-password`, { newPassword: pw });
              toast(`Đã đặt lại mật khẩu cho ${u.username}.`);
            } catch (err) {
              toast(err.message, "danger");
            }
          },
        },
        "Đặt lại MK"
      );

      return [
        el("span", { className: "fw-semibold mono" }, u.username),
        u.displayName,
        el("div", { className: "d-flex align-items-center gap-2" }, badge(u.roleName, roleBadge[u.role] || "secondary"), roleSelect),
        u.isActive ? badge("Hoạt động", "success") : badge("Đã khóa", "secondary"),
        formatDateTime(u.lastLoginUtc),
        el("div", { className: "d-flex gap-1" }, toggleBtn, resetBtn),
      ];
    });
    tableHost.replaceChildren(
      dataTable(["Tài khoản", "Họ tên", "Vai trò", "Trạng thái", "Đăng nhập gần nhất", "Thao tác"], rows)
    );
  }

  // Form tạo tài khoản mới
  const feedback = el("span", { className: "small" });
  const createForm = el(
    "form",
    { className: "row g-2 align-items-end" },
    el("div", { className: "col-sm-6 col-md-2" }, el("label", { className: "form-label small" }, "Tên đăng nhập"), el("input", { className: "form-control form-control-sm", name: "username", required: true, pattern: "[A-Za-z0-9_.\\-]{3,64}" })),
    el("div", { className: "col-sm-6 col-md-3" }, el("label", { className: "form-label small" }, "Họ tên hiển thị"), el("input", { className: "form-control form-control-sm", name: "displayName", required: true })),
    el(
      "div",
      { className: "col-sm-6 col-md-2" },
      el("label", { className: "form-label small" }, "Vai trò"),
      el(
        "select",
        { className: "form-select form-select-sm", name: "role" },
        el("option", { value: "editor" }, "Thủ kho / Biên tập"),
        el("option", { value: "viewer" }, "Người xem"),
        el("option", { value: "admin" }, "Quản trị hệ thống")
      )
    ),
    el("div", { className: "col-sm-6 col-md-3" }, el("label", { className: "form-label small" }, "Mật khẩu (≥ 8 ký tự)"), el("input", { className: "form-control form-control-sm", name: "password", type: "password", minlength: 8, required: true })),
    el("div", { className: "col-auto" }, el("button", { type: "submit", className: "btn btn-sm btn-primary" }, icon("bi-person-plus", "me-1"), "Thêm")),
    el("div", { className: "col-12" }, feedback)
  );
  createForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    feedback.textContent = "";
    const payload = Object.fromEntries(new FormData(createForm));
    try {
      await apiPost("users", payload);
      createForm.reset();
      toast(`Đã tạo tài khoản ${payload.username}.`);
      await reload();
    } catch (err) {
      feedback.className = "small text-danger";
      feedback.textContent = err.message;
    }
  });

  await reload();
  return [
    card({ className: "mb-3", title: "Thêm người dùng mới", body: createForm }),
    card({ title: "Danh sách tài khoản", body: tableHost }),
  ];
}

export async function renderRoles(ctx) {
  if (!ctx.hasPermission("roles.view")) {
    return [requireAccessBox(ctx, "Chỉ Quản trị hệ thống mới có quyền xem ma trận phân quyền.")];
  }
  const { screens, roles } = await apiGet("roles");
  const headers = ["Nhóm", "Màn hình / Quyền", "Mã quyền", ...roles.map((r) => r.name)];
  const rows = screens.map((s) => [
    s.group,
    el("span", {}, icon(s.icon, "me-2 text-primary"), s.name),
    el("code", {}, s.key),
    ...roles.map((r) =>
      r.permissions.includes(s.key)
        ? el("span", { className: "text-success fw-bold" }, icon("bi-check-circle-fill"))
        : el("span", { className: "text-muted" }, "—")
    ),
  ]);
  return [
    card({
      title: "Ma trận phân quyền theo vai trò & màn hình",
      subtitle: "Chặn đồng thời trên cả giao diện và API backend (tương tự LabMonitoring ADR-0011)",
      body: dataTable(headers, rows),
    }),
  ];
}

export async function renderAuditLogs(ctx) {
  if (!ctx.hasPermission("audit.view")) {
    return [requireAccessBox(ctx, "Vui lòng đăng nhập tài khoản Thủ kho / Quản trị để tra cứu nhật ký hệ thống.")];
  }

  let page = 1;
  const pageSize = 20;
  const actionSelect = el("select", { className: "form-select form-select-sm", style: "max-width: 200px" });
  const userInput = el("input", { className: "form-control form-control-sm", placeholder: "Tài khoản…", style: "max-width: 160px" });
  const searchInput = el("input", { className: "form-control form-control-sm", placeholder: "Tìm đối tượng / chi tiết…", style: "max-width: 220px" });
  const tableHost = el("div");
  const pagerHost = el("div", { className: "d-flex align-items-center justify-content-between mt-3 small" });
  let actionsLoaded = false;

  async function load() {
    const params = new URLSearchParams({ page: String(page), pageSize: String(pageSize) });
    if (actionSelect.value) params.set("action", actionSelect.value);
    if (userInput.value.trim()) params.set("username", userInput.value.trim());
    if (searchInput.value.trim()) params.set("search", searchInput.value.trim());

    const data = await apiGet(`audit-logs?${params}`);
    if (!actionsLoaded) {
      actionsLoaded = true;
      actionSelect.replaceChildren(
        el("option", { value: "" }, "Tất cả hành động"),
        ...data.actions.map((a) => el("option", { value: a }, a))
      );
    }
    const rows = data.items.map((item) => [
      formatDateTime(item.created_utc),
      item.username ? el("span", { className: "mono fw-semibold" }, item.username) : "—",
      el("code", {}, item.action),
      item.entity_id ? el("span", { className: "mono small" }, `${item.entity || ""}:${item.entity_id.slice(0, 16)}`) : "—",
      item.success ? badge("Thành công", "success") : badge("Thất bại", "danger"),
      item.detail ? el("span", { className: "small text-muted mono" }, JSON.stringify(item.detail)) : "—",
      item.ip || "—",
    ]);
    tableHost.replaceChildren(
      dataTable(["Thời điểm", "Tài khoản", "Hành động", "Đối tượng", "Kết quả", "Chi tiết", "IP"], rows, {
        emptyMessage: "Không có bản ghi nhật ký phù hợp.",
      })
    );
    const totalPages = Math.max(1, Math.ceil(data.total / pageSize));
    pagerHost.replaceChildren(
      el("span", { className: "text-muted" }, `Tổng ${data.total} bản ghi · Trang ${page}/${totalPages}`),
      el(
        "div",
        { className: "btn-group btn-group-sm" },
        el(
          "button",
          {
            type: "button",
            className: "btn btn-outline-secondary",
            disabled: page <= 1,
            onClick: () => {
              page--;
              load();
            },
          },
          "Trước"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-outline-secondary",
            disabled: page >= totalPages,
            onClick: () => {
              page++;
              load();
            },
          },
          "Sau"
        )
      )
    );
  }

  const filterForm = el(
    "form",
    { className: "d-flex flex-wrap align-items-center gap-2 mb-3" },
    actionSelect,
    userInput,
    searchInput,
    el("button", { type: "submit", className: "btn btn-sm btn-primary" }, icon("bi-search", "me-1"), "Lọc"),
    el(
      "button",
      {
        type: "button",
        className: "btn btn-sm btn-outline-secondary",
        onClick: () => {
          actionSelect.value = "";
          userInput.value = "";
          searchInput.value = "";
          page = 1;
          load();
        },
      },
      "Xóa lọc"
    )
  );
  filterForm.addEventListener("submit", (e) => {
    e.preventDefault();
    page = 1;
    load();
  });

  await load();
  return [
    card({
      title: "Nhật ký thao tác hệ thống",
      body: el("div", {}, filterForm, tableHost, pagerHost),
    }),
  ];
}
