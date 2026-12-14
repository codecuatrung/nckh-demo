/** Biểu đồ trực quan cho trang Tổng quan (HTML5 Canvas Retina + tooltip tương tác, không phụ thuộc CDN). */

import { el, format, money } from "/js/ui.js";

const prefersReducedMotion = () =>
  typeof window !== "undefined" && Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);

const easeOutCubic = (t) => 1 - (1 - t) ** 3;

function animateProgress(durationMs, onTick) {
  if (prefersReducedMotion()) {
    onTick(1);
    return () => {};
  }
  let rafId = 0;
  let start = 0;
  const step = (now) => {
    if (!start) start = now;
    const raw = Math.min(1, (now - start) / durationMs);
    onTick(easeOutCubic(raw));
    if (raw < 1) rafId = requestAnimationFrame(step);
  };
  rafId = requestAnimationFrame(step);
  return () => {
    if (rafId) cancelAnimationFrame(rafId);
  };
}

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

function positionTooltip(tip, x, y, containerWidth) {
  const clampedX = Math.max(72, Math.min(containerWidth - 72, x));
  const clampedY = Math.max(42, y - 10);
  tip.style.left = `${clampedX}px`;
  tip.style.top = `${clampedY}px`;
  tip.classList.remove("d-none");
}

export function createBudgetComparisonChart(budgetSummary) {
  const wrap = el("div", { className: "chart chart-compact" });
  const canvas = el("canvas", { role: "img", "aria-label": "Biểu đồ so sánh dự trù kinh phí kỳ tới theo 3 phương án A, B, C" });
  const tip = el("div", { className: "chart-tooltip d-none" });
  wrap.append(canvas, tip);
  const ctx = canvas.getContext("2d");

  const budgetA = Number(budgetSummary?.budgetA || 0);
  const bars = [
    { label: "PA A · Trung bình", short: "Phương án A (thủ công 4 tuần)", value: budgetA, color: "#94a3b8", gradEnd: "#64748b" },
    { label: "PA B · Random Forest", short: "Phương án B (ML chưa xét hạn)", value: Number(budgetSummary?.budgetB || 0), color: "#3b82f6", gradEnd: "#2563eb" },
    { label: "PA C · Xét hạn dùng", short: "Phương án C (ML + FEFO đề xuất)", value: Number(budgetSummary?.budgetC || 0), color: "#14b8a6", gradEnd: "#0d9488" },
  ];
  const maxVal = Math.max(1, ...bars.map((b) => b.value)) * 1.24;
  let hovered = -1;
  let hitBoxes = [];
  let progress = prefersReducedMotion() ? 1 : 0;

  function draw() {
    const { width, height } = canvas.getBoundingClientRect();
    if (!ctx || width < 120 || height === 0) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const top = 28;
    const bottom = height - 34;
    const left = 18;
    const right = width - 18;
    const chartH = bottom - top;

    ctx.strokeStyle = "rgba(148, 163, 184, 0.28)";
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    for (let i = 0; i <= 3; i++) {
      const y = bottom - (chartH * i) / 3;
      ctx.beginPath();
      ctx.moveTo(left, y);
      ctx.lineTo(right, y);
      ctx.stroke();
    }
    ctx.setLineDash([]);

    const slot = (right - left) / bars.length;
    const barW = Math.min(78, slot * 0.52);
    hitBoxes = [];

    bars.forEach((b, idx) => {
      const cx = left + slot * idx + slot / 2;
      const x = cx - barW / 2;
      const targetH = Math.max(4, (b.value / maxVal) * chartH);
      const h = Math.max(2, targetH * progress);
      const y = bottom - h;
      const isHover = hovered === idx;
      hitBoxes.push({ x: left + slot * idx, w: slot, cx, y: bottom - targetH, bar: b });

      if (isHover) {
        ctx.fillStyle = "rgba(13, 148, 136, 0.06)";
        ctx.fillRect(left + slot * idx + 4, top - 6, slot - 8, chartH + 10);
      }

      ctx.fillStyle = isHover ? b.gradEnd : b.color;
      roundTopRect(ctx, x, y, barW, h, 5);
      ctx.fill();

      ctx.save();
      ctx.globalAlpha = Math.min(1, progress * 1.25);
      ctx.fillStyle = "#0f172a";
      ctx.font = `${isHover ? "800" : "700"} 12px Segoe UI, system-ui, sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "bottom";
      ctx.fillText(money(b.value), cx, y - 6);
      ctx.restore();

      ctx.fillStyle = isHover ? "#0f172a" : "#475569";
      ctx.font = "600 11.5px Segoe UI, system-ui, sans-serif";
      ctx.textBaseline = "top";
      ctx.fillText(b.label, cx, bottom + 10);
    });
  }

  canvas.addEventListener("pointermove", (ev) => {
    const rect = canvas.getBoundingClientRect();
    const mx = ev.clientX - rect.left;
    const idx = hitBoxes.findIndex((box) => mx >= box.x && mx <= box.x + box.w);
    if (idx !== hovered) {
      hovered = idx;
      draw();
    }
    if (idx >= 0) {
      const box = hitBoxes[idx];
      const delta = budgetA > 0 ? Math.round(((budgetA - box.bar.value) / budgetA) * 1000) / 10 : 0;
      const note = idx === 0 ? "Mốc đối chứng thủ công" : delta >= 0 ? `Giảm ${delta}% so với PA A` : `Tăng ${Math.abs(delta)}% so với PA A`;
      tip.textContent = `${box.bar.short}: ${money(box.bar.value)} · ${note}`;
      positionTooltip(tip, box.cx, box.y, rect.width);
    } else {
      tip.classList.add("d-none");
    }
  });

  canvas.addEventListener("pointerleave", () => {
    hovered = -1;
    tip.classList.add("d-none");
    draw();
  });

  const observer = new ResizeObserver(draw);
  observer.observe(canvas);
  const stopAnim = animateProgress(350, (p) => {
    progress = p;
    draw();
  });
  return {
    chart: wrap,
    disconnect: () => {
      stopAnim();
      observer.disconnect();
    },
  };
}

export function createItemRiskChart(items) {
  const wrap = el("div", { className: "chart chart-compact" });
  const list = Array.isArray(items) ? items.slice(0, 6) : [];
  if (!list.length) {
    wrap.append(el("div", { className: "p-4 text-center text-muted small" }, "Chưa có dữ liệu vật tư để vẽ biểu đồ."));
    return { chart: wrap, disconnect: () => {} };
  }

  const canvas = el("canvas", { role: "img", "aria-label": "Biểu đồ giá trị tồn kho và nguy cơ tồn dư theo mã vật tư" });
  const tip = el("div", { className: "chart-tooltip d-none" });
  wrap.append(canvas, tip);
  const ctx = canvas.getContext("2d");

  const maxVal = Math.max(1, ...list.map((i) => Math.max(i.stockValue || 0, i.loss || 0))) * 1.15;
  let hovered = -1;
  let rowBounds = [];
  let progress = prefersReducedMotion() ? 1 : 0;

  function draw() {
    const { width, height } = canvas.getBoundingClientRect();
    if (!ctx || width < 140 || height === 0) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const labelW = Math.min(134, width * 0.33);
    const rightPad = 84;
    const barArea = Math.max(60, width - labelW - rightPad);
    const rowH = (height - 16) / Math.max(1, list.length);
    rowBounds = [];

    list.forEach((item, idx) => {
      const yTop = 8 + rowH * idx;
      const yCenter = yTop + rowH / 2;
      const barH = Math.min(13, rowH * 0.32);
      const isHover = hovered === idx;
      rowBounds.push({ yTop, yBottom: yTop + rowH, yCenter, item });

      if (isHover) {
        ctx.fillStyle = "rgba(13, 148, 136, 0.07)";
        ctx.fillRect(0, yTop + 1, width, rowH - 2);
      }

      const displayName = String(item.name || item.code || "");
      const label = displayName.length > 16 ? displayName.slice(0, 15) + "…" : displayName;
      ctx.fillStyle = "#0f172a";
      ctx.font = `${isHover ? "700" : "600"} 11.5px Segoe UI, system-ui, sans-serif`;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(label, 6, yCenter - 5);
      ctx.fillStyle = "#64748b";
      ctx.font = "10.5px ui-monospace, Consolas, monospace";
      ctx.fillText(String(item.code || ""), 6, yCenter + 9);

      const stockW = Math.max(3, Math.max(4, ((item.stockValue || 0) / maxVal) * barArea) * progress);
      const stockGrad = ctx.createLinearGradient(labelW, 0, labelW + stockW, 0);
      stockGrad.addColorStop(0, "#cbd5e1");
      stockGrad.addColorStop(1, "#94a3b8");
      ctx.fillStyle = stockGrad;
      roundRightRect(ctx, labelW, yCenter - barH - 1, stockW, barH, 4);
      ctx.fill();

      const lossVal = Number(item.loss || 0);
      if (lossVal > 0) {
        const lossW = Math.max(3, Math.max(6, (lossVal / maxVal) * barArea) * progress);
        const riskGrad = ctx.createLinearGradient(labelW, 0, labelW + lossW, 0);
        riskGrad.addColorStop(0, "#f43f5e");
        riskGrad.addColorStop(1, "#be123c");
        ctx.fillStyle = riskGrad;
        roundRightRect(ctx, labelW, yCenter + 1, lossW, barH, 4);
        ctx.fill();
      } else {
        ctx.fillStyle = "#10b981";
        roundRightRect(ctx, labelW, yCenter + 1, Math.max(2, 6 * progress), barH, 3);
        ctx.fill();
      }

      ctx.save();
      ctx.globalAlpha = Math.min(1, progress * 1.25);
      ctx.textAlign = "right";
      ctx.font = "600 11px Segoe UI, system-ui, sans-serif";
      ctx.fillStyle = lossVal > 0 ? "#be123c" : "#059669";
      ctx.fillText(lossVal > 0 ? `Rủi ro ${format(Math.round(lossVal / 1000))}k` : "An toàn", width - 6, yCenter + 3);
      ctx.restore();
    });
  }

  canvas.addEventListener("pointermove", (ev) => {
    const rect = canvas.getBoundingClientRect();
    const my = ev.clientY - rect.top;
    const idx = rowBounds.findIndex((r) => my >= r.yTop && my <= r.yBottom);
    if (idx !== hovered) {
      hovered = idx;
      draw();
    }
    if (idx >= 0) {
      const { item, yCenter } = rowBounds[idx];
      tip.textContent = `${item.code}: Tồn ${money(item.stockValue || 0)} · Nguy cơ hết hạn ${money(item.loss || 0)}`;
      positionTooltip(tip, rect.width / 2, yCenter, rect.width);
    } else {
      tip.classList.add("d-none");
    }
  });

  canvas.addEventListener("pointerleave", () => {
    hovered = -1;
    tip.classList.add("d-none");
    draw();
  });

  const observer = new ResizeObserver(draw);
  observer.observe(canvas);
  const stopAnim = animateProgress(350, (p) => {
    progress = p;
    draw();
  });
  return {
    chart: wrap,
    disconnect: () => {
      stopAnim();
      observer.disconnect();
    },
  };
}
