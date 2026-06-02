(function (global) {
    "use strict";

    const MAX_ROOMS = 20;
    const MAX_MESSAGES_PER_ROOM = 200;

    const rooms = new Map();
    const roomOrder = [];

    function normalizeRoomId(roomId) {
        return String(roomId || "").trim();
    }

    function deepClone(value) {
        if (value === null || value === undefined) return value;
        if (typeof value !== "object") return value;
        try {
            return JSON.parse(JSON.stringify(value));
        } catch (err) {
            return { ...value };
        }
    }

    function messageIdOf(message) {
        if (!message || typeof message !== "object") return "";
        const id = message.id || message.redis_id || message.message_id || message.stableId;
        return String(id || "");
    }

    function reindexRoom(room) {
        room.indexById = new Map();
        room.messages.forEach((message, index) => {
            const id = messageIdOf(message);
            if (id) room.indexById.set(id, index);
        });
    }

    function touchRoom(roomId) {
        const idx = roomOrder.indexOf(roomId);
        if (idx >= 0) roomOrder.splice(idx, 1);
        roomOrder.push(roomId);
    }

    function evictExtraRooms() {
        while (roomOrder.length > MAX_ROOMS) {
            const oldestRoomId = roomOrder.shift();
            if (!oldestRoomId) continue;
            rooms.delete(oldestRoomId);
        }
    }

    function trimRoomMessages(room) {
        if (room.messages.length <= MAX_MESSAGES_PER_ROOM) return;
        room.messages = room.messages.slice(room.messages.length - MAX_MESSAGES_PER_ROOM);
        reindexRoom(room);
    }

    function ensureRoom(roomId) {
        let room = rooms.get(roomId);
        if (!room) {
            room = {
                messages: [],
                indexById: new Map(),
                snapshot: null,
            };
            rooms.set(roomId, room);
        }
        touchRoom(roomId);
        evictExtraRooms();
        return room;
    }

    function saveMessage(roomId, message) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId || !message || typeof message !== "object") return null;

        const room = ensureRoom(normalizedRoomId);
        const messageCopy = deepClone(message);
        const messageId = messageIdOf(messageCopy);

        if (messageId && room.indexById.has(messageId)) {
            const existingIndex = room.indexById.get(messageId);
            room.messages[existingIndex] = {
                ...room.messages[existingIndex],
                ...messageCopy,
            };
            return deepClone(room.messages[existingIndex]);
        }

        room.messages.push(messageCopy);
        if (messageId) {
            room.indexById.set(messageId, room.messages.length - 1);
        }
        trimRoomMessages(room);
        return deepClone(messageCopy);
    }

    function getMessages(roomId) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId) return [];
        const room = rooms.get(normalizedRoomId);
        if (!room) return [];
        touchRoom(normalizedRoomId);
        return room.messages.map((message) => deepClone(message));
    }

    function hasRoom(roomId) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId) return false;
        const room = rooms.get(normalizedRoomId);
        return Boolean(room && room.messages.length);
    }

    function replaceMessages(roomId, messages = []) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId) return [];
        const room = ensureRoom(normalizedRoomId);
        room.messages = [];
        room.indexById = new Map();

        if (Array.isArray(messages)) {
            messages.forEach((message) => {
                if (message && typeof message === "object") {
                    saveMessage(normalizedRoomId, message);
                }
            });
        }

        trimRoomMessages(room);
        return getMessages(normalizedRoomId);
    }

    function removeMessage(roomId, messageId) {
        const normalizedRoomId = normalizeRoomId(roomId);
        const normalizedMessageId = String(messageId || "");
        if (!normalizedRoomId || !normalizedMessageId) return false;

        const room = rooms.get(normalizedRoomId);
        if (!room || !room.indexById.has(normalizedMessageId)) return false;

        const removeIndex = room.indexById.get(normalizedMessageId);
        room.messages.splice(removeIndex, 1);
        reindexRoom(room);
        touchRoom(normalizedRoomId);
        return true;
    }

    function saveRoomSnapshot(roomId, snapshot) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId || !snapshot || typeof snapshot !== "object") return;
        const room = ensureRoom(normalizedRoomId);
        room.snapshot = deepClone(snapshot);
    }

    function getRoomSnapshot(roomId) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId) return null;
        const room = rooms.get(normalizedRoomId);
        if (!room || !room.snapshot) return null;
        touchRoom(normalizedRoomId);
        return deepClone(room.snapshot);
    }

    function clearRoom(roomId) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId) return;
        rooms.delete(normalizedRoomId);
        const idx = roomOrder.indexOf(normalizedRoomId);
        if (idx >= 0) roomOrder.splice(idx, 1);
    }

    function getRoomIds() {
        return roomOrder.slice();
    }

    global.ChatMemoryCache = {
        MAX_ROOMS,
        MAX_MESSAGES_PER_ROOM,
        saveMessage,
        getMessages,
        hasRoom,
        replaceMessages,
        removeMessage,
        saveRoomSnapshot,
        getRoomSnapshot,
        clearRoom,
        getRoomIds,
    };
})(window);
