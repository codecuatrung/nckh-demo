/** Shell ứng dụng Hệ thống Dự báo Nhu cầu và Hỗ trợ Nhập Vật tư Tiêu hao. */

import { initAiChat } from "/js/ai-chat.js";
import {
  apiDownloadGet,
  apiGet,
  apiPatch,
  apiPost,
  apiPut,
  clearSession,
  getRefreshToken,
  getToken,
  setRefreshToken,
  setToken,
} from "/js/api.js";
import { renderAuditLogs, renderDatasetsManage, renderRoles, renderUsers } from "/js/page-admin.js";
import { renderAnalysis, renderSensitivity } from "/js/page-analytics.js";
import { renderInput, renderSettings } from "/js/page-data.js";
import { renderOverview } from "/js/page-overview.js";
import { renderForecast, renderOrders } from "/js/page-planning.js";
import { renderStock } from "/js/page-stock.js";
import { renderUsability } from "/js/page-usability.js";
import { el, format, icon, money, toast } from "/js/ui.js";

const VIEWS = {
  overview: { title: "Tổng quan kho & Dự trù", desc: "Theo dõi tồn kho, dự trù kinh phí kỳ tới và cảnh báo hạn dùng.", icon: "bi-speedometer2", group: "Theo dõi kho", perm: "overview" },
  lots: { title: "Vật tư và lô", desc: "Tra cứu số lượng, đơn giá và hạn dùng theo từng lô.", icon: "bi-box-seam", group: "Theo dõi kho", perm: "lots", needsItem: true },
  expiry: { title: "Cảnh báo hạn dùng", desc: "Rà soát các lô cận hạn, tồn dư 3 kịch bản (Bảng 15.5) và lịch trình FEFO từng tuần.", icon: "bi-hourglass-split", group: "Theo dõi kho", perm: "expiry", needsItem: true },
  forecast: { title: "Dự báo nhu cầu", desc: "Đối chiếu nhu cầu thực tế với dự báo 3 kịch bản (Thấp / Cơ sở / Cao) theo tuần.", icon: "bi-graph-up-arrow", group: "Dự báo & Dự trù", perm: "forecast", needsItem: true },
  orders: { title: "Gợi ý nhập hàng", desc: "So sánh phương án A/B/C, căn cứ dự trù và lưu quyết định phê duyệt.", icon: "bi-cart-check", group: "Dự báo & Dự trù", perm: "orders", needsItem: true },
  simulation: { title: "Mô phỏng A/B/C", desc: "So sánh tỷ lệ đáp ứng và giá trị hết hạn giữa ba phương án (Bảng 15.6).", icon: "bi-diagram-3", group: "Nghiên cứu & Kiểm định", perm: "simulation", needsItem: true },
  evaluation: { title: "Kiểm định", desc: "Kiểm định cuốn chiếu ngoài mẫu (Bảng 15.3), lễ/Tết (Bảng 15.4) & Permutation Importance.", icon: "bi-bullseye", group: "Nghiên cứu & Kiểm định", perm: "evaluation", needsItem: true },
  sensitivity: { title: "Phân tích độ nhạy", desc: "Đánh giá độ nhạy giá trị hết hạn theo dự phòng (Hình 3), thời gian giao và hạn dùng.", icon: "bi-sliders2-vertical", group: "Nghiên cứu & Kiểm định", perm: "sensitivity", needsItem: true },
  usability: { title: "Thử nghiệm & SUS", desc: "Đánh giá thử nghiệm 5 tình huống lịch sử với cán bộ kho & thang điểm SUS (Bảng 15.7).", icon: "bi-clipboard2-check", group: "Nghiên cứu & Kiểm định", perm: "usability" },
  input: { title: "Dữ liệu đầu vào", desc: "Nạp Excel 5 bảng chuẩn hóa (Phụ lục 2A), CSV 2 bảng hoặc chuyển đổi kỳ dữ liệu kho.", icon: "bi-cloud-arrow-up", group: "Dữ liệu", perm: "input" },
  settings: { title: "Cấu hình vật tư", desc: "Điều chỉnh tham số đặt hàng, MOQ và hàng chờ về cho vật tư đang chọn.", icon: "bi-sliders", group: "Dữ liệu", perm: "settings", needsItem: true },
  datasets: { title: "Quản lý bộ dữ liệu", desc: "Biên tập phiên bản dữ liệu kho và xem lịch sử chỉnh sửa.", icon: "bi-database-gear", group: "Quản trị", perm: "datasets.manage", admin: true },
  users: { title: "Người dùng", desc: "Quản lý tài khoản, vai trò và trạng thái hoạt động.", icon: "bi-people", group: "Quản trị", perm: "users.manage", admin: true },
  roles: { title: "Vai trò & quyền", desc: "Ma trận phân quyền màn hình theo từng vai trò.", icon: "bi-shield-lock", group: "Quản trị", perm: "roles.view", admin: true },
  "audit-logs": { title: "Nhật ký hệ thống", desc: "Tra cứu lịch sử đăng nhập, phê duyệt, thử nghiệm và thay đổi dữ liệu.", icon: "bi-journal-text", group: "Quản trị", perm: "audit.view", admin: true },
};

const NAV_GROUPS = [
  { name: "Theo dõi kho", icon: "bi-clipboard2-data", routes: ["overview", "lots", "expiry"] },
  { name: "Dự báo & Dự trù", icon: "bi-calendar2-week", routes: ["forecast", "orders"] },
  { name: "Nghiên cứu & Kiểm định", icon: "bi-mortarboard", routes: ["simulation", "evaluation", "sensitivity", "usability"] },
  { name: "Dữ liệu", icon: "bi-database", routes: ["input", "settings"] },
  { name: "Quản trị", icon: "bi-shield-check", routes: ["datasets", "users", "roles", "audit-logs"] },
];

const MOBILE_PRIMARY_TABS = [
  { route: "overview", label: "Tổng quan", icon: "bi-speedometer2" },
  { route: "expiry", label: "Hạn dùng", icon: "bi-hourglass-split" },
  { route: "forecast", label: "Dự báo", icon: "bi-graph-up-arrow" },
  { route: "orders", label: "Nhập hàng", icon: "bi-cart-check" },
];

const $ = (id) => document.getElementById(id);
const shell = $("shell");
const navHost = $("navigation");
const content = $("content");
const itemFilter = $("item-filter");
const itemSelect = $("item-select");
const statusBanner = $("status-banner");

const NAV_COLLAPSED_KEY = "vattutieuhao.navCollapsed.v2";
const SIDEBAR_MINI_KEY = "vattutieuhao.sidebarMini";

function loadCollapsedGroups() {
  try {
    const raw = localStorage.getItem(NAV_COLLAPSED_KEY);
    if (raw) return new Set(JSON.parse(raw));
  } catch {
    // ignore storage errors
  }
  return new Set(["Nghiên cứu & Kiểm định", "Dữ liệu", "Quản trị"]);
}

function saveCollapsedGroups(groups) {
  try {
    localStorage.setItem(NAV_COLLAPSED_KEY, JSON.stringify([...groups]));
  } catch {
    // ignore storage errors
  }
}

const normNavText = (s) =>
  String(s || "")
    .toLocaleLowerCase("vi")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replaceAll("đ", "d");

const navSearch = $("nav-search");

const state = {
  user: { username: "guest", displayName: "Khách", role: "viewer", roleName: "Người xem", permissions: [], authenticated: false },
  profile: {
    unitName: "Bệnh viện Đa khoa · Quản lý Vật tư Y tế",
    departmentName: "Khoa Dược – Phòng Vật tư & Thiết bị Y tế",
    defaultDatasetLabel: "Kho chuẩn · Chu kỳ 2026",
  },
  dataset: "demo",
  datasetName: "",
  configurations: {},
  selected: "",
  overviewCache: null,
  requestId: 0,
  disposePage: null,
  collapsedGroups: loadCollapsedGroups(),
  activeRoute: "overview",
  navFilter: "",
  navBadges: { expiry: 0, orders: 0 },
};

const hasPermission = (p) => state.user.permissions.includes(p);

const loginModalEl = $("loginModal");
const passwordModalEl = $("passwordModal");
const profileModalEl = $("profileModal");
const newItemModalEl = $("newItemModal");
const getModal = (elNode) => (window.bootstrap?.Modal ? window.bootstrap.Modal.getOrCreateInstance(elNode) : null);

let editingItemCode = null;

function openNewItem() {
  editingItemCode = null;
  const form = $("new-item-form");
  $("new-item-error").classList.add("d-none");
  form.reset();
  form.elements.code.readOnly = false;
  $("newItemModalLabel").replaceChildren(icon("bi-plus-circle", "me-2 text-primary"), "Thêm vật tư tiêu hao mới");
  form.querySelector('button[type="submit"]').replaceChildren(icon("bi-check2-circle", "me-1"), "Tạo vật tư");
  form.elements.initialLotCode.closest(".row").previousElementSibling.classList.remove("d-none");
  form.elements.initialLotCode.closest(".row").classList.remove("d-none");
  getModal(newItemModalEl)?.show();
}

function openEditItem(item) {
  editingItemCode = item.code;
  const form = $("new-item-form");
  $("new-item-error").classList.add("d-none");
  form.reset();
  form.elements.code.value = item.code;
  form.elements.code.readOnly = true;
  form.elements.name.value = item.name;
  form.elements.unit.value = item.unit || "chiếc";
  form.elements.pack.value = item.pack;
  form.elements.cost.value = item.cost;
  form.elements.initialDemand.value = item.initial_demand;
  form.elements.leadWeeks.value = item.lead_weeks;
  form.elements.reserve.value = item.reserve;
  form.elements.moq.value = item.moq;
  $("newItemModalLabel").replaceChildren(
    icon("bi-pencil-square", "me-2 text-primary"),
    `Sửa thông tin vật tư ${item.code}`
  );
  form.querySelector('button[type="submit"]').replaceChildren(icon("bi-save", "me-1"), "Lưu thay đổi");
  form.elements.initialLotCode.closest(".row").previousElementSibling.classList.add("d-none");
  form.elements.initialLotCode.closest(".row").classList.add("d-none");
  getModal(newItemModalEl)?.show();
}

async function downloadDbBackup() {
  try {
    await apiDownloadGet("/api/v1/system/backup", "vattu_backup.sqlite3");
    toast("Đã tải bản sao lưu cơ sở dữ liệu.");
  } catch (err) {
    toast(err.message || "Không tải được bản sao lưu CSDL.", "danger");
  }
}

function openLogin() {
  $("login-error").classList.add("d-none");
  $("login-form").reset();
  getModal(loginModalEl)?.show();
  setTimeout(() => $("login-username").focus(), 200);
}

function openProfileModal() {
  $("profile-error").classList.add("d-none");
  $("prof-unit").value = state.profile.unitName;
  $("prof-dept").value = state.profile.departmentName;
  $("prof-ds").value = state.profile.defaultDatasetLabel;
  getModal(profileModalEl)?.show();
}

function applyProfileUi() {
  $("brand-department").textContent = state.profile.departmentName;
  $("sidebar-unit").textContent = state.profile.unitName;
  $("footer-unit").textContent = `${state.profile.unitName} · ${state.profile.departmentName}`;
  updateDatasetBadge();
}

function updateDatasetBadge() {
  const dsBadge = $("dataset-badge");
  const dsLabel = $("dataset-label");
  dsBadge.dataset.state = "live";
  dsLabel.textContent =
    state.dataset === "demo"
      ? state.profile.defaultDatasetLabel
      : state.datasetName || `Kỳ kho ${state.dataset.slice(0, 8)}`;
}

function setBanner(message = "", variant = "info", retryFn = null) {
  statusBanner.replaceChildren();
  if (!message) {
    statusBanner.className = "d-none";
    return;
  }
  statusBanner.className = `alert alert-${variant} d-flex align-items-center justify-content-between py-2 small`;
  statusBanner.append(el("span", {}, message));
  if (retryFn) {
    statusBanner.append(
      el("button", { type: "button", className: "btn btn-sm btn-outline-danger", onClick: retryFn }, "Thử lại")
    );
  }
}

function buildNav(activeRoute) {
  state.activeRoute = activeRoute;
  navHost.replaceChildren();
  const query = normNavText(state.navFilter.trim());
  const isMiniDesktop = window.innerWidth >= 992 && shell.classList.contains("lm-sidebar-collapsed");
  let firstMatch = null;

  for (const group of NAV_GROUPS) {
    let visibleRoutes = group.routes.filter((r) => hasPermission(VIEWS[r].perm));
    if (query) {
      visibleRoutes = visibleRoutes.filter((r) => {
        const hay = normNavText(`${VIEWS[r].title} ${VIEWS[r].desc} ${r} ${group.name}`);
        return hay.includes(query);
      });
    }
    if (!visibleRoutes.length) continue;
    if (!firstMatch) firstMatch = visibleRoutes[0];

    const containsActive = visibleRoutes.includes(activeRoute);
    const expanded = isMiniDesktop || Boolean(query) || containsActive || !state.collapsedGroups.has(group.name);

    const section = el("div", { className: `lm-nav-section${expanded ? " is-open" : ""}` });
    const groupBtn = el(
      "button",
      {
        type: "button",
        className: "lm-nav-link lm-nav-group",
        title: group.name,
        "aria-expanded": expanded ? "true" : "false",
        onClick: () => {
          const willOpen = !section.classList.contains("is-open");
          section.classList.toggle("is-open", willOpen);
          groupBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
          if (willOpen) state.collapsedGroups.delete(group.name);
          else state.collapsedGroups.add(group.name);
          saveCollapsedGroups(state.collapsedGroups);
        },
      },
      icon(group.icon),
      el("span", { className: "lm-nav-text" }, group.name),
      icon("bi-chevron-right", "ms-auto lm-nav-chevron")
    );

    const children = el(
      "div",
      { className: "lm-nav-children" },
      visibleRoutes.map((r) => {
        let countBadge = null;
        if (r === "expiry" && state.navBadges.expiry > 0) {
          countBadge = el("span", { className: "lm-nav-badge lm-nav-badge-danger", title: `${state.navBadges.expiry} mã cần rà soát hạn dùng` }, String(state.navBadges.expiry));
        } else if (r === "orders" && state.navBadges.orders > 0) {
          countBadge = el("span", { className: "lm-nav-badge lm-nav-badge-info", title: `${state.navBadges.orders} mã đề xuất nhập kỳ này` }, String(state.navBadges.orders));
        }
        const tooltipText = VIEWS[r].desc ? `${VIEWS[r].title} — ${VIEWS[r].desc}` : VIEWS[r].title;
        return el(
          "a",
          {
            href: `#${r}`,
            title: tooltipText,
            "aria-label": VIEWS[r].title,
            "data-tooltip": VIEWS[r].title,
            className: `lm-nav-link${r === activeRoute ? " active" : ""}`,
          },
          icon(VIEWS[r].icon),
          el("span", { className: "lm-nav-text" }, VIEWS[r].title),
          countBadge
        );
      })
    );

    section.append(groupBtn, el("div", { className: "lm-nav-collapse" }, children));
    navHost.append(section);
  }

  if (query && !firstMatch) {
    navHost.append(el("div", { className: "px-3 py-2 small text-secondary" }, "Không tìm thấy chức năng phù hợp."));
  }
  buildMobileBottomNav(activeRoute);
  return firstMatch;
}

function buildMobileBottomNav(activeRoute) {
  const host = $("mobile-bottom-nav");
  if (!host) return;
  host.replaceChildren();

  const visiblePrimary = MOBILE_PRIMARY_TABS.filter((t) => hasPermission(VIEWS[t.route].perm));
  const primaryRoutes = new Set(visiblePrimary.map((t) => t.route));

  for (const tab of visiblePrimary) {
    let badgeEl = null;
    if (tab.route === "expiry" && state.navBadges.expiry > 0) {
      badgeEl = el("span", { className: "lm-bottom-badge lm-nav-badge-danger" }, String(state.navBadges.expiry));
    } else if (tab.route === "orders" && state.navBadges.orders > 0) {
      badgeEl = el("span", { className: "lm-bottom-badge lm-nav-badge-info" }, String(state.navBadges.orders));
    }
    host.append(
      el(
        "a",
        {
          href: `#${tab.route}`,
          className: `lm-bottom-item${tab.route === activeRoute ? " active" : ""}`,
        },
        el("span", { className: "lm-bottom-icon" }, icon(tab.icon), badgeEl),
        el("span", { className: "lm-bottom-label" }, tab.label)
      )
    );
  }

  const isMoreActive = activeRoute && !primaryRoutes.has(activeRoute);
  host.append(
    el(
      "button",
      {
        type: "button",
        className: `lm-bottom-item${isMoreActive ? " active" : ""}`,
        onClick: () => {
          shell.classList.toggle("lm-sidebar-collapsed");
        },
      },
      el("span", { className: "lm-bottom-icon" }, icon("bi-grid")),
      el("span", { className: "lm-bottom-label" }, "Thêm")
    )
  );
}

function renderUserMenu() {
  $("user-display").textContent = state.user.authenticated ? state.user.displayName : "Đăng nhập";
  const menu = $("user-dropdown-items");
  menu.replaceChildren();
  if (!state.user.authenticated) {
    menu.append(
      el("li", {}, el("span", { className: "dropdown-item-text small text-muted" }, "Đang xem ở quyền tra cứu")),
      el("li", {}, el("hr", { className: "dropdown-divider" })),
      el(
        "li",
        {},
        el("button", { type: "button", className: "dropdown-item", onClick: openLogin }, icon("bi-box-arrow-in-right", "me-2"), "Đăng nhập cán bộ")
      )
    );
    return;
  }
  menu.append(
    el(
      "li",
      {},
      el(
        "div",
        { className: "dropdown-item-text small" },
        el("div", { className: "fw-semibold" }, state.user.displayName),
        el("div", { className: "text-muted" }, `${state.user.username} · ${state.user.roleName}`)
      )
    ),
    el("li", {}, el("hr", { className: "dropdown-divider" })),
    hasPermission("users.manage")
      ? el(
          "li",
          {},
          el("button", { type: "button", className: "dropdown-item", onClick: openProfileModal }, icon("bi-building-gear", "me-2"), "Thông tin đơn vị")
        )
      : null,
    hasPermission("users.manage")
      ? el(
          "li",
          {},
          el("button", { type: "button", className: "dropdown-item", onClick: downloadDbBackup }, icon("bi-database-down", "me-2"), "Sao lưu CSDL (.sqlite3)")
        )
      : null,
    el(
      "li",
      {},
      el(
        "button",
        {
          type: "button",
          className: "dropdown-item",
          onClick: () => {
            $("password-error").classList.add("d-none");
            $("password-form").reset();
            getModal(passwordModalEl)?.show();
          },
        },
        icon("bi-key", "me-2"),
        "Đổi mật khẩu"
      )
    ),
    el(
      "li",
      {},
      el(
        "button",
        {
          type: "button",
          className: "dropdown-item text-danger",
          onClick: async () => {
            try {
              await apiPost("auth/logout", { refreshToken: getRefreshToken() || null });
            } catch {
              // ignore network errors on logout
            }
            clearSession();
            await loadMe();
            toast("Đã đăng xuất an toàn và thu hồi phiên trên máy chủ.", "secondary");
            render();
          },
        },
        icon("bi-box-arrow-right", "me-2"),
        "Đăng xuất"
      )
    )
  );
}

function updateAlertsBell(overview) {
  const flagged = overview.items.filter((i) => i.alerts > 0 || i.risk > 0);
  const badgeEl = $("alert-badge");
  const summaryEl = $("alert-summary");
  const listEl = $("alert-list");
  summaryEl.textContent = `${flagged.length} mã`;
  if (flagged.length > 0) {
    badgeEl.textContent = flagged.length > 99 ? "99+" : String(flagged.length);
    badgeEl.classList.remove("d-none");
  } else {
    badgeEl.classList.add("d-none");
  }
  if (!flagged.length) {
    listEl.replaceChildren(el("div", { className: "px-3 py-4 text-center text-muted small" }, "Không có cảnh báo hạn dùng."));
    return;
  }
  listEl.replaceChildren(
    ...flagged.map((item) =>
      el(
        "a",
        {
          href: `#expiry?item=${encodeURIComponent(item.code)}`,
          className: "dropdown-item d-block border-bottom py-2 text-wrap",
        },
        el(
          "div",
          { className: "d-flex align-items-center justify-content-between gap-2" },
          el("span", { className: "fw-semibold small" }, item.name),
          item.loss > 0 ? el("span", { className: "small text-danger fw-semibold" }, money(item.loss)) : null
        ),
        el(
          "div",
          { className: "small text-muted" },
          item.risk ? `Tồn dư cơ sở ${format(item.risk)} đv` : `${format(item.alerts)} lô cận/quá hạn`
        )
      )
    )
  );
}

async function loadOverview() {
  if (!state.overviewCache) {
    const pending = apiPost(`${state.dataset}/overview`, state.configurations);
    state.overviewCache = pending;
    pending
      .then((ov) => {
        if (ov.datasetName) {
          state.datasetName = ov.datasetName;
          updateDatasetBadge();
        }
        const items = ov.items || [];
        state.navBadges = {
          expiry: items.filter((i) => i.alerts > 0 || i.risk > 0 || i.riskLow > 0).length,
          orders: items.filter((i) => (i.suggestedC || 0) > 0).length,
        };
        buildNav(state.activeRoute);
        updateAlertsBell(ov);
      })
      .catch(() => {
        if (state.overviewCache === pending) state.overviewCache = null;
      });
  }
  return state.overviewCache;
}

async function loadMe() {
  try {
    state.user = await apiGet("me");
  } catch (err) {
    if (err.status === 401) {
      clearSession();
      state.user = await apiGet("me").catch(() => state.user);
    }
  }
  renderUserMenu();
}

async function loadMetaHealthAndProfile() {
  const healthBadge = $("health-status");
  const healthLabel = $("health-label");
  try {
    const [meta, health, profile] = await Promise.all([
      apiGet("meta"),
      apiGet("/health/ready"),
      apiGet("system/profile").catch(() => state.profile),
    ]);
    state.profile = { ...state.profile, ...profile };
    applyProfileUi();
    $("meta-version").textContent = `Phiên bản ${meta.version}`;
    healthBadge.dataset.state = health.status === "Healthy" ? "connected" : "disconnected";
    healthLabel.textContent = health.status === "Healthy" ? "Hệ thống sẵn sàng" : "Cảnh báo";
  } catch {
    healthBadge.dataset.state = "disconnected";
    healthLabel.textContent = "Mất kết nối";
  }
}

const pageCtx = {
  hasPermission,
  isAuthenticated: () => state.user.authenticated,
  openLogin,
  openNewItem,
  openEditItem,
  afterItemDeleted: () => {
    state.selected = "";
    state.overviewCache = null;
    location.hash = "overview";
  },
  getProfile: () => state.profile,
  getDataset: () => state.dataset,
  getConfigs: () => state.configurations,
  getSelected: () => state.selected,
  setDispose: (fn) => {
    state.disposePage = fn;
  },
  refresh: () => {
    state.overviewCache = null;
    render();
  },
  switchDataset: (id, name = "") => {
    state.dataset = id;
    state.datasetName = name;
    state.configurations = {};
    state.selected = "";
    state.overviewCache = null;
    updateDatasetBadge();
    if (location.hash === "#overview") render();
    else location.hash = "overview";
  },
  updateConfig: (code, values) => {
    state.configurations = { ...state.configurations, [code]: values };
    state.overviewCache = null;
  },
};

function showSkeleton() {
  content.replaceChildren(
    el(
      "div",
      { className: "d-flex flex-column gap-3" },
      el("div", { className: "ms-skeleton", style: "height: 120px" }),
      el(
        "div",
        { className: "row g-3" },
        [1, 2, 3, 4].map(() => el("div", { className: "col-6 col-xl-3" }, el("div", { className: "ms-skeleton", style: "height: 86px" })))
      ),
      el("div", { className: "ms-skeleton", style: "height: 240px" })
    )
  );
}

async function render() {
  const current = ++state.requestId;
  const [rawRoute, query] = location.hash.slice(1).split("?", 2);
  const view = Object.hasOwn(VIEWS, rawRoute) ? rawRoute : "overview";
  const meta = VIEWS[view];

  $("page-title").textContent = meta.title;
  $("page-description").textContent = meta.desc;
  document.title = `${meta.title} · Hệ thống Dự báo Nhu cầu & Hỗ trợ Nhập Vật tư Tiêu hao`;
  updateDatasetBadge();
  buildNav(view);

  state.disposePage?.();
  state.disposePage = null;
  content.replaceChildren();
  itemFilter.classList.add("d-none");
  setBanner();

  try {
    if (view === "input") {
      content.append(...renderInput(pageCtx));
      return;
    }
    if (view === "usability") {
      showSkeleton();
      const nodes = await renderUsability(pageCtx);
      if (current !== state.requestId) return;
      content.replaceChildren(...nodes);
      return;
    }
    if (view === "datasets") {
      showSkeleton();
      const nodes = await renderDatasetsManage(pageCtx);
      if (current !== state.requestId) return;
      content.replaceChildren(...nodes);
      return;
    }
    if (view === "users") {
      showSkeleton();
      const nodes = await renderUsers(pageCtx);
      if (current !== state.requestId) return;
      content.replaceChildren(...nodes);
      return;
    }
    if (view === "roles") {
      showSkeleton();
      const nodes = await renderRoles(pageCtx);
      if (current !== state.requestId) return;
      content.replaceChildren(...nodes);
      return;
    }
    if (view === "audit-logs") {
      showSkeleton();
      const nodes = await renderAuditLogs(pageCtx);
      if (current !== state.requestId) return;
      content.replaceChildren(...nodes);
      return;
    }

    showSkeleton();
    const overview = await loadOverview();
    if (current !== state.requestId) return;

    let sections;
    if (view === "overview") {
      sections = renderOverview(overview, pageCtx);
    } else {
      const itemInRoute = new URLSearchParams(query).get("item");
      const codes = new Set(overview.items.map((i) => i.code));
      if (codes.has(itemInRoute)) state.selected = itemInRoute;
      else if (!codes.has(state.selected)) state.selected = overview.items[0].code;

      itemSelect.replaceChildren(
        ...overview.items.map((i) =>
          el("option", { value: i.code }, i.code === i.name ? i.code : `${i.code} · ${i.name}`)
        )
      );
      itemSelect.value = state.selected;
      itemFilter.classList.remove("d-none");

      const code = state.selected;
      const ds = state.dataset;
      const endpoint = (suffix = "", params = null) => {
        const q = new URLSearchParams(params || undefined);
        q.set("code", code);
        return `${ds}/item${suffix}?${q}`;
      };
      const detail = await apiPost(
        endpoint(),
        Object.hasOwn(state.configurations, code) ? state.configurations[code] : null
      );
      if (current !== state.requestId) return;

      if (view === "lots" || view === "expiry") sections = renderStock(detail, view === "expiry", pageCtx);
      else if (view === "forecast") sections = renderForecast(detail, pageCtx);
      else if (view === "orders") sections = await renderOrders(detail, endpoint, pageCtx);
      else if (view === "settings") sections = renderSettings(detail.settings, code, pageCtx, detail);
      else if (view === "sensitivity") sections = renderSensitivity(detail, endpoint, pageCtx);
      else sections = renderAnalysis(view, detail, endpoint, pageCtx);
    }

    if (current === state.requestId) {
      setBanner();
      content.replaceChildren(...sections);
    }
  } catch (err) {
    if (current === state.requestId) {
      content.replaceChildren();
      setBanner(err.message, "danger", () => {
        state.overviewCache = null;
        render();
      });
    }
  }
}

// ----- Event listeners ---------------------------------------------------------------------
$("sidebar-toggle").addEventListener("click", () => {
  const collapsed = shell.classList.toggle("lm-sidebar-collapsed");
  if (window.innerWidth >= 992) {
    try {
      localStorage.setItem(SIDEBAR_MINI_KEY, collapsed ? "1" : "0");
    } catch {
      // ignore
    }
    buildNav(state.activeRoute);
  }
});

if (navSearch) {
  navSearch.addEventListener("input", () => {
    state.navFilter = navSearch.value;
    buildNav(state.activeRoute);
  });
  navSearch.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      const first = buildNav(state.activeRoute);
      if (first) {
        location.hash = first;
        navSearch.value = "";
        state.navFilter = "";
        navSearch.blur();
      }
    } else if (e.key === "Escape") {
      navSearch.value = "";
      state.navFilter = "";
      buildNav(state.activeRoute);
      navSearch.blur();
    }
  });
}

window.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    if (shell.classList.contains("lm-sidebar-collapsed")) {
      shell.classList.remove("lm-sidebar-collapsed");
      buildNav(state.activeRoute);
    }
    navSearch?.focus();
    navSearch?.select();
  }
});

$("sidebar-backdrop")?.addEventListener("click", () => {
  shell.classList.add("lm-sidebar-collapsed");
});

itemSelect.addEventListener("change", () => {
  state.selected = itemSelect.value;
  const route = location.hash.split("?", 1)[0] || "#lots";
  history.replaceState(null, "", `${route}?${new URLSearchParams({ item: state.selected })}`);
  render();
});

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("login-submit");
  const errBox = $("login-error");
  errBox.classList.add("d-none");
  btn.disabled = true;
  const payload = Object.fromEntries(new FormData(e.target));
  try {
    const res = await apiPost("auth/login", payload);
    setToken(res.accessToken);
    setRefreshToken(res.refreshToken || "");
    await loadMe();
    getModal(loginModalEl)?.hide();
    toast(`Xin chào, ${res.user.displayName}!`);
    render();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("d-none");
  } finally {
    btn.disabled = false;
  }
});

$("password-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errBox = $("password-error");
  errBox.classList.add("d-none");
  const payload = Object.fromEntries(new FormData(e.target));
  try {
    await apiPost("auth/change-password", payload);
    getModal(passwordModalEl)?.hide();
    clearSession();
    await loadMe();
    toast("Đã đổi mật khẩu. Vui lòng đăng nhập lại.", "info");
    render();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("d-none");
  }
});

$("profile-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errBox = $("profile-error");
  errBox.classList.add("d-none");
  const payload = Object.fromEntries(new FormData(e.target));
  try {
    state.profile = await apiPut("system/profile", payload);
    applyProfileUi();
    getModal(profileModalEl)?.hide();
    toast("Đã cập nhật thông tin cơ sở y tế.");
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("d-none");
  }
});

$("new-item-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errBox = $("new-item-error");
  errBox.classList.add("d-none");
  const raw = Object.fromEntries(new FormData(e.target));
  const payload = {
    code: raw.code.trim().toUpperCase(),
    name: raw.name.trim(),
    unit: raw.unit.trim(),
    pack: Number(raw.pack),
    cost: Number(raw.cost),
    initialDemand: Number(raw.initialDemand),
    leadWeeks: Number(raw.leadWeeks),
    reserve: Number(raw.reserve),
    moq: Number(raw.moq),
    initialLotCode: raw.initialLotCode?.trim() || null,
    initialLotQty: raw.initialLotQty ? Number(raw.initialLotQty) : null,
    initialLotExpiry: raw.initialLotExpiry || null,
  };
  try {
    if (editingItemCode) {
      await apiPatch(`${state.dataset}/catalog/items/${encodeURIComponent(editingItemCode)}`, {
        name: payload.name,
        unit: payload.unit,
        pack: payload.pack,
        cost: payload.cost,
        initialDemand: payload.initialDemand,
        leadWeeks: payload.leadWeeks,
        reserve: payload.reserve,
        moq: payload.moq,
      });
      getModal(newItemModalEl)?.hide();
      toast(`Đã cập nhật thông tin vật tư ${editingItemCode}.`);
    } else {
      await apiPost(`${state.dataset}/catalog/items`, payload);
      getModal(newItemModalEl)?.hide();
      toast(`Đã thêm vật tư mới ${payload.code} · ${payload.name} (chế độ Khởi tạo).`);
    }
    state.overviewCache = null;
    render();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("d-none");
  }
});

window.addEventListener("hashchange", () => {
  if (window.innerWidth < 992) {
  shell.classList.add("lm-sidebar-collapsed");
} else {
  try {
    if (localStorage.getItem(SIDEBAR_MINI_KEY) === "1") shell.classList.add("lm-sidebar-collapsed");
  } catch {
    // ignore
  }
}
  $("main").scrollTo(0, 0);
  render();
});

if (window.innerWidth < 992) {
  shell.classList.add("lm-sidebar-collapsed");
} else {
  try {
    if (localStorage.getItem(SIDEBAR_MINI_KEY) === "1") shell.classList.add("lm-sidebar-collapsed");
  } catch {
    // ignore
  }
}
await Promise.all([loadMe(), loadMetaHealthAndProfile()]);
await render();

const aiChat = initAiChat({
  getContext: () => ({
    dataset: state.dataset,
    datasetLabel:
      state.dataset === "demo"
        ? state.profile.defaultDatasetLabel
        : state.datasetName || `Kỳ kho ${state.dataset.slice(0, 8)}`,
    selectedItem: state.selected,
    currentRoute: (location.hash.replace(/^#/, "") || "overview"),
    configurations: state.configurations,
  }),
});

window.addEventListener("hashchange", () => aiChat.refreshContext());
itemSelect.addEventListener("change", () => aiChat.refreshContext());
