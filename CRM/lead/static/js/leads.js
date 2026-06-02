(function () {
  "use strict";
 
  /* ===============================
     API ENDPOINTS (adjust if needed)
     =============================== */
  const API = {
    updateStatus: (id) => `/update-lead-status/${id}/`,
    updateProject: (id) => `/update-lead-project/${id}/`,
    updateLead: () => `/update-lead-field/`,
    getLead: (id) => `/api/get-lead/${id}/`,
  };
 
  /* ===============================
     CSRF helper
     =============================== */
  function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== "") {
      const cookies = document.cookie.split(";");
      for (let cookie of cookies) {
        cookie = cookie.trim();
        if (cookie.startsWith(name + "=")) {
          cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
          break;
        }
      }
    }
    return cookieValue;
  }
 
  const csrftoken = window.csrftoken || getCookie("csrftoken") || "";
  window.csrftoken = csrftoken;
 
  const sel = (id) => document.getElementById(id);

  /* ===============================
     Toast helper (Bootstrap 5)
     =============================== */
  function showToast(message, type = "success") {
    const containerId = "toastContainer";
    let container = sel(containerId);
    if (!container) {
      container = document.createElement("div");
      container.id = containerId;
      container.className = "toast-container position-fixed top-0 end-0 p-3";
      document.body.appendChild(container);
    }
 
    const toast = document.createElement("div");
    const bsClass =
      type === "success" ? "success" : type === "error" ? "danger" : "secondary";
 
    toast.className = `toast align-items-center text-bg-${bsClass} border-0`;
    toast.role = "alert";
    toast.innerHTML = `
      <div class="d-flex">
        <div class="toast-body">${message}</div>
        <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
      </div>
    `;
    container.appendChild(toast);
 
    const bsToast = new bootstrap.Toast(toast, { delay: 5000 });
    bsToast.show();
    toast.addEventListener("hidden.bs.toast", () => toast.remove());
  }
 
  const requestLocks = new WeakSet();

  function setButtonLoading(button, text) {
    if (!button) return;
    if (button.dataset.originalHtml === undefined) {
      button.dataset.originalHtml = button.innerHTML;
    }
    button.disabled = true;
    button.classList.add("disabled");
    button.setAttribute("aria-busy", "true");
    button.innerHTML = `<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>${escapeHtml(
      text || "Loading..."
    )}`;
  }

  function resetButtonLoading(button) {
    if (!button) return;
    if (button.dataset.originalHtml !== undefined) {
      button.innerHTML = button.dataset.originalHtml;
      delete button.dataset.originalHtml;
    }
    button.disabled = false;
    button.classList.remove("disabled");
    button.removeAttribute("aria-busy");
  }

  function lockRequest(element) {
    if (!element || requestLocks.has(element)) return false;
    requestLocks.add(element);
    return true;
  }

  function unlockRequest(element) {
    if (!element) return;
    requestLocks.delete(element);
  }

  /* ===============================
     Status dropdown coloring
     =============================== */
  function colorStatusSelect(el) {
    if (!el || !el.options) return;
    try {
      const opt = el.options[el.selectedIndex];
      const cls = opt ? opt.className || "" : "";
      let bg = "#ffffff";
      let color = "#000000";
 
      if (cls.includes("option-interested")) {
        bg = "#e3f2fd";
        color = "#0d47a1";
      } else if (
        cls.includes("option-follow-up") ||
        cls.includes("option-follow_up")
      ) {
        bg = "#fff3cd";
        color = "#856404";
      } else if (
        cls.includes("option-not-interested") ||
        cls.includes("option-not_interested")
      ) {
        bg = "#f8d7da";
        color = "#721c24";
      } else if (cls.includes("option-closed")) {
        bg = "#d4edda";
        color = "#155724";
      }
 
      el.style.setProperty("background-color", bg, "important");
      el.style.setProperty("color", color, "important");
    } catch (e) {
      // ignore styling errors
    }
  }
 
  function colorAllStatusSelects(root = document) {
    root.querySelectorAll(".status-select").forEach(colorStatusSelect);
  }
 
  /* ===============================
     Show/hide tables by lead_type
     =============================== */
  function showTable(type) {
    const client = sel("clientTable");
    const student = sel("studentTable");
    const graduate = sel("graduateTable");
    const summary = sel("allSummary");
 
    [client, student, graduate, summary].forEach((el) => {
      if (el) el.classList.add("d-none");
    });
 
    if (type === "client" && client) {
      client.classList.remove("d-none");
      return;
    }
    if (type === "student" && student) {
      student.classList.remove("d-none");
      return;
    }
    if (type === "graduate" && graduate) {
      graduate.classList.remove("d-none");
      return;
    }
 
    // "all" or fallback
    if (summary) summary.classList.remove("d-none");
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => {
      const entities = {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      };
      return entities[char] || char;
    });
  }

  function renderDetailValue(value, { multiline = false } = {}) {
    const text = String(value ?? "").trim();
    if (!text) return '<span class="text-muted">-</span>';

    const safe = escapeHtml(text);
    return multiline ? safe.replace(/\n/g, "<br>") : safe;
  }

  function renderDetailRow(label, value, options = {}) {
    return `<p><strong>${escapeHtml(label)}:</strong> ${renderDetailValue(
      value,
      options
    )}</p>`;
  }

  function buildLeadDetailModalContent(dataset) {
    const leadType = (dataset.leadType || "").toLowerCase();
    const leadLabel =
      leadType === "client"
        ? "Client"
        : leadType === "graduate"
          ? "Graduate"
          : "Student";

    if (leadType === "client") {
      return {
        title: `${leadLabel} Lead Summary`,
        body: `
          <h6 class="fw-bold text-center text-primary">CLIENT INFORMATION</h6>
          <hr>
          ${renderDetailRow("Client Name", dataset.name)}
          ${renderDetailRow("Client Email", dataset.email)}
          ${renderDetailRow("Client Phone", dataset.phone)}
          <h6 class="fw-bold text-center text-primary mt-3">LEAD DETAILS</h6>
          <hr>
          ${renderDetailRow("Call Type", dataset.callType)}
          ${renderDetailRow("Source Enquiry", dataset.source)}
          ${renderDetailRow(dataset.interestLabel || "Service Interested", dataset.interestValue)}
          ${renderDetailRow("Priority", dataset.priority)}
          ${renderDetailRow("State", dataset.state)}
          ${renderDetailRow("City", dataset.location)}
          ${renderDetailRow("Lead Created", dataset.createdAt)}
          ${renderDetailRow("Description", dataset.description, { multiline: true })}
          ${renderDetailRow("Project", dataset.project)}
        `,
      };
    }

    return {
      title: `${leadLabel} Lead Summary`,
      body: `
        ${renderDetailRow("Name", dataset.name)}
        ${renderDetailRow("Email", dataset.email)}
        ${renderDetailRow("Phone", dataset.phone)}
        ${renderDetailRow("Qualification", dataset.qualification)}
        ${renderDetailRow("Passed Out Year", dataset.passedoutYear)}
        ${renderDetailRow("Call Type", dataset.callType)}
        ${renderDetailRow("Source Enquiry", dataset.source)}
        ${renderDetailRow(dataset.interestLabel || "Interested Course", dataset.interestValue)}
        ${renderDetailRow("State", dataset.state)}
        ${renderDetailRow("City", dataset.location)}
        ${renderDetailRow("Priority", dataset.priority)}
        ${renderDetailRow("Lead Created", dataset.createdAt)}
        ${renderDetailRow("Description", dataset.description, { multiline: true })}
      `,
    };
  }

  function showSingleModal(modalEl) {
    const openModal = document.querySelector(".modal.show");
    if (openModal && openModal !== modalEl) {
      openModal.addEventListener(
        "hidden.bs.modal",
        function handleHidden() {
          bootstrap.Modal.getOrCreateInstance(modalEl).show();
        },
        { once: true }
      );
      bootstrap.Modal.getOrCreateInstance(openModal).hide();
      return;
    }

    bootstrap.Modal.getOrCreateInstance(modalEl).show();
  }

  function openLeadDetailModal(sourceEl) {
    const modalEl = sel("leadDetailModal");
    const titleEl = sel("leadDetailModalTitle");
    const bodyEl = sel("leadDetailModalBody");
    if (!modalEl || !titleEl || !bodyEl || !sourceEl) return;

    const content = buildLeadDetailModalContent(sourceEl.dataset);
    titleEl.textContent = content.title;
    bodyEl.innerHTML = content.body;
    showSingleModal(modalEl);
  }
 
  /* ===============================
     Delegated handlers (status, project, edit button)
     =============================== */
  function initDelegatedHandlers(container = document) {
    const wrapper = container.querySelector("#leadsTableWrapper") || container;
    if (!wrapper || wrapper.__delegatedInit) return;
    wrapper.__delegatedInit = true;
 
    // STATUS + PROJECT changes
    wrapper.addEventListener("change", (e) => {
      const t = e.target;
      if (!t.classList) return;
 
      // STATUS change
      if (t.classList.contains("status-select")) {
        const leadId = t.dataset.leadId;
        const newStatus = t.value;
        if (!leadId) {
          showToast("Missing lead id for status update", "error");
          return;
        }

        if (!lockRequest(t)) return;
        t.disabled = true;
        const spinner = document.createElement("span");
        spinner.className = "spinner-border spinner-border-sm ms-2";
        spinner.setAttribute("role", "status");
        spinner.setAttribute("aria-hidden", "true");
        t.insertAdjacentElement("afterend", spinner);

        fetch(API.updateStatus(leadId), {
          method: "POST",
          headers: {
            "X-CSRFToken": csrftoken,
            "Content-Type": "application/x-www-form-urlencoded",
          },
          body: new URLSearchParams({ status: newStatus }),
        })
          .then((r) => r.json())
          .then((data) => {
            if (data.success) {
              showToast("Status updated");
              const row = t.closest("tr");
              if (row) {
                row.classList.add("table-info");
                setTimeout(() => row.classList.remove("table-info"), 1200);
              }
              colorStatusSelect(t);
            } else {
              showToast(data.error || "Failed to update status", "error");
            }
          })
          .catch(() => showToast("Error while updating status", "error"))
          .finally(() => {
            t.disabled = false;
            unlockRequest(t);
            if (spinner.parentNode) spinner.remove();
          });

        return;
      }
 
      // PROJECT change
      if (t.classList.contains("project-select")) {
        const projectId = t.value;
        const leadId = t.dataset.leadId;
        if (!leadId) {
          showToast("Missing lead id for project update", "error");
          return;
        }

        if (!lockRequest(t)) return;
        t.disabled = true;
        const spinner = document.createElement("span");
        spinner.className = "spinner-border spinner-border-sm ms-2";
        spinner.setAttribute("role", "status");
        spinner.setAttribute("aria-hidden", "true");
        t.insertAdjacentElement("afterend", spinner);

        fetch(API.updateProject(leadId), {
          method: "POST",
          headers: {
            "X-CSRFToken": csrftoken,
            "Content-Type": "application/x-www-form-urlencoded",
          },
          body: new URLSearchParams({ project_id: projectId }),
        })
          .then((r) => r.json())
          .then((data) => {
            if (data.success || data.status === "success") {
              showToast("Project updated");
              const row = t.closest("tr");
              if (row) {
                row.classList.add("table-success");
                setTimeout(() => row.classList.remove("table-success"), 1200);
              }
            } else {
              showToast(data.message || "Failed to update project", "error");
            }
          })
          .catch(() => showToast("Error while updating project", "error"))
          .finally(() => {
            t.disabled = false;
            unlockRequest(t);
            if (spinner.parentNode) spinner.remove();
          });

        return;
      }
    });
 
    // Detail modal, edit offcanvas, and mobile row tap
    wrapper.addEventListener("click", (e) => {
      const viewBtn = e.target.closest(".open-view");
      if (viewBtn) {
        e.preventDefault();
        openLeadDetailModal(viewBtn.closest(".lead-row"));
        return;
      }

      const editBtn = e.target.closest(".open-edit");
      if (editBtn) {
        try {
          if (new URLSearchParams(window.location.search).get("debug") === "1") {
            console.debug(
              "Delegated click handler fired. target:",
              e.target,
              "closest .open-edit ->",
              editBtn
            );
          }
        } catch (err) {
          /* ignore */
        }

        const leadId =
          editBtn.dataset.id ||
          editBtn.getAttribute("data-id") ||
          editBtn.dataset.leadId ||
          editBtn.getAttribute("data-lead-id");
        if (!leadId) {
          console.warn("Edit button clicked but no lead id found on button:", editBtn);
          return;
        }

        openEditOffcanvas(leadId);
        return;
      }

      const row = e.target.closest(".lead-row");
      if (!row || window.innerWidth > 576) return;
      if (
        e.target.closest("select") ||
        e.target.closest("button") ||
        e.target.closest("a")
      ) {
        return;
      }

      openLeadDetailModal(row);
    });
  }
 
  /* ===============================
     Live Search (debounced)
     =============================== */
  function initLiveSearch() {
    const input = sel("liveSearch");
    const form = sel("filtersForm");
    if (!input || !form) return;
 
    let timer = null;
    input.addEventListener("keyup", function () {
      clearTimeout(timer);
      const q = this.value.trim();
      timer = setTimeout(() => {
        const formData = new FormData(form);
        formData.set("q", q);
 
        const params = new URLSearchParams();
        for (const [k, v] of formData.entries()) {
          if (v) params.append(k, v);
        }
 
        const url = `${window.location.pathname}?${params.toString()}`;
 
        fetch(url, {
          method: "GET",
          headers: { "X-Requested-With": "XMLHttpRequest" },
        })
          .then((r) => r.text())
          .then((html) => {
            const parser = new DOMParser();
            const doc = parser.parseFromString(html, "text/html");
            const newWrapper = doc.querySelector("#leadsTableWrapper");
            const oldWrapper = document.querySelector("#leadsTableWrapper");
            if (newWrapper && oldWrapper) {
              oldWrapper.innerHTML = newWrapper.innerHTML;
 
              // Re-init delegated handlers & styling on updated content
              initDelegatedHandlers(oldWrapper);
              colorAllStatusSelects(oldWrapper);
 
              // Keep current lead_type table visibility
              const params2 = new URLSearchParams(window.location.search);
              const current = params2.get("lead_type") || "all";
              showTable(current);
            } else {
              showToast("No results", "info");
            }
          })
          .catch((err) => {
            console.error("Live search error", err);
            showToast("Live search failed", "error");
          });
      }, 300);
    });
  }
 
  /* ===============================
     Add Lead (AJAX submit)
     =============================== */
  function initAddLeadAjax() {
    const form = sel("addLeadForm");
    if (!form) return;
 
    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      if (!this.checkValidity()) {
        this.reportValidity();
        return;
      }
      if (!lockRequest(this)) return;

      const submitBtn = this.querySelector("[type=submit]");
      setButtonLoading(submitBtn, "Saving...");
      const fd = new FormData(this);
 
      try {
        const res = await fetch(this.action, {
          method: "POST",
          headers: {
            "X-CSRFToken": csrftoken,
            "X-Requested-With": "XMLHttpRequest",
          },
          body: fd,
        });
 
        const result = await res.json();
        if (!result.success) {
          showToast(result.error || "Invalid form data", "error");
          return;
        }
 
        // Try to add new row to existing table
        if (false && result.lead_id) {
          const wrapper = document.querySelector("#leadsTableWrapper");
          const tbody = wrapper ? wrapper.querySelector("tbody") : null;
          if (tbody) {
            const newRow = document.createElement("tr");
            newRow.innerHTML = `
              <td>
                <strong class="text-primary">${result.lead_id}</strong>
              </td>
              <td>
                <strong>${result.client_name || "-"}</strong><br>
                <small class="text-muted">${result.client_number || ""}</small>
              </td>
              <td>${result.service_interested || "-"}</td>
              <td>${
                result.project_name ||
                '<span class="text-muted small">No Project</span>'
              }</td>
              <td>
                <select class="form-select form-select-sm status-select" data-lead-id="${result.lead_id}">
                  <option value="Assigned" class="option-interested">Interested</option>
                  <option value="Follow-up" class="option-follow-up">Follow-up</option>
                  <option value="Closed" class="option-closed">Closed</option>
                  <option value="Not Interested" class="option-not-interested">Not Interested</option>
                </select>
              </td>
              <td><div class="text-muted small">Just now</div></td>
              <td class="text-center action-cell">
                <button type="button" class="btn btn-sm btn-outline-primary open-edit" data-id="${result.lead_id}">
                  Edit
                </button>
              </td>
            `;
            tbody.prepend(newRow);
            initDelegatedHandlers(tbody);
            colorAllStatusSelects(tbody);
 
            newRow.classList.add("table-success");
            setTimeout(() => newRow.classList.remove("table-success"), 1500);
 
            form.reset();
            showToast("Lead added successfully");
            return;
          }
        }
 
        showToast("Lead added successfully");
        
        // Safely close modal before redirect
        const modalEl = sel("leadModal");
        if (modalEl) {
          const modalInstance = bootstrap.Modal.getOrCreateInstance(modalEl);
          modalInstance.hide();
          
          // Wait for modal close animation, then redirect
          modalEl.addEventListener('hidden.bs.modal', function handleModalHidden() {
            modalEl.removeEventListener('hidden.bs.modal', handleModalHidden);
            
            // Build redirect URL using only pathname + new lead_type
            const redirectUrl = `${window.location.pathname}?lead_type=${encodeURIComponent(result.lead_type || 'all')}`;
            window.location.href = redirectUrl;
          }, { once: true });
        } else {
          // Fallback if modal not found
          const redirectUrl = `${window.location.pathname}?lead_type=${encodeURIComponent(result.lead_type || 'all')}`;
          window.location.href = redirectUrl;
        }
      } catch (err) {
        console.error("Add lead error", err);
        showToast("Failed to add lead. Please try again.", "error");
      } finally {
        const submitBtn = this.querySelector("[type=submit]");
        resetButtonLoading(submitBtn);
        unlockRequest(this);
      }
    });
  }
 
  /* ===============================
     Simple validations (add lead form)
     =============================== */
  function initValidations() {
    const clientNumber = sel("clientNumber");
    if (clientNumber) {
      clientNumber.addEventListener("input", function () {
        this.value = this.value.replace(/[^0-9+\-()]/g, "").substring(0, 10);
      });
    }
 
    const contactDetails = sel("contactDetails");
    if (contactDetails) {
      contactDetails.addEventListener("input", function () {
        this.value = this.value.replace(/[^a-zA-Z0-9.,()\-\s]/g, "");
      });
    }
 
    const form = sel("addLeadForm");
    if (form) {
      form.addEventListener("submit", function (e) {
        const phoneEl = sel("clientNumber");
        if (!phoneEl) return;
        const phone = phoneEl.value.trim();
        const pattern = /^[0-9+\-()]{5,15}$/;
        if (!pattern.test(phone)) {
          e.preventDefault();
          showToast(
            "Client Number must be 5-15 characters and only digits + - ( ) allowed.",
            "error"
          );
          return false;
        }
      });
    }
  }
 
  /* ===============================
     Lead Type selector (Client/Student/Graduate/All)
     =============================== */
  function initLeadTypeSelector() {
    const select = sel("leadTypeSelect");
    if (!select) return;
 
    const params = new URLSearchParams(window.location.search);
    const current = params.get("lead_type") || "all";
    select.value = current;
 
    // Show correct view
    showTable(current);
 
    select.addEventListener("change", function () {
      const chosen = this.value || "all";
      const p = new URLSearchParams(window.location.search);
      p.set("lead_type", chosen);
      p.delete("page");
      const newUrl = `${window.location.pathname}?${p.toString()}`;
      window.location.href = newUrl;
    });
  }
 
  /* ===============================
     Open "Add Lead" modal
     =============================== */
  function initModalOpen() {
    const modal = sel("leadModal");
    const openBtn = sel("openBtn");
    if (!openBtn || !modal) return;
 
    openBtn.addEventListener("click", () => {
      bootstrap.Modal.getOrCreateInstance(modal).show();
    });
  }
 
  /* ===============================
     Date filter buttons (Today / 7 days / 30 days / etc.)
     =============================== */
  function initDateFilters() {
    const buttons = document.querySelectorAll(".date-filter-btn");
    if (!buttons.length) return;
 
    buttons.forEach((btn) => {
      btn.addEventListener("click", function (e) {
        e.preventDefault();
        const val = this.getAttribute("data-date-filter");
        const params = new URLSearchParams(window.location.search);
 
        if (val) params.set("date_filter", val);
        else params.delete("date_filter");
 
        const leadTypeSelect = sel("leadTypeSelect");
        if (leadTypeSelect && leadTypeSelect.value) {
          params.set("lead_type", leadTypeSelect.value);
        }
 
        params.delete("page");
 
        const base = window.location.pathname;
        window.location.href = `${base}?${params.toString()}`;
      });
    });
  }
 
  /* ===============================
     Clear Filters button
     =============================== */
  function initClearFilters() {
    const btn = sel("clearFiltersBtn");
    if (!btn) return;
 
    btn.addEventListener("click", function (e) {
      e.preventDefault();
      const baseUrl = window.location.pathname;
      window.location.href = baseUrl;
    });
  }
 
  /* ===============================
     Offcanvas Edit (Corporate-style)
     =============================== */

/*
function openEditOffcanvas(leadId) {
  const panelEl = document.getElementById("editLeadPanel");
  if (!panelEl) return;
 
  const idField = document.getElementById("editLeadId");
  const nameField = document.getElementById("editName");
  const emailField = document.getElementById("editEmail");
  const phoneField = document.getElementById("editPhone");
  const statusField = document.getElementById("editStatus");
  const priorityField = document.getElementById("editPriority");
  const descriptionField = document.getElementById("editDescription");
  const courseinterestedField = document.getElementById("editCourseInterested");
   
 
  if (!idField || !nameField || !emailField || !phoneField) return;
 
  fetch(`/api/get-lead/${leadId}/`, {
    method: "GET",
    headers: { "X-Requested-With": "XMLHttpRequest" },
  })
    .then((res) => res.json())
    .then((data) => {
 
      idField.value = data.id || "";
      nameField.value = data.client_name || "";
      emailField.value = data.client_mail || "";
      phoneField.value = data.client_number || "";
      if (statusField) statusField.value = data.status || "";
      if (priorityField) priorityField.value = data.priority || "";
      if (descriptionField) descriptionField.value = data.description || "";
      if (courseinterestedField) courseinterestedField.value = data.course_interested || "";
 
      bootstrap.Offcanvas.getOrCreateInstance(panelEl).show();
    })
    .catch((err) => {
      console.error("Get lead error", err);
      showToast("Failed to load lead details", "error");
    });
}*/
function openEditOffcanvas(leadId) {
  const panelEl = document.getElementById("editLeadPanel");
  if (!panelEl) return;

  const idField          = document.getElementById("editLeadId");
  const nameField        = document.getElementById("editName");
  const emailField       = document.getElementById("editEmail");
  const phoneField       = document.getElementById("editPhone");
  const statusField      = document.getElementById("editStatus");
  const priorityField    = document.getElementById("editPriority");
  const descriptionField = document.getElementById("editDescription");
  const courseField      = document.getElementById("editCourseInterested");
  const courseContainer  = document.getElementById("editCourseContainer");

  fetch(`/api/get-lead/${leadId}/`, {
    method: "GET",
    headers: { "X-Requested-With": "XMLHttpRequest" },
  })
    .then(res => res.json())
    .then(data => {

      if (idField)          idField.value          = data.id            || "";
      if (nameField)        nameField.value        = data.client_name   || "";
      if (emailField)       emailField.value       = data.client_mail   || "";
      if (phoneField)       phoneField.value       = data.client_number || "";
      if (statusField)      statusField.value      = data.status        || "";
      if (priorityField)    priorityField.value    = data.priority      || "";
      if (descriptionField) descriptionField.value = data.description   || "";

      if (courseContainer) {
        courseContainer.style.display = data.lead_type !== "client" ? "block" : "none";
      }
      if (courseField && data.lead_type !== "client") {
        courseField.value = data.course_interested || "";
      }

      bootstrap.Offcanvas.getOrCreateInstance(panelEl).show();
    })
    .catch(err => {
      console.error("Get lead error", err);
      showToast("Failed to load lead details", "error");
    });
}
 
 
function initEditOffcanvasSubmit() {
  const form = document.getElementById("editLeadForm");
  if (!form) {
    console.warn("editLeadForm not found - skipping edit submit binding");
    return;
  }
 
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (!lockRequest(this)) return;

    const submitBtn = this.querySelector("[type=submit]");
    setButtonLoading(submitBtn, "Updating...");
    const payload = {
      id: document.getElementById("editLeadId")?.value || "",
      client_name: document.getElementById("editName")?.value || "",
      client_mail: document.getElementById("editEmail")?.value || "",
      client_number: document.getElementById("editPhone")?.value || "",
      status: document.getElementById("editStatus")?.value || "",
      priority: document.getElementById("editPriority")?.value || "",
      description: document.getElementById("editDescription")?.value || "",
      course_interested: document.getElementById("editCourseInterested")?.value || "",
    };
 
    fetch(`/update-lead-field/`, {
      method: "POST",
      headers: {
        "X-CSRFToken": window.csrftoken,
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    })
      .then((r) => r.json().catch(() => ({})))
      .then((data) => {
        if (data.success === false) {
          showToast(data.error || "Failed to update lead", "error");
          return;
        }
 
        showToast("Lead updated successfully");
        window.location.reload();
      })
      .catch((err) => {
        console.error("Update lead error", err);
        showToast("Error while updating lead", "error");
      })
      .finally(() => {
        resetButtonLoading(submitBtn);
        unlockRequest(this);
      });
  });
}
 


  /* ===============================
     Status filter buttons
     =============================== */
  function initStatusFilters() {
    document.querySelectorAll(".status-filter").forEach(function (btn) {
      btn.addEventListener("click", function (e) {
        e.preventDefault();
        const status = this.dataset.status;
        if (!status) return;
        const params = new URLSearchParams(window.location.search);
        params.set("status", status);
        const leadTypeSelect = sel("leadTypeSelect");
        if (leadTypeSelect && leadTypeSelect.value) {
          params.set("lead_type", leadTypeSelect.value);
        }
        params.delete("page");
        window.location.href = window.location.pathname + "?" + params.toString();
      });
    });
  }

  /* ===============================
     Mobile FAB → open Add Lead modal
     =============================== */
  function initMobileFAB() {
    const fab = sel("mobileAddLeadBtn");
    const modal = sel("leadModal");
    if (!fab || !modal) return;
    fab.addEventListener("click", function () {
      bootstrap.Modal.getOrCreateInstance(modal).show();
    });
  }

  /* ===============================
     Mobile row tap → open detail modal
     =============================== */
  function initModalCleanup() {
    if (document.__leadsModalCleanupInit) return;
    document.__leadsModalCleanupInit = true;

    document.addEventListener("hidden.bs.modal", function () {
      if (
        document.querySelector(".modal.show") ||
        document.querySelector(".offcanvas.show")
      ) {
        return;
      }

      document.body.classList.remove("modal-open");
      document.body.style.overflow = "";
      document.body.style.paddingRight = "";
      document.querySelectorAll(".modal-backdrop").forEach((el) => el.remove());
    });
  }

  /* ===============================
     Mobile swipe-left → reveal quick actions
     =============================== */
  function initSwipeActions() {
    if (window.innerWidth > 576) return;

    document.querySelectorAll(".lead-row").forEach(function (row) {
      // Inject swipe-action strip
      const leadId = row.dataset.id;
      if (!leadId) return;

      const strip = document.createElement("div");
      strip.className = "swipe-actions";
      strip.innerHTML =
        '<button class="swipe-action-btn swipe-action-edit open-edit" data-id="' + leadId + '" title="Edit"><i class="fas fa-edit"></i></button>' +
        '<button class="swipe-action-btn swipe-action-call" title="Call" onclick="window.open(\'tel:\' + this.closest(\'.lead-row\').querySelector(\'[data-label=Contact],  [data-label=Client]\')?.textContent?.trim().replace(/\\D/g,\'\'))"><i class="fas fa-phone"></i></button>' +
        '<button class="swipe-action-btn swipe-action-menu" title="More"><i class="fas fa-ellipsis-v"></i></button>';
      row.appendChild(strip);

      let startX = 0;
      let startY = 0;
      let swiping = false;

      row.addEventListener("touchstart", function (e) {
        startX = e.touches[0].clientX;
        startY = e.touches[0].clientY;
        swiping = true;
      }, { passive: true });

      row.addEventListener("touchend", function (e) {
        if (!swiping) return;
        const dx = e.changedTouches[0].clientX - startX;
        const dy = e.changedTouches[0].clientY - startY;
        swiping = false;
        // Horizontal swipe must dominate
        if (Math.abs(dx) < 40 || Math.abs(dy) > Math.abs(dx)) return;
        if (dx < 0) {
          // Swipe left → open
          document.querySelectorAll(".lead-row.swipe-open").forEach(function (r) {
            if (r !== row) r.classList.remove("swipe-open");
          });
          row.classList.toggle("swipe-open");
        } else {
          // Swipe right → close
          row.classList.remove("swipe-open");
        }
      }, { passive: true });
    });

    // Tap outside swipe-open row → close it
    document.addEventListener("touchstart", function (e) {
      if (!e.target.closest(".lead-row.swipe-open")) {
        document.querySelectorAll(".lead-row.swipe-open").forEach(function (r) {
          r.classList.remove("swipe-open");
        });
      }
    }, { passive: true });
  }

  /* ===============================
     Editable field autosave
     =============================== */
  function initEditableFields() {
    let typingTimer;
    document.querySelectorAll(".editable-field").forEach(function (field) {
      field.addEventListener("input", function () {
        clearTimeout(typingTimer);
        const id        = this.dataset.id;
        const fieldName = this.dataset.field;
        const value     = this.textContent.trim();
        typingTimer = setTimeout(function () {
          fetch("/update-lead-field/", {
            method: "POST",
            headers: {
              "X-CSRFToken": csrftoken,
              "Content-Type": "application/x-www-form-urlencoded",
            },
            body: "id=" + encodeURIComponent(id) +
                  "&field=" + encodeURIComponent(fieldName) +
                  "&value=" + encodeURIComponent(value),
          });
        }, 500);
      });
    });
  }

  /* ===============================
     Startup
     =============================== */
  function startup() {
    // PAGE GUARD — do nothing if this is not the leads page
    if (!document.getElementById("leadsTableWrapper")) return;

    initModalOpen();
    initLeadTypeSelector();
    initLiveSearch();
    initAddLeadAjax();
    initValidations();
    initDateFilters();
    initClearFilters();
    initEditOffcanvasSubmit();
    initStatusFilters();
    initMobileFAB();
    initModalCleanup();
    // Disabled to avoid mobile swipe-action conflicts with Bootstrap modals.
    initEditableFields();

    const wrapper = document.querySelector("#leadsTableWrapper") || document;
    initDelegatedHandlers(wrapper);
    colorAllStatusSelects(document);

    // Ensure correct default table on first load
    const params = new URLSearchParams(window.location.search);
    const currentType = params.get("lead_type") || "all";
    showTable(currentType);

    // Delete lead handler — scoped here so it only runs on the leads page
    document.addEventListener("click", function (e) {
      const btn = e.target.closest(".delete-lead-btn");
      if (!btn) return;

      const leadId = btn.dataset.id;
      if (!leadId) return;
      if (!confirm("Are you sure you want to delete this lead?")) return;
      if (!lockRequest(btn)) return;

      const originalBtn = btn;
      setButtonLoading(originalBtn, "Deleting...");
      const tokenEl = document.getElementById("csrf-token");
      const csrf = (tokenEl ? tokenEl.value : null) || window.csrftoken || "";

      fetch(`/leads/delete/${leadId}/`, {
        method: "POST",
        headers: {
          "X-CSRFToken": csrf,
          "X-Requested-With": "XMLHttpRequest",
        },
      })
        .then((response) => response.json())
        .then((data) => {
          if (data.success) {
            showToast("Lead deleted successfully");
            const row = btn.closest("tr");
            if (row) row.remove();
          } else {
            showToast(data.error || "Delete failed", "error");
          }
        })
        .catch(() => showToast("Server error", "error"))
        .finally(() => {
          resetButtonLoading(originalBtn);
          unlockRequest(originalBtn);
        });
    });
  }
 
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", startup);
  } else {
    startup();
  }
})();
