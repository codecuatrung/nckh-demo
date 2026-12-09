export const actualColor = "#0f6e43";
export const forecastColor = "#6941c6";
export const bandFill = "rgba(105, 65, 198, 0.14)";

export function createForecastChart(points, formatNumber, formatDate) {
  const chart = document.createElement("div");
  chart.className = "chart";
  const canvas = document.createElement("canvas");
  canvas.tabIndex = 0;
  canvas.setAttribute("role", "img");
  canvas.setAttribute(
    "aria-label",
    "Biểu đồ nhu cầu thực tế và dự báo 3 kịch bản (thấp, cơ sở, cao) theo tuần."
  );
  const readout = document.createElement("p");
  readout.className = "chart-readout";
  chart.append(canvas, readout);

  const context = canvas.getContext("2d");
  const split = points.findIndex((point) => point.forecast);
  const maxVal = Math.max(
    1,
    ...points.map((point) => Math.max(point.value, point.high ?? point.value))
  );
  const targetInterval = maxVal / 4;
  const magnitude = 10 ** Math.floor(Math.log10(targetInterval));
  const interval = [1, 2, 2.5, 5, 10]
    .map((step) => step * magnitude)
    .find((step) => step >= targetInterval);
  const scale = interval * 4;
  let active = null;
  let bounds;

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
    const left = context.measureText(formatNumber(scale)).width + 12;
    const right = width - 7;
    const top = 14;
    const bottom = height - 29;
    const step = (right - left) / (points.length - 1);
    const x = (index) => left + index * step;
    const y = (value) => bottom - ((bottom - top) * value) / scale;
    bounds = { left, step };

    const separator = x(split - 0.5);
    context.fillStyle = "#f3efff";
    context.fillRect(separator, top, right - separator, bottom - top);
    context.textAlign = "right";
    context.textBaseline = "middle";
    for (let tick = 0; tick <= 4; tick++) {
      const value = interval * tick;
      context.fillStyle = "#506477";
      context.fillText(formatNumber(value), left - 6, y(value));
      context.strokeStyle = "#e0e9e3";
      context.lineWidth = 1;
      context.beginPath();
      context.moveTo(left, y(value));
      context.lineTo(right, y(value));
      context.stroke();
    }
    context.fillStyle = "#506477";
    const divisions = width >= 540 ? 5 : 2;
    for (let offset = 0; offset <= divisions; offset++) {
      const index = Math.round((offset * (points.length - 1)) / divisions);
      context.textAlign = offset === 0 ? "left" : offset === divisions ? "right" : "center";
      context.fillText(formatDate(points[index].date).slice(0, 5), x(index), height - 11);
    }

    // Dải kịch bản Thấp – Cao cho giai đoạn dự báo
    if (split >= 0 && points[split]?.low != null && points[split]?.high != null) {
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
    for (const [start, end, color] of [
      [0, split, actualColor],
      [split, points.length, forecastColor],
    ]) {
      context.strokeStyle = color;
      context.setLineDash(start === split ? [6, 4] : []);
      context.beginPath();
      context.moveTo(x(start), y(points[start].value));
      for (let index = start + 1; index < end; index++) context.lineTo(x(index), y(points[index].value));
      context.stroke();
    }
    context.setLineDash([]);

    if (active !== null) {
      const cursorX = x(active);
      const cursorY = y(points[active].value);
      context.strokeStyle = "#9bacbd";
      context.lineWidth = 1;
      context.setLineDash([4, 4]);
      context.beginPath();
      context.moveTo(cursorX, top);
      context.lineTo(cursorX, bottom);
      context.stroke();
      context.setLineDash([]);
      context.fillStyle = points[active].forecast ? forecastColor : actualColor;
      context.beginPath();
      context.arc(cursorX, cursorY, 4.5, 0, 2 * Math.PI);
      context.fill();
    }
  }

  function select(index) {
    if (active === index && readout.textContent) return;
    active = index;
    if (index === null) {
      readout.textContent = "Rê chuột, chạm hoặc dùng phím mũi tên để xem số liệu theo tuần.";
    } else {
      const { date, value, forecast, low, high } = points[index];
      if (forecast && low != null && high != null) {
        readout.textContent = `${formatDate(date)} · Dự báo cơ sở ${formatNumber(value)} đv (Thấp: ${formatNumber(low)} – Cao: ${formatNumber(high)})`;
      } else {
        readout.textContent = `${formatDate(date)} · ${forecast ? "Dự báo" : "Thực tế"} ${formatNumber(value)} đơn vị`;
      }
    }
    draw();
  }

  function pointAt(event) {
    if (!bounds) return;
    const offset = event.clientX - canvas.getBoundingClientRect().left;
    const index = Math.round((offset - bounds.left) / bounds.step);
    select(Math.min(points.length - 1, Math.max(0, index)));
  }

  canvas.addEventListener("pointermove", pointAt);
  canvas.addEventListener("pointerdown", pointAt);
  canvas.addEventListener("pointerleave", (event) => {
    if (event.pointerType === "mouse" && document.activeElement !== canvas) select(null);
  });
  canvas.addEventListener("focus", () => select(active ?? split));
  canvas.addEventListener("blur", () => select(null));
  canvas.addEventListener("keydown", (event) => {
    const direction = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!direction && event.key !== "Home" && event.key !== "End") return;
    event.preventDefault();
    if (event.key === "Home") select(0);
    else if (event.key === "End") select(points.length - 1);
    else select(Math.min(points.length - 1, Math.max(0, (active ?? split) + direction)));
  });
  select(null);
  const observer = new ResizeObserver(draw);
  observer.observe(canvas);
  return { chart, disconnect: () => observer.disconnect() };
}
