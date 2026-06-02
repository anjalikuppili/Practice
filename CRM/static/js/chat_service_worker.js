const CHAT_CACHE_NAME = "crm-chat-offline-v1";
const CHAT_CACHE_PATHS = [
    "/chat/",
    "/static/chat_page.js",
    "/static/chat_page.css",
    "/static/js/chat_page.js",
    "/static/css/group_chat_page.css",
];

function cacheKey(path) {
    return new Request(path, { method: "GET" });
}

function normalizePath(value) {
    try {
        return new URL(value, self.location.origin).pathname;
    } catch (err) {
        return String(value || "");
    }
}

const CACHEABLE_PATHS = new Set(CHAT_CACHE_PATHS.map((item) => normalizePath(item)));

async function warmCache() {
    const cache = await caches.open(CHAT_CACHE_NAME);
    await Promise.all(CHAT_CACHE_PATHS.map(async (path) => {
        try {
            const response = await fetch(path, { cache: "reload" });
            if (!response || !response.ok) return;
            await cache.put(cacheKey(normalizePath(path)), response.clone());
        } catch (err) {
            // Ignore warm-up failures and keep install resilient.
        }
    }));
}

self.addEventListener("install", (event) => {
    event.waitUntil(warmCache());
    self.skipWaiting();
});

self.addEventListener("activate", (event) => {
    event.waitUntil((async () => {
        const keys = await caches.keys();
        await Promise.all(
            keys
                .filter((name) => name !== CHAT_CACHE_NAME)
                .map((name) => caches.delete(name))
        );
        await self.clients.claim();
    })());
});

self.addEventListener("fetch", (event) => {
    const { request } = event;
    if (!request || request.method !== "GET") return;

    const url = new URL(request.url);
    if (url.origin !== self.location.origin) return;

    if (url.pathname.startsWith("/chat/api/")) return;

    const pathname = normalizePath(url.pathname);
    const isDirectCachedAsset = CACHEABLE_PATHS.has(pathname);
    const isChatNavigation = request.mode === "navigate" && pathname.startsWith("/chat/");
    if (!isDirectCachedAsset && !isChatNavigation) return;

    event.respondWith((async () => {
        const cache = await caches.open(CHAT_CACHE_NAME);

        if (isDirectCachedAsset) {
            const key = cacheKey(pathname);
            try {
                const networkResponse = await fetch(request);
                if (networkResponse && networkResponse.ok) {
                    cache.put(key, networkResponse.clone());
                }
                return networkResponse;
            } catch (err) {
                const cachedResponse = await cache.match(key);
                if (cachedResponse) return cachedResponse;
                throw err;
            }
        }

        try {
            return await fetch(request);
        } catch (err) {
            const fallback = await cache.match(cacheKey("/chat/"));
            if (fallback) return fallback;
            throw err;
        }
    })());
});
