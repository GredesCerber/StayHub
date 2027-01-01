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

    const rows = [...board.querySelectorAll('tbody tr')].map(row => [...row.querySelectorAll('td')]);
    // В клетке фокус получает ссылка: своя или полоса брони, которая через неё проходит
    const target = cell => cell.querySelector('.bar, a')
        || (cell.dataset.booking && document.getElementById('bar-' + cell.dataset.booking)) || cell;

    let row = 0;
    let column = today ? [...today.parentElement.querySelectorAll('.day')].indexOf(today) : 0;
    board.querySelectorAll('tbody a').forEach(link => { link.tabIndex = -1; });
    const current = () => target(rows[row][column]);
    current().tabIndex = 0;

    const moveTo = (nextRow, nextColumn) => {
        current().tabIndex = -1;
        [row, column] = [nextRow, nextColumn];
        current().tabIndex = 0;
        current().focus();
    };

    board.addEventListener('focusin', event => {
        const cell = event.target.closest('td');
        if (!cell || event.target === current()) return;
        current().tabIndex = -1;
        row = rows.findIndex(cells => cells.includes(cell));
        column = rows[row].indexOf(cell);
        event.target.tabIndex = 0;
    });

    board.addEventListener('keydown', event => {
        if (event.altKey || event.ctrlKey || event.metaKey || !event.target.closest('td')) return;
        const last = rows[row].length - 1;
        const side = step => {  // длинная бронь - один шаг, а не по шагу на день
            let next = column + step;
            while (next >= 0 && next <= last && target(rows[row][next]) === current()) next += step;
            return next < 0 || next > last ? column : next;
        };
        const moves = {
            ArrowLeft: () => [row, side(-1)],
            ArrowRight: () => [row, side(1)],
            ArrowUp: () => [Math.max(row - 1, 0), column],
            ArrowDown: () => [Math.min(row + 1, rows.length - 1), column],
            Home: () => [row, 0],
            End: () => [row, last],
        };
        if (!moves[event.key]) return;
        event.preventDefault();
        moveTo(...moves[event.key]());
    });
})();
