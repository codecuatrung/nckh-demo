const prefersReducedMotion = () =>
  typeof window !== "undefined" && Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);

const easeOutCubic = (t) => 1 - (1 - t) ** 3;

export const actualColor = "#0d9488";
export const forecastColor = "#6366f1";
export const bandFill = "rgba(99, 102, 241, 0.16)";

export function createForecastChart(points, formatNumber, formatDate) {
  const chart = document.createElement("div");
  chart.className = "chart";
  if (!Array.isArray(points) || points.length === 0) {
    const empty = document.createElement("p");
    empty.className = "text-muted small p-3 mb-0";
    empty.textContent = "Chưa có dữ liệu chuỗi tuần để hiển thị biểu đồ.";
    chart.append(empty);
    return { chart, disconnect: () => {} };
  }

  const canvas = document.createElement("canvas");
  canvas.tabIndex = 0;
  canvas.setAttribute("role", "img");
  canvas.setAttribute(
    "aria-label",
    "Biểu đồ nhu cầu thực tế và dự báo 3 kịch bản (thấp, cơ sở, cao) theo tuần."
  );
  const tooltip = document.createElement("div");
  tooltip.className = "chart-tooltip d-none";
  const readout = document.createElement("p");
  readout.className = "chart-readout";
  chart.append(canvas, tooltip, readout);

  const context = canvas.getContext("2d");
  const rawSplit = points.findIndex((point) => point.forecast);
  const split = rawSplit === -1 ? points.length : rawSplit;
  const maxVal = Math.max(
    1,
    ...points.map((point) => Math.max(Number(point.value || 0), Number(point.high ?? point.value ?? 0)))
  );
  const targetInterval = maxVal / 4;
  const magnitude = 10 ** Math.floor(Math.log10(Math.max(1e-6, targetInterval)));
  const interval =
    [1, 2, 2.5, 5, 10].map((step) => step * magnitude).find((step) => step >= targetInterval) || 1;
  const scale = interval * 4;
  let active = null;
  let bounds;
  let progress = prefersReducedMotion() ? 1 : 0;

  function draw() {
    const { width, height } = canvas.getBoundingClientRect();
    if (!context || width < 100 || height === 0) return;
    const ratio = window.devicePixelRatio || 1;
    const pixelWidth = Math.round(width * ratio);
    const pixelHeight = Math.round(height * ratio);
    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    context.font = "11px Segoe UI, system-ui, sans-serif";
    const left = context.measureText(formatNumber(scale)).width + 14;
    const right = width - 10;
    const top = 16;
    const bottom = height - 30;
    const denom = Math.max(1, points.length - 1);
    const step = (right - left) / denom;
    const x = (index) => left + index * step;
    const y = (value) => bottom - ((bottom - top) * Math.max(0, Number(value || 0))) / scale;
    bounds = { left, step, width, top, bottom };

    if (split < points.length) {
      const separator = split > 0 ? x(split - 0.5) : left;
      context.fillStyle = "rgba(99, 102, 241, 0.05)";
      context.fillRect(separator, top, right - separator, bottom - top);
    }

    context.textAlign = "right";
    context.textBaseline = "middle";
    for (let tick = 0; tick <= 4; tick++) {
      const value = interval * tick;
      context.fillStyle = "#64748b";
      context.fillText(formatNumber(value), left - 7, y(value));
      context.strokeStyle = "rgba(148, 163, 184, 0.26)";
      context.lineWidth = 1;
      context.setLineDash(tick === 0 ? [] : [4, 4]);
      context.beginPath();
      context.moveTo(left, y(value));
      context.lineTo(right, y(value));
      context.stroke();
    }
    context.setLineDash([]);

    context.fillStyle = "#64748b";
    const divisions = Math.min(points.length - 1, width >= 540 ? 5 : 2);
    if (divisions > 0) {
      for (let offset = 0; offset <= divisions; offset++) {
        const index = Math.round((offset * (points.length - 1)) / divisions);
        context.textAlign = offset === 0 ? "left" : offset === divisions ? "right" : "center";
        context.fillText(formatDate(points[index].date).slice(0, 5), x(index), height - 11);
      }
    }

    // Quét đường thực tế, dải kịch bản và đường dự báo từ trái sang phải
    context.save();
    if (progress < 1) {
      context.beginPath();
      context.rect(left - 2, top - 8, (right - left + 4) * progress, bottom - top + 16);
      context.clip();
    }

    // Tô nền mờ dưới đường thực tế
    if (split > 1) {
      const areaGrad = context.createLinearGradient(0, top, 0, bottom);
      areaGrad.addColorStop(0, "rgba(13, 148, 136, 0.16)");
      areaGrad.addColorStop(1, "rgba(13, 148, 136, 0.0)");
      context.fillStyle = areaGrad;
      context.beginPath();
      context.moveTo(x(0), bottom);
      for (let i = 0; i < split; i++) context.lineTo(x(i), y(points[i].value));
      context.lineTo(x(split - 1), bottom);
      context.closePath();
      context.fill();
    }

    // Dải kịch bản Thấp – Cao cho giai đoạn dự báo
    if (split < points.length && points[split]?.low != null && points[split]?.high != null) {
      context.fillStyle = bandFill;
      context.beginPath();
      context.moveTo(x(split), y(points[split].high));
      for (let i = split + 1; i < points.length; i++) context.lineTo(x(i), y(points[i].high));
      for (let i = points.length - 1; i >= split; i--) context.lineTo(x(i), y(points[i].low));
      context.closePath();
      context.fill();
    }

    context.lineWidth = 2.4;
    context.lineJoin = "round";
    context.lineCap = "round";
    for (const [start, end, color, dashed] of [
      [0, split, actualColor, false],
      [split, points.length, forecastColor, true],
    ]) {
      if (start >= end || start < 0 || start >= points.length) continue;
      context.strokeStyle = color;
      context.setLineDash(dashed ? [6, 4] : []);
      context.beginPath();
      context.moveTo(x(start), y(points[start].value));
      for (let index = start + 1; index < end; index++) context.lineTo(x(index), y(points[index].value));
      context.stroke();
    }
    context.setLineDash([]);
    context.restore();

    if (active !== null && points[active]) {
      const cursorX = x(active);
      const cursorY = y(points[active].value);
      context.strokeStyle = "rgba(100, 116, 139, 0.55)";
      context.lineWidth = 1;
      context.setLineDash([4, 4]);
      context.beginPath();
      context.moveTo(cursorX, top);
      context.lineTo(cursorX, bottom);
      context.stroke();
      context.setLineDash([]);

      context.fillStyle = "#ffffff";
      context.beginPath();
      context.arc(cursorX, cursorY, 6.5, 0, 2 * Math.PI);
      context.fill();

      context.fillStyle = points[active].forecast ? forecastColor : actualColor;
      context.beginPath();
      context.arc(cursorX, cursorY, 4.2, 0, 2 * Math.PI);
      context.fill();

      const clampedX = Math.max(85, Math.min(width - 85, cursorX));
      const clampedY = Math.max(40, cursorY - 12);
      tooltip.style.left = `${clampedX}px`;
      tooltip.style.top = `${clampedY}px`;
      tooltip.classList.remove("d-none");
    } else {
      tooltip.classList.add("d-none");
    }
  }

  function select(index) {
    if (active === index && readout.textContent) return;
    active = index;
    if (index === null || !points[index]) {
      readout.textContent = "Rê chuột, chạm hoặc dùng phím mũi tên để xem số liệu theo tuần.";
      tooltip.classList.add("d-none");
    } else {
      const { date, value, forecast, low, high } = points[index];
      if (forecast && low != null && high != null) {
        const msg = `${formatDate(date)} · Cơ sở ${formatNumber(value)} đv (${formatNumber(low)} – ${formatNumber(high)})`;
        readout.textContent = `${formatDate(date)} · Dự báo cơ sở ${formatNumber(value)} đv (Thấp: ${formatNumber(low)} – Cao: ${formatNumber(high)})`;
        tooltip.textContent = msg;
      } else {
        const msg = `${formatDate(date)} · ${forecast ? "Dự báo" : "Thực tế"} ${formatNumber(value)} đv`;
        readout.textContent = `${formatDate(date)} · ${forecast ? "Dự báo" : "Thực tế"} ${formatNumber(value)} đơn vị`;
        tooltip.textContent = msg;
      }
    }
    draw();
  }

  function pointAt(event) {
    if (!bounds) return;
    const offset = event.clientX - canvas.getBoundingClientRect().left;
    const index = Math.round((offset - bounds.left) / Math.max(1e-6, bounds.step));
    select(Math.min(points.length - 1, Math.max(0, index)));
  }

  const defaultFocus = Math.min(points.length - 1, Math.max(0, split));
  canvas.addEventListener("pointermove", pointAt);
  canvas.addEventListener("pointerdown", pointAt);
  canvas.addEventListener("pointerleave", (event) => {
    if (event.pointerType === "mouse" && document.activeElement !== canvas) select(null);
  });
  canvas.addEventListener("focus", () => select(active ?? defaultFocus));
  canvas.addEventListener("blur", () => select(null));
  canvas.addEventListener("keydown", (event) => {
    const direction = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!direction && event.key !== "Home" && event.key !== "End") return;
    event.preventDefault();
    if (event.key === "Home") select(0);
    else if (event.key === "End") select(points.length - 1);
    else select(Math.min(points.length - 1, Math.max(0, (active ?? defaultFocus) + direction)));
  });
  select(null);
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
  }
  return {
    chart,
    disconnect: () => {
      if (rafId) cancelAnimationFrame(rafId);
      observer.disconnect();
    },
  };
}
