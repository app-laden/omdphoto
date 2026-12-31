const VERSION = '0.22.1';
const CACHE = 'omdphoto-cache-' + VERSION;
const DATEIEN = ['./', 'index.html', 'galerie.js', 'exif.js', 'manifest.webmanifest', 'symbol-180.png', 'symbol-192.png', 'symbol-512.png'];
self.addEventListener('install', e => e.waitUntil(caches.open(CACHE).then(c =>
  Promise.all(DATEIEN.map(async d => {
    const r = await fetch(new Request(d, { cache: 'reload' }));
    if (!r.ok) throw new Error(d);
    await c.put(d, r);
  })))));
self.addEventListener('activate', e => e.waitUntil(caches.keys()
  .then(k => Promise.all(k.filter(n => n.startsWith('omdphoto-cache-') && n !== CACHE).map(n => caches.delete(n))))
  .then(() => self.clients.claim())));
self.addEventListener('message', e => { if (e.data === 'uebernehmen') self.skipWaiting(); });
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || /\.(py|sh)$/.test(u.pathname)) return;
  e.respondWith(caches.open(CACHE).then(c => c.match(e.request, { ignoreSearch: true })).then(r => r || fetch(e.request)));
});
