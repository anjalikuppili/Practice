(function (global) {
    "use strict";

    const RETRY_DELAYS_MS = [1000, 2000, 4000, 8000, 10000];

    function safeCall(fn, ...args) {
        if (typeof fn !== "function") return;
        try {
            fn(...args);
        } catch (err) {
            // Keep connection loop resilient even if callbacks fail.
        }
    }

    function createManager() {
        let socket = null;
        let socketUrl = "";
        let reconnectTimer = null;
        let reconnectStep = 0;
        let manualClose = false;
        let hasEverConnected = false;

        const api = {
            onConnected: null,
            onDisconnected: null,
            onReconnectAttempt: null,
            onMessage: null,
            connectSocket,
            closeSocket,
            getSocket: () => socket,
            getState,
            setHandlers,
        };

        function setHandlers(handlers = {}) {
            api.onConnected = handlers.onConnected || null;
            api.onDisconnected = handlers.onDisconnected || null;
            api.onReconnectAttempt = handlers.onReconnectAttempt || null;
            api.onMessage = handlers.onMessage || null;
        }

        function getState() {
            return {
                url: socketUrl,
                readyState: socket ? socket.readyState : WebSocket.CLOSED,
                reconnectScheduled: Boolean(reconnectTimer),
                reconnectDelay: RETRY_DELAYS_MS[Math.min(reconnectStep, RETRY_DELAYS_MS.length - 1)],
            };
        }

        function clearReconnectTimer() {
            if (!reconnectTimer) return;
            clearTimeout(reconnectTimer);
            reconnectTimer = null;
        }

        function nextDelay() {
            return RETRY_DELAYS_MS[Math.min(reconnectStep, RETRY_DELAYS_MS.length - 1)];
        }

        function scheduleReconnect() {
            clearReconnectTimer();
            const delay = nextDelay();
            const attempt = reconnectStep + 1;
            safeCall(api.onReconnectAttempt, {
                url: socketUrl,
                delay,
                attempt,
            });

            reconnectTimer = setTimeout(() => {
                reconnectTimer = null;
                if (manualClose || !socketUrl) return;
                openSocket(socketUrl);
            }, delay);

            if (reconnectStep < RETRY_DELAYS_MS.length - 1) {
                reconnectStep += 1;
            }
        }

        function attachSocketHandlers(currentSocket) {
            currentSocket.onopen = () => {
                clearReconnectTimer();
                reconnectStep = 0;
                const reconnected = hasEverConnected;
                hasEverConnected = true;
                safeCall(api.onConnected, currentSocket, {
                    url: socketUrl,
                    reconnected,
                });
            };

            currentSocket.onclose = (event) => {
                const willReconnect = !manualClose && Boolean(socketUrl);
                safeCall(api.onDisconnected, {
                    url: socketUrl,
                    code: event?.code,
                    reason: event?.reason || "",
                    willReconnect,
                });
                if (willReconnect) scheduleReconnect();
            };

            currentSocket.onerror = () => {
                // Reconnect handling is centralized in onclose.
            };

            currentSocket.onmessage = (event) => {
                safeCall(api.onMessage, event, currentSocket);
            };
        }

        function openSocket(url) {
            manualClose = false;
            socketUrl = String(url || "");
            if (!socketUrl) return null;

            clearReconnectTimer();

            if (socket) {
                try {
                    socket.onopen = null;
                    socket.onclose = null;
                    socket.onerror = null;
                    socket.onmessage = null;
                    if (
                        socket.readyState === WebSocket.OPEN
                        || socket.readyState === WebSocket.CONNECTING
                    ) {
                        socket.close();
                    }
                } catch (err) {
                    // Ignore close failures and move on to fresh socket.
                }
            }

            socket = new WebSocket(socketUrl);
            attachSocketHandlers(socket);
            return socket;
        }

        function connectSocket(url) {
            const nextUrl = String(url || "");
            if (!nextUrl) return null;

            if (
                socket
                && socketUrl === nextUrl
                && (
                    socket.readyState === WebSocket.OPEN
                    || socket.readyState === WebSocket.CONNECTING
                )
            ) {
                return socket;
            }

            return openSocket(nextUrl);
        }

        function closeSocket() {
            manualClose = true;
            clearReconnectTimer();
            reconnectStep = 0;
            socketUrl = "";

            if (!socket) return;
            try {
                socket.onopen = null;
                socket.onclose = null;
                socket.onerror = null;
                socket.onmessage = null;
                if (
                    socket.readyState === WebSocket.OPEN
                    || socket.readyState === WebSocket.CONNECTING
                ) {
                    socket.close();
                }
            } catch (err) {
                // Ignore close failures.
            }
            socket = null;
        }

        return api;
    }

    const defaultManager = createManager();
    const exported = {
        connectSocket(url) {
            return defaultManager.connectSocket(url);
        },
        closeSocket() {
            defaultManager.closeSocket();
        },
        getSocket() {
            return defaultManager.getSocket();
        },
        getState() {
            return defaultManager.getState();
        },
        setHandlers(handlers = {}) {
            defaultManager.setHandlers(handlers);
        },
        createManager,
    };

    Object.defineProperties(exported, {
        onConnected: {
            get() {
                return defaultManager.onConnected;
            },
            set(fn) {
                defaultManager.onConnected = fn;
            },
        },
        onDisconnected: {
            get() {
                return defaultManager.onDisconnected;
            },
            set(fn) {
                defaultManager.onDisconnected = fn;
            },
        },
        onReconnectAttempt: {
            get() {
                return defaultManager.onReconnectAttempt;
            },
            set(fn) {
                defaultManager.onReconnectAttempt = fn;
            },
        },
        onMessage: {
            get() {
                return defaultManager.onMessage;
            },
            set(fn) {
                defaultManager.onMessage = fn;
            },
        },
    });

    global.ChatConnectionManager = exported;
})(window);
