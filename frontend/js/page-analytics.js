/** Màn hình Kiểm định ngoài mẫu, Mô phỏng A/B/C và Phân tích độ nhạy. */
import { apiPost } from "/js/api.js";
import { createSensitivityChart } from "/js/chart-sensitivity.js";
import { card, csvButton, el, emptyState, format, formatDate, icon, resultTable } from "/js/ui.js";

function renderImportanceBars(items) {
  if (!items || !items.length) return emptyState("Chưa đủ tuần kiểm tra để tính Permutation Importance.");
  const maxImp = Math.max(0.01, ...items.map((x) => Math.abs(x.importance)));
  return el(
    "div",
    { className: "d-flex flex-column gap-2" },
    items.slice(0, 10).map((item) => {
      const pct = Math.min(100, Math.max(2, (Math.max(0, item.importance) / maxImp) * 100));
      return el(
        "div",
        { className: "row align-items-center g-2 small" },
        el("div", { className: "col-sm-4 text-truncate fw-medium", title: item.feature }, item.feature),
        el(
          "div",
          { className: "col-sm-6" },
          el(
            "div",
            { className: "progress", style: "height: 0.65rem" },
            el("div", {
              className: `progress-bar ${item.importance >= 0 ? "bg-primary" : "bg-secondary"}`,
              style: `width: ${pct}%`,
            })
          )
        ),
        el("div", { className: "col-sm-2 text-end mono text-muted" }, `${format(item.importance)} ± ${format(item.std)}`)
      );
    })
  );
}

export function renderAnalysis(view, detail, endpoint, ctx) {
  const isSim = view === "simulation";
  const output = el("div", { className: "mt-3" });
  const periodsInput = el("input", { type: "number", className: "form-control", name: "periods", value: 13, min: 13, max: 26, required: true });
  const openingInput = isSim
    ? el("input", { type: "number", className: "form-control", name: "opening", value: 100, min: 0, max: 1000000, required: true })
    : null;
  const tuneCheck = !isSim
    ? el("input", { type: "checkbox", className: "form-check-input", id: "eval-tune" })
    : null;
  const feedback = el("span", { className: "small text-muted" });
  const submitBtn = el("button", { type: "submit", className: "btn btn-primary" }, icon("bi-play-fill", "me-1"), isSim ? "Chạy mô phỏng" : "Chạy kiểm định");

  const form = el(
    "form",
    {},
    el(
      "div",
      { className: "row g-3 align-items-end" },
      el("div", { className: "col-sm-4 col-md-3" }, el("label", { className: "form-label" }, "Số tuần kiểm tra (13–26)"), periodsInput),
      isSim
        ? el("div", { className: "col-sm-4 col-md-3" }, el("label", { className: "form-label" }, "Tồn đầu mô phỏng"), openingInput)
        : el(
            "div",
            { className: "col-sm-6 col-md-5" },
            el("div", { className: "form-check mb-2" }, tuneCheck, el("label", { className: "form-check-label small", for: "eval-tune" }, "Chọn siêu tham số cuốn chiếu trong tập huấn luyện (36 tổ hợp, Mục 14.9 — mất ~10–20 giây)"))
          ),
      el("div", { className: "col-auto d-flex align-items-center gap-3" }, submitBtn, feedback)
    )
  );

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    submitBtn.disabled = true;
    feedback.className = "small text-muted";
    feedback.textContent = tuneCheck?.checked ? "Đang tìm siêu tham số cuốn chiếu và kiểm định…" : "Đang tính toán…";
    output.replaceChildren();
    const periods = Number(periodsInput.value);
    const input = { kind: view, dataset: ctx.getDataset(), code: ctx.getSelected(), periods };
    if (isSim) {
      input.opening = Number(openingInput.value);
      input.settings = detail.settings;
    } else {
      input.tune = Boolean(tuneCheck?.checked);
    }
    try {
      const reportRecord = await apiPost("research/runs", input);
      const result = reportRecord.result;
      feedback.className = "small text-success";
      feedback.textContent = `Đã lưu hồ sơ nghiên cứu (${reportRecord.id.slice(0, 12)}).`;

      const rows = isSim ? result.summary || result : result.metrics;
      const headers = Object.keys(rows[0]);
      const actions = el(
        "div",
        { className: "d-flex flex-wrap gap-2 mb-3" },
        csvButton(headers, rows.map((r) => headers.map((k) => r[k])), isSim ? "bang_15_6_mo_phong.csv" : "bang_15_3_kiem_dinh.csv"),
        el(
          "a",
          {
            className: "btn btn-sm btn-outline-primary",
            href: `/api/v1/research/runs/${reportRecord.id}`,
            download: `ho-so-${reportRecord.id.slice(0, 12)}.json`,
          },
          icon("bi-filetype-json", "me-1"),
          "Tải hồ sơ JSON tái lập"
        )
      );

      output.append(actions);
      const s = reportRecord.specification;
      output.append(
        el("p", { className: "small text-muted" }, `Hồ sơ ${reportRecord.id.slice(0, 12)} · phương pháp ${s.engine.methodVersion} · kỳ kiểm tra ${formatDate(s.firstTestWeek)} – ${formatDate(s.lastTestWeek)}`)
      );
      output.append(el("h3", { className: "h6" }, isSim ? "Bảng 15.6 · So sánh ba phương án nhập hàng" : "Bảng 15.3 · Độ chính xác dự báo ngoài mẫu"), resultTable(rows));

      if (!isSim) {
        const profile = result.trainingProfile;
        output.append(
          el(
            "div",
            { className: "alert alert-light border mt-3 mb-3 small" },
            el("div", {}, `Chênh lệch MAE (Random Forest − ${result.baseline}): `, el("strong", {}, format(result.difference)), `. KTC 95% bootstrap khối 4 tuần: ${format(result.low)} đến ${format(result.high)}.`),
            result.scenarioCoverage != null
              ? el("div", { className: "mt-1" }, "Tỷ lệ nhu cầu thực tế nằm trong dải kịch bản Thấp – Cao: ", el("strong", {}, `${format(result.scenarioCoverage)}%`))
              : null,
            profile
              ? el(
                  "div",
                  { className: "text-muted mt-1" },
                  `Phân loại nhu cầu (Syntetos–Boylan): `,
                  el("strong", { className: "text-dark" }, profile.demandGroup),
                  ` · ADI = ${format(profile.averageDemandInterval)} · CV² = ${format(profile.positiveDemandCvSquared)} · ${profile.zeroWeeks}/${profile.weeks} tuần bằng 0.`
                )
              : null,
            result.tuning
              ? el("div", { className: "text-muted mt-1 mono" }, `Siêu tham số chọn (${result.tuning.candidates} tổ hợp, MAE val ${result.tuning.validationMae}): ${JSON.stringify(result.tuning.bestParams)}`)
              : null
          )
        );
        if (result.subgroups?.length) {
          output.append(
            el("h3", { className: "h6 mt-3" }, "Bảng 15.4 · Hiệu năng theo giai đoạn (Tuần thường vs Tuần lễ, Tết)"),
            resultTable(result.subgroups)
          );
        }
        if (result.permutationImportance?.length) {
          output.append(
            card({
              className: "mt-3",
              title: "Mức quan trọng biến theo hoán vị (Permutation Importance · Mục 14.10)",
              subtitle: "Mức tăng MAE khi hoán vị từng biến trên kỳ kiểm tra — chỉ mô tả hành vi mô hình, không suy diễn nhân quả",
              body: renderImportanceBars(result.permutationImportance),
            })
          );
        }
        output.append(el("h3", { className: "h6 mt-3" }, "Chi tiết dự báo từng tuần ngoài mẫu"), resultTable(result.rows));
      } else if (result.weekly) {
        const eligible = result.policiesMeetingTarget.join(", ") || "không có";
        const wHeaders = Object.keys(result.weekly[0]);
        output.append(
          el("div", { className: "alert alert-light border mt-3 small" }, `Phương án đạt mức đáp ứng ${format(result.targetFillRate)}%: ${eligible}. Mô phỏng dùng tồn đầu kỳ giả lập và cấp phát FEFO.`),
          el(
            "div",
            { className: "d-flex align-items-center justify-content-between mt-3 mb-2" },
            el("h3", { className: "h6 mb-0" }, "Nhật ký mô phỏng theo tuần"),
            csvButton(wHeaders, result.weekly.map((r) => wHeaders.map((k) => r[k])), "nhat_ky_mo_phong.csv", "Xuất nhật ký tuần CSV")
          ),
          resultTable(result.weekly)
        );
      }
    } catch (err) {
      feedback.className = "small text-danger";
      feedback.textContent = err.message;
    } finally {
      submitBtn.disabled = false;
    }
  });

  return [
    card({
      title: isSim ? "Điều kiện mô phỏng A/B/C" : "Kiểm định cuốn chiếu & giải thích mô hình",
      body: el("div", {}, form, output),
    }),
  ];
}

export function renderSensitivity(detail, endpoint, ctx) {
  const output = el("div", { className: "mt-3" });
  const periodsInput = el("input", { type: "number", className: "form-control", value: 13, min: 13, max: 26, required: true });
  const openingInput = el("input", { type: "number", className: "form-control", value: 100, min: 0, max: 1000000, required: true });
  const feedback = el("span", { className: "small text-muted" });
  const submitBtn = el("button", { type: "submit", className: "btn btn-primary" }, icon("bi-sliders2-vertical", "me-1"), "Chạy phân tích độ nhạy");

  const form = el(
    "form",
    {},
    el(
      "div",
      { className: "row g-3 align-items-end" },
      el("div", { className: "col-sm-4 col-md-3" }, el("label", { className: "form-label" }, "Số tuần (13–26)"), periodsInput),
      el("div", { className: "col-sm-4 col-md-3" }, el("label", { className: "form-label" }, "Tồn đầu mô phỏng"), openingInput),
      el("div", { className: "col-auto d-flex align-items-center gap-3" }, submitBtn, feedback)
    )
  );

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    submitBtn.disabled = true;
    feedback.className = "small text-muted";
    feedback.textContent = "Đang quét lưới độ nhạy…";
    output.replaceChildren();
    try {
      const data = await apiPost(endpoint("/sensitivity"), {
        settings: detail.settings,
        periods: Number(periodsInput.value),
        opening: Number(openingInput.value),
      });
      feedback.className = "small text-success";
      feedback.textContent = "Hoàn tất phân tích độ nhạy.";

      const { chart, disconnect } = createSensitivityChart(data.reserveSweep);
      ctx.setDispose(disconnect);

      const legend = el(
        "div",
        { className: "d-flex flex-wrap gap-3 small" },
        el("span", {}, el("span", { className: "lm-legend-dot", style: "background:#6c757d" }), "Phương án A"),
        el("span", {}, el("span", { className: "lm-legend-dot", style: "background:#0d6efd" }), "Phương án B"),
        el("span", {}, el("span", { className: "lm-legend-dot", style: "background:#198754" }), "Phương án C")
      );

      const resRows = data.reserveSweep.map((r) => ({
        "Mức dự phòng": r.reserve,
        "Hết hạn PA A (₫)": r.costA,
        "Hết hạn PA B (₫)": r.costB,
        "Hết hạn PA C (₫)": r.costC,
        "Đáp ứng PA C (%)": r.fillC,
      }));
      const leadRows = data.leadSweep.map((r) => ({
        "Thời gian giao (tuần)": r.lead,
        "Hết hạn PA A (₫)": r.costA,
        "Hết hạn PA B (₫)": r.costB,
        "Hết hạn PA C (₫)": r.costC,
        "Đáp ứng PA C (%)": r.fillC,
      }));
      const shelfRows = data.shelfSweep.map((r) => ({
        "Hạn dùng lô mới (tuần)": r.shelf,
        "Hết hạn PA A (₫)": r.costA,
        "Hết hạn PA B (₫)": r.costB,
        "Hết hạn PA C (₫)": r.costC,
        "Đáp ứng PA C (%)": r.fillC,
      }));

      output.append(
        card({
          className: "mb-3",
          title: "Hình 3 · Phân tích độ nhạy giá trị hết hạn theo mức dự phòng",
          actions: legend,
          body: chart,
        }),
        el(
          "div",
          { className: "row g-3" },
          el("div", { className: "col-12" }, card({ title: "1. Độ nhạy theo mức tồn dự phòng", body: resultTable(resRows) })),
          el("div", { className: "col-lg-6" }, card({ title: "2. Độ nhạy theo thời gian giao hàng", body: resultTable(leadRows) })),
          el("div", { className: "col-lg-6" }, card({ title: "3. Độ nhạy theo hạn dùng lô mới", body: resultTable(shelfRows) }))
        )
      );
    } catch (err) {
      feedback.className = "small text-danger";
      feedback.textContent = err.message;
    } finally {
      submitBtn.disabled = false;
    }
  });

  return [
    card({
      title: "Phân tích độ nhạy mô phỏng (Mục 14.10 · Hình 3)",
      subtitle: "Đánh giá tính ổn định của phương án A/B/C khi thay đổi tồn dự phòng, thời gian giao hàng và hạn dùng lô mới",
      body: el("div", {}, form, output),
    }),
  ];
}
