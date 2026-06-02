(function () {
  function init() {
    if (!document.querySelector("#clientTable, #studentTable, #graduateTable")) {
      return;
    }

    buildCards();
    bindActions();
    bindLeadAutofill();
    bindLeadSearch();
    bindStatusToggles();
    bindToasts();
    bindPaymentCalculation();
    bindPhoneValidation();
    bindModalEvents();
    bindAjaxSubmission();
    bindScrollPrevention();
    bindCopyInvoice();
  }

  function buildCards() {
    document.querySelectorAll(".invoice-cards").forEach(function (container) {
      var source = getCardSource(container);
      if (!source) {
        return;
      }

      var rows = source.querySelectorAll("tbody tr.invoice-table-row");
      container.innerHTML = "";

      if (!rows.length) {
        return;
      }

      rows.forEach(function (row) {
        var data = row.dataset;
        var card = document.createElement("div");
        var contactLines = [data.phone, data.email]
          .filter(Boolean)
          .map(function (value) {
            return "<div>" + escapeHtml(value) + "</div>";
          })
          .join("");
        var badgeClass = getStatusClass(data.status);
        var cardFields = [
          renderField(data.contextLabel || "Type", data.context || data.type || ""),
          renderField("Total", data.total || ""),
          renderField("Paid", data.paid || ""),
          renderField("Pending", data.pending || ""),
          renderField("Assigned To", data.assignee || ""),
          renderField("Approval", data.approvalStatus || "")
        ].join("");

        card.className = "invoice-card";
        copyDataset(data, card);

        var isAdmin = (window.INVOICE_USER_ROLE || "") === "admin";
        var moreMenuHtml = isAdmin
          ? '  <a class="invoice-menu-item" href="' + escapeAttribute(data.pdfUrl || "#") + '">Download PDF</a>'
            + '  <button type="button" class="invoice-menu-item invoice-menu-item-danger delete-btn">Delete Invoice</button>'
          : '  <a class="invoice-menu-item" href="' + escapeAttribute(data.pdfUrl || "#") + '">Download PDF</a>'
            + '  <button type="button" class="invoice-menu-item copy-invoice-btn"'
            + '    data-invoice-number="' + escapeAttribute(data.invoiceNumber || "") + '"'
            + '    data-client-name="' + escapeAttribute(data.name || "") + '"'
            + '    data-payment-status="' + escapeAttribute(data.status || "") + '"'
            + '    data-total="' + escapeAttribute(data.total || "") + '">Copy Invoice ID</button>';

        card.innerHTML = ""
          + '<div class="invoice-card-top">'
          + '  <div>'
          + '    <div class="invoice-card-number">' + escapeHtml(data.invoiceNumber ? "#" + data.invoiceNumber : "") + "</div>"
          + '    <div class="invoice-card-header">' + escapeHtml(data.name || "") + "</div>"
          + '    <div class="invoice-card-body">' + contactLines + "</div>"
          + "  </div>"
          + '  <span class="invoice-badge ' + badgeClass + '">' + escapeHtml(data.status || "Unknown") + "</span>"
          + "</div>"
          + '<div class="invoice-card-grid">' + cardFields + "</div>"
          + '<div class="invoice-actions">'
          + '  <button type="button" class="btn btn-sm btn-primary view-btn">View</button>'
          + '  <button type="button" class="btn btn-sm btn-warning edit-btn">Edit</button>'
          + '  <button type="button" class="btn btn-sm btn-secondary more-btn" aria-expanded="false">&#8942;</button>'
          + "</div>"
          + '<div class="invoice-more-menu">'
          + moreMenuHtml
          + "</div>";

        container.appendChild(card);
      });
    });
  }

  function bindActions() {
    document.addEventListener("click", function (event) {
      var container =
        event.target.closest(".invoice-card") ||
        event.target.closest(".invoice-table-row");

      if (!container) {
        closeMoreMenus();
        return;
      }

      if (event.target.closest(".more-btn")) {
        toggleMoreMenu(container);
        return;
      }

      if (event.target.closest(".view-btn")) {
        // Safe opening wrapper including type and data population
        openModalSafelyFromCard("view", container.dataset);
        return;
      }

      if (event.target.closest(".edit-btn")) {
        openModalSafelyFromCard("edit", container.dataset);
        return;
      }

      if (event.target.closest(".delete-btn")) {
        openModalSafelyFromCard("delete", container.dataset);
      }
    });
  }

  function bindLeadAutofill() {
    setupLeadAutofill({
      selectId: "leadSelect",
      fieldMap: {
        clientName: "name",
        clientEmail: "email",
        clientPhone: "phone",
        clientCity: "city"
      }
    });

    setupLeadAutofill({
      selectId: "leadSelectStudent",
      fieldMap: {
        studentName: "name",
        studentEmail: "email",
        studentPhone: "phone",
        studentCity: "city",
        studentCourse: "course",
        studentBatch: "batch"
      }
    });
  }

  function bindLeadSearch() {
    var searchInput = document.getElementById("leadSearch");
    var select = document.getElementById("leadSelectStudent");

    if (!searchInput || !select) {
      return;
    }

    searchInput.addEventListener("input", function () {
      var query = searchInput.value.trim().toLowerCase();

      Array.from(select.options).forEach(function (option) {
        option.hidden = Boolean(query) && option.text.toLowerCase().indexOf(query) === -1;
      });
    });
  }

  function bindStatusToggles() {
    setupStatusToggle("paymentStatusAdd", "totalAmountBox", "paidAmountBox");
    setupStatusToggle("paymentStatusStudent", "totalAmountBoxStudent", "paidAmountBoxStudent");
  }

  function bindToasts() {
    if (!window.bootstrap || !window.bootstrap.Toast) {
      return;
    }

    document.querySelectorAll(".toast").forEach(function (toastElement) {
      window.bootstrap.Toast.getOrCreateInstance(toastElement).show();
    });
  }

  function bindPaymentCalculation() {
    document.addEventListener("input", function (event) {
      if (event.target.classList.contains("new-payment") || event.target.name === "total_amount") {
        recalculateModalAmounts(event.target.closest(".modal"));
      }
    });
  }

  function bindPhoneValidation() {
    document.addEventListener("keypress", function (event) {
      if (!event.target.classList.contains("invoice-phone-input")) {
        return;
      }

      if (event.ctrlKey || event.metaKey || event.altKey || event.key.length !== 1) {
        return;
      }

      if (!/\d/.test(event.key)) {
        event.preventDefault();
      }
    });

    document.addEventListener("input", function (event) {
      if (!event.target.classList.contains("invoice-phone-input")) {
        return;
      }

      event.target.value = event.target.value.replace(/\D/g, "").slice(0, 10);
      event.target.setCustomValidity("");
    });

    document.addEventListener("invalid", function (event) {
      if (!event.target.classList.contains("invoice-phone-input")) {
        return;
      }

      if (!/^\d{10}$/.test(event.target.value)) {
        event.target.setCustomValidity("Please enter exactly 10 digits");
      }
    }, true);
  }

  function bindScrollPrevention() {
    // FIX START
    document.addEventListener("wheel", function (e) {
      var active = document.activeElement;
      if (active && active.type === "number") {
        e.preventDefault();
      }
    }, { passive: false });
    // FIX END
  }

  function setupLeadAutofill(config) {
    var select = document.getElementById(config.selectId);
    if (!select) {
      return;
    }

    select.addEventListener("change", function () {
      var leadId = select.value;
      if (!leadId) {
        clearMappedFields(config.fieldMap);
        return;
      }

      fetch("/invoices/?lead_id=" + encodeURIComponent(leadId))
        .then(function (response) {
          return response.json();
        })
        .then(function (payload) {
          if (!payload.success) {
            return;
          }

          applyMappedFields(payload.data || {}, config.fieldMap);
        })
        .catch(function () {
          return null;
        });
    });
  }

  function setupStatusToggle(selectId, totalBoxId, paidBoxId) {
    var statusSelect = document.getElementById(selectId);
    var totalBox = document.getElementById(totalBoxId);
    var paidBox = document.getElementById(paidBoxId);

    if (!statusSelect || !totalBox || !paidBox) {
      return;
    }

    function toggleFields() {
      var shouldHide = statusSelect.value === "Not Paid";
      totalBox.style.display = shouldHide ? "none" : "block";
      paidBox.style.display = shouldHide ? "none" : "block";
    }

    statusSelect.addEventListener("change", toggleFields);
    toggleFields();
  }

  /**
   * GLOBAL CLEANUP: Hides any currently visible modals via Bootstrap.
   * Only scans .modal.show (not all modals) to avoid unnecessary DOM work.
   */
  function forceCloseAllModals() {
    if (!window.bootstrap || !window.bootstrap.Modal) return;

    document.querySelectorAll(".modal.show").forEach(function (modalEl) {
      var instance = window.bootstrap.Modal.getInstance(modalEl);
      if (instance) {
        instance.hide();
      }
    });

    // Reset body state in case Bootstrap left it locked
    document.body.classList.remove("modal-open");
    document.body.style.overflow = "";
    document.body.style.paddingRight = "";
  }

  /**
   * Safe opening function for standalone modal IDs
   */
  function openModalSafely(modalId) {
    forceCloseAllModals();

    var modalEl = document.getElementById(modalId);
    if (!modalEl || !window.bootstrap || !window.bootstrap.Modal) return;

    var modal = window.bootstrap.Modal.getOrCreateInstance(modalEl);
    modal.show();
  }

  /**
   * Adapter for card-based triggers that need population
   */
  function openModalSafelyFromCard(type, data) {
    var targetKey = type + "Target";
    var targetSelector = data[targetKey];
    if (!targetSelector) return;

    var modalElement = document.querySelector(targetSelector);
    if (!modalElement) return;

    forceCloseAllModals();
    closeMoreMenus();

    populateModal(modalElement, type, data);

    if (!window.bootstrap || !window.bootstrap.Modal) return;
    var modal = window.bootstrap.Modal.getOrCreateInstance(modalElement);
    modal.show();
  }

  // Renamed old function but kept it for internal calls if any
  function openModal(type, data) {
    openModalSafelyFromCard(type, data);
  }

  function setElementText(root, selector, text) {
    var element = root.querySelector(selector);
    if (element) {
      element.textContent = text || "";
    }
  }

 function populateModal(modalElement, type, data) {

    var form = modalElement.querySelector("form");

    // =========================
    // EDIT MODAL
    // =========================

    if (type === "edit" && form && data.editUrl) {

        form.action = data.editUrl;

        // BASIC FIELDS
        setFieldValue(
            modalElement,
            "input[name='client_name']",
            data.name
        );

        setFieldValue(
            modalElement,
            "input[name='client_email']",
            data.email
        );

        setFieldValue(
            modalElement,
            "input[name='client_phone']",
            data.phone
        );

        // =========================
        // IMPORTANT FIX
        // TOTAL AMOUNT
        // =========================

        setFieldValue(
            modalElement,
            "input[name='total_amount']",
            data.total || "0.00"
        );

        // =========================
        // PREVIOUS PAID
        // =========================

        var prevField = modalElement.querySelector(".prev-paid");

        if (prevField) {

            prevField.dataset.base = data.paid || "0.00";

            prevField.value = data.paid || "0.00";
        }

        // =========================
        // RESET NEW PAYMENT
        // =========================

        setFieldValue(
            modalElement,
            ".new-payment",
            ""
        );

        // =========================
        // PENDING
        // =========================

        setFieldValue(
            modalElement,
            ".pending-amount",
            data.pending || "0.00"
        );

        // =========================
        // SELECTS
        // =========================

        setSelectValue(
            modalElement,
            "select[name='project_id']",
            data.projectId
        );

        setSelectValue(
            modalElement,
            "select[name='employee']",
            data.employeeId
        );

        // =========================
        // INVOICE NUMBER
        // =========================

        setElementText(
            modalElement,
            ".edit-invoice-number",
            data.invoiceNumber
                ? "#" + data.invoiceNumber
                : ""
        );

        // =========================
        // RECALCULATE
        // =========================

        recalculateModalAmounts(modalElement);

        return;
    }

    // =========================
    // DELETE MODAL
    // =========================

    if (type === "delete" && form && data.deleteUrl) {

        form.action = data.deleteUrl;

        setElementText(
            modalElement,
            ".delete-invoice-number",
            data.invoiceNumber + " - " + data.name
        );

        return;
    }

    // =========================
    // VIEW MODAL
    // =========================

    if (type === "view") {

        setElementText(
            modalElement,
            ".summary-invoice-number",
            data.invoiceNumber
                ? "#" + data.invoiceNumber
                : ""
        );

        setElementText(
            modalElement,
            ".summary-client-name",
            data.name
        );

        setElementText(
            modalElement,
            ".summary-client-email",
            data.email
        );

        setElementText(
            modalElement,
            ".summary-client-phone",
            data.phone
        );

        setElementText(
            modalElement,
            ".summary-branch",
            data.branch
        );

        setElementText(
            modalElement,
            ".summary-project",
            data.context
        );

        setElementText(
            modalElement,
            ".summary-status",
            data.status
        );

        // IMPORTANT FIX
        setElementText(
            modalElement,
            ".summary-total",
            data.total || "0.00"
        );

        setElementText(
            modalElement,
            ".summary-paid",
            data.paid || "0.00"
        );

        setElementText(
            modalElement,
            ".summary-pending",
            data.pending || "0.00"
        );

        setElementText(
            modalElement,
            ".summary-assignee",
            data.assignee
        );

        setElementText(
            modalElement,
            ".summary-approval-status",
            data.approvalStatus
        );

        setElementText(
            modalElement,
            ".summary-created",
            data.created
        );

        setElementText(
            modalElement,
            ".summary-updated",
            data.updated
        );
    }
}

  function recalculateModalAmounts(modal) {

    if (!modal) {
        return;
    }

    var prevField = modal.querySelector(".prev-paid");
    var pendingField = modal.querySelector(".pending-amount");
    var totalField = modal.querySelector("input[name='total_amount']");
    var newPaymentField = modal.querySelector(".new-payment");

    if (!prevField || !pendingField || !totalField || !newPaymentField) {
        return;
    }

    // ORIGINAL PAID AMOUNT
    var basePaid = parseFloat(prevField.dataset.base || 0);

    // TOTAL INVOICE
    var total = parseFloat(totalField.value || 0);

    // NEW PAYMENT
    var newPayment = parseFloat(newPaymentField.value || 0);

    if (isNaN(basePaid)) basePaid = 0;
    if (isNaN(total)) total = 0;
    if (isNaN(newPayment)) newPayment = 0;

    // Prevent negative input
    if (newPayment < 0) {
        newPayment = 0;
        newPaymentField.value = "";
    }

    // UPDATED PAID
    var updatedPaid = basePaid + newPayment;

    // FIX:
    // NEVER ALLOW PAID > TOTAL
    if (updatedPaid > total) {
        updatedPaid = total;
    }

    // UPDATED PENDING
    var updatedPending = total - updatedPaid;

    // FIX:
    // NEVER NEGATIVE
    if (updatedPending < 0) {
        updatedPending = 0;
    }

    // DISPLAY
    prevField.value = updatedPaid.toFixed(2);
    pendingField.value = updatedPending.toFixed(2);

    // STATUS UPDATE
    var statusEl = modal.querySelector(".status-display");

    if (statusEl) {

        if (updatedPending <= 0 && total > 0) {

            statusEl.textContent = "Paid";

        } else if (updatedPaid > 0) {

            statusEl.textContent = "Partly Paid";

        } else {

            statusEl.textContent = "Not Paid";
        }
    }
}

  function getCardSource(container) {
    if (container.dataset.source) {
      return document.querySelector(container.dataset.source);
    }

    var previous = container.previousElementSibling;
    return previous && previous.classList.contains("table-card") ? previous : null;
  }

  function toggleMoreMenu(card) {
    var isOpen = card.classList.contains("menu-open");
    closeMoreMenus();
    if (!isOpen) {
      card.classList.add("menu-open");
    }
  }

  function closeMoreMenus() {
    document.querySelectorAll(".invoice-card.menu-open").forEach(function (card) {
      card.classList.remove("menu-open");
    });
  }

  function applyMappedFields(data, fieldMap) {
    Object.keys(fieldMap).forEach(function (elementId) {
      var element = document.getElementById(elementId);
      if (!element) {
        return;
      }

      element.value = data[fieldMap[elementId]] || "";
      if (element.value) {
        element.classList.add("autofilled-field");
        
        // Show "Auto-filled" badge if it exists in the label
        const container = element.closest(".col-md-6");
        if (container) {
          const badge = container.querySelector(".autofill-badge");
          if (badge) badge.classList.remove("d-none");
        }

        // Remove highlighting when user manually interacts
        const removeHighlight = () => {
          element.classList.remove("autofilled-field");
          if (container) {
            const badge = container.querySelector(".autofill-badge");
            if (badge) badge.classList.add("d-none");
          }
          element.removeEventListener("input", removeHighlight);
        };
        element.addEventListener("input", removeHighlight);
      }
    });
  }

  function clearMappedFields(fieldMap) {
    Object.keys(fieldMap).forEach(function (elementId) {
      var element = document.getElementById(elementId);
      if (!element) {
        return;
      }

      element.value = "";
      element.classList.remove("autofilled-field");
      
      const container = element.closest(".col-md-6");
      if (container) {
        const badge = container.querySelector(".autofill-badge");
        if (badge) badge.classList.add("d-none");
      }
    });
  }

  function renderField(label, value) {
    if (!value) {
      return "";
    }

    return ""
      + '<div class="invoice-card-field">'
      + '  <span>' + escapeHtml(label) + "</span>"
      + '  <strong>' + escapeHtml(value) + "</strong>"
      + "</div>";
  }

  function copyDataset(source, target) {
    Object.keys(source).forEach(function (key) {
      target.dataset[key] = source[key];
    });
  }

  function setFieldValue(root, selector, value) {
    var element = root.querySelector(selector);
    if (!element) {
      return;
    }

    element.value = value || "";
  }

  function setSelectValue(root, selector, value) {
    var select = root.querySelector(selector);
    if (!select || !value) {
      return;
    }

    Array.from(select.options).forEach(function (option) {
      option.selected = option.value === value || option.text === value;
    });
  }

  function getStatusClass(status) {
    var normalized = (status || "").trim().toLowerCase();

    if (normalized.indexOf("not") !== -1) {
      return "is-not-paid";
    }

    if (normalized.indexOf("partly") !== -1) {
      return "is-partly";
    }

    if (normalized.indexOf("paid") !== -1) {
      return "is-paid";
    }

    return "is-not-paid";
  }

  function toNumber(value) {
    var parsed = parseFloat(value || 0);
    return Number.isFinite(parsed) ? parsed : 0;
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function escapeAttribute(value) {
    return escapeHtml(value);
  }

  function bindModalEvents() {
    // After Bootstrap hides a modal, clean up backdrop and body state.
    // forceCloseAllModals() is NOT called here — Bootstrap already handled
    // the hide that fired this event, so a full scan would be a no-op.
    document.addEventListener("hidden.bs.modal", function () {
      document.querySelectorAll('.modal-backdrop').forEach(function (el) { el.remove(); });
      document.body.classList.remove('modal-open');
      document.body.style = '';
    });

    // EXACT BACKDROP DUPLICATION FIX:
    document.addEventListener('shown.bs.modal', function () {
      document.querySelectorAll('.modal-backdrop').forEach((el, i) => {
        if (i > 0) el.remove();
      });
    });

    // Handle multiple active modals and reset states
    document.addEventListener("show.bs.modal", function (e) {
      var modal = e.target;
      if (modal) {
        var newPaymentField = modal.querySelector(".new-payment");
        var prevField = modal.querySelector(".prev-paid");
        var pendingField = modal.querySelector(".pending-amount");
        var totalField = modal.querySelector("input[name='total_amount']");

        if (newPaymentField && prevField && pendingField && totalField) {
          newPaymentField.value = "";
          var basePaid = toNumber(prevField.dataset.base);
          prevField.value = basePaid.toFixed(2);
          
          var total = toNumber(totalField.value);
          var initialPending = total - basePaid;
          if (initialPending < 0) initialPending = 0;
          pendingField.value = initialPending.toFixed(2);
        }
      }

      var activeModals = document.querySelectorAll(".modal.show");
      activeModals.forEach(function (el, i) {
        if (i > 0) {
          var instance = window.bootstrap.Modal.getInstance(el);
          if (instance) instance.hide();
        }
      });
      closeMoreMenus();
    });

    window.addEventListener("click", function (e) {
      if (!e.target.closest(".more-btn, .invoice-more-menu")) {
        closeMoreMenus();
      }
    });

    // Ensure cleanup for direct manual attribute triggers (if any)
    document.querySelectorAll('[data-bs-toggle="modal"]').forEach(function(btn) {
        btn.addEventListener('click', function() {
            closeMoreMenus();
        });
    });
  }

  function bindAjaxSubmission() {
    document.addEventListener("submit", function (e) {
      var form = e.target;
      if (!form.matches(".invoice-edit-form")) return;

      e.preventDefault();

      var formData = new FormData(form);

      // FIX START
      var btn = form.querySelector("button[type='submit']");
      if (btn) btn.disabled = true;
      // FIX END

      fetch(form.action, {
        method: "POST",
        body: formData,
        headers: {
          "X-Requested-With": "XMLHttpRequest",
          "X-CSRFToken": form.querySelector("[name=csrfmiddlewaretoken]").value
        }
      })
        .then(function (res) {
          // FIX START
          if (!res.ok) throw new Error("Request failed");
          return res.json();
          // FIX END
        })
        .then(function (data) {
          if (data.success) {
            updateInvoiceRow(data);
            forceCloseAllModals();
            
            if (window.Swal) {
              Swal.fire({
                icon: "success",
                title: "Updated!",
                text: "Invoice updated successfully",
                timer: 1500,
                showConfirmButton: false
              });
            }
          }
        })
        .catch(function (err) {
          console.error("Submission error:", err);
          // FIX START
          if (window.Swal) {
            Swal.fire({
              icon: "error",
              title: "Update failed",
              text: "Please try again."
            });
          }
          // FIX END
        })
        .finally(function () {
          // FIX START
          if (btn) btn.disabled = false;
          // FIX END
        });
    });
  }

  function updateInvoiceRow(data) {

    // =========================
    // DESKTOP TABLE UPDATE
    // =========================

    var row = document.querySelector(
        'tr[data-id="' + data.id + '"]'
    );

    if (row) {

        // UPDATE DATASET
        row.dataset.total = data.total;
        row.dataset.paid = data.paid;
        row.dataset.pending = data.pending;
        row.dataset.status = data.status;

        // TOTAL
        var totalEl = row.querySelector(".amount-total");

        if (totalEl) {
            totalEl.textContent = data.total;
        }

        // PAID
        var paidEl = row.querySelector(".paid-amount");

        if (paidEl) {
            paidEl.textContent = data.paid;
        }

        // PENDING
        var pendingEl = row.querySelector(".amount-pending");

        if (pendingEl) {
            pendingEl.textContent = data.pending;
        }

        // STATUS
        var statusEl = row.querySelector(".status-badge");

        if (statusEl) {

            statusEl.classList.remove(
                "status-paid",
                "status-partly",
                "status-notpaid"
            );

            if (data.status === "Paid") {

                statusEl.classList.add("status-paid");

            } else if (data.status === "Partly Paid") {

                statusEl.classList.add("status-partly");

            } else {

                statusEl.classList.add("status-notpaid");
            }

            statusEl.textContent = data.status;
        }
    }

    // =========================
    // MOBILE CARD UPDATE
    // =========================

    var card = document.querySelector(
        '.invoice-card[data-id="' + data.id + '"]'
    );

    if (card) {

        // IMPORTANT FIX
        card.dataset.total = data.total;
        card.dataset.paid = data.paid;
        card.dataset.pending = data.pending;
        card.dataset.status = data.status;

        // STATUS BADGE
        var badge = card.querySelector(".invoice-badge");

        if (badge) {

            badge.classList.remove(
                "is-paid",
                "is-partly",
                "is-not-paid"
            );

            badge.classList.add(
                getStatusClass(data.status)
            );

            badge.textContent = data.status;
        }

        // UPDATE CARD FIELDS
        card.querySelectorAll(".invoice-card-field").forEach(function(field) {

            var label = field.querySelector("span");
            var value = field.querySelector("strong");

            if (!label || !value) return;

            var text = label.textContent.trim().toLowerCase();

            if (text === "total") {

                value.textContent = data.total;

            } else if (text === "paid") {

                value.textContent = data.paid;

            } else if (text === "pending") {

                value.textContent = data.pending;
            }
        });
    }
}

  function bindCopyInvoice() {
    // Open the Copy Invoice ID modal when any copy-invoice-btn is clicked
    document.addEventListener("click", function (e) {
      var btn = e.target.closest(".copy-invoice-btn");
      if (!btn) return;

      var invoiceNumber = btn.dataset.invoiceNumber || "";
      var clientName    = btn.dataset.clientName    || "";
      var paymentStatus = btn.dataset.paymentStatus || "";
      var total         = btn.dataset.total         || "";

      var modalEl = document.getElementById("copyInvoiceModal");
      if (!modalEl) return;

      // Populate modal fields
      var numEl = document.getElementById("copyModalInvoiceNumber");
      var nameEl = document.getElementById("copyModalClientName");
      var statusEl = document.getElementById("copyModalPaymentStatus");
      var totalEl = document.getElementById("copyModalTotalValue");
      var toastEl = document.getElementById("copyInvoiceToast");

      if (numEl)    numEl.textContent    = invoiceNumber;
      if (nameEl)   nameEl.textContent   = clientName;
      if (statusEl) statusEl.textContent = paymentStatus;
      if (totalEl)  totalEl.textContent  = total;
      if (toastEl)  toastEl.style.display = "none";

      closeMoreMenus();
      forceCloseAllModals();

      if (window.bootstrap && window.bootstrap.Modal) {
        window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
      }
    });

    // Copy button inside the modal
    var copyBtn = document.getElementById("copyInvoiceIdBtn");
    if (!copyBtn) return;

    copyBtn.addEventListener("click", function () {
      var numEl = document.getElementById("copyModalInvoiceNumber");
      var invoiceNumber = numEl ? numEl.textContent.trim() : "";
      if (!invoiceNumber) return;

      var toastEl = document.getElementById("copyInvoiceToast");

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(invoiceNumber).then(function () {
          if (toastEl) toastEl.style.display = "block";
          setTimeout(function () {
            if (toastEl) toastEl.style.display = "none";
          }, 2500);
        });
      } else {
        // Fallback for older browsers
        var tmp = document.createElement("textarea");
        tmp.value = invoiceNumber;
        tmp.style.position = "fixed";
        tmp.style.opacity = "0";
        document.body.appendChild(tmp);
        tmp.select();
        document.execCommand("copy");
        document.body.removeChild(tmp);
        if (toastEl) toastEl.style.display = "block";
        setTimeout(function () {
          if (toastEl) toastEl.style.display = "none";
        }, 2500);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();



document.addEventListener("DOMContentLoaded", function () {
    const params = new URLSearchParams(window.location.search);

    if (params.get("success") === "added") {
        Swal.fire({
            icon: "success",
            title: "Invoice Added!",
            text: "Invoice added successfully 🎉",
            confirmButtonText: "OK",
            confirmButtonColor: "#2c2f48",  // dark button like your UI
        });

        // remove param after showing
        const url = new URL(window.location);
        url.searchParams.delete("success");
        window.history.replaceState({}, document.title, url);
    }
});