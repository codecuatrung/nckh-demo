/** Màn hình Tổng quan kho, ngân sách dự trù và xuất báo cáo nghiên cứu. */
import { apiDownloadPost, apiPost } from "/js/api.js";
import { createBudgetComparisonChart, createItemRiskChart } from "/js/chart-overview.js";
import { badge, card, csvButton, dataTable, downloadReportBtn, el, emptyState, format, formatDate, icon, itemLink, money, resultTable, statTile } from "/js/ui.js";

const normalizeText = (v) =>
  String(v || "")
    .toLocaleLowerCase("vi")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replaceAll("đ", "d");

export function renderOverview(overview, ctx) {
  const { items, end, qualityTable, budgetSummary, executiveAnalysis } = overview;
  const flagged = items.filter((i) => i.alerts > 0 || i.risk > 0 || i.riskLow > 0);
  const priorities = [...flagged].sort((a, b) => b.loss - a.loss || b.risk - a.risk || b.alerts - a.alerts);
  const totalAlerts = items.reduce((s, i) => s + i.alerts, 0);
  const totalLoss = items.reduce((s, i) => s + i.loss, 0);
  const riskItems = items.filter((i) => i.risk > 0).length;
  const healthyItems = items.length - flagged.length;
  const profile = ctx.getProfile?.() || {};
  const ds = ctx.getDataset();

  const heroExcelBtn = downloadReportBtn("Xuất Excel (Bảng 15.1–15.7)", "bi-file-earmark-excel", "light", () =>
    apiDownloadPost(`${ds}/reports/excel`, ctx.getConfigs(), `bao_cao_nckh_${ds.slice(0, 8)}.xlsx`)
  );
  const heroPdfBtn = downloadReportBtn("Phiếu dự trù PDF", "bi-file-earmark-pdf", "outline-light", () =>
    apiDownloadPost(`${ds}/reports/pdf`, ctx.getConfigs(), `phieu_de_xuat_${ds.slice(0, 8)}.pdf`)
  );

  // Executive Hero Banner
  const heroBanner = el(
    "section",
    { className: "ms-hero" },
    el(
      "div",
      { className: "d-flex flex-wrap align-items-center justify-content-between gap-3 position-relative", style: "z-index:1" },
      el(
        "div",
        {},
        el("div", { className: "ms-hero-kicker" }, icon("bi-activity"), `${profile.departmentName || "Khoa Dược · Vật tư Y tế"} · Chốt kỳ ${formatDate(end)}`),
        el("h2", { className: "ms-hero-title" }, profile.unitName || "Hệ thống Dự trù Kinh phí & Quản lý Vật tư Tiêu hao"),
        el(
          "p",
          { className: "ms-hero-sub" },
          `Đang theo dõi ${format(items.length)} mã vật tư với tổng giá trị tồn khả dụng ${money(budgetSummary?.totalStockValue || 0)}. ` +
            (flagged.length ? `Có ${format(flagged.length)} mã cần rà soát hạn dùng & tồn dư FEFO.` : "Toàn bộ vật tư trong ngưỡng an toàn.")
        ),
        el(
          "div",
          { className: "d-flex flex-wrap gap-2 mt-3" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-sm btn-warning fw-semibold",
              onClick: () => (ctx.hasPermission("datasets.manage") ? ctx.openNewItem() : ctx.openLogin()),
            },
            icon("bi-plus-circle", "me-1"),
            "Thêm vật tư mới"
          ),
          heroExcelBtn,
          heroPdfBtn,
          el("a", { href: "#input", className: "btn btn-sm btn-outline-light" }, icon("bi-cloud-arrow-up", "me-1"), "Nạp dữ liệu"),
          el("a", { href: "#usability", className: "btn btn-sm btn-outline-light" }, icon("bi-clipboard2-check", "me-1"), "Thử nghiệm SUS")
        )
      ),
      budgetSummary
        ? el(
            "div",
            { className: "ms-hero-stat text-end" },
            el("div", { className: "ms-hero-stat-label" }, "Dự trù kỳ tới · Phương án C"),
            el("div", { className: "ms-hero-stat-value mt-1" }, money(budgetSummary.budgetC)),
            el(
              "div",
              { className: "small mt-1", style: "color:#a7f3d0" },
              icon("bi-piggy-bank", "me-1"),
              budgetSummary.savingVsA >= 0
                ? `Tiết kiệm ${money(budgetSummary.savingVsA)} so với PA A`
                : `Chênh lệch ${money(Math.abs(budgetSummary.savingVsA))} so với PA A`
            )
          )
        : null
    )
  );

  const kpiRow = el(
    "div",
    { className: "row g-3 mb-3" },
    el(
      "div",
      { className: "col-6 col-xl-3" },
      statTile({
        label: "Tổng mã vật tư",
        value: format(items.length),
        iconName: "bi-box-seam",
        iconBg: "bg-primary-subtle text-primary",
        sub: `Giá trị tồn: ${money(budgetSummary?.totalStockValue || 0)}`,
      })
    ),
    el(
      "div",
      { className: "col-6 col-xl-3" },
      statTile({
        label: "Lô cận / quá hạn",
        value: format(totalAlerts),
        iconName: "bi-hourglass-split",
        iconBg: totalAlerts > 0 ? "bg-warning-subtle text-warning" : "bg-success-subtle text-success",
        sub: `${format(flagged.length)}/${format(items.length)} mã cần rà soát`,
      })
    ),
    el(
      "div",
      { className: "col-6 col-xl-3" },
      statTile({
        label: "Mã có nguy cơ tồn dư (CS)",
        value: format(riskItems),
        iconName: "bi-exclamation-triangle",
        iconBg: riskItems > 0 ? "bg-danger-subtle text-danger" : "bg-success-subtle text-success",
        sub: "Ước tính theo FEFO 3 kịch bản",
      })
    ),
    el(
      "div",
      { className: "col-6 col-xl-3" },
      statTile({
        label: "Giá trị tồn dư dự kiến",
        value: money(totalLoss),
        iconName: "bi-cash-coin",
        iconBg: totalLoss > 0 ? "bg-warning-subtle text-warning" : "bg-info-subtle text-info",
        sub: "Kịch bản nhu cầu cơ sở",
      })
    )
  );

  // 2 biểu đồ trực quan song song (Kinh phí A/B/C & Tồn kho vs Rủi ro)
  const disposers = [];
  let chartsRow = null;
  if (budgetSummary) {
    const bChart = createBudgetComparisonChart(budgetSummary);
    const rChart = createItemRiskChart(items);
    disposers.push(bChart.disconnect, rChart.disconnect);
    chartsRow = el(
      "div",
      { className: "row g-3 mb-3" },
      el(
        "div",
        { className: "col-lg-6" },
        card({
          title: "So sánh dự trù kinh phí nhập hàng kỳ tới (₫)",
          subtitle: `PA C khuyến nghị tiết kiệm ${money(Math.max(0, budgetSummary.savingVsA))} so với cách tính trung bình (PA A)`,
          body: bChart.chart,
        })
      ),
      el(
        "div",
        { className: "col-lg-6" },
        card({
          title: "Giá trị tồn kho & nguy cơ tồn dư theo mã vật tư",
          subtitle: "Thanh xám: giá trị tồn hiện có · Thanh đỏ: giá trị có nguy cơ hết hạn (kịch bản cơ sở)",
          body: rChart.chart,
        })
      )
    );
  }
  if (disposers.length) ctx.setDispose(() => disposers.forEach((fn) => fn()));

  const total = Math.max(items.length, 1);
  const statusCard = card({
    className: "mb-3",
    body: el(
      "div",
      {},
      el(
        "div",
        { className: "d-flex flex-wrap align-items-center justify-content-between gap-2 mb-2" },
        el("span", { className: "fw-semibold small" }, "Phân bố tình trạng hạn dùng toàn kho"),
        el(
          "div",
          { className: "d-flex flex-wrap gap-3 small text-muted" },
          el("span", {}, el("span", { className: "lm-dot lm-dot-good" }), `Thấp / an toàn: ${healthyItems}`),
          el("span", {}, el("span", { className: "lm-dot lm-dot-warn" }), `Trung bình: ${Math.max(0, flagged.length - riskItems)}`),
          el("span", {}, el("span", { className: "lm-dot lm-dot-danger" }), `Cao (tồn dư cơ sở): ${riskItems}`)
        )
      ),
      el(
        "div",
        { className: "lm-statusbar" },
        healthyItems > 0 ? el("div", { className: "lm-seg lm-seg-good", style: `width:${(healthyItems * 100) / total}%` }) : null,
        flagged.length - riskItems > 0
          ? el("div", { className: "lm-seg lm-seg-warn", style: `width:${((flagged.length - riskItems) * 100) / total}%` })
          : null,
        riskItems > 0 ? el("div", { className: "lm-seg lm-seg-danger", style: `width:${(riskItems * 100) / total}%` }) : null
      )
    ),
  });

  const searchInput = el("input", {
    type: "search",
    className: "form-control form-control-sm",
    placeholder: "Tìm mã hoặc tên vật tư…",
    style: "max-width: 230px",
  });
  const onlyAlertCheck = el("input", { type: "checkbox", className: "form-check-input", id: "ov-only-alert" });
  const countBadge = el("span", { className: "badge text-bg-light border" }, `${items.length}/${items.length} mã`);
  const tableHost = el("div");
  let visible = items;

  const csvHeaders = ["Mã", "Vật tư", "Nhóm nhu cầu", "Tồn khả dụng", "Chờ về", "Dự báo tuần tới", "Đề xuất PA C", "Dự trù PA C (₫)", "Tuần đủ dùng", "Lô cận/quá hạn", "Giá trị tồn dư (₫)"];
  const headers = ["Vật tư", "Nhóm nhu cầu", "Tồn khả dụng", "Dự báo", "Dự trù PA C", "Cảnh báo", "Thao tác"];

  function applyFilter() {
    const q = normalizeText(searchInput.value.trim());
    visible = (onlyAlertCheck.checked ? flagged : items).filter((i) => normalizeText(i.code + " " + i.name).includes(q));
    countBadge.textContent = `${visible.length}/${items.length} mã`;
    const rows = visible.map((item) => {
      const identity = el(
        "div",
        {},
        itemLink("lots", item.code, item.name),
        el(
          "div",
          { className: "text-muted small mono" },
          item.code + (item.pendingQty > 0 ? ` · chờ về +${format(item.pendingQty)}` : "")
        )
      );
      const grpBadge = item.forecastMode && item.forecastMode !== "random-forest"
        ? badge(item.forecastMode === "cold-start" ? "Mới · Khởi tạo" : `Tích lũy (${item.observedWeeks}/52t)`, "warning")
        : badge(item.demandGroup || "—", item.demandGroup === "Nhu cầu đều" ? "light" : "info");
      const alertLabel = item.risk > 0 ? `Cao · dư ${format(item.risk)}` : item.alerts ? `${format(item.alerts)} lô cận/quá hạn` : "Trung bình";
      const statusCell =
        item.alerts || item.risk || item.riskLow
          ? itemLink("expiry", item.code, badge(alertLabel, item.risk > 0 ? "danger" : "warning"))
          : badge("Thấp", "success");
      const budgetCell = el(
        "div",
        {},
        el("div", { className: "fw-semibold" }, money(item.budgetC)),
        el("div", { className: "text-muted small" }, `${format(item.suggestedC)} đv`)
      );
      const quickActions = el(
        "div",
        { className: "btn-group btn-group-sm" },
        el("a", { href: `#forecast?item=${encodeURIComponent(item.code)}`, className: "btn btn-outline-primary", title: "Dự báo 3 kịch bản" }, icon("bi-graph-up-arrow")),
        el("a", { href: `#orders?item=${encodeURIComponent(item.code)}`, className: "btn btn-outline-success", title: "Gợi ý nhập" }, icon("bi-cart-check")),
        el("a", { href: `#sensitivity?item=${encodeURIComponent(item.code)}`, className: "btn btn-outline-secondary", title: "Phân tích độ nhạy" }, icon("bi-sliders2-vertical"))
      );
      return [identity, grpBadge, format(item.available), format(item.prediction), budgetCell, statusCell, quickActions];
    });
    tableHost.replaceChildren(
      dataTable(headers, rows, {
        emptyMessage: "Không tìm thấy vật tư phù hợp. Hãy đổi từ khóa hoặc bỏ bộ lọc.",
        numericCols: [2, 3, 4],
      })
    );
  }
  searchInput.addEventListener("input", applyFilter);
  onlyAlertCheck.addEventListener("change", applyFilter);
  applyFilter();

  const excelBtn = downloadReportBtn("Excel NCKH (Bảng 15.1–15.7)", "bi-file-earmark-excel", "success", () =>
    apiDownloadPost(`${ds}/reports/excel`, ctx.getConfigs(), `bao_cao_nckh_${ds.slice(0, 8)}.xlsx`)
  );
  const pdfBtn = downloadReportBtn("Phiếu dự trù (PDF)", "bi-file-earmark-pdf", "outline-danger", () =>
    apiDownloadPost(`${ds}/reports/pdf`, ctx.getConfigs(), `phieu_de_xuat_${ds.slice(0, 8)}.pdf`)
  );

  const toolbar = el(
    "div",
    { className: "d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3" },
    el(
      "div",
      { className: "d-flex flex-wrap align-items-center gap-3" },
      searchInput,
      el("div", { className: "form-check mb-0" }, onlyAlertCheck, el("label", { className: "form-check-label small", for: "ov-only-alert" }, "Chỉ có cảnh báo"))
    ),
    el(
      "div",
      { className: "d-flex flex-wrap align-items-center gap-2" },
      countBadge,
      csvButton(
        csvHeaders,
        () => visible.map((i) => [i.code, i.name, i.demandGroup, i.available, i.pendingQty, i.prediction, i.suggestedC, i.budgetC, i.coverage, i.alerts, i.loss]),
        "tong_quan_kho.csv"
      ),
      excelBtn,
      pdfBtn,
      el("button", { type: "button", className: "btn btn-sm btn-outline-primary", onClick: () => ctx.refresh() }, icon("bi-arrow-clockwise"))
    )
  );

  const inventoryCard = card({
    title: "Danh mục tồn kho",
    body: el("div", {}, toolbar, tableHost),
    footer: "Tuần đủ dùng = tồn khả dụng ÷ dự báo tuần tới. Nhóm nhu cầu phân loại tự động theo ADI & CV² (Syntetos–Boylan).",
  });

  const priorityBody = priorities.length
    ? el(
        "div",
        {},
        priorities.slice(0, 6).map((item) => {
          const detail = item.risk
            ? `Tồn dư cơ sở ${format(item.risk)} đv (thấp: ${format(item.riskLow)})`
            : `${format(item.alerts)} lô cận/quá hạn`;
          return el(
            "a",
            {
              href: `#expiry?item=${encodeURIComponent(item.code)}`,
              className: "ms-priority-item",
            },
            el(
              "div",
              { className: "me-2 min-w-0" },
              el("div", { className: "fw-semibold small text-truncate" }, item.name),
              el("div", { className: "text-muted", style: "font-size:0.78rem" }, detail)
            ),
            el(
              "div",
              { className: "text-end text-nowrap" },
              item.loss > 0 ? el("div", { className: "fw-bold text-danger small" }, money(item.loss)) : null,
              el("span", { className: "text-primary small fw-semibold" }, "Chi tiết ", icon("bi-arrow-right"))
            )
          );
        })
      )
    : emptyState("Chưa có cảnh báo trong kỳ.", "bi-check-circle");

  const priorityCard = card({
    title: "Ưu tiên rà soát",
    subtitle: "Xếp theo giá trị tồn dư dự kiến (kịch bản cơ sở)",
    body: priorityBody,
  });

  const mainGrid = el(
    "div",
    { className: "row g-3" },
    el("div", { className: "col-12 col-xl-8" }, inventoryCard),
    el("div", { className: "col-12 col-xl-4" }, priorityCard)
  );

  const execHost = el("div", { className: "mt-3" });
  apiPost(`${ds}/analytics/executive`, ctx.getConfigs())
    .then((exec) => {
      if (!exec) return;
      const hs = exec.healthScore;
      const pillars = Object.values(hs.breakdown || {}).map((p) => {
        const pct = Math.round((p.score / Math.max(1, p.max)) * 100);
        return el(
          "div",
          { className: "mb-2" },
          el(
            "div",
            { className: "d-flex justify-content-between small mb-1" },
            el("span", { className: "fw-semibold" }, p.label),
            el("span", { className: "mono text-muted" }, `${p.score}/${p.max} đ`)
          ),
          el(
            "div",
            { className: "progress", style: "height:7px" },
            el("div", {
              className: `progress-bar bg-${pct >= 80 ? "success" : pct >= 55 ? "primary" : "warning"}`,
              style: `width:${pct}%`,
            })
          )
        );
      });

      const healthCard = card({
        title: "Chỉ số sức khỏe kho",
        subtitle: "Hạn dùng · Độ phủ · Ngân sách · Dữ liệu",
        actions: badge(`${hs.total}/100 · ${hs.grade}`, hs.variant),
        body: el("div", {}, ...pillars),
      });

      const anomalyBody = exec.anomalies?.length
        ? el(
            "div",
            { className: "list-group list-group-flush" },
            exec.anomalies.slice(0, 5).map((an) =>
              el(
                "div",
                { className: "list-group-item px-0 py-2 d-flex justify-content-between align-items-start gap-2" },
                el(
                  "div",
                  { className: "min-w-0" },
                  el("div", { className: "fw-semibold small" }, an.code, " · ", an.directionLabel, " (", an.week, ")"),
                  el("div", { className: "text-muted", style: "font-size:0.78rem" }, an.note)
                ),
                badge(an.severity, an.severity === "Cao" ? "danger" : "warning")
              )
            )
          )
        : emptyState("Không phát hiện tuần tiêu thụ đột biến bất thường trong 26 tuần gần đây.", "bi-shield-check");

      const anomalyCard = card({
        title: "Bất thường tiêu thụ (26 tuần gần đây)",
        subtitle: "Phát hiện tuần tăng/giảm đột biến theo Modified Z-Score",
        body: anomalyBody,
      });

      const abcRows = (exec.abcXyz?.items || []).map((r) => ({
        "Mã": r.code,
        "Vật tư": r.name,
        "Phân nhóm": r.segment,
        "Tỷ trọng GT/năm": `${r.valueSharePct}%`,
        "Hệ số CV": r.cv ?? "—",
        "Chiến lược tồn kho khuyến nghị": r.strategy,
      }));
      const abcCard = card({
        className: "mt-3",
        title: "Phân nhóm ABC-XYZ theo vật tư",
        subtitle: `Giá trị tiêu thụ ước tính/năm: ${money(exec.abcXyz?.totalAnnualValue || 0)}`,
        body: resultTable(abcRows),
      });

      execHost.replaceChildren(
        el(
          "div",
          { className: "row g-3" },
          el("div", { className: "col-12 col-lg-5" }, healthCard),
          el("div", { className: "col-12 col-lg-7" }, anomalyCard)
        ),
        abcCard
      );
    })
    .catch(() => {
      // Giữ trang Tổng quan mượt nếu phân tích điều hành đang tải
    });

  let deepInsightCard = null;
  if (executiveAnalysis) {
    const score = Number(executiveAnalysis.healthScore ?? 0);
    const scoreTone = score >= 80 ? "success" : score >= 60 ? "warning" : "danger";
    const abc = executiveAnalysis.abcBreakdown || {};
    const abcA = abc.A || { count: 0, sharePct: 0, codes: [] };
    const abcB = abc.B || { count: 0, sharePct: 0 };
    const abcC = abc.C || { count: 0, sharePct: 0 };
    const riskSum = executiveAnalysis.riskSummary || {};
    const priorityTone = (p) => (p === "urgent" ? "danger" : p === "warning" ? "warning" : "info");
    const priorityLabel = (p) => (p === "urgent" ? "Khẩn cấp" : p === "warning" ? "Cảnh báo" : "Theo dõi");

    deepInsightCard = card({
      className: "mb-3 border-primary-subtle",
      title: "Phân tích chuyên sâu & Hành động ưu tiên",
      subtitle: "Tổng hợp định lượng tự động từ backend (Pareto ABC · Độ phủ · Xu hướng · FEFO)",
      actions: badge(`Sức khỏe kho: ${score}/100 · ${executiveAnalysis.healthLabel || ""}`, scoreTone),
      body: el(
        "div",
        { className: "row g-3" },
        el(
          "div",
          { className: "col-12 col-lg-6" },
          el("div", { className: "small fw-semibold text-uppercase text-muted mb-2" }, icon("bi-bar-chart-line", "me-1 text-primary"), "Nhận định định lượng chính"),
          el(
            "ul",
            { className: "mb-3 ps-3 small d-flex flex-column gap-1" },
            (executiveAnalysis.keyInsights || []).map((txt) => el("li", {}, txt))
          ),
          el(
            "div",
            { className: "d-flex flex-wrap gap-2 small" },
            badge(`Nhóm A: ${abcA.count} mã (${abcA.sharePct}%)`, "primary"),
            badge(`Nhóm B: ${abcB.count} mã (${abcB.sharePct}%)`, "info"),
            badge(`Nhóm C: ${abcC.count} mã (${abcC.sharePct}%)`, "secondary"),
            riskSum.stockoutCount ? badge(`Độ phủ thấp: ${riskSum.stockoutCount} mã`, "warning") : null,
            riskSum.expiryRiskCount ? badge(`Hết hạn (CS): ${riskSum.expiryRiskCount} mã (${riskSum.lossPctOfStock}% tồn)`, "danger") : null
          )
        ),
        el(
          "div",
          { className: "col-12 col-lg-6" },
          el("div", { className: "small fw-semibold text-uppercase text-muted mb-2" }, icon("bi-lightning-charge", "me-1 text-warning"), "Hành động ưu tiên ngay"),
          (executiveAnalysis.priorityActions || []).length
            ? el(
                "div",
                { className: "list-group list-group-flush" },
                executiveAnalysis.priorityActions.map((act) =>
                  el(
                    "div",
                    { className: "list-group-item px-0 py-2 d-flex justify-content-between align-items-start gap-2" },
                    el(
                      "div",
                      { className: "min-w-0" },
                      el(
                        "div",
                        { className: "small fw-semibold d-flex flex-wrap align-items-center gap-1" },
                        badge(priorityLabel(act.priority), priorityTone(act.priority)),
                        itemLink(act.code, act.route || "orders", ctx),
                        el("span", {}, `· ${act.title}`)
                      ),
                      el("div", { className: "text-muted mt-1", style: "font-size:0.78rem" }, act.detail)
                    ),
                    act.impactValue ? el("span", { className: "small fw-semibold text-nowrap text-dark" }, money(act.impactValue)) : null
                  )
                )
              )
            : emptyState("Chưa có hành động khẩn cấp — toàn bộ vật tư đang trong ngưỡng kiểm soát.", "bi-check-circle")
        )
      ),
    });
  }

  const nodes = [heroBanner, kpiRow, deepInsightCard, chartsRow, statusCard, mainGrid, execHost].filter(Boolean);
  if (qualityTable && qualityTable.length) {
    nodes.push(
      card({
        className: "mt-3",
        title: "Bảng 15.2 · Kết quả kiểm tra chất lượng dữ liệu 5 bảng",
        subtitle: "Tổng hợp từ quy trình chuẩn hóa theo Phụ lục 2A",
        body: resultTable(qualityTable),
      })
    );
  }
  return nodes;
}
