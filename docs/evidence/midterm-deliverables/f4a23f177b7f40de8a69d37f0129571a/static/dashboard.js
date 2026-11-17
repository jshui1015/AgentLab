(function () {
  "use strict";

  var dataEl = document.getElementById("dashboard-data");
  if (!dataEl) { return; }

  var data;
  try {
    data = JSON.parse(dataEl.textContent);
  } catch (e) {
    return;
  }
  if (!data || !data.has_data) { return; }

  var SVG_NS = "http://www.w3.org/2000/svg";

  function el(name, attrs, text) {
    var node = document.createElementNS(SVG_NS, name);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (text !== undefined) { node.textContent = text; }
    return node;
  }

  function renderBarChart(container, items, valueKey, labelKey, unit) {
    if (!container) { return; }
    container.innerHTML = "";
    var max = 0;
    items.forEach(function (it) { if (it[valueKey] > max) { max = it[valueKey]; } });
    if (!items.length || max <= 0) {
      var empty = document.createElement("div");
      empty.className = "chart-empty";
      empty.textContent = "No data for this chart in the selected range.";
      container.appendChild(empty);
      return;
    }

    var width = 640;
    var barHeight = 26;
    var gap = 10;
    var labelWidth = 170;
    var valueWidth = 70;
    var chartWidth = width - labelWidth - valueWidth;
    var height = items.length * (barHeight + gap) + gap;

    var svg = el("svg", {
      viewBox: "0 0 " + width + " " + height,
      role: "img",
      "aria-label": "Bar chart"
    });

    items.forEach(function (it, i) {
      var y = gap + i * (barHeight + gap);
      var value = it[valueKey];
      var barW = Math.max(1, Math.round((value / max) * chartWidth));

      svg.appendChild(el("text", {
        x: labelWidth - 8, y: y + barHeight / 2 + 4,
        "text-anchor": "end", "class": "bar-label"
      }, it[labelKey]));

      svg.appendChild(el("rect", {
        x: labelWidth, y: y, width: barW, height: barHeight,
        rx: 4, "class": "bar"
      }));

      svg.appendChild(el("text", {
        x: labelWidth + barW + 6, y: y + barHeight / 2 + 4,
        "class": "axis-label"
      }, String(value) + (unit ? " " + unit : "")));
    });

    container.appendChild(svg);
  }

  renderBarChart(
    document.getElementById("chartBookings"),
    data.rooms, "booking_count", "room_name", "bookings"
  );
  renderBarChart(
    document.getElementById("chartHours"),
    data.rooms, "reserved_hours", "room_name", "h"
  );
  renderBarChart(
    document.getElementById("chartDays"),
    data.days_of_week, "count", "day", "bookings"
  );
  renderBarChart(
    document.getElementById("chartBuckets"),
    data.time_buckets, "count", "bucket", "bookings"
  );
})();
