/** Màn hình Vật tư & Lô, Cảnh báo hạn dùng và Lịch trình tiêu thụ FEFO. */
import { apiDelete, apiPost } from "/js/api.js";
import { badge, card, csvButton, dataTable, el, emptyState, format, formatDate, formatDateTime, icon, toast } from "/js/ui.js";

function openFefoModal(detail, lot) {
  const modalEl = document.getElementById("fefoModal");
  const titleEl = document.getElementById("fefoModalLabel");
  const bodyEl = document.getElementById("fefo-modal-body");
  if (!modalEl || !bodyEl) return;

  titleEl.replaceChildren(icon("bi-clock-history", "me-2"), `Lịch trình tiêu thụ FEFO · Lô ${lot.code}`);
  const schedule = detail.lotSchedule?.[lot.code] || [];
  const summary = el(
    "div",
    { className: "alert alert-light border small mb-3" },
    el("div", {}, el("strong", {}, `${detail.code} · ${detail.name}`), ` · Tồn đầu kỳ: `, el("strong", {}, `${format(lot.quantity)} đv`), ` · Hạn dùng: `, el("strong", {}, formatDate(lot.expiry)), ` (${lot.remaining} ngày)`),
    el("div", { className: "text-muted mt-1" }, lot.reason)
  );

  const tableEl = schedule.length
    ? dataTable(
        ["Tuần", "Tồn đầu tuần", "Xuất theo FEFO", "Hết hạn", "Tồn cuối tuần"],
        schedule.map((s) => [
          formatDate(s.week),
          format(s.start),
          format(s.issued),
          s.expired > 0 ? badge(format(s.expired), "danger") : "0",
          format(s.end),
        ]),
        { numericCols: [1, 2, 3, 4] }
      )
    : emptyState("Lô này không phát sinh tiêu thụ trong khoảng 26 tuần đầu.", "bi-calendar-x");

  bodyEl.replaceChildren(summary, tableEl);
  if (window.bootstrap?.Modal) window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
}

export function renderStock(detail, expiryMode, ctx) {
  const statusVariant = {
    "Quá hạn": "danger",
    Cao: "danger",
    "Trung bình": "warning",
    Thấp: "success",
    "Chưa đủ cơ sở": "secondary",
  };
  const attention = detail.lots.filter((l) => l.quantity > 0 && ["Quá hạn", "Cao", "Trung bình"].includes(l.status));

  const canEditLots = !expiryMode && ctx?.hasPermission("datasets.manage");
  const headers = expiryMode
    ? ["Lô", "Tồn hiện tại", "Hạn dùng", "Ngày còn hạn", "Tồn dư (Thấp / Cơ sở / Cao)", "Giá trị tồn dư (₫)", "Mức cảnh báo", "Lý do cảnh báo", "FEFO"]
    : canEditLots
      ? ["Lô", "Số lượng", "Hạn dùng", "Đơn giá (₫)", "Ngày còn hạn", "Mức cảnh báo", "Thao tác"]
      : ["Lô", "Số lượng", "Hạn dùng", "Đơn giá (₫)", "Ngày còn hạn", "Mức cảnh báo"];
  const numericCols = expiryMode ? [1, 3, 5] : [1, 3, 4];

  let visible = detail.lots;
  const host = el("div");
  const count = el("span", { className: "badge text-bg-light border" });

  function show(onlyFlagged) {
    visible = onlyFlagged ? attention : detail.lots;
    count.textContent = `${visible.length}/${detail.lots.length} lô`;
    const rows = visible.map((lot) => {
      const trio =
        lot.risk != null ? `${format(lot.riskLow)} / ${format(lot.risk)} / ${format(lot.riskHigh)}` : "Chưa đủ cơ sở";
      if (expiryMode) {
        const fefoBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-sm btn-outline-primary text-nowrap",
            onClick: () => openFefoModal(detail, lot),
          },
          icon("bi-clock-history", "me-1"),
          "Lịch FEFO"
        );
        return [
          el("span", { className: "mono fw-semibold" }, lot.code),
          format(lot.quantity),
          formatDate(lot.expiry),
          format(lot.remaining),
          trio,
          lot.value != null ? format(lot.value) : "—",
          badge(lot.status, statusVariant[lot.status] || "secondary"),
          el("span", { className: "small text-muted" }, lot.reason || "—"),
          fefoBtn,
        ];
      }
      const baseRow = [
        el("span", { className: "mono fw-semibold" }, lot.code),
        format(lot.quantity),
        formatDate(lot.expiry),
        format(lot.cost),
        format(lot.remaining),
        badge(lot.status, statusVariant[lot.status] || "secondary"),
      ];
      if (canEditLots) {
        baseRow.push(
          lot.isCustom
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-sm btn-outline-danger",
                  onClick: async () => {
                    if (!window.confirm(`Xóa lô "${lot.code}" của vật tư ${detail.code}?`)) return;
                    try {
                      await apiDelete(`${ctx.getDataset()}/catalog/items/${encodeURIComponent(detail.code)}/lots/${encodeURIComponent(lot.code)}`);
                      toast(`Đã xóa lô ${lot.code}.`);
                      ctx.refresh();
                    } catch (err) {
                      toast(err.message, "danger");
                    }
                  },
                },
                icon("bi-trash", "me-1"),
                "Xóa lô"
              )
            : badge("Dữ liệu gốc", "light")
        );
      }
      return baseRow;
    });
    host.replaceChildren(
      dataTable(headers, rows, {
        emptyMessage: onlyFlagged ? "Không có lô ở mức cảnh báo Cao/Trung bình/Quá hạn." : "Vật tư này chưa có lô.",
        numericCols,
      })
    );
  }

  const actions = [];
  if (canEditLots && detail.isNew && detail.customItem) {
    actions.push(
      el(
        "button",
        {
          type: "button",
          className: "btn btn-sm btn-outline-primary",
          onClick: () => ctx.openEditItem(detail.customItem),
        },
        icon("bi-pencil", "me-1"),
        "Sửa vật tư"
      ),
      el(
        "button",
        {
          type: "button",
          className: "btn btn-sm btn-outline-danger",
          onClick: async () => {
            if (!window.confirm(`Xóa vĩnh viễn vật tư mới "${detail.code} · ${detail.name}" cùng các lô và giao dịch của nó?`)) return;
            try {
              await apiDelete(`${ctx.getDataset()}/catalog/items/${encodeURIComponent(detail.code)}`);
              toast(`Đã xóa vật tư ${detail.code}.`, "secondary");
              ctx.afterItemDeleted();
            } catch (err) {
              toast(err.message, "danger");
            }
          },
        },
        icon("bi-trash", "me-1"),
        "Xóa vật tư"
      )
    );
  }
  if (expiryMode) {
    const btnAll = el("button", { type: "button", className: "btn btn-sm btn-primary" }, "Tất cả");
    const btnFlag = el("button", { type: "button", className: "btn btn-sm btn-outline-primary" }, `Cần chú ý (${attention.length})`);
    btnAll.addEventListener("click", () => {
      btnAll.className = "btn btn-sm btn-primary";
      btnFlag.className = "btn btn-sm btn-outline-primary";
      show(false);
    });
    btnFlag.addEventListener("click", () => {
      btnAll.className = "btn btn-sm btn-outline-primary";
      btnFlag.className = "btn btn-sm btn-primary";
      show(true);
    });
    actions.push(el("div", { className: "btn-group btn-group-sm" }, btnAll, btnFlag));
  }
  actions.push(
    count,
    csvButton(
      headers,
      () =>
        visible.map((l) =>
          expiryMode
            ? [l.code, l.quantity, l.expiry, l.remaining, l.risk != null ? `${l.riskLow}/${l.risk}/${l.riskHigh}` : "Chưa đủ cơ sở", l.value, l.status, l.reason]
            : [l.code, l.quantity, l.expiry, l.cost, l.remaining, l.status]
        ),
      expiryMode ? "bang_15_5_canh_bao_lo.csv" : "danh_sach_lo.csv"
    )
  );
  show(false);

  const nodes = [
    card({
      title: expiryMode ? "Bảng 15.5 · Ước tính tồn dư theo lô tại hạn dùng (3 kịch bản)" : "Danh sách lô tồn kho",
      subtitle: `Kỳ kế hoạch bắt đầu ${formatDate(detail.dates[0])} · Tồn khả dụng ${format(detail.available)} đv · Nhóm nhu cầu: ${detail.profile?.demandGroup || "—"}`,
      actions,
      body: host,
      footer: expiryMode
        ? "Cao: tồn dư kịch bản cơ sở > 0 · Trung bình: chỉ tồn dư ở kịch bản thấp hoặc cận hạn ≤ 30 ngày · Chưa đủ cơ sở: hạn dùng > 26 tuần."
        : null,
    }),
  ];

  if (expiryMode && detail.explanation?.disclaimer) {
    nodes.push(
      el("div", { className: "alert alert-light border mt-3 small text-muted mb-0" }, icon("bi-info-circle", "me-2 text-primary"), detail.explanation.disclaimer)
    );
  }

  // Trên màn hình Vật tư & lô: cho phép nhập lô mới và ghi giao dịch xuất/nhập trực tiếp
  if (!expiryMode && ctx) {
    const canEdit = ctx.hasPermission("datasets.manage");
    const ds = ctx.getDataset();
    const todayIso = new Date().toISOString().slice(0, 10);
    const defaultExp = new Date(Date.now() + 180 * 86400000).toISOString().slice(0, 10);

    const lotForm = el(
      "form",
      { className: "row g-2 align-items-end" },
      el("div", { className: "col-sm-3" }, el("label", { className: "form-label small" }, "Số lô mới"), el("input", { className: "form-control form-control-sm mono", name: "lotCode", placeholder: `${detail.code}-L99`, required: true })),
      el("div", { className: "col-sm-2" }, el("label", { className: "form-label small" }, "Số lượng"), el("input", { className: "form-control form-control-sm", type: "number", name: "quantity", min: 1, value: detail.settings.pack || 10, required: true })),
      el("div", { className: "col-sm-3" }, el("label", { className: "form-label small" }, "Hạn dùng"), el("input", { className: "form-control form-control-sm", type: "date", name: "expiry", value: defaultExp, required: true })),
      el("div", { className: "col-sm-2" }, el("label", { className: "form-label small" }, "Đơn giá (₫)"), el("input", { className: "form-control form-control-sm", type: "number", name: "cost", min: 0, value: detail.settings.cost || 0, required: true })),
      el("div", { className: "col-sm-2" }, el("button", { type: "submit", className: "btn btn-sm btn-primary w-100", disabled: !canEdit }, icon("bi-plus-lg", "me-1"), "Nhập lô"))
    );
    lotForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = Object.fromEntries(new FormData(lotForm));
      try {
        await apiPost(`${ds}/catalog/items/${encodeURIComponent(detail.code)}/lots`, {
          lotCode: fd.lotCode,
          quantity: Number(fd.quantity),
          expiry: fd.expiry,
          cost: Number(fd.cost),
        });
        toast(`Đã nhập lô ${fd.lotCode} cho ${detail.code}.`);
        ctx.refresh();
      } catch (err) {
        toast(err.message, "danger");
      }
    });

    const lotOptions = [
      el("option", { value: "AUTO" }, "Tự động trừ theo FEFO"),
      ...detail.lots.map((l) => el("option", { value: l.code }, `${l.code} (tồn ${l.quantity})`)),
    ];
    const txForm = el(
      "form",
      { className: "row g-2 align-items-end" },
      el(
        "div",
        { className: "col-sm-3" },
        el("label", { className: "form-label small" }, "Loại giao dịch"),
        el(
          "select",
          { className: "form-select form-select-sm", name: "txType" },
          el("option", { value: "xuất sử dụng" }, "Xuất sử dụng (tính nhu cầu)"),
          el("option", { value: "nhập" }, "Nhập bổ sung vào lô"),
          el("option", { value: "điều chuyển" }, "Điều chuyển kho"),
          el("option", { value: "hoàn trả" }, "Hoàn trả về kho"),
          el("option", { value: "hủy" }, "Hủy lô hết hạn")
        )
      ),
      el("div", { className: "col-sm-3" }, el("label", { className: "form-label small" }, "Số lô"), el("select", { className: "form-select form-select-sm", name: "lotCode" }, ...lotOptions)),
      el("div", { className: "col-sm-2" }, el("label", { className: "form-label small" }, "Số lượng"), el("input", { className: "form-control form-control-sm", type: "number", name: "quantity", min: 1, value: 10, required: true })),
      el("div", { className: "col-sm-2" }, el("label", { className: "form-label small" }, "Ngày"), el("input", { className: "form-control form-control-sm", type: "date", name: "txDate", value: todayIso, required: true })),
      el("div", { className: "col-sm-2" }, el("button", { type: "submit", className: "btn btn-sm btn-success w-100", disabled: !canEdit }, icon("bi-arrow-left-right", "me-1"), "Ghi nhận"))
    );
    txForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = Object.fromEntries(new FormData(txForm));
      try {
        await apiPost(`${ds}/catalog/items/${encodeURIComponent(detail.code)}/transactions`, {
          txType: fd.txType,
          lotCode: fd.lotCode,
          quantity: Number(fd.quantity),
          txDate: fd.txDate,
          note: "",
        });
        toast(`Đã ghi giao dịch ${fd.txType} (${fd.quantity} đv).`);
        ctx.refresh();
      } catch (err) {
        toast(err.message, "danger");
      }
    });

    nodes.push(
      el(
        "div",
        { className: "row g-3 mt-1" },
        el(
          "div",
          { className: "col-12" },
          card({
            title: "Nhập lô mới vào kho",
            subtitle: canEdit ? "Tự động cập nhật tồn khả dụng và dự báo FEFO" : "Đăng nhập Thủ kho / Quản trị để nhập lô",
            body: lotForm,
          })
        ),
        el(
          "div",
          { className: "col-12" },
          card({
            title: "Ghi nhận giao dịch xuất / nhập trực tiếp",
            subtitle: "Giao dịch 'Xuất sử dụng' sẽ tự động cập nhật chuỗi nhu cầu tuần (phục vụ tích lũy dữ liệu cho vật tư mới)",
            body: txForm,
          })
        )
      )
    );

    if (detail.transactions?.length) {
      nodes.push(
        card({
          className: "mt-3",
          title: "Giao dịch trực tiếp gần đây",
          body: dataTable(
            ["Ngày", "Loại", "Số lô", "Số lượng", "Người ghi", "Thời điểm"],
            detail.transactions.map((t) => [
              formatDate(t.tx_date),
              badge(t.tx_type, t.tx_type === "nhập" ? "success" : t.tx_type === "xuất sử dụng" ? "primary" : "secondary"),
              el("span", { className: "mono" }, t.lot_code),
              format(t.quantity),
              t.username || "—",
              formatDateTime(t.created_utc),
            ]),
            { numericCols: [3] }
          ),
        })
      );
    }
  }
  return nodes;
}
