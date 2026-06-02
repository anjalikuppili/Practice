importScripts("/static/firebase/firebase-app-compat.js");
importScripts("/static/firebase/firebase-messaging-compat.js");

const firebaseConfig = {
  apiKey: "AIzaSyBqbwdtMYhUrMOUhMNNJphQ9C4NVYJ1020",
  authDomain: "nsscrm-73a22.firebaseapp.com",
  projectId: "nsscrm-73a22",
  storageBucket: "nsscrm-73a22.firebasestorage.app",
  messagingSenderId: "553459082579",
  appId: "1:553459082579:web:1714bc7dc612fdf5d42da6",
  measurementId: "G-3B9ZR3KW4W"
};

firebase.initializeApp(firebaseConfig);

const messaging = firebase.messaging();

// Handle DATA-ONLY background messages
messaging.onBackgroundMessage(function (payload) {
  console.log("📩 Background message received:", payload);

  const title = payload.data.title || "New Notification";
  const body = payload.data.body || "";

  self.registration.showNotification(title, {
    body: body,
    icon: "/static/img/nsslogo.png",
    badge: "/static/img/nsslogo.png",
    data: payload.data
  });
});