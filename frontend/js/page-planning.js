/** Màn hình Dự báo nhu cầu 3 kịch bản và Gợi ý nhập hàng A/B/C. */
import { apiDownloadPost, apiGet, apiPost } from "/js/api.js";
import { actualColor, bandFill, createForecastChart, forecastColor } from "/js/chart-forecast.js";
import { badge, card, csvButton, dataTable, downloadReportBtn, el, format, formatDate, formatDateTime, icon, money, statTile, toast } from "/js/ui.js";

export function renderForecast(detail, ctx) {
  const past = detail.weeks.map((date, i) => ({ date, value: detail.demand[i], forecast: false }));
  const future = detail.dates.map((date, i) => ({
    date,
    value: detail.predictions[i],
    low: detail.predictionsLow?.[i],
    high: detail.predictionsHigh?.[i],
    forecast: true,
  }));
  const points = [...past.slice(-26), ...future.slice(0, 12)];
  const { chart, disconnect } = createForecastChart(points, format, formatDate);
  ctx.setDispose(disconnect);

  const headers = ["Tuần", "Thực tế", "Dự báo (Cơ sở)", "Kịch bản thấp", "Kịch bản cao"];
  const allRows = [...past, ...future].map(({ date, value, forecast, low, high }) => [
    date,
    forecast ? null : value,
    forecast ? value : null,
    forecast ? low : null,
    forecast ? high : null,
  ]);
  const displayed = points.map(({ date, value, forecast, low, high }) => [
    formatDate(date),
    forecast ? null : format(value),
    forecast ? format(value) : null,
    forecast ? format(low) : null,
    forecast ? format(high) : null,
  ]);

  const legend = el(
    "div",
    { className: "d-flex flex-wrap align-items-center gap-3 small" },
    el("span", {}, el("span", { className: "lm-legend-dot", style: `background:${actualColor}` }), "Thực tế"),
    el("span", {}, el("span", { className: "lm-legend-dot", style: `background:${forecastColor}` }), "Dự báo cơ sở"),
    el("span", {}, el("span", { className: "lm-legend-dot border", style: `background:${bandFill}` }), "Dải Thấp – Cao (phân vị sai số)")
  );

  const q = detail.residualQuantiles;
  const note = q
    ? `Dải kịch bản Thấp/Cao tính từ phân vị 10% (${format(q.q10)}) và 90% (${format(q.q90)}) của sai số lịch sử — không phải khoảng xác suất đã hiệu chỉnh.`
    : "";

  const modeAlert =
    detail.forecastMode && detail.forecastMode !== "random-forest"
      ? el(
          "div",
          { className: "alert alert-warning d-flex align-items-center gap-2 small mb-3" },
          icon("bi-stars", "fs-5"),
          el(
            "div",
            {},
            el("strong", {}, detail.forecastModeLabel),
            " — Hệ thống tự động giữ ổn định dự báo FEFO và sẽ chuyển sang Random Forest khi vật tư tích lũy đủ 52 tuần dữ liệu (đúng Mục 14.3 Đề cương)."
          )
        )
      : null;

  return [
    modeAlert,
    card({
      className: "mb-3",
      title: "Hình 2 · Biểu đồ nhu cầu thực tế và dự báo 3 kịch bản theo tuần",
      subtitle: `${detail.forecastModeLabel || "Random Forest"} · 26 tuần gần nhất và 12 tuần dự báo`,
      actions: legend,
      body: chart,
      footer: note,
    }),
    card({
      title: "Bảng số liệu dự báo 3 kịch bản",
      subtitle: "Tệp CSV xuất bao gồm toàn bộ lịch sử và toàn bộ kỳ dự báo",
      actions: csvButton(headers, allRows, "du_bao_3_kich_ban.csv"),
      body: dataTable(headers, displayed, { numericCols: [1, 2, 3, 4] }),
    }),
  ].filter(Boolean);
}

export async function renderOrders(detail, endpoint, ctx) {
  const historyHost = el("div");
  const headers = ["Tuần kế hoạch", "Đề xuất", "Sau rà soát", "Người duyệt", "Ghi chú", "Lưu lúc"];

  async function loadHistory() {
    const rows = await apiGet(endpoint("/reviews"));
    const tableRows = rows.map((r) => [
      formatDate(r.planningWeek),
      format(r.suggested),
      format(r.approved),
      r.reviewer || "—",
      r.note || "—",
      formatDateTime(r.createdAt),
    ]);
    historyHost.replaceChildren(
      card({
        title: "Lịch sử rà soát quyết định nhập hàng",
        actions: rows.length
          ? csvButton(
              headers,
              rows.map((r) => [r.planningWeek, r.suggested, r.approved, r.reviewer, r.note, r.createdAt]),
              "lich_su_ra_soat.csv"
            )
          : null,
        body: dataTable(headers, tableRows, { emptyMessage: "Chưa có quyết định cho vật tư này.", numericCols: [1, 2] }),
      })
    );
  }
  await loadHistory();

  const policies = [
    ["A", "Phương án A · Trung bình lịch sử", "bg-secondary-subtle text-secondary"],
    ["B", "Phương án B · Random Forest", "bg-info-subtle text-info"],
    ["C", "Phương án C · Xét hạn dùng (Khuyến nghị)", "bg-primary-subtle text-primary"],
  ];
  const policyRow = el(
    "div",
    { className: "row g-3 mb-3" },
    policies.map(([key, label, tone]) =>
      el(
        "div",
        { className: "col-md-4" },
        statTile({
          label,
          value: `${format(detail.suggestions[key])} đv`,
          iconName: key === "C" ? "bi-stars" : "bi-calculator",
          iconBg: tone,
        })
      )
    )
  );

  // Khung giải thích quyết định minh bạch & Phân tích chuyên sâu (Mục 14.9 & 14.12)
  const exp = detail.explanation;
  const deep = detail.deepAnalysis;
  const ds = ctx.getDataset();
  const priorityTone = (p) => (p === "urgent" ? "danger" : p === "warning" ? "warning" : "info");
  const priorityLabel = (p) => (p === "urgent" ? "Khẩn cấp" : p === "warning" ? "Cảnh báo" : "Khuyến nghị");

  const deepBlocks = deep
    ? el(
        "div",
        { className: "row g-3 mt-1 mb-3" },
        el(
          "div",
          { className: "col-12 col-lg-4" },
          el(
            "div",
            { className: "p-3 rounded-3 border bg-light-subtle h-100" },
            el("div", { className: "small fw-bold text-primary mb-1" }, icon("bi-graph-up", "me-1"), "1. Xu hướng & Đặc trưng nhu cầu"),
            el("div", { className: "small fw-semibold mb-1" }, deep.demandTrend?.label || "—"),
            el(
              "div",
              { className: "small text-muted mb-1" },
              `TB 4 tuần gần nhất: ${format(deep.demandTrend?.recent4wAvg, 1)} đv/t` +
                (deep.demandTrend?.prev12wAvg != null ? ` · Giai đoạn trước: ${format(deep.demandTrend.prev12wAvg, 1)} đv/t` : "") +
                ` · Biến động: ${deep.demandTrend?.volatilityLevel || "—"} (CV=${deep.demandTrend?.cv ?? "—"})`
            ),
            el("div", { className: "text-muted", style: "font-size:0.78rem" }, deep.demandTrend?.demandGroupNote || "")
          )
        ),
        el(
          "div",
          { className: "col-12 col-lg-4" },
          el(
            "div",
            { className: "p-3 rounded-3 border bg-light-subtle h-100" },
            el("div", { className: "small fw-bold text-success mb-1" }, icon("bi-scale", "me-1"), "2. Cân đối cung – cầu & PA C"),
            el(
              "div",
              { className: "small fw-semibold mb-1" },
              `Nhu cầu ${deep.supplyBalance?.protectionWeeks} tuần: ${format(deep.supplyBalance?.protectionDemandLow, 1)} / ${format(deep.supplyBalance?.protectionDemandBase, 1)} / ${format(deep.supplyBalance?.protectionDemandHigh, 1)} đv`
            ),
            el(
              "div",
              { className: "small text-muted mb-1" },
              `Nguồn cung (tồn + chờ về): ${format(deep.supplyBalance?.totalSupply)} đv · Chênh lệch ròng: `,
              el(
                "strong",
                { className: (deep.supplyBalance?.netGap || 0) > 0 ? "text-danger" : "text-success" },
                `${(deep.supplyBalance?.netGap || 0) > 0 ? "+" : ""}${format(deep.supplyBalance?.netGap, 1)} đv`
              ),
              ` · Rủi ro thiếu hàng: `,
              badge(deep.supplyBalance?.stockoutRisk || "—", deep.supplyBalance?.stockoutRisk === "Cao" ? "danger" : deep.supplyBalance?.stockoutRisk === "Trung bình" ? "warning" : "success")
            ),
            el("div", { className: "text-muted", style: "font-size:0.78rem" }, deep.supplyBalance?.policyComparisonNote || "")
          )
        ),
        el(
          "div",
          { className: "col-12 col-lg-4" },
          el(
            "div",
            { className: "p-3 rounded-3 border bg-light-subtle h-100" },
            el("div", { className: "small fw-bold text-warning mb-1" }, icon("bi-hourglass-split", "me-1"), "3. Cấu trúc hạn dùng & FEFO"),
            el(
              "div",
              { className: "small fw-semibold mb-1" },
              `Cận hạn ≤ ${deep.expiryAnalysis?.nearExpiryDays} ngày: ${format(deep.expiryAnalysis?.nearExpiryQty)} đv (${deep.expiryAnalysis?.nearExpiryPct ?? 0}% tồn)`
            ),
            el("div", { className: "small text-muted mb-1" }, deep.expiryAnalysis?.summary || "—"),
            deep.expiryAnalysis?.topRiskLot
              ? el(
                  "div",
                  { className: "text-danger", style: "font-size:0.78rem" },
                  `Lô cần chú ý nhất: ${deep.expiryAnalysis.topRiskLot.code} (còn ${deep.expiryAnalysis.topRiskLot.remaining} ngày)`
                )
              : null
          )
        )
      )
    : null;

  const recBlock =
    deep?.recommendations?.length
      ? el(
          "div",
          { className: "mb-2" },
          el("div", { className: "small fw-semibold text-muted mb-1" }, icon("bi-check2-circle", "me-1 text-primary"), "Khuyến nghị hành động cụ thể:"),
          el(
            "div",
            { className: "d-flex flex-column gap-1" },
            deep.recommendations.map((rec) =>
              el(
                "div",
                { className: "small d-flex flex-wrap align-items-baseline gap-2" },
                badge(priorityLabel(rec.priority), priorityTone(rec.priority)),
                el("strong", {}, `${rec.title}:`),
                el("span", { className: "text-muted" }, rec.detail)
              )
            )
          )
        )
      : null;

  const explainCard = card({
    className: "mb-3 border-primary-subtle",
    title: "Phân tích chuyên sâu & Căn cứ gợi ý nhập hàng",
    actions: downloadReportBtn("Xuất Phiếu đề xuất (PDF)", "bi-file-earmark-pdf", "outline-danger", () =>
      apiDownloadPost(`${ds}/reports/pdf`, ctx.getConfigs(), `phieu_de_xuat_${ds.slice(0, 8)}.pdf`)
    ),
    body: el(
      "div",
      {},
      el("p", { className: "mb-2 small" }, exp.summary),
      el(
        "div",
        { className: "row g-2 small text-muted mb-2" },
        el("div", { className: "col-6 col-md-2" }, "Nhu cầu bảo vệ: ", el("strong", { className: "text-dark" }, format(exp.protectionDemand))),
        el("div", { className: "col-6 col-md-2" }, "Tồn khả dụng: ", el("strong", { className: "text-dark" }, format(exp.available))),
        el("div", { className: "col-6 col-md-2" }, "Hàng chờ về: ", el("strong", { className: "text-primary" }, format(exp.pendingInbound))),
        el("div", { className: "col-6 col-md-2" }, "Tồn dự phòng: ", el("strong", { className: "text-dark" }, format(exp.reserve))),
        el("div", { className: "col-6 col-md-2" }, "Quy cách / MOQ: ", el("strong", { className: "text-dark" }, `${exp.pack} / ${exp.moq || "—"}`)),
        el("div", { className: "col-6 col-md-2" }, "Mục tiêu đáp ứng: ", el("strong", { className: "text-success" }, `${exp.targetFillRate}%`))
      ),
      deepBlocks,
      recBlock,
      el("div", { className: "small text-muted fst-italic" }, icon("bi-shield-check", "me-1 text-primary"), exp.disclaimer)
    ),
  });

  const canApprove = ctx.hasPermission("orders.approve");
  let reviewBody;
  if (!canApprove) {
    reviewBody = el(
      "div",
      { className: "alert alert-info d-flex flex-wrap align-items-center justify-content-between gap-2 mb-0" },
      el("span", {}, icon("bi-lock", "me-2"), "Vui lòng đăng nhập tài khoản Thủ kho / Quản trị để lưu quyết định nhập hàng."),
      el(
        "button",
        { type: "button", className: "btn btn-sm btn-primary", onClick: () => ctx.openLogin() },
        icon("bi-box-arrow-in-right", "me-1"),
        "Đăng nhập"
      )
    );
  } else {
    const approvedInput = el("input", {
      type: "number",
      className: "form-control",
      name: "approved",
      value: detail.suggestions.C,
      min: 0,
      step: detail.settings.pack,
      required: true,
    });
    const noteInput = el("textarea", { className: "form-control", name: "note", rows: 2, maxlength: 1000 });
    const feedback = el("div", { className: "small" });
    const submitBtn = el("button", { type: "submit", className: "btn btn-primary" }, icon("bi-check2-circle", "me-1"), "Lưu quyết định");
    const form = el(
      "form",
      {},
      el(
        "div",
        { className: "row g-3 mb-3" },
        el("div", { className: "col-md-4" }, el("label", { className: "form-label" }, `Lượng nhập sau rà soát (bội số ${detail.settings.pack})`), approvedInput),
        el("div", { className: "col-md-8" }, el("label", { className: "form-label" }, "Ghi chú (bắt buộc nếu điều chỉnh khác đề xuất)"), noteInput)
      ),
      el("div", { className: "d-flex align-items-center gap-3" }, submitBtn, feedback)
    );
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const approved = Number(approvedInput.value);
      const note = noteInput.value.trim();
      if (approved !== detail.suggestions.C && !note) {
        feedback.className = "small text-danger";
        feedback.textContent = "Nhập lý do khi điều chỉnh lượng đề xuất.";
        return;
      }
      submitBtn.disabled = true;
      feedback.textContent = "";
      try {
        await apiPost(endpoint("/reviews"), { settings: detail.settings, approved, note });
        toast("Đã lưu quyết định nhập hàng.");
        noteInput.value = "";
        await loadHistory();
      } catch (err) {
        feedback.className = "small text-danger";
        feedback.textContent = err.message;
      } finally {
        submitBtn.disabled = false;
      }
    });
    reviewBody = form;
  }

  // Khối tối ưu phân bổ theo trần ngân sách (budgetCap)
  const capInput = el("input", {
    type: "number",
    className: "form-control form-control-sm",
    min: "1000",
    step: "100000",
    placeholder: "Ví dụ: 50000000",
  });
  const capBtn = el("button", { type: "submit", className: "btn btn-sm btn-outline-primary text-nowrap" }, icon("bi-sliders", "me-1"), "Phân bổ ưu tiên");
  const capOut = el("div", { className: "mt-3" });
  const capForm = el(
    "form",
    { className: "d-flex flex-wrap align-items-end gap-2" },
    el(
      "div",
      { className: "flex-grow-1", style: "min-width: 220px" },
      el("label", { className: "form-label small mb-1 fw-semibold" }, "Trần ngân sách tối đa kỳ này (₫)"),
      capInput
    ),
    capBtn
  );
  capForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const capVal = Number(capInput.value);
    if (!Number.isFinite(capVal) || capVal <= 0) {
      toast("Nhập trần ngân sách lớn hơn 0.", "warning");
      return;
    }
    capBtn.disabled = true;
    try {
      const res = await apiPost(`${ds}/budget-optimize`, {
        budgetCap: capVal,
        configurations: ctx.getConfigs(),
      });
      const rows = (res.items || []).map((r) => [
        `#${r.priorityRank}`,
        `${r.code} · ${r.name}`,
        r.coverage != null ? `${r.coverage} tuần` : "—",
        format(r.suggestedC),
        format(r.allocatedQty),
        money(r.allocatedCost),
        badge(r.status, r.status === "Đủ đề xuất" ? "success" : r.status === "Cấp một phần" ? "warning" : "secondary"),
      ]);
      capOut.replaceChildren(
        el(
          "div",
          { className: "d-flex flex-wrap gap-2 small mb-2" },
          badge(`Trần: ${money(res.budgetCap)}`, "secondary"),
          badge(`Đã phân bổ: ${money(res.allocatedTotal)} (${res.utilizationPct}%)`, "primary"),
          badge(`Còn dư: ${money(res.remainingBudget)}`, "success"),
          badge(`Đủ: ${res.fullyFundedCount} · Một phần: ${res.partialCount} · Hoãn: ${res.deferredCount}`, "info")
        ),
        dataTable(
          ["Ưu tiên", "Vật tư", "Độ phủ", "Đề xuất C", "Phân bổ", "Chi phí", "Trạng thái"],
          rows,
          { emptyMessage: "Không có mã vật tư nào cần đặt hàng kỳ này.", numericCols: [3, 4, 5] }
        )
      );
    } catch (err) {
      toast(err.message || "Không tính được phân bổ ngân sách.", "danger");
    } finally {
      capBtn.disabled = false;
    }
  });
  const budgetCapCard = card({
    className: "mb-3",
    title: "Tối ưu phân bổ theo trần ngân sách kỳ này",
    subtitle: "Tự động xếp hạng ưu tiên vật tư có nguy cơ thiếu hàng cao nhất sao cho tổng chi phí không vượt trần",
    body: el("div", {}, capForm, capOut),
  });

  return [
    policyRow,
    explainCard,
    budgetCapCard,
    card({
      className: "mb-3",
      title: "Rà soát & phê duyệt phương án C",
      body: reviewBody,
    }),
    historyHost,
  ];
}
