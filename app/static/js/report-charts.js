/* Offline canvas charts. No external charting library is required. */
(() => {
  const dataNode = document.getElementById("report-chart-data");
  if (!dataNode) return;
  let data;
  try { data = JSON.parse(dataNode.textContent || "{}"); } catch (_error) { return; }

  const palette = ["#2864dc", "#e19a37", "#269b72", "#9a78d3", "#d36a75", "#6c879d", "#9aa6b2"];
  const number = (value) => Number.isFinite(Number(value)) ? Number(value) : 0;

  function canvasContext(canvas) {
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const width = Math.max(260, Math.floor(rect.width || 480));
    const height = Math.max(170, Math.floor(rect.height || 250));
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.floor(width * ratio);
    canvas.height = Math.floor(height * ratio);
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.font = "11px system-ui, sans-serif";
    ctx.fillStyle = "#738094";
    return {ctx, width, height};
  }

  function drawLegend(ctx, entries, x, y, maxWidth) {
    let cursorX = x;
    let cursorY = y;
    ctx.font = "11px system-ui, sans-serif";
    for (const entry of entries) {
      const textWidth = ctx.measureText(entry.label).width;
      const needed = textWidth + 28;
      if (cursorX + needed > maxWidth && cursorX > x) { cursorX = x; cursorY += 17; }
      ctx.fillStyle = entry.color;
      ctx.fillRect(cursorX, cursorY - 8, 9, 9);
      ctx.fillStyle = "#667487";
      ctx.fillText(entry.label, cursorX + 14, cursorY);
      cursorX += needed + 15;
    }
  }

  function drawBars(id, labels, series) {
    const canvas = document.getElementById(id);
    const setup = canvasContext(canvas);
    if (!setup) return;
    const {ctx, width, height} = setup;
    const left = 38, right = 10, top = 14, bottom = 48;
    const plotW = width - left - right, plotH = height - top - bottom;
    const maxValue = Math.max(1, ...series.flatMap(s => s.values.map(number)));
    ctx.strokeStyle = "#edf0f4"; ctx.fillStyle = "#8a96a6"; ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const y = top + plotH * i / 4;
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(width - right, y); ctx.stroke();
      ctx.textAlign = "right"; ctx.fillText(Math.round(maxValue * (4 - i) / 4).toLocaleString(), left - 7, y + 4);
    }
    const groupW = plotW / Math.max(labels.length, 1);
    const barW = Math.max(2, Math.min(24, groupW * .68 / Math.max(series.length, 1)));
    labels.forEach((label, i) => {
      const groupStart = left + i * groupW + (groupW - barW * series.length) / 2;
      series.forEach((s, j) => {
        const value = Math.max(0, number(s.values[i]));
        const barH = value / maxValue * plotH;
        ctx.fillStyle = s.color;
        ctx.fillRect(groupStart + j * barW, top + plotH - barH, Math.max(1, barW - 2), barH);
      });
      const stride = Math.max(1, Math.ceil(labels.length / 8));
      if (i % stride === 0 || i === labels.length - 1) {
        ctx.save(); ctx.translate(left + i * groupW + groupW / 2, top + plotH + 15);
        ctx.rotate(-.35); ctx.textAlign = "right"; ctx.fillStyle = "#738094";
        ctx.fillText(String(label), 0, 0); ctx.restore();
      }
    });
    drawLegend(ctx, series.map(s => ({label:s.name,color:s.color})), left, height - 7, width - 8);
  }

  function drawLine(id, labels, values) {
    const canvas = document.getElementById(id);
    const setup = canvasContext(canvas);
    if (!setup) return;
    const {ctx, width, height} = setup;
    const left = 38, right = 12, top = 14, bottom = 48;
    const plotW = width - left - right, plotH = height - top - bottom;
    const maxValue = Math.max(1, ...values.map(number));
    ctx.strokeStyle = "#edf0f4"; ctx.fillStyle = "#8a96a6";
    for (let i = 0; i <= 4; i++) {
      const y = top + plotH * i / 4;
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(width - right, y); ctx.stroke();
      ctx.textAlign = "right"; ctx.fillText(Math.round(maxValue * (4 - i) / 4).toLocaleString(), left - 7, y + 4);
    }
    const points = values.map((value, i) => ({
      x: left + (values.length <= 1 ? plotW / 2 : i * plotW / (values.length - 1)),
      y: top + plotH - Math.max(0, number(value)) / maxValue * plotH,
    }));
    if (points.length) {
      ctx.strokeStyle = palette[0]; ctx.lineWidth = 2.5; ctx.beginPath(); ctx.moveTo(points[0].x, points[0].y);
      points.slice(1).forEach(point => ctx.lineTo(point.x, point.y)); ctx.stroke();
      points.forEach(point => { ctx.fillStyle = palette[0]; ctx.beginPath(); ctx.arc(point.x, point.y, 3.2, 0, Math.PI*2); ctx.fill(); });
    }
    const stride = Math.max(1, Math.ceil(labels.length / 8));
    labels.forEach((label, i) => { if (i % stride === 0 || i === labels.length - 1) {
      ctx.save(); ctx.translate(left + (labels.length <= 1 ? plotW/2 : i*plotW/(labels.length-1)), top + plotH + 15);
      ctx.rotate(-.35); ctx.textAlign = "right"; ctx.fillStyle = "#738094"; ctx.fillText(String(label), 0, 0); ctx.restore();
    }});
    drawLegend(ctx, [{label:"Units dispensed",color:palette[0]}], left, height - 7, width - 8);
  }

  function drawDonut(id, labels, values) {
    const canvas = document.getElementById(id);
    const setup = canvasContext(canvas);
    if (!setup) return;
    const {ctx, width, height} = setup;
    const total = values.reduce((sum, value) => sum + Math.max(0, number(value)), 0);
    const centerX = width * .31, centerY = height * .48;
    const radius = Math.min(85, height * .34, width * .22);
    let angle = -Math.PI / 2;
    values.forEach((raw, i) => {
      const value = Math.max(0, number(raw));
      const next = total ? angle + value / total * Math.PI * 2 : angle;
      if (value > 0) { ctx.beginPath(); ctx.moveTo(centerX, centerY); ctx.arc(centerX, centerY, radius, angle, next); ctx.closePath(); ctx.fillStyle = palette[i % palette.length]; ctx.fill(); }
      angle = next;
    });
    ctx.beginPath(); ctx.arc(centerX, centerY, radius * .57, 0, Math.PI * 2); ctx.fillStyle = "#fff"; ctx.fill();
    ctx.textAlign = "center"; ctx.fillStyle = "#182433"; ctx.font = "700 17px system-ui"; ctx.fillText(total.toLocaleString(), centerX, centerY + 6);
    ctx.font = "10px system-ui"; ctx.fillStyle = "#738094"; ctx.fillText("units", centerX, centerY + 22);
    const legendX = width * .58; let y = Math.max(22, centerY - (labels.length * 19) / 2);
    labels.forEach((label, i) => {
      ctx.fillStyle = palette[i % palette.length]; ctx.fillRect(legendX, y - 9, 9, 9);
      ctx.fillStyle = "#667487"; ctx.font = "11px system-ui"; ctx.textAlign = "left";
      const shown = String(label).length > 22 ? String(label).slice(0, 20) + "…" : String(label);
      ctx.fillText(`${shown}: ${number(values[i]).toLocaleString()}`, legendX + 14, y);
      y += 19;
    });
  }

  function render() {
    const labels = data.month_labels || [];
    drawBars("movementChart", labels, [
      {name:"Stock in", values:data.stock_in || [], color:palette[0]},
      {name:"Stock out", values:data.stock_out || [], color:palette[1]},
    ]);
    drawDonut("expiryChart", data.expiry_labels || [], data.expiry_units || []);
    drawLine("dispensingChart", labels, data.dispensed || []);
    drawBars("purchaseChart", labels, [
      {name:"Received value (PHP)", values:data.purchase_value || [], color:palette[2]},
    ]);
  }
  render();
  let resizeTimer = null;
  window.addEventListener("resize", () => { window.clearTimeout(resizeTimer); resizeTimer = window.setTimeout(render, 120); });
})();
