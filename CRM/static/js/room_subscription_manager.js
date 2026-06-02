(function (global) {
    "use strict";

    const DEFAULT_MAX_ROOMS = 5;

    let maxRooms = DEFAULT_MAX_ROOMS;
    const subscriptions = new Map();
    const recentRooms = [];

    function normalizeRoomId(roomId) {
        return String(roomId || "").trim();
    }

    function safeCall(fn, ...args) {
        if (typeof fn !== "function") return;
        try {
            fn(...args);
        } catch (err) {
            // Keep room subscriptions stable even if callback code fails.
        }
    }

    function touchRoom(roomId) {
        const idx = recentRooms.indexOf(roomId);
        if (idx >= 0) recentRooms.splice(idx, 1);
        recentRooms.push(roomId);
    }

    function createFallbackManager() {
        let socket = null;
        return {
            onConnected: null,
            onDisconnected: null,
            onReconnectAttempt: null,
            onMessage: null,
            connectSocket(url) {
                const targetUrl = String(url || "");
                if (!targetUrl) return null;
                if (socket) {
                    try {
                        socket.close();
                    } catch (err) {}
                }
                socket = new WebSocket(targetUrl);
                socket.onopen = () => safeCall(this.onConnected, socket, { url: targetUrl, reconnected: false });
                socket.onclose = (event) => safeCall(this.onDisconnected, {
                    url: targetUrl,
                    code: event?.code,
                    reason: event?.reason || "",
                    willReconnect: false,
                });
                socket.onerror = () => {};
                socket.onmessage = (event) => safeCall(this.onMessage, event, socket);
                return socket;
            },
            closeSocket() {
                if (!socket) return;
                try {
                    socket.close();
                } catch (err) {}
                socket = null;
            },
            getSocket() {
                return socket;
            },
        };
    }

    function createConnectionManager() {
        if (
            global.ChatConnectionManager
            && typeof global.ChatConnectionManager.createManager === "function"
        ) {
            return global.ChatConnectionManager.createManager();
        }
        return createFallbackManager();
    }

    function buildHandlers(options = {}) {
        return {
            onConnected: typeof options.onConnected === "function" ? options.onConnected : null,
            onDisconnected: typeof options.onDisconnected === "function" ? options.onDisconnected : null,
            onReconnectAttempt: typeof options.onReconnectAttempt === "function" ? options.onReconnectAttempt : null,
            onMessage: typeof options.onMessage === "function" ? options.onMessage : null,
        };
    }

    function shouldRefreshHandlers(options = {}) {
        return (
            Object.prototype.hasOwnProperty.call(options, "onConnected")
            || Object.prototype.hasOwnProperty.call(options, "onDisconnected")
            || Object.prototype.hasOwnProperty.call(options, "onReconnectAttempt")
            || Object.prototype.hasOwnProperty.call(options, "onMessage")
        );
    }

    function wireEntryHandlers(entry) {
        const manager = entry.manager;
        if (!manager) return;

        manager.onConnected = (socket, meta) => {
            entry.socket = socket;
            safeCall(entry.handlers.onConnected, socket, meta, entry);
        };
        manager.onDisconnected = (meta) => {
            safeCall(entry.handlers.onDisconnected, meta, entry);
        };
        manager.onReconnectAttempt = (meta) => {
            safeCall(entry.handlers.onReconnectAttempt, meta, entry);
        };
        manager.onMessage = (event, socket) => {
            safeCall(entry.handlers.onMessage, event, socket, entry);
        };
    }

    function createEntry(roomId) {
        const manager = createConnectionManager();
        const entry = {
            roomId,
            url: "",
            manager,
            socket: null,
            handlers: buildHandlers({}),
            setHandlers(nextHandlers = {}) {
                this.handlers = buildHandlers(nextHandlers);
                wireEntryHandlers(this);
            },
            connect(url) {
                if (url) this.url = String(url);
                if (!this.url || !this.manager || typeof this.manager.connectSocket !== "function") {
                    return null;
                }
                this.socket = this.manager.connectSocket(this.url);
                return this.socket;
            },
            close() {
                if (this.manager && typeof this.manager.closeSocket === "function") {
                    this.manager.closeSocket();
                }
                this.socket = null;
            },
            getSocket() {
                if (this.manager && typeof this.manager.getSocket === "function") {
                    return this.manager.getSocket();
                }
                return this.socket;
            },
        };
        wireEntryHandlers(entry);
        return entry;
    }

    function subscribeRoom(roomId, options = {}) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId) return null;

        let entry = subscriptions.get(normalizedRoomId);
        if (!entry) {
            entry = createEntry(normalizedRoomId);
            subscriptions.set(normalizedRoomId, entry);
        }

        if (options.url) {
            entry.url = String(options.url);
        }

        if (shouldRefreshHandlers(options)) {
            entry.setHandlers(options);
        }

        touchRoom(normalizedRoomId);
        trackRecentRooms();

        if (options.connect !== false && entry.url) {
            entry.connect(entry.url);
        }

        return entry;
    }

    function unsubscribeRoom(roomId) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId) return false;

        const entry = subscriptions.get(normalizedRoomId);
        if (entry) {
            entry.close();
            subscriptions.delete(normalizedRoomId);
        }

        const idx = recentRooms.indexOf(normalizedRoomId);
        if (idx >= 0) recentRooms.splice(idx, 1);
        return Boolean(entry);
    }

    function trackRecentRooms(roomId) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (normalizedRoomId) {
            touchRoom(normalizedRoomId);
        }

        while (recentRooms.length > maxRooms) {
            const oldestRoomId = recentRooms[0];
            unsubscribeRoom(oldestRoomId);
        }

        return recentRooms.slice();
    }

    function configure(options = {}) {
        const parsed = Number(options.maxRooms);
        if (Number.isFinite(parsed) && parsed > 0) {
            maxRooms = Math.floor(parsed);
        } else {
            maxRooms = DEFAULT_MAX_ROOMS;
        }
        trackRecentRooms();
        return maxRooms;
    }

    function getRecentRooms() {
        return recentRooms.slice();
    }

    function getSubscription(roomId) {
        const normalizedRoomId = normalizeRoomId(roomId);
        if (!normalizedRoomId) return null;
        return subscriptions.get(normalizedRoomId) || null;
    }

    global.RoomSubscriptionManager = {
        subscribeRoom,
        unsubscribeRoom,
        trackRecentRooms,
        configure,
        getRecentRooms,
        getSubscription,
    };
})(window);
