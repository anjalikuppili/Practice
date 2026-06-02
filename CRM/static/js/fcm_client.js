// static/js/fcm_client.js

import { initializeApp } from "https://www.gstatic.com/firebasejs/9.23.0/firebase-app.js";
import {
  getMessaging,
  getToken,
  onMessage,
} from "https://www.gstatic.com/firebasejs/9.23.0/firebase-messaging.js";

const firebaseConfig = {
  apiKey: "AIzaSyBqbwdtMYhUrMOUhMNNJphQ9C4NVYJ1020",
  authDomain: "nsscrm-73a22.firebaseapp.com",
  projectId: "nsscrm-73a22",
  storageBucket: "nsscrm-73a22.firebasestorage.app",
  messagingSenderId: "553459082579",
  appId: "1:553459082579:web:1714bc7dc612fdf5d42da6",
  measurementId: "G-3B9ZR3KW4W"
};

const app = initializeApp(firebaseConfig);
const messaging = getMessaging(app);

// 🔒 Prevent multiple rapid fetch calls
let lastFetchTime = 0;
const FETCH_COOLDOWN = 1000; // 1 second

// CSRF helper
function getCookie(name) {
  let value = null;
  document.cookie.split(";").forEach(cookie => {
    cookie = cookie.trim();
    if (cookie.startsWith(name + "=")) {
      value = decodeURIComponent(cookie.substring(name.length + 1));
    }
  });
  return value;
}

// 🔄 Send token to backend
async function sendTokenToBackend(token) {
  try {
    const res = await fetch("/notifications/save-fcm-token/", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin",
      body: JSON.stringify({ fcm_token: token })
    });

    const data = await res.json();
    console.log("📡 Token save response:", data);
  } catch (err) {
    console.error("❌ Token save failed:", err);
  }
}

// 🚀 Initialize FCM
async function initFCM() {
  try {
    if (!("serviceWorker" in navigator)) {
      console.warn("⚠️ Service Worker not supported");
      return;
    }

    const registration = await navigator.serviceWorker.register("/firebase-messaging-sw.js");
    console.log("✅ Service worker registered:", registration);

    const permission = await Notification.requestPermission();
    console.log("🔔 Notification permission:", permission);

    if (permission !== "granted") {
      console.warn("❌ Notification permission denied");
      return;
    }

    const vapidKey = "BAsBXa0hJj3R7sOF57KdlIBG7HXAeFFTucLlV330k0kbHHGjzD3SLcxZ4NYjgvoaJq2a_MYQW09aQzuIuU6bCtk";

    const currentToken = await getToken(messaging, {
      vapidKey,
      serviceWorkerRegistration: registration
    });

    if (!currentToken) {
      console.warn("⚠️ No FCM token received");
      return;
    }

    console.log("🔑 FCM Token:", currentToken);
    await sendTokenToBackend(currentToken);

  } catch (err) {
    console.error("🔥 FCM init error:", err);
  }
}

// 🔔 Foreground message handler
onMessage(messaging, (payload) => {
  console.log("📩 Foreground notification received:", payload);

  const title =
    payload.notification?.title ||
    payload.data?.title ||
    "New Notification";

  const body =
    payload.notification?.body ||
    payload.data?.body ||
    "";

  // Show browser notification
  if (Notification.permission === "granted") {
    new Notification(title, {
      body,
      icon: "/static/img/nsslogo.png"
    });
  }

  // ✅ Debounce fetch to avoid multiple calls
  const now = Date.now();
  if (now - lastFetchTime < FETCH_COOLDOWN) {
    console.log("⏳ Skipping fetch (cooldown)");
    return;
  }

  lastFetchTime = now;

  // 🔄 Refresh notifications
  if (typeof window.fetchNotifications === "function") {
    try {
      console.log("🔄 Updating notification UI...");
      window.fetchNotifications();
    } catch (err) {
      console.error("❌ fetchNotifications failed:", err);
    }
  } else {
    console.warn("⚠️ fetchNotifications not available");
  }
});

// 🚀 Start on load
document.addEventListener("DOMContentLoaded", initFCM);