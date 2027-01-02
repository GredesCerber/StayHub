// Список без перезагрузки страницы: фильтры, заголовки столбцов, поиск и ссылки data-live-link меняют только части data-live.
// Сервер отдаёт ту же страницу, что и без скрипта: если запрос не удался, просто переходим по ссылке.
(() => {
    const parts = () => [...document.querySelectorAll('[data-live]')];
    if (!parts().length) return;
    const input = document.querySelector('[data-live-search] input[type="search"]');
    const calm = matchMedia('(prefers-reduced-motion: reduce)');
    let request = null;
    let wanted = location.href;  // что человек уже попросил, даже если ответ ещё в пути

    // Строку узнаём по ссылке на правку её записи
    const rows = () => new Map([...document.querySelectorAll('[data-live] tbody tr')]
        .map(row => [row.querySelector('a[href$="/edit"]')?.getAttribute('href'), row]).filter(([key]) => key));
    const tops = () => new Map([...rows()].map(([key, row]) => [key, row.getBoundingClientRect().top]));

    // Оставшиеся строки коротко доезжают на место (последние 24 пикселя), новые проявляются. Двигаем только то, что на экране
    const settle = before => {
        if (calm.matches) return;
        for (const [key, row] of rows()) {
            const { top, bottom } = row.getBoundingClientRect();
            if (bottom < 0 || top > innerHeight) continue;
            const shift = before.has(key) ? Math.max(-24, Math.min(24, before.get(key) - top)) : 0;
            if (before.has(key) && Math.abs(shift) < 1) continue;
            row.animate(
                [{ opacity: before.has(key) ? 1 : 0, transform: `translateY(${shift}px)` }, { opacity: 1, transform: 'none' }],
                { duration: 160, easing: 'ease-out' },
            );
        }
    };

    const strips = () => [...document.querySelectorAll('[data-live] .filters ul')];
    // Место ссылки: строка своего фильтра или столбец. По нему возвращаем фокус после замены
    const spot = link => {
        const box = link?.closest?.('[data-live] .filters ul, [data-live] thead tr');
        return box && [box.matches('ul') ? strips().indexOf(box) : -1, [...box.children].indexOf(link.closest('li, th'))];
    };
    const at = ([strip, index]) => (strip < 0 ? document.querySelector('[data-live] thead tr') : strips()[strip])?.children[index]?.querySelector('a');
    const plain = address => { const url = new URL(address, location.href); url.hash = ''; return url.href; };
    let shown = plain(location.href);

    const load = async (url, save) => {
        request?.abort();
        wanted = new URL(url, location.href).href;
        const mine = request = new AbortController();
        const slow = setTimeout(() => parts().forEach(part => part.setAttribute('aria-busy', 'true')), 200);
        try {
            const answer = await fetch(url, { signal: mine.signal, headers: { accept: 'text/html' } });
            const page = new DOMParser().parseFromString(await answer.text(), 'text/html');
            const fresh = [...page.querySelectorAll('[data-live]')];
            if (!answer.ok || fresh.length !== parts().length) throw new Error(`${answer.status}`);
            if (mine !== request) return;
            document.querySelectorAll('[data-once]').forEach(message => message.remove());  // сказанное о прошлом действии
            const before = tops();
            const scrolled = strips().map(strip => strip.scrollLeft);
            const inside = document.activeElement?.closest?.('[data-live]');
            const place = spot(document.activeElement);
            const named = document.activeElement?.dataset?.liveLink;
            window.softConfirm?.close?.();  // её кнопка сейчас исчезнет
            parts().forEach((part, index) => { part.innerHTML = fresh[index].innerHTML; });
            const language = document.getElementById('language-switcher');
            language.innerHTML = page.getElementById('language-switcher').innerHTML;  // её ссылки ведут на этот же список
            strips().forEach((strip, index) => {
                strip.scrollLeft = scrolled[index] ?? 0;
                // На телефоне выбранный фильтр виден целиком
                const chosen = strip.querySelector('[aria-current]');
                const edge = strip.getBoundingClientRect();
                const { left, right } = chosen?.getBoundingClientRect() ?? edge;
                if (right > edge.right - 40) strip.scrollLeft += right - edge.right + 40;
                else if (left < edge.left + 16) strip.scrollLeft += left - edge.left - 16;
            });
            if (inside) ((named && document.querySelector(`[data-live-link="${named}"]`)) || (place && at(place)) || input)?.focus({ preventScroll: true });
            if (save) history[save](null, '', url);
            if (save) searched = url === asked;
            shown = plain(url);
            settle(before);
        } catch (error) {
            if (error.name !== 'AbortError') location.href = url;
        } finally {
            clearTimeout(slow);
            if (mine === request) {
                request = null;
                parts().forEach(part => part.removeAttribute('aria-busy'));
            }
        }
    };

    document.addEventListener('click', event => {
        const link = event.target.closest?.('[data-live] .filters a, [data-live] .table-sort-link, [data-live] .list-reset, [data-live] [data-live-link]');
        if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        clearTimeout(typing);
        const url = new URL(link.href);
        if (input && link.matches('.list-reset:not([data-keep-search])')) input.value = '';
        else if (input?.value.trim()) url.searchParams.set('q', input.value.trim());  // набрано, но ещё не найдено
        load(url.href, 'pushState');
    });

    // Поиск по мере набора. В историю попадает одна запись на запрос, а не каждая буква:
    // searched - последняя запись истории сделана поиском, её и уточняем
    let typing = 0;
    let asked = null;
    let searched = false;
    const search = () => {
        clearTimeout(typing);
        const url = new URL(wanted);
        for (const name of ['saved', 'error', 'deleted']) url.searchParams.delete(name);
        url.hash = '';
        if (input.value.trim()) url.searchParams.set('q', input.value.trim());
        else url.searchParams.delete('q');
        if (url.href === wanted) return;
        asked = url.href;
        load(url.href, searched ? 'replaceState' : 'pushState');
    };
    input?.addEventListener('input', () => {
        clearTimeout(typing);
        typing = setTimeout(search, 180);
    });
    input?.addEventListener('blur', () => { searched = false; });
    input?.form.addEventListener('submit', event => {
        event.preventDefault();
        search();
    });

    addEventListener('popstate', () => {
        if (plain(location.href) === shown && !request) return;  // переход к строке на этой же странице
        clearTimeout(typing);
        searched = false;
        if (input) input.value = new URL(location.href).searchParams.get('q') ?? '';
        load(location.href);
    });
})();
