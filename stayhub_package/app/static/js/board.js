// Шахматка: на телефоне прокрутка к сегодняшнему дню, с клавиатуры - ходьба стрелками.
// Без этого файла всё работает ссылками, только Tab проходит каждую клетку.
(() => {
    const board = document.querySelector('.board');
    if (!board) return;

    const today = board.querySelector('th.today');
    const box = board.parentElement;
    if (today && box.scrollWidth > box.clientWidth) {
        const pinned = board.querySelector('.head-room').getBoundingClientRect().right - box.getBoundingClientRect().left;
        box.scrollLeft = today.offsetLeft - pinned;
    }

    // Остановки в строке: номер, затем дни. В клетке - её ссылки; если через неё проходит
    // бронь или снятие с продажи, то их полоса; иначе сама клетка
    const stops = [...board.querySelectorAll('tbody tr:not(.type-row)')].map(row =>
        [...row.querySelectorAll('.room, td')].map(cell => {
            const own = [...cell.querySelectorAll('a')];
            const through = cell.dataset.for && document.getElementById(cell.dataset.for);
            return own.length ? own : [through || cell];
        }));

    let row = 0;
    let column = 1 + (today ? [...today.parentElement.querySelectorAll('.day')].indexOf(today) : 0);
    let current = stops[row][column][0];
    board.querySelectorAll('tbody a').forEach(link => { link.tabIndex = -1; });
    current.tabIndex = 0;

    const stand = stop => {
        current.tabIndex = -1;
        current = stop;
        current.tabIndex = 0;
    };

    board.addEventListener('focusin', event => {
        if (event.target === current) return;
        const found = stops.findIndex(cells => cells.some(cell => cell.includes(event.target)));
        if (found < 0) return;
        row = found;
        column = stops[row].findIndex(cell => cell.includes(event.target));
        stand(event.target);
    });

    // Длинная бронь - одна остановка, а не по остановке на день
    const side = step => {
        const line = stops[row].flatMap((cell, index) => cell.map(stop => ({ stop, index })));
        let at = line.findIndex(({ stop, index }) => stop === current && index === column);
        do { at += step; } while (line[at] && line[at].stop === current);
        return line[at];
    };
    const moves = {
        ArrowLeft: () => side(-1),
        ArrowRight: () => side(1),
        ArrowUp: () => row > 0 && { stop: stops[row - 1][column][0], row: row - 1 },
        ArrowDown: () => row < stops.length - 1 && { stop: stops[row + 1][column][0], row: row + 1 },
        Home: () => ({ stop: stops[row][0][0], index: 0 }),
        End: () => ({ stop: stops[row].at(-1)[0], index: stops[row].length - 1 }),
    };

    board.addEventListener('keydown', event => {
        if (event.altKey || event.ctrlKey || event.metaKey || !moves[event.key] || event.target !== current) return;
        event.preventDefault();
        const next = moves[event.key]();
        if (!next) return;
        row = next.row ?? row;
        column = next.index ?? column;
        stand(next.stop);
        current.focus();
    });
})();
