/* =====================================================
   EMPLOYEE DASHBOARD — dashboard_employee.js v4
===================================================== */

document.addEventListener("DOMContentLoaded", function () {

  /* ─────────────────────────────────────────────
     UTILITIES
  ───────────────────────────────────────────── */
  function getJSON(id, fallback = null) {
    const el = document.getElementById(id);
    if (!el) return fallback;
    try { return JSON.parse(el.textContent); }
    catch (e) { console.error("JSON parse error:", id, e); return fallback; }
  }

  function pad(n) { return String(n).padStart(2, "0"); }

  function parseHHMM(str) {
    if (!str || typeof str !== "string") return null;
    const parts = str.trim().split(":");
    if (parts.length < 2) return null;
    const h = parseInt(parts[0], 10);
    const m = parseInt(parts[1], 10);
    if (isNaN(h) || isNaN(m)) return null;
    return h * 60 + m;
  }

  function fmtMins(mins) {
    if (mins == null || mins < 0) return "--";
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    if (h === 0) return `${m}m`;
    if (m === 0) return `${h}h`;
    return `${h}h ${m}m`;
  }

  /* ─────────────────────────────────────────────
     DATA
  ───────────────────────────────────────────── */
  const attendanceData = getJSON("attendanceData", []);
  const projectStats   = getJSON("projectStats",   []);
  const meta           = getJSON("dashMeta", {});

  const totalTasks       = meta.totalTasks || 0;
  const completedTasks   = meta.completedTasks || 0;
  const pendingTasks     = meta.pendingTasks || 0;
  const shiftInStr       = meta.shiftIn || "";
  const shiftOutStr      = meta.shiftOut || "";
  const entryTimeStr     = meta.entryTime || "";
  const selectedFromDate = meta.fromDate || "";
  const selectedToDate   = meta.toDate || "";

  const themeTextSecondary = (() => {
    const styles = getComputedStyle(document.documentElement);
    return styles.getPropertyValue("--text-secondary").trim()
      || styles.getPropertyValue("--ed-text-secondary").trim()
      || "#94a3b8";
  })();

  const themeTextPrimary = (() => {
    const styles = getComputedStyle(document.documentElement);
    return styles.getPropertyValue("--text-primary").trim()
      || styles.getPropertyValue("--ed-text-primary").trim()
      || "#0f172a";
  })();

  const attendanceStatusMeta = {
    P: { label: "Present", color: "#3b82f6" },
    A: { label: "Absent", color: "#ef4444" },
    WO: { label: "Week Off", color: "#64748b" },
    HL: { label: "Holiday", color: "#a78bfa" },
    "P/2": { label: "Half Day", color: "#ec4899" },
    PH: { label: "Worked on Holiday", color: "#f97316" },
    DEFAULT: { label: "No Data", color: "rgba(148,163,184,0.18)" },
  };

  function getAttendanceStatusMeta(status) {
    return attendanceStatusMeta[status] || attendanceStatusMeta.DEFAULT;
  }

  function renderCustomLegend(chart, statuses) {
    const container = document.getElementById("attendanceLegend");
    if (!container || !chart) return;

    container.innerHTML = "";

    let activeStatus = null;

    statuses.forEach(status => {
      const meta = getAttendanceStatusMeta(status);
      const item = document.createElement("div");

      item.className = "ed-legend-item";
      item.dataset.status = status;
      item.innerHTML = `
        <span class="dot" style="background:${meta.color}"></span>
        <span>${meta.label}</span>
      `;

      item.onclick = () => {
        if (activeStatus === status) {
          activeStatus = null;
        } else {
          activeStatus = status;
        }

        chart.data.datasets[0].backgroundColor = attendanceData.map(d => {
          if (!activeStatus) return getAttendanceStatusMeta(d.status).color;
          return d.status === activeStatus
            ? getAttendanceStatusMeta(d.status).color
            : "rgba(148,163,184,0.15)";
        });

        container.querySelectorAll(".ed-legend-item").forEach(el => {
          el.classList.toggle("inactive", activeStatus && el.dataset.status !== activeStatus);
        });

        chart.update();
      };

      container.appendChild(item);
    });
  }

  function getAttendanceTickLabel(labels, index) {
    return labels[index] || "";
  }

  function buildDateRangeUrl(fromDate, toDate) {
    const url = new URL(window.location.href);
    url.searchParams.set("from_date", fromDate);
    url.searchParams.set("to_date", toDate);
    url.searchParams.delete("month");
    url.searchParams.delete("year");
    return url.toString();
  }

  /* ─────────────────────────────────────────────
     1. LIVE CLOCK
  ───────────────────────────────────────────── */
  const timeEl = document.getElementById("currentTime");
  const dateEl = document.getElementById("currentDate");

  function tickClock() {
    const now = new Date();
    if (timeEl) timeEl.textContent = `${pad(now.getHours())}:${pad(now.getMinutes())}`;
    if (dateEl) dateEl.textContent = now.toLocaleDateString("en-GB", {
      weekday: "short", day: "2-digit", month: "short", year: "numeric"
    });
  }
  tickClock();
  setInterval(tickClock, 30000);

  /* ─────────────────────────────────────────────
     2. GREETING + QUOTE
  ───────────────────────────────────────────── */
  const greetingEl = document.getElementById("greetingText");
  const quoteEl    = document.getElementById("quoteText");

  if (greetingEl && quoteEl) {
    const hour = new Date().getHours();
    let greeting, quotes;

    if (hour < 12) {
      greeting = "Good Morning";
      quotes = [
        "Start your day with positive energy.",
        "Every morning is a fresh opportunity.",
        "Make today count — one task at a time.",
      ];
    } else if (hour < 17) {
      greeting = "Good Afternoon";
      quotes = [
        "Keep the momentum going.",
        "Progress is progress, no matter how small.",
        "Stay focused and finish strong.",
      ];
    } else if (hour < 21) {
      greeting = "Good Evening";
      quotes = [
        "Reflect on today's wins.",
        "Consistency beats perfection.",
        "Every effort you made today matters.",
      ];
    } else {
      greeting = "Good Night";
      quotes = [
        "Rest well — tomorrow is another chance.",
        "Recharge your mind for a better tomorrow.",
        "A calm mind creates a productive day.",
      ];
    }

    const name = greetingEl.dataset.name || "there";
    greetingEl.textContent = `${greeting}, ${name}!`;
    quoteEl.textContent = quotes[Math.floor(Math.random() * quotes.length)];
  }

  /* ─────────────────────────────────────────────
     3. EXPERIENCE
  ───────────────────────────────────────────── */
  const expEl = document.getElementById("experience");
  if (expEl && expEl.dataset.join) {
    const join  = new Date(expEl.dataset.join);
    const today = new Date();
    let years  = today.getFullYear() - join.getFullYear();
    let months = today.getMonth()    - join.getMonth();
    if (months < 0) { years--; months += 12; }
    expEl.textContent = `${years}y ${months}m`;
  }

  /* ─────────────────────────────────────────────
     4. WORK STATUS + SHIFT PROGRESS
  ───────────────────────────────────────────── */
  const statusBadge   = document.getElementById("workStatusBadge");
  const statusText    = document.getElementById("workStatusText");
  const shiftProgress = document.getElementById("shiftProgress");
  const shiftElapsed  = document.getElementById("shiftElapsed");
  const shiftRemain   = document.getElementById("shiftRemain");
  const insightText   = document.getElementById("insightText");

  /* Work status also feeds insight — compute both together */
  let workStatusResolved = "unknown"; // "on-time" | "late" | "absent" | "unknown"

  (function computeWorkStatus() {
    const shiftInMins  = parseHHMM(shiftInStr);
    const shiftOutMins = parseHHMM(shiftOutStr);
    const entryMins    = parseHHMM(entryTimeStr);

    const now     = new Date();
    const nowMins = now.getHours() * 60 + now.getMinutes();

    let statusClass = "";
    let statusLabel = "Not Checked In";

    if (entryMins !== null && shiftInMins !== null) {
      const lateDiff = entryMins - shiftInMins;
      if (lateDiff <= 0) {
        statusClass = "ed-status-badge--on-time";
        statusLabel = "On Time";
        workStatusResolved = "on-time";
      } else {
        statusClass = "ed-status-badge--late";
        statusLabel = `Late by ${fmtMins(lateDiff)}`;
        workStatusResolved = "late";
      }
    } else if (entryMins !== null) {
      statusClass = "ed-status-badge--on-time";
      statusLabel = "Checked In";
      workStatusResolved = "checked-in";
    } else if (shiftInMins !== null && nowMins > shiftInMins + 30) {
      statusClass = "ed-status-badge--absent";
      statusLabel = "Not Checked In";
      workStatusResolved = "absent";
    }

    if (statusBadge && statusText) {
      if (statusClass) statusBadge.classList.add(statusClass);
      statusText.textContent = statusLabel;
    }

    /* Shift progress bar */
    if (shiftInMins !== null && shiftOutMins !== null && shiftProgress) {
      const totalShift = shiftOutMins - shiftInMins;
      const elapsed    = Math.max(0, Math.min(nowMins - shiftInMins, totalShift));
      const pct        = totalShift > 0 ? Math.round((elapsed / totalShift) * 100) : 0;

      shiftProgress.style.width = `${pct}%`;
      if (shiftElapsed) shiftElapsed.textContent = `${fmtMins(elapsed)} elapsed`;
      if (shiftRemain)  shiftRemain.textContent  = `${fmtMins(Math.max(0, totalShift - elapsed))} left`;
    }
  })();

  /* ─────────────────────────────────────────────
     5. FOCUS ALERTS
     Logic: pending tasks → danger
            late check-in → warning
            all done      → info (positive)
  ───────────────────────────────────────────── */
  const alertStrip = document.getElementById("alertStrip");

  function addAlert(type, icon, message) {
    if (!alertStrip) return;
    const div = document.createElement("div");
    div.className = `ed-alert ed-alert--${type}`;
    div.innerHTML = `<i class="bi ${icon}"></i><span>${message}</span>`;
    alertStrip.appendChild(div);
  }

  (function buildAlerts() {
    /* 1 — Pending tasks alert (most urgent) */
    if (pendingTasks > 0) {
      addAlert(
        "danger",
        "bi-exclamation-triangle-fill",
        `You have <strong>${pendingTasks}</strong> incomplete task${pendingTasks > 1 ? "s" : ""} — stay on top of your workload.`
      );
    }

    /* 2 — Late check-in alert */
    const shiftInMins = parseHHMM(shiftInStr);
    const entryMins   = parseHHMM(entryTimeStr);
    if (shiftInMins !== null && entryMins !== null && entryMins > shiftInMins + 5) {
      const lateDiff = entryMins - shiftInMins;
      addAlert(
        "warning",
        "bi-clock-history",
        `Late check-in — <strong>${fmtMins(lateDiff)}</strong> after your shift started.`
      );
    }

    /* 3 — Positive alert: all tasks completed */
    if (totalTasks > 0 && pendingTasks === 0) {
      addAlert(
        "info",
        "bi-check-circle-fill",
        `All <strong>${totalTasks}</strong> tasks completed. Excellent work today!`
      );
    }
  })();

  /* ─────────────────────────────────────────────
     6. CONTEXT-AWARE INSIGHT (panel)
  ───────────────────────────────────────────── */
  (function buildInsight() {
    if (!insightText) return;

    const completionRate = totalTasks > 0
      ? Math.round((completedTasks / totalTasks) * 100)
      : 0;

    let msg = "";

    if (workStatusResolved === "absent") {
      msg = "No check-in recorded. Contact HR if this is incorrect.";
    } else if (workStatusResolved === "late" && pendingTasks > 0) {
      msg = `Late arrival + ${pendingTasks} open task${pendingTasks > 1 ? "s" : ""}. Prioritise the most urgent one first.`;
    } else if (workStatusResolved === "on-time" && completionRate === 100) {
      msg = "Perfect attendance and all tasks done. Outstanding day!";
    } else if (completionRate >= 75) {
      msg = `${completionRate}% complete — you're nearly there. Push to close remaining tasks.`;
    } else if (completionRate >= 40) {
      msg = `${completionRate}% done. Keep the pace — focus on pending items.`;
    } else if (totalTasks === 0) {
      msg = "No tasks assigned yet. Check with your manager for today's priorities.";
    } else {
      msg = `${completionRate}% completion rate. Break tasks into smaller steps to build momentum.`;
    }

    insightText.textContent = msg;
  })();

  /* ─────────────────────────────────────────────
     7. PERFORMANCE RINGS
  ───────────────────────────────────────────── */
  const CIRCUMFERENCE = 2 * Math.PI * 26; // r=26

  function animateRing(ringEl, labelEl, pct) {
    if (!ringEl) return;
    ringEl.style.strokeDashoffset = CIRCUMFERENCE - (pct / 100) * CIRCUMFERENCE;
    if (labelEl) labelEl.textContent = `${Math.round(pct)}%`;
  }

  const completionPct = totalTasks > 0 ? (completedTasks / totalTasks) * 100 : 0;
  const pendingPct    = totalTasks > 0 ? (pendingTasks    / totalTasks) * 100 : 0;

  setTimeout(() => {
    animateRing(document.getElementById("completionRing"), document.getElementById("completionPct"), completionPct);
    animateRing(document.getElementById("pendingRing"),    document.getElementById("pendingPct"),    pendingPct);
  }, 300);

  /* ─────────────────────────────────────────────
     8. TASK MINI BARS (PANEL)
  ───────────────────────────────────────────── */
  setTimeout(() => {
    const barDone = document.getElementById("taskBarDone");
    const barOpen = document.getElementById("taskBarOpen");
    if (totalTasks > 0) {
      if (barDone) barDone.style.width = `${(completedTasks / totalTasks) * 100}%`;
      if (barOpen) barOpen.style.width = `${(pendingTasks   / totalTasks) * 100}%`;
    }
  }, 300);

  /* ─────────────────────────────────────────────
     9. MONTH / YEAR SELECTS
  ───────────────────────────────────────────── */
  const fromDateInput = document.getElementById("fromDateInput");
  const toDateInput = document.getElementById("toDateInput");

  function applyDateRangeFilter() {
    if (!fromDateInput || !toDateInput || !fromDateInput.value || !toDateInput.value) return;

    const fromDate = fromDateInput.value;
    const toDate = toDateInput.value;
    const [startDate, endDate] = fromDate <= toDate
      ? [fromDate, toDate]
      : [toDate, fromDate];

    window.location.href = buildDateRangeUrl(startDate, endDate);
  }

  if (fromDateInput && toDateInput) {
    fromDateInput.value = selectedFromDate || fromDateInput.value;
    toDateInput.value = selectedToDate || toDateInput.value;
    fromDateInput.addEventListener("change", applyDateRangeFilter);
    toDateInput.addEventListener("change", applyDateRangeFilter);
  }

  /* ─────────────────────────────────────────────
     10. ATTENDANCE CHART — flat colors, minimal grid
  ───────────────────────────────────────────── */
  const attendanceCanvas = document.getElementById("attendanceChart");

  if (attendanceCanvas && window.Chart) {
    const labels = attendanceData.map(d => d.date || "");
    const totalDays = attendanceData.length;
    const barThickness =
      totalDays <= 5 ? 12 :
      totalDays <= 10 ? 16 :
      undefined;
    const workedStatuses = new Set(["P", "P/2", "PH"]);
    const workedDays = attendanceData.filter(d => workedStatuses.has(d.status)).length;
    const absentDays = attendanceData.filter(d => d.status === "A").length;
    const holidayWorkDays = attendanceData.filter(d => d.status === "PH").length;
    const insightEl = document.getElementById("attendanceInsight");
    const legendStatuses = ["P", "A", "WO", "HL", "P/2", "PH"];

    if (insightEl) {
      if (!attendanceData.some(d => d.status)) {
        insightEl.textContent = "No attendance data yet for this range.";
      } else {
        let insight = `${workedDays} day${workedDays !== 1 ? "s" : ""} worked in this range`;
        insight += absentDays > 0
          ? ` | ${absentDays} absence${absentDays !== 1 ? "s" : ""}`
          : " | no absences";

        if (holidayWorkDays > 0) {
          insight += ` | ${holidayWorkDays} holiday shift${holidayWorkDays !== 1 ? "s" : ""}`;
        }

        insightEl.textContent = `${insight}.`;
      }
    }

    setTimeout(() => {
      if (window.attendanceChartInstance) {
        window.attendanceChartInstance.destroy();
      }

      window.attendanceChartInstance = new Chart(attendanceCanvas, {
        type: "bar",
        data: {
          labels,
          datasets: [
            {
              label: "Attendance Status",
              data: attendanceData.map(d => d.status ? 1 : 0),
              backgroundColor: attendanceData.map(d => getAttendanceStatusMeta(d.status).color),
              borderRadius: 4,
              borderSkipped: false,
              barThickness: barThickness,
              maxBarThickness: 18,
              categoryPercentage: totalDays <= 5 ? 0.5 : 0.7,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: { duration: 800, easing: "easeOutQuart" },
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: {
              display: false,
            },
            tooltip: {
              backgroundColor: "#0f172a",
              titleColor: "#fff",
              bodyColor: "#94a3b8",
              cornerRadius: 8,
              padding: 12,
              displayColors: false,
              callbacks: {
                title: (items) => items[0]?.label || "",
                label: (ctx) => {
                  const d = attendanceData[ctx.dataIndex] || {};

                  switch (d.status) {
                    case "P":
                      return d.work_time ? ["Present", `Worked: ${d.work_time}`] : ["Present"];
                    case "A":
                      return ["Absent"];
                    case "WO":
                      return ["Week Off"];
                    case "HL":
                      return ["Holiday"];
                    case "P/2":
                      return d.work_time ? ["Half Day", `Worked: ${d.work_time}`] : ["Half Day"];
                    case "PH":
                      return d.work_time ? ["Worked on Holiday", `Worked: ${d.work_time}`] : ["Worked on Holiday"];
                    default:
                      return ["No Data"];
                  }
                },
              },
            },
          },
          scales: {
            x: {
              grid: { display: false },
              border: { display: false },
              ticks: {
                color: themeTextPrimary,
                font: { size: 11 },
                maxRotation: 0,
                minRotation: 0,
                callback(value, index) {
                  return getAttendanceTickLabel(labels, index);
                },
              },
            },
            y: {
              beginAtZero: true,
              max: 1,
              display: false,
              border: { display: false },
              ticks: {
                display: false,
                color: themeTextSecondary,
                font: { size: 11 },
              },
              grid: { display: false },
            },
          },
        },
      });

      renderCustomLegend(window.attendanceChartInstance, legendStatuses);
    }, 100);
  }

});

