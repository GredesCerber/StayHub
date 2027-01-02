// Рамка демо: держит программу (worker) и окно, в котором она показана.
// Программа одна на все вкладки: её держит вкладка, у которой замок, остальные просят ответы у неё.

const { base, assets, texts, size, build } = JSON.parse(document.getElementById('config').textContent);
const LOCK = 'stayhub-demo';
const frame = find('app');
const bar = document.querySelector('.bar');

// Тексты

let lang = navigator.languages.map(tag => tag.slice(0, 2).toLowerCase()).find(tag => tag in texts) ?? 'en';
const t = (key, values = {}) => texts[lang][key].replace(/\{(\w+)\}/g, (_, name) => values[name]);

const say = () => {
    document.documentElement.lang = lang;
    document.title = t('title');
    document.querySelectorAll('[data-text]').forEach(place => {
        place.textContent = t(place.dataset.text, { size });
    });
    frame.title = t('frame');
};
say();

const step = (key, percent) => {
    if (find('step').textContent !== t(key)) find('step').textContent = t(key);
    find('percent').textContent = percent === undefined ? '' : `${percent}%`;
};

window.started = true;  // дальше об ошибках говорит этот файл, а не запасной скрипт в index.html
let failed = false;

const fail = (reason, error) => {
    if (error) console.error(error);
    failed = true;
    frame.hidden = bar.hidden = true;
    find('start').hidden = false;
    explain(t('failed'), t(reason));
};

// Окно программы: адрес наверху тот же, что внутри, поэтому страницу можно обновить и переслать

const show = address => {
    frame.hidden = false;
    frame.contentWindow.location.replace(address);
};

const follow = () => {
    const inside = frame.contentWindow.location;
    if (inside.origin !== location.origin || !inside.pathname.startsWith(base)) return;
    history.replaceState(history.state, '', inside.pathname + inside.search + inside.hash);
};

frame.addEventListener('load', () => {
    if (failed || frame.contentWindow.location.href === 'about:blank') return;  // ответ мог прийти от другой вкладки уже после сбоя
    follow();
    frame.contentWindow.addEventListener('hashchange', follow);
    // Списки меняют адрес без загрузки страницы
    frame.contentWindow.addEventListener('popstate', follow);
    const inner = frame.contentWindow.history;
    for (const name of ['pushState', 'replaceState']) {
        const original = inner[name].bind(inner);
        inner[name] = (...change) => { original(...change); follow(); };
    }
    lang = frame.contentDocument.documentElement.lang in texts ? frame.contentDocument.documentElement.lang : lang;
    say();
    document.title = `${frame.contentDocument.title} (${t('name')})`;
    if (!find('start').hidden) {
        find('start').hidden = true;
        bar.hidden = false;
        frame.focus();
    }
});

// Программа

let program = null;  // { worker, ready, asked } у вкладки с замком

const startProgram = () => {
    const worker = new Worker(`${assets}worker.js`, { type: 'module' });
    const asked = new Map();
    let last = 0;
    const ready = new Promise((resolve, reject) => {
        worker.onerror = event => reject(event.error ?? new Error(event.message || 'worker'));
        worker.onmessage = ({ data }) => {
            if (data.step) {
                find('progress').value = data.percent ?? 100;
                step(data.step, data.percent);
            } else if (data.ready) resolve();
            else if (data.failed) reject(new Error(data.failed));
            else {
                asked.get(data.id)(data);
                asked.delete(data.id);
            }
        };
    });
    worker.postMessage({ type: 'start', base, build, languages: navigator.languages.join(',') });
    const ask = message => new Promise(resolve => {
        asked.set(++last, resolve);
        worker.postMessage({ ...message, id: last });
    });
    return { worker, ready, ask };
};

const talk = new BroadcastChannel(LOCK);
talk.onmessage = ({ data }) => {
    if (data === 'who' && program) talk.postMessage('me');
    if (data === 'reset' && !frame.hidden) show(base);  // открытая форма могла остаться от прежних данных
};

const lead = async () => {
    let mine;
    try {
        mine = program = startProgram();
        await mine.ready;
    } catch (error) {
        mine?.worker.terminate();
        program = null;
        fail('failed_load', error);
        return false;
    }
    mine.open = true;
    if (frame.hidden) show(location.href);
    return true;
};

// Замок держим, пока вкладка жива, а если программа не запустилась, отдаём: получится у другой.
// Если его забрали, программа уже запускается в другой вкладке
const queue = steal => navigator.locks.request(LOCK, steal ? { steal: true } : {}, async () => {
    if (await lead()) await new Promise(() => {});
}).catch(() => {
    program?.worker.terminate();
    program = null;
    queue(false);
});

// Телефон усыпляет вкладки в фоне: если та, что держит программу, молчит, забираем её себе
const wake = () => {
    if (program || failed || document.hidden) return;
    const answer = setTimeout(() => {
        talk.removeEventListener('message', heard);
        if (!program) queue(true);
    }, 4000);
    const heard = ({ data }) => {
        if (data !== 'me') return;
        clearTimeout(answer);
        talk.removeEventListener('message', heard);
        if (frame.hidden) {
            step('step_wait');
            show(location.href);
        }
    };
    talk.addEventListener('message', heard);
    talk.postMessage('who');
};

// Запросы страниц программы приходят от service worker. Он повторяет просьбу, пока не услышит
// ответ, поэтому один и тот же запрос выполняем один раз
const done = new Map();
const answer = ({ data, ports: [port] }) => {
    if (data?.type !== 'request' || !program?.open) return;
    port.postMessage({ heard: true });
    if (!done.has(data.key)) {
        done.set(data.key, program.ask(data));
        if (done.size > 100) done.delete(done.keys().next().value);
    }
    done.get(data.key).then(result => port.postMessage(result));
};

find('reset').addEventListener('click', async () => {
    if (!confirm(t('reset_ask'))) return;
    const button = find('reset');
    button.disabled = true;
    await fetch(`${base}demo-reset`, { method: 'POST' });
    button.disabled = false;
    talk.postMessage('reset');
    show(base);
    frame.focus();
});

const canRun = 'serviceWorker' in navigator && 'locks' in navigator && 'DecompressionStream' in window
    && 'indexedDB' in window && 'WebAssembly' in window && window.isSecureContext;

const open = async () => {
    if (!canRun) return fail('failed_old');
    try {
        navigator.serviceWorker.addEventListener('message', answer);
        navigator.serviceWorker.startMessages();
        try {
            await navigator.serviceWorker.register(`${base}sw.js`, { scope: base, updateViaCache: 'none' });
        } catch (error) {
            // Все возможности на месте, но браузер не пускает service worker: так делают встроенные браузеры
            // других программ и строгие настройки приватности. Старым браузер тут не назовёшь.
            return fail('failed_blocked', error);
        }
        const { active } = await navigator.serviceWorker.ready;
        if (!navigator.serviceWorker.controller) {
            // Первый заход или обновление с Shift: просим взять страницу под управление
            await new Promise(resolve => {
                navigator.serviceWorker.addEventListener('controllerchange', resolve, { once: true });
                active.postMessage('claim');
            });
        }
    } catch (error) {
        return fail('failed_old', error);
    }
    queue(false);
    setTimeout(wake, 100);
    document.addEventListener('visibilitychange', wake);
};
open();
