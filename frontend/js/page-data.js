/** Màn hình Cấu hình vật tư và Nạp dữ liệu đầu vào (Excel 5 bảng / CSV 2 bảng). */
import { apiGet, apiPost, apiPut, apiUploadBinary } from "/js/api.js";
import { badge, card, el, icon, resultTable, toast } from "/js/ui.js";

export function renderSettings(settings, code, ctx, detail) {
  const defs = [
    ["lead", "Thời gian giao (tuần)", 1, 8, 1],
    ["pack", "Quy cách đóng gói", 1, 10000, 1],
    ["reserve", "Tồn dự phòng", 0, 100000, 1],
    ["shelf", "Hạn dùng lô mới (tuần)", 2, 52, 1],
    ["target", "Mức đáp ứng mục tiêu", 0.7, 1, 0.01],
    ["cost", "Đơn giá lô mới (₫)", 0, 1000000000, 1],
    ["moq", "Lượng đặt tối thiểu (MOQ)", 0, 1000000, 1],
  ];

  let pendingList = (settings.pending || []).map((p) => ({ ...p }));
  const pendingHost = el("div");

  function drawPending() {
    if (!pendingList.length) {
      pendingHost.replaceChildren(el("p", { className: "small text-muted mb-2" }, "Chưa có đơn hàng chờ về."));
      return;
    }
    pendingHost.replaceChildren(
      ...pendingList.map((p, idx) =>
        el(
          "div",
          { className: "row g-2 align-items-center mb-2" },
          el(
            "div",
            { className: "col-5 col-sm-4" },
            el("div", { className: "input-group input-group-sm" },
              el("span", { className: "input-group-text" }, "Về sau (tuần)"),
              el("input", {
                type: "number",
                className: "form-control",
                min: 1,
                max: 52,
                value: p.weeksAway,
                onInput: (e) => { pendingList[idx].weeksAway = Math.max(1, Number(e.target.value) || 1); },
              })
            )
          ),
          el(
            "div",
            { className: "col-5 col-sm-4" },
            el("div", { className: "input-group input-group-sm" },
              el("span", { className: "input-group-text" }, "Số lượng"),
              el("input", {
                type: "number",
                className: "form-control",
                min: 1,
                max: 1000000,
                value: p.quantity,
                onInput: (e) => { pendingList[idx].quantity = Math.max(1, Number(e.target.value) || 1); },
              })
            )
          ),
          el(
            "div",
            { className: "col-2" },
            el("button", {
              type: "button",
              className: "btn btn-sm btn-outline-danger",
              onClick: () => {
                pendingList.splice(idx, 1);
                drawPending();
              },
            }, icon("bi-trash"))
          )
        )
      )
    );
  }
  drawPending();

  const addPendingBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-sm btn-outline-primary mb-3",
      onClick: () => {
        pendingList.push({ weeksAway: 1, quantity: settings.pack || 10 });
        drawPending();
      },
    },
    icon("bi-plus-lg", "me-1"),
    "Thêm đơn hàng chờ về"
  );

  const canPersist = ctx.hasPermission("datasets.manage");
  const submitBtn = el(
    "button",
    { type: "submit", className: "btn btn-primary" },
    icon("bi-check2", "me-1"),
    canPersist ? "Lưu cố định vào CSDL" : "Áp dụng trong phiên"
  );

  const form = el(
    "form",
    {},
    el(
      "div",
      { className: "row g-3 mb-3" },
      defs.map(([key, label, min, max, step]) =>
        el(
          "div",
          { className: "col-sm-6 col-lg-4" },
          el("label", { className: "form-label" }, label),
          el("input", { type: "number", className: "form-control", name: key, value: settings[key] ?? 0, min, max, step, required: true })
        )
      )
    ),
    el("hr", {}),
    el("h3", { className: "h6 mb-2" }, "Hàng đang chờ về (Pending Orders)"),
    pendingHost,
    addPendingBtn,
    el("div", {}, submitBtn)
  );

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const values = Object.fromEntries(Array.from(new FormData(form), ([k, v]) => [k, Number(v)]));
    values.pending = pendingList.filter((p) => p.quantity > 0);
    if (canPersist) {
      submitBtn.disabled = true;
      try {
        await apiPut(`${ctx.getDataset()}/items/${encodeURIComponent(code)}/settings`, values);
        ctx.updateConfig(code, values);
        toast(`Đã lưu cố định cấu hình cho ${code} vào cơ sở dữ liệu.`);
      } catch (err) {
        toast(err.message, "danger");
      } finally {
        submitBtn.disabled = false;
      }
    } else {
      ctx.updateConfig(code, values);
      toast(`Đã áp dụng tạm trong phiên cho ${code} (đăng nhập để lưu cố định).`, "info");
    }
  });

  return [
    card({
      title: `Tham số đặt hàng & hàng chờ về · ${code}`,
      subtitle: canPersist
        ? "Các thay đổi được lưu cố định trong cơ sở dữ liệu (giữ nguyên sau khi tải lại trang)"
        : "Đang ở chế độ chỉ xem — đăng nhập Thủ kho / Quản trị để lưu cố định",
      actions: detail?.settingsPersisted ? badge("Đã lưu trong CSDL", "success") : null,
      body: form,
    }),
  ];
}

export function renderInput(ctx) {
  const canUpload = ctx.hasPermission("datasets.manage");
  const lockAlert = !canUpload
    ? el(
        "div",
        { className: "alert alert-info d-flex align-items-center justify-content-between py-2 small mb-3" },
        el("span", {}, icon("bi-lock", "me-1"), "Đăng nhập tài khoản Thủ kho / Quản trị để nạp bộ dữ liệu mới."),
        el("button", { type: "button", className: "btn btn-sm btn-primary", onClick: () => ctx.openLogin() }, "Đăng nhập")
      )
    : null;

  // 1. Card nạp dữ liệu ĐA ĐỊNH DẠNG thông minh (.xlsx 5 bảng / 2 sheet / 1 sheet, .json, .zip, .csv/.tsv)
  const excelNameInput = el("input", { type: "text", className: "form-control", placeholder: "VD: Kho Khoa Dược · Quý 1/2027", maxlength: 100 });
  const excelInput = el("input", { type: "file", accept: ".xlsx,.json,.zip,.csv,.tsv", className: "form-control", required: true });
  const excelFeedback = el("div", { className: "small mt-2" });
  const excelQualityHost = el("div", { className: "mt-3" });
  const previewBtn = el(
    "button",
    { type: "button", className: "btn btn-outline-primary", disabled: !canUpload },
    icon("bi-search", "me-1"),
    "Kiểm tra & Xem trước"
  );
  const excelBtn = el(
    "button",
    { type: "submit", className: "btn btn-success", disabled: !canUpload },
    icon("bi-cloud-upload", "me-1"),
    "Chuẩn hóa & Lưu chính thức"
  );

  const excelForm = el(
    "form",
    {},
    el(
      "div",
      { className: "alert alert-light border small py-2 mb-3 d-flex flex-wrap align-items-center gap-2" },
      el("span", { className: "fw-semibold text-dark" }, icon("bi-magic", "me-1 text-primary"), "Tự nhận diện đa định dạng:"),
      badge("Excel 5 bảng (.xlsx)", "success"),
      badge("Excel 2 sheet / 1 sheet", "primary"),
      badge("JSON HIS/ERP (.json)", "info"),
      badge("ZIP đóng gói CSV/TSV", "secondary"),
      badge("CSV/TSV dấu , hoặc ;", "dark")
    ),
    el(
      "div",
      { className: "row g-3 align-items-end" },
      el("div", { className: "col-md-4" }, el("label", { className: "form-label" }, "Tên bộ dữ liệu / Kỳ kho"), excelNameInput),
      el("div", { className: "col-md-8" }, el("label", { className: "form-label" }, "Chọn tệp dữ liệu nguồn (", el("code", {}, ".xlsx, .json, .zip, .csv, .tsv"), " · tối đa 20 MB)"), excelInput),
      el(
        "div",
        { className: "col-12 d-flex flex-wrap gap-2" },
        previewBtn,
        excelBtn,
        el("a", { className: "btn btn-outline-secondary", href: "/api/v1/datasets/template-5-tables.xlsx", download: "mau_5_bang_phu_luc_2A.xlsx" }, icon("bi-download", "me-1"), "Tệp mẫu 5 bảng (.xlsx)")
      )
    ),
    excelFeedback,
    excelQualityHost
  );

  function buildIngestQs(file) {
    const params = new URLSearchParams();
    if (file?.name) params.set("filename", file.name);
    const dsName = excelNameInput.value.trim();
    if (dsName) params.set("name", dsName);
    const str = params.toString();
    return str ? `?${str}` : "";
  }

  previewBtn.addEventListener("click", async () => {
    const file = excelInput.files[0];
    if (!file) {
      excelFeedback.className = "small text-danger mt-2";
      excelFeedback.textContent = "Hãy chọn một tệp dữ liệu trước khi kiểm tra.";
      return;
    }
    previewBtn.disabled = true;
    excelBtn.disabled = true;
    excelFeedback.className = "small text-muted mt-2";
    excelFeedback.textContent = "Đang phân tích cấu trúc tệp và kiểm tra chất lượng dữ liệu (Dry-run)…";
    excelQualityHost.replaceChildren();
    try {
      const res = await apiUploadBinary(`datasets/ingest/preview${buildIngestQs(file)}`, file);
      excelFeedback.className = "small text-primary mt-2 fw-semibold";
      excelFeedback.textContent = `Hợp lệ · ${res.formatLabel} · ${res.items} mã · ${res.weeks} tuần (${res.weekRange?.start || ""} → ${res.weekRange?.end || ""}) · ${res.lots} lô.`;
      if (res.warnings?.length) {
        excelQualityHost.append(
          el(
            "div",
            { className: "alert alert-warning py-2 small mb-2" },
            el("div", { className: "fw-semibold mb-1" }, "Cảnh báo chuẩn hóa tự động:"),
            ...res.warnings.map((w) => el("div", {}, "• ", w))
          )
        );
      }
      if (res.qualityTable?.length) {
        excelQualityHost.append(
          el("h3", { className: "h6" }, "Báo cáo chất lượng dữ liệu đầu vào"),
          resultTable(res.qualityTable)
        );
      }
      if (res.sampleItems?.length) {
        excelQualityHost.append(
          el("h4", { className: "h6 mt-3" }, "Xem trước mẫu vật tư"),
          resultTable(
            res.sampleItems.map((s) => ({
              "Mã": s.code,
              "Tên": s.name,
              "Tổng nhu cầu": format(s.totalDemand),
              "TB/tuần": format(s.weeklyMean, 1),
              "Số lô": s.lots,
              "Tồn kho": format(s.stockQty),
            }))
          )
        );
      }
    } catch (err) {
      excelFeedback.className = "small text-danger mt-2";
      excelFeedback.textContent = err.message;
    } finally {
      previewBtn.disabled = !canUpload;
      excelBtn.disabled = !canUpload;
    }
  });

  excelForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = excelInput.files[0];
    if (!file) return;
    previewBtn.disabled = true;
    excelBtn.disabled = true;
    excelFeedback.className = "small text-muted mt-2";
    excelFeedback.textContent = "Đang chuẩn hóa và lưu chính thức bộ dữ liệu kho…";
    excelQualityHost.replaceChildren();
    try {
      const result = await apiUploadBinary(`datasets/ingest${buildIngestQs(file)}`, file);
      excelFeedback.className = "small text-success mt-2 fw-semibold";
      excelFeedback.textContent = `Đã lưu thành công "${result.name || result.id.slice(0, 8)}" (${result.items} mã · ${result.weeks} tuần).`;
      toast("Đã chuẩn hóa và lưu bộ dữ liệu kho mới.");
      const openBtn = el(
        "button",
        { type: "button", className: "btn btn-sm btn-primary mb-2", onClick: () => ctx.switchDataset(result.id, result.name) },
        icon("bi-arrow-right-circle", "me-1"),
        "Mở bộ dữ liệu này ngay"
      );
      excelQualityHost.append(openBtn);
      if (result.metadata?.qualityTable) {
        excelQualityHost.append(
          el("h3", { className: "h6" }, "Bảng 15.2 · Kết quả kiểm tra chất lượng dữ liệu"),
          resultTable(result.metadata.qualityTable)
        );
      }
      if (result.metadata?.discrepancies?.length) {
        excelQualityHost.append(
          el("h4", { className: "h6 mt-3 text-warning" }, `Nhật ký sai lệch cần truy vết (${result.metadata.discrepancies.length})`),
          resultTable(result.metadata.discrepancies.slice(0, 20))
        );
      }
    } catch (err) {
      excelFeedback.className = "small text-danger mt-2";
      excelFeedback.textContent = err.message;
    } finally {
      previewBtn.disabled = !canUpload;
      excelBtn.disabled = !canUpload;
    }
  });

  // 2. Card nạp 2 tệp CSV tổng hợp
  const demandInput = el("input", { type: "file", name: "demand", accept: ".csv", className: "form-control", required: true });
  const lotsInput = el("input", { type: "file", name: "lots", accept: ".csv", className: "form-control", required: true });
  const feedback = el("span", { className: "small" });
  const submitBtn = el("button", { type: "submit", className: "btn btn-primary", disabled: !canUpload }, icon("bi-cloud-arrow-up", "me-1"), "Nạp 2 tệp CSV");

  const uploadForm = el(
    "form",
    {},
    el(
      "div",
      { className: "row g-3 mb-3" },
      el("div", { className: "col-md-6" }, el("label", { className: "form-label" }, "Nhu cầu theo tuần ", el("code", {}, "week,item,demand")), demandInput),
      el("div", { className: "col-md-6" }, el("label", { className: "form-label" }, "Tồn theo lô ", el("code", {}, "item,lot,quantity,expiry,unit_cost")), lotsInput)
    ),
    el("div", { className: "d-flex align-items-center gap-3" }, submitBtn, feedback)
  );

  uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const files = [demandInput.files[0], lotsInput.files[0]];
    if (files.some((f) => !f || f.size > 2_000_000)) {
      feedback.className = "small text-danger";
      feedback.textContent = "Mỗi tệp CSV tối đa 2 MB.";
      return;
    }
    submitBtn.disabled = true;
    feedback.className = "small text-muted";
    feedback.textContent = "Đang kiểm tra dữ liệu…";
    try {
      const buffers = await Promise.all(files.map((f) => f.arrayBuffer()));
      const [demand, lots] = buffers.map((b) => new TextDecoder("utf-8", { fatal: true }).decode(b));
      const result = await apiPost("datasets", { demand, lots });
      toast("Đã nạp bộ dữ liệu CSV mới.");
      ctx.switchDataset(result.id);
    } catch (err) {
      feedback.className = "small text-danger";
      feedback.textContent = err.message || "Hãy lưu hai tệp CSV ở định dạng UTF-8.";
    } finally {
      submitBtn.disabled = false;
    }
  });

  // 3. Danh sách bộ dữ liệu đã lưu (SQLite cục bộ hoặc SQL Server)
  const savedHost = el("div", { className: "small text-muted" }, "Đang tải danh sách bộ dữ liệu đã lưu…");
  apiGet("datasets")
    .then((rows) => {
      if (!rows.length) {
        savedHost.textContent = "Chưa có bộ dữ liệu nào được lưu. Bạn có thể tải tệp mẫu 5 bảng ở trên để dùng thử ngay.";
        return;
      }
      const select = el(
        "select",
        { className: "form-select form-select-sm", style: "max-width: 440px" },
        rows.map((r) =>
          el("option", { value: r.id }, `${r.name || r.id.slice(0, 8)} · ${r.sourceKind === "excel-5" ? "Excel 5 bảng" : "CSV 2 bảng"} · ${r.items} mã · ${r.weeks} tuần`)
        )
      );
      if (rows.some((r) => r.id === ctx.getDataset())) select.value = ctx.getDataset();
      savedHost.replaceChildren(
        el(
          "div",
          { className: "d-flex flex-wrap align-items-center gap-2" },
          select,
          el("button", {
            type: "button",
            className: "btn btn-sm btn-outline-primary",
            onClick: () => {
              const picked = rows.find((r) => r.id === select.value);
              ctx.switchDataset(select.value, picked?.name);
            },
          }, "Mở bộ dữ liệu"),
          ctx.getDataset() !== "demo"
            ? el("button", { type: "button", className: "btn btn-sm btn-outline-secondary", onClick: () => ctx.switchDataset("demo") }, "Mở kho chuẩn mặc định")
            : null
        )
      );
    })
    .catch((err) => {
      savedHost.textContent = err.message;
    });

  return [
    lockAlert,
    card({
      className: "mb-3 border-success-subtle",
      title: "Nạp tệp Excel 5 bảng chuẩn hóa theo Phụ lục 2A (Khuyến nghị)",
      subtitle: "Tự động quy đổi đơn vị, kiểm tra 4 tiêu chí chất lượng (Bảng 15.2), tách xuất sử dụng và trích xuất hàng chờ về",
      body: excelForm,
    }),
    card({
      className: "mb-3",
      title: "Hoặc nạp nhanh 2 tệp CSV đã tổng hợp",
      subtitle: "Mã hóa UTF-8, tối đa 2 MB mỗi tệp, chuỗi nhu cầu tối thiểu 52 tuần thứ Hai liên tiếp",
      body: uploadForm,
    }),
    card({
      title: "Bộ dữ liệu đã lưu cục bộ",
      body: savedHost,
    }),
  ].filter(Boolean);
}
