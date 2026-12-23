// Last service worker of this site. app.py serves it as /sw.js while
// REDIRECT_TARGET is set, so that installed offline copies disappear as well.
const MOVED_PAGE = '/umzug';

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(removeOfflineCopy());
});

// No fetch handler: from here on every request goes to the network.

async function removeOfflineCopy() {
  try {
    const names = await caches.keys();
    await Promise.all(
      names.filter((name) => name.startsWith('drehbuch-cache-')).map((name) => caches.delete(name))
    );
  } catch (error) {
    console.warn('[SW] Caches could not be removed:', error);
  }

  // Only pages of this worker can be reloaded, so claim them before leaving.
  await self.clients.claim();
  const windows = await self.clients.matchAll({ type: 'window' });
  await self.registration.unregister();

  // MOVED_PAGE is where the reload leads: leaving it alone keeps the notes on
  // screen and rules out a loop.
  await Promise.all(
    windows
      .filter((client) => new URL(client.url).pathname !== MOVED_PAGE)
      .map((client) => client.navigate(client.url).catch(() => { /* already leaving */ }))
  );
}
