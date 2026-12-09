/** Biểu đồ trực quan cho trang Tổng quan (HTML5 Canvas sắc nét Retina, không phụ thuộc CDN ngoài). */

import { el, format, money } from "/js/ui.js";

function roundTopRect(ctx, x, y, w, h, r) {
  const rad = Math.min(r, w / 2, h);
  ctx.beginPath();
  ctx.moveTo(x, y + h);
  ctx.lineTo(x, y + rad);
  ctx.quadraticCurveTo(x, y, x + rad, y);
  ctx.lineTo(x + w - rad, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
  ctx.lineTo(x + w, y + h);
  ctx.closePath();
}

function roundRightRect(ctx, x, y, w, h, r) {
  const rad = Math.min(r, h / 2, w);
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(x + w - rad, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
  ctx.lineTo(x + w, y + h - rad);
  ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
  ctx.lineTo(x, y + h);
  ctx.closePath();
}

export function createBudgetComparisonChart(budgetSummary) {
  const wrap = el("div", { className: "chart chart-compact" });
  const canvas = el("canvas", { role: "img", "aria-label": "Biểu đồ so sánh dự trù kinh phí kỳ tới theo 3 phương án A, B, C" });
  wrap.append(canvas);
  const ctx = canvas.getContext("2d");

  const bars = [
    { label: "PA A · Trung bình", value: budgetSummary.budgetA || 0, color: "#94a3b8", gradEnd: "#64748b" },
    { label: "PA B · Random Forest", value: budgetSummary.budgetB || 0, color: "#3b82f6", gradEnd: "#2563eb" },
    { label: "PA C · Xét hạn dùng", value: budgetSummary.budgetC || 0, color: "#14b8a6", gradEnd: "#0d9488" },
  ];
  const maxVal = Math.max(1, ...bars.map((b) => b.value)) * 1.22;

  function draw() {
    const { width, height } = canvas.getBoundingClientRect();
    if (!ctx || width < 120 || height === 0) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const top = 26;
    const bottom = height - 34;
    const left = 18;
    const right = width - 18;
    const chartH = bottom - top;

    // Đường lưới mờ ngang
    ctx.strokeStyle = "#e2e8f0";
    ctx.lineWidth = 1;
    for (let i = 0; i <= 3; i++) {
      const y = bottom - (chartH * i) / 3;
      ctx.beginPath();
      ctx.moveTo(left, y);
      ctx.lineTo(right, y);
      ctx.stroke();
    }

    const slot = (right - left) / bars.length;
    const barW = Math.min(76, slot * 0.52);

    bars.forEach((b, idx) => {
      const cx = left + slot * idx + slot / 2;
      const x = cx - barW / 2;
      const h = Math.max(4, (b.value / maxVal) * chartH);
      const y = bottom - h;

      const grad = ctx.createLinearGradient(0, y, 0, bottom);
      grad.addColorStop(0, b.color);
      grad.addColorStop(1, b.gradEnd);
      ctx.fillStyle = grad;
      roundTopRect(ctx, x, y, barW, h, 8);
      ctx.fill();

      // Giá trị trên đỉnh cột
      ctx.fillStyle = "#0f172a";
      ctx.font = "700 12px Segoe UI, system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "bottom";
      ctx.fillText(money(b.value), cx, y - 6);

      // Nhãn phương án dưới chân cột
      ctx.fillStyle = "#475569";
      ctx.font = "600 11.5px Segoe UI, system-ui, sans-serif";
      ctx.textBaseline = "top";
      ctx.fillText(b.label, cx, bottom + 10);
    });
  }

  const observer = new ResizeObserver(draw);
  observer.observe(canvas);
  draw();
  return { chart: wrap, disconnect: () => observer.disconnect() };
}

export function createItemRiskChart(items) {
  const wrap = el("div", { className: "chart chart-compact" });
  const canvas = el("canvas", { role: "img", "aria-label": "Biểu đồ giá trị tồn kho và nguy cơ tồn dư theo mã vật tư" });
  wrap.append(canvas);
  const ctx = canvas.getContext("2d");

  const list = items.slice(0, 6);
  const maxVal = Math.max(1, ...list.map((i) => Math.max(i.stockValue || 0, i.loss || 0))) * 1.15;

  function draw() {
    const { width, height } = canvas.getBoundingClientRect();
    if (!ctx || width < 140 || height === 0) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const labelW = Math.min(130, width * 0.32);
    const rightPad = 82;
    const barArea = Math.max(60, width - labelW - rightPad);
    const rowH = (height - 16) / Math.max(1, list.length);

    list.forEach((item, idx) => {
      const yCenter = 8 + rowH * idx + rowH / 2;
      const barH = Math.min(14, rowH * 0.34);

      // Nhãn mã + tên ngắn
      ctx.fillStyle = "#0f172a";
      ctx.font = "600 11.5px Segoe UI, system-ui, sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      const label = item.name.length > 16 ? item.name.slice(0, 15) + "…" : item.name;
      ctx.fillText(label, 4, yCenter - 5);
      ctx.fillStyle = "#64748b";
      ctx.font = "10.5px ui-monospace, Consolas, monospace";
      ctx.fillText(item.code, 4, yCenter + 9);

      // Thanh giá trị tồn kho (màu xanh ngọc nhạt)
      const stockW = Math.max(4, ((item.stockValue || 0) / maxVal) * barArea);
      ctx.fillStyle = "#cbd5e1";
      roundRightRect(ctx, labelW, yCenter - barH - 1, stockW, barH, 4);
      ctx.fill();

      // Thanh giá trị tồn dư nguy cơ (màu đỏ hoa hồng nếu > 0)
      const lossW = item.loss > 0 ? Math.max(6, (item.loss / maxVal) * barArea) : 0;
      if (lossW > 0) {
        ctx.fillStyle = "#e11d48";
        roundRightRect(ctx, labelW, yCenter + 1, lossW, barH, 4);
        ctx.fill();
      } else {
        ctx.fillStyle = "#10b981";
        roundRightRect(ctx, labelW, yCenter + 1, 6, barH, 3);
        ctx.fill();
      }

      // Nhãn tiền bên phải
      ctx.textAlign = "right";
      ctx.font = "600 11px Segoe UI, system-ui, sans-serif";
      ctx.fillStyle = item.loss > 0 ? "#be123c" : "#059669";
      ctx.fillText(item.loss > 0 ? `Rủi ro ${format(Math.round(item.loss / 1000))}k` : "An toàn", width - 4, yCenter + 4);
    });
  }

  const observer = new ResizeObserver(draw);
  observer.observe(canvas);
  draw();
  return { chart: wrap, disconnect: () => observer.disconnect() };
}
