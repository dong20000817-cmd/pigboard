/* 旧版看板注册过 Service Worker。这里让新的 SW 接管后自毁，
   清掉旧缓存并强制刷新一次，避免手机长期停留在旧页面。 */
self.addEventListener('install', () => self.skipWaiting());

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.map((k) => caches.delete(k)));
    const clients = await self.clients.matchAll({ type: 'window' });
    clients.forEach((c) => c.navigate(c.url));
    await self.registration.unregister();
  })());
});
