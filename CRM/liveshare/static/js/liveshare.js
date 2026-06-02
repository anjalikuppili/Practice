console.log("LiveShare script loaded");
let socket = null;
window.socket = socket;

let activeSheet = null;
let activeWorkbookId = null;
let showAllSheets = false;
let selectedColumnIndex = null;
let selectedCell = null;
let dragFromCol = null;

// Per-sheet state management to prevent cross-sheet interference
const sheetStates = new Map(); // key: sheetId -> { rowCount, colCount, columns, cells }

function getSheetState(sheetId) {
    if (!sheetStates.has(sheetId)) {
        sheetStates.set(sheetId, {
            rowCount: 0,
            colCount: 0,
            columns: {},
            cells: new Map(),
        });
    }
    return sheetStates.get(sheetId);
}

function getActiveSheetState() {
    return getSheetState(activeSheet);
}

function clearSheetState(sheetId) {
    sheetStates.set(sheetId, {
        rowCount: 0,
        colCount: 0,
        columns: {},
        cells: new Map(),
    });
}

const pendingSaves = new Map();
let IS_LOADING = false;
let currentCanEdit = window.INIT_CAN_EDIT !== false;
let loadSheetRequestSeq = 0;
let isHeaderDragActive = false;
let isColumnReorderInFlight = false;
let reorderGuardTimer = null;
const REORDER_GUARD_TIMEOUT_MS = 8000;

// Virtualization state (rows only)
const virtualState = {
    enabled: false,
    container: null, // scroll container element
    rowHeight: null,
    buffer: 10,
    lastStart: -1,
    lastEnd: -1,
    topSpacer: null,
    bottomSpacer: null,
    scrollHandler: null,
};

const shareToken = window.SHARE_TOKEN || "";
const DEFAULT_ROWS = 20;
const DEFAULT_COLS = 5;
const CREATED_LINKS_STORAGE_KEY = "liveshare_created_share_links";
let activeFilterQuery = "";
let socketReconnectTimer = null;
let socketReconnectAttempts = 0;
let currentConnectionId = 0;
let suppressSocketReconnect = false;
let importProgressTimer = null;
let activeHeaderEdit = null;
let pendingHeaderUpdates = {};

function hasSwal() {
    return typeof window.Swal !== "undefined";
}

function showMessage({ icon = "info", title = "Notice", text = "" }) {
    if (hasSwal()) {
        return Swal.fire({
            icon,
            title,
            text,
            confirmButtonColor: "#0d6efd",
            customClass: { popup: "liveshare-swal-popup" },
        });
    }
    if (icon === "error") {
        alert(`${title}: ${text}`);
    } else {
        alert(text || title);
    }
    return Promise.resolve();
}

function showError(text, title = "Error") {
    return showMessage({ icon: "error", title, text });
}

function showSuccess(text, title = "Success") {
    return showMessage({ icon: "success", title, text });
}

function showInfo(text, title = "Notice") {
    return showMessage({ icon: "info", title, text });
}

async function showConfirm({ title = "Are you sure?", text = "", confirmText = "Confirm", cancelText = "Cancel", icon = "question" } = {}) {
    if (hasSwal()) {
        const result = await Swal.fire({
            icon,
            title,
            text,
            showCancelButton: true,
            confirmButtonText: confirmText,
            cancelButtonText: cancelText,
            confirmButtonColor: "#0d6efd",
            cancelButtonColor: "#64748b",
        });
        return result.isConfirmed;
    }
    return confirm(text || title);
}

function getStoredShareLinks() {
    try {
        const raw = localStorage.getItem(CREATED_LINKS_STORAGE_KEY);
        const parsed = raw ? JSON.parse(raw) : [];
        if (!Array.isArray(parsed)) return [];
        return parsed.filter((item) => item && item.token && item.url);
    } catch (err) {
        console.error("Failed to read stored share links", err);
        return [];
    }
}

function saveStoredShareLink(linkData) {
    if (!linkData || !linkData.token || !linkData.url) return;
    const links = getStoredShareLinks().filter((item) => item.token !== linkData.token);
    links.unshift({
        token: linkData.token,
        url: linkData.url,
        can_edit: !!linkData.can_edit,
        has_password: !!linkData.has_password,
        created_at: Date.now(),
    });
    localStorage.setItem(CREATED_LINKS_STORAGE_KEY, JSON.stringify(links.slice(0, 20)));
}

function removeStoredShareLink(token) {
    if (!token) return;
    const filtered = getStoredShareLinks().filter((item) => item.token !== token);
    localStorage.setItem(CREATED_LINKS_STORAGE_KEY, JSON.stringify(filtered));
}

function parseShareToken(inputValue) {
    const value = String(inputValue || "").trim();
    if (!value) return "";

    if (value.includes("/share/")) {
        try {
            const asUrl = new URL(value, window.location.origin);
            const match = asUrl.pathname.match(/\/share\/([^/]+)/);
            if (match && match[1]) return match[1];
        } catch (err) {
            const match = value.match(/\/share\/([^/?#]+)/);
            if (match && match[1]) return match[1];
        }
    }
    return value;
}

function escapeHtml(value) {
    return String(value || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

async function copyToClipboard(text) {
    try {
        await navigator.clipboard.writeText(String(text || ""));
        return true;
    } catch (err) {
        console.warn("Clipboard write failed", err);
        return false;
    }
}

async function revokeShareToken(tokenValue) {
    const token = parseShareToken(tokenValue);
    if (!token) {
        await showInfo("Enter a valid share token or full share URL.");
        return;
    }

    try {
        const response = await request(`/share/${encodeURIComponent(token)}/revoke/`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": window.CSRF_TOKEN,
            },
            body: JSON.stringify({}),
        });
        const data = await getJsonOrThrow(response);
        if (data.error) {
            await showError(data.error);
            return;
        }
        removeStoredShareLink(token);
        await showSuccess("Share link revoked successfully.");
    } catch (err) {
        console.error("Revoke failed", err);
        await showError("Failed to revoke share link. Make sure this token was created by you.");
    }
}

function withToken(url) {
    if (!shareToken) return url;
    const sep = url.includes("?") ? "&" : "?";
    return `${url}${sep}token=${encodeURIComponent(shareToken)}`;
}

function request(url, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (shareToken) headers["X-Share-Token"] = shareToken;
    return fetch(withToken(url), { ...options, headers });
}

function getJsonOrThrow(res) {
    if (res.status === 403) throw new Error("Forbidden");
    return res.json();
}

function autoResizeEditor(textarea) {
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${textarea.scrollHeight}px`;
}

function openCellEditor(td) {
    if (!td || !ensureCanEdit()) return;
    if (td.querySelector("textarea.cell-editor")) return;

    const row = Number(td.dataset.row);
    const col = Number(td.dataset.col);
    if (!Number.isInteger(row) || !Number.isInteger(col)) return;

    const displayEl = td.querySelector(".cell-display");
    const currentValue = displayEl ? displayEl.innerText : "";
    const textarea = document.createElement("textarea");
    textarea.className = "cell-editor";
    textarea.dataset.row = String(row);
    textarea.dataset.col = String(col);
    textarea.value = currentValue;
    textarea.addEventListener("input", () => autoResizeEditor(textarea));
    textarea.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            textarea.blur();
        }
    });
    textarea.addEventListener("blur", () => {
        const value = textarea.value || "";
        if (displayEl) {
            displayEl.innerText = value;
            displayEl.style.display = "";
        }
        textarea.remove();
    });

    if (displayEl) {
        displayEl.style.display = "none";
    }
    td.appendChild(textarea);
    autoResizeEditor(textarea);
    textarea.focus();
}

function socketReady() {
    return socket && socket.readyState === WebSocket.OPEN;
}

function clearSocketReconnectTimer() {
    if (!socketReconnectTimer) return;
    clearTimeout(socketReconnectTimer);
    socketReconnectTimer = null;
}

function setConnectionBadge(state) {
    const badge = document.querySelector(".badge-live");
    if (!badge) return;

    let label = "Live";
    if (state === "connecting") label = "Connecting...";
    if (state === "reconnecting") label = "Reconnecting...";
    if (state === "offline") label = "Offline";

    badge.innerHTML = `<span class="live-dot"></span> ${label}`;
    const dot = badge.querySelector(".live-dot");
    if (dot) {
        dot.style.opacity = state === "live" ? "1" : "0.45";
    }
}

function scheduleSocketReconnect(sheetId) {
    if (suppressSocketReconnect || !sheetId || socketReconnectTimer || activeSheet !== sheetId) return;

    socketReconnectAttempts += 1;
    const delayMs = Math.min(1000 * (2 ** Math.max(0, socketReconnectAttempts - 1)), 15000);
    socketReconnectTimer = setTimeout(() => {
        socketReconnectTimer = null;
        if (suppressSocketReconnect || activeSheet !== sheetId) return;
        connectSocket(sheetId);
    }, delayMs);
}

function clearImportProgressTimer() {
    if (!importProgressTimer) return;
    clearInterval(importProgressTimer);
    importProgressTimer = null;
}

function _connectSocketInternal(sheetId) {
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";

    clearSocketReconnectTimer();
    setConnectionBadge("connecting");
    currentConnectionId = Date.now();
    const connectionId = currentConnectionId;

    const tokenPart = shareToken ? `?token=${encodeURIComponent(shareToken)}` : "";
    const ws = new WebSocket(`${protocol}://${window.location.host}/ws/liveshare/${sheetId}/${tokenPart}`);
    socket = ws;
    ws._connectionId = connectionId;
    window.socket = socket;

    ws.onopen = () => {
        if (ws._connectionId !== currentConnectionId) return;
        window._connectingSocketFor = null;
        socketReconnectAttempts = 0;
        clearSocketReconnectTimer();
        setConnectionBadge("live");
        if (!IS_LOADING) {
            loadSheet();
        }
        console.log("Liveshare socket connected");
    };
    ws.onclose = (event) => {
        if (window._connectingSocketFor === sheetId) {
            window._connectingSocketFor = null;
        }
        console.log("Liveshare socket closed");
        if (event.code === 4403 || event.code === 4404) return;
        if (suppressSocketReconnect || activeSheet !== sheetId) return;
        if (ws._connectionId !== currentConnectionId) return;
        setConnectionBadge("reconnecting");
        scheduleSocketReconnect(sheetId);
    };
    ws.onerror = (err) => {
        if (window._connectingSocketFor === sheetId) {
            window._connectingSocketFor = null;
        }
        console.error("Liveshare socket error", err);
    };
    ws.onmessage = (event) => {
        if (ws._connectionId !== currentConnectionId) {
            return;
        }
        handleSocketMessage(event);
    };
}

function connectSocket(sheetId) {
    if (!sheetId) return;
    if (window._connectingSocketFor === sheetId) {
        console.warn("Prevent duplicate socket connection");
        return;
    }
    window._connectingSocketFor = sheetId;
    flushAllPendingSaves();
    if (socket) {
        try {
            socket.close(1000, "Switching sheet");
        } catch (e) {}
        socket = null;
        window.socket = socket;

        setTimeout(() => {
            if (window.activeSheet !== sheetId || socket) {
                if (window._connectingSocketFor === sheetId && window.activeSheet !== sheetId) {
                    window._connectingSocketFor = null;
                }
                return;
            }
            _connectSocketInternal(sheetId);
        }, 50);

        return;
    }

    if (!socket) {
        _connectSocketInternal(sheetId);
    }
}

function patchDOMRowAdded() {
    if (virtualState.enabled || activeFilterQuery) return false;
    const body = document.getElementById("sheetBody");
    if (!body) return false;

    try {
        const currentRows = body.querySelectorAll("tr").length;
        const newRowIndex = currentRows;

        const tr = document.createElement("tr");
        const sheetState = getActiveSheetState();
        const colCount = sheetState.colCount || document.querySelectorAll("#headerRow th").length;
        sheetState.rowCount = Math.max(Number(sheetState.rowCount || 0) + 1, newRowIndex + 1);

        for (let c = 0; c < colCount; c++) {
            const meta = (sheetState.columns || {})[c] || {};
            const td = document.createElement("td");
            td.dataset.row = newRowIndex;
            td.dataset.col = c;

            // Render plain text input for all columns (no selects)
            td.contentEditable = "false";
            const displayEl = document.createElement("div");
            displayEl.className = "cell-display";
            displayEl.innerText = "";
            if (meta.field_type === "number") {
                td.dataset.fieldType = "number";
            }
            td.appendChild(displayEl);

            const key = `${newRowIndex}:${c}`;
            const existingCell = sheetState.cells.get(key);
            if (!existingCell) {
                sheetState.cells.set(key, { value: "", style: {}, updated_at: null });
            } else {
                displayEl.innerText = existingCell.value || "";
            }
            tr.appendChild(td);
        }

        const bugCell = sheetState.cells.get(`${newRowIndex}:0`);
        if (bugCell && bugCell.value) {
            const firstCell = tr.querySelector('td[data-col="0"]') || tr.querySelector("td");
            if (firstCell) {
                const displayEl = firstCell.querySelector(".cell-display");
                if (displayEl) {
                    displayEl.innerText = bugCell.value;
                } else {
                    firstCell.innerText = bugCell.value;
                }
            }
        }

        body.appendChild(tr);
        attachSheetDelegatedListeners();
        return true;
    } catch (err) {
        console.error("patchDOMRowAdded failed:", err);
        return false;
    }
}

function patchDOMRowDeleted() {
    if (virtualState.enabled || activeFilterQuery) return false;
    const body = document.getElementById("sheetBody");
    if (!body) return false;

    try {
        const rows = body.querySelectorAll("tr");
        if (rows.length === 0) return false;

        const removedRow = rows.length - 1;
        rows[rows.length - 1].remove();

        const sheetState = getActiveSheetState();
        sheetState.rowCount = Math.max(0, Number(sheetState.rowCount || rows.length) - 1);
        for (const key of Array.from(sheetState.cells.keys())) {
            if (key.startsWith(`${removedRow}:`)) {
                sheetState.cells.delete(key);
            }
        }
        return true;
    } catch (err) {
        console.error("patchDOMRowDeleted failed:", err);
        return false;
    }
}

function updateRowNumbers() {
    document.querySelectorAll("#sheetBody tr").forEach((tr, i) => {

        const cells = tr.querySelectorAll("td");

        // IMPORTANT: skip first column (Bug ID)
        for (let col = 1; col < cells.length; col++) {
            const cell = cells[col];
            const input = cell.querySelector("input");

            if (input && input.dataset.type === "row-index") {
                input.value = i + 1;
            }
        }
    });
}

function handleSocketMessage(event) {
    let data = null;
    try {
        data = JSON.parse(event.data);
    } catch (err) {
        console.error("Invalid socket event", err);
        return;
    }

    try {
        if (!window.activeSheet || data.sheet_id !== window.activeSheet) {
            return;
        }

        if (data.type === "access_mode") {
            currentCanEdit = !!data.can_edit;
            applyPermissionState();
            return;
        }

        if (data.type === "permission_denied") {
            currentCanEdit = false;
            applyPermissionState();
            toast(data.message || "View-only mode");
            return;
        }

        if (data.type === "online_users") {
            const text = (data.users || []).length ? data.users.join(", ") : "-";
            const el = document.getElementById("onlineUsers");
            if (el) el.innerText = `Online: ${text}`;
            return;
        }

    if (data.type === "cell_updated") {
        const row = Number(data.row);
        const col = Number(data.col);
        const incomingValue = data.value === null || data.value === undefined ? "" : String(data.value);

        // Update state simply (no status-specific filtering)
        try {
            const key = `${row}:${col}`;
            const incomingUpdatedAt = data.updated_at || null;
            const prev = getActiveSheetState().cells.get(key) || { value: "", style: {}, updated_at: null };
            let finalUpdatedAt = incomingUpdatedAt;
            if (prev.updated_at && incomingUpdatedAt) {
                const incomingTime = Date.parse(incomingUpdatedAt);
                const existingTime = Date.parse(prev.updated_at);
                if (!isNaN(incomingTime) && !isNaN(existingTime)) {
                    if (incomingTime < existingTime) {
                        console.warn("Ignored stale update", {
                            row,
                            col,
                            incoming: incomingUpdatedAt,
                            existing: prev.updated_at,
                        });
                        return;
                    }
                } else {
                    console.warn("Invalid timestamp detected, allowing update");
                }
            }
            getActiveSheetState().cells.set(key, {
                value: incomingValue,
                style: prev.style || {},
                updated_at: finalUpdatedAt,
            });
        } catch (err) {
            console.error("Failed to update sheetState for cell_updated", err);
        }

        if (activeFilterQuery) {
            buildGrid();
            return;
        }

        const td = document.querySelector(`td[data-row="${row}"][data-col="${col}"]`);
        if (!td) return;

        const isEditingThisCell = td.contains(document.activeElement);
        if (!isEditingThisCell) {
            const displayEl = td.querySelector(".cell-display");
            if (displayEl) {
                if (displayEl.innerText !== incomingValue) displayEl.innerText = incomingValue;
            } else if (td.innerText !== incomingValue) {
                td.innerText = incomingValue;
            }
        }
        return;
    }

        if (data.type === "header_updated") {
            const colIndex = Number(data.col);
            const incomingName = data.name || "";

            // Update state first - preserve all column metadata, only update name
            try {
                const sheetState = getActiveSheetState();
                if (!Number.isInteger(colIndex)) return;
                const columns = sheetState.columns || {};
                const existing = columns[colIndex] || {
                    col: colIndex,
                    field_type: "text",
                    options: [],
                };
                columns[colIndex] = {
                    ...existing,
                    col: colIndex,
                    name: incomingName || `Column ${colIndex + 1}`,
                };
                sheetState.columns = columns;
            } catch (err) {
                console.error("Failed to update sheetState for header_updated", err);
            }

            const th = document.querySelector(`th[data-col="${colIndex}"]`);
            if (!th) return;

            const isEditing = (th === document.activeElement);

            if (isEditing) {
                pendingHeaderUpdates[colIndex] = incomingName;
                return;
            }

            if (th.innerText !== incomingName) {
                th.innerText = incomingName;
            }
            return;
        }

        if (data.type === "cell_style_updated") {
            const row = Number(data.row);
            const col = Number(data.col);

            // Update state first
            try {
                const sheetState = getActiveSheetState();
                const key = `${row}:${col}`;
                const prev = sheetState.cells.get(key) || { value: "", style: {}, updated_at: null };
                sheetState.cells.set(key, {
                    value: prev.value || "",
                    style: data.style || {},
                    updated_at: data.updated_at || prev.updated_at || null,
                });
            } catch (err) {
                console.error("Failed to update sheetState for cell_style_updated", err);
            }

            const td = document.querySelector(`td[data-row="${row}"][data-col="${col}"]`);
            if (td) applyCellStyle(td, data.style || {});
            return;
        }

        if (data.type === "row_added") {
            if (!IS_LOADING) {
                const sheetId = activeSheet;
                const sheetState = sheetStates.get(sheetId);
                const newRowIndex = Number(data.row_count) - 1;
                if (!sheetState || !sheetState.cells.has(`${newRowIndex}:0`)) {
                    // Wait briefly for state update (cell_updated)
                    setTimeout(() => {
                        if (activeSheet !== sheetId) return;
                        const latestState = sheetStates.get(sheetId);
                        const bugCell = latestState?.cells.get(`${newRowIndex}:0`);

                        if (bugCell && bugCell.value) {
                            if (!patchDOMRowAdded()) {
                                loadSheet();
                            }
                        } else {
                            loadSheet();
                        }
                    }, 120);
                    return;
                }
                if (!patchDOMRowAdded()) {
                    loadSheet();
                }
            }
            return;
        }

        if (data.type === "row_deleted") {
            if (!IS_LOADING) {
                if (patchDOMRowDeleted()) {
                    updateRowNumbers();
                } else {
                    loadSheet();
                }
            }
            return;
        }

            if (
            data.type === "column_inserted" ||
            data.type === "column_deleted" ||
            data.type === "column_reordered"
        ) {
            console.log(`Column operation (${data.type}) on sheet ${data.sheet_id}, current sheet: ${activeSheet}`);
            if (Number(data.sheet_id) === Number(activeSheet)) {
                startReorderGuard();
                
                // FIX: Completely clear sheet state for this sheet to force fresh load
                clearSheetState(activeSheet);
                
                const reloadPromise = loadSheet();
                if (reloadPromise && typeof reloadPromise.finally === "function") {
                    reloadPromise.finally(() => {
                        clearReorderGuard();
                    });
                } else {
                    clearReorderGuard();
                }
            }
            return;
        }

        if (data.type === "error") {
            if (isColumnReorderInFlight) {
                clearReorderGuard();
            }
            if (data.message && data.message.includes("Stale update")) {
                loadSheet();
                return; // silent recovery (no toast)
            }
            toast(data.message || "Action failed");
            if (data.code === "LOCKED" || (data.message && data.message.includes("locked"))) {
                loadSheet();
            }
        }
    } catch (err) {
        console.error("handleSocketMessage UI update error:", err, data);
    }
}

function sendSocketAction(action, payload, fallbackFn) {
    if (socketReady()) {
        socket.send(JSON.stringify({ action, ...(payload || {}) }));
        return Promise.resolve({ status: "socket" });
    }
    if (typeof fallbackFn === "function") {
        return fallbackFn();
    }
    return Promise.resolve({ status: "noop" });
}
function reorderColumns(fromCol, toCol) {
    if (!Number.isInteger(fromCol) || !Number.isInteger(toCol) || fromCol === toCol) {
        return Promise.resolve();
    }
    if (isColumnReorderInFlight) {
        return Promise.resolve();
    }

    flushAllPendingSaves();
    startReorderGuard();

    return sendSocketAction(
        "reorder_column",
        { from: fromCol, to: toCol, sheet_id: activeSheet },
        () =>
            request("/reorder-column/", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": window.CSRF_TOKEN,
                },
                body: JSON.stringify({
                    sheet_id: activeSheet,
                    from: fromCol,
                    to: toCol,
                }),
            })
            .then((res) => {
                if (!res.ok) {
                    clearReorderGuard();
                    console.error(`Reorder failed: ${res.status}`);
                    toast(`Failed to reorder columns (Error: ${res.status})`);
                    return res;
                }
                // DO NOT reload here - let the WebSocket event handle it
                return res;
            })
            .catch((err) => {
                clearReorderGuard();
                console.error("Reorder column error:", err);
                toast(`Failed to reorder columns: ${err.message}`);
                throw err;
            })
    );
}
function scheduleDebouncedSave(key, callback, delay = 350) {
    const existing = pendingSaves.get(key);
    if (existing) {
        clearTimeout(existing.timerId);
    }

    const timerId = setTimeout(() => {
        const pending = pendingSaves.get(key);
        if (!pending) return;
        pendingSaves.delete(key);
        pending.callback();
    }, delay);

    pendingSaves.set(key, { timerId, callback });
}

function flushDebouncedSave(key, callback) {
    const pending = pendingSaves.get(key);
    if (pending) {
        clearTimeout(pending.timerId);
        pendingSaves.delete(key);
        pending.callback();
        return;
    }
    callback();
}

function normalizeHeaderText(raw) {
    const normalized = String(raw || "").replace(/\s+/g, " ").trim();
    return normalized;
}

function normalizeCellText(raw) {
    return String(raw || "").replace(/\r?\n/g, " ");
}

function flushAllPendingSaves() {
    const callbacks = Array.from(pendingSaves.values()).map((item) => item.callback);
    pendingSaves.forEach((item) => clearTimeout(item.timerId));
    pendingSaves.clear();

    callbacks.forEach((callback) => {
        try {
            callback();
        } catch (err) {
            console.error("Failed to flush pending save", err);
        }
    });
}

window.flushAllPendingSaves = flushAllPendingSaves;

function clearReorderGuard() {
    if (reorderGuardTimer) {
        clearTimeout(reorderGuardTimer);
        reorderGuardTimer = null;
    }
    isColumnReorderInFlight = false;
}

function startReorderGuard() {
    clearReorderGuard();
    isColumnReorderInFlight = true;
    reorderGuardTimer = setTimeout(() => {
        isColumnReorderInFlight = false;
        reorderGuardTimer = null;
    }, REORDER_GUARD_TIMEOUT_MS);
}

let hasInstalledFocusScrollGuard = false;
let hasInstalledWorkbookShareToggleListener = false;
function installEditableFocusScrollGuard() {
    if (hasInstalledFocusScrollGuard) return;

    document.addEventListener("focusin", (event) => {
        const target = event.target;
        if (!(target instanceof HTMLElement)) return;
        if (target.contentEditable !== "true") return;

        const sheetScroll = document.querySelector(".sheet-scroll");
        if (!sheetScroll || !sheetScroll.contains(target)) return;

        const prevTop = sheetScroll.scrollTop;
        const prevLeft = sheetScroll.scrollLeft;
        requestAnimationFrame(() => {
            if (document.activeElement === target && sheetScroll.contains(target)) {
                sheetScroll.scrollTop = prevTop;
                sheetScroll.scrollLeft = prevLeft;
            }
        });
    }, true);

    hasInstalledFocusScrollGuard = true;
}

function selectWorkbookSheetsForShare({ clearWhenUnchecked = false } = {}) {
    const shareWorkbookToggle = document.getElementById("shareWorkbookToggle");
    if (!shareWorkbookToggle) return;

    const shouldSelect = !!shareWorkbookToggle.checked;
    if (!shouldSelect && !clearWhenUnchecked) return;

    const activeFileBtn = document.querySelector(".file-tabs .file-btn.active");
    const workbookId = String(activeFileBtn?.dataset.workbookId || activeWorkbookId || "");

    document.querySelectorAll(".sheet-tabs .sheet-btn").forEach((btn) => {
        const checkboxWrap = btn.previousElementSibling;
        if (!checkboxWrap || checkboxWrap.tagName !== "LABEL") return;
        const checkbox = checkboxWrap.querySelector(".share-sheet-checkbox");
        if (!checkbox) return;

        if (!shouldSelect || !workbookId) {
            checkbox.checked = false;
            return;
        }

        const matchesWorkbook = String(btn.dataset.workbookId || "") === workbookId;
        checkbox.checked = !!matchesWorkbook;
    });
}

function installWorkbookShareToggleListener() {
    if (hasInstalledWorkbookShareToggleListener) return;

    document.addEventListener("change", (event) => {
        const target = event.target;
        if (!(target instanceof HTMLElement)) return;
        if (target.id !== "shareWorkbookToggle") return;
        selectWorkbookSheetsForShare({ clearWhenUnchecked: true });
    }, true);

    hasInstalledWorkbookShareToggleListener = true;
}

function init(sheetId) {
    activeSheet = sheetId;
    window.activeSheet = sheetId;
    connectSocket(activeSheet);
    loadSheet();

    const fontFamily = document.getElementById("fontFamily");
    const fontSize = document.getElementById("fontSize");

    if (fontFamily) {
        fontFamily.addEventListener("change", (e) => setFontFamily(e.target.value));
    }
    if (fontSize) {
        fontSize.addEventListener("change", (e) => setFontSize(e.target.value));
    }

    installEditableFocusScrollGuard();
    installWorkbookShareToggleListener();
}

function ensureCanEdit() {
    if (currentCanEdit) return true;
    showInfo("You have view-only access for this sheet.");
    return false;
}

function applyPermissionState() {
    document.querySelectorAll('[data-requires-edit="1"]').forEach((el) => {
        el.disabled = !currentCanEdit;
    });

    document.querySelectorAll("#headerRow th").forEach((th) => {
        th.contentEditable = currentCanEdit ? "true" : "false";
    });

    document.querySelectorAll("#sheetBody td").forEach((td) => {
        const select = td.querySelector("select");
        if (select) {
            select.disabled = !currentCanEdit;
        } else {
            td.contentEditable = currentCanEdit ? "true" : "false";
        }
    });

    const hint = document.getElementById("shareHint");
    if (hint) {
        if (currentCanEdit) {
            hint.innerText = activeWorkbookId ? "You can share selected sheets or full workbook." : "";
        } else {
            hint.innerText = "View-only access";
        }
    }
}

function rowMatchesFilter(sheetState, rowIndex, colCount, normalizedQuery) {
    if (!normalizedQuery) return true;
    for (let c = 0; c < colCount; c++) {
        const key = `${rowIndex}:${c}`;
        const rawValue = sheetState.cells.get(key)?.value;
        const value = rawValue === null || rawValue === undefined ? "" : String(rawValue);
        if (value.toLowerCase().includes(normalizedQuery)) {
            return true;
        }
    }
    return false;
}

function buildGrid() {
    const body = document.getElementById("sheetBody");
    const headerRow = document.getElementById("headerRow");
    if (!body || !headerRow) return;

    if (virtualState.container && virtualState.scrollHandler) {
        virtualState.container.removeEventListener("scroll", virtualState.scrollHandler);
    }
    virtualState.scrollHandler = null;
    virtualState.enabled = false;
    virtualState.rowHeight = null;
    virtualState.lastStart = -1;
    virtualState.lastEnd = -1;
    virtualState.topSpacer = null;
    virtualState.bottomSpacer = null;

    const sheetState = getActiveSheetState();

    // sheetState is the source of truth
    const rowCount = (Number.isInteger(sheetState.rowCount) && sheetState.rowCount > 0)
        ? sheetState.rowCount
        : DEFAULT_ROWS;
    const colCount = (Number.isInteger(sheetState.colCount) && sheetState.colCount > 0)
        ? sheetState.colCount
        : DEFAULT_COLS;
    const colsMeta = sheetState.columns || {};
    const normalizedFilter = String(activeFilterQuery || "").toLowerCase().trim();

    // Clear header and prepare body
    headerRow.innerHTML = "";
    // Ensure a scroll container wrapping the table exists for virtualization
    try {
        const tableEl = body.closest("table");
        if (tableEl) {
            const parent = tableEl.parentElement;
            if (!parent || !parent.classList.contains("sheet-scroll")) {
                const wrapper = document.createElement("div");
                wrapper.className = "sheet-scroll";
                // Preserve layout by copying parent's sizing styles if present
                if (parent) parent.replaceChild(wrapper, tableEl);
                wrapper.appendChild(tableEl);
                virtualState.container = wrapper;
            } else {
                virtualState.container = tableEl.parentElement;
            }
        }
    } catch (err) {
        console.warn("Could not ensure scroll wrapper:", err);
        virtualState.container = document.querySelector(".sheet-scroll") || null;
    }

    function createCellElement(rowIndex, colIndex) {
        const meta = colsMeta[colIndex] || {};
        const td = document.createElement("td");
        td.dataset.row = rowIndex;
        td.dataset.col = colIndex;

        const key = `${rowIndex}:${colIndex}`;
        const cellData = sheetState.cells.get(key) || { value: "", style: {}, updated_at: null };
        td.contentEditable = "false";
        const displayEl = document.createElement("div");
        displayEl.className = "cell-display";
        displayEl.innerText = cellData.value || "";
        if (meta.field_type === "number") {
            td.dataset.fieldType = "number";
        }
        td.appendChild(displayEl);

        applyCellStyle(td, cellData.style || {});
        return td;
    }

    function createRowElement(rowIndex) {
        const tr = document.createElement("tr");
        for (let c = 0; c < colCount; c++) {
            tr.appendChild(createCellElement(rowIndex, c));
        }
        return tr;
    }

    function renderFullGrid() {
        body.innerHTML = "";
        for (let r = 0; r < rowCount; r++) {
            if (!rowMatchesFilter(sheetState, r, colCount, normalizedFilter)) continue;
            body.appendChild(createRowElement(r));
        }
    }

    // Build header cells
    for (let c = 0; c < colCount; c++) {
        const meta = colsMeta[c] || {};
        const th = document.createElement("th");
        th.dataset.col = c;
        th.innerText = (meta.name ?? `Column ${c + 1}`);
        th.contentEditable = currentCanEdit ? "true" : "false";

        if (currentCanEdit) {
            th.draggable = true;

            th.addEventListener("dragstart", (e) => {
                dragFromCol = c;
                isHeaderDragActive = true;
                if (e.dataTransfer) {
                    e.dataTransfer.effectAllowed = "move";
                    e.dataTransfer.setData("application/x-liveshare-col", String(c));
                    e.dataTransfer.setData("text/plain", String(c));
                }
            });
            th.addEventListener("dragend", () => {
                dragFromCol = null;
                isHeaderDragActive = false;
            });
            th.addEventListener("dragover", (e) => {
                const hasColumnDrag = dragFromCol !== null
                    || Array.from(e.dataTransfer?.types || []).includes("application/x-liveshare-col");
                if (!hasColumnDrag) return;
                e.preventDefault();
                if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
            });
            th.addEventListener("drop", (e) => {
                e.preventDefault();
                e.stopPropagation();
                if (!ensureCanEdit()) return;

                const transferValue = Number.parseInt(e.dataTransfer?.getData("application/x-liveshare-col") || "", 10);
                const fromCol = Number.isInteger(transferValue) ? transferValue : dragFromCol;
                const dragToCol = c;
                if (fromCol === null || fromCol === dragToCol) {
                    dragFromCol = null;
                    isHeaderDragActive = false;
                    return;
                }

                reorderColumns(fromCol, dragToCol);
                dragFromCol = null;
                isHeaderDragActive = false;
            });
        }

        headerRow.appendChild(th);
    }

    // Virtualization: only rows (columns are not virtualized)
    const enableVirtual = !normalizedFilter && rowCount > 250 && virtualState.container;
    if (!enableVirtual) {
        renderFullGrid();
    } else {
        // Enable virtualization and render visible window with spacers
        virtualState.enabled = true;
        const container = virtualState.container;

        const fallbackToFullRender = () => {
            if (container && virtualState.scrollHandler) {
                container.removeEventListener("scroll", virtualState.scrollHandler);
                virtualState.scrollHandler = null;
            }
            virtualState.enabled = false;
            virtualState.topSpacer = null;
            virtualState.bottomSpacer = null;
            virtualState.lastStart = -1;
            virtualState.lastEnd = -1;
            renderFullGrid();
        };

        // Rendering helpers
        function measureRowHeight() {
            if (virtualState.rowHeight) return virtualState.rowHeight;
            // Create a single temporary row to measure
            const tempTr = createRowElement(0);
            tempTr.style.visibility = "hidden";
            body.appendChild(tempTr);
            const h = tempTr.offsetHeight || Math.max(20, Math.round((virtualState.rowHeight || 24)));
            tempTr.remove();
            virtualState.rowHeight = h || 24;
            return virtualState.rowHeight;
        }

        function createSpacer(heightPx, isTop) {
            const tr = document.createElement("tr");
            tr.className = isTop ? "vs-spacer-top" : "vs-spacer-bottom";
            const td = document.createElement("td");
            td.colSpan = colCount || 1;
            td.style.height = `${heightPx}px`;
            td.style.lineHeight = "0";
            td.style.padding = "0";
            td.style.border = "none";
            tr.appendChild(td);
            return tr;
        }

        function renderVirtualRows(startIndex, endIndex) {
            try {
                // Basic validation
                startIndex = Math.max(0, startIndex);
                endIndex = Math.min(rowCount - 1, Math.max(startIndex, endIndex));

                // Create spacers if missing
                if (!virtualState.topSpacer || !virtualState.bottomSpacer) {
                    body.innerHTML = "";
                    virtualState.topSpacer = createSpacer(0, true);
                    virtualState.bottomSpacer = createSpacer(0, false);
                    body.appendChild(virtualState.topSpacer);
                    body.appendChild(virtualState.bottomSpacer);
                }

                // Remove any existing rendered rows between spacers
                // Keep only first and last child (spacers) temporarily, but we will re-insert
                // Remove nodes between index 1 and length-2
                while (body.children.length > 2) {
                    body.removeChild(body.children[1]);
                }

                // Append visible rows
                for (let r = startIndex; r <= endIndex; r++) {
                    const tr = createRowElement(r);
                    // Insert before bottom spacer
                    body.insertBefore(tr, virtualState.bottomSpacer);
                }

                // Update spacer heights
                const topH = startIndex * virtualState.rowHeight;
                const bottomH = Math.max(0, (rowCount - 1 - endIndex) * virtualState.rowHeight);
                virtualState.topSpacer.firstChild.style.height = `${topH}px`;
                virtualState.bottomSpacer.firstChild.style.height = `${bottomH}px`;

                virtualState.lastStart = startIndex;
                virtualState.lastEnd = endIndex;
            } catch (err) {
                console.error("renderVirtualRows failed, falling back:", err);
                fallbackToFullRender();
            }
        }

        const onVirtualScroll = () => {
            try {
                const sc = virtualState.container;
                if (!sc || !virtualState.rowHeight) return;
                const scrollTop = sc.scrollTop;
                const visibleCount = Math.ceil(sc.clientHeight / virtualState.rowHeight) || 1;
                let start = Math.floor(scrollTop / virtualState.rowHeight);
                let end = start + visibleCount - 1;
                start = Math.max(0, start - virtualState.buffer);
                end = Math.min(rowCount - 1, end + virtualState.buffer);
                if (start !== virtualState.lastStart || end !== virtualState.lastEnd) {
                    renderVirtualRows(start, end);
                }
            } catch (err) {
                console.error("Virtual scroll handler failed", err);
            }
        };
        virtualState.scrollHandler = onVirtualScroll;
        container.addEventListener("scroll", onVirtualScroll);

        // Ensure rowHeight measured
        measureRowHeight();

        // Initial visible window
        try {
            const sc = virtualState.container;
            const visibleCount = Math.ceil((sc && sc.clientHeight) ? sc.clientHeight / virtualState.rowHeight : 10);
            const start = 0;
            const end = Math.min(rowCount - 1, start + visibleCount + virtualState.buffer);
            renderVirtualRows(Math.max(0, start - virtualState.buffer), end);
        } catch (err) {
            console.error("Initial virtual render failed, falling back:", err);
            fallbackToFullRender();
        }
    }

    attachSheetDelegatedListeners();
    attachHeaderDelegatedListeners();
    applyPermissionState();
}

function attachHeaderDelegatedListeners() {
    const headerRow = document.getElementById("headerRow");
    if (!headerRow) return;

    // Remove old listeners if any
    headerRow.removeEventListener("click", headerClickHandler);
    headerRow.removeEventListener("input", headerInputHandler);
    headerRow.removeEventListener("blur", headerBlurHandler, true);
    headerRow.removeEventListener("keydown", headerKeydownHandler);

    // Attach new delegated listeners
    headerRow.addEventListener("click", headerClickHandler);
    headerRow.addEventListener("input", headerInputHandler);
    headerRow.addEventListener("blur", headerBlurHandler, true);
    headerRow.addEventListener("keydown", headerKeydownHandler);
}

function headerClickHandler(e) {
    const th = e.target.closest("th");
    if (!th) return;

    document.querySelectorAll("#headerRow th").forEach((h) => h.classList.remove("active-col"));
    th.classList.add("active-col");
    selectedColumnIndex = Number(th.dataset.col);
}

function headerInputHandler(e) {
    const th = e.target.closest("th");
    if (!th) return;
    activeHeaderEdit = Number(th.dataset.col);
    // Create a synthetic event with proper currentTarget for queueHeaderSave
    const syntheticEvent = { ...e, currentTarget: th, target: th };
    queueHeaderSave(syntheticEvent);
}

function headerBlurHandler(e) {
    const th = e.target.closest("th");
    if (!th) return;
    activeHeaderEdit = null;
    const syntheticEvent = { ...e, currentTarget: th, target: th };
    queueHeaderSave(syntheticEvent);

    const colIndex = Number(th.dataset.col);
    if (Object.prototype.hasOwnProperty.call(pendingHeaderUpdates, colIndex)) {
        const latest = pendingHeaderUpdates[colIndex];

        if (th.innerText !== latest) {
            th.innerText = latest;
        }

        delete pendingHeaderUpdates[colIndex];
    }
}

function headerKeydownHandler(e) {
    const th = e.target.closest("th");
    if (!th || e.key !== "Enter") return;
    e.preventDefault();
    th.blur();
}

function attachSheetDelegatedListeners() {
    const body = document.getElementById("sheetBody");
    if (!body) return;

    // Remove old listeners if any
    body.removeEventListener("click", sheetClickHandler);
    body.removeEventListener("input", sheetInputHandler);
    body.removeEventListener("blur", sheetBlurHandler, true);
    body.removeEventListener("keydown", sheetKeydownHandler);
    body.removeEventListener("change", sheetChangeHandler);
    body.removeEventListener("dragover", sheetDragOverHandler);
    body.removeEventListener("drop", sheetDropHandler);

    // Attach new delegated listeners
    body.addEventListener("click", sheetClickHandler);
    body.addEventListener("input", sheetInputHandler);
    body.addEventListener("blur", sheetBlurHandler, true);
    body.addEventListener("keydown", sheetKeydownHandler);
    body.addEventListener("change", sheetChangeHandler);
    body.addEventListener("dragover", sheetDragOverHandler);
    body.addEventListener("drop", sheetDropHandler);
}

function sheetClickHandler(e) {
    const td = e.target.closest("td");
    if (!td) return;

    document.querySelectorAll("td").forEach((cell) => cell.classList.remove("active-cell"));
    td.classList.add("active-cell");
    selectedCell = td;

    if (!currentCanEdit) return;
    if (td.querySelector("textarea.cell-editor")) return;

    const displayEl = td.querySelector(".cell-display");
    if (displayEl && (e.target === td || displayEl.contains(e.target) || e.target === displayEl)) {
        openCellEditor(td);
    }
}

function sheetInputHandler(e) {
    const td = e.target.closest("td");
    if (!td) return;
    // Handle number field validation (support textarea editor)
    const editorEl = e.target.closest("textarea.cell-editor") || td.querySelector("textarea.cell-editor");
    if (td.dataset.fieldType === "number") {
        if (editorEl) {
            editorEl.value = editorEl.value.replace(/[^0-9]/g, "");
        } else {
            td.innerText = td.innerText.replace(/[^0-9]/g, "");
        }
    }

    // Create a synthetic event with proper currentTarget for queueCellSave
    const syntheticEvent = { ...e, currentTarget: td, target: td };
    queueCellSave(syntheticEvent);
}

function sheetBlurHandler(e) {
    const td = e.target.closest("td");
    if (!td) return;

    const textarea = td.querySelector("textarea.cell-editor");
    if (textarea && e.target === textarea) {
        const value = textarea.value || "";
        const displayEl = td.querySelector(".cell-display");
        if (displayEl) {
            displayEl.innerText = value;
            displayEl.style.display = "";
        }
        textarea.remove();
    }

    const syntheticEvent = { ...e, currentTarget: td, target: td };
    queueCellSave(syntheticEvent);
}

function sheetKeydownHandler(e) {
    const td = e.target.closest("td");
    if (!td || e.key !== "Enter") return;
    e.preventDefault();
    td.blur();
}

function sheetChangeHandler(e) {
    // No-op: dropdowns have been removed. Keep handler present but inert.
    return;
}

function sheetDragOverHandler(e) {
    if (dragFromCol === null) return;
    const td = e.target.closest("td");
    if (!td) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
}

function sheetDropHandler(e) {
    if (dragFromCol === null) return;

    const td = e.target.closest("td");
    if (!td || td.dataset.col === undefined) {
        dragFromCol = null;
        isHeaderDragActive = false;
        return;
    }

    e.preventDefault();
    e.stopPropagation();

    if (!ensureCanEdit()) {
        dragFromCol = null;
        isHeaderDragActive = false;
        return;
    }

    const dragToCol = Number(td.dataset.col);
    if (!Number.isInteger(dragToCol) || dragFromCol === dragToCol) {
        dragFromCol = null;
        isHeaderDragActive = false;
        return;
    }

    reorderColumns(dragFromCol, dragToCol);
    dragFromCol = null;
    isHeaderDragActive = false;
}

function queueHeaderSave(e) {
    if (!ensureCanEdit()) return;
    if (IS_LOADING || isHeaderDragActive || isColumnReorderInFlight) return;
    const th = e.currentTarget || e.target?.closest("th");
    if (!th || th.dataset.col === undefined) return;

    const col = Number(th.dataset.col);
    if (!Number.isInteger(col)) return;

    const saveHeader = () => {
        const name = normalizeHeaderText(th.innerText || "");
        if (th.innerText !== name) th.innerText = name;

        sendSocketAction(
            "save_header",
            { sheet_id: activeSheet, col, name },
            () =>
                request("/save-header/", {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRFToken": window.CSRF_TOKEN,
                        "X-Share-Token": shareToken,
                    },
                    body: JSON.stringify({
                        sheet_id: activeSheet,
                        col,
                        name,
                    }),
                }).then((res) => {
                    if (!res.ok) {
                        console.error(`Save header failed: ${res.status}`);
                        toast(`Failed to save column header (Error: ${res.status})`);
                    }
                    return res;
                }).catch((err) => {
                    console.error("Save header error:", err);
                    toast(`Failed to save column header: ${err.message}`);
                })
        );
    };

    const key = `header:${col}`;
    if (e.type === "blur") {
        flushDebouncedSave(key, saveHeader);
        return;
    }
    scheduleDebouncedSave(key, saveHeader, 300);
}

function queueCellSave(e) {
    if (!currentCanEdit || IS_LOADING) return;
    const isBlur = e.type === "blur";
    const td = e.currentTarget || e.target?.closest("td");
    if (!td || td.dataset.row === undefined || td.dataset.col === undefined) return;

    const row = Number(td.dataset.row);
    const col = Number(td.dataset.col);
    if (!Number.isInteger(row) || !Number.isInteger(col)) return;

    const saveCurrentCell = () => {
        // Prefer textarea value if an editor exists, otherwise use cell display text
        const editorEl = td.querySelector("textarea.cell-editor");
        const raw = editorEl ? editorEl.value : td.querySelector(".cell-display")?.innerText || td.innerText;
        const value = normalizeCellText(raw || "");
        if (isBlur) {
            if (editorEl) {
                editorEl.value = value;
            } else if (td.innerText !== value) {
                const displayEl = td.querySelector(".cell-display");
                if (displayEl) displayEl.innerText = value;
                else td.innerText = value;
            }
        }
        saveCell(row, col, value);
    };

    const key = `cell:${row}:${col}`;
    if (isBlur) {
        flushDebouncedSave(key, saveCurrentCell);
        return;
    }
    scheduleDebouncedSave(key, saveCurrentCell, 300);
}

function loadSheet() {
    if (!activeSheet) return Promise.resolve();

    const sheetId = activeSheet;
    const requestSeq = ++loadSheetRequestSeq;
    clearSheetState(sheetId);

    IS_LOADING = true;
    showLoader();
    disableUI(true);

    return request(`/load-sheet/${sheetId}/`)
        .then(getJsonOrThrow)
        .then((data) => {
            if (requestSeq !== loadSheetRequestSeq || sheetId !== activeSheet) return;

            currentCanEdit = data.can_edit !== false;
            activeWorkbookId = data.workbook_id || null;

            // Populate sheetState for current sheet
            const sheetState = getSheetState(sheetId);
            sheetState.rowCount = data.row_count || DEFAULT_ROWS;
            sheetState.colCount = data.col_count || DEFAULT_COLS;

            sheetState.columns = {};
            if (Array.isArray(data.columns)) {
                data.columns.forEach((col) => {
                    const index = Number(col.col);
                    if (!Number.isInteger(index)) return;
                    sheetState.columns[index] = {
                        col: index,
                        name: col.name || `Column ${index + 1}`,
                        field_type: col.field_type || "text",
                        options: Array.isArray(col.options) ? col.options : [],
                    };
                });
            }

            const colKeys = Object.keys(sheetState.columns);
            if (colKeys.length !== sheetState.colCount) {
                console.warn("Column metadata mismatch:", {
                    expected: sheetState.colCount,
                    actual: colKeys.length,
                });
            }

            sheetState.cells.clear();
            (data.cells || []).forEach((cell) => {
                const key = `${Number(cell.row)}:${Number(cell.col)}`;
                sheetState.cells.set(key, {
                    value: cell.value || "",
                    style: cell.style || {},
                    updated_at: cell.updated_at || null,
                });
            });

            // Build grid using sheetState
            buildGrid();
        })
        .catch((err) => {
            if (requestSeq !== loadSheetRequestSeq || sheetId !== activeSheet) return;
            console.error("Failed to load sheet", err);
            const errMsg = err.message === "Forbidden" ? "Access denied" : "Failed to load sheet";
            toast(errMsg);
            showError(errMsg, "Load Sheet Error");
        })
        .finally(() => {
            if (requestSeq !== loadSheetRequestSeq || sheetId !== activeSheet) return;
            IS_LOADING = false;
            hideLoader();
            disableUI(false);
            applyPermissionState();
        });
}

function syncActiveFileButtons(workbookId) {
    const normalizedWorkbookId = String(workbookId || "");
    document.querySelectorAll(".file-tabs .file-btn").forEach((btn) => {
        const isActive = normalizedWorkbookId && String(btn.dataset.workbookId || "") === normalizedWorkbookId;
        btn.classList.toggle("active", !!isActive);
    });
}

function updateSheetVisibility() {
    const normalizedWorkbookId = String(activeWorkbookId || "");

    document.querySelectorAll(".sheet-tabs .sheet-btn").forEach((btn) => {
        let visible = true;

        if (!showAllSheets) {
            visible =
                !normalizedWorkbookId ||
                String(btn.dataset.workbookId || "") === normalizedWorkbookId;
        }

        btn.style.display = visible ? "" : "none";

        const checkboxWrap = btn.previousElementSibling;
        if (checkboxWrap && checkboxWrap.tagName === "LABEL" && checkboxWrap.querySelector(".share-sheet-checkbox")) {
            checkboxWrap.style.display = visible ? "" : "none";
            if (!visible) {
                const checkbox = checkboxWrap.querySelector(".share-sheet-checkbox");
                if (checkbox) checkbox.checked = false;
            }
        }
    });
}

function filterSheetTabsByWorkbook(workbookId) {
    activeWorkbookId = String(workbookId || "");
    updateSheetVisibility();
    return Array.from(document.querySelectorAll(".sheet-tabs .sheet-btn"))
        .filter((btn) => btn.style.display !== "none");
}

document.getElementById("showWorkbookOnlyBtn")?.addEventListener("click", () => {
    showAllSheets = false;
    document.querySelectorAll(".toggle-btn").forEach(btn => btn.classList.remove("active"));
    document.getElementById("showAllSheetsBtn").classList.toggle("active", showAllSheets);
    document.getElementById("showWorkbookOnlyBtn").classList.toggle("active", !showAllSheets);
    updateSheetVisibility();
});

document.getElementById("showAllSheetsBtn")?.addEventListener("click", () => {
    showAllSheets = true;
    document.querySelectorAll(".toggle-btn").forEach(btn => btn.classList.remove("active"));
    document.getElementById("showAllSheetsBtn").classList.toggle("active", showAllSheets);
    document.getElementById("showWorkbookOnlyBtn").classList.toggle("active", !showAllSheets);
    updateSheetVisibility();
});

function switchWorkbook(workbookId, btnEl) {
    const normalizedWorkbookId = String(workbookId || "");
    syncActiveFileButtons(normalizedWorkbookId);
    if (btnEl) btnEl.classList.add("active");

    const workbookButtons = filterSheetTabsByWorkbook(normalizedWorkbookId);
    activeWorkbookId = normalizedWorkbookId || null;
    selectWorkbookSheetsForShare();

    if (!workbookButtons.length) {
        return;
    }

    const activeVisibleBtn = workbookButtons.find((btn) => btn.classList.contains("active"));
    if (activeVisibleBtn) {
        return;
    }

    const firstBtn = workbookButtons[0];
    const firstSheetId = Number(firstBtn.dataset.sheetId);
    if (Number.isInteger(firstSheetId)) {
        switchSheet(firstSheetId, firstBtn);
    }
}

function switchSheet(sheetId, btnEl) {
    window.activeSheet = sheetId;
    // Flush any pending saves from previous sheet before switching
    flushAllPendingSaves();
    clearReorderGuard();
    isHeaderDragActive = false;
    
    activeSheet = sheetId;
    selectedColumnIndex = null;
    selectedCell = null;

    document.querySelectorAll(".sheet-tabs .sheet-btn").forEach((b) => b.classList.remove("active"));
    if (btnEl) btnEl.classList.add("active");

    activeWorkbookId = btnEl ? btnEl.dataset.workbookId || null : null;
    syncActiveFileButtons(activeWorkbookId);
    filterSheetTabsByWorkbook(activeWorkbookId);
    connectSocket(activeSheet);
    loadSheet();
}

function saveCell(row, col, value) {
    if (!ensureCanEdit()) return Promise.resolve();
    if (!Number.isInteger(row) || !Number.isInteger(col)) {
        console.warn("Skipping saveCell for invalid row/col", { row, col });
        return Promise.resolve();
    }

    let prevUpdatedAt = null;
    try {
        const sheetState = getActiveSheetState();
        const key = `${row}:${col}`;
        const prev = sheetState.cells.get(key) || { value: "", style: {}, updated_at: null };
        prevUpdatedAt = prev.updated_at || null;
        sheetState.cells.set(key, { value, style: prev.style || {}, updated_at: prevUpdatedAt });
    } catch (err) {
        console.error("Failed to update sheetState before saveCell", err);
    }

    return sendSocketAction(
        "save_cell",
        { row, col, value, sheet_id: activeSheet, updated_at: prevUpdatedAt },
        () =>
            request("/save-cell/", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": window.CSRF_TOKEN,
                    "X-Share-Token": shareToken,
                },
                body: JSON.stringify({ sheet_id: activeSheet, row, col, value, updated_at: prevUpdatedAt }),
            }).then((res) => {
                if (!res.ok) {
                    console.error(`Save cell failed: ${res.status}`);
                    toast(`Failed to save cell (Error: ${res.status})`);
                    return res;
                }
                return res;
            }).catch((err) => {
                console.error("Save cell error:", err);
                toast(`Failed to save cell: ${err.message}`);
                throw err;
            })
    ).catch((err) => {
        console.error("saveCell failed, reloading state", err);
        loadSheet();
        throw err;
    });
}

function addRow() {
    if (!ensureCanEdit()) return;
    sendSocketAction(
        "add_row",
        { sheet_id: activeSheet },
        () =>
            request("/add-row/", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": window.CSRF_TOKEN,
                },
                body: JSON.stringify({ sheet_id: activeSheet }),
            }).then(() => loadSheet())
    );
}

function deleteRow() {
    if (!ensureCanEdit()) return;
    sendSocketAction(
        "delete_row",
        { sheet_id: activeSheet },
        () =>
            request("/delete-row/", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": window.CSRF_TOKEN,
                },
                body: JSON.stringify({ sheet_id: activeSheet }),
            }).then(() => loadSheet())
    );
}

function deleteColumn() {
    if (!ensureCanEdit()) return;
    deleteSelectedColumn();
}

function switchRibbon(tabName, btn) {
    const ribbon = document.querySelector(".excel-ribbon");
    const currentOpen = document.querySelector(".ribbon-tab.show");
    const isCollapsed = !!ribbon?.classList.contains("collapsed");
    const isSameTab = !!currentOpen && currentOpen.id === tabName;

    // Click same active tab again => collapse tools and free space
    if (!isCollapsed && isSameTab) {
        ribbon.classList.add("collapsed");
        return;
    }

    if (ribbon) ribbon.classList.remove("collapsed");

    document.querySelectorAll(".ribbon-tab").forEach((tab) => tab.classList.remove("show"));
    const activeTab = document.getElementById(tabName);
    if (activeTab) activeTab.classList.add("show");

    document.querySelectorAll(".menu-item").forEach((item) => item.classList.remove("active"));
    const trigger = btn || document.querySelector(`.excel-menubar .menu-item[data-tab="${tabName}"]`);
    if (trigger) trigger.classList.add("active");

    calculateAppTopOffset();
}

function applyStatusColor(td, value) {
    try {
        if (!td || !td.classList) return;

        // Remove old status-* classes
        for (const c of Array.from(td.classList)) {
            if (typeof c === "string" && c.startsWith("status-")) {
                td.classList.remove(c);
            }
        }

        // Only allow string values
        if (typeof value !== "string") return;

        const status = value
            .trim()
            .toLowerCase()
            .replace(/\s+/g, "-");

        if (!status) return;

        // Only allow safe characters
        if (!/^[a-z0-9\-]+$/.test(status)) return;

        td.classList.add("status-" + status);
    } catch (err) {
        console.error("applyStatusColor failed:", err);
    }
}

function applyColumnType() {
    if (!ensureCanEdit()) return;
    if (selectedColumnIndex === null) {
        showInfo("Select a column first.");
        return;
    }

    const typeSelect = document.getElementById("columnTypeSelect");
    if (!typeSelect || !typeSelect.value) return;

    request("/save-column-type/", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": window.CSRF_TOKEN,
        },
        body: JSON.stringify({
            sheet_id: activeSheet,
            col: selectedColumnIndex,
            field_type: typeSelect.value,
        }),
    }).then(() => loadSheet());
}

function applyCellStyle(td, style) {
    td._savedStyle = { ...style };

    td.style.color = "";
    td.style.backgroundColor = "";
    td.style.fontWeight = "";
    td.style.fontStyle = "";
    td.style.fontSize = "";
    td.style.fontFamily = "";

    if (style.color) td.style.color = style.color.startsWith("#") ? style.color : `#${style.color.slice(2)}`;
    if (style.backgroundColor) {
        td.style.backgroundColor = style.backgroundColor.startsWith("#")
            ? style.backgroundColor
            : `#${style.backgroundColor.slice(2)}`;
    }
    if (style.fontWeight) td.style.fontWeight = style.fontWeight;
    if (style.fontStyle) td.style.fontStyle = style.fontStyle;
    if (style.fontSize) td.style.fontSize = style.fontSize;
    if (style.fontFamily) td.style.fontFamily = style.fontFamily;
}

function saveCellStyle(td, overrides = {}) {
    if (!ensureCanEdit()) return;

    const prev = td._savedStyle || {};
    const style = {
        fontWeight: overrides.fontWeight ?? prev.fontWeight ?? "",
        fontStyle: overrides.fontStyle ?? prev.fontStyle ?? "",
        fontFamily: overrides.fontFamily ?? prev.fontFamily ?? "",
        fontSize: overrides.fontSize ?? prev.fontSize ?? "",
        color: overrides.color ?? prev.color ?? "",
        backgroundColor: overrides.backgroundColor ?? prev.backgroundColor ?? "",
    };

    td._savedStyle = { ...style };
    try {
        const row = Number(td.dataset.row);
        const col = Number(td.dataset.col);
        if (Number.isInteger(row) && Number.isInteger(col)) {
            const sheetState = getActiveSheetState();
            const key = `${row}:${col}`;
            const prev = sheetState.cells.get(key) || { value: "", style: {}, updated_at: null };
            sheetState.cells.set(key, {
                value: prev.value || "",
                style,
                updated_at: prev.updated_at || null,
            });
        }
    } catch (err) {
        console.error("Failed to update sheetState before saveCellStyle", err);
    }
    sendSocketAction(
        "save_cell_style",
        {
            sheet_id: activeSheet,
            row: Number(td.dataset.row),
            col: Number(td.dataset.col),
            style,
        },
        () =>
            request("/save-cell-style/", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": window.CSRF_TOKEN,
                    "X-Share-Token": shareToken,
                },
                body: JSON.stringify({
                    sheet_id: activeSheet,
                    row: Number(td.dataset.row),
                    col: Number(td.dataset.col),
                    style,
                }),
            }).then((res) => {
                if (!res.ok) {
                    console.error(`Save cell style failed: ${res.status}`);
                    toast(`Failed to save cell style (Error: ${res.status})`);
                }
                return res;
            }).catch((err) => {
                console.error("Save cell style error:", err);
                toast(`Failed to save cell style: ${err.message}`);
            })
    );
}

async function addSheetSimple() {
    if (!ensureCanEdit()) return;
    let name = "";

    if (hasSwal()) {
        const result = await Swal.fire({
            title: "Create New Sheet",
            input: "text",
            inputLabel: "Sheet name",
            inputPlaceholder: "Enter sheet name",
            showCancelButton: true,
            confirmButtonText: "Create",
            confirmButtonColor: "#0d6efd",
            cancelButtonText: "Cancel",
            inputValidator: (value) => {
                if (!String(value || "").trim()) return "Sheet name is required.";
                return null;
            },
        });
        if (!result.isConfirmed) return;
        name = String(result.value || "").trim();
    } else {
        name = String(prompt("Enter new sheet name") || "").trim();
    }

    if (!name) return;

    request("/add-sheet-simple/", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": window.CSRF_TOKEN,
        },
        body: JSON.stringify({
            name,
            workbook_id: activeWorkbookId
        }),
    })
        .then(getJsonOrThrow)
        .then((data) => {
            if (data.error) {
                showError(data.error);
                return;
            }
            showSuccess("Sheet created.");
            location.reload();
        })
        .catch((err) => {
            console.error("Create sheet failed", err);
            showError("Failed to create sheet.");
        });
}

async function deleteSheetSimple() {
    if (!ensureCanEdit()) return;
    const confirmed = await showConfirm({
        title: "Delete Sheet?",
        text: "This will permanently delete the current sheet.",
        confirmText: "Delete",
        cancelText: "Cancel",
        icon: "warning",
    });
    if (!confirmed) return;

    request("/delete-sheet-simple/", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": window.CSRF_TOKEN,
        },
        body: JSON.stringify({ sheet_id: activeSheet }),
    })
        .then(getJsonOrThrow)
        .then((data) => {
            if (data.error) {
                showError(data.error);
                return;
            }
            showSuccess("Sheet deleted.");
            location.reload();
        })
        .catch((err) => {
            console.error("Delete sheet failed", err);
            showError("Failed to delete sheet.");
        });
}

async function deleteWorkbook(workbookId) {
    if (!ensureCanEdit()) return;

    const confirmed = await showConfirm({
        title: "Delete File?",
        text: "All sheets inside will be deleted.",
        confirmText: "Delete",
        icon: "warning",
    });

    if (!confirmed) return;

    request(`/delete-workbook/${workbookId}/`, {
        method: "POST",
        headers: {
            "X-CSRFToken": window.CSRF_TOKEN
        }
    })
    .then(() => location.reload())
    .catch(err => {
        console.error(err);
        showError("Failed to delete file");
    });
}

async function renameSheetSimple() {
    if (!ensureCanEdit()) return;
    let name = "";

    if (hasSwal()) {
        const result = await Swal.fire({
            title: "Rename Sheet",
            input: "text",
            inputLabel: "New sheet name",
            inputPlaceholder: "Enter new name",
            showCancelButton: true,
            confirmButtonText: "Rename",
            confirmButtonColor: "#0d6efd",
            cancelButtonText: "Cancel",
            inputValidator: (value) => {
                if (!String(value || "").trim()) return "Sheet name is required.";
                return null;
            },
        });
        if (!result.isConfirmed) return;
        name = String(result.value || "").trim();
    } else {
        name = String(prompt("Enter new sheet name") || "").trim();
    }

    if (!name) return;

    request("/rename-sheet-simple/", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": window.CSRF_TOKEN,
        },
        body: JSON.stringify({ sheet_id: activeSheet, name }),
    })
        .then(getJsonOrThrow)
        .then((data) => {
            if (data.error) {
                showError(data.error);
                return;
            }
            showSuccess("Sheet renamed.");
            location.reload();
        })
        .catch((err) => {
            console.error("Rename sheet failed", err);
            showError("Failed to rename sheet.");
        });
}

function insertColumnAtSelected() {
    if (!ensureCanEdit()) return;
    if (selectedColumnIndex === null) {
        showInfo("Select a column first.");
        return;
    }

    const payload = {
        sheet_id: activeSheet,
        col_index: selectedColumnIndex + 1,
        // Always insert as plain text column regardless of UI selection
        field_type: "text",
    };

    sendSocketAction(
        "insert_column_at",
        payload,
        () =>
            request("/insert-column-at/", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": window.CSRF_TOKEN,
                },
                body: JSON.stringify(payload),
            }).then(() => loadSheet())
    );

    document.getElementById("insertColumnType").value = "";
}

async function deleteSelectedColumn() {
    if (!ensureCanEdit()) return;
    if (selectedColumnIndex === null) {
        showInfo("Select a column first.");
        return;
    }
    const confirmed = await showConfirm({
        title: "Delete Column?",
        text: "This column and its values will be removed.",
        confirmText: "Delete",
        cancelText: "Cancel",
        icon: "warning",
    });
    if (!confirmed) return;

    const payload = {
        sheet_id: activeSheet,
        col_index: selectedColumnIndex,
    };

    sendSocketAction(
        "delete_column_at",
        payload,
        () =>
            request("/delete-column-at/", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": window.CSRF_TOKEN,
                },
                body: JSON.stringify(payload),
            }).then(() => loadSheet())
    ).then(() => {
        selectedColumnIndex = null;
    });
}

function getSelectedSheetIds() {
    return Array.from(document.querySelectorAll(".share-sheet-checkbox:checked"))
        .map((el) => Number(el.value))
        .filter((id) => Number.isInteger(id));
}

async function deleteMultipleSheets() {
    if (!ensureCanEdit()) return;

    const sheetIds = getSelectedSheetIds();
    if (!sheetIds.length) {
        showInfo("Select sheets first");
        return;
    }

    const confirmed = await showConfirm({
        title: "Delete Sheets?",
        text: `${sheetIds.length} sheets will be deleted`,
        confirmText: "Delete",
        icon: "warning",
    });

    if (!confirmed) return;

    request("/delete-multiple-sheets/", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": window.CSRF_TOKEN
        },
        body: JSON.stringify({ sheet_ids: sheetIds })
    })
    .then(() => location.reload())
    .catch(err => {
        console.error(err);
        showError("Failed to delete sheets");
    });
}

async function createShareLink() {
    if (!ensureCanEdit()) return;

    const shareWorkbook = !!document.getElementById("shareWorkbookToggle")?.checked;
    const sheetIds = getSelectedSheetIds();

    if (shareWorkbook && !activeWorkbookId) {
        await showInfo("Current sheet is not part of a workbook.");
        return;
    }

    const selectedSheetIds = shareWorkbook ? [] : (sheetIds.length ? sheetIds : [activeSheet]);

    if (!shareWorkbook && !selectedSheetIds.length) {
        await showInfo("Select at least one sheet.");
        return;
    }

    let canEdit = false;
    let password = "";

    if (hasSwal()) {
        const permissionModal = await Swal.fire({
            title: "Create Share Link",
            html: `
                <div class="text-start">
                    <p class="mb-2 small text-muted">Choose permission and optional password.</p>
                    <div class="mb-2">
                        <label class="form-label fw-semibold mb-1">Permission</label>
                        <select id="swalSharePermission" class="swal2-input" style="margin:0;">
                            <option value="view">View only</option>
                            <option value="edit">Edit allowed</option>
                        </select>
                    </div>
                    <div>
                        <label class="form-label fw-semibold mb-1">Password (optional)</label>
                        <input id="swalSharePassword" type="password" class="swal2-input" style="margin:0;" placeholder="Leave empty for no password">
                    </div>
                </div>
            `,
            showCancelButton: true,
            confirmButtonText: "Create Link",
            cancelButtonText: "Cancel",
            confirmButtonColor: "#0d6efd",
            preConfirm: () => {
                const permission = document.getElementById("swalSharePermission")?.value || "view";
                const pass = document.getElementById("swalSharePassword")?.value || "";
                return { canEdit: permission === "edit", password: pass.trim() };
            },
        });

        if (!permissionModal.isConfirmed) return;
        canEdit = !!permissionModal.value?.canEdit;
        password = permissionModal.value?.password || "";
    } else {
        canEdit = confirm("Allow edit access? Click Cancel for view-only.");
        password = prompt("Set password (optional). Leave blank for none.", "") || "";
    }

    request("/create-share-link/", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": window.CSRF_TOKEN,
        },
        body: JSON.stringify({
            share_workbook: shareWorkbook,
            workbook_id: shareWorkbook ? Number(activeWorkbookId) : null,
            sheet_ids: selectedSheetIds,
            can_edit: canEdit,
            password,
        }),
    })
        .then(getJsonOrThrow)
        .then(async (data) => {
            if (data.error) {
                showError(data.error);
                return;
            }

            saveStoredShareLink(data);

            if (hasSwal()) {
                const result = await Swal.fire({
                    icon: "success",
                    title: "Share Link Created",
                    html: `
                        <div class="text-start">
                            <p class="small text-muted mb-2">Copy this internal link and share with logged-in users.</p>
                            <input id="swalCreatedLink" class="swal2-input" style="margin:0;" value="${escapeHtml(data.url)}" readonly>
                        </div>
                    `,
                    showCancelButton: true,
                    confirmButtonText: "Copy Link",
                    cancelButtonText: "Done",
                    confirmButtonColor: "#0d6efd",
                });

                if (result.isConfirmed) {
                    const copied = await copyToClipboard(data.url);
                    if (copied) {
                        showSuccess("Share link copied to clipboard.");
                    } else {
                        showInfo("Copy failed. Please copy manually from the link box.");
                    }
                }
            } else {
                window.prompt("Copy share link", data.url);
            }

            if (data.has_password) {
                showInfo("This link is password protected.");
            }
        })
        .catch((err) => {
            console.error("Share link failed", err);
            showError("Failed to create share link.");
        });
}

async function openRevokeDialog() {
    if (!ensureCanEdit()) return;

    if (!hasSwal()) {
        const raw = prompt("Paste share token or share URL to revoke:");
        if (!raw) return;
        await revokeShareToken(raw);
        return;
    }

    const savedLinks = getStoredShareLinks();
    const options = savedLinks
        .map((item) => {
            const permission = item.can_edit ? "Edit" : "View";
            return `<option value="${escapeHtml(item.token)}">${escapeHtml(item.token.slice(0, 10))}... (${permission})</option>`;
        })
        .join("");

    const result = await Swal.fire({
        title: "Revoke Share Permission",
        html: `
            <div class="text-start">
                <p class="small text-muted mb-2">Revoke a share link you created.</p>
                ${savedLinks.length ? `
                <label class="form-label fw-semibold mb-1">Saved Links</label>
                <select id="swalRevokeSelect" class="swal2-input" style="margin:0 0 10px 0;">
                    <option value="">Select saved link</option>
                    ${options}
                </select>` : ""}
                <label class="form-label fw-semibold mb-1">Share URL or Token</label>
                <input id="swalRevokeInput" class="swal2-input" style="margin:0;" placeholder="Paste /share/<token>/ link or token">
            </div>
        `,
        showCancelButton: true,
        confirmButtonText: "Revoke",
        cancelButtonText: "Cancel",
        confirmButtonColor: "#dc3545",
        preConfirm: () => {
            const selected = document.getElementById("swalRevokeSelect")?.value || "";
            const typed = document.getElementById("swalRevokeInput")?.value || "";
            const token = parseShareToken(typed || selected);
            if (!token) {
                Swal.showValidationMessage("Enter a token or share URL.");
                return false;
            }
            return token;
        },
    });

    if (!result.isConfirmed) return;
    await revokeShareToken(result.value);
}

function triggerImport() {
    if (!ensureCanEdit()) return;
    document.getElementById("importFileInput").click();
}

function disableUI(state) {
    document.querySelectorAll("button, select, input").forEach((el) => {
        if (!el.hasAttribute("data-requires-edit")) {
            el.disabled = state;
        }
    });
}

function importFile(input) {
    if (!ensureCanEdit()) return;
    const file = input.files[0];
    if (!file) return;

    clearImportProgressTimer();
    showLoader("Uploading file...");
    const formData = new FormData();
    formData.append("file", file);
    formData.append("sheet_id", activeSheet);
    if (shareToken) formData.append("token", shareToken);

    request("/import-sheet/", {
        method: "POST",
        headers: { "X-CSRFToken": window.CSRF_TOKEN },
        body: formData,
    })
        .then((res) => res.text())
        .then((text) => {
            let data = null;
            try {
                data = JSON.parse(text);
            } catch {
                throw new Error("Server returned non-JSON response");
            }
            return data;
        })
        .then((data) => {
            if (data.error) {
                hideLoader();
                showError(`Import Error: ${data.error}`);
                return;
            }

            if (data.job_id) {
                showLoader("Import Started...");
                checkImportProgress(data.job_id);
                return;
            }

            hideLoader();
            toast("Import Completed");
            loadSheet();
        })
        .catch((err) => {
            console.error("Import failed", err);
            clearImportProgressTimer();
            hideLoader();
            showError("Import failed.");
        });

    input.value = "";
}

function checkImportProgress(jobId) {
    clearImportProgressTimer();
    importProgressTimer = setInterval(() => {
        request(`/import-status/${jobId}/`)
            .then(getJsonOrThrow)
            .then((data) => {
                if (data.status === "running") {
                    updateProgress(data.progress || 0);
                    document.getElementById("loaderText").innerText = `Importing... (${data.progress || 0}%)`;
                    return;
                }

                if (data.status === "done") {
                    clearImportProgressTimer();
                    updateProgress(100);
                    document.getElementById("loaderText").innerText = "Finalizing...";

                    setTimeout(() => {
                        hideLoader();
                        toast("Import completed");
                        reloadSheetTabs().then(({ lastBtn, lastId }) => {
                            if (lastId) {
                                switchSheet(lastId, lastBtn);
                            } else {
                                loadSheet();
                            }
                        });
                    }, 700);
                    return;
                }

                if (data.status === "failed") {
                    clearImportProgressTimer();
                    hideLoader();
                    showError("Import failed: " + (data.error || "Unknown error"));
                }
            })
            .catch((err) => {
                clearImportProgressTimer();
                hideLoader();
                console.error("Progress check failed", err);
                showError("Import status check failed.");
            });
    }, 1000);
}

function exportExcel() {
    if (!activeSheet) {
        showInfo("No sheet selected.");
        return;
    }
    window.location.href = withToken(`/export-excel/${activeSheet}/`);
}

function cssColorToARGB(color) {
    if (!color || color === "transparent" || color === "inherit") return null;
    if (color.startsWith("#") && color.length === 9) return color.replace("#", "").toUpperCase();
    if (color.startsWith("#") && color.length === 7) return ("FF" + color.slice(1)).toUpperCase();

    const ctx = document.createElement("canvas").getContext("2d");
    ctx.fillStyle = "#000";
    ctx.fillStyle = color;
    const computed = ctx.fillStyle;
    const match = computed.match(/\d+/g);
    if (!match || match.length < 3) return null;

    const r = Number(match[0]).toString(16).padStart(2, "0");
    const g = Number(match[1]).toString(16).padStart(2, "0");
    const b = Number(match[2]).toString(16).padStart(2, "0");
    return (`FF${r}${g}${b}`).toUpperCase();
}

function formatCell(type) {
    if (!ensureCanEdit() || !selectedCell) return;

    if (type === "bold") {
        const isBold = selectedCell.style.fontWeight === "bold";
        selectedCell.style.fontWeight = isBold ? "normal" : "bold";
        saveCellStyle(selectedCell, { fontWeight: isBold ? "" : "bold" });
    }

    if (type === "italic") {
        const isItalic = selectedCell.style.fontStyle === "italic";
        selectedCell.style.fontStyle = isItalic ? "normal" : "italic";
        saveCellStyle(selectedCell, { fontStyle: isItalic ? "" : "italic" });
    }
}

function setTextColor(color) {
    if (!ensureCanEdit() || !selectedCell) return;
    const argb = cssColorToARGB(color);
    if (!argb) return;
    selectedCell.style.color = `#${argb.slice(2)}`;
    saveCellStyle(selectedCell, { color: argb });
}

function setBgColor(color) {
    if (!ensureCanEdit() || !selectedCell) return;
    const argb = cssColorToARGB(color);
    if (!argb) return;
    selectedCell.style.backgroundColor = `#${argb.slice(2)}`;
    saveCellStyle(selectedCell, { backgroundColor: argb });
}

function setFontFamily(font) {
    if (!ensureCanEdit() || !selectedCell) return;
    selectedCell.style.fontFamily = font;
    saveCellStyle(selectedCell, { fontFamily: font });
}

function setFontSize(size) {
    if (!ensureCanEdit() || !selectedCell) return;
    selectedCell.style.fontSize = `${size}px`;
    saveCellStyle(selectedCell, { fontSize: `${size}px` });
}

function showLoader(msg = "Loading...") {
    const loader = document.getElementById("loader");
    if (!loader) return;
    loader.style.display = "flex";
    document.getElementById("loaderText").innerText = msg;
    document.getElementById("progressBar").style.width = "0%";
    document.getElementById("progressPercent").innerText = "0%";
}

function hideLoader() {
    const loader = document.getElementById("loader");
    if (loader) loader.style.display = "none";
}

function updateProgress(percent) {
    const value = Math.max(0, Math.min(100, Number(percent || 0)));
    document.getElementById("progressBar").style.width = `${value}%`;
    document.getElementById("progressPercent").innerText = `${value}%`;
}

function toast(msg) {
    const toastEl = document.createElement("div");
    toastEl.innerText = msg;
    toastEl.className = "toast-msg";
    document.body.appendChild(toastEl);
    setTimeout(() => toastEl.remove(), 1800);
}

function renderFileTabs(sheets) {
    const container = document.querySelector(".file-tabs");
    if (!container) return;

    const uniqueWorkbooks = [];
    const seenWorkbookIds = new Set();
    (sheets || []).forEach((sheet) => {
        const workbookId = sheet && sheet.workbook_id ? String(sheet.workbook_id) : "";
        if (!workbookId || seenWorkbookIds.has(workbookId)) return;
        seenWorkbookIds.add(workbookId);
        uniqueWorkbooks.push({
            id: workbookId,
            name: sheet.workbook_name || "Workbook",
        });
    });

    container.innerHTML = "";
    uniqueWorkbooks.forEach((workbook, index) => {
        const btn = document.createElement("button");
        btn.className = "file-btn";
        btn.dataset.workbookId = workbook.id;
        btn.innerHTML = `<i class="bi bi-file-earmark-spreadsheet"></i> ${escapeHtml(workbook.name)}`;
        btn.onclick = () => switchWorkbook(workbook.id, btn);
        if (String(activeWorkbookId || "") === workbook.id || (!activeWorkbookId && index === 0)) {
            btn.classList.add("active");
        }
        container.appendChild(btn);

        const deleteBtn = document.createElement("button");
        deleteBtn.className = "file-delete-btn";
        deleteBtn.setAttribute("data-requires-edit", "1");
        deleteBtn.innerHTML = '<i class="bi bi-x"></i>';
        deleteBtn.onclick = () => deleteWorkbook(workbook.id);
        container.appendChild(deleteBtn);
    });
}

function reloadSheetTabs() {
    return request("/get-sheets/")
        .then(getJsonOrThrow)
        .then((data) => {
            const container = document.querySelector(".sheet-tabs");
            if (!container) return { lastBtn: null, lastId: null };

            container.innerHTML = "";
            let lastBtn = null;
            let lastId = null;

            (data.sheets || []).forEach((sheet) => {
                const checkboxWrap = document.createElement("label");
                checkboxWrap.className = "me-1";
                const checkbox = document.createElement("input");
                checkbox.type = "checkbox";
                checkbox.className = "share-sheet-checkbox";
                checkbox.setAttribute("data-requires-edit", "1");
                checkbox.value = sheet.id;
                checkboxWrap.appendChild(checkbox);

                const btn = document.createElement("button");
                btn.className = "sheet-btn";
                btn.dataset.sheetId = sheet.id;
                btn.dataset.workbookId = sheet.workbook_id || "";
                btn.innerHTML = `<i class="bi bi-table"></i> ${sheet.name}`;
                btn.onclick = () => switchSheet(sheet.id, btn);

                container.appendChild(checkboxWrap);
                container.appendChild(btn);

                lastBtn = btn;
                lastId = sheet.id;
            });

            renderFileTabs(data.sheets || []);
            applyPermissionState();
            selectWorkbookSheetsForShare();
            return { lastBtn, lastId };
        });
}

function toggleFreezeHeader() {
    document.querySelector(".sheet-table")?.classList.toggle("freeze-header");
}

function toggleFreezeColumn() {
    document.querySelector(".sheet-table")?.classList.toggle("freeze-column");
}

function unfreezeAll() {
    document.querySelector(".sheet-table")?.classList.remove("freeze-header", "freeze-column");
}

function calculateAppTopOffset() {
    const navbar = document.querySelector("header, .navbar");
    const ribbon = document.querySelector(".excel-ui");
    const search = document.getElementById("globalFilter")?.closest(".mb-2");

    let offset = 0;
    if (navbar) offset += navbar.offsetHeight;
    if (ribbon) offset += ribbon.offsetHeight;
    if (search) offset += search.offsetHeight;

    document.documentElement.style.setProperty("--app-top-offset", `${offset + 20}px`);
    document.documentElement.style.setProperty("--freeze-top", `${offset}px`);
}

function applyFilters() {
    const query = (document.getElementById("globalFilter")?.value || "").toLowerCase().trim();
    if (query === activeFilterQuery) return;
    activeFilterQuery = query;
    buildGrid();
}

window.addEventListener("beforeunload", () => {
    suppressSocketReconnect = true;
    clearSocketReconnectTimer();
    clearImportProgressTimer();
    if (socket && socket.readyState === WebSocket.CONNECTING) return;
    if (socket && socket.readyState === WebSocket.OPEN) {
        socket.close();
    }
});

window.addEventListener("load", calculateAppTopOffset);
window.addEventListener("resize", calculateAppTopOffset);
