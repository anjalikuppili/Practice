
// Chat page controller with AJAX navigation + websocket chat/presence.

let socket = null;
let socketUrl = "";
let shouldReconnectSocket = true;
let reconnectTimer = null;
let reconnectDelayMs = 1000;
let heartbeatTimer = null;

let pendingOutgoingMessages = [];
let pendingDeliveredIds = new Set();
let pendingSeenIds = new Set();
let pendingStatusForRender = new Map();

let unreadCountsTimer = null;
let chatCache = new Map();
const connectionManager = window.ChatConnectionManager || null;
const roomSubscriptionManager = window.RoomSubscriptionManager || null;
const messageMemoryCache = window.ChatMemoryCache || null;
const messageIndexedCache = window.ChatMessageCache || null;
const MAX_LAZY_ROOM_SUBSCRIPTIONS = 5;
let activeRoomSubscription = null;
let globalBindings = {
    navigation: false,
    windowPresence: false,
    networkState: false,
    messageMenuGlobal: false,
    modalGlobal: false,
    popstate: false,
    emojiDocument: false,
};

let activeMessageMenuWrapper = null;
let selectionMode = false;
let selectedMessageIds = new Set();
let replyContext = null;
let editingId = null;
let isUserActive = true;
let pendingAttachment = null;
let pendingAttachmentObjectUrl = "";
let groupIconPreviewUrls = {
    create: "",
    edit: "",
};

let chatConfig = {};
let CHAT_TYPE = "home";
let CURRENT_USER_ID = "";
let CHAT_TARGET_ID = "";
let ROOM_KEY = "";
let ROOM_NAME = "";
let SELECTED_FILTER = "";
let PRESENCE_SNAPSHOT = {};
let GROUP_MEMBER_IDS = [];
let FORWARD_DESTINATIONS = [];
let CAN_PIN_MESSAGES = false;
let IS_CHAT_PINNED = false;
let activePinnedMessageIndex = 0;
let typingParticipants = new Map();
let typingLocalActive = false;
let typingLocalTimer = null;
let typingLastSentAt = 0;
let typingCleanupTimer = null;
let isCodeMode = false;

let forwardModalState = {
    messageText: "",
    selectedKeys: new Set(),
    query: "",
};

let UPLOAD_URL = "";
let CREATE_GROUP_URL = "";
let ADD_GROUP_MEMBERS_URL = "";
let MESSAGE_INFO_URL_TEMPLATE = "";
let UNREAD_COUNTS_URL = "";
let FORWARD_MESSAGE_URL = "";
let EDIT_GROUP_NAME_URL = "";
let EDIT_GROUP_ICON_URL = "";
let REMOVE_GROUP_MEMBER_URL = "";
let LEAVE_GROUP_URL = "";
let CLEAR_CHAT_URL = "";
let PRESENCE_SNAPSHOT_URL = "";
let CHAT_HOME_URL = "/chat/";
let PIN_CHAT_URL = "";
let UNPIN_CHAT_URL = "";
let PIN_MESSAGE_URL = "";
let UNPIN_MESSAGE_URL = "";

let INITIAL_PRIVATE_UNREAD_COUNTS = {};
let INITIAL_GROUP_UNREAD_COUNTS = {};
let INITIAL_FILTER_UNREAD_COUNTS = {};

const SINGLE_TICK = "\u2713";
const DOUBLE_TICK = SINGLE_TICK + SINGLE_TICK;
const INTERACTIVE_SELECTOR = "a, button, input, textarea, select, label";
const TYPING_STOP_DELAY_MS = 1800;
const TYPING_PING_INTERVAL_MS = 1200;
const REMOTE_TYPING_TTL_MS = 3500;
const OFFLINE_NOTICE = "No internet connection";
const EMOJI_CATEGORIES = [
    {
        id: "smileys",
        label: "Smileys",
        iconCode: 0x1f603,
        codes: [
            0x1f600, 0x1f603, 0x1f604, 0x1f60a, 0x1f60d, 0x1f618, 0x1f61c, 0x1f642,
            0x1f643, 0x1f60e, 0x1f914, 0x1f92d, 0x1f62e, 0x1f61e, 0x1f622, 0x1f62d,
            0x1f621, 0x1f929, 0x1f973, 0x1f389,
        ],
    },
    {
        id: "people",
        label: "People",
        iconCode: 0x1f44d,
        codes: [
            0x1f44d, 0x1f44e, 0x1f44f, 0x1f64c, 0x1f44b, 0x1f64f, 0x1f4aa, 0x1f918,
            0x1f91d, 0x1f91f, 0x1f4a1, 0x1f9e0, 0x1f525, 0x1f680, 0x1f3af, 0x1f3c6,
            0x1f4af, 0x2728, 0x1f4a5, 0x1f64a,
        ],
    },
    {
        id: "nature",
        label: "Nature",
        iconCode: 0x1f33f,
        codes: [
            0x1f331, 0x1f33f, 0x1f340, 0x1f33b, 0x1f338, 0x1f30d, 0x1f31e, 0x2600,
            0x26c5, 0x1f30a, 0x1f436, 0x1f431, 0x1f42f, 0x1f98b, 0x1f984, 0x1f98a,
            0x1f422, 0x1f9ad, 0x1f98b, 0x1f9a9,
        ],
    },
    {
        id: "food",
        label: "Food",
        iconCode: 0x1f355,
        codes: [
            0x1f354, 0x1f355, 0x1f35f, 0x1f32e, 0x1f357, 0x1f969, 0x1f957, 0x1f35c,
            0x1f35d, 0x1f363, 0x1f37f, 0x1f370, 0x1f369, 0x1f366, 0x1f36b, 0x1f34e,
            0x1f352, 0x1f964, 0x1f9cb, 0x1f375,
        ],
    },
    {
        id: "travel",
        label: "Travel",
        iconCode: 0x1f697,
        codes: [
            0x1f697, 0x1f695, 0x1f68c, 0x1f698, 0x1f6b2, 0x2708, 0x1f6eb, 0x1f6a4,
            0x26f5, 0x1f3d6, 0x1f3dd, 0x1f3dc, 0x1f3db, 0x1f3d4, 0x1f3d5, 0x1f6a6,
            0x1f6a5, 0x1f30c, 0x1f5fa, 0x1f5fd,
        ],
    },
    {
        id: "symbols",
        label: "Symbols",
        iconCode: 0x2764,
        codes: [
            0x2764, 0x1f9e1, 0x1f49b, 0x1f49a, 0x1f499, 0x1f49c, 0x1f5a4, 0x1f4af,
            0x2728, 0x1f4a5, 0x1f525, 0x1f680, 0x1f389, 0x1f38a, 0x1f3c1, 0x1f514,
            0x2705, 0x274c, 0x2b50, 0x1f4cc,
        ],
    },
];

// Helper to safely render code blocks with preserved whitespace
function renderCodeBlock(code, id) {
    // Create container
    const pre = document.createElement('pre');
    pre.className = 'chat-code-block';

    // Create code element
    const codeEl = document.createElement('code');
    codeEl.textContent = code.replace(/^\n+|\n+$/g, '')

    // Create copy button with proper icon and attributes
    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'copy-code-btn';
    copyBtn.setAttribute('data-copy-for', id);
    copyBtn.setAttribute('aria-label', 'Copy code');
    copyBtn.setAttribute('title', 'Copy code');

    // Add the SVG icon (same as template)
    copyBtn.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>`;

    // Append in correct order: code first, then button
    pre.appendChild(codeEl);
    pre.appendChild(copyBtn);

    return pre.outerHTML;
}
document.addEventListener("DOMContentLoaded", () => {
    registerChatServiceWorker();
    loadChatConfig();
    bindGlobalHandlers();
    reInitChatPage({ skipConfigLoad: true });
    if (isOffline()) {
        const requestPath = `${window.location.pathname}${window.location.search}`;
        tryRenderRoomFromIndexedCache(resolveRoomKeyFromUrl(requestPath, ROOM_KEY), {
            requestPath,
        });
    }
});

window.addEventListener("beforeunload", () => {
    stopLocalTyping(true);
    sendPresenceStatus("offline");
    shutdownSocket();
    stopUnreadTimer();
});

function bindGlobalHandlers() {
    if (!globalBindings.navigation) {
        globalBindings.navigation = true;
        document.addEventListener("click", handleNavigationClick);
    }

    if (!globalBindings.windowPresence) {
        globalBindings.windowPresence = true;
        window.addEventListener("focus", () => {
            isUserActive = true;
            sendPresenceStatus("online");
            sendSeenStatus();
        });
        window.addEventListener("blur", () => {
            isUserActive = false;
            sendPresenceStatus("idle");
        });
    }

    if (!globalBindings.networkState) {
        globalBindings.networkState = true;
        window.addEventListener("online", () => {
            applyOfflineUiState();
            setConnectionBannerVisible(false);
            reconnectSocketForCurrentRoom();
        });
        window.addEventListener("offline", () => {
            applyOfflineUiState();
            setConnectionBannerVisible(true);
        });
    }

    if (!globalBindings.popstate) {
        globalBindings.popstate = true;
        window.addEventListener("popstate", () => {
            const targetUrl = window.location.pathname + window.location.search;
            const targetPath = normalizeUrlForCache(window.location.pathname);
            if (targetPath === getCurrentChatPath()) {
                SELECTED_FILTER = getFilterFromUrl(targetUrl);
                syncSidebarFilterState();
                if (!hasSidebarRowsForFilter(SELECTED_FILTER)) {
                    loadChatPage(targetUrl, {
                        pushState: false,
                        useCache: true,
                        preserveSidebar: false,
                    });
                }
                return;
            }
            loadChatPage(targetUrl, {
                pushState: false,
                useCache: true,
                preserveSidebar: true,
            });
        });
    }

    if (!globalBindings.messageMenuGlobal) {
        globalBindings.messageMenuGlobal = true;
        document.addEventListener("click", (event) => {
            const clickedInMenu = event.target.closest("#messageActionMenu");
            const clickedTrigger = event.target.closest("[data-message-menu]");
            if (!clickedInMenu && !clickedTrigger) {
                closeMessageActionMenu();
            }
        });
        // Copy code button (delegated)
        document.addEventListener("click", (event) => {
            const btn = event.target.closest('.copy-code-btn');
            if (!btn) return;
            const wrapperId = btn.getAttribute('data-copy-for');
            let codeEl = null;
            if (wrapperId) {
                const wrapper = document.getElementById(`msg-${wrapperId}`);
                codeEl = wrapper ? wrapper.querySelector('pre.chat-code-block code') : null;
            }
            if (!codeEl) {
                // fallback: nearest code block
                codeEl = event.target.closest('pre.chat-code-block')?.querySelector('code');
            }
            if (!codeEl) return;
            const text = codeEl.innerText || codeEl.textContent || '';
            if (!navigator.clipboard) {
                try {
                    const ta = document.createElement('textarea');
                    ta.value = text;
                    document.body.appendChild(ta);
                    ta.select();
                    document.execCommand('copy');
                    document.body.removeChild(ta);
                    showToast('Code copied to clipboard', 'success');
                } catch (err) {
                    showToast('Failed to copy', 'error');
                }
                return;
            }
            navigator.clipboard.writeText(text).then(() => {
                showToast('Code copied to clipboard', 'success');
            }).catch(() => showToast('Failed to copy', 'error'));
        });
        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") {
                closeMessageActionMenu();
            }
        });
    }

    if (!globalBindings.modalGlobal) {
        globalBindings.modalGlobal = true;
        document.addEventListener("click", (event) => {
            const modal = event.target.closest(".popup-modal, .group-modal");
            if (modal && event.target === modal) {
                if (modal.id === "imagePreviewModal") closeImagePreviewModal();
                else if (modal.id === "forwardModal") closeForwardModal();
                else if (modal.id === "privateUserInfoModal") closePrivateUserInfoModal();
                else modal.style.display = "none";
            }

            const dropdown = document.getElementById("moreDropdown");
            if (dropdown && !event.target.closest(".more-menu-wrapper")) {
                dropdown.style.display = "none";
            }
        });
    }

    // Mobile sidebar toggle: close sidebar when clicking outside
    if (!globalBindings.mobileSidebar) {
        globalBindings.mobileSidebar = true;
        document.addEventListener('click', (e) => {
            const container = document.getElementById('chatAppContainer');
            if (!container) return;
            if (!container.classList.contains('sidebar-open')) return;
            const sidebar = container.querySelector('.users-panel');
            const toggleBtn = document.getElementById('sidebarToggleBtn');
            if (!e.target.closest || e.target.closest('.users-panel') || e.target.closest('#sidebarToggleBtn')) return;
            sidebar.classList.remove('active');
            container.classList.remove('sidebar-open');
        });
    }
}

// Toggle the sidebar on small screens
function toggleSidebarMobile() {
    const container = document.getElementById('chatAppContainer');
    if (!container) return;
    const sidebar = container.querySelector('.users-panel');
    if (!sidebar) return;
    const nowActive = sidebar.classList.toggle('active');
    container.classList.toggle('sidebar-open', nowActive);
}

function closeSidebarMobile() {
    const container = document.getElementById('chatAppContainer');
    if (!container) return;
    const sidebar = container.querySelector('.users-panel');
    if (!sidebar) return;
    sidebar.classList.remove('active');
    container.classList.remove('sidebar-open');
}

// Attach handlers to sidebar links so mobile navigation closes the sidebar
function attachSidebarLinkBindings() {
    const container = document.getElementById('chatAppContainer');
    if (!container) return;
    const sidebar = container.querySelector('.users-panel');
    if (!sidebar) return;

    // close when clicking a chat link or filter link on small screens
    const links = sidebar.querySelectorAll('[data-chat-link], [data-filter-link]');
    links.forEach((lnk) => {
        lnk.removeEventListener('click', sidebarLinkHandler);
        lnk.addEventListener('click', sidebarLinkHandler);
    });

    function sidebarLinkHandler(e) {
        // only close on small viewports
        if (window.innerWidth <= 768) {
            // give navigation handlers a tick to run, then close sidebar
            setTimeout(() => closeSidebarMobile(), 150);
        }
    }
}

function loadChatConfig(configOverride = null) {
    let cfg = configOverride;
    if (!cfg) {
        const node = document.getElementById("chat-config-data");
        if (node) {
            try {
                cfg = JSON.parse(node.textContent || "{}");
            } catch (err) {
                cfg = {};
            }
        } else {
            cfg = {};
        }
    }

    chatConfig = cfg || {};
    CHAT_TYPE = chatConfig.chat_type || "home";
    CURRENT_USER_ID = String(chatConfig.current_user_id || "");
    CHAT_TARGET_ID = String(chatConfig.chat_target_id || "");
    ROOM_KEY = String(chatConfig.room_key || "");
    ROOM_NAME = String(chatConfig.room_name || "");
    SELECTED_FILTER = String(chatConfig.selected_filter || "");
    GROUP_MEMBER_IDS = Array.isArray(chatConfig.group_member_ids) ? chatConfig.group_member_ids : [];
    FORWARD_DESTINATIONS = Array.isArray(chatConfig.forward_destinations) ? chatConfig.forward_destinations : [];
    PRESENCE_SNAPSHOT = chatConfig.presence_snapshot || {};
    CAN_PIN_MESSAGES = Boolean(chatConfig.can_pin_messages);
    IS_CHAT_PINNED = Boolean(chatConfig.is_chat_pinned);

    INITIAL_PRIVATE_UNREAD_COUNTS = chatConfig.initial_private_unread_counts || {};
    INITIAL_GROUP_UNREAD_COUNTS = chatConfig.initial_group_unread_counts || {};
    INITIAL_FILTER_UNREAD_COUNTS = chatConfig.initial_filter_unread_counts || {};

    const urls = chatConfig.urls || {};
    UPLOAD_URL = urls.upload_url || UPLOAD_URL;
    CREATE_GROUP_URL = urls.create_group_url || CREATE_GROUP_URL;
    ADD_GROUP_MEMBERS_URL = urls.add_group_members_url || ADD_GROUP_MEMBERS_URL;
    MESSAGE_INFO_URL_TEMPLATE = urls.message_info_url_template || MESSAGE_INFO_URL_TEMPLATE;
    UNREAD_COUNTS_URL = urls.unread_counts_url || UNREAD_COUNTS_URL;
    FORWARD_MESSAGE_URL = urls.forward_message_url || FORWARD_MESSAGE_URL;
    EDIT_GROUP_NAME_URL = urls.edit_group_name_url || EDIT_GROUP_NAME_URL;
    EDIT_GROUP_ICON_URL = urls.edit_group_icon_url || EDIT_GROUP_ICON_URL;
    REMOVE_GROUP_MEMBER_URL = urls.remove_group_member_url || REMOVE_GROUP_MEMBER_URL;
    LEAVE_GROUP_URL = urls.leave_group_url || LEAVE_GROUP_URL;
    CLEAR_CHAT_URL = urls.clear_chat_url || CLEAR_CHAT_URL;
    PRESENCE_SNAPSHOT_URL = urls.presence_snapshot_url || PRESENCE_SNAPSHOT_URL;
    CHAT_HOME_URL = urls.chat_home_url || CHAT_HOME_URL;
    PIN_CHAT_URL = urls.pin_chat_url || PIN_CHAT_URL;
    UNPIN_CHAT_URL = urls.unpin_chat_url || UNPIN_CHAT_URL;
    PIN_MESSAGE_URL = urls.pin_message_url || PIN_MESSAGE_URL;
    UNPIN_MESSAGE_URL = urls.unpin_message_url || UNPIN_MESSAGE_URL;

    return chatConfig;
}

function isOffline() {
    return typeof navigator !== "undefined" && navigator.onLine === false;
}

function registerChatServiceWorker() {
    if (!("serviceWorker" in navigator)) return;
    const swUrl = String(window.CHAT_SERVICE_WORKER_URL || "/static/js/chat_service_worker.js");
    navigator.serviceWorker
        .register(swUrl, { scope: "/chat/" })
        .catch(() => navigator.serviceWorker.register(swUrl).catch(() => { }));
}

function requireOnlineAction() {
    if (!isOffline()) return true;
    setConnectionBannerVisible(true);
    showToast(OFFLINE_NOTICE, "warn");
    return false;
}

function setElementOfflineState(element, isOfflineState) {
    if (!element) return;
    if (!Object.prototype.hasOwnProperty.call(element.dataset, "offlineTitle")) {
        element.dataset.offlineTitle = element.getAttribute("title") || "";
    }
    element.disabled = Boolean(isOfflineState);
    if (isOfflineState) {
        element.setAttribute("title", OFFLINE_NOTICE);
        element.setAttribute("aria-disabled", "true");
    } else {
        element.removeAttribute("aria-disabled");
        if (element.dataset.offlineTitle) {
            element.setAttribute("title", element.dataset.offlineTitle);
        } else {
            element.removeAttribute("title");
        }
    }
}

function applyOfflineUiState() {
    const offline = isOffline();
    const root = document.getElementById("chatAppContainer");
    if (root) {
        root.dataset.offline = offline ? "1" : "0";
    }

    setElementOfflineState(document.querySelector(".send-btn"), offline);
    setElementOfflineState(document.querySelector(".attach-btn"), offline);
    setElementOfflineState(document.getElementById("file-input"), offline);
    setElementOfflineState(document.getElementById("bulkDeleteBtn"), offline);
    setElementOfflineState(document.getElementById("forwardSubmitBtn"), offline);
    setElementOfflineState(document.getElementById("pinChatActionBtn"), offline);

    const input = document.getElementById("chat-input");
    if (input) {
        if (!Object.prototype.hasOwnProperty.call(input.dataset, "offlinePlaceholder")) {
            input.dataset.offlinePlaceholder = input.getAttribute("placeholder") || "";
        }
        input.readOnly = offline;
        if (offline) {
            input.setAttribute("placeholder", OFFLINE_NOTICE);
        } else if (input.dataset.offlinePlaceholder) {
            input.setAttribute("placeholder", input.dataset.offlinePlaceholder);
        }
    }
}

function updateConnectionBannerText(banner) {
    if (!banner) return;

    if (isOffline()) {
        banner.textContent = OFFLINE_NOTICE;
        return;
    }

    const state = connectionManager ? connectionManager.getState() : null;

    if (state && state.readyState !== WebSocket.OPEN) {
        banner.textContent = "Reconnecting...";
    }
}

function setConnectionBannerVisible(isVisible) {
    const banner = document.getElementById("connectionStatusBanner");
    if (!banner) return;
    updateConnectionBannerText(banner);
    const visible = Boolean(isVisible || isOffline());
    banner.hidden = !visible;
    banner.classList.toggle("is-visible", visible);
}

function buildSocketUrlForRoom(roomKey) {
    const normalizedRoomKey = String(roomKey || "").trim();
    if (!normalizedRoomKey) return "";
    const wsProtocol = window.location.protocol === "https:" ? "wss://" : "ws://";
    return `${wsProtocol}${window.location.host}/ws/chat/${normalizedRoomKey}/`;
}

function saveMessageToMemoryCache(roomKey, message) {
    const normalizedRoomKey = String(roomKey || "").trim();
    if (!normalizedRoomKey || !message || typeof message !== "object") return;
    const normalizedMessage = {
        ...message,
        id: message.id || message.redis_id || message.message_id,
    };
    if (messageMemoryCache && typeof messageMemoryCache.saveMessage === "function") {
        messageMemoryCache.saveMessage(normalizedRoomKey, normalizedMessage);
    }
    saveMessageToIndexedCache(normalizedRoomKey, normalizedMessage);
}

function saveMessageToIndexedCache(roomKey, message) {
    if (!messageIndexedCache || typeof messageIndexedCache.saveMessage !== "function") return;
    const normalizedRoomKey = String(roomKey || "").trim();
    if (!normalizedRoomKey || !message || typeof message !== "object") return;
    messageIndexedCache.saveMessage(normalizedRoomKey, {
        ...message,
        id: message.id || message.redis_id || message.message_id,
        message_id: message.id || message.redis_id || message.message_id,
    }).catch(() => { });
}

function extractMessageTextFromWrapper(wrapper) {
    if (!wrapper) return "";
    if (wrapper.dataset.isDeleted === "1") return "This message was deleted";
    const code = wrapper.querySelector("pre.chat-code-block code");
    if (code && code.textContent) return String(code.textContent);
    const chunks = Array.from(wrapper.querySelectorAll(".message-bubble .message-text"))
        .map((node) => String(node.textContent || "").trim())
        .filter(Boolean);
    return chunks.join("\n");
}

function extractSenderForCache(wrapper) {
    if (!wrapper) return "";
    if (wrapper.dataset.me === "1") return String(CURRENT_USER_ID || "self");
    return String(wrapper.dataset.senderName || "").trim() || "user";
}

function persistVisibleMessagesToIndexedCache(roomKey = ROOM_KEY) {
    const normalizedRoomKey = String(roomKey || "").trim();
    if (!normalizedRoomKey || !messageIndexedCache) return;
    const chatBox = document.getElementById("chat-box");
    if (!chatBox) return;

    const wrappers = Array.from(chatBox.querySelectorAll(".message-wrapper")).slice(-200);
    wrappers.forEach((wrapper) => {
        const messageId = String(wrapper.dataset.id || "").trim();
        if (!messageId) return;
        saveMessageToIndexedCache(normalizedRoomKey, {
            id: messageId,
            sender: extractSenderForCache(wrapper),
            message: extractMessageTextFromWrapper(wrapper),
            created_at: wrapper.dataset.createdAt || wrapper.dataset.createdat || new Date().toISOString(),
            message_type: wrapper.dataset.messageType || "text",
            is_deleted: wrapper.dataset.isDeleted === "1",
        });
    });
}

function getRoomMetaFromSidebar(roomKey) {
    const normalizedRoomKey = String(roomKey || "").trim();
    const row = normalizedRoomKey
        ? document.querySelector(`.user-item[data-room-key="${cssEscape(normalizedRoomKey)}"]`)
        : null;
    const rowType = String(row?.dataset?.type || "").toLowerCase();
    const chatType = rowType === "group" ? "group" : "private";
    const roomName = String(row?.querySelector(".user-name-text")?.textContent || ROOM_NAME || "Chat").trim() || "Chat";
    const targetId = chatType === "private" ? String(row?.dataset?.userId || CHAT_TARGET_ID || "") : "";
    const avatarSrc = String(row?.querySelector(".user-avatar img")?.getAttribute("src") || "").trim();
    const requestPath = row?.querySelector("a[data-chat-link]")?.getAttribute("href") || `${window.location.pathname}${window.location.search}`;

    return {
        roomKey: normalizedRoomKey,
        roomName,
        chatType,
        targetId,
        avatarSrc,
        requestPath,
    };
}

function ensureOfflinePanelScaffold(roomMeta) {
    const panelRoot = document.getElementById("chatPanelRoot");
    if (!panelRoot) return false;
    if (panelRoot.querySelector("#chat-box")) return true;

    const avatarMarkup = roomMeta.avatarSrc
        ? `<img src="${escapeHtml(roomMeta.avatarSrc)}" alt="${escapeHtml(roomMeta.roomName)}" onerror="this.onerror=null;this.src='/static/images/default.jpg';">`
        : roomMeta.chatType === "group"
            ? `<div class="group-avatar-header">${getDefaultGroupAvatarSvgMarkup()}</div>`
            : `<img src="/static/images/default.jpg" alt="${escapeHtml(roomMeta.roomName)}">`;

    panelRoot.innerHTML = `
        <div class="chat-panel">
            <div class="chat-header">
                <div class="chat-header-info">
                    <div class="chat-header-avatar">${avatarMarkup}</div>
                    <div class="chat-header-text">
                        <h3>${escapeHtml(roomMeta.roomName)}</h3>
                        <p class="status-text" id="chatHeaderStatus" data-chat-user-id="" data-presence-status="offline" data-last-seen="">Offline mode</p>
                    </div>
                </div>
                <div class="chat-header-actions"></div>
            </div>
            <div class="chat-messages" id="chat-box" data-can-pin-messages="0"></div>
            <div id="messageActionMenu" class="message-action-menu"></div>
            <div class="chat-input">
                <div class="input-wrapper">
                    <button class="icon-btn attach-btn" type="button" title="${OFFLINE_NOTICE}">&#128206;</button>
                    <input type="file" id="file-input" style="display:none">
                    <div class="input-field">
                        <textarea id="chat-input" placeholder="Type your message or caption..." autocomplete="off" rows="1"></textarea>
                    </div>
                    <button class="send-btn" type="button" title="Send">&#10148;</button>
                </div>
            </div>
        </div>
    `;
    return true;
}

function applyOfflineRoomHeader(roomMeta) {
    const nameNode = document.querySelector(".chat-header-text h3");
    if (nameNode) nameNode.textContent = roomMeta.roomName;
    const statusNode = document.getElementById("chatHeaderStatus");
    if (statusNode) {
        statusNode.textContent = "Offline mode";
        statusNode.dataset.chatUserId = roomMeta.chatType === "private" ? roomMeta.targetId : "";
        statusNode.dataset.presenceStatus = "offline";
        statusNode.dataset.lastSeen = "";
    }

    const avatarNode = document.querySelector(".chat-header-avatar");
    if (!avatarNode) return;
    if (roomMeta.chatType === "group") {
        setHeaderGroupAvatar(roomMeta.avatarSrc, roomMeta.roomName);
        return;
    }
    avatarNode.innerHTML = "";
    const img = document.createElement("img");
    img.src = roomMeta.avatarSrc || "/static/images/default.jpg";
    img.alt = roomMeta.roomName;
    img.onerror = function onOfflineHeaderImageError() {
        this.onerror = null;
        this.src = "/static/images/default.jpg";
    };
    avatarNode.appendChild(img);
}

function buildOfflineChatConfig(roomMeta, requestPath = "") {
    return {
        ...(chatConfig || {}),
        chat_type: roomMeta.chatType,
        room_key: roomMeta.roomKey,
        room_name: roomMeta.roomName,
        chat_target_id: roomMeta.targetId || "",
        request_path: requestPath || roomMeta.requestPath || `${window.location.pathname}${window.location.search}`,
    };
}

async function tryRenderRoomFromIndexedCache(roomKey, options = {}) {
    if (!messageIndexedCache || typeof messageIndexedCache.getMessages !== "function") return false;
    const normalizedRoomKey = String(roomKey || "").trim();
    if (!normalizedRoomKey) return false;

    let cachedMessages = [];
    try {
        cachedMessages = await messageIndexedCache.getMessages(normalizedRoomKey);
    } catch (err) {
        return false;
    }
    if (!Array.isArray(cachedMessages) || !cachedMessages.length) return false;

    const roomMeta = getRoomMetaFromSidebar(normalizedRoomKey);
    if (!ensureOfflinePanelScaffold(roomMeta)) return false;

    const nextConfig = buildOfflineChatConfig(roomMeta, options.requestPath || "");
    const configNode = document.getElementById("chat-config-data");
    if (configNode) {
        configNode.textContent = JSON.stringify(nextConfig);
    }
    loadChatConfig(nextConfig);
    applyOfflineRoomHeader(roomMeta);

    const box = document.getElementById("chat-box");
    if (!box) return false;

    box.querySelectorAll(".date-separator, .message-wrapper, #typingIndicatorRow").forEach((node) => node.remove());

    cachedMessages
        .slice()
        .sort((a, b) => new Date(a.timestamp || 0).getTime() - new Date(b.timestamp || 0).getTime())
        .forEach((msg, index) => {
            const stableId = String(msg.message_id || `cached-${Date.now()}-${index}`);
            const isMe = String(msg.sender || "") === String(CURRENT_USER_ID || "")
                || String(msg.sender || "").toLowerCase() === "self";
            const bubbleHtml = msg.message_type === "code"
                ? renderCodeBlock(msg.message || "", stableId)
                : `<p class="message-text">${linkifyText(escapeHtml(msg.message || ""))}</p>`;

            const wrapper = createMessageWrapper({
                stableId,
                isMe,
                sender: isMe ? "You" : String(msg.sender || "User"),
                messageType: msg.message_type || "text",
                bubbleHtml,
                hasText: Boolean(String(msg.message || "").trim()),
                isDeleted: Boolean(msg.is_deleted),
                isEdited: false,
                time: formatTime(new Date(msg.timestamp || Date.now())),
                createdAt: msg.timestamp || new Date().toISOString(),
                deliveredAt: "",
                seenAt: "",
                isForwarded: false,
                reply: null,
                statusMarkup: getStatusMarkup(stableId, isMe, {}),
                profileImage: "",
            });
            box.appendChild(wrapper);
        });

    normalizeExistingMessageLinks();
    insertDateSeparators();
    syncEmptyMessageState();
    scrollToBottom();
    saveCurrentRoomSnapshotToMemoryCache(normalizedRoomKey, options.requestPath || "");
    reInitChatPage({ skipConfigLoad: true });
    return true;
}

function saveCurrentRoomSnapshotToMemoryCache(roomKey = ROOM_KEY, requestPath = "") {
    if (!messageMemoryCache) return;
    const normalizedRoomKey = String(roomKey || "").trim();
    if (!normalizedRoomKey) return;
    if (
        typeof messageMemoryCache.replaceMessages !== "function"
        || typeof messageMemoryCache.saveRoomSnapshot !== "function"
    ) {
        return;
    }

    const panelRoot = document.getElementById("chatPanelRoot");
    const chatBox = document.getElementById("chat-box");
    if (!panelRoot || !chatBox) return;

    const wrappers = Array.from(chatBox.querySelectorAll(".message-wrapper")).slice(-200);
    const messages = wrappers.map((wrapper) => ({
        id: String(wrapper.dataset.id || wrapper.id.replace("msg-", "")),
        html: wrapper.outerHTML,
        created_at: wrapper.dataset.createdAt || wrapper.dataset.createdat || "",
    }));
    messageMemoryCache.replaceMessages(normalizedRoomKey, messages);

    messageMemoryCache.saveRoomSnapshot(normalizedRoomKey, {
        panel_html: panelRoot.innerHTML,
        chat_config: chatConfig || {},
        request_path: requestPath || `${window.location.pathname}${window.location.search}`,
    });
}

function resolveRoomKeyFromUrl(url, roomKeyHint = "") {
    const normalizedHint = String(roomKeyHint || "").trim();
    if (normalizedHint) return normalizedHint;

    let absolute;
    try {
        absolute = new URL(url, window.location.origin);
    } catch (err) {
        return "";
    }

    const groupMatch = absolute.pathname.match(/\/chat\/group\/([^/]+)\/?$/i);
    if (groupMatch && groupMatch[1]) {
        try {
            return decodeURIComponent(groupMatch[1]);
        } catch (err) {
            return groupMatch[1];
        }
    }

    const normalizedTarget = normalizeUrlForCache(`${absolute.pathname}${absolute.search}`);
    const normalizedPathOnly = normalizeUrlForCache(absolute.pathname);
    const links = document.querySelectorAll("a[data-chat-link]");
    for (const link of links) {
        const href = link.getAttribute("href");
        if (!href) continue;
        let candidate;
        try {
            const candidateAbsolute = new URL(href, window.location.origin);
            candidate = normalizeUrlForCache(`${candidateAbsolute.pathname}${candidateAbsolute.search}`);
        } catch (err) {
            candidate = normalizeUrlForCache(href);
        }
        if (candidate !== normalizedTarget && candidate !== normalizedPathOnly) continue;

        const row = link.closest(".user-item");
        const roomKey = String(row?.dataset?.roomKey || "").trim();
        if (roomKey) return roomKey;
    }

    if (normalizeUrlForCache(window.location.pathname) === normalizedPathOnly) {
        return String(ROOM_KEY || "");
    }
    return "";
}

function renderRoomFromMemoryCache(roomKey) {
    if (!messageMemoryCache) return false;
    if (typeof messageMemoryCache.getRoomSnapshot !== "function") return false;
    const normalizedRoomKey = String(roomKey || "").trim();
    if (!normalizedRoomKey) return false;

    const snapshot = messageMemoryCache.getRoomSnapshot(normalizedRoomKey);
    if (!snapshot || !snapshot.panel_html) return false;

    const panelRoot = document.getElementById("chatPanelRoot");
    const configNode = document.getElementById("chat-config-data");
    if (!panelRoot || !configNode) return false;

    panelRoot.innerHTML = snapshot.panel_html;
    configNode.textContent = JSON.stringify(snapshot.chat_config || {});
    loadChatConfig(snapshot.chat_config || null);
    reInitChatPage({ skipConfigLoad: true });
    return true;
}

function reInitChatPage(options = {}) {
    if (!options.skipConfigLoad) {
        loadChatConfig();
    }

    selectionMode = false;
    selectedMessageIds.clear();
    replyContext = null;
    editingId = null;
    activePinnedMessageIndex = 0;
    forwardModalState.messageText = "";
    forwardModalState.query = "";
    forwardModalState.selectedKeys = new Set();
    clearPendingAttachment();
    stopLocalTyping(true);
    resetRemoteTypingState();

    hydrateExistingMessageNodes();
    normalizeExistingMessageLinks();
    insertDateSeparators();
    syncEmptyMessageState();
    initializeSearch();
    initializeEnterKey();
    initEmoji();
    initComposerAttachment();
    initGroupIconPreviewHandlers();
    initImagePreviewModal();
    initMessageActionSystem();
    initReplyComposer();
    initSelectionToolbar();
    initMessageInfoModal();
    initForwardModal();
    initTypingInputBindings();
    initUnreadBadges();
    syncSidebarFilterState();
    syncActiveSidebarChat();
    applyPresenceSnapshot();
    scrollToBottom();
    attachSidebarLinkBindings();
    syncPinChatActionButton();
    syncPinnedStripVisibility();
    renderTypingIndicator();
    // wire chat message search events
    const chatSearchInput = document.getElementById('chatMessageSearch');
    if (chatSearchInput) {
        chatSearchInput.removeEventListener('input', chatSearchInput._chatSearchHandler);
        chatSearchInput._chatSearchHandler = function (e) { searchChatMessages(e.target.value); };
        chatSearchInput.addEventListener('input', chatSearchInput._chatSearchHandler);
        chatSearchInput.removeEventListener('keydown', chatSearchInput._chatKeyHandler);
        chatSearchInput._chatKeyHandler = function (e) { if (e.key === 'Escape') clearChatMessageSearch(); };
        chatSearchInput.addEventListener('keydown', chatSearchInput._chatKeyHandler);
    }

    pendingDeliveredIds = new Set();
    pendingSeenIds = new Set();
    if (ROOM_KEY && CHAT_TYPE === "private") {
        collectExistingReceivedMessageIds();
    }
    if (ROOM_KEY && (CHAT_TYPE === "private" || CHAT_TYPE === "group")) {
        saveCurrentRoomSnapshotToMemoryCache();
    }
    if (ROOM_KEY) {
        persistVisibleMessagesToIndexedCache(ROOM_KEY);
    }
    applyOfflineUiState();
    setConnectionBannerVisible(false);

    reconnectSocketForCurrentRoom();
}

function reconnectSocketForCurrentRoom() {
    shutdownSocket({ preserveRecentSubscriptions: true });
    shouldReconnectSocket = true;
    reconnectDelayMs = 1000;

    if (isOffline()) {
        setConnectionBannerVisible(true);
        return;
    }

    if (!ROOM_KEY || (CHAT_TYPE !== "private" && CHAT_TYPE !== "group")) {
        setConnectionBannerVisible(false);
        return;
    }
    initSocket();
}

function shutdownSocket(options = {}) {
    const preserveRecentSubscriptions = Boolean(options.preserveRecentSubscriptions);
    stopLocalTyping(true);
    resetRemoteTypingState();
    shouldReconnectSocket = false;
    stopSocketHeartbeat();
    if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
    }

    if (preserveRecentSubscriptions) {
        if (activeRoomSubscription && typeof activeRoomSubscription.setHandlers === "function") {
            activeRoomSubscription.setHandlers({});
        }
        socket = null;
        return;
    }

    if (
        roomSubscriptionManager
        && typeof roomSubscriptionManager.getRecentRooms === "function"
        && typeof roomSubscriptionManager.unsubscribeRoom === "function"
    ) {
        roomSubscriptionManager.getRecentRooms().forEach((roomId) => {
            roomSubscriptionManager.unsubscribeRoom(roomId);
        });
    }
    activeRoomSubscription = null;

    if (connectionManager && typeof connectionManager.closeSocket === "function") {
        connectionManager.closeSocket();
    }

    if (socket) {
        try {
            socket.close();
        } catch (err) {
            // ignore close errors
        }
        socket = null;
    }
}

function handleSocketConnected() {
    reconnectDelayMs = 1000;
    setConnectionBannerVisible(false);
    startSocketHeartbeat();
    flushPendingOutgoingMessages();
    sendPresenceStatus("online");
    sendDeliveredStatus();
    sendSeenStatus();
}

function handleSocketDisconnected() {
    stopSocketHeartbeat();
    setConnectionBannerVisible(true);
}

function handleSocketReconnectAttempt() {
    setConnectionBannerVisible(true);
}

function handleSocketMessage(event) {
    let payload = {};
    try {
        payload = JSON.parse(event.data || "{}");
    } catch (err) {
        return;
    }

    switch (payload.type) {
        case "pong":
            return;
        case "send": {
            const messageData = payload.data || {};
            saveMessageToMemoryCache(ROOM_KEY, messageData);
            addMessage(messageData);
            return;
        }
        case "edit": {
            const editedData = payload.data || {};
            saveMessageToMemoryCache(ROOM_KEY, {
                id: editedData.id,
                message: editedData.message,
                message_type: editedData.message_type,
                edited: editedData.edited,
            });
            updateMessage(editedData);
            return;
        }
        case "delete":
            saveMessageToMemoryCache(ROOM_KEY, { id: payload.id, is_deleted: true });
            markMessageDeleted(payload.id);
            return;

        case "delivered":
            handleDeliveredStatus(payload);
            return;
        case "seen":
            handleSeenStatus(payload);
            return;
        case "presence_update":
            handlePresenceUpdate(payload.data || {});
            return;
        case "unread_update":
            handleUnreadPayload(payload.data || {});
            return;
        case "sidebar_update":
            updateSidebarFromEvent(payload.data || {});
            return;
        case "members_added":
            handleMembersAdded(payload.data || {});
            return;
        case "group_updated":
            handleGroupUpdated(payload.data || {});
            return;
        case "member_removed":
            handleMemberRemoved(payload.data || {});
            return;
        case "member_left":
            handleMemberLeft(payload.data || {});
            return;
        case "pin_message":
            handlePinMessageEvent(payload.data || {});
            return;
        case "unpin_message":
            handleUnpinMessageEvent(payload.data || {});
            return;
        case "typing":
            handleTypingEvent(payload.data || {});
            return;
        case "error":
            showToast(payload.message || "Chat action failed", "error");
            return;
        default:
            return;
    }
}

function initSocket() {
    if (isOffline()) return;
    if (!ROOM_KEY) return;

    socketUrl = buildSocketUrlForRoom(ROOM_KEY);
    if (!socketUrl) return;

    if (
        roomSubscriptionManager
        && typeof roomSubscriptionManager.subscribeRoom === "function"
    ) {
        if (typeof roomSubscriptionManager.configure === "function") {
            roomSubscriptionManager.configure({ maxRooms: MAX_LAZY_ROOM_SUBSCRIPTIONS });
        }

        activeRoomSubscription = roomSubscriptionManager.subscribeRoom(String(ROOM_KEY), {
            url: socketUrl,
            onConnected: (connectedSocket) => {
                socket = connectedSocket;
                handleSocketConnected();
            },
            onDisconnected: () => {
                handleSocketDisconnected();
            },
            onReconnectAttempt: () => {
                handleSocketReconnectAttempt();
            },
            onMessage: (messageEvent) => {
                handleSocketMessage(messageEvent);
            },
        });

        if (typeof roomSubscriptionManager.trackRecentRooms === "function") {
            roomSubscriptionManager.trackRecentRooms(String(ROOM_KEY));
        }

        socket = (
            activeRoomSubscription
            && typeof activeRoomSubscription.getSocket === "function"
        ) ? activeRoomSubscription.getSocket() : null;

        if (socket && socket.readyState === WebSocket.OPEN) {
            handleSocketConnected();
        } else {
            setConnectionBannerVisible(false);
        }
        return;
    }

    if (connectionManager && typeof connectionManager.connectSocket === "function") {
        connectionManager.onConnected = (connectedSocket) => {
            socket = connectedSocket;
            handleSocketConnected();
        };
        connectionManager.onDisconnected = () => {
            handleSocketDisconnected();
        };
        connectionManager.onReconnectAttempt = () => {
            handleSocketReconnectAttempt();
        };
        connectionManager.onMessage = (messageEvent) => {
            handleSocketMessage(messageEvent);
        };

        socket = connectionManager.connectSocket(socketUrl);
        if (socket && socket.readyState === WebSocket.OPEN) {
            handleSocketConnected();
        } else {
            setConnectionBannerVisible(false);
        }
        return;
    }

    socket = new WebSocket(socketUrl);
    socket.onopen = () => {
        handleSocketConnected();
    };
    socket.onerror = () => {
        // handled by onclose reconnect loop
    };
    socket.onclose = () => {
        handleSocketDisconnected();
        if (!shouldReconnectSocket || !ROOM_KEY) return;
        if (reconnectTimer) return;

        const reconnectDelay = reconnectDelayMs || 1000;
        handleSocketReconnectAttempt();
        reconnectTimer = setTimeout(() => {
            reconnectTimer = null;
            if (!socket || socket.readyState === WebSocket.CLOSED) {
                initSocket();
            }
        }, reconnectDelay);
        reconnectDelayMs = Math.min(reconnectDelay * 2, 10000);
    };
    socket.onmessage = (event) => {
        handleSocketMessage(event);
    };
}

function startSocketHeartbeat() {
    stopSocketHeartbeat();
    heartbeatTimer = setInterval(() => {
        if (!socket || socket.readyState !== WebSocket.OPEN) return;
        socket.send(JSON.stringify({ action: "ping" }));
    }, 4000);
}

function stopSocketHeartbeat() {
    if (heartbeatTimer) {
        clearInterval(heartbeatTimer);
        heartbeatTimer = null;
    }
}

function sendSocketPayload(payload) {
    if (isOffline()) {
        setConnectionBannerVisible(true);
        return false;
    }
    if (!socket || socket.readyState !== WebSocket.OPEN) {
        pendingOutgoingMessages.push(payload);
        if (!socket || socket.readyState === WebSocket.CLOSED) {
            reconnectSocketForCurrentRoom();
        }
        return false;
    }
    socket.send(JSON.stringify(payload));
    return true;
}

function flushPendingOutgoingMessages() {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    if (!pendingOutgoingMessages.length) return;

    const queue = pendingOutgoingMessages.slice();
    pendingOutgoingMessages = [];
    queue.forEach((item) => socket.send(JSON.stringify(item)));
}

function sendPresenceStatus(status) {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    socket.send(JSON.stringify({ action: "presence", status }));
}

function canUseTypingIndicator() {
    return Boolean(ROOM_KEY) && (CHAT_TYPE === "private" || CHAT_TYPE === "group");
}

function sendTypingState(isTyping, force = false) {
    if (!canUseTypingIndicator()) return;
    if (!socket || socket.readyState !== WebSocket.OPEN) return;

    const now = Date.now();
    if (!force) {
        if (isTyping && typingLocalActive && now - typingLastSentAt < TYPING_PING_INTERVAL_MS) return;
        if (!isTyping && !typingLocalActive) return;
    }

    socket.send(JSON.stringify({ action: "typing", is_typing: isTyping ? 1 : 0 }));
    typingLocalActive = isTyping;
    typingLastSentAt = now;
}

function stopLocalTyping(force = false) {
    if (typingLocalTimer) {
        clearTimeout(typingLocalTimer);
        typingLocalTimer = null;
    }
    sendTypingState(false, force);
}

function scheduleLocalTypingStop() {
    if (typingLocalTimer) clearTimeout(typingLocalTimer);
    typingLocalTimer = setTimeout(() => {
        sendTypingState(false, true);
    }, TYPING_STOP_DELAY_MS);
}

function handleLocalTypingInput(value) {
    if (!canUseTypingIndicator()) return;
    const hasText = String(value || "").trim().length > 0;
    if (!hasText) {
        stopLocalTyping();
        return;
    }
    sendTypingState(true, false);
    scheduleLocalTypingStop();
}

function initTypingInputBindings() {
    const input = document.getElementById("chat-input");
    if (!input) return;

    if (input._typingInputHandler) {
        input.removeEventListener("input", input._typingInputHandler);
    }
    input._typingInputHandler = (event) => {
        handleLocalTypingInput(event.target.value);
    };
    input.addEventListener("input", input._typingInputHandler);

    if (input._typingBlurHandler) {
        input.removeEventListener("blur", input._typingBlurHandler);
    }
    input._typingBlurHandler = () => stopLocalTyping(true);
    input.addEventListener("blur", input._typingBlurHandler);
}

function pruneTypingParticipants() {
    const now = Date.now();
    Array.from(typingParticipants.entries()).forEach(([userId, row]) => {
        if (!row || now > Number(row.expiresAt || 0)) {
            typingParticipants.delete(userId);
        }
    });
}

function syncTypingHeaderStatus(typingText = "") {
    const headerStatus = document.getElementById("chatHeaderStatus");
    if (!headerStatus) return;

    if (typingText) {
        headerStatus.dataset.typingOverride = "1";
        headerStatus.textContent = CHAT_TYPE === "private" ? "Typing..." : typingText;
        return;
    }

    if (headerStatus.dataset.typingOverride !== "1") return;
    headerStatus.dataset.typingOverride = "0";

    if (CHAT_TYPE === "private" && String(headerStatus.dataset.chatUserId || "")) {
        const status = (headerStatus.dataset.presenceStatus || "offline").toLowerCase();
        const lastSeen = headerStatus.dataset.lastSeen || "";
        headerStatus.textContent = getPresenceText(status, lastSeen);
    } else if (CHAT_TYPE === "group") {
        headerStatus.textContent = "Group Chat";
    }
}

function ensureTypingIndicatorNode() {
    const box = document.getElementById("chat-box");
    if (!box) return null;

    let node = document.getElementById("typingIndicatorRow");
    if (!node) {
        node = document.createElement("div");
        node.id = "typingIndicatorRow";
        node.className = "typing-indicator";
        node.hidden = true;
        node.innerHTML = `
            <div class="message-content">
                <div class="typing-label" id="typingIndicatorLabel">Typing...</div>
                <div class="message-bubble">
                    <div class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></div>
                </div>
            </div>
        `;
    }

    if (node.parentElement !== box) {
        box.appendChild(node);
    }
    return node;
}

function renderTypingIndicator() {
    pruneTypingParticipants();
    const node = ensureTypingIndicatorNode();
    if (!node) return;

    const entries = Array.from(typingParticipants.values());
    if (!entries.length) {
        node.hidden = true;
        syncTypingHeaderStatus("");
        syncEmptyMessageState();
        return;
    }

    const labelNode = document.getElementById("typingIndicatorLabel");
    let text = "Typing...";
    if (CHAT_TYPE === "group") {
        if (entries.length === 1) text = `${entries[0].name} is typing...`;
        else text = `${entries[0].name} and ${entries.length - 1} others are typing...`;
    }

    if (labelNode) labelNode.textContent = text;
    node.hidden = false;
    node.dataset.typingCount = String(entries.length);
    syncTypingHeaderStatus(text);
    syncEmptyMessageState();

    const box = document.getElementById("chat-box");
    if (!box) return;
    box.appendChild(node);
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 140;
    if (nearBottom) scrollToBottom();
}

function scheduleTypingCleanup() {
    if (typingCleanupTimer) return;
    typingCleanupTimer = setInterval(() => {
        pruneTypingParticipants();
        renderTypingIndicator();
        if (!typingParticipants.size) {
            clearInterval(typingCleanupTimer);
            typingCleanupTimer = null;
        }
    }, 900);
}

function resetRemoteTypingState() {
    typingParticipants.clear();
    if (typingCleanupTimer) {
        clearInterval(typingCleanupTimer);
        typingCleanupTimer = null;
    }
    const row = document.getElementById("typingIndicatorRow");
    if (row) row.hidden = true;
    syncTypingHeaderStatus("");
    syncEmptyMessageState();
}

function handleTypingEvent(data) {
    if (!canUseTypingIndicator()) return;
    const userId = String(data.user_id || "");
    if (!userId || userId === String(CURRENT_USER_ID || "")) return;
    if (String(data.room_key || "") && String(data.room_key) !== String(ROOM_KEY || "")) return;

    const raw = data.is_typing;
    const isTyping = raw === true || String(raw).toLowerCase() === "1" || String(raw).toLowerCase() === "true";
    if (isTyping) {
        typingParticipants.set(userId, {
            name: String(data.sender_name || "Someone"),
            expiresAt: Date.now() + REMOTE_TYPING_TTL_MS,
        });
        scheduleTypingCleanup();
    } else {
        typingParticipants.delete(userId);
    }
    renderTypingIndicator();
}

function sendMessage() {
    if (!requireOnlineAction()) return;
    const input = document.getElementById("chat-input");
    if (!input) return;
    // Preserve raw input; only trim for normal text messages.
    const raw = input.value || "";

    if (pendingAttachment && pendingAttachment.file) {
        if (!UPLOAD_URL || !ROOM_KEY) {
            showToast("Chat is not ready for file upload.", "warn");
            return;
        }
        const file = pendingAttachment.file;
        const caption = input.value || ""; // Get the caption from input
        const tempId = renderUploadPlaceholder(file.name, caption);
        uploadFileWithProgress(file, caption, tempId);
        clearPendingAttachment();
        input.value = "";
        input.style.height = "26px";
        stopLocalTyping(true);
        clearReplyContext();
        return;
    }

    if (!raw) {
        stopLocalTyping();
        return;
    }

    // Determine message type based on Code Mode toggle
    const messageType = isCodeMode ? "code" : "text";
    const messageToSend = isCodeMode ? raw : raw.trim();

    if (!messageToSend) {
        stopLocalTyping();
        return;
    }

    const payload = {
        action: "send",
        message: messageToSend,
        message_type: messageType,
    };
    if (replyContext && replyContext.id) {
        payload.reply = {
            id: Number(replyContext.id),
            sender: replyContext.sender,
            preview: replyContext.preview,
            is_deleted: false
        };
    }
    sendSocketPayload(payload);
    input.value = "";
    input.style.height = "26px";
    stopLocalTyping(true);
    clearReplyContext();
}

function sendFile() {
    if (!requireOnlineAction()) return;
    const input = document.getElementById("file-input");
    if (!input || !input.files || !input.files[0]) return;
    setPendingAttachment(input.files[0]);
    input.value = "";
}

function toggleCodeMode() {
    isCodeMode = !isCodeMode;
    const btn = document.getElementById("codeModeBtn");
    if (btn) {
        btn.classList.toggle("active", isCodeMode);
        btn.setAttribute("aria-pressed", isCodeMode);
    }
}

function setPendingAttachment(file) {
    if (!file) return;
    if (pendingAttachmentObjectUrl) {
        URL.revokeObjectURL(pendingAttachmentObjectUrl);
        pendingAttachmentObjectUrl = "";
    }
    pendingAttachment = { file };
    if ((file.type || "").toLowerCase().startsWith("image/")) {
        pendingAttachmentObjectUrl = URL.createObjectURL(file);
    }
    updateComposerAttachmentPreview();
    const input = document.getElementById("chat-input");
    if (input) input.focus();
}

function clearPendingAttachment() {
    if (pendingAttachmentObjectUrl) {
        URL.revokeObjectURL(pendingAttachmentObjectUrl);
        pendingAttachmentObjectUrl = "";
    }
    pendingAttachment = null;
    const input = document.getElementById("file-input");
    if (input) input.value = "";
    updateComposerAttachmentPreview();
}

function getAttachmentTypeLabel(fileName) {
    const ext = String(fileName || "").split(".").pop().toLowerCase();
    if (ext === "pdf") return "PDF";
    if (["doc", "docx"].includes(ext)) return "DOC";
    if (["xls", "xlsx", "csv"].includes(ext)) return "XLS";
    if (["zip", "rar", "7z"].includes(ext)) return "ZIP";
    return "FILE";
}

function updateComposerAttachmentPreview() {
    const preview = document.getElementById("composerFilePreview");
    const image = document.getElementById("composerFilePreviewImg");
    const icon = document.getElementById("composerFilePreviewIcon");
    const name = document.getElementById("composerFilePreviewName");
    if (!preview || !image || !icon || !name) return;

    const hasAttachment = Boolean(pendingAttachment && pendingAttachment.file);
    preview.hidden = !hasAttachment;
    if (!hasAttachment) {
        image.hidden = true;
        image.removeAttribute("src");
        icon.hidden = false;
        icon.textContent = "FILE";
        name.textContent = "";
        return;
    }

    const file = pendingAttachment.file;
    name.textContent = file.name || "Attachment";
    const isImage = (file.type || "").toLowerCase().startsWith("image/");
    if (isImage && pendingAttachmentObjectUrl) {
        image.hidden = false;
        image.src = pendingAttachmentObjectUrl;
        icon.hidden = true;
    } else {
        image.hidden = true;
        image.removeAttribute("src");
        icon.hidden = false;
        icon.textContent = getAttachmentTypeLabel(file.name);
    }
}

function initComposerAttachment() {
    const removeBtn = document.getElementById("composerFilePreviewRemove");
    if (removeBtn && removeBtn.dataset.bound !== "1") {
        removeBtn.dataset.bound = "1";
        removeBtn.addEventListener("click", clearPendingAttachment);
    }
    updateComposerAttachmentPreview();
}

function uploadFileWithProgress(file, caption, tempId) {
    const xhr = new XMLHttpRequest();
    const formData = new FormData();

    formData.append("file", file);
    formData.append("room_key", ROOM_KEY);
    formData.append("caption", caption);

    xhr.open("POST", UPLOAD_URL, true);
    xhr.setRequestHeader("X-CSRFToken", getCSRFToken());

    const startTime = Date.now();
    let lastLoaded = 0;
    let lastTime = startTime;
    let cancelled = false;

    //  Attach cancel logic
    requestAnimationFrame(() => {
        const cancelBtn = document.getElementById(`upload-cancel-${tempId}`);
        if (!cancelBtn) return;

        cancelBtn.onclick = function () {
            cancelled = true;
            xhr.abort();
            markUploadPlaceholderFailed(tempId, "Upload cancelled", function () {

                // restore uploading UI before retry
                const bubble = document.getElementById(`text-${tempId}`);
                if (bubble) {
                    bubble.innerHTML = `
                        <p class="message-text">Uploading ${escapeHtml(file.name)}...</p>
                        ${caption ? `<p class="message-text">${escapeHtml(caption)}</p>` : ""}
                        <div class="upload-progress-line">
                            <div class="upload-progress-bar" id="upload-progress-${tempId}"></div>
                        </div>
                        <div class="upload-meta-row">
                            <span id="upload-meta-${tempId}" class="upload-meta-text">0%</span>
                            <button class="upload-cancel-btn" id="upload-cancel-${tempId}" title="Cancel">&times;</button>
                        </div>
                    `;
                }

                uploadFileWithProgress(file, caption, tempId);
            });
        };
    });

    xhr.upload.addEventListener("progress", function (event) {
        if (!event.lengthComputable || cancelled) return;

        const percent = Math.min(100, Math.round((event.loaded / event.total) * 100));
        updateUploadPlaceholder(tempId, percent);

        const now = Date.now();
        const elapsed = (now - startTime) / 1000;
        if (elapsed < 1) return;

        const deltaBytes = event.loaded - lastLoaded;
        const deltaTime = (now - lastTime) / 1000;
        if (deltaTime <= 0) return;

        const speed = deltaBytes / deltaTime;
        lastLoaded = event.loaded;
        lastTime = now;
        if (speed <= 0) return;

        const remainingBytes = event.total - event.loaded;
        const remainingSeconds = remainingBytes / speed;

        if (!isFinite(remainingSeconds) || remainingSeconds > 3600) return;

        const speedMB = speed / (1024 * 1024);
        const speedText =
            speedMB >= 1
                ? `${speedMB.toFixed(1)} MB/s`
                : `${(speed / 1024).toFixed(0)} KB/s`;

        let etaText = "";
        if (remainingSeconds < 60) {
            etaText = `${Math.round(remainingSeconds)}s left`;
        } else {
            const m = Math.floor(remainingSeconds / 60);
            const s = Math.round(remainingSeconds % 60);
            etaText = `${m}m ${s}s left`;
        }

        const meta = document.getElementById(`upload-meta-${tempId}`);
        if (meta) {
            meta.textContent = `${percent}% • ${speedText} • ${etaText}`;
        }
    });

    xhr.onreadystatechange = function () {
        if (xhr.readyState !== XMLHttpRequest.DONE || cancelled) return;

        if (xhr.status >= 200 && xhr.status < 300) {
            removeUploadPlaceholder(tempId);

            if (caption) {
                const input = document.getElementById("chat-input");
                if (input) input.value = "";
            }

            return;
        }

        let message = "Upload failed";
        try {
            const errPayload = JSON.parse(xhr.responseText || "{}");
            message = errPayload.error || message;
        } catch (err) { }

        markUploadPlaceholderFailed(tempId, message, function () {

            // Restore uploading UI
            const bubble = document.getElementById(`text-${tempId}`);
            if (bubble) {
                bubble.innerHTML = `
                <p class="message-text">Uploading ${escapeHtml(file.name)}...</p>
                ${caption ? `<p class="message-text">${escapeHtml(caption)}</p>` : ""}
                <div class="upload-progress-line">
                    <div class="upload-progress-bar" id="upload-progress-${tempId}"></div>
                </div>
                <div class="upload-meta-row">
                    <span id="upload-meta-${tempId}" class="upload-meta-text">0%</span>
                    <button class="upload-cancel-btn" id="upload-cancel-${tempId}" title="Cancel">&times;</button>
                </div>
            `;
            }

            uploadFileWithProgress(file, caption, tempId);
        });
    };

    xhr.send(formData);
}
function addMessage(msg) {
    const box = document.getElementById("chat-box");
    if (!box) return;

    const stableId = String(msg.id || msg.redis_id);
    if (!stableId) return;
    saveMessageToMemoryCache(ROOM_KEY, { ...msg, id: stableId });
    const senderId = String(msg.sender_id || "");
    if (senderId) {
        typingParticipants.delete(senderId);
        renderTypingIndicator();
    }
    const isMe = isMessageMine(msg);
    const statusMarkup = getStatusMarkup(stableId, isMe, msg);

    // Render differently for code messages
    const mtype = msg.message_type || msg.messageType || "text";
    let bubbleHtml = "";

    // FILE OR IMAGE MESSAGE
    if (msg.file_url) {

        const isImage = /\.(jpg|jpeg|png|gif|webp)$/i.test(msg.file_url);

        const fileHtml = isImage
            ? `<div class="message-image">
                    <img src="${escapeHtml(msg.file_url)}"
                         alt="attachment"
                         loading="lazy"
                         onerror="retryChatImage(this)">
               </div>`
            : `<a href="${escapeHtml(msg.file_url)}"
                class="message-file"
                target="_blank"
                rel="noopener">
                    <span>${escapeHtml(msg.file_name || "Attachment")}</span>
            </a>`;

        let captionHtml = "";

        if (msg.message) {
            if (mtype === "code") {
                captionHtml = renderCodeBlock(msg.message, stableId);
            } else {
                captionHtml = `<p class="message-text">
                                ${linkifyText(escapeHtml(msg.message))}
                            </p>`;
            }
        }

        bubbleHtml = fileHtml + captionHtml;
    }
    else if (mtype === "code") {
        bubbleHtml = renderCodeBlock(msg.message || "", stableId);
    }
    else {
        bubbleHtml = `<p class="message-text">
                        ${linkifyText(escapeHtml(msg.message || ""))}
                    </p>`;
    }
    const wrapper = createMessageWrapper({
        stableId,
        isMe,
        sender: getSenderName(msg),
        messageType: mtype,
        bubbleHtml: bubbleHtml,
        hasText: Boolean((msg.message || "").trim()),
        isDeleted: false,
        isEdited: Boolean(msg.edited),
        time: msg.time ?? formatTime(new Date()),
        createdAt: msg.created_at || new Date().toISOString(),
        deliveredAt: msg.delivered_at || "",
        seenAt: msg.seen_at || "",
        isForwarded: Boolean(msg.is_forwarded),
        reply: msg.reply || null,
        statusMarkup,
        profileImage: msg.profile_image || "",
    });

    box.appendChild(wrapper);
    applyPendingStatusForMessage(stableId);
    normalizeExistingMessageLinks();
    insertDateSeparators();
    syncEmptyMessageState();
    scrollToBottom();
    saveCurrentRoomSnapshotToMemoryCache();

    if (!isMe && CHAT_TYPE === "private") {
        pendingDeliveredIds.add(Number(stableId));
        pendingSeenIds.add(Number(stableId));
        sendDeliveredStatus();
        sendSeenStatus();
    }
}
function retryChatImage(img) {

    const baseUrl = img.src.split("?")[0];

    let retries = parseInt(img.dataset.retry || "0");

    if (retries >= 3) return;

    retries += 1;
    img.dataset.retry = retries;

    setTimeout(() => {
        img.src = baseUrl + "?r=" + Date.now();
    }, 300);
}

function addFileMessage(msg) {
    const box = document.getElementById("chat-box");
    if (!box) return;

    const stableId = msg.redis_id || msg.id;
    if (!stableId) return;
    saveMessageToMemoryCache(ROOM_KEY, { ...msg, id: String(stableId) });
    const senderId = String(msg.sender_id || "");
    if (senderId) {
        typingParticipants.delete(senderId);
        renderTypingIndicator();
    }
    const isMe = isMessageMine(msg);
    const statusMarkup = getStatusMarkup(stableId, isMe, msg);
    const isImage = /\.(jpg|jpeg|png|gif|webp)$/i.test(msg.file_url || "");
    const fileHtml = isImage
        ? `<div class="message-image"><img src="${escapeHtml(msg.file_url || "")}" alt="attachment"></div>`
        : `<a href="${escapeHtml(msg.file_url || "")}" class="message-file" target="_blank" rel="noopener"><span>${escapeHtml(msg.file_name || "Attachment")}</span></a>`;
    const mtype = msg.message_type || msg.messageType || "text";

    let captionHtml = "";
    if (msg.message) {
        if (mtype === "code") {
            captionHtml = renderCodeBlock(msg.message, stableId);
        } else {
            captionHtml = `<p class="message-text">${linkifyText(escapeHtml(msg.message))}</p>`;
        }
    }

    const wrapper = createMessageWrapper({
        stableId,
        isMe,
        sender: getSenderName(msg),
        messageType: msg.message_type || msg.messageType || "text",
        bubbleHtml: `${fileHtml}${captionHtml}`,
        hasText: Boolean(msg.message),
        isDeleted: false,
        isEdited: false,
        time: msg.time || (msg.created_at ? formatTime(new Date(msg.created_at)) : formatTime(new Date())),
        createdAt: msg.created_at || new Date().toISOString(),
        deliveredAt: msg.delivered_at || "",
        seenAt: msg.seen_at || "",
        isForwarded: false,
        reply: null,
        statusMarkup,
    });

    box.appendChild(wrapper);
    applyPendingStatusForMessage(stableId);
    normalizeExistingMessageLinks();
    insertDateSeparators();
    syncEmptyMessageState();
    scrollToBottom();
    saveCurrentRoomSnapshotToMemoryCache();

    if (!isMe && CHAT_TYPE === "private") {
        pendingDeliveredIds.add(Number(stableId));
        pendingSeenIds.add(Number(stableId));
        sendDeliveredStatus();
        sendSeenStatus();
    }
}

function updateMessage(msg) {
    const bubble = document.getElementById(`text-${msg.id}`);
    if (!bubble) return;
    const metaHtml = bubble.querySelector(".message-meta")?.outerHTML || "";
    bubble.classList.remove("is-deleted");
    const wrapper = bubble.closest('.message-wrapper');
    // Prefer message_type from server payload; fall back to DOM dataset
    const mtype = msg.message_type || (wrapper ? (wrapper.dataset.messageType || "text") : "text");
    if (wrapper && msg.message_type) {
        wrapper.dataset.messageType = mtype;
    }

    if (mtype === "code") {
        bubble.innerHTML = renderCodeBlock(msg.message || "", msg.id) + metaHtml;
    } else {
        bubble.innerHTML = `<p class="message-text">${linkifyText(escapeHtml(msg.message || ""))}</p>${metaHtml}`;
    }
    applyMessageBubbleLayoutClasses(wrapper);
    normalizeExistingMessageLinks();
    saveMessageToMemoryCache(ROOM_KEY, {
        id: msg.id,
        message: msg.message,
        message_type: msg.message_type,
        edited: true,
    });
    saveCurrentRoomSnapshotToMemoryCache();
}
function markMessageDeleted(id) {
    const wrapper = document.getElementById(`msg-${id}`);
    const bubble = document.getElementById(`text-${id}`);
    if (!wrapper || !bubble) return;
    const metaHtml = bubble.querySelector(".message-meta")?.outerHTML || "";
    wrapper.dataset.isDeleted = "1";
    wrapper.dataset.hasText = "0";
    if (wrapper.dataset.isPinned === "1") {
        wrapper.dataset.isPinned = "0";
        removePinnedChipByMessageId(id);
    }
    bubble.classList.add("is-deleted");
    bubble.innerHTML = `<p class="deleted-text">This message was deleted</p>${metaHtml}`;
    applyMessageBubbleLayoutClasses(wrapper);
    saveMessageToMemoryCache(ROOM_KEY, { id, is_deleted: true });
    saveCurrentRoomSnapshotToMemoryCache();
}

function sendDeliveredStatus() {
    if (CHAT_TYPE !== "private") return;
    if (!pendingDeliveredIds.size) return;
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    const ids = Array.from(pendingDeliveredIds);
    socket.send(JSON.stringify({ action: "delivered", ids }));
    pendingDeliveredIds.clear();
}

function sendSeenStatus() {
    if (CHAT_TYPE !== "private" || !isUserActive) return;
    if (!pendingSeenIds.size) return;
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    const ids = Array.from(pendingSeenIds);
    socket.send(JSON.stringify({ action: "seen", ids }));
    pendingSeenIds.clear();
}

function handleDeliveredStatus(payload) {
    const ids = payload.ids || [];
    ids.forEach((id) => {
        const wrapper = document.getElementById(`msg-${id}`);
        if (!wrapper) {
            queuePendingRenderedStatus(id, "delivered");
            return;
        }
        if (wrapper.dataset.me !== "1") return;
        const statusEl = document.getElementById(`status-${id}`);
        if (!statusEl || statusEl.classList.contains("seen")) return;
        statusEl.textContent = DOUBLE_TICK;
        statusEl.classList.add("delivered");
    });
}

function handleSeenStatus(payload) {
    const ids = payload.ids || [];
    ids.forEach((id) => {
        const wrapper = document.getElementById(`msg-${id}`);
        if (!wrapper) {
            queuePendingRenderedStatus(id, "seen");
            return;
        }
        if (wrapper.dataset.me !== "1") return;
        const statusEl = document.getElementById(`status-${id}`);
        if (!statusEl) return;
        statusEl.textContent = DOUBLE_TICK;
        statusEl.classList.remove("delivered");
        statusEl.classList.add("seen");
    });
}

function handleUnreadPayload(data) {
    applyUnreadBadges(data.private || {}, data.group || {}, data.filters || {});
}

function applyUnreadBadges(privateCounts = {}, groupCounts = {}, filterCounts = {}) {
    const activePrivateId = String(CHAT_TARGET_ID || "");
    const activeGroupKey = String(ROOM_KEY || "");

    document.querySelectorAll("[data-unread-private]").forEach((node) => {
        const userId = String(node.dataset.unreadPrivate || "");
        let count = Number(privateCounts[userId] || 0);
        if (CHAT_TYPE === "private" && activePrivateId && userId === activePrivateId) {
            count = 0;
        }
        setBadgeCount(node, count);
    });

    document.querySelectorAll("[data-unread-group]").forEach((node) => {
        const roomKey = String(node.dataset.unreadGroup || "");
        let count = Number(groupCounts[roomKey] || 0);
        if (CHAT_TYPE === "group" && activeGroupKey && roomKey === activeGroupKey) {
            count = 0;
        }
        setBadgeCount(node, count);
    });

    document.querySelectorAll("[data-filter-unread]").forEach((node) => {
        const key = String(node.dataset.filterUnread || "");
        const count = Number(filterCounts[key] || 0);
        setBadgeCount(node, count);
    });
}

function refreshUnreadBadges() {
    if (!UNREAD_COUNTS_URL) return;
    fetch(UNREAD_COUNTS_URL, { credentials: "same-origin" })
        .then((res) => res.json())
        .then((data) => {
            applyUnreadBadges(data.private || {}, data.group || {}, data.filters || {});
        })
        .catch(() => { });
}

function initUnreadBadges() {
    // WebSocket unread events are authoritative; avoid recurring HTTP polling.
    applyUnreadBadges(INITIAL_PRIVATE_UNREAD_COUNTS, INITIAL_GROUP_UNREAD_COUNTS, INITIAL_FILTER_UNREAD_COUNTS);
    stopUnreadTimer();
}

function stopUnreadTimer() {
    if (unreadCountsTimer) {
        clearInterval(unreadCountsTimer);
        unreadCountsTimer = null;
    }
}

function normalizeFilterValue(rawValue) {
    const normalized = String(rawValue || "").trim().toLowerCase();
    if (normalized === "personal" || normalized === "groups") return normalized;
    if (normalized === "all") return "all";
    return "all";
}

function getFilterFromUrl(url) {
    try {
        const absolute = new URL(url, window.location.origin);
        return normalizeFilterValue(absolute.searchParams.get("filter"));
    } catch (err) {
        return normalizeFilterValue(SELECTED_FILTER);
    }
}

function buildCurrentUrlWithFilter(filterValue) {
    const absolute = new URL(window.location.pathname + window.location.search, window.location.origin);
    absolute.searchParams.set("filter", normalizeFilterValue(filterValue));
    return `${absolute.pathname}${absolute.search}`;
}

function syncFilterButtons(filterValue) {
    const activeFilter = normalizeFilterValue(filterValue);
    document.querySelectorAll("a[data-filter-link]").forEach((node) => {
        const nodeFilter = getFilterFromUrl(node.getAttribute("href") || "");
        node.classList.toggle("active", nodeFilter === activeFilter);
    });
}

function syncChatLinksFilter(filterValue) {
    const activeFilter = normalizeFilterValue(filterValue);
    document.querySelectorAll("a[data-chat-link]").forEach((node) => {
        const href = node.getAttribute("href");
        if (!href) return;
        try {
            const absolute = new URL(href, window.location.origin);
            absolute.searchParams.set("filter", activeFilter);
            node.setAttribute("href", `${absolute.pathname}${absolute.search}`);
        } catch (err) {
            // Keep original href if parsing fails.
        }
    });
}

function applySidebarVisibility() {
    const activeFilter = normalizeFilterValue(SELECTED_FILTER);
    const searchTerm = String(document.getElementById("search-users")?.value || "").trim().toLowerCase();

    document.querySelectorAll(".user-item[data-type='user'], .user-item[data-type='group']").forEach((item) => {
        const itemType = String(item.dataset.type || "").toLowerCase();
        const matchesFilter =
            activeFilter === "all"
            || (activeFilter === "personal" && itemType === "user")
            || (activeFilter === "groups" && itemType === "group");

        const name = (item.querySelector(".user-name")?.textContent || "").toLowerCase();
        const matchesSearch = !searchTerm || name.includes(searchTerm);
        item.style.display = matchesFilter && matchesSearch ? "" : "none";
    });
}

function syncSidebarFilterState() {
    SELECTED_FILTER = normalizeFilterValue(SELECTED_FILTER);
    syncFilterButtons(SELECTED_FILTER);
    syncChatLinksFilter(SELECTED_FILTER);
    applySidebarVisibility();
}

function hasSidebarRowsForFilter(filterValue) {
    const activeFilter = normalizeFilterValue(filterValue);
    if (activeFilter === "personal") {
        return Boolean(document.querySelector('.user-item[data-type="user"]'));
    }
    if (activeFilter === "groups") {
        return Boolean(document.querySelector('.user-item[data-type="group"]'));
    }
    return Boolean(document.querySelector('.user-item[data-type="user"], .user-item[data-type="group"]'));
}

function getCurrentChatPath() {
    if (CHAT_TYPE === "group" && ROOM_KEY) {
        return normalizeUrlForCache(`/chat/group/${encodeURIComponent(ROOM_KEY)}/`);
    }
    if (CHAT_TYPE === "private" && CHAT_TARGET_ID) {
        return normalizeUrlForCache(`/chat/${encodeURIComponent(CHAT_TARGET_ID)}/`);
    }
    return normalizeUrlForCache(CHAT_HOME_URL || "/chat/");
}

function syncActiveSidebarChat() {
    document.querySelectorAll(".user-item.active").forEach((node) => node.classList.remove("active"));

    if (CHAT_TYPE === "group" && ROOM_KEY) {
        const row = document.querySelector(`.user-item[data-type="group"][data-room-key="${cssEscape(String(ROOM_KEY))}"]`);
        if (row) row.classList.add("active");
        return;
    }

    if (CHAT_TYPE === "private" && CHAT_TARGET_ID) {
        const row = document.querySelector(`.user-item[data-type="user"][data-user-id="${cssEscape(String(CHAT_TARGET_ID))}"]`);
        if (row) row.classList.add("active");
    }
}

function isSidebarRowPinned(row) {
    return String(row?.dataset?.isPinned || "0") === "1";
}

function syncSidebarRowPinClass(row) {
    if (!row) return;
    row.classList.toggle("is-pinned", isSidebarRowPinned(row));
}

function moveSidebarRowByPriority(row, container) {
    if (!row || !container) return;
    syncSidebarRowPinClass(row);

    const rows = Array.from(container.querySelectorAll(".user-item"));
    if (isSidebarRowPinned(row)) {
        // Pinned chats should never drop below unpinned chats.
        const firstUnpinned = rows.find((node) => String(node.dataset.isPinned || "0") !== "1");
        if (!firstUnpinned) return;

        const rowIndex = rows.indexOf(row);
        const firstUnpinnedIndex = rows.indexOf(firstUnpinned);
        if (rowIndex > firstUnpinnedIndex) {
            container.insertBefore(row, firstUnpinned);
        }
        return;
    }

    // Move unpinned rows to the top of the unpinned section (below pinned chats).
    const firstUnpinnedSibling = rows
        .find((node) => node !== row && String(node.dataset.isPinned || "0") !== "1");
    if (firstUnpinnedSibling) {
        container.insertBefore(row, firstUnpinnedSibling);
    } else {
        container.appendChild(row);
    }
}

function updateSidebarFromEvent(data) {
    const roomKey = String(data.room_key || "");
    if (!roomKey) return;
    const selector = `.user-item[data-room-key="${cssEscape(roomKey)}"]`;
    const row = document.querySelector(selector);
    if (!row) return;

    const statusNode = row.querySelector(".user-status");
    const timeNode = row.querySelector(".last-time");
    if (statusNode && typeof data.message_preview === "string") {
        statusNode.textContent = data.message_preview.trim() || "No messages yet";
    }
    if (timeNode && data.time) timeNode.textContent = data.time;

    const parent = row.closest("#groupsListContainer, #directListContainer");
    if (parent) moveSidebarRowByPriority(row, parent);

    // Sidebar markup is cached per URL; clear cache so pin/order state stays consistent on navigation.
    chatCache.clear();
}

function syncPinChatActionButton() {
    const button = document.getElementById("pinChatActionBtn");
    if (!button) return;
    button.dataset.isPinned = IS_CHAT_PINNED ? "1" : "0";
    button.textContent = IS_CHAT_PINNED ? "Unpin Chat" : "Pin Chat";
}

function getPinnedMessageStore() {
    const strip = document.getElementById("pinnedMessagesStrip");
    if (!strip) return null;
    return document.getElementById("pinnedMessagesData") || strip;
}

function getPinnedMessageNodes() {
    const store = getPinnedMessageStore();
    if (!store) return [];
    return Array.from(store.querySelectorAll("[data-pinned-message-id]"));
}

function getPinnedPreviewFromNode(node) {
    if (!node) return "Attachment";
    const raw = String(node.dataset.pinnedPreview || node.textContent || "Attachment").trim();
    if (!raw) return "Attachment";
    return raw.length > 120 ? `${raw.slice(0, 117)}...` : raw;
}

function setActivePinnedByIndex(nextIndex) {
    const items = getPinnedMessageNodes();
    if (!items.length) {
        activePinnedMessageIndex = 0;
        return;
    }
    const total = items.length;
    activePinnedMessageIndex = ((nextIndex % total) + total) % total;
}

function syncPinnedStripVisibility() {
    const strip = document.getElementById("pinnedMessagesStrip");
    if (!strip) return;
    const previewNode = document.getElementById("activePinnedPreview");
    const countNode = document.getElementById("pinnedMessagesCounter");
    const controls = document.getElementById("pinnedStripControls");
    const prevBtn = document.getElementById("pinnedPrevBtn");
    const nextBtn = document.getElementById("pinnedNextBtn");

    const items = getPinnedMessageNodes();
    const total = items.length;
    strip.hidden = total === 0;

    if (!total) {
        strip.dataset.activePinnedMessageId = "";
        if (previewNode) previewNode.textContent = "";
        if (countNode) countNode.textContent = "0/0";
        if (controls) controls.hidden = true;
        return;
    }

    setActivePinnedByIndex(activePinnedMessageIndex);
    const active = items[activePinnedMessageIndex];
    const activeId = String(active.dataset.pinnedMessageId || "");
    strip.dataset.activePinnedMessageId = activeId;

    if (previewNode) previewNode.textContent = getPinnedPreviewFromNode(active);
    if (countNode) countNode.textContent = `${activePinnedMessageIndex + 1}/${total}`;

    const showControls = total > 1;
    if (controls) controls.hidden = !showControls;
    if (prevBtn) prevBtn.disabled = !showControls;
    if (nextBtn) nextBtn.disabled = !showControls;
}

function removePinnedChipByMessageId(messageId) {
    const stableId = String(messageId || "");
    if (!stableId) return;

    const wrapper = document.getElementById(`msg-${stableId}`);
    if (wrapper) wrapper.dataset.isPinned = "0";

    const store = getPinnedMessageStore();
    if (!store) return;
    const itemsBefore = getPinnedMessageNodes();
    const removedIndex = itemsBefore.findIndex((node) => String(node.dataset.pinnedMessageId || "") === stableId);
    const chip = store.querySelector(`[data-pinned-message-id="${cssEscape(stableId)}"]`);
    if (chip) chip.remove();
    const itemsAfter = getPinnedMessageNodes();
    if (!itemsAfter.length) {
        activePinnedMessageIndex = 0;
    } else if (removedIndex > -1 && activePinnedMessageIndex >= itemsAfter.length) {
        activePinnedMessageIndex = itemsAfter.length - 1;
    }
    syncPinnedStripVisibility();
}

function upsertPinnedChip(data) {
    const stableId = String(data.message_id || "");
    if (!stableId) return;

    const wrapper = document.getElementById(`msg-${stableId}`);
    if (wrapper) wrapper.dataset.isPinned = "1";

    const strip = document.getElementById("pinnedMessagesStrip");
    const store = getPinnedMessageStore();
    if (!strip || !store) return;

    let chip = store.querySelector(`[data-pinned-message-id="${cssEscape(stableId)}"]`);
    const textFromWrapper =
        wrapper?.querySelector(".message-text")?.textContent?.trim()
        || wrapper?.querySelector(".message-file span")?.textContent?.trim()
        || "Attachment";
    const preview = getPinnedPreviewFromNode({ dataset: { pinnedPreview: data.preview || textFromWrapper || "Attachment" } });

    if (!chip) {
        chip = document.createElement("button");
        chip.type = "button";
        chip.className = "pinned-message-chip";
        chip.dataset.pinnedMessageId = stableId;
        store.prepend(chip);
    } else {
        store.prepend(chip);
    }

    chip.dataset.pinnedPreview = preview;
    chip.textContent = preview;
    activePinnedMessageIndex = 0;
    syncPinnedStripVisibility();
}

function openActivePinnedMessage() {
    const strip = document.getElementById("pinnedMessagesStrip");
    if (!strip) return;
    const activeId = String(strip.dataset.activePinnedMessageId || "");
    if (!activeId) return;

    jumpToReplyMessage(activeId);

    // Telegram-style flow: after opening one pinned message, surface the next one.
    const total = getPinnedMessageNodes().length;
    if (total > 1) {
        setActivePinnedByIndex(activePinnedMessageIndex + 1);
        syncPinnedStripVisibility();
    }
}

function showPreviousPinnedMessage() {
    const total = getPinnedMessageNodes().length;
    if (total <= 1) return;
    setActivePinnedByIndex(activePinnedMessageIndex - 1);
    syncPinnedStripVisibility();
}

function showNextPinnedMessage() {
    const total = getPinnedMessageNodes().length;
    if (total <= 1) return;
    setActivePinnedByIndex(activePinnedMessageIndex + 1);
    syncPinnedStripVisibility();
}

function handlePinMessageEvent(data) {
    upsertPinnedChip(data || {});
}

function handleUnpinMessageEvent(data) {
    removePinnedChipByMessageId(data.message_id);
}

function applyPresenceSnapshot() {
    Object.keys(PRESENCE_SNAPSHOT || {}).forEach((userId) => {
        applyPresenceToDom(String(userId), PRESENCE_SNAPSHOT[userId] || {});
    });
}

function handlePresenceUpdate(data) {
    const userId = String(data.user_id || "");
    if (!userId) return;
    PRESENCE_SNAPSHOT[userId] = { status: data.status || "offline", last_seen: data.last_seen || null };
    applyPresenceToDom(userId, PRESENCE_SNAPSHOT[userId]);
}

function applyPresenceToDom(userId, presenceData) {
    const status = (presenceData.status || "offline").toLowerCase();
    const lastSeen = presenceData.last_seen || "";

    document.querySelectorAll(`[data-presence-dot="${cssEscape(userId)}"]`).forEach((dot) => {
        dot.classList.remove("active", "idle", "offline");
        if (status === "online") dot.classList.add("active");
        else if (status === "idle") dot.classList.add("idle");
        else dot.classList.add("offline");
    });

    document.querySelectorAll(`[data-presence-text="${cssEscape(userId)}"]`).forEach((node) => {
        node.dataset.lastSeen = lastSeen;
        node.textContent = getPresenceText(status, lastSeen);
    });

    const headerStatus = document.getElementById("chatHeaderStatus");
    if (headerStatus && String(headerStatus.dataset.chatUserId || "") === userId) {
        headerStatus.dataset.presenceStatus = status;
        headerStatus.dataset.lastSeen = lastSeen;
        headerStatus.textContent = getPresenceText(status, lastSeen, true);
    }
}

function getPresenceText(status, lastSeen) {
    if (status === "online") return "Online";
    if (status === "idle") return "Away";
    if (!lastSeen) return "Offline";
    return `Last seen ${formatLastSeen(lastSeen)}`;
}

function formatLastSeen(isoString) {
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return "recently";
    const now = new Date();
    const diffSec = Math.floor((now.getTime() - date.getTime()) / 1000);
    if (diffSec < 60) return "just now";
    if (diffSec < 3600) return `${Math.floor(diffSec / 60)} min ago`;

    const sameDay = now.toDateString() === date.toDateString();
    const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    const isYesterday = yesterday.toDateString() === date.toDateString();
    const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

    if (sameDay) return `today at ${time}`;
    if (isYesterday) return `yesterday at ${time}`;
    return `${date.toLocaleDateString([], { day: "2-digit", month: "short", year: "numeric" })} ${time}`;
}

function handleNavigationClick(event) {
    const anchor = event.target.closest("a[data-chat-link], a[data-filter-link], a.filter-btn, a.user-link");
    if (!anchor) return;
    if (event.defaultPrevented) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const href = anchor.getAttribute("href");
    if (!href || href.startsWith("javascript:") || href.startsWith("#")) return;
    if (anchor.target && anchor.target !== "_self") return;

    event.preventDefault();
    if (anchor.matches("a[data-filter-link], a.filter-btn")) {
        // Filter switching is client-side: keep sidebar DOM and only toggle row visibility.
        SELECTED_FILTER = getFilterFromUrl(href);
        syncSidebarFilterState();
        const nextUrl = buildCurrentUrlWithFilter(SELECTED_FILTER);
        history.pushState({ chat_url: nextUrl }, "", nextUrl);
        if (!hasSidebarRowsForFilter(SELECTED_FILTER)) {
            loadChatPage(nextUrl, { pushState: false, useCache: true, preserveSidebar: false });
        }
        return;
    }

    const roomKeyHint = String(anchor.closest(".user-item")?.dataset?.roomKey || "");
    loadChatPage(href, {
        pushState: true,
        useCache: true,
        preserveSidebar: true,
        roomKeyHint,
    });
}

function normalizeUrlForCache(url) {
    try {
        const absolute = new URL(url, window.location.origin);
        return `${absolute.pathname}${absolute.search}`;
    } catch (err) {
        return url;
    }
}

function loadChatPage(url, options = {}) {
    const opts = {
        pushState: true,
        useCache: true,
        preserveSidebar: false,
        roomKeyHint: "",
        ...options,
    };
    const cacheKey = normalizeUrlForCache(url);
    saveCurrentRoomSnapshotToMemoryCache();

    const sidebarRoot = document.getElementById("chatSidebarRoot");
    const panelRoot = document.getElementById("chatPanelRoot");
    if (!sidebarRoot || !panelRoot) {
        window.location.href = cacheKey;
        return;
    }

    const applyAndMaybePush = (payload, shouldPush) => {
        applyPartialPayload(payload, { preserveSidebar: opts.preserveSidebar });
        const nextUrl = payload.request_path || cacheKey;
        if (shouldPush) history.pushState({ chat_url: nextUrl }, "", nextUrl);
    };

    const roomKey = resolveRoomKeyFromUrl(cacheKey, opts.roomKeyHint);
    let pushed = false;
    let renderedFromMemoryLayer = false;
    if (opts.useCache && chatCache.has(cacheKey)) {
        applyAndMaybePush(chatCache.get(cacheKey), opts.pushState);
        pushed = opts.pushState;
        renderedFromMemoryLayer = true;
    } else {
        if (opts.useCache && roomKey && renderRoomFromMemoryCache(roomKey)) {
            if (opts.pushState) {
                history.pushState({ chat_url: cacheKey }, "", cacheKey);
            }
            pushed = opts.pushState;
            renderedFromMemoryLayer = true;
        }
    }

    if (!opts.preserveSidebar) {
        sidebarRoot.classList.add("chat-loading");
    }
    panelRoot.classList.add("chat-loading");

    const indexedLayerPromise = (
        !renderedFromMemoryLayer
        && opts.useCache
        && roomKey
    ) ? tryRenderRoomFromIndexedCache(roomKey, { requestPath: cacheKey }) : Promise.resolve(false);

    indexedLayerPromise
        .then((renderedFromIndexedLayer) => {
            if (renderedFromIndexedLayer && opts.pushState && !pushed) {
                history.pushState({ chat_url: cacheKey }, "", cacheKey);
                pushed = true;
            }

            if (isOffline()) {
                if (!renderedFromMemoryLayer && !renderedFromIndexedLayer) {
                    showToast(OFFLINE_NOTICE, "warn");
                }
                setConnectionBannerVisible(true);
                return null;
            }

            return fetch(cacheKey, {
                method: "GET",
                credentials: "same-origin",
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                    "X-Chat-Partial": "1",
                },
            })
                .then(async (res) => {
                    const ct = res.headers.get("content-type") || "";
                    if (!res.ok || !ct.includes("application/json")) {
                        throw new Error("full-reload");
                    }
                    return res.json();
                })
                .then((payload) => {
                    chatCache.set(cacheKey, payload);
                    applyAndMaybePush(payload, opts.pushState && !pushed);
                });
        })
        .catch(() => {
            if (isOffline()) return;
            window.location.href = cacheKey;
        })
        .finally(() => {
            if (!opts.preserveSidebar) {
                sidebarRoot.classList.remove("chat-loading");
            }
            panelRoot.classList.remove("chat-loading");
        });
}

function applyPartialPayload(payload, options = {}) {
    const preserveSidebar = Boolean(options.preserveSidebar);
    const sidebarRoot = document.getElementById("chatSidebarRoot");
    const panelRoot = document.getElementById("chatPanelRoot");
    if (!sidebarRoot || !panelRoot) return;

    if (!preserveSidebar) {
        sidebarRoot.innerHTML = payload.sidebar_html || "";
    }
    panelRoot.innerHTML = payload.panel_html || "";

    const configNode = document.getElementById("chat-config-data");
    if (configNode) {
        configNode.textContent = JSON.stringify(payload.chat_config || {});
    }
    loadChatConfig(payload.chat_config || null);
    reInitChatPage({ skipConfigLoad: true });
}

function collectExistingReceivedMessageIds() {
    document.querySelectorAll("#chat-box .message-wrapper[data-me='0'][data-id]").forEach((node) => {
        const id = Number(node.dataset.id || 0);
        if (!id) return;
        pendingDeliveredIds.add(id);
        pendingSeenIds.add(id);
    });
    sendDeliveredStatus();
    sendSeenStatus();
}

function hydrateExistingMessageNodes() {
    document.querySelectorAll("#chat-box .message-wrapper").forEach((wrapper) => {
        if (!wrapper.dataset.id && wrapper.id.startsWith("msg-")) {
            wrapper.dataset.id = wrapper.id.replace("msg-", "");
        }
        if (!wrapper.dataset.me) {
            wrapper.dataset.me = wrapper.classList.contains("sent") ? "1" : "0";
        }
        applyMessageBubbleLayoutClasses(wrapper);
    });
}

function normalizeExistingMessageLinks() {
    document.querySelectorAll("#chat-box .message-bubble a").forEach((link) => {
        link.target = "_blank";
        link.rel = "noopener";
    });
}

function insertDateSeparators() {
    const chatBox = document.getElementById("chat-box");
    if (!chatBox) return;
    chatBox.querySelectorAll(".date-separator").forEach((node) => node.remove());

    let previousDateKey = "";
    const wrappers = chatBox.querySelectorAll(".message-wrapper");
    wrappers.forEach((wrapper) => {
        const createdAt = wrapper.dataset.createdAt || wrapper.dataset.createdat;
        const date = createdAt ? new Date(createdAt) : new Date();
        const dateKey = date.toDateString();
        if (dateKey === previousDateKey) return;

        previousDateKey = dateKey;
        const separator = document.createElement("div");
        separator.className = "date-separator";
        separator.textContent = formatDateSeparatorLabel(date);
        chatBox.insertBefore(separator, wrapper);
    });
}

function formatDateSeparatorLabel(date) {
    const now = new Date();
    const todayKey = now.toDateString();
    const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    const yesterdayKey = yesterday.toDateString();
    const key = date.toDateString();
    if (key === todayKey) return "Today";
    if (key === yesterdayKey) return "Yesterday";
    return date.toLocaleDateString([], { day: "2-digit", month: "short", year: "numeric" });
}

function initializeSearch() {
    const input = document.getElementById("search-users");
    if (!input) return;
    if (input.dataset.bound !== "1") {
        input.dataset.bound = "1";
        input.addEventListener("input", () => {
            applySidebarVisibility();
        });
    }
    applySidebarVisibility();
}

function initializeEnterKey() {
    const input = document.getElementById("chat-input");
    if (!input) return;
    if (input.dataset.bound === "1") return;
    input.dataset.bound = "1";
    input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
            if (isCodeMode) {
                // In code mode: Ctrl+Enter or Cmd+Enter sends
                if (event.ctrlKey || event.metaKey) {
                    event.preventDefault();
                    sendMessage();
                }
                // plain Enter adds newline naturally — do nothing
            } else {
                // Normal mode: plain Enter sends, Shift+Enter adds newline
                if (!event.shiftKey) {
                    event.preventDefault();
                    sendMessage();
                }
            }
        }
    });

    // Auto-grow textarea
    input.addEventListener("input", () => {
        input.style.height = "auto";

        if (!input.value.trim()) {
            input.value = "";
            input.style.height = "26px";
            return;
        }

        input.style.height = Math.min(input.scrollHeight, 120) + "px";
    });
}

function initEmoji() {
    const btn = document.querySelector(".emoji-btn");
    if (!btn) return;
    if (btn.dataset.bound !== "1") {
        btn.dataset.bound = "1";
        btn.setAttribute("aria-expanded", "false");
        btn.addEventListener("click", (event) => {
            event.stopPropagation();
            toggleEmojiPicker();
        });
    }

    if (!globalBindings.emojiDocument) {
        globalBindings.emojiDocument = true;
        document.addEventListener("click", (event) => {
            if (event.target.closest(".emoji-picker") || event.target.closest(".emoji-btn")) return;
            closeEmojiPicker();
        });
    }
}

function toEmoji(code) {
    try {
        return String.fromCodePoint(Number(code));
    } catch (err) {
        return "";
    }
}

function getEmojiPickerMarkup() {
    const nav = EMOJI_CATEGORIES.map(
        (category, index) =>
            `<button type="button" class="emoji-category-btn${index === 0 ? " is-active" : ""}" data-emoji-jump="${category.id}" title="${category.label}" aria-label="${category.label}">${toEmoji(category.iconCode)}</button>`
    ).join("");

    const sections = EMOJI_CATEGORIES.map((category) => {
        const emojis = category.codes
            .map((code) => {
                const emoji = toEmoji(code);
                return `<button type="button" class="emoji-item" data-emoji="${emoji}" aria-label="Insert emoji">${emoji}</button>`;
            })
            .join("");
        return `<section class="emoji-section" data-emoji-section="${category.id}"><h5 class="emoji-section-title">${category.label}</h5><div class="emoji-grid">${emojis}</div></section>`;
    }).join("");

    return `<div class="emoji-picker-header">${nav}</div><div class="emoji-picker-body">${sections}</div>`;
}

function closeEmojiPicker() {
    document.querySelector(".emoji-picker")?.remove();
    const btn = document.querySelector(".emoji-btn");
    if (btn) btn.setAttribute("aria-expanded", "false");
}

function setActiveEmojiCategory(picker, categoryId) {
    if (!picker || !categoryId) return;
    picker.querySelectorAll(".emoji-category-btn").forEach((btn) => {
        btn.classList.toggle("is-active", btn.dataset.emojiJump === categoryId);
    });
}

function syncEmojiCategoryFromScroll(picker) {
    if (!picker) return;
    const body = picker.querySelector(".emoji-picker-body");
    if (!body) return;
    const sections = Array.from(picker.querySelectorAll(".emoji-section"));
    if (!sections.length) return;

    let activeId = sections[0].dataset.emojiSection;
    sections.forEach((section) => {
        if (section.offsetTop <= body.scrollTop + 16) {
            activeId = section.dataset.emojiSection || activeId;
        }
    });
    setActiveEmojiCategory(picker, activeId);
}

function insertEmojiInInput(emoji) {
    const input = document.getElementById("chat-input");
    if (!input || !emoji) return;
    const start = Number.isInteger(input.selectionStart) ? input.selectionStart : input.value.length;
    const end = Number.isInteger(input.selectionEnd) ? input.selectionEnd : input.value.length;
    input.value = `${input.value.slice(0, start)}${emoji}${input.value.slice(end)}`;
    const nextCaret = start + emoji.length;
    input.focus();
    input.setSelectionRange(nextCaret, nextCaret);
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 120) + "px";
}

function toggleEmojiPicker() {
    const btn = document.querySelector(".emoji-btn");
    if (!btn) return;
    const existing = btn.querySelector(".emoji-picker");
    if (existing) {
        closeEmojiPicker();
        return;
    }

    closeEmojiPicker();

    const picker = document.createElement("div");
    picker.className = "emoji-picker";
    picker.setAttribute("role", "dialog");
    picker.setAttribute("aria-label", "Emoji picker");
    picker.innerHTML = getEmojiPickerMarkup();
    picker.addEventListener("click", (event) => {
        event.stopPropagation();
        const emojiBtn = event.target.closest(".emoji-item");
        if (emojiBtn) {
            insertEmojiInInput(emojiBtn.dataset.emoji || emojiBtn.textContent || "");
            return;
        }

        const jumpBtn = event.target.closest(".emoji-category-btn");
        if (!jumpBtn) return;
        const sectionId = jumpBtn.dataset.emojiJump;
        const body = picker.querySelector(".emoji-picker-body");
        const section = picker.querySelector(`[data-emoji-section="${sectionId}"]`);
        if (!body || !section) return;
        body.scrollTo({
            top: section.offsetTop - 8,
            behavior: "smooth",
        });
        setActiveEmojiCategory(picker, sectionId);
    });

    const pickerBody = picker.querySelector(".emoji-picker-body");
    if (pickerBody) {
        pickerBody.addEventListener("scroll", () => syncEmojiCategoryFromScroll(picker));
    }

    btn.appendChild(picker);
    btn.setAttribute("aria-expanded", "true");
}

function scrollToBottom() {
    const chatBox = document.getElementById("chat-box");
    if (!chatBox) return;
    chatBox.scrollTop = chatBox.scrollHeight;
}

function getCSRFToken() {
    const meta = document.querySelector("meta[name='csrf-token']");
    if (meta) return meta.getAttribute("content") || "";
    const name = "csrftoken=";
    return document.cookie
        .split(";")
        .map((c) => c.trim())
        .find((c) => c.startsWith(name))
        ?.slice(name.length) || "";
}

function escapeHtml(value) {
    return String(value || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/\"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

function linkifyText(safeEscapedText) {
    const urlPattern = /((https?:\/\/|www\.)[^\s<]+)/gi;
    return String(safeEscapedText).replace(urlPattern, (url) => {
        const href = url.startsWith("http") ? url : `https://${url}`;
        return `<a href="${escapeHtml(href)}" target="_blank" rel="noopener">${escapeHtml(url)}</a>`;
    });
}

function formatTime(date) {
    return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
}

function isMessageMine(msg) {
    const senderId = Number(msg.sender_id || 0);
    return senderId > 0 ? senderId === Number(CURRENT_USER_ID || 0) : Boolean(msg.is_me);
}

function getSenderName(msg) {
    return String(msg.sender || "").trim() || "User";
}

function getStatusMarkup(stableId, isMe, msg) {
    if (!(isMe && CHAT_TYPE === "private")) return "";
    let icon = SINGLE_TICK;
    let klass = "";
    if (msg.is_seen) {
        icon = DOUBLE_TICK;
        klass = "seen";
    } else if (msg.is_delivered) {
        icon = DOUBLE_TICK;
        klass = "delivered";
    }
    return `<span class="message-status ${klass}" id="status-${stableId}">${icon}</span>`;
}

function renderReplyPreview(reply) {
    if (!reply) return "";
    const id = reply.id != null ? String(reply.id) : "";
    if (!id) return "";
    const sender = escapeHtml(reply.sender || "User");
    const preview = reply.is_deleted ? "Original message unavailable" : escapeHtml(reply.preview || "Attachment");
    return `<div class="message-reply-preview ${reply.is_deleted ? "is-deleted" : ""}" data-original-id="${id}" onclick="jumpToReplyMessage(${id})"><div class="reply-author">${sender}</div><div class="reply-text">${preview}</div></div>`;
}

function createMessageWrapper(args) {
    const wrapper = document.createElement("div");
    wrapper.className = `message-wrapper ${args.isMe ? "sent" : "received"}`;
    wrapper.id = `msg-${args.stableId}`;
    wrapper.dataset.id = String(args.stableId);
    wrapper.dataset.me = args.isMe ? "1" : "0";
    wrapper.dataset.createdAt = args.createdAt || new Date().toISOString();
    wrapper.dataset.deliveredAt = args.deliveredAt || "";
    wrapper.dataset.seenAt = args.seenAt || "";
    wrapper.dataset.isDeleted = args.isDeleted ? "1" : "0";
    wrapper.dataset.hasText = args.hasText ? "1" : "0";
    wrapper.dataset.messageType = args.messageType || "text";
    wrapper.dataset.senderName = args.sender || (args.isMe ? "You" : "User");
    wrapper.dataset.replyId = args.reply && args.reply.id ? String(args.reply.id) : "";
    wrapper.dataset.isPinned = "0";

    const avatarSrc = args.profileImage && args.profileImage.trim() !== ""
        ? args.profileImage
        : "/static/images/default.jpg";

    const avatarHtml = args.isMe ? "" : `
    <div class="message-avatar">
        <img src="${avatarSrc}" alt="User">
    </div>`;
    const senderHtml = args.isMe ? "" : `<div class="message-sender">${escapeHtml(args.sender || "User")}</div>`;
    const forwardedHtml = args.isForwarded ? `<div class="forwarded-label">Forwarded</div>` : "";
    const editedHtml = args.isEdited ? `<span class="edited-tag">(edited)</span>` : "";

    // Determine if this is a code message
    const isCodeMessage = args.messageType === "code";

    wrapper.innerHTML = `
    ${avatarHtml}
    <div class="message-content">
        ${senderHtml}
        ${forwardedHtml}
        ${renderReplyPreview(args.reply)}
        <div class="message-bubble${args.isDeleted ? " is-deleted" : ""}${isCodeMessage ? " code-message" : ""}" id="text-${args.stableId}">
            ${args.bubbleHtml}
            <div class="message-meta">
                <span class="message-time">${escapeHtml(args.time || "")}</span>
                ${editedHtml}
                ${args.statusMarkup || ""}
            </div>
        </div>
        <button class="message-menu-trigger" type="button" data-message-menu aria-label="Message actions" title="Message actions"><span>^</span></button>
    </div>
`;
    applyMessageBubbleLayoutClasses(wrapper);
    return wrapper;
}

function applyMessageBubbleLayoutClasses(wrapper) {
    if (!wrapper) return;
    const bubble = wrapper.querySelector(".message-bubble");
    if (!bubble) return;
    const hasMedia = Boolean(bubble.querySelector(".message-image, .message-file"));
    const textNode = bubble.querySelector(".message-text");
    const hasText = Boolean((textNode?.textContent || "").trim());
    bubble.classList.toggle("has-media", hasMedia);
    bubble.classList.toggle("media-only", hasMedia && !hasText);
}

function queuePendingRenderedStatus(id, status) {
    const key = String(id);
    const current = pendingStatusForRender.get(key);
    if (current === "seen") return;
    if (status === "seen" || !current) pendingStatusForRender.set(key, status);
}

function applyPendingStatusForMessage(id) {
    const key = String(id);
    const pending = pendingStatusForRender.get(key);
    if (!pending) return;
    if (pending === "seen") handleSeenStatus({ ids: [id] });
    else handleDeliveredStatus({ ids: [id] });
    pendingStatusForRender.delete(key);
}

function setBadgeCount(node, count) {
    const normalized = Number(count || 0);
    if (normalized > 0) {
        node.textContent = normalized > 99 ? "99+" : String(normalized);
        node.style.display = "inline-flex";
    } else {
        node.textContent = "0";
        node.style.display = "none";
    }
}

function renderUploadPlaceholder(fileName, caption) {
    const box = document.getElementById("chat-box");
    const tempId = `upload-${Date.now()}-${Math.floor(Math.random() * 1000)}`;
    if (!box) return tempId;
    const bubbleHtml = `
    <p class="message-text">Uploading ${escapeHtml(fileName)}...</p>
    ${caption ? `<p class="message-text">${escapeHtml(caption)}</p>` : ""}
    <div class="upload-progress-line">
        <div class="upload-progress-bar" id="upload-progress-${tempId}"></div>
    </div>
    <div class="upload-meta-row">
        <span id="upload-meta-${tempId}" class="upload-meta-text">0%</span>
        <button class="upload-cancel-btn" id="upload-cancel-${tempId}" title="Cancel">&times;</button>
    </div>
`;
    const wrapper = createMessageWrapper({
        stableId: tempId,
        isMe: true,
        sender: "You",
        bubbleHtml,
        hasText: Boolean(caption),
        isDeleted: false,
        isEdited: false,
        time: "",
        createdAt: "",
        deliveredAt: "",
        seenAt: "",
        isForwarded: false,
        reply: null,
        statusMarkup: "",
    });
    wrapper.classList.add("uploading");
    box.appendChild(wrapper);
    scrollToBottom();
    return tempId;
}

function updateUploadPlaceholder(tempId, percent) {
    const bar = document.getElementById(`upload-progress-${tempId}`);
    if (bar) bar.style.width = `${percent}%`;
}

function removeUploadPlaceholder(tempId) {
    const wrapper = document.getElementById(`msg-${tempId}`);
    if (wrapper) wrapper.remove();
    syncEmptyMessageState();
}

function markUploadPlaceholderFailed(tempId, message, retryFn) {
    const bubble = document.getElementById(`text-${tempId}`);
    if (!bubble) return;
    const metaHtml = bubble.querySelector(".message-meta")?.outerHTML || "";
    bubble.innerHTML = `
        <p class="message-text">${escapeHtml(message || "Upload failed")}</p>
        <button type="button" class="btn-create" id="retry-${tempId}">Retry</button>
        ${metaHtml}
    `;
    const retryBtn = document.getElementById(`retry-${tempId}`);
    if (retryBtn && retryFn) {
        retryBtn.addEventListener("click", retryFn, { once: true });
    }
}

function focusChatSearch() {
    closeMoreMenu();
    // Prefer in-chat message search if available
    const chatSearchWrap = document.getElementById('chatMessageSearchWrap');
    const chatSearchInput = document.getElementById('chatMessageSearch');
    if (chatSearchWrap && chatSearchInput) {
        if (chatSearchWrap.style.display === 'none' || getComputedStyle(chatSearchWrap).display === 'none') {
            chatSearchWrap.style.display = 'flex';
        }
        chatSearchInput.focus();
        return;
    }

    // fallback to users sidebar search
    const input = document.getElementById("search-users");
    if (input) input.focus();
}

// Clear/hide in-chat search and restore message visibility
function clearChatMessageSearch() {
    const chatSearchWrap = document.getElementById('chatMessageSearchWrap');
    const chatSearchInput = document.getElementById('chatMessageSearch');
    if (chatSearchInput) {
        chatSearchInput.value = '';
        chatSearchInput.dispatchEvent(new Event('input'));
    }
    if (chatSearchWrap) chatSearchWrap.style.display = 'none';
}

// Filter messages in current chat by query (client-side)
function searchChatMessages(query) {
    const box = document.getElementById('chat-box');
    if (!box) return;
    const wrappers = Array.from(box.querySelectorAll('.message-wrapper'));
    const q = String(query || '').trim().toLowerCase();
    if (!q) {
        wrappers.forEach(w => w.style.display = 'flex');
        return;
    }

    wrappers.forEach((w) => {
        const textNode = w.querySelector('.message-text');
        const replyNode = w.querySelector('.reply-text');
        const sender = (w.getAttribute('data-sender-name') || '').toLowerCase();
        const text = textNode ? textNode.textContent.toLowerCase() : '';
        const replyText = replyNode ? replyNode.textContent.toLowerCase() : '';
        const attachments = Array.from(w.querySelectorAll('.message-file span')).map(s => s.textContent.toLowerCase()).join(' ');
        const found = sender.includes(q) || text.includes(q) || replyText.includes(q) || attachments.includes(q);
        w.style.display = found ? 'flex' : 'none';
    });
}

// Jump to original message when clicking on a reply preview
function jumpToReplyMessage(originalId) {
    const originalMsg = document.getElementById(`msg-${String(originalId)}`);
    if (originalMsg) {
        originalMsg.scrollIntoView({ behavior: "smooth", block: "center" });
        originalMsg.classList.add("highlight-message");
        setTimeout(() => originalMsg.classList.remove("highlight-message"), 2500);
        return;
    }

    if (!ROOM_KEY) {
        showToast("Cannot load original message: no active room", "warn");
        return;
    }

    const loadingToast = showToast("Loading original message...", "info", 0);

    fetch(`/chat/api/message/${originalId}/?room_key=${ROOM_KEY}`, {
        method: "GET",
        credentials: "same-origin",
        headers: { "X-Requested-With": "XMLHttpRequest" }
    })
        .then(res => {
            if (!res.ok) return res.json().then(data => Promise.reject(data.error || "Message not found"));
            return res.json();
        })
        .then(msg => {
            if (loadingToast?.remove) loadingToast.remove();
            const box = document.getElementById("chat-box");
            if (!box) return;

            // Determine bubble HTML based on message type
            let bubbleHtml;
            if (msg.message_type === "code") {
                bubbleHtml = renderCodeBlock(msg.message || "", msg.id);
            } else {
                bubbleHtml = `<p class="message-text">${linkifyText(escapeHtml(msg.message || ""))}</p>`;
            }

            const wrapper = createMessageWrapper({
                stableId: String(msg.id || msg.redis_id),
                isMe: Boolean(msg.is_me),
                sender: msg.sender_name,
                messageType: msg.message_type || "text",
                bubbleHtml: bubbleHtml,
                hasText: Boolean(msg.message),
                isDeleted: false,
                isEdited: Boolean(msg.edited),
                time: msg.time || formatTime(new Date(msg.created_at)),
                createdAt: msg.created_at,
                deliveredAt: msg.delivered_at || "",
                seenAt: msg.seen_at || "",
                isForwarded: Boolean(msg.is_forwarded),
                reply: msg.reply || null,
                statusMarkup: getStatusMarkup(String(msg.id || msg.redis_id), Boolean(msg.is_me), msg)
            });

            box.prepend(wrapper);

            const loadedMsg = document.getElementById(`msg-${String(originalId)}`);
            if (loadedMsg) {
                loadedMsg.scrollIntoView({ behavior: "smooth", block: "center" });
                loadedMsg.classList.add("highlight-message");
                setTimeout(() => loadedMsg.classList.remove("highlight-message"), 2500);
            }

            insertDateSeparators();
            syncEmptyMessageState();
        })
        .catch(error => {
            if (loadingToast?.remove) loadingToast.remove();
            showToast(typeof error === "string" ? error : "Original message not found", "warn");
        });
}

function initImagePreviewModal() {
    const chatBox = document.getElementById("chat-box");
    if (!chatBox || chatBox.dataset.imagePreviewBound === "1") return;
    chatBox.dataset.imagePreviewBound = "1";

    chatBox.addEventListener("click", (event) => {
        const image = event.target.closest(".message-image img");
        if (!image) return;
        const src = image.getAttribute("src");
        if (!src) return;
        openImagePreviewModal(src, image.getAttribute("alt") || "Image");
    });
}

function getDownloadNameFromUrl(rawUrl) {
    try {
        const url = new URL(rawUrl, window.location.origin);
        const fileName = decodeURIComponent(url.pathname.split("/").pop() || "image");
        return fileName || "image";
    } catch (err) {
        return "image";
    }
}

function openImagePreviewModal(src, altText) {
    const modalImage = document.getElementById("imagePreviewModalImg");
    const downloadBtn = document.getElementById("imagePreviewDownloadBtn");
    if (!modalImage || !downloadBtn) return;
    modalImage.src = src;
    modalImage.alt = altText || "Image";
    downloadBtn.href = src;
    downloadBtn.setAttribute("download", getDownloadNameFromUrl(src));
    toggleModal("imagePreviewModal", true);
}

function closeImagePreviewModal() {
    const modalImage = document.getElementById("imagePreviewModalImg");
    const downloadBtn = document.getElementById("imagePreviewDownloadBtn");
    if (modalImage) modalImage.removeAttribute("src");
    if (downloadBtn) downloadBtn.setAttribute("href", "#");
    toggleModal("imagePreviewModal", false);
}

// Group and chat action functions used by template buttons.
function closeMoreMenu() {
    const dropdown = document.getElementById("moreDropdown");
    if (dropdown) dropdown.style.display = "none";
}

function openGroupModal() {
    if (!requireOnlineAction()) return;
    closeMoreMenu();
    toggleModal("groupModal", true);
}
function closeGroupModal() {
    const input = document.getElementById("groupIconInput");
    if (input) input.value = "";
    clearGroupIconPreview("create");
    toggleModal("groupModal", false);
}
function openGroupInfoModal() { closeMoreMenu(); toggleModal("groupInfoModal", true); }
function closeGroupInfoModal() { toggleModal("groupInfoModal", false); }
function openGroupMembersModal() { closeMoreMenu(); toggleModal("groupMembersModal", true); }
function closeGroupMembersModal() { toggleModal("groupMembersModal", false); }
function openAddMembersModal() {
    if (!requireOnlineAction()) return;
    closeMoreMenu();
    toggleModal("addMembersModal", true);
}
function closeAddMembersModal() { toggleModal("addMembersModal", false); }
function openEditGroupNameModal() {
    if (!requireOnlineAction()) return;
    closeMoreMenu();
    toggleModal("editGroupNameModal", true);
}
function closeEditGroupNameModal() { toggleModal("editGroupNameModal", false); }
function openEditGroupIconModal() {
    if (!requireOnlineAction()) return;
    closeMoreMenu();
    toggleModal("editGroupIconModal", true);
}
function closeEditGroupIconModal() {
    const input = document.getElementById("editGroupIconInput");
    if (input) input.value = "";
    clearGroupIconPreview("edit");
    toggleModal("editGroupIconModal", false);
}
function openPrivateUserInfoModal() { closeMoreMenu(); toggleModal("privateUserInfoModal", true); }
function closePrivateUserInfoModal() { toggleModal("privateUserInfoModal", false); }

function toggleModal(id, show) {
    const modal = document.getElementById(id);
    if (!modal) return;
    modal.style.display = show ? "flex" : "none";
}

function toggleMoreMenu(event) {
    if (event) event.stopPropagation();
    const dropdown = document.getElementById("moreDropdown");
    if (!dropdown) return;
    dropdown.style.display = dropdown.style.display === "flex" ? "none" : "flex";
}

function submitCreateGroup() {
    if (!requireOnlineAction()) return;
    const nameInput = document.getElementById("groupName");
    const iconInput = document.getElementById("groupIconInput");
    if (!nameInput) return;
    const groupName = nameInput.value.trim();
    if (!groupName) return showToast("Please enter a group name.", "warn");
    const formData = new FormData();
    formData.append("name", groupName);
    const iconFile = iconInput?.files?.[0];
    if (iconFile) {
        if (!String(iconFile.type || "").toLowerCase().startsWith("image/")) {
            return showToast("Group icon must be an image.", "warn");
        }
        formData.append("icon", iconFile);
    }
    document.querySelectorAll(".groupMemberCheckbox:checked").forEach((cb) => formData.append("members[]", cb.value));
    fetch(CREATE_GROUP_URL, { method: "POST", headers: { "X-CSRFToken": getCSRFToken() }, body: formData, credentials: "same-origin" })
        .then((res) => res.json())
        .then((data) => {
            if (!data.success) throw new Error(data.error || "Could not create group");
            nameInput.value = "";
            if (iconInput) iconInput.value = "";
            clearGroupIconPreview("create");
            document.querySelectorAll(".groupMemberCheckbox:checked").forEach((cb) => { cb.checked = false; });
            closeGroupModal();
            const filterSuffix = SELECTED_FILTER ? `?filter=${encodeURIComponent(SELECTED_FILTER)}` : "";
            loadChatPage(`/chat/group/${encodeURIComponent(data.room_key)}/${filterSuffix}`, { pushState: true, useCache: false });
        })
        .catch((err) => showToast(err.message, "error"));
}

function submitAddMembers() {
    if (!requireOnlineAction()) return;
    if (CHAT_TYPE !== "group" || !ROOM_KEY) return showToast("Open a group chat first.", "warn");
    const selected = Array.from(document.querySelectorAll(".addMemberCheckbox:checked:not(:disabled)"));
    if (!selected.length) return showToast("Select at least one member.", "warn");
    const formData = new FormData();
    formData.append("room_key", ROOM_KEY);
    selected.forEach((cb) => formData.append("members[]", cb.value));
    fetch(ADD_GROUP_MEMBERS_URL, { method: "POST", headers: { "X-CSRFToken": getCSRFToken() }, body: formData, credentials: "same-origin" })
        .then((res) => res.json())
        .then((data) => {
            if (!data.success) throw new Error(data.error || "Unable to add members");
            closeAddMembersModal();
            showToast("Members added.", "success");
            loadChatPage(window.location.pathname + window.location.search, { pushState: false, useCache: false });
        })
        .catch((err) => showToast(err.message, "error"));
}

function submitEditGroupName() {
    if (!requireOnlineAction()) return;
    const input = document.getElementById("editGroupNameInput");
    if (!input || !ROOM_KEY) return;
    const name = input.value.trim();
    if (!name) return showToast("Enter a group name.", "warn");
    const formData = new FormData();
    formData.append("room_key", ROOM_KEY);
    formData.append("name", name);
    fetch(EDIT_GROUP_NAME_URL, { method: "POST", headers: { "X-CSRFToken": getCSRFToken() }, body: formData, credentials: "same-origin" })
        .then((res) => res.json())
        .then((data) => {
            if (!data.success) throw new Error(data.error || "Could not update group");
            closeEditGroupNameModal();
            showToast("Group name updated.", "success");
            loadChatPage(window.location.pathname + window.location.search, { pushState: false, useCache: false });
        })
        .catch((err) => showToast(err.message, "error"));
}

function submitEditGroupIcon() {
    if (!requireOnlineAction()) return;
    if (!ROOM_KEY || !EDIT_GROUP_ICON_URL) return;
    const input = document.getElementById("editGroupIconInput");
    const iconFile = input?.files?.[0];
    if (!iconFile) return showToast("Select an icon image.", "warn");
    if (!String(iconFile.type || "").toLowerCase().startsWith("image/")) {
        return showToast("Group icon must be an image.", "warn");
    }

    const formData = new FormData();
    formData.append("room_key", ROOM_KEY);
    formData.append("icon", iconFile);

    fetch(EDIT_GROUP_ICON_URL, { method: "POST", headers: { "X-CSRFToken": getCSRFToken() }, body: formData, credentials: "same-origin" })
        .then((res) => res.json())
        .then((data) => {
            if (!data.success) throw new Error(data.error || "Could not update group icon");
            closeEditGroupIconModal();
            showToast("Group icon updated.", "success");
            loadChatPage(window.location.pathname + window.location.search, { pushState: false, useCache: false });
        })
        .catch((err) => showToast(err.message, "error"));
}

function removeGroupMember(memberId) {
    if (!requireOnlineAction()) return;
    if (!ROOM_KEY) return;
    const formData = new FormData();
    formData.append("room_key", ROOM_KEY);
    formData.append("member_id", memberId);
    fetch(REMOVE_GROUP_MEMBER_URL, { method: "POST", headers: { "X-CSRFToken": getCSRFToken() }, body: formData, credentials: "same-origin" })
        .then((res) => res.json())
        .then((data) => {
            if (!data.success) throw new Error(data.error || "Could not remove member");
            showToast("Member removed.", "success");
            loadChatPage(window.location.pathname + window.location.search, { pushState: false, useCache: false });
        })
        .catch((err) => showToast(err.message, "error"));
}

function leaveCurrentGroup() {
    if (!requireOnlineAction()) return;
    if (CHAT_TYPE !== "group" || !ROOM_KEY) return;
    closeMoreMenu();
    const formData = new FormData();
    formData.append("room_key", ROOM_KEY);
    fetch(LEAVE_GROUP_URL, { method: "POST", headers: { "X-CSRFToken": getCSRFToken() }, body: formData, credentials: "same-origin" })
        .then((res) => res.json())
        .then((data) => {
            if (!data.success) throw new Error(data.error || "Could not leave group");
            const redirectUrl = data.redirect_url || CHAT_HOME_URL;
            loadChatPage(redirectUrl, { pushState: true, useCache: false });
        })
        .catch((err) => showToast(err.message, "error"));
}

function togglePinCurrentChat() {
    if (!requireOnlineAction()) return;
    if (!ROOM_KEY) return;
    const shouldUnpin = IS_CHAT_PINNED;
    const endpoint = shouldUnpin ? UNPIN_CHAT_URL : PIN_CHAT_URL;
    if (!endpoint) return;

    closeMoreMenu();
    const formData = new FormData();
    formData.append("room_key", ROOM_KEY);

    fetch(endpoint, { method: "POST", headers: { "X-CSRFToken": getCSRFToken() }, body: formData, credentials: "same-origin" })
        .then(async (res) => {
            const data = await res.json().catch(() => ({}));
            if (!res.ok || !data.success) throw new Error(data.error || "Could not update chat pin");
            return data;
        })
        .then((data) => {
            IS_CHAT_PINNED = Boolean(data.is_pinned);
            syncPinChatActionButton();
            if (data.auto_unpinned_room_key) {
                showToast("Oldest pinned chat was unpinned.", "info");
            }
            chatCache.clear();
            loadChatPage(window.location.pathname + window.location.search, { pushState: false, useCache: false });
            showToast(IS_CHAT_PINNED ? "Chat pinned." : "Chat unpinned.", "success");
        })
        .catch((err) => showToast(err.message || "Could not update chat pin", "error"));
}

function pinMessageById(messageId) {
    if (!requireOnlineAction()) return;
    if (!CAN_PIN_MESSAGES || !PIN_MESSAGE_URL || !ROOM_KEY || !messageId) return;

    const formData = new FormData();
    formData.append("room_key", ROOM_KEY);
    formData.append("message_id", String(messageId));

    fetch(PIN_MESSAGE_URL, { method: "POST", headers: { "X-CSRFToken": getCSRFToken() }, body: formData, credentials: "same-origin" })
        .then(async (res) => {
            const data = await res.json().catch(() => ({}));
            if (!res.ok || !data.success) throw new Error(data.error || "Could not pin message");
            return data;
        })
        .then((data) => {
            (data.auto_unpinned_ids || []).forEach((id) => removePinnedChipByMessageId(id));
            if (data.pin) {
                upsertPinnedChip(data.pin);
            }
            showToast("Message pinned.", "success");
        })
        .catch((err) => showToast(err.message || "Could not pin message", "error"));
}

function unpinMessageById(messageId) {
    if (!requireOnlineAction()) return;
    if (!CAN_PIN_MESSAGES || !UNPIN_MESSAGE_URL || !ROOM_KEY || !messageId) return;

    const formData = new FormData();
    formData.append("room_key", ROOM_KEY);
    formData.append("message_id", String(messageId));

    fetch(UNPIN_MESSAGE_URL, { method: "POST", headers: { "X-CSRFToken": getCSRFToken() }, body: formData, credentials: "same-origin" })
        .then(async (res) => {
            const data = await res.json().catch(() => ({}));
            if (!res.ok || !data.success) throw new Error(data.error || "Could not unpin message");
            return data;
        })
        .then((data) => {
            if (data.message_id) removePinnedChipByMessageId(data.message_id);
            else removePinnedChipByMessageId(messageId);
            showToast("Message unpinned.", "success");
        })
        .catch((err) => showToast(err.message || "Could not unpin message", "error"));
}

function clearCurrentChat() {
    if (!requireOnlineAction()) return;
    if (!ROOM_KEY) return;
    closeMoreMenu();
    const formData = new FormData();
    formData.append("room_key", ROOM_KEY);
    fetch(CLEAR_CHAT_URL, { method: "POST", headers: { "X-CSRFToken": getCSRFToken() }, body: formData, credentials: "same-origin" })
        .then((res) => res.json())
        .then((data) => {
            if (!data.success) throw new Error(data.error || "Could not clear chat");
            const box = document.getElementById("chat-box");
            if (box) box.innerHTML = "";
            syncEmptyMessageState();
            showToast("Chat cleared for you.", "success");
            refreshUnreadBadges();
        })
        .catch((err) => showToast(err.message, "error"));
}

function toggleMuteCurrentChat() {
    closeMoreMenu();
    showToast("Mute settings can be added on top of the new MuteChat model.", "info");
}

function syncEmptyMessageState() {
    const box = document.getElementById("chat-box");
    if (!box) return;
    const typingVisible = Boolean(box.querySelector("#typingIndicatorRow:not([hidden])"));
    const hasMessages = Boolean(box.querySelector(".message-wrapper")) || typingVisible;
    box.classList.toggle("is-empty", !hasMessages);
}

function initReplyComposer() {
    const cancel = document.getElementById("cancelReplyBtn");
    if (!cancel || cancel.dataset.bound === "1") return;
    cancel.dataset.bound = "1";
    cancel.addEventListener("click", clearReplyContext);
}

function clearReplyContext() {
    replyContext = null;
    const composer = document.getElementById("replyComposer");
    if (composer) composer.hidden = true;
}

function initSelectionToolbar() {
    const bulkDeleteBtn = document.getElementById("bulkDeleteBtn");
    const cancelBtn = document.getElementById("cancelSelectionBtn");
    if (bulkDeleteBtn && bulkDeleteBtn.dataset.bound !== "1") {
        bulkDeleteBtn.dataset.bound = "1";
        bulkDeleteBtn.addEventListener("click", () => {
            if (!requireOnlineAction()) return;
            selectedMessageIds.forEach((id) => sendSocketPayload({ action: "delete", id: Number(id) }));
            selectedMessageIds.clear();
            selectionMode = false;
            updateSelectionToolbar();
        });
    }
    if (cancelBtn && cancelBtn.dataset.bound !== "1") {
        cancelBtn.dataset.bound = "1";
        cancelBtn.addEventListener("click", () => {
            selectedMessageIds.clear();
            selectionMode = false;
            updateSelectionToolbar();
        });
    }
}

function updateSelectionToolbar() {
    const toolbar = document.getElementById("selectionToolbar");
    const countNode = document.getElementById("selectedCount");
    if (!toolbar || !countNode) return;
    countNode.textContent = String(selectedMessageIds.size);
    toolbar.hidden = !selectionMode || selectedMessageIds.size === 0;
}

function initMessageActionSystem() {
    const chatBox = document.getElementById("chat-box");
    const menu = document.getElementById("messageActionMenu");
    if (!chatBox || !menu) return;
    if (chatBox.dataset.bound === "1") return;
    chatBox.dataset.bound = "1";

    chatBox.addEventListener("click", (event) => {
        const trigger = event.target.closest("[data-message-menu]");
        const wrapper = event.target.closest(".message-wrapper");
        if (trigger && wrapper) {
            event.preventDefault();
            openMessageActionMenu(wrapper, trigger);
            return;
        }
        if (selectionMode && wrapper && !event.target.closest(INTERACTIVE_SELECTOR)) {
            toggleSelectionForWrapper(wrapper);
        }
    });

    chatBox.addEventListener("contextmenu", (event) => {
        const wrapper = event.target.closest(".message-wrapper");
        if (!wrapper) return;
        event.preventDefault();
        const trigger = wrapper.querySelector("[data-message-menu]") || wrapper;
        openMessageActionMenu(wrapper, trigger);
    });

    menu.addEventListener("click", (event) => {
        const item = event.target.closest("[data-action]");
        if (!item || !activeMessageMenuWrapper) return;
        const action = item.dataset.action;
        handleMessageAction(action, activeMessageMenuWrapper);
        closeMessageActionMenu();
    });
}

function openMessageActionMenu(wrapper, trigger) {
    const menu = document.getElementById("messageActionMenu");
    if (!menu) return;
    if (activeMessageMenuWrapper && activeMessageMenuWrapper !== wrapper) {
        activeMessageMenuWrapper.classList.remove("menu-open");
    }
    const isMine = wrapper.dataset.me === "1";
    const isDeleted = wrapper.dataset.isDeleted === "1";
    const hasText = wrapper.dataset.hasText === "1";
    const isPinned = wrapper.dataset.isPinned === "1";
    const offlineMode = isOffline();
    const actions = [];
    if (!offlineMode && !isDeleted && isMine && hasText) actions.push("edit");
    if (!offlineMode && !isDeleted) actions.push("reply");
    if (!offlineMode && !isDeleted && FORWARD_MESSAGE_URL) actions.push("forward");
    if (!offlineMode && !isDeleted && CAN_PIN_MESSAGES && (PIN_MESSAGE_URL || UNPIN_MESSAGE_URL)) actions.push(isPinned ? "unpin" : "pin");
    if (!offlineMode && !isDeleted && isMine) actions.push("delete");
    actions.push("info");
    if (!offlineMode && isMine) actions.push("select");
    menu.innerHTML = actions.map((a) => `<button type="button" class="message-action-item${a === "delete" ? " danger" : ""}" data-action="${a}">${a[0].toUpperCase()}${a.slice(1)}</button>`).join("");
    activeMessageMenuWrapper = wrapper;
    wrapper.classList.add("menu-open");
    menu.style.display = "block";

    // Smart positioning: check if there's space below, position above if not
    const anchor = trigger && typeof trigger.getBoundingClientRect === "function" ? trigger : wrapper;
    const rect = anchor.getBoundingClientRect();
    const menuHeight = menu.offsetHeight || 190;
    const spaceBelow = window.innerHeight - rect.bottom;
    const spaceAbove = rect.top;
    const gap = 8;

    let top = rect.bottom + gap;
    // If not enough space below but enough above, position above
    if (spaceBelow < menuHeight && spaceAbove > menuHeight) {
        top = rect.top - menuHeight - gap;
    }

    // Keep menu within horizontal bounds
    let left = Math.max(8, rect.right - 180);
    const menuWidth = 280;
    if (left + menuWidth > window.innerWidth) {
        left = window.innerWidth - menuWidth - 8;
    }

    menu.style.top = `${Math.round(top)}px`;
    menu.style.left = `${Math.round(left)}px`;
}

function closeMessageActionMenu() {
    const menu = document.getElementById("messageActionMenu");
    if (menu) menu.style.display = "none";
    if (activeMessageMenuWrapper) activeMessageMenuWrapper.classList.remove("menu-open");
    activeMessageMenuWrapper = null;
}

function handleMessageAction(action, wrapper) {
    const id = Number(wrapper.dataset.id || 0);
    if (!id) return;
    if (isOffline() && ["edit", "reply", "forward", "pin", "unpin", "delete", "select"].includes(action)) {
        requireOnlineAction();
        return;
    }
    if (action === "edit") startEdit(id);
    if (action === "delete") sendSocketPayload({ action: "delete", id });
    if (action === "reply") {
        const textPreview = wrapper.querySelector(".message-bubble .message-text")?.innerText?.trim();
        const filePreview = wrapper.querySelector(".message-file span")?.innerText?.trim();
        replyContext = {
            id: String(id),
            sender: wrapper.dataset.senderName || "User",
            preview: textPreview || filePreview || "Attachment",
        };
        const composer = document.getElementById("replyComposer");
        const author = document.getElementById("replyComposerAuthor");
        const text = document.getElementById("replyComposerText");
        if (composer && author && text) {
            author.textContent = replyContext.sender;
            text.textContent = replyContext.preview;
            composer.hidden = false;
        }
    }
    if (action === "forward") openForwardModalForWrapper(wrapper);
    if (action === "pin") pinMessageById(id);
    if (action === "unpin") unpinMessageById(id);
    if (action === "info") openMessageInfo(wrapper);
    if (action === "select") {
        selectionMode = true;
        toggleSelectionForWrapper(wrapper);
    }
}

function initForwardModal() {
    const searchInput = document.getElementById("forwardSearchInput");
    const list = document.getElementById("forwardDestinationList");
    const selectAllBtn = document.getElementById("forwardSelectAllBtn");
    const submitBtn = document.getElementById("forwardSubmitBtn");

    if (searchInput && searchInput.dataset.bound !== "1") {
        searchInput.dataset.bound = "1";
        searchInput.addEventListener("input", (event) => {
            forwardModalState.query = (event.target.value || "").trim();
            renderForwardDestinations();
        });
        searchInput.addEventListener("keydown", (event) => {
            if (event.key === "Escape") closeForwardModal();
        });
    }

    if (list && list.dataset.bound !== "1") {
        list.dataset.bound = "1";
        list.addEventListener("click", (event) => {
            const item = event.target.closest(".forward-destination-item[data-key]");
            if (!item) return;
            toggleForwardDestination(item.dataset.key);
        });
    }

    if (selectAllBtn && selectAllBtn.dataset.bound !== "1") {
        selectAllBtn.dataset.bound = "1";
        selectAllBtn.addEventListener("click", toggleForwardVisibleSelection);
    }

    if (submitBtn && submitBtn.dataset.bound !== "1") {
        submitBtn.dataset.bound = "1";
        submitBtn.addEventListener("click", submitForwardMessage);
    }
}

function getForwardTextFromWrapper(wrapper) {
    if (!wrapper) return "";
    const textNodes = Array.from(wrapper.querySelectorAll(".message-bubble .message-text"));
    return textNodes.map((node) => (node.textContent || "").trim()).filter(Boolean).join("\n").trim();
}

function openForwardModalForWrapper(wrapper) {
    if (!requireOnlineAction()) return;
    if (!FORWARD_MESSAGE_URL) {
        showToast("Forward service is not configured.", "error");
        return;
    }

    const text = getForwardTextFromWrapper(wrapper);
    if (!text) {
        showToast("Only text messages can be forwarded right now.", "warn");
        return;
    }

    const preview = document.getElementById("forwardPreviewText");
    const searchInput = document.getElementById("forwardSearchInput");

    forwardModalState.messageText = text;
    forwardModalState.query = "";
    forwardModalState.selectedKeys = new Set();

    if (preview) preview.textContent = text;
    if (searchInput) searchInput.value = "";

    renderForwardDestinations();
    toggleModal("forwardModal", true);
}

function closeForwardModal() {
    const preview = document.getElementById("forwardPreviewText");
    const searchInput = document.getElementById("forwardSearchInput");
    const submitBtn = document.getElementById("forwardSubmitBtn");

    if (preview) preview.textContent = "-";
    if (searchInput) searchInput.value = "";
    if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.dataset.loading = "0";
        submitBtn.textContent = "Forward";
    }

    forwardModalState.messageText = "";
    forwardModalState.query = "";
    forwardModalState.selectedKeys = new Set();
    renderForwardDestinations();
    toggleModal("forwardModal", false);
}

function getForwardFilteredDestinations() {
    const query = (forwardModalState.query || "").toLowerCase();
    return (FORWARD_DESTINATIONS || []).filter((dest) => {
        if (!dest || !dest.key || !dest.name || !dest.type) return false;
        if (CHAT_TYPE === "private" && dest.type === "private" && String(dest.target_id || "") === String(CHAT_TARGET_ID || "")) return false;
        if (CHAT_TYPE === "group" && dest.type === "group" && String(dest.room_key || "") === String(ROOM_KEY || "")) return false;
        if (!query) return true;
        const haystack = `${dest.name} ${dest.type}`.toLowerCase();
        return haystack.includes(query);
    });
}

function getInitials(value) {
    const text = String(value || "").trim();
    if (!text) return "NA";
    const parts = text.split(/\s+/).filter(Boolean);
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[1][0]).toUpperCase();
}

function renderForwardDestinations() {
    const list = document.getElementById("forwardDestinationList");
    const emptyState = document.getElementById("forwardEmptyState");
    const countNode = document.getElementById("forwardSelectedCount");
    const selectAllBtn = document.getElementById("forwardSelectAllBtn");
    if (!list || !countNode || !selectAllBtn) return;

    const destinations = getForwardFilteredDestinations();
    list.innerHTML = "";

    destinations.forEach((dest) => {
        const isSelected = forwardModalState.selectedKeys.has(dest.key);
        const item = document.createElement("button");
        item.type = "button";
        item.className = `forward-destination-item${isSelected ? " is-selected" : ""}`;
        item.dataset.key = dest.key;
        item.innerHTML = `
            <span class="forward-destination-avatar ${dest.type === "group" ? "is-group" : "is-private"}">${escapeHtml(getInitials(dest.name))}</span>
            <span class="forward-destination-meta">
                <span class="forward-destination-name">${escapeHtml(dest.name)}</span>
                <span class="forward-destination-type">${dest.type === "group" ? "Group" : "Direct message"}</span>
            </span>
            <span class="forward-destination-check">${isSelected ? SINGLE_TICK : ""}</span>
        `;
        list.appendChild(item);
    });

    if (emptyState) {
        emptyState.hidden = destinations.length > 0;
    }

    countNode.textContent = `${forwardModalState.selectedKeys.size} selected`;

    if (!destinations.length) {
        selectAllBtn.disabled = true;
        selectAllBtn.textContent = "Select All";
        return;
    }

    const allVisibleSelected = destinations.every((dest) => forwardModalState.selectedKeys.has(dest.key));
    selectAllBtn.disabled = false;
    selectAllBtn.textContent = allVisibleSelected ? "Clear Visible" : "Select Visible";
}

function toggleForwardDestination(key) {
    if (!key) return;
    if (forwardModalState.selectedKeys.has(key)) forwardModalState.selectedKeys.delete(key);
    else forwardModalState.selectedKeys.add(key);
    renderForwardDestinations();
}

function toggleForwardVisibleSelection() {
    const destinations = getForwardFilteredDestinations();
    if (!destinations.length) return;
    const allVisibleSelected = destinations.every((dest) => forwardModalState.selectedKeys.has(dest.key));
    destinations.forEach((dest) => {
        if (allVisibleSelected) forwardModalState.selectedKeys.delete(dest.key);
        else forwardModalState.selectedKeys.add(dest.key);
    });
    renderForwardDestinations();
}

function submitForwardMessage() {
    if (!requireOnlineAction()) return;
    if (!FORWARD_MESSAGE_URL) return showToast("Forward service is not configured.", "error");
    const message = (forwardModalState.messageText || "").trim();
    if (!message) return showToast("Message text is required for forwarding.", "warn");

    const selected = (FORWARD_DESTINATIONS || []).filter((dest) => forwardModalState.selectedKeys.has(dest.key));
    if (!selected.length) return showToast("Select at least one destination.", "warn");

    const destinations = selected.map((dest) => {
        if (dest.type === "group") {
            return { type: "group", room_key: dest.room_key };
        }
        return { type: "private", target_id: Number(dest.target_id) };
    });

    const submitBtn = document.getElementById("forwardSubmitBtn");
    if (submitBtn && submitBtn.dataset.loading === "1") return;
    if (submitBtn) {
        submitBtn.dataset.loading = "1";
        submitBtn.disabled = true;
        submitBtn.textContent = "Forwarding...";
    }

    fetch(FORWARD_MESSAGE_URL, {
        method: "POST",
        credentials: "same-origin",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCSRFToken(),
        },
        body: JSON.stringify({
            message,
            destinations,
        }),
    })
        .then(async (res) => {
            const data = await res.json().catch(() => ({}));
            if (!res.ok || !data.success) {
                throw new Error(data.error || "Could not forward message");
            }
            return data;
        })
        .then((data) => {
            closeForwardModal();
            const count = Number(data.forwarded_count || selected.length);
            showToast(`Forwarded to ${count} ${count === 1 ? "chat" : "chats"}.`, "success");
            refreshUnreadBadges();
        })
        .catch((err) => {
            showToast(err.message || "Could not forward message", "error");
        })
        .finally(() => {
            if (!submitBtn) return;
            submitBtn.dataset.loading = "0";
            submitBtn.disabled = false;
            submitBtn.textContent = "Forward";
        });
}

function toggleSelectionForWrapper(wrapper) {
    const id = String(wrapper.dataset.id || "");
    if (!id) return;
    if (selectedMessageIds.has(id)) {
        selectedMessageIds.delete(id);
        wrapper.classList.remove("is-selected");
    } else {
        selectedMessageIds.add(id);
        wrapper.classList.add("is-selected");
    }
    updateSelectionToolbar();
}

function focusTextInputAtEnd(input) {
    if (!input) return;
    const placeCaretAtEnd = () => {
        const cursorAt = input.value.length;
        try {
            input.setSelectionRange(cursorAt, cursorAt);
        } catch (err) {
            // Ignore browsers/input types that do not support selection API.
        }
    };
    try {
        input.focus({ preventScroll: true });
    } catch (err) {
        input.focus();
    }
    placeCaretAtEnd();
    requestAnimationFrame(placeCaretAtEnd);
    setTimeout(placeCaretAtEnd, 0);
}

function startEdit(id) {
    if (!requireOnlineAction()) return;
    if (editingId) return;
    const bubble = document.getElementById(`text-${id}`);
    if (!bubble) return;
    const wrapper = bubble.closest('.message-wrapper');
    const isCode = wrapper?.dataset.messageType === "code";
    const metaHtml = bubble.querySelector(".message-meta")?.outerHTML || "";

    // Get current text properly
    let currentText = "";
    if (isCode) {
        const codeEl = bubble.querySelector("pre.chat-code-block code");
        currentText = codeEl?.textContent || "";
    } else {
        currentText = bubble.querySelector("p")?.innerText || "";
    }

    editingId = id;
    bubble.innerHTML = metaHtml;

    if (isCode) {
        const textarea = document.createElement("textarea");
        textarea.id = `edit-input-${id}`;
        textarea.className = "form-control";
        textarea.value = currentText;
        textarea.style.width = "100%";
        textarea.style.minHeight = "120px";
        textarea.style.fontFamily = "monospace";
        bubble.prepend(textarea);
        focusTextInputAtEnd(textarea);

        textarea.addEventListener("keydown", (event) => {
            if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
                event.preventDefault();
                const newText = textarea.value; // preserve all whitespace
                if (newText) sendSocketPayload({ action: "edit", id, message: newText, message_type: "code" });
                editingId = null;
            }
            if (event.key === "Escape") {
                bubble.innerHTML = renderCodeBlock(currentText, id) + metaHtml;
                editingId = null;
            }
        });
    } else {
        const input = document.createElement("input");
        input.type = "text";
        input.id = `edit-input-${id}`;
        input.className = "form-control form-control-sm";
        input.value = currentText;
        bubble.prepend(input);
        focusTextInputAtEnd(input);

        input.addEventListener("keydown", (event) => {
            if (event.key === "Enter") {
                event.preventDefault();
                const newText = input.value.trim();
                if (newText) sendSocketPayload({ action: "edit", id, message: newText });
                editingId = null;
            }
            if (event.key === "Escape") {
                bubble.innerHTML = `<p class="message-text">${linkifyText(escapeHtml(currentText))}</p>${metaHtml}`;
                editingId = null;
            }
        });
    }
}

function initMessageInfoModal() {
    const closeButtons = [document.getElementById("closeMessageInfoModal"), document.getElementById("closeMessageInfoBtn")];
    closeButtons.forEach((btn) => {
        if (!btn || btn.dataset.bound === "1") return;
        btn.dataset.bound = "1";
        btn.addEventListener("click", () => toggleModal("messageInfoModal", false));
    });
}

function openMessageInfo(wrapper) {
    const id = wrapper?.dataset?.id;
    if (!id || !MESSAGE_INFO_URL_TEMPLATE) return;
    toggleModal("messageInfoModal", true);
    setMessageInfo("Loading...", "Loading...", "Loading...", "Loading...");
    const url = MESSAGE_INFO_URL_TEMPLATE.replace("/0/", `/${id}/`);
    fetch(url, { credentials: "same-origin" })
        .then((res) => res.json())
        .then((data) => {
            if (data.error) throw new Error(data.error);
            const delivered = data.room_type === "group" ? "Unavailable in group" : data.is_delivered ? formatInfoDate(data.delivered_at) : "Not delivered";
            const seen = data.room_type === "group" ? "Unavailable in group" : data.is_seen ? formatInfoDate(data.seen_at) : "Not read";
            setMessageInfo(data.sender_name || "-", formatInfoDate(data.created_at), delivered, seen);
        })
        .catch((err) => setMessageInfo("Unavailable", err.message || "-", "-", "-"));
}

function setMessageInfo(sender, sent, delivered, seen) {
    const senderNode = document.getElementById("msgInfoSender");
    const sentNode = document.getElementById("msgInfoSent");
    const deliveredNode = document.getElementById("msgInfoDelivered");
    const seenNode = document.getElementById("msgInfoSeen");
    if (senderNode) senderNode.textContent = sender;
    if (sentNode) sentNode.textContent = sent;
    if (deliveredNode) deliveredNode.textContent = delivered;
    if (seenNode) seenNode.textContent = seen;
}

function formatInfoDate(isoString) {
    if (!isoString) return "-";
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return "-";
    return date.toLocaleString([], {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
    });
}

function showToast(message, type = "info", timeout = 2400) {
    const container = document.getElementById("chatToastContainer");
    if (!container) return null;
    const toast = document.createElement("div");
    toast.className = `chat-toast ${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    requestAnimationFrame(() => toast.classList.add("show"));

    if (timeout > 0) {
        setTimeout(() => {
            toast.classList.remove("show");
            setTimeout(() => toast.remove(), 180);
        }, timeout);
    }

    return toast; // Return for manual removal
}

function cssEscape(value) {
    if (window.CSS && typeof window.CSS.escape === "function") {
        return window.CSS.escape(value);
    }
    return String(value).replace(/[^a-zA-Z0-9_-]/g, "\\$&");
}

function updateGroupIconPreview(kind, file) {
    const config = kind === "edit"
        ? { wrapId: "editGroupIconPreviewWrap", imgId: "editGroupIconPreviewImg" }
        : { wrapId: "groupIconPreviewWrap", imgId: "groupIconPreviewImg" };

    const wrap = document.getElementById(config.wrapId);
    const img = document.getElementById(config.imgId);
    if (!wrap || !img) return;

    const previousUrl = groupIconPreviewUrls[kind] || "";
    if (previousUrl) {
        URL.revokeObjectURL(previousUrl);
        groupIconPreviewUrls[kind] = "";
    }

    if (!file || !String(file.type || "").toLowerCase().startsWith("image/")) {
        img.removeAttribute("src");
        wrap.hidden = true;
        return;
    }

    const objectUrl = URL.createObjectURL(file);
    groupIconPreviewUrls[kind] = objectUrl;
    img.src = objectUrl;
    wrap.hidden = false;
}

function clearGroupIconPreview(kind) {
    updateGroupIconPreview(kind, null);
}

function initGroupIconPreviewHandlers() {
    const createInput = document.getElementById("groupIconInput");
    if (createInput && createInput.dataset.previewBound !== "1") {
        createInput.dataset.previewBound = "1";
        createInput.addEventListener("change", (event) => {
            const file = event.target?.files?.[0] || null;
            updateGroupIconPreview("create", file);
        });
    }
    if (createInput) {
        updateGroupIconPreview("create", createInput.files?.[0] || null);
    }

    const editInput = document.getElementById("editGroupIconInput");
    if (editInput && editInput.dataset.previewBound !== "1") {
        editInput.dataset.previewBound = "1";
        editInput.addEventListener("change", (event) => {
            const file = event.target?.files?.[0] || null;
            updateGroupIconPreview("edit", file);
        });
    }
    if (editInput) {
        updateGroupIconPreview("edit", editInput.files?.[0] || null);
    }
}

function getDefaultGroupAvatarSvgMarkup() {
    return `<svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><path d="M16 11c1.66 0 2.99-1.34 2.99-3S17.66 5 16 5c-1.66 0-3 1.34-3 3s1.34 3 3 3zm-8 0c1.66 0 2.99-1.34 2.99-3S9.66 5 8 5C6.34 5 5 6.34 5 8s1.34 3 3 3zm0 2c-2.33 0-7 1.17-7 3.5V19h14v-2.5c0-2.33-4.67-3.5-7-3.5zm8 0c-.29 0-.62.02-.97.05 1.16.84 1.97 1.97 1.97 3.45V19h6v-2.5c0-2.33-4.67-3.5-7-3.5z" /></svg>`;
}

function setSidebarGroupAvatar(avatarNode, iconUrl, groupName) {
    if (!avatarNode) return;
    const cleanUrl = String(iconUrl || "").trim();
    avatarNode.innerHTML = "";
    if (!cleanUrl) {
        avatarNode.insertAdjacentHTML("beforeend", getDefaultGroupAvatarSvgMarkup());
        return;
    }
    const img = document.createElement("img");
    img.src = cleanUrl;
    img.alt = String(groupName || "Group");
    img.onerror = function onSidebarGroupImageError() {
        this.onerror = null;
        this.src = "/static/images/default.jpg";
    };
    avatarNode.appendChild(img);
}

function setHeaderGroupAvatar(iconUrl, groupName) {
    if (CHAT_TYPE !== "group") return;
    const headerAvatar = document.querySelector(".chat-header-avatar");
    if (!headerAvatar) return;
    const cleanUrl = String(iconUrl || "").trim();
    headerAvatar.innerHTML = "";
    if (!cleanUrl) {
        const fallback = document.createElement("div");
        fallback.className = "group-avatar-header";
        fallback.innerHTML = getDefaultGroupAvatarSvgMarkup();
        headerAvatar.appendChild(fallback);
        return;
    }
    const img = document.createElement("img");
    img.src = cleanUrl;
    img.alt = String(groupName || ROOM_NAME || "Group");
    img.onerror = function onHeaderGroupImageError() {
        this.onerror = null;
        this.src = "/static/images/default.jpg";
    };
    headerAvatar.appendChild(img);
}

function setAddMemberRowState(memberId, isMember) {
    const memberKey = String(memberId || "");
    if (!memberKey) return;
    const row = document.querySelector(`.add-member-row[data-member-id="${cssEscape(memberKey)}"]`);
    if (!row) return;
    const checkbox = row.querySelector(".addMemberCheckbox");
    if (!checkbox) return;
    row.classList.toggle("is-member", Boolean(isMember));
    checkbox.checked = Boolean(isMember);
    checkbox.disabled = Boolean(isMember);
    const existingHint = row.querySelector(".member-hint");
    if (isMember) {
        if (!existingHint) {
            const hint = document.createElement("small");
            hint.className = "member-hint";
            hint.textContent = "Already in group";
            row.appendChild(hint);
        }
    } else if (existingHint) {
        existingHint.remove();
    }
}

function syncGroupMembersCount(totalMembers) {
    const node = document.getElementById("groupMembersCount");
    const normalized = Number(totalMembers);
    if (!node || !Number.isFinite(normalized)) return;
    node.textContent = String(Math.max(0, normalized));
}

function appendGroupMemberRow(member) {
    const list = document.getElementById("groupMembersList");
    if (!list) return;
    const memberId = String(member?.id || "");
    if (!memberId) return;

    const existing = list.querySelector(`.member-item[data-member-id="${cssEscape(memberId)}"]`);
    if (existing) return;

    const emptyState = list.querySelector(".chat-muted-note");
    if (emptyState) emptyState.remove();

    const item = document.createElement("div");
    item.className = "member-item";
    item.dataset.memberId = memberId;

    const avatar = document.createElement("div");
    avatar.className = "member-avatar";
    const avatarImg = document.createElement("img");
    avatarImg.src = String(member.image_url || "/static/images/default.jpg");
    avatarImg.alt = String(member.name || "Member");
    avatarImg.onerror = function onMemberImageError() {
        this.onerror = null;
        this.src = "/static/images/default.jpg";
    };
    avatar.appendChild(avatarImg);

    const info = document.createElement("div");
    info.className = "member-info";

    const name = document.createElement("div");
    name.className = "member-name";
    name.textContent = String(member.name || "Member");

    const roleWrap = document.createElement("div");
    roleWrap.className = "member-role";
    const rolePill = document.createElement("span");
    const roleText = String(member.role_label || "Member");
    rolePill.className = "role-pill";
    rolePill.textContent = roleText;
    if (roleText.toLowerCase() === "creator") rolePill.classList.add("creator");
    else if (roleText.toLowerCase() === "admin") rolePill.classList.add("admin");
    roleWrap.appendChild(rolePill);

    info.appendChild(name);
    info.appendChild(roleWrap);

    item.appendChild(avatar);
    item.appendChild(info);

    if (Boolean(chatConfig.can_manage_group) && roleText.toLowerCase() !== "creator") {
        const removeBtn = document.createElement("button");
        removeBtn.className = "btn-cancel member-remove-btn";
        removeBtn.type = "button";
        removeBtn.textContent = "Remove";
        removeBtn.addEventListener("click", () => removeGroupMember(memberId));
        item.appendChild(removeBtn);
    }

    list.appendChild(item);
}

function removeGroupMemberRow(memberId) {
    const list = document.getElementById("groupMembersList");
    if (!list) return;
    const memberKey = String(memberId || "");
    if (!memberKey) return;
    const item = list.querySelector(`.member-item[data-member-id="${cssEscape(memberKey)}"]`);
    if (item) item.remove();
    if (!list.querySelector(".member-item")) {
        const empty = document.createElement("p");
        empty.className = "chat-muted-note";
        empty.textContent = "No members found.";
        list.appendChild(empty);
    }
}

function addGroupMemberId(memberId) {
    const numericId = Number(memberId);
    if (!Number.isFinite(numericId) || numericId <= 0) return;
    if (!GROUP_MEMBER_IDS.some((id) => Number(id) === numericId)) {
        GROUP_MEMBER_IDS.push(numericId);
    }
}

function removeGroupMemberId(memberId) {
    const numericId = Number(memberId);
    if (!Number.isFinite(numericId) || numericId <= 0) return;
    GROUP_MEMBER_IDS = GROUP_MEMBER_IDS.filter((id) => Number(id) !== numericId);
}

function handleMembersAdded(data = {}) {
    const roomKey = String(data.room_key || "");
    if (!roomKey || CHAT_TYPE !== "group" || roomKey !== ROOM_KEY) return;
    const addedMembers = Array.isArray(data.added_members) ? data.added_members : [];
    addedMembers.forEach((member) => {
        addGroupMemberId(member.id);
        setAddMemberRowState(member.id, true);
        appendGroupMemberRow(member);
    });
    if (Number.isFinite(Number(data.total_members))) {
        syncGroupMembersCount(data.total_members);
    } else {
        syncGroupMembersCount(GROUP_MEMBER_IDS.length);
    }
    chatCache.clear();
}

function handleGroupUpdated(data = {}) {
    const roomKey = String(data.room_key || "");
    if (!roomKey) return;
    const hasName = typeof data.name === "string" && data.name.trim().length > 0;
    const hasIcon = Object.prototype.hasOwnProperty.call(data, "icon_url");
    const nextName = hasName ? data.name.trim() : "";
    const nextIconUrl = hasIcon ? String(data.icon_url || "").trim() : "";

    const sidebarRow = document.querySelector(`.user-item[data-type="group"][data-room-key="${cssEscape(roomKey)}"]`);
    if (sidebarRow) {
        if (hasName) {
            const nameNode = sidebarRow.querySelector(".user-name-text");
            if (nameNode) nameNode.textContent = nextName;
        }
        if (hasIcon) {
            const avatarNode = sidebarRow.querySelector(".user-avatar.group-avatar");
            const sidebarGroupName = sidebarRow.querySelector(".user-name-text")?.textContent?.trim() || ROOM_NAME || "Group";
            setSidebarGroupAvatar(avatarNode, nextIconUrl, hasName ? nextName : sidebarGroupName);
        }
    }

    FORWARD_DESTINATIONS = (FORWARD_DESTINATIONS || []).map((destination) => {
        if (destination?.type === "group" && String(destination.room_key || "") === roomKey) {
            if (hasName) return { ...destination, name: nextName };
        }
        return destination;
    });

    if (CHAT_TYPE === "group" && ROOM_KEY === roomKey) {
        if (hasName) {
            ROOM_NAME = nextName;
            const headerName = document.querySelector(".chat-header-text h3");
            if (headerName) headerName.textContent = nextName;
            const groupInfoName = document.getElementById("groupInfoName");
            if (groupInfoName) groupInfoName.textContent = nextName;
            const editNameInput = document.getElementById("editGroupNameInput");
            if (editNameInput) editNameInput.value = nextName;
        }
        if (hasIcon) {
            setHeaderGroupAvatar(nextIconUrl, hasName ? nextName : ROOM_NAME);
        }
    }

    chatCache.clear();
}

function handleGroupMemberExit(data = {}) {
    const roomKey = String(data.room_key || "");
    const memberId = Number(data.member_id || 0);
    if (!roomKey || !Number.isFinite(memberId) || memberId <= 0) return;
    if (CHAT_TYPE !== "group" || ROOM_KEY !== roomKey) return;

    if (memberId === Number(CURRENT_USER_ID || 0)) {
        showToast("You are no longer a member of this group.", "warn");
        const filterSuffix = SELECTED_FILTER ? `?filter=${encodeURIComponent(SELECTED_FILTER)}` : "";
        chatCache.clear();
        loadChatPage(`${CHAT_HOME_URL}${filterSuffix}`, { pushState: true, useCache: false });
        return;
    }

    removeGroupMemberId(memberId);
    setAddMemberRowState(memberId, false);
    removeGroupMemberRow(memberId);
    if (Number.isFinite(Number(data.total_members))) {
        syncGroupMembersCount(data.total_members);
    } else {
        syncGroupMembersCount(GROUP_MEMBER_IDS.length);
    }
    chatCache.clear();
}

function handleMemberRemoved(data = {}) {
    handleGroupMemberExit(data);
}

function handleMemberLeft(data = {}) {
    handleGroupMemberExit(data);
}

window.sendMessage = sendMessage;
window.sendFile = sendFile;
window.toggleMoreMenu = toggleMoreMenu;
window.openGroupModal = openGroupModal;
window.closeGroupModal = closeGroupModal;
window.submitCreateGroup = submitCreateGroup;
window.openGroupInfoModal = openGroupInfoModal;
window.closeGroupInfoModal = closeGroupInfoModal;
window.openGroupMembersModal = openGroupMembersModal;
window.closeGroupMembersModal = closeGroupMembersModal;
window.openAddMembersModal = openAddMembersModal;
window.closeAddMembersModal = closeAddMembersModal;
window.submitAddMembers = submitAddMembers;
window.openEditGroupNameModal = openEditGroupNameModal;
window.closeEditGroupNameModal = closeEditGroupNameModal;
window.submitEditGroupName = submitEditGroupName;
window.openEditGroupIconModal = openEditGroupIconModal;
window.closeEditGroupIconModal = closeEditGroupIconModal;
window.submitEditGroupIcon = submitEditGroupIcon;
window.openPrivateUserInfoModal = openPrivateUserInfoModal;
window.closePrivateUserInfoModal = closePrivateUserInfoModal;
window.removeGroupMember = removeGroupMember;
window.leaveCurrentGroup = leaveCurrentGroup;
window.togglePinCurrentChat = togglePinCurrentChat;
window.clearCurrentChat = clearCurrentChat;
window.toggleMuteCurrentChat = toggleMuteCurrentChat;
window.focusChatSearch = focusChatSearch;
window.openActivePinnedMessage = openActivePinnedMessage;
window.showPreviousPinnedMessage = showPreviousPinnedMessage;
window.showNextPinnedMessage = showNextPinnedMessage;
window.closeForwardModal = closeForwardModal;
window.closeImagePreviewModal = closeImagePreviewModal;
window.reInitChatPage = reInitChatPage;
window.loadChatConfig = loadChatConfig;
