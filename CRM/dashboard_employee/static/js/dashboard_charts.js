window.addEventListener("load", function () {

    /* ================================
       TASK DONUT CHART
    ================================= */

    const taskDataEl = document.getElementById("task-data");

    if (taskDataEl && document.getElementById("taskChart")) {

        const taskData = JSON.parse(taskDataEl.textContent);
        const canvas = document.getElementById("taskChart");
        const ctx = canvas.getContext("2d");

        // ✅ FIX: destroy previous instance
        if (window.taskChartInstance) {
            window.taskChartInstance.destroy();
        }

        window.taskChartInstance = new Chart(ctx, {
            type: "doughnut",
            data: {
                labels: ["Total", "Pending", "Completed"],
                datasets: [{
                    data: [
                        taskData.total,
                        taskData.pending,
                        taskData.completed
                    ],
                    backgroundColor: [
                        "#14417D",
                        "#f44336",
                        "#28a745"
                    ],
                    borderWidth: 0,
                    cutout: "70%"
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false }
                }
            }
        });

    }



    /* ================================
       ATTENDANCE BAR CHART
    ================================= */

    const attendanceChartEl = document.getElementById("attendanceChart");

    if (attendanceChartEl) {

        const labels = JSON.parse(
            document.getElementById("attendance-labels").textContent
        );

        const onTimeData = JSON.parse(
            document.getElementById("attendance-on-time").textContent
        );

        const lateData = JSON.parse(
            document.getElementById("attendance-late").textContent
        );

        const absentData = JSON.parse(
            document.getElementById("attendance-absent").textContent
        );

        const weekoffData = JSON.parse(
            document.getElementById("attendance-weekoff").textContent
        );

        const holidayData = JSON.parse(
            document.getElementById("attendance-holiday").textContent
        );

        const attendanceDetails = JSON.parse(
            document.getElementById("attendance-details").textContent
        );

        const noDataMessage = document.getElementById("attendanceNoDataMessage");
        const normalizeData = (arr) => arr.map(v => v === 0 ? null : v);
        const container = attendanceChartEl.closest(".chart-container");
        const ctx = attendanceChartEl.getContext("2d");

        if (!labels || labels.length === 0) {
            attendanceChartEl.style.display = "none";
            if (noDataMessage) {
                noDataMessage.style.display = "flex";
            }
            return;
        }

        if (noDataMessage) {
            noDataMessage.style.display = "none";
        }

        const syncAttendanceChartWidth = () => {
            if (!container) return;

            container.style.width = "";
            container.style.minWidth = "";

            if (labels.length > 30 && window.matchMedia("(min-width: 992px)").matches) {
                container.style.minWidth = (labels.length * 35) + "px";
            }
        };

        syncAttendanceChartWidth();
        window.addEventListener("resize", syncAttendanceChartWidth);

        // ✅ FIX: destroy previous instance
        if (window.attendanceChartInstance) {
            window.attendanceChartInstance.destroy();
        }

        const stackedBarStyle = {
            borderRadius: 10,
            borderSkipped: false,
            barThickness: "flex",
            maxBarThickness: 18,
            categoryPercentage: 0.6,
            barPercentage: 0.7,
            stack: "attendance"
        };

        window.attendanceChartInstance = new Chart(ctx, {

            type: "bar",

            data: {

                labels: labels,

                datasets: [

                    {
                        label: "On Time",
                        data: onTimeData,
                        backgroundColor: "rgba(79, 142, 247, 0.75)",
                        hoverBackgroundColor: "rgba(79, 142, 247, 1)",
                        ...stackedBarStyle
                    },

                    {
                        label: "Late",
                        data: lateData,
                        backgroundColor: "rgba(245, 166, 35, 0.72)",
                        hoverBackgroundColor: "rgba(245, 166, 35, 1)",
                        ...stackedBarStyle
                    },

                    {
                        label: "Absent",
                        data: absentData,
                        backgroundColor: "rgba(239, 83, 80, 0.7)",
                        hoverBackgroundColor: "rgba(239, 83, 80, 1)",
                        ...stackedBarStyle
                    },

                    {
                        label: "Week Off",
                        data: normalizeData(weekoffData),
                        backgroundColor: "rgba(144, 164, 174, 0.72)",
                        hoverBackgroundColor: "rgba(144, 164, 174, 1)",
                        ...stackedBarStyle
                    },

                    {
                        label: "Holiday",
                        data: normalizeData(holidayData),
                        backgroundColor: "rgba(38, 166, 154, 0.72)",
                        hoverBackgroundColor: "rgba(38, 166, 154, 1)",
                        ...stackedBarStyle
                    }

                ]

            },

            options: {

                responsive: true,
                maintainAspectRatio: false,
                spanGaps: true,
                animation: {
                    duration: 600,
                    easing: "easeOutCubic"
                },
                interaction: {
                    mode: "nearest",
                    axis: "x",
                    intersect: false
                },

                scales: {

                    x: {
                        stacked: true,
                        offset: true,
                        grid: {
                            display: false
                        },
                        border: {
                            display: false
                        }
                    },

                    y: {
                        stacked: true,
                        beginAtZero: true,
                        ticks: {
                            precision: 0
                        },
                        grid: {
                            color: "rgba(20, 65, 125, 0.08)"
                        },
                        border: {
                            display: false
                        }
                    }

                },

                plugins: {

                    legend: {
                        display: true,
                        position: "top",
                        labels: {
                            usePointStyle: true,
                            pointStyle: "circle",
                            padding: 20,
                            font: {
                                size: 12,
                                weight: "500"
                            }
                        },
                        onClick: function(e, legendItem, legend) {
                            const index = legendItem.datasetIndex;
                            const ci = legend.chart;
                            const meta = ci.getDatasetMeta(index);

                            meta.hidden = meta.hidden === null ? !ci.data.datasets[index].hidden : null;

                            ci.update();
                        }
                    },

                    tooltip: {
                        backgroundColor: "rgba(20, 25, 40, 0.92)",
                        padding: 12,
                        titleFont: {
                            size: 13,
                            weight: "600"
                        },
                        bodyFont: {
                            size: 12
                        },
                        cornerRadius: 8,
                        displayColors: false,
                        bodySpacing: 6,
                        callbacks: {
                            label: function(context) {
                                const value = context.parsed.y;
                                if (!value || value <= 0) {
                                    return null;
                                }
                                return `${context.dataset.label}: ${value}`;
                            },
                            afterBody: function(context) {
                                const date = context[0].label;
                                if (!attendanceDetails[date]) return "";
                                const details = attendanceDetails[date];
                                let lines = [];
                                if (details.present && details.present.length) {
                                    lines.push("On Time:");
                                    details.present.forEach(n => lines.push("• " + n));
                                }
                                if (details.late && details.late.length) {
                                    lines.push("Late:");
                                    details.late.forEach(n => lines.push("• " + n));
                                }
                                if (details.absent && details.absent.length) {
                                    lines.push("Absent:");
                                    details.absent.forEach(n => lines.push("• " + n));
                                }
                                return lines;
                            }
                        }
                    }

                }

            }

        });

    }



    /* ================================
       RANGE DROPDOWN (SERVER FILTER)
    ================================= */

    const sortRange = document.getElementById("sortRange");

    if (sortRange) {
        if (!new URL(window.location.href).searchParams.get("range")) {
            sortRange.value = "7";
        }

        sortRange.addEventListener("change", function () {

            const range = this.value;

            const url = new URL(window.location.href);
            url.searchParams.set("range", range);

            window.location.href = url.toString();

        });

    }



    /* ================================
       REUSABLE LEAVE MODAL
    ================================= */

    const formatLeaveDays = (value) => {
        if (value === undefined || value === null) return "-";

        const rawValue = String(value).trim();
        if (!rawValue) return "-";

        const totalDays = Number(rawValue);
        if (!Number.isFinite(totalDays)) return "-";

        return `${totalDays} ${totalDays === 1 ? "day" : "days"}`;
    };

    const leaveSummaryModalEl = document.getElementById("leaveSummaryModal");

    if (leaveSummaryModalEl) {
        const leaveModalEmployee = document.getElementById("leaveModalEmployee");
        const leaveModalContact = document.getElementById("leaveModalContact");
        const leaveModalType = document.getElementById("leaveModalType");
        const leaveModalStartDate = document.getElementById("leaveModalStartDate");
        const leaveModalEndDate = document.getElementById("leaveModalEndDate");
        const leaveModalTotalDays = document.getElementById("leaveModalTotalDays");
        const leaveModalReason = document.getElementById("leaveModalReason");
        const leaveModalAttachmentRow = document.getElementById("leaveModalAttachmentRow");
        const leaveModalAttachmentLink = document.getElementById("leaveModalAttachmentLink");
        const leaveRejectBtn = document.getElementById("leaveRejectBtn");
        const leaveApproveBtn = document.getElementById("leaveApproveBtn");

        leaveSummaryModalEl.addEventListener("show.bs.modal", function (event) {
            const trigger = event.relatedTarget;
            if (!trigger) return;

            const {
                leaveId,
                employeeName,
                contactNumber,
                leaveType,
                startDate,
                endDate,
                totalDays,
                reason,
                attachmentUrl
            } = trigger.dataset;

            leaveModalEmployee.textContent = employeeName || "-";
            leaveModalContact.textContent = contactNumber || "-";
            leaveModalType.textContent = leaveType || "-";
            leaveModalStartDate.textContent = startDate || "-";
            leaveModalEndDate.textContent = endDate || "-";
            leaveModalTotalDays.textContent = formatLeaveDays(totalDays);
            leaveModalReason.textContent = reason || "-";

            if (attachmentUrl) {
                leaveModalAttachmentLink.href = attachmentUrl;
                leaveModalAttachmentRow.classList.remove("d-none");
            } else {
                leaveModalAttachmentLink.removeAttribute("href");
                leaveModalAttachmentRow.classList.add("d-none");
            }

            leaveRejectBtn.dataset.leaveId = leaveId || "";
            leaveApproveBtn.dataset.leaveId = leaveId || "";
        });

        [leaveRejectBtn, leaveApproveBtn].forEach((button) => {
            if (!button) return;

            button.addEventListener("click", function () {
                const leaveId = this.dataset.leaveId;
                const action = this.dataset.action;

                if (leaveId && action) {
                    const clickedButton = this;

                    // 1. Disable both buttons to prevent double-click or conflicting actions
                    leaveRejectBtn.disabled = true;
                    leaveApproveBtn.disabled = true;

                    // 2. Add visual disabled style to both
                    leaveRejectBtn.classList.add('opacity-50');
                    leaveApproveBtn.classList.add('opacity-50');

                    // 3. Show spinner ONLY on clicked button
                    const originalContent = clickedButton.innerHTML;
                    clickedButton.innerHTML = `<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> Processing...`;

                    window.processLeave(leaveId, action, () => {
                        // 4. Reset on failure (re-enable and remove visual styles)
                        leaveRejectBtn.disabled = false;
                        leaveApproveBtn.disabled = false;
                        leaveRejectBtn.classList.remove('opacity-50');
                        leaveApproveBtn.classList.remove('opacity-50');
                        clickedButton.innerHTML = originalContent;
                    });
                }
            });
        });
    }



    /* ================================
       LEAVE APPROVE / REJECT
    ================================= */

    window.processLeave = function (leaveId, action, onFail) {

        fetch(`/api/leave-requests/${leaveId}/process_leave/`, {

            method: "POST",

            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCookie("csrftoken")
            },

            body: JSON.stringify({
                action: action
            })

        })

        .then(response => {

            if (!response.ok) {
                throw new Error("Network error");
            }


            return response.json();

        })

        .then(() => {
            location.reload();
        })

        .catch(error => {
            console.error("Error processing leave:", error);
            if (onFail) onFail();
            
            if (typeof Swal !== "undefined") {
                Swal.fire("Error", "Failed to process leave request.", "error");
            } else {
                alert("Failed to process leave request.");
            }
        });

    };

});
