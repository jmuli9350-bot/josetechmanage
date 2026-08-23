const CACHE_NAME = 'josetech-shell-v3';
const SHELL_ASSETS = [
  '/static/style.css',
  '/static/Stylys.css',
  '/static/script.js',
  '/static/pwa.js',
  '/static/favicon.svg',
  '/static/edusmart-logo.svg',
  '/static/manifest.webmanifest',
  '/static/offline.html',
  '/welcome/',
  '/login/'
];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE_NAME).then(async cache => {
    await Promise.allSettled(SHELL_ASSETS.map(asset => cache.add(asset)));
  }));
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys => Promise.all(
      keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key))
    ))
  );
  self.clients.claim();
});

self.addEventListener('sync', event => {
  if (event.tag === 'offline-sync') {
    event.waitUntil(
      self.clients.matchAll({ type: 'window', includeUncontrolled: true })
        .then(clients => clients.forEach(client => client.postMessage({ type: 'offline-sync' })))
    );
  }
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || new URL(request.url).origin !== self.location.origin) return;

  const url = new URL(request.url);
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(caches.match(request).then(cached => cached || fetch(request).then(response => {
      if (response.ok) {
        const copy = response.clone();
        caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
      }
      return response;
    })));
    return;
  }

  // Only public pages use an offline fallback. Authenticated pages stay
  // network-only so cached records cannot cross user or school sessions.
  if (request.mode === 'navigate' && ['/welcome/', '/login/'].includes(url.pathname)) {
    event.respondWith(fetch(request).then(response => {
      if (response.ok) {
        const copy = response.clone();
        caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
      }
      return response;
    }).catch(() => caches.match(request).then(cached => cached || caches.match('/static/offline.html'))));
  }
});
