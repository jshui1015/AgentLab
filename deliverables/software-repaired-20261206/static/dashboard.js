/* Manager dashboard - client-side chart rendering (no external libraries).
 *
 * Reads the server-computed metrics from the embedded JSON block
 * (#dashboard-data) and draws simple, dependency-free bar charts into the
 * chart containers. All numbers come from the server; this file only
 * visualises them.
 */
(function () {
  "use strict";

  function readData() {
    var el = document.getElementById("dashboard-data");
    if (!el) return null;
    try {
      return JSON.parse(el.textContent || el.innerText || "{}");
    } catch (e) {
      return null;
    }
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function barChart(containerId, items, valueKey, labelKey, unit) {
    var container = document.getElementById(containerId);
    if (!container) return;
    clear(container);

    var max = 0;
    items.forEach(function (it) {
      var v = Number(it[valueKey]) || 0;
      if (v > max) max = v;
    });

    if (!items.length || max === 0) {
      var empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = "No data for this range.";
      container.appendChild(empty);
      return;
    }

    items.forEach(function (it) {
      var value = Number(it[valueKey]) || 0;
      var row = document.createElement("div");
      row.className = "bar-row";

      var label = document.createElement("span");
      label.className = "bar-label";
      label.textContent = it[labelKey];

      var track = document.createElement("span");
      track.className = "bar-track";

      var fill = document.createElement("span");
      fill.className = "bar-fill";
      fill.style.width = (max > 0 ? (value / max) * 100 : 0) + "%";

      var val = document.createElement("span");
      val.className = "bar-value";
      val.textContent = value + (unit ? " " + unit : "");

      track.appendChild(fill);
      row.appendChild(label);
      row.appendChild(track);
      row.appendChild(val);
      container.appendChild(row);
    });
  }

  function render() {
    var data = readData();
    if (!data) return;

    var rooms = data.rooms || [];
    barChart("chart-bookings", rooms, "booking_count", "room_name", "");
    barChart("chart-hours", rooms, "reserved_hours", "room_name", "h");
    barChart("chart-days", data.busiest_days || [], "count", "day", "");
    barChart("chart-slots", data.busiest_slots || [], "count", "slot", "");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", render);
  } else {
    render();
  }
})();
