/**
 * Zero-dependency, high-DPI HTML5 Canvas renderer for all 5 FinPulse charts.
 */
(function () {
  const CATEGORY_COLORS = {
    Food: "#6366f1",
    Travel: "#22d3ee",
    Shopping: "#f59e0b",
    College: "#10b981",
    Healthcare: "#ef4444",
    Entertainment: "#ec4899",
    Bills: "#a855f7",
    Others: "#64748b",
  };

  window.FinPulseCurrency = { code: "INR", symbol: "₹", locale: "en-IN" };

  function fmtChart(val, decimals = 0) {
    const c = window.FinPulseCurrency || { symbol: "₹", locale: "en-IN" };
    return `${c.symbol}${Number(val || 0).toLocaleString(c.locale, {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })}`;
  }

  function getThemeColors() {
    const styles = getComputedStyle(document.documentElement);
    return {
      text: styles.getPropertyValue("--text").trim() || "#f1f5f9",
      muted: styles.getPropertyValue("--text-muted").trim() || "#94a3b8",
      border: styles.getPropertyValue("--border").trim() || "rgba(148,163,184,0.2)",
      primary: styles.getPropertyValue("--primary").trim() || "#6366f1",
      accent: styles.getPropertyValue("--accent").trim() || "#22d3ee",
      elev: styles.getPropertyValue("--bg-elev").trim() || "#121931",
      warn: styles.getPropertyValue("--warn").trim() || "#f59e0b",
      danger: styles.getPropertyValue("--danger").trim() || "#ef4444",
      success: styles.getPropertyValue("--success").trim() || "#10b981",
    };
  }

  function setupCanvas(canvas) {
    const rect = canvas.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const width = Math.max(220, Math.floor(rect.width));
    const height = Math.max(150, Math.floor(rect.height));
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, width, height };
  }

  function drawEmptyState(ctx, width, height, message, colors) {
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = colors.muted;
    ctx.font = "500 12px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(message, width / 2, height / 2);
  }

  // 1. Line Chart
  function renderTrendChart(canvas, data, hoverIndex = -1) {
    const colors = getThemeColors();
    const { ctx, width, height } = setupCanvas(canvas);
    if (!data || data.length === 0) {
      drawEmptyState(ctx, width, height, "No spending data for this period", colors);
      return;
    }

    const pad = { top: 18, right: 16, bottom: 26, left: 46 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    const maxVal = Math.max(10, ...data.map((d) => Math.max(d.amount || 0, d.rolling_avg || 0)));
    const yMax = Math.ceil(maxVal * 1.15);

    ctx.clearRect(0, 0, width, height);
    ctx.strokeStyle = colors.border;
    ctx.fillStyle = colors.muted;
    ctx.font = "11px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";

    for (let i = 0; i <= 4; i++) {
      const ratio = i / 4;
      const y = pad.top + plotH - ratio * plotH;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + plotW, y);
      ctx.stroke();
      ctx.fillText(fmtChart(Math.round(ratio * yMax)), pad.left - 8, y);
    }

    const stepX = data.length > 1 ? plotW / (data.length - 1) : plotW;
    const xAt = (i) => (data.length > 1 ? pad.left + i * stepX : pad.left + plotW / 2);
    const yAt = (v) => pad.top + plotH - (v / yMax) * plotH;

    const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + plotH);
    grad.addColorStop(0, "rgba(99, 102, 241, 0.28)");
    grad.addColorStop(1, "rgba(99, 102, 241, 0.01)");

    ctx.beginPath();
    ctx.moveTo(xAt(0), pad.top + plotH);
    data.forEach((d, i) => ctx.lineTo(xAt(i), yAt(d.amount)));
    ctx.lineTo(xAt(data.length - 1), pad.top + plotH);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    ctx.beginPath();
    data.forEach((d, i) => (i === 0 ? ctx.moveTo(xAt(i), yAt(d.amount)) : ctx.lineTo(xAt(i), yAt(d.amount))));
    ctx.strokeStyle = colors.primary;
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.beginPath();
    data.forEach((d, i) => (i === 0 ? ctx.moveTo(xAt(i), yAt(d.rolling_avg)) : ctx.lineTo(xAt(i), yAt(d.rolling_avg))));
    ctx.strokeStyle = colors.accent;
    ctx.lineWidth = 2.3;
    ctx.setLineDash([5, 3]);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = colors.muted;
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const labelCount = Math.min(6, data.length);
    for (let k = 0; k < labelCount; k++) {
      const idx = labelCount === 1 ? 0 : Math.round((k * (data.length - 1)) / (labelCount - 1));
      ctx.fillText(data[idx].date.slice(5), xAt(idx), pad.top + plotH + 7);
    }

    if (hoverIndex >= 0 && hoverIndex < data.length) {
      const item = data[hoverIndex];
      const hx = xAt(hoverIndex);
      const hy = yAt(item.amount);
      ctx.strokeStyle = colors.muted;
      ctx.beginPath();
      ctx.moveTo(hx, pad.top);
      ctx.lineTo(hx, pad.top + plotH);
      ctx.stroke();

      ctx.fillStyle = colors.primary;
      ctx.beginPath();
      ctx.arc(hx, hy, 4.5, 0, Math.PI * 2);
      ctx.fill();

      const tip = `${item.date} · ${fmtChart(item.amount, 2)} (7d avg ${fmtChart(item.rolling_avg, 2)})`;
      ctx.font = "600 11px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
      const tw = ctx.measureText(tip).width + 14;
      const tx = Math.min(Math.max(pad.left, hx - tw / 2), width - tw - 6);
      ctx.fillStyle = colors.elev;
      ctx.strokeStyle = colors.primary;
      ctx.beginPath();
      ctx.roundRect(tx, 4, tw, 22, 6);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = colors.text;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(tip, tx + 7, 15);
    }

    canvas._trendMeta = { data, pad, plotW, stepX };
  }

  // 2. Pie Chart (Category-wise spending)
  function renderPieChart(canvas, categories) {
    const colors = getThemeColors();
    const { ctx, width, height } = setupCanvas(canvas);
    const active = (categories || []).filter((c) => c.amount > 0);
    const total = active.reduce((acc, c) => acc + c.amount, 0);
    if (total <= 0) {
      drawEmptyState(ctx, width, height, "No spend yet", colors);
      return;
    }

    const cx = width / 2;
    const cy = height / 2;
    const radius = Math.min(width, height) * 0.43;

    ctx.clearRect(0, 0, width, height);
    let angle = -Math.PI / 2;
    active.forEach((cat) => {
      const slice = (cat.amount / total) * Math.PI * 2;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, radius, angle, angle + slice);
      ctx.closePath();
      ctx.fillStyle = CATEGORY_COLORS[cat.category] || "#64748b";
      ctx.fill();
      ctx.strokeStyle = colors.elev;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      angle += slice;
    });
  }

  // 3. Doughnut Chart (Budget utilization)
  function renderBudgetDoughnutChart(canvas, usedPct, monthSpend, totalBudget) {
    const colors = getThemeColors();
    const { ctx, width, height } = setupCanvas(canvas);
    ctx.clearRect(0, 0, width, height);

    const cx = width / 2;
    const cy = height / 2;
    const outerR = Math.min(width, height) * 0.43;
    const innerR = outerR * 0.66;

    const clamped = Math.min(100, Math.max(0, Number(usedPct || 0)));
    const usedAngle = (clamped / 100) * Math.PI * 2;
    const ringColor = clamped >= 100 ? colors.danger : clamped >= 80 ? colors.warn : colors.success;

    // Track
    ctx.beginPath();
    ctx.arc(cx, cy, outerR, 0, Math.PI * 2);
    ctx.arc(cx, cy, innerR, Math.PI * 2, 0, true);
    ctx.closePath();
    ctx.fillStyle = colors.border;
    ctx.fill();

    // Used arc
    if (clamped > 0) {
      ctx.beginPath();
      ctx.arc(cx, cy, outerR, -Math.PI / 2, -Math.PI / 2 + usedAngle);
      ctx.arc(cx, cy, innerR, -Math.PI / 2 + usedAngle, -Math.PI / 2, true);
      ctx.closePath();
      ctx.fillStyle = ringColor;
      ctx.fill();
    }

    ctx.fillStyle = colors.text;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = "700 17px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.fillText(`${usedPct || 0}%`, cx, cy - 8);
    ctx.fillStyle = colors.muted;
    ctx.font = "500 10.5px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.fillText(`${fmtChart(monthSpend, 0)} / ${fmtChart(totalBudget, 0)}`, cx, cy + 11);
  }

  // 4. Bar Chart (Day of week comparison)
  function renderWeekdayChart(canvas, weekdayData) {
    const colors = getThemeColors();
    const { ctx, width, height } = setupCanvas(canvas);
    if (!weekdayData || weekdayData.length === 0) {
      drawEmptyState(ctx, width, height, "No comparison data", colors);
      return;
    }

    const pad = { top: 18, right: 12, bottom: 26, left: 42 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    const maxVal = Math.max(10, ...weekdayData.map((d) => d.avg || 0));
    const yMax = Math.ceil(maxVal * 1.18);

    ctx.clearRect(0, 0, width, height);
    ctx.strokeStyle = colors.border;
    ctx.fillStyle = colors.muted;
    ctx.font = "11px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";

    for (let i = 0; i <= 3; i++) {
      const r = i / 3;
      const y = pad.top + plotH - r * plotH;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + plotW, y);
      ctx.stroke();
      ctx.fillText(fmtChart(Math.round(r * yMax)), pad.left - 6, y);
    }

    const slotW = plotW / weekdayData.length;
    const barW = Math.min(32, slotW * 0.56);

    weekdayData.forEach((d, i) => {
      const x = pad.left + i * slotW + (slotW - barW) / 2;
      const h = (d.avg / yMax) * plotH;
      const y = pad.top + plotH - h;
      ctx.fillStyle = i >= 5 ? colors.accent : colors.primary;
      ctx.beginPath();
      ctx.roundRect(x, y, barW, Math.max(2, h), [5, 5, 0, 0]);
      ctx.fill();

      ctx.fillStyle = colors.muted;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(d.day, x + barW / 2, pad.top + plotH + 7);
    });
  }

  // 5. Stacked Bar Chart (Monthly Category Comparison)
  function renderStackedBarChart(canvas, stackedData) {
    const colors = getThemeColors();
    const { ctx, width, height } = setupCanvas(canvas);
    if (!stackedData || stackedData.length === 0) {
      drawEmptyState(ctx, width, height, "No monthly comparison data", colors);
      return;
    }

    const cats = Object.keys(CATEGORY_COLORS);
    const totals = stackedData.map((row) => cats.reduce((s, c) => s + (row[c] || 0), 0));
    const maxVal = Math.max(10, ...totals);
    const yMax = Math.ceil(maxVal * 1.15);

    const pad = { top: 18, right: 12, bottom: 26, left: 46 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    ctx.clearRect(0, 0, width, height);
    ctx.strokeStyle = colors.border;
    ctx.fillStyle = colors.muted;
    ctx.font = "11px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";

    for (let i = 0; i <= 3; i++) {
      const r = i / 3;
      const y = pad.top + plotH - r * plotH;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + plotW, y);
      ctx.stroke();
      ctx.fillText(fmtChart(Math.round(r * yMax)), pad.left - 6, y);
    }

    const slotW = plotW / stackedData.length;
    const barW = Math.min(44, slotW * 0.54);

    stackedData.forEach((row, idx) => {
      const x = pad.left + idx * slotW + (slotW - barW) / 2;
      let yCursor = pad.top + plotH;
      cats.forEach((c) => {
        const val = row[c] || 0;
        if (val <= 0) return;
        const h = (val / yMax) * plotH;
        yCursor -= h;
        ctx.fillStyle = CATEGORY_COLORS[c];
        ctx.fillRect(x, yCursor, barW, h);
      });

      ctx.fillStyle = colors.muted;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(row.month, x + barW / 2, pad.top + plotH + 7);
    });
  }

  window.FinPulseCharts = {
    CATEGORY_COLORS,
    renderTrendChart,
    renderPieChart,
    renderBudgetDoughnutChart,
    renderWeekdayChart,
    renderStackedBarChart,
  };
})();
