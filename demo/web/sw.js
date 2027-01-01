// Дорога между страницами программы и самой программой: вместо сервера отвечает вкладка с Python.
// Наружу уходят только файлы самого демо и общие стили с CDN, как у обычной программы.

const BASE = '{{base}}';
const CACHE = 'stayhub-demo-{{build}}';
const BUILD = /^\/demo-[0-9a-f]{10}\//;

self.addEventListener('install', () => self.skipWaiting());

self.addEventListener('activate', event => event.waitUntil((async () => {
    const old = (await caches.keys()).filter(name => name.startsWith('stayhub-demo-') && name !== CACHE);
    await Promise.all(old.map(name => caches.delete(name)));
    await self.clients.claim();
})()));

self.addEventListener('message', event => {
    if (event.data === 'claim') event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', event => {
    const { request } = event;
    const url = new URL(request.url);
    if (url.origin !== location.origin) return;
    // Скрипты программы просят адреса от корня сайта, ссылки уже с приставкой
    const path = url.pathname.startsWith(BASE) ? url.pathname.slice(BASE.length - 1) : url.pathname;
    if (path === '/sw.js') return;
    // Сразу после выкладки страница новая, а этот файл ещё прошлой сборки: её файлы берём из сети
    if (BUILD.test(path) && !path.startsWith('/demo-{{build}}/')) return;
    if (BUILD.test(path) || path.startsWith('/static/')) event.respondWith(file(BASE + path.slice(1) + url.search));
    else if (request.destination === 'document') event.respondWith(shell());
    else event.respondWith(program(request, path + url.search));
});

// Файлы сборки не меняются: один раз скачали и держим до следующей сборки
const file = async address => {
    const cache = await caches.open(CACHE);
    const kept = await cache.match(address);
    if (kept) return kept;
    const answer = await fetch(address);
    if (answer.ok) await cache.put(address, answer.clone()).catch(() => {});
    return answer;
};

const shell = async () => {
    const cache = await caches.open(CACHE);
    try {
        const answer = await fetch(BASE, { cache: 'no-cache' });
        if (answer.ok) await cache.put(BASE, answer.clone()).catch(() => {});
        return answer;
    } catch (error) {
        return await cache.match(BASE) ?? Promise.reject(error);
    }
};

const program = async (request, url) => {
    const headers = {};
    for (const name of ['accept', 'content-type']) {
        if (request.headers.has(name)) headers[name] = request.headers.get(name);
    }
    const body = ['GET', 'HEAD'].includes(request.method) ? undefined : await request.arrayBuffer();
    const answer = await ask({ type: 'request', key: crypto.randomUUID(), method: request.method, url, headers, body });
    if (answer.headers.location) return Response.redirect(new URL(answer.headers.location, location.origin), answer.status);
    return new Response([204, 304].includes(answer.status) ? null : answer.body, { status: answer.status, headers: answer.headers });
};

// Вкладок может быть несколько, отвечает та, что держит программу. Пока она запускается
// или передаёт программу другой, просьбу повторяем; ключ не даст выполнить её дважды
const ask = async message => {
    const until = Date.now() + 120000;
    let finish;
    const result = new Promise(resolve => { finish = resolve; });
    let heard = false;
    while (!heard && Date.now() < until) {
        for (const client of await self.clients.matchAll({ type: 'window', includeUncontrolled: true })) {
            if (client.frameType !== 'top-level') continue;
            const { port1, port2 } = new MessageChannel();
            port1.onmessage = ({ data }) => {
                if (data.heard) heard = true;
                else finish(data);
            };
            client.postMessage(message, [port2]);
        }
        await Promise.race([result, new Promise(resolve => setTimeout(resolve, 250))]);
    }
    const late = { status: 504, headers: { 'content-type': 'text/plain; charset=utf-8' }, body: 'StayHub demo: no answer, reload the page' };
    return heard ? Promise.race([result, new Promise(resolve => setTimeout(resolve, 120000, late))]) : late;
};
