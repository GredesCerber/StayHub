// Подсказка к линии: ближайший день под указателем; с клавиатуры дни листают стрелки.
(() => {
    document.querySelectorAll('.line-chart').forEach(chart => {
        const points = JSON.parse(chart.dataset.points);
        const tip = chart.querySelector('.chart-tip');
        const mark = chart.querySelector('.chart-mark');
        let index = Math.max(points.findIndex(point => point.today), 0);

        const show = next => {
            index = Math.min(Math.max(next, 0), points.length - 1);
            const point = points[index];
            tip.textContent = point.text;
            tip.hidden = mark.hidden = false;
            mark.style.left = point.x + '%';
            mark.style.setProperty('--y', point.y + '%');
            const room = chart.clientWidth - tip.offsetWidth;
            tip.style.left = Math.min(Math.max(point.x / 100 * chart.clientWidth - tip.offsetWidth / 2, 0), room) + 'px';
        };
        const hide = () => { tip.hidden = mark.hidden = true; };

        chart.addEventListener('pointermove', event => {
            const box = chart.getBoundingClientRect();
            show(Math.round((event.clientX - box.left) / box.width * (points.length - 1)));
        });
        chart.addEventListener('pointerleave', hide);
        chart.addEventListener('focus', () => show(index));
        chart.addEventListener('blur', hide);
        chart.addEventListener('keydown', event => {
            const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
            if (!step) return;
            event.preventDefault();
            show(index + step);
        });
    });
})();
