// 휴대폰 알림을 받아 띄운다 (요구사항정의서 C5). 화면이 닫혀 있어도 브라우저가 이 파일만 깨워 부른다.
// 파일을 미리 받아 두지는 않는다 — 고친 화면이 늦게 보이는 일이 없다.

const HOME = '/m/';

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

const openPages = () => self.clients.matchAll({ type: 'window', includeUncontrolled: true });

self.addEventListener('push', (event) => {
  event.waitUntil(show(event));
});

async function show(event) {
  // 새 아이폰은 받은 글로 알림을 스스로 띄운다(선언형). 여기서 또 띄우면 두 번 보인다
  if (!event.notification) {
    const { title, body, navigate, tag, lang } = event.data.json().notification;
    await self.registration.showNotification(title, {
      body,
      tag,
      lang,
      renotify: true, // 같은 묶음('새 과제 3건')이 늘어서 다시 왔을 때도 울린다
      icon: '/m/icon-192.png',
      badge: '/m/badge.png',
      data: new URL(navigate).hash,
    });
  }
  for (const page of await openPages()) page.postMessage({ type: 'new' });
}

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const hash = event.notification.data ?? '';
  event.waitUntil(
    (async () => {
      const page = (await openPages()).find((client) => new URL(client.url).pathname === HOME);
      if (!page) return self.clients.openWindow(HOME + hash);
      page.postMessage({ type: 'open', hash });
      return page.focus();
    })(),
  );
});

// 브라우저가 받을 주소를 새로 바꿀 때 — 서버에도 새 주소를 알린다
self.addEventListener('pushsubscriptionchange', (event) => {
  event.waitUntil(
    (async () => {
      const options = event.oldSubscription?.options;
      const next = event.newSubscription ?? (options && (await self.registration.pushManager.subscribe(options)));
      if (!next) return;
      const { endpoint, keys } = next.toJSON();
      await fetch('/v1/m/push', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ endpoint, p256dh: keys.p256dh, auth: keys.auth }),
      });
    })(),
  );
});
