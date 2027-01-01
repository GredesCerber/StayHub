// Настоящая программа StayHub: Python в браузере (Pyodide), её код и база в памяти вкладки.
// После каждого изменения база сохраняется в IndexedDB, поэтому обновление страницы ничего не теряет.
import { loadPyodide } from './pyodide/pyodide.mjs';

const here = new URL('.', import.meta.url).href;
let python;
let demo;
let build;

// Сохранение

const store = new Promise((resolve, reject) => {
    const request = indexedDB.open('stayhub-demo', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('state');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
});

const inStore = async (mode, work) => {
    const transaction = (await store).transaction('state', mode);
    const request = work(transaction.objectStore('state'));
    return new Promise((resolve, reject) => {
        transaction.oncomplete = () => resolve(request.result);
        transaction.onerror = transaction.onabort = () => reject(transaction.error);
    });
};

const toObject = value => {
    const plain = value.toJs({ dict_converter: Object.fromEntries });
    value.destroy();
    return plain;
};

const save = async () => {
    try {
        await inStore('readwrite', state => state.put({ ...toObject(demo.snapshot()), build }, 'demo'));
    } catch (error) {
        console.warn('StayHub demo: not saved', error);  // места нет или хранилище закрыто: работаем без него
    }
};

// Запуск

const download = async () => {
    const { files } = await (await fetch(`${here}files.json`)).json();
    const total = Object.values(files).reduce((sum, bytes) => sum + bytes, 0);
    let loaded = 0;
    const report = () => postMessage({ step: 'step_download', percent: Math.min(Math.floor(loaded / total * 100), 100) });
    report();
    const entries = await Promise.all(Object.keys(files).map(async name => {
        const answer = await fetch(here + name);
        if (!answer.ok) throw new Error(`${name}: ${answer.status}`);
        const counted = answer.body.pipeThrough(new TransformStream({
            transform(chunk, control) {
                loaded += chunk.length;
                report();
                control.enqueue(chunk);
            },
        }));
        const body = name.endsWith('.gz') ? counted.pipeThrough(new DecompressionStream('gzip')) : counted;
        return [here + name.replace(/\.gz$/, ''), await new Response(body).arrayBuffer()];
    }));
    return new Map(entries);
};

const start = async options => {
    build = options.build;
    const ready = await download();
    postMessage({ step: 'step_start' });
    // Pyodide сам скачивает свои файлы: отдаём ему уже скачанное
    const network = self.fetch;
    self.fetch = (address, init) => {
        const body = ready.get(String(address.url ?? address));
        const type = String(address).endsWith('.wasm') ? 'application/wasm' : 'application/octet-stream';
        return body ? Promise.resolve(new Response(body, { headers: { 'Content-Type': type } })) : network(address, init);
    };
    python = await loadPyodide({ indexURL: `${here}pyodide/`, env: { HOME: '/home', STAYHUB_DB_URL: 'sqlite:////home/stayhub.db' } });
    self.fetch = network;
    python.FS.mkdirTree('/home');
    python.unpackArchive(ready.get(`${here}site.zip`), 'zip', { extractDir: '/site' });
    python.runPython("import sys; sys.path.insert(0, '/site'); sys.dont_write_bytecode = True");
    // Версию стилей программа берёт из времени файлов, а распаковка ставит им «сейчас»: пусть зависит от сборки
    const time = parseInt(build.slice(0, 7), 16);
    python.runPython(`import os, pathlib\nfor file in pathlib.Path('/site/app/static').rglob('*'): os.utime(file, (${time}, ${time}))`);
    demo = python.pyimport('bridge').Demo(options.base, options.languages);

    postMessage({ step: 'step_data' });
    const saved = await inStore('readonly', state => state.get('demo')).catch(() => null);
    const kept = saved && saved.build !== build ? { cookies: saved.cookies } : saved;
    demo.open(python.toPy(kept ?? null));
    await save();
};

// Запросы по одному, как их выполнил бы сервер с одним работником

const work = async ({ method, url, headers, body }) => {
    if (method === 'POST' && url === '/demo-reset') {  // кнопка «Начать заново» в рамке
        demo.reset();
        await save();
        return { status: 204, headers: {}, body: null };
    }
    const { save: changed, ...answer } = toObject(await demo.handle(method, url, python.toPy(headers), python.toPy(new Uint8Array(body ?? 0))));
    if (changed) await save();
    return answer;
};

let turn = Promise.resolve();
self.onmessage = ({ data }) => {
    if (data.type === 'start') {
        start(data).then(() => postMessage({ ready: true }), error => postMessage({ failed: String(error) }));
        return;
    }
    turn = turn.then(() => work(data)).catch(error => {
        console.error(error);
        return { status: 500, headers: { 'content-type': 'text/plain; charset=utf-8' }, body: 'StayHub demo: internal error' };
    }).then(answer => postMessage({ id: data.id, ...answer }));
};
