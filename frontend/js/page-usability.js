/** Màn hình Gói C: Thử nghiệm cán bộ kho (5 tình huống bấm giờ) & Thang điểm SUS 10 câu (Bảng 15.7). */

import { apiGet, apiPost } from "/js/api.js";
import {
  badge,
  card,
  csvButton,
  dataTable,
  el,
  emptyState,
  format,
  formatDateTime,
  icon,
  resultTable,
  statTile,
  toast,
} from "/js/ui.js";

function formatClock(totalSeconds) {
  const s = Math.max(0, Math.floor(totalSeconds));
  const mm = String(Math.floor(s / 60)).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return `${mm}:${ss}`;
}

export async function renderUsability(ctx) {
  const ds = ctx.getDataset();
  const [kit, initialSummary] = await Promise.all([
    apiGet(`usability/kit?dataset=${encodeURIComponent(ds)}`),
    apiGet("usability/summary"),
  ]);

  let currentSummary = initialSummary;
  const summaryHost = el("div");
  const resultHost = el("div", { className: "mt-3" });

  // ----- Đồng hồ bấm giờ tự động -----------------------------------------------------------
  let elapsed = 0;
  let running = false;
  let timerId = null;
  const clockEl = el("span", { className: "badge text-bg-dark fs-6 sus-timer px-3 py-2" }, "00:00");
  const toggleBtn = el("button", { type: "button", className: "btn btn-sm btn-outline-primary" }, icon("bi-play-fill", "me-1"), "Bắt đầu bấm giờ");
  const resetTimerBtn = el("button", { type: "button", className: "btn btn-sm btn-outline-secondary" }, icon("bi-arrow-counterclockwise"));

  function updateClockUi() {
    clockEl.textContent = formatClock(elapsed);
    toggleBtn.replaceChildren(
      icon(running ? "bi-pause-fill" : "bi-play-fill", "me-1"),
      running ? "Tạm dừng" : elapsed > 0 ? "Tiếp tục" : "Bắt đầu bấm giờ"
    );
  }

  function startTimer() {
    if (running) return;
    running = true;
    timerId = window.setInterval(() => {
      elapsed += 1;
      clockEl.textContent = formatClock(elapsed);
    }, 1000);
    updateClockUi();
  }

  function stopTimer() {
    running = false;
    if (timerId !== null) {
      window.clearInterval(timerId);
      timerId = null;
    }
    updateClockUi();
  }

  toggleBtn.addEventListener("click", () => (running ? stopTimer() : startTimer()));
  resetTimerBtn.addEventListener("click", () => {
    stopTimer();
    elapsed = 0;
    updateClockUi();
  });
  ctx.setDispose(() => stopTimer());

  // ----- Hàm vẽ khối Tổng hợp Bảng 15.7 ----------------------------------------------------
  function drawSummary(sum) {
    currentSummary = sum;
    const n = sum.count || 0;
    const totalErr = (sum.sessions || []).reduce((acc, s) => acc + s.errorsCount, 0);
    const correctRate = n ? `${(100 * (n * 5 - totalErr) / (n * 5)).toFixed(1)}%` : "—";
    const medMin = n
      ? `${format(
          [...sum.sessions].map((s) => s.durationMinutes).sort((a, b) => a - b)[Math.floor(n / 2)]
        )} phút`
      : "—";

    const kpis = el(
      "div",
      { className: "row g-3 mb-3" },
      el("div", { className: "col-6 col-xl-3" }, statTile({ label: "Cán bộ tham gia (n)", value: String(n), iconName: "bi-people", iconBg: "bg-primary-subtle text-primary", sub: "Mục tiêu đề cương: 3–5 cán bộ" })),
      el("div", { className: "col-6 col-xl-3" }, statTile({ label: "Điểm SUS trung vị", value: n ? `${sum.medianSus} / 100` : "—", iconName: "bi-award", iconBg: n && sum.medianSus >= 68 ? "bg-success-subtle text-success" : "bg-warning-subtle text-warning", sub: sum.rating || "Chuẩn khả dụng ≥ 68" })),
      el("div", { className: "col-6 col-xl-3" }, statTile({ label: "Thời gian rà soát TB", value: medMin, iconName: "bi-stopwatch", iconBg: "bg-info-subtle text-info", sub: "5 tình huống lịch sử" })),
      el("div", { className: "col-6 col-xl-3" }, statTile({ label: "Diễn giải chính xác", value: correctRate, iconName: "bi-check2-all", iconBg: "bg-success-subtle text-success", sub: n ? `${n * 5 - totalErr}/${n * 5} câu đúng` : "Chưa có phiếu" }))
    );

    const t157Headers = ["Chỉ số", "Kết quả", "Ghi chú"];
    const t157Card = card({
      className: "mb-3",
      title: "Bảng 15.7 · Kết quả thử nghiệm dashboard với cán bộ kho",
      subtitle: "Tự động đồng bộ vào sheet Bang_15_7_ThuNghiemSUS khi xuất Excel NCKH",
      actions: csvButton(
        t157Headers,
        sum.table.map((r) => t157Headers.map((h) => r[h])),
        "bang_15_7_thu_nghiem_sus.csv"
      ),
      body: resultTable(sum.table),
    });

    const histRows = (sum.sessions || []).map((s) => [
      el("span", { className: "mono fw-semibold" }, s.participantCode),
      s.roleTitle,
      badge(`${s.susScore} / 100`, s.susScore >= 68 ? "success" : "warning"),
      `${s.durationMinutes} phút`,
      badge(`${s.errorsCount} / 5 lỗi`, s.errorsCount === 0 ? "success" : s.errorsCount <= 1 ? "info" : "danger"),
      [s.openUseful, s.openConfusing, s.openSuggestions].filter(Boolean).join(" · ") || "—",
      formatDateTime(s.createdUtc),
    ]);

    const histCard = card({
      title: "Danh sách phiếu thử nghiệm đã mã hóa ẩn danh",
      body: histRows.length
        ? dataTable(["Mã CB", "Vị trí", "Điểm SUS", "Thời gian", "Lỗi diễn giải", "Góp ý định tính", "Thời điểm"], histRows)
        : emptyState("Chưa có phiếu đánh giá nào. Hãy hoàn thành biểu mẫu ở bên trên để tạo dữ liệu Bảng 15.7.", "bi-clipboard2-check"),
    });

    summaryHost.replaceChildren(kpis, t157Card, histCard);
  }
  drawSummary(currentSummary);

  // ----- Form thực hiện 5 tình huống + 10 câu SUS ------------------------------------------
  const codeInput = el("input", {
    className: "form-control form-control-sm mono",
    name: "participantCode",
    placeholder: "CB01",
    value: `CB0${(currentSummary.count || 0) + 1}`,
    maxlength: 32,
    required: true,
  });
  const roleSelect = el(
    "select",
    { className: "form-select form-select-sm", name: "roleTitle" },
    el("option", { value: "Cán bộ kho vật tư" }, "Cán bộ kho vật tư"),
    el("option", { value: "Dược sĩ khoa Dược" }, "Dược sĩ khoa Dược"),
    el("option", { value: "Cán bộ Phòng Vật tư – TBYT" }, "Cán bộ Phòng Vật tư – TBYT"),
    el("option", { value: "Trưởng khoa / Lãnh đạo" }, "Trưởng khoa / Lãnh đạo")
  );

  // 5 tình huống trắc nghiệm
  const scenarioCards = kit.scenarios.map((sc, sIdx) =>
    el(
      "div",
      { className: "sus-scenario-card" },
      el("div", { className: "fw-bold text-primary mb-1" }, sc.title),
      el("div", { className: "small text-muted mb-2" }, sc.context),
      el("div", { className: "fw-medium small mb-2" }, sc.question),
      el(
        "div",
        { className: "d-flex flex-column gap-1" },
        sc.options.map((opt, oIdx) => {
          const id = `sc-${sIdx}-${oIdx}`;
          const radio = el("input", {
            type: "radio",
            className: "form-check-input",
            name: `scenario_${sIdx}`,
            id,
            value: oIdx,
            required: true,
          });
          radio.addEventListener("change", () => startTimer());
          return el("div", { className: "form-check small" }, radio, el("label", { className: "form-check-label", for: id }, opt));
        })
      )
    )
  );

  // Thang SUS 10 câu tiếng Việt (Likert 1–5)
  const susRows = kit.susQuestions.map((q, qIdx) => {
    const scale = el(
      "div",
      { className: "sus-scale" },
      [1, 2, 3, 4, 5].map((val) => {
        const id = `sus-${qIdx}-${val}`;
        return [
          el("input", { type: "radio", className: "btn-check", name: `sus_${qIdx}`, id, value: val, required: true }),
          el("label", { className: "btn btn-sm btn-outline-primary px-2 py-1", for: id }, String(val)),
        ];
      })
    );
    return el(
      "tr",
      {},
      el("td", { className: "text-center fw-semibold", style: "width:42px" }, String(q.index)),
      el("td", { className: "small" }, q.text),
      el("td", { className: "text-end text-nowrap" }, scale)
    );
  });

  const susTable = el(
    "div",
    { className: "table-responsive mb-3" },
    el(
      "table",
      { className: "table table-bordered align-middle mb-0" },
      el("thead", {}, el("tr", {}, el("th", {}, "Câu"), el("th", {}, "Nhận định (Thang SUS tiếng Việt · 1 = Hoàn toàn không đồng ý → 5 = Hoàn toàn đồng ý)"), el("th", { className: "text-end" }, "Điểm (1–5)"))),
      el("tbody", {}, susRows)
    )
  );

  const openUseful = el("textarea", { className: "form-control form-control-sm", rows: 2, maxlength: 1000, placeholder: "Tính năng nào hữu ích nhất trong việc dự trù & rà soát hạn dùng?" });
  const openConfusing = el("textarea", { className: "form-control form-control-sm", rows: 2, maxlength: 1000, placeholder: "Có bảng, biểu đồ hay thuật ngữ nào khó hiểu không?" });
  const openSuggestions = el("textarea", { className: "form-control form-control-sm", rows: 2, maxlength: 1000, placeholder: "Đề xuất cải tiến giao diện hoặc quy trình nghiệp vụ..." });

  const submitBtn = el("button", { type: "submit", className: "btn btn-primary" }, icon("bi-send-check", "me-1"), "Nộp phiếu thử nghiệm & Chấm điểm SUS");
  const formFeedback = el("span", { className: "small" });

  const form = el(
    "form",
    {},
    el(
      "div",
      { className: "alert alert-light border d-flex flex-wrap align-items-center justify-content-between gap-2 py-2 small mb-3" },
      el("span", {}, icon("bi-shield-lock", "me-1 text-success"), "Chỉ lưu ", el("strong", {}, "mã hóa người tham gia"), " (không ghi họ tên), tuân thủ Mục 14.12 & Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15."),
      el("div", { className: "d-flex align-items-center gap-2" }, clockEl, toggleBtn, resetTimerBtn)
    ),
    el(
      "div",
      { className: "row g-3 mb-3" },
      el("div", { className: "col-sm-6 col-md-4" }, el("label", { className: "form-label small fw-semibold" }, "Mã hóa cán bộ (VD: CB01, CB02)"), codeInput),
      el("div", { className: "col-sm-6 col-md-4" }, el("label", { className: "form-label small fw-semibold" }, "Vị trí công tác"), roleSelect)
    ),
    el("h3", { className: "h6 fw-semibold mb-2" }, "Phần 1 · Xử lý 5 tình huống dựng từ dữ liệu kho"),
    ...scenarioCards,
    el("h3", { className: "h6 fw-semibold mt-4 mb-2" }, "Phần 2 · Thang đo khả năng sử dụng hệ thống (SUS – 10 câu)"),
    susTable,
    el("h3", { className: "h6 fw-semibold mt-3 mb-2" }, "Phần 3 · 3 câu hỏi mở (Phụ lục 2B)"),
    el(
      "div",
      { className: "row g-3 mb-3" },
      el("div", { className: "col-md-4" }, el("label", { className: "form-label small" }, "1. Mức độ hữu ích"), openUseful),
      el("div", { className: "col-md-4" }, el("label", { className: "form-label small" }, "2. Điểm khó hiểu"), openConfusing),
      el("div", { className: "col-md-4" }, el("label", { className: "form-label small" }, "3. Đề xuất cải tiến"), openSuggestions)
    ),
    el("div", { className: "d-flex align-items-center gap-3" }, submitBtn, formFeedback),
    resultHost
  );

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    stopTimer();
    const fd = new FormData(form);
    const selectedIndices = kit.scenarios.map((_, i) => Number(fd.get(`scenario_${i}`)));
    const susAnswers = kit.susQuestions.map((_, i) => Number(fd.get(`sus_${i}`)));
    submitBtn.disabled = true;
    formFeedback.textContent = "";
    try {
      const res = await apiPost("usability/submissions", {
        participantCode: codeInput.value.trim(),
        roleTitle: roleSelect.value,
        datasetId: ds,
        durationSeconds: Math.max(10, elapsed),
        selectedIndices,
        susAnswers,
        openUseful: openUseful.value,
        openConfusing: openConfusing.value,
        openSuggestions: openSuggestions.value,
      });
      const sess = res.session;
      toast(`Đã lưu phiếu ${sess.participantCode} · Điểm SUS: ${sess.susScore}/100`);
      drawSummary(res.summary);

      const gradedRows = sess.scenarioAnswers.map((a) => [
        a.id,
        a.title,
        a.isCorrect ? badge("Chính xác", "success") : badge("Chưa đúng", "danger"),
        el("span", { className: "small text-muted" }, a.explanation),
      ]);
      resultHost.replaceChildren(
        el(
          "div",
          { className: "alert alert-success mt-3 mb-2" },
          el("strong", {}, `Kết quả phiên ${sess.participantCode}: `),
          `Điểm SUS = ${sess.susScore}/100 · Thời gian: ${sess.durationMinutes} phút · Đúng ${5 - sess.errorsCount}/5 tình huống.`
        ),
        dataTable(["Mã", "Tình huống", "Kết quả", "Giải thích đáp án chuẩn"], gradedRows)
      );
      form.reset();
      elapsed = 0;
      updateClockUi();
      codeInput.value = `CB0${(res.summary.count || 0) + 1}`;
    } catch (err) {
      formFeedback.className = "small text-danger";
      formFeedback.textContent = err.message;
    } finally {
      submitBtn.disabled = false;
    }
  });

  return [
    card({
      className: "mb-3",
      title: "Phiếu thử nghiệm cán bộ kho & Đánh giá khả năng sử dụng (SUS)",
      subtitle: "Phục vụ đánh giá thực nghiệm Mục 14.10 & Phụ lục 2B — tự động chấm lỗi diễn giải và tính điểm SUS 0–100",
      body: form,
    }),
    summaryHost,
  ];
}
