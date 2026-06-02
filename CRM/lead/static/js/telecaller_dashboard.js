document.addEventListener("DOMContentLoaded", () => {
  const wrapper = document.getElementById("dashboard-wrapper");
  const selector = document.getElementById("leadTypeSelect");
  const dateFilter = document.getElementById("dateFilterSelect");

  const charts = {
    source: null,
    course: null,
    pipeline: null,
    status: null,
  };

  let activeRequestId = 0;

  const numberFormatter = new Intl.NumberFormat("en-IN");
  const chartPalette = ["#2563eb", "#f97316", "#0d9488", "#7c3aed", "#dc2626", "#0891b2"];
  const statusPalette = ["#2563eb", "#f97316", "#16a34a", "#dc2626"];

  if (window.Chart) {
    Chart.defaults.font.family = "'Nunito', 'Segoe UI', system-ui, sans-serif";
    Chart.defaults.color = "#64748b";
    Chart.defaults.responsive = true;
    Chart.defaults.maintainAspectRatio = false;
  }

  const DASHBOARD_CONFIG = {
    client: [
      ["total_leads", "Total Client Leads", "bi bi-people-fill", "bg-navy"],

      ["total_projects", "Total Projects", "bi bi-briefcase-fill", "bg-blue"],
      ["interested_clients", "Interested Clients", "bi bi-person-check-fill", "bg-orange"],
      ["today_followups", "Followups", "bi bi-telephone-forward-fill", "bg-indigo"],
      ["not_interested", "Not Interested", "bi bi-person-dash-fill", "bg-teal"],
      ["active_clients", "Closed Leads", "bi bi-check2-circle", "bg-pink"],
      ["overall_leads", "Overall Leads", "bi bi-graph-up-arrow", "bg-yellow"],
    ],
    student: [
      ["total_leads", "Total Student Leads", "bi bi-mortarboard-fill", "bg-navy"],

      ["student_total_courses", "Total Courses", "bi bi-journal-bookmark-fill", "bg-blue"],
      ["interested_students", "Interested Students", "bi bi-person-check-fill", "bg-orange"],
      ["student_followups", "Followups", "bi bi-telephone-forward-fill", "bg-indigo"],
      ["joined_students", "Closed Leads", "bi bi-patch-check-fill", "bg-pink"],
      ["not_interested", "Not Interested", "bi bi-person-dash-fill", "bg-teal"],
      ["overall_leads", "Overall Leads", "bi bi-graph-up-arrow", "bg-yellow"],
    ],
    graduate: [
      ["total_leads", "Total Graduate Leads", "bi bi-briefcase-fill", "bg-navy"],

      ["graduate_total_courses", "Total Courses", "bi bi-journal-bookmark-fill", "bg-blue"],
      ["interested_graduates", "Interested Graduates", "bi bi-person-check-fill", "bg-orange"],
      ["grad_followups", "Followups", "bi bi-telephone-forward-fill", "bg-indigo"],
      ["joined_graduates", "Closed Leads", "bi bi-patch-check-fill", "bg-pink"],
      ["not_interested", "Not Interested", "bi bi-person-dash-fill", "bg-teal"],
      ["overall_leads", "Overall Leads", "bi bi-graph-up-arrow", "bg-yellow"],
    ],
  };

  function renderCardSections() {
    if (!wrapper) return;

    wrapper.innerHTML = "";
    const fragment = document.createDocumentFragment();

    Object.entries(DASHBOARD_CONFIG).forEach(([type, cards]) => {
      const grid = document.createElement("div");
      grid.id = `${type}-section`;
      grid.className = `dashboard-grid ${type !== "client" ? "d-none" : ""}`;

      cards.forEach(([key, label, icon, color]) => {
        grid.insertAdjacentHTML(
          "beforeend",
          `
            <article class="card-box ${color}">
              <span class="icon" aria-hidden="true"><i class="${icon}"></i></span>
              <div class="value" id="${type}_${key}">0</div>
              <div class="label">${label}</div>
            </article>
          `
        );
      });

      fragment.appendChild(grid);
    });

    wrapper.appendChild(fragment);
  }

  function animateCounter(element, value) {
    if (!element) return;

    const safeValue = Number(value) || 0;
    const startValue = Number(element.dataset.currentValue || 0);
    const duration = 500;
    const startTime = performance.now();

    if (element._counterFrame) {
      cancelAnimationFrame(element._counterFrame);
    }

    const tick = (now) => {
      const progress = Math.min((now - startTime) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = Math.round(startValue + (safeValue - startValue) * eased);

      element.textContent = numberFormatter.format(current);

      if (progress < 1) {
        element._counterFrame = requestAnimationFrame(tick);
      } else {
        element.dataset.currentValue = String(safeValue);
        element._counterFrame = null;
      }
    };

    element._counterFrame = requestAnimationFrame(tick);
  }

  function updateCards(type, data) {
    if (!data) return;

    Object.entries(data.base || {}).forEach(([key, value]) => {
      const element = document.getElementById(`${type}_${key}`);
      if (element) animateCounter(element, value);
    });

    Object.entries(data.extra || {}).forEach(([key, value]) => {
      const element = document.getElementById(`${type}_${key}`);
      if (element) animateCounter(element, value);
    });
  }

  function truncateLabel(label, maxLength = 16) {
    if (!label || label.length <= maxLength) {
      return label;
    }

    return `${label.slice(0, maxLength - 3)}...`;
  }

  function getLeadMetrics(data) {
    return {
      totalLeads: Number(data?.base?.total_leads || 0),
      interestedCount: Number(
        data?.extra?.interested_clients ??
        data?.extra?.interested_students ??
        data?.extra?.interested_graduates ??
        0
      ),
      followUpCount: Number(
        data?.base?.student_followups ??
        data?.extra?.today_followups ??
        data?.extra?.grad_followups ??
        0
      ),
      closedCount: Number(
        data?.extra?.active_clients ??
        data?.extra?.joined_students ??
        data?.extra?.joined_graduates ??
        0
      ),
      notInterestedCount: Number(data?.extra?.not_interested || 0),
    };
  }

  function normalizeDonutSeries(labels, values) {
    const numericValues = (values || []).map((value) => Number(value) || 0);
    const hasData = labels?.length && numericValues.some((value) => value > 0);

    if (!hasData) {
      return {
        labels: ["No data"],
        values: [1],
        colors: ["#cbd5e1"],
      };
    }

    return {
      labels,
      values: numericValues,
      colors: numericValues.map((_, index) => chartPalette[index % chartPalette.length]),
    };
  }

  function normalizePolarSeries(labels, values) {
    const numericValues = (values || []).map((value) => Number(value) || 0);
    const hasData = labels?.length && numericValues.some((value) => value > 0);

    if (!hasData) {
      return {
        labels: ["No data"],
        values: [1],
        colors: ["#cbd5e1"],
      };
    }

    return {
      labels,
      values: numericValues,
      colors: numericValues.map((_, index) => statusPalette[index % statusPalette.length]),
    };
  }

  function normalizeBarSeries(labels, values) {
    const normalizedLabels = labels?.length ? labels : ["No data"];
    const normalizedValues = labels?.length
      ? values.map((value) => Number(value) || 0)
      : [0];

    return {
      labels: normalizedLabels,
      values: normalizedValues,
    };
  }

  function getLegendOptions() {
    return {
      position: "bottom",
      labels: {
        usePointStyle: true,
        pointStyle: "circle",
        boxWidth: 10,
        boxHeight: 10,
        padding: 16,
        color: "#64748b",
        font: {
          size: 12,
          weight: 600,
        },
      },
    };
  }

  function getTooltipCallbacks() {
    return {
      title(items) {
        return items?.[0]?.label || "";
      },
      label(context) {
        const label = context.dataset?.label ? `${context.dataset.label}: ` : "";
        return `${label}${numberFormatter.format(context.raw)}`;
      },
    };
  }

  function buildChartOptions(overrides = {}) {
    return {
      responsive: true,
      maintainAspectRatio: false,
      resizeDelay: 120,
      animation: {
        duration: 450,
      },
      layout: {
        padding: {
          top: 6,
          right: 6,
          bottom: 0,
          left: 6,
        },
      },
      plugins: {
        legend: getLegendOptions(),
        tooltip: {
          callbacks: getTooltipCallbacks(),
        },
      },
      ...overrides,
    };
  }

  function destroyCharts() {
    Object.keys(charts).forEach((key) => {
      if (charts[key]) {
        charts[key].destroy();
        charts[key] = null;
      }
    });
  }

  function renderCharts(data) {
    if (!window.Chart) return;

    const sourceSeries = normalizeDonutSeries(
      data?.analytics?.source_labels || [],
      data?.analytics?.source_values || []
    );

    const demandSeries = normalizeBarSeries(
      data?.analytics?.demand_labels || [],
      data?.analytics?.demand_values || []
    );

    const leadMetrics = getLeadMetrics(data);

    const pipelineSeries = normalizeBarSeries(
      ["Total Leads", "Interested", "Follow-up", "Closed"],
      [
        leadMetrics.totalLeads,
        leadMetrics.interestedCount,
        leadMetrics.followUpCount,
        leadMetrics.closedCount,
      ]
    );

    const statusSeries = normalizePolarSeries(
      ["Interested", "Follow-up", "Closed", "Not Interested"],
      [
        leadMetrics.interestedCount,
        leadMetrics.followUpCount,
        leadMetrics.closedCount,
        leadMetrics.notInterestedCount,
      ]
    );

    destroyCharts();

    charts.source = new Chart(document.getElementById("sourceChart"), {
      type: "doughnut",
      data: {
        labels: sourceSeries.labels,
        datasets: [
          {
            label: "Lead Sources",
            data: sourceSeries.values,
            backgroundColor: sourceSeries.colors,
            borderWidth: 0,
            hoverOffset: 6,
          },
        ],
      },
      options: buildChartOptions({
        cutout: "62%",
      }),
    });

    charts.course = new Chart(document.getElementById("courseChart"), {
      type: "bar",
      data: {
        labels: demandSeries.labels,
        datasets: [
          {
            label: "Demand Count",
            data: demandSeries.values,
            backgroundColor: "rgba(37, 99, 235, 0.86)",
            borderRadius: 12,
            borderSkipped: false,
            maxBarThickness: 26,
          },
        ],
      },
      options: buildChartOptions({
        indexAxis: "y",
        scales: {
          x: {
            beginAtZero: true,
            grid: {
              color: "rgba(148, 163, 184, 0.18)",
              drawBorder: false,
            },
            ticks: {
              precision: 0,
            },
          },
          y: {
            grid: {
              display: false,
              drawBorder: false,
            },
            ticks: {
              callback(value) {
                return truncateLabel(this.getLabelForValue(value), 18);
              },
            },
          },
        },
      }),
    });

    charts.pipeline = new Chart(document.getElementById("pipelineChart"), {
      type: "bar",
      data: {
        labels: pipelineSeries.labels,
        datasets: [
          {
            label: "Pipeline Volume",
            data: pipelineSeries.values,
            backgroundColor: ["#1d4ed8", "#2563eb", "#f97316", "#16a34a"],
            borderRadius: 14,
            borderSkipped: false,
            maxBarThickness: 42,
          },
        ],
      },
      options: buildChartOptions({
        scales: {
          x: {
            grid: {
              display: false,
              drawBorder: false,
            },
          },
          y: {
            beginAtZero: true,
            grid: {
              color: "rgba(148, 163, 184, 0.18)",
              drawBorder: false,
            },
            ticks: {
              precision: 0,
            },
          },
        },
      }),
    });

    charts.status = new Chart(document.getElementById("statusChart"), {
      type: "polarArea",
      data: {
        labels: statusSeries.labels,
        datasets: [
          {
            label: "Lead Status",
            data: statusSeries.values,
            backgroundColor: statusSeries.colors,
            borderWidth: 0,
          },
        ],
      },
      options: buildChartOptions({
        scales: {
          r: {
            grid: {
              color: "rgba(148, 163, 184, 0.2)",
            },
            ticks: {
              display: false,
            },
          },
        },
      }),
    });
  }

  function toggleSection(type) {
    ["client", "student", "graduate"].forEach((item) => {
      const section = document.getElementById(`${item}-section`);
      if (section) {
        section.classList.toggle("d-none", item !== type);
      }
    });
  }

  async function loadDashboard(type) {
    const requestId = ++activeRequestId;
    const filter = dateFilter?.value || "";
    const url = filter
      ? `/dashboard-data-api/?date_filter=${encodeURIComponent(filter)}`
      : "/dashboard-data-api/";

    try {
      const response = await fetch(url);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const dashboardData = await response.json();

      if (requestId !== activeRequestId || !dashboardData?.[type]) {
        return;
      }

      updateCards(type, dashboardData[type]);
      renderCharts(dashboardData[type]);
    } catch (error) {
      console.error("Unable to load telecaller dashboard data:", error);
    }
  }

  renderCardSections();
  selector.value = "client";
  toggleSection("client");
  loadDashboard("client");

  selector.addEventListener("change", () => {
    const type = selector.value;
    toggleSection(type);
    loadDashboard(type);
  });

  dateFilter.addEventListener("change", () => {
    loadDashboard(selector.value);
  });
});
