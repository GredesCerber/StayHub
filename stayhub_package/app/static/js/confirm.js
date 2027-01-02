// Подтверждение рядом с кнопкой вместо окна браузера.
// Форма вызывает softConfirm(event, текст) из onsubmit; без этого скрипта там же срабатывает обычный confirm().
(() => {
    let open = null;

    const close = (restoreFocus = true) => {
        if (!open) return;
        const { box, button, onKey, onPointer, onMove } = open;
        open = null;
        box.remove();
        document.removeEventListener('keydown', onKey, true);
        document.removeEventListener('pointerdown', onPointer, true);
        window.removeEventListener('scroll', onMove, true);
        window.removeEventListener('resize', onMove);
        if (restoreFocus && button && document.contains(button)) button.focus();
    };

    // Рядом с кнопкой: под ней, выровнять по правому краю; если места нет - над ней и в пределах окна
    const place = (box, button) => {
        const gap = 6;
        const rect = button.getBoundingClientRect();
        const width = box.offsetWidth;
        const height = box.offsetHeight;
        let left = Math.min(Math.max(8, rect.right - width), window.innerWidth - width - 8);
        let top = rect.bottom + gap;
        let below = true;
        if (top + height > window.innerHeight - 8 && rect.top - gap - height >= 8) {
            top = rect.top - gap - height;
            below = false;
        }
        box.style.left = `${Math.round(left)}px`;
        box.style.top = `${Math.round(top)}px`;
        // Панель вырастает из кнопки
        const originX = Math.min(Math.max(rect.left + rect.width / 2 - left, 0), width);
        box.style.transformOrigin = `${Math.round(originX)}px ${below ? 0 : height}px`;
    };

    window.softConfirm = (event, message) => {
        const form = event.target;
        if (form.dataset.confirmed === '1') {
            delete form.dataset.confirmed;
            return true;
        }
        event.preventDefault();
        close(false);
        const button = event.submitter || form.querySelector('[type="submit"]');
        const labels = document.body.dataset;

        const box = document.createElement('div');
        box.className = 'soft-confirm';
        box.setAttribute('role', 'alertdialog');
        box.setAttribute('aria-modal', 'false');
        const text = document.createElement('p');
        text.id = `soft-confirm-${Date.now()}`;
        text.textContent = message;
        box.setAttribute('aria-labelledby', text.id);
        const actions = document.createElement('div');
        actions.className = 'soft-confirm-actions';
        const yes = document.createElement('button');
        yes.type = 'button';
        yes.className = button && button.className.includes('danger') ? 'btn btn-sm btn-danger' : 'btn btn-sm btn-primary';
        // На кнопке - само действие («Удалить», «Выселить»), как на той, что нажали
        yes.textContent = button?.textContent.trim() || button?.getAttribute('aria-label') || 'OK';
        const no = document.createElement('button');
        no.type = 'button';
        no.className = 'btn btn-sm btn-outline-secondary';
        no.textContent = labels.confirmNo || 'Cancel';
        actions.append(yes, no);
        box.append(text, actions);
        document.body.append(box);
        place(box, button || form);

        yes.addEventListener('click', () => {
            close(false);
            form.dataset.confirmed = '1';
            if (form.requestSubmit) form.requestSubmit(button || undefined);
            else form.submit();
        });
        no.addEventListener('click', () => close());
        const onKey = key => {
            if (key.key === 'Escape') {
                key.preventDefault();
                close();
            } else if (key.key === 'Tab') {
                // Фокус остаётся на двух кнопках, пока человек не ответил
                const targets = [yes, no];
                const index = targets.indexOf(document.activeElement);
                key.preventDefault();
                targets[(index + (key.shiftKey ? targets.length - 1 : 1)) % targets.length].focus();
            }
        };
        const onPointer = pointer => {
            if (!box.contains(pointer.target)) close(false);
        };
        document.addEventListener('keydown', onKey, true);
        document.addEventListener('pointerdown', onPointer, true);
        // При прокрутке панель едет за кнопкой, а когда кнопка ушла с экрана - закрывается
        const onMove = () => {
            const rect = (button || form).getBoundingClientRect();
            if (!rect.width || rect.bottom < 0 || rect.top > window.innerHeight) close(false);
            else place(box, button || form);
        };
        window.addEventListener('scroll', onMove, true);
        window.addEventListener('resize', onMove);
        open = { box, button, onKey, onPointer, onMove };
        // Удаление нельзя отменить: фокус на «Отмене», Enter случайно ничего не удалит
        no.focus({ preventScroll: true });
        return false;
    };
    window.softConfirm.close = () => close(false);
})();
