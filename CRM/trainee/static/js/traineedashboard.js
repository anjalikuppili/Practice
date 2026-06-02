/* =========================================================
   TRAINEE DASHBOARD JS
   Version: 3.0 — Reliable, guarded, mobile-safe
   ─────────────────────────────────────────────
   Changes from v2:
     • Chart: guarded init, destroy-before-reinit, rAF delay
     • Chart: "No tasks" center-text overlay (empty state)
     • Chart: legend moved BOTTOM on narrow screens
     • Counters: reads data-value (unchanged, kept)
     • Circle: unchanged
========================================================= */

/* Singleton reference - prevents double-init on hot reloads */
let _donutChart = null;
let _shiftProgressTimer = null;

document.addEventListener("DOMContentLoaded", () => {
  animateCounters();
  animateCircle();

  /*
   * CHART FIX: use rAF so the canvas has been painted and has
   * real dimensions before Chart.js measures it.
   * This eliminates the "renders on refresh but not first load" bug.
   */
  requestAnimationFrame(() => {
    initTaskDonutChart();
  });

  initShiftProgress();

  if (_shiftProgressTimer) {
    window.clearInterval(_shiftProgressTimer);
  }

  _shiftProgressTimer = window.setInterval(initShiftProgress, 60000);
});


/* =========================
   COUNTER ANIMATION
   Reads data-value — immune to mid-animation innerText state.
========================= */
function animateCounters() {
  const counters = document.querySelectorAll(".counter");

  counters.forEach(el => {
    const rawVal = el.dataset.value !== undefined ? el.dataset.value : el.innerText;
    const target = parseInt(rawVal, 10);
    if (isNaN(target)) return;

    if (target === 0) {
      el.innerText = 0;
      return;
    }

    let current = 0;
    const step = target / (700 / 16); // ~60fps over 700ms

    (function update() {
      current += step;
      if (current < target) {
        el.innerText = Math.floor(current);
        requestAnimationFrame(update);
      } else {
        el.innerText = target; // snap to exact final value
      }
    })();
  });
}


/* =========================
   ATTENDANCE CIRCLE (unchanged)
========================= */
function animateCircle() {
  const circle = document.querySelector(".circle");
  if (!circle) return;

  const percent = circle.dataset.percent;
  circle.style.setProperty("--percent", 0);

  requestAnimationFrame(() => {
    setTimeout(() => {
      circle.style.setProperty("--percent", percent);
    }, 200);
  });
}


/* =========================
   TASK DOUGHNUT CHART
   Guards: canvas exists • Chart.js loaded • no double-init
   Empty state: visible placeholder ring + "No tasks" label
========================= */
function initTaskDonutChart() {
  const canvas = document.getElementById("taskDonutChart");

    if (!canvas) return;

    // 🔥 ensure parent has size before rendering
    const parent = canvas.parentElement;
    if (!parent || parent.offsetHeight === 0) {
    requestAnimationFrame(initTaskDonutChart);
    return;
    }
  if (!canvas) return;

  /* GUARD 1: Chart.js must be available */
  if (typeof Chart === "undefined") {
    console.warn("[Dashboard] Chart.js not loaded — donut chart skipped.");
    return;
  }

  /* GUARD 2: destroy any previous instance before re-creating
     (prevents "Canvas already in use" error on Django page transitions) */
  if (_donutChart instanceof Chart) {
    _donutChart.destroy();
    _donutChart = null;
  }

  /* Read values from data-value (never from animated innerText) */
  const notStarted = _readCounter(".perf-box.not-started .counter");
  const inProgress  = _readCounter(".perf-box.progress .counter");
  const completed   = _readCounter(".perf-box.done .counter");
  const total       = notStarted + inProgress + completed;

  /* Empty state — show visible muted ring + overlay label */
  const isEmpty = total === 0;
  const data    = isEmpty ? [1, 1, 1] : [notStarted, inProgress, completed];
  const colors  = isEmpty
    ? ["#e2e8f0", "#dde3f0", "#d6dcea"]   /* visible but clearly "empty" */
    : ["#94a3b8",  "#3b82f6", "#16a34a"]; /* slate / blue / green */

  /* Render "No tasks" text overlay when empty */
  _setNoTasksLabel(canvas, isEmpty);

  /* Responsive legend: right on wide, bottom on narrow */
  const legendPos = window.innerWidth < 768 ? "bottom" : "right";

  _donutChart = new Chart(canvas, {
    type: "doughnut",
    data: {
      labels: ["Not Started", "In Progress", "Completed"],
      datasets: [{
        data,
        backgroundColor: colors,
        borderWidth:  2,
        borderColor:  "#ffffff",
        hoverOffset:  isEmpty ? 0 : 6,
      }],
    },
    options: {
      responsive:          true,
      maintainAspectRatio: true,
      cutout:              "68%",
      animation: {
        animateRotate: true,
        duration:      isEmpty ? 0 : 800,
      },
      plugins: {
        legend: {
          display: !isEmpty,
          position: legendPos,
          labels: {
            font:          { size: 12, family: "inherit" },
            color:         "#475569",
            boxWidth:      12,
            padding:       14,
            usePointStyle: true,
          },
        },
        tooltip: {
          callbacks: {
            label(ctx) {
              if (isEmpty) return " No tasks assigned yet";
              const pct = Math.round((ctx.parsed / total) * 100);
              return ` ${ctx.label}: ${ctx.parsed} (${pct}%)`;
            },
          },
        },
      },
    },
  });
}


/* ── helpers ─────────────────────────────────────── */

/** Read an integer from data-value attribute of a counter element. */
function _readCounter(selector) {
  return parseInt(
    document.querySelector(selector)?.dataset.value ?? "0",
    10
  ) || 0;
}

/**
 * Insert / remove a "No tasks" overlay label inside .chart-wrapper.
 * Uses a CSS class defined in traineedashboard.css (.chart-no-tasks).
 */
function _setNoTasksLabel(canvas, show) {
  const wrapper = canvas.parentElement;
  if (!wrapper) return;

  /* Remove any existing label first */
  const existing = wrapper.querySelector(".chart-no-tasks");
  if (existing) existing.remove();

  if (show) {
    const label = document.createElement("span");
    label.className   = "chart-no-tasks";
    label.textContent = "No tasks";
    wrapper.appendChild(label);
  }
}

/* =========================
   SMART PANEL
   Replace the old insight + shift progress logic with these functions
========================= */
function generateInsight(progressState = null) {
  const panel = document.getElementById("smartPanel");
  const insight = document.getElementById("smartInsight");
  if (!panel || !insight) return;

  const state = progressState || _getShiftProgressState(panel);
  const inProgress = parseInt(panel.dataset.inProgress || "0", 10) || 0;
  const completed = parseInt(panel.dataset.completed || "0", 10) || 0;
  const pending = parseInt(panel.dataset.pending || "0", 10) || 0;

  let text = "Everything is steady. Keep the day moving.";

  if (!state.hasShift) {
    text = "No shift is assigned yet. Use the time to line up your next task.";
  } else if (state.theme === "is-overtime") {
    text = "You are in overtime now. Wrap the essentials and close out cleanly.";
  } else if (state.theme === "is-ending") {
    text = "Shift ending soon. Finish the open work and prepare your handoff.";
  } else if (completed > 0 && inProgress > 0) {
    text = "Good progress today. You are on track and momentum looks healthy.";
  } else if (inProgress > 0) {
    text = "You are on track. Keep the current focus and let the progress compound.";
  } else if (pending > 0 && state.statusLabel === "Not Started") {
    text = "Your shift is lined up. Start with the highest-impact pending task.";
  } else if (pending > 0) {
    text = "A few tasks are still waiting. Start the next one while you have room.";
  }

  insight.textContent = text;
}

function updateCountdown(progressState = null) {
  const panel = document.getElementById("smartPanel");
  if (!panel) return;

  const state = progressState || _getShiftProgressState(panel);
  const countdown = document.getElementById("shiftCountdown");
  const progressText = document.getElementById("shiftProgressText");
  const progressPercent = document.getElementById("shiftProgressPercent");
  const statusPill = document.getElementById("smartPanelStatusPill");

  if (countdown) countdown.textContent = state.countdownLabel;
  if (progressText) progressText.textContent = state.progressMessage;
  if (progressPercent) progressPercent.textContent = `${state.percent}% completed`;
  if (statusPill) statusPill.textContent = state.statusLabel;
}

function initShiftProgress() {
  const panel = document.getElementById("smartPanel");
  const bar = document.getElementById("shiftProgressBar");
  if (!panel || !bar) return;

  const state = _getShiftProgressState(panel);

  panel.classList.remove("is-normal", "is-ending", "is-overtime", "is-idle");
  panel.classList.add(state.theme);
  bar.style.width = `${state.percent}%`;

  updateCountdown(state);
  generateInsight(state);
}

function _getShiftProgressState(panel) {
  const start = panel.dataset.shiftStart || "--";
  const end = panel.dataset.shiftEnd || "--";
  const hasCheckIn = panel.dataset.hasCheckin === "true";

  const baseState = {
    hasShift: false,
    percent: 0,
    theme: "is-idle",
    statusLabel: hasCheckIn ? "Working" : "Not Started",
    countdownLabel: "No shift scheduled",
    progressMessage: "Add a shift to see live progress.",
  };

  if (start === "--" || end === "--") {
    return baseState;
  }

  const startTime = _parseShiftTime(start);
  const endTime = _parseShiftTime(end);
  if (!startTime || !endTime) {
    return {
      ...baseState,
      countdownLabel: "Invalid shift time",
      progressMessage: "Shift timing could not be parsed.",
    };
  }

  if (endTime <= startTime) {
    endTime.setDate(endTime.getDate() + 1);
  }

  const now = new Date();
  const totalMs = endTime.getTime() - startTime.getTime();
  const elapsedMs = now.getTime() - startTime.getTime();
  const remainingMs = endTime.getTime() - now.getTime();

  if (totalMs <= 0) {
    return {
      ...baseState,
      countdownLabel: "Invalid shift window",
      progressMessage: "Shift duration must be longer than zero.",
    };
  }

  if (elapsedMs < 0) {
    return {
      hasShift: true,
      percent: 0,
      theme: "is-idle",
      statusLabel: hasCheckIn ? "Working" : "Not Started",
      countdownLabel: `Starts in ${_formatDuration(Math.abs(elapsedMs))}`,
      progressMessage: hasCheckIn
        ? "Checked in early. Progress will begin at shift start."
        : "Shift not started yet.",
    };
  }

  if (remainingMs < 0) {
    return {
      hasShift: true,
      percent: 100,
      theme: hasCheckIn ? "is-overtime" : "is-idle",
      statusLabel: hasCheckIn ? "Overtime" : "Not Started",
      countdownLabel: hasCheckIn
        ? `${_formatDuration(Math.abs(remainingMs))} overtime`
        : "Shift closed",
      progressMessage: hasCheckIn
        ? "Shift window completed. You are currently in overtime."
        : "Shift window ended without a check-in.",
    };
  }

  const percent = Math.max(0, Math.min(100, Math.round((elapsedMs / totalMs) * 100)));
  const isNearEnd = remainingMs <= 60 * 60 * 1000;

  return {
    hasShift: true,
    percent,
    theme: hasCheckIn ? (isNearEnd ? "is-ending" : "is-normal") : "is-idle",
    statusLabel: hasCheckIn ? "Working" : "Not Started",
    countdownLabel: `${_formatDuration(remainingMs)} left`,
    progressMessage: hasCheckIn
      ? `Shift is live. ${percent}% of the schedule is complete.`
      : "Shift window is live, but check-in is still pending.",
  };
}

function _parseShiftTime(value) {
  const [hours, minutes] = value.split(":").map(Number);
  if (Number.isNaN(hours) || Number.isNaN(minutes)) return null;

  const date = new Date();
  date.setHours(hours, minutes, 0, 0);
  return date;
}

function _formatDuration(ms) {
  const totalMinutes = Math.max(0, Math.round(ms / 60000));
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;

  if (hours <= 0) return `${minutes}m`;
  if (minutes === 0) return `${hours}h`;
  return `${hours}h ${minutes}m`;
}