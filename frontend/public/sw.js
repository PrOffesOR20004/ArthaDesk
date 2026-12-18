// ArthaDesk v0.7.4 Service Worker — Browser Desktop Notifications & Web Push Support
// Read-only trading assistant: never executes broker orders.

self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  let payload = {
    title: "ArthaDesk AI Alert",
    body: "Important market or portfolio insight requires your attention.",
    route: "/dashboard",
    tag: "arthadesk-ai-insight",
  };
  try {
    if (event.data) {
      const parsed = event.data.json();
      payload = { ...payload, ...parsed };
    }
  } catch {
    if (event.data) {
      payload.body = event.data.text();
    }
  }

  event.waitUntil(
    self.registration.showNotification(payload.title, {
      body: payload.body,
      tag: payload.tag || "arthadesk-ai-insight",
      data: { route: payload.route || "/dashboard" },
      requireInteraction: payload.severity === "CRITICAL",
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const targetRoute = (event.notification.data && event.notification.data.route) || "/dashboard";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clientList) => {
      for (const client of clientList) {
        if ("focus" in client) {
          client.focus();
          client.postMessage({ type: "ARTHADESK_NAVIGATE", route: targetRoute });
          return;
        }
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(targetRoute);
      }
      return undefined;
    })
  );
});
