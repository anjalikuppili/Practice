(function (global) {
    "use strict";

    const DB_NAME = "crm_chat_message_cache";
    const DB_VERSION = 1;
    const STORE_NAME = "messages";

    const MAX_MESSAGES_PER_ROOM = 200;
    const MAX_ROOMS = 20;

    let dbPromise = null;
    let cleanupTimer = null;
    let cleanupRunning = false;
    let cleanupRequested = false;

    function supportsIndexedDb() {
        return typeof indexedDB !== "undefined";
    }

    function requestToPromise(request) {
        return new Promise((resolve, reject) => {
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        });
    }

    function transactionDone(tx) {
        return new Promise((resolve, reject) => {
            tx.oncomplete = () => resolve();
            tx.onerror = () => reject(tx.error);
            tx.onabort = () => reject(tx.error);
        });
    }

    function openDatabase() {
        if (!supportsIndexedDb()) return Promise.resolve(null);
        if (dbPromise) return dbPromise;

        dbPromise = new Promise((resolve, reject) => {
            const request = indexedDB.open(DB_NAME, DB_VERSION);

            request.onupgradeneeded = (event) => {
                const db = event.target.result;
                if (!db.objectStoreNames.contains(STORE_NAME)) {
                    const store = db.createObjectStore(STORE_NAME, { keyPath: "key" });
                    store.createIndex("room_id", "room_id", { unique: false });
                    store.createIndex("timestamp", "timestamp", { unique: false });
                    store.createIndex("updated_at", "updated_at", { unique: false });
                }
            };

            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        }).catch(() => null);

        return dbPromise;
    }

    function normalizeRoomId(roomId) {
        return String(roomId || "").trim();
    }

    function normalizeMessageId(message) {
        if (!message || typeof message !== "object") return "";
        const value = message.id || message.redis_id || message.message_id || message.stableId;
        return String(value || "").trim();
    }

    function normalizeTimestamp(value) {
        const date = value ? new Date(value) : new Date();
        if (Number.isNaN(date.getTime())) return new Date().toISOString();
        return date.toISOString();
    }

    function timestampToMs(value) {
        const date = value ? new Date(value) : null;
        const ms = date ? date.getTime() : 0;
        return Number.isFinite(ms) ? ms : 0;
    }

    function normalizeMessageText(message, existingMessage = "") {
        if (message && (message.is_deleted || message.isDeleted)) {
            return "This message was deleted";
        }
        if (!message || typeof message !== "object") return String(existingMessage || "");
        if (Object.prototype.hasOwnProperty.call(message, "message")) {
            return String(message.message || "");
        }
        return String(existingMessage || "");
    }

    function normalizeSender(message, existingSender = "") {
        if (!message || typeof message !== "object") return String(existingSender || "");
        const sender = message.sender || message.sender_name || message.sender_id || message.user_id || "";
        return String(sender || existingSender || "");
    }

    function scheduleCleanup() {
        if (cleanupTimer) return;
        cleanupTimer = setTimeout(() => {
            cleanupTimer = null;
            cleanupCache().catch(() => {});
        }, 400);
    }

    async function saveMessage(roomId, message) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId || !message || typeof message !== "object") return null;

        const db = await openDatabase();
        if (!db) return null;

        const messageId = normalizeMessageId(message);
        const key = messageId
            ? `${normalizedRoomId}::${messageId}`
            : `${normalizedRoomId}::temp::${Date.now()}::${Math.random().toString(36).slice(2, 9)}`;

        const tx = db.transaction(STORE_NAME, "readwrite");
        const store = tx.objectStore(STORE_NAME);
        let existing = null;
        try {
            existing = await requestToPromise(store.get(key));
        } catch (err) {
            existing = null;
        }

        const timestamp = normalizeTimestamp(
            message.timestamp
            || message.created_at
            || message.updated_at
            || existing?.timestamp
        );

        const record = {
            key,
            room_id: normalizedRoomId,
            message_id: messageId || String(existing?.message_id || ""),
            sender: normalizeSender(message, existing?.sender),
            message: normalizeMessageText(message, existing?.message),
            timestamp,
            message_type: String(
                message.message_type
                || message.messageType
                || existing?.message_type
                || "text"
            ),
            is_deleted: Boolean(
                message.is_deleted
                || message.isDeleted
                || existing?.is_deleted
            ),
            updated_at: new Date().toISOString(),
        };

        await requestToPromise(store.put(record));
        await transactionDone(tx);
        scheduleCleanup();
        return { ...record };
    }

    async function getMessages(roomId) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId) return [];

        const db = await openDatabase();
        if (!db) return [];

        const tx = db.transaction(STORE_NAME, "readonly");
        const store = tx.objectStore(STORE_NAME);
        const index = store.index("room_id");
        const records = await requestToPromise(index.getAll(normalizedRoomId));
        await transactionDone(tx);

        return (records || [])
            .slice()
            .sort((a, b) => timestampToMs(a.timestamp) - timestampToMs(b.timestamp))
            .slice(-MAX_MESSAGES_PER_ROOM)
            .map((record) => ({
                room_id: record.room_id,
                message_id: record.message_id,
                sender: record.sender,
                message: record.message,
                timestamp: record.timestamp,
                message_type: record.message_type || "text",
                is_deleted: Boolean(record.is_deleted),
            }));
    }

    async function cleanupCache() {
        if (cleanupRunning) {
            cleanupRequested = true;
            return;
        }
        cleanupRunning = true;
        cleanupRequested = false;

        try {
            do {
                cleanupRequested = false;
                const db = await openDatabase();
                if (!db) break;

                const txRead = db.transaction(STORE_NAME, "readonly");
                const storeRead = txRead.objectStore(STORE_NAME);
                const allRecords = await requestToPromise(storeRead.getAll());
                await transactionDone(txRead);

                const grouped = new Map();
                (allRecords || []).forEach((record) => {
                    const roomId = normalizeRoomId(record.room_id);
                    if (!roomId) return;
                    if (!grouped.has(roomId)) grouped.set(roomId, []);
                    grouped.get(roomId).push(record);
                });

                const deleteKeys = new Set();
                const roomActivity = [];

                grouped.forEach((records, roomId) => {
                    records.sort((a, b) => timestampToMs(a.timestamp) - timestampToMs(b.timestamp));
                    const latest = records[records.length - 1];
                    roomActivity.push({
                        roomId,
                        latestMs: timestampToMs(latest?.timestamp),
                    });

                    if (records.length > MAX_MESSAGES_PER_ROOM) {
                        const overflow = records.length - MAX_MESSAGES_PER_ROOM;
                        records.slice(0, overflow).forEach((record) => deleteKeys.add(record.key));
                    }
                });

                roomActivity.sort((a, b) => b.latestMs - a.latestMs);
                const roomsToDrop = roomActivity.slice(MAX_ROOMS).map((item) => item.roomId);
                roomsToDrop.forEach((roomId) => {
                    const records = grouped.get(roomId) || [];
                    records.forEach((record) => deleteKeys.add(record.key));
                });

                if (deleteKeys.size > 0) {
                    const txWrite = db.transaction(STORE_NAME, "readwrite");
                    const storeWrite = txWrite.objectStore(STORE_NAME);
                    Array.from(deleteKeys).forEach((key) => {
                        storeWrite.delete(key);
                    });
                    await transactionDone(txWrite);
                }
            } while (cleanupRequested);
        } finally {
            cleanupRunning = false;
        }
    }

    global.ChatMessageCache = {
        MAX_MESSAGES_PER_ROOM,
        MAX_ROOMS,
        saveMessage,
        getMessages,
        cleanupCache,
    };
})(window);
