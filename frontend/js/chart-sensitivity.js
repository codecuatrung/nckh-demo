/** Biểu đồ phân tích độ nhạy giá trị hết hạn theo mức dự phòng (Hình 3). */
import { el, format, money } from "/js/ui.js";

const prefersReducedMotion = () =>
  typeof window !== "undefined" && Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);

const easeOutCubic = (t) => 1 - (1 - t) ** 3;

export function createSensitivityChart(rows) {
  const wrap = el("div", { className: "chart" });
  const canvas = el("canvas", {
    role: "img",
    "aria-label": "Hình 3: Phân tích độ nhạy giá trị hết hạn theo mức dự phòng giữa ba phương án A, B, C.",
  });
  const readout = el("p", { className: "chart-readout" }, "Hình 3 · So sánh giá trị hết hạn (₫) theo mức tồn dự phòng của 3 phương án A, B, C.");
  wrap.append(canvas, readout);

  const ctx = canvas.getContext("2d");
  const series = [
    { key: "costA", label: "Phương án A (TB)", color: "#6c757d" },
    { key: "costB", label: "Phương án B (RF)", color: "#0d6efd" },
    { key: "costC", label: "Phương án C (Xét hạn dùng)", color: "#198754" },
  ];
  const maxVal = Math.max(1, ...rows.flatMap((r) => [r.costA, r.costB, r.costC]));
  let progress = prefersReducedMotion() ? 1 : 0;

  function draw() {
    const { width, height } = canvas.getBoundingClientRect();
    if (!ctx || width < 100 || height === 0) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.font = "11px Segoe UI, system-ui, sans-serif";

    const left = Math.max(60, ctx.measureText(money(maxVal)).width + 14);
    const right = width - 16;
    const top = 16;
    const bottom = height - 30;
    const stepX = rows.length > 1 ? (right - left) / (rows.length - 1) : 0;
    const x = (i) => left + i * stepX;
    const y = (v) => bottom - ((bottom - top) * v) / (maxVal * 1.1);

    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (let t = 0; t <= 4; t++) {
      const val = (maxVal * 1.1 * t) / 4;
      ctx.fillStyle = "#506477";
      ctx.fillText(format(Math.round(val)), left - 8, y(val));
      ctx.strokeStyle = "#e0e9e3";
      ctx.beginPath();
      ctx.moveTo(left, y(val));
      ctx.lineTo(right, y(val));
      ctx.stroke();
    }

    ctx.textAlign = "center";
    ctx.fillStyle = "#506477";
    rows.forEach((r, i) => ctx.fillText(`DP ${format(r.reserve)}`, x(i), height - 11));

    ctx.save();
    if (progress < 1) {
      ctx.beginPath();
      ctx.rect(left - 6, top - 8, (right - left + 12) * progress, bottom - top + 16);
      ctx.clip();
    }
    for (const s of series) {
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.key === "costC" ? 3 : 2;
      ctx.beginPath();
      rows.forEach((r, i) => {
        if (i === 0) ctx.moveTo(x(i), y(r[s.key]));
        else ctx.lineTo(x(i), y(r[s.key]));
      });
      ctx.stroke();
      ctx.fillStyle = s.color;
      rows.forEach((r, i) => {
        ctx.beginPath();
        ctx.arc(x(i), y(r[s.key]), 4, 0, Math.PI * 2);
        ctx.fill();
      });
    }
    ctx.restore();
  }

  const observer = new ResizeObserver(draw);
  observer.observe(canvas);
  let rafId = 0;
  if (!prefersReducedMotion()) {
    let startTs = 0;
    const step = (now) => {
      if (!startTs) startTs = now;
      const raw = Math.min(1, (now - startTs) / 350);
      progress = easeOutCubic(raw);
      draw();
      if (raw < 1) rafId = requestAnimationFrame(step);
    };
    rafId = requestAnimationFrame(step);
  } else {
    draw();
  }
  return {
    chart: wrap,
    disconnect: () => {
      if (rafId) cancelAnimationFrame(rafId);
      observer.disconnect();
    },
  };
}
