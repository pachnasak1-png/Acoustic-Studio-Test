const CACHE_NAME = "stagemix-live-shell-v1-20261218";
const APP_SHELL = [
  new URL("./index.html", self.registration.scope).href,
  new URL("./manifest.webmanifest", self.registration.scope).href,
  new URL("./vendor/soundtouch/index.js", self.registration.scope).href,
  new URL("./vendor/soundtouch/processOffline.js", self.registration.scope).href,
  new URL("./vendor/soundtouch/SoundTouchNode.js", self.registration.scope).href,
  new URL("./vendor/soundtouch/constants.js", self.registration.scope).href,
  new URL("./vendor/soundtouch/soundtouch-processor.js", self.registration.scope).href
];

self.addEventListener("install", event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    await cache.addAll(APP_SHELL);
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter(name => name.startsWith("stagemix-live-shell-") && name !== CACHE_NAME)
      .map(name => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  const indexUrl = new URL("./index.html", self.registration.scope).href;
  const manifestUrl = new URL("./manifest.webmanifest", self.registration.scope).href;
  const vendorPath = new URL("./vendor/soundtouch/", self.registration.scope).pathname;
  const isShellAsset = url.href === manifestUrl || url.pathname.startsWith(vendorPath);
  if (request.mode !== "navigate" && !isShellAsset) return;

  if (request.mode === "navigate") {
    event.respondWith((async () => {
      try {
        const response = await fetch(request);
        if (response && response.ok) {
          const cache = await caches.open(CACHE_NAME);
          await cache.put(indexUrl, response.clone());
        }
        return response;
      } catch {
        return (await caches.match(indexUrl)) || Response.error();
      }
    })());
    return;
  }

  event.respondWith((async () => {
    const cached = await caches.match(request);
    if (cached) return cached;
    const response = await fetch(request);
    if (response && response.ok) {
      const cache = await caches.open(CACHE_NAME);
      await cache.put(request, response.clone());
    }
    return response;
  })());
});
