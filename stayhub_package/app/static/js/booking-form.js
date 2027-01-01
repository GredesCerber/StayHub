// Форма брони: поиск гостя, цена за номер и пометка занятых номеров.
// Без этого файла форма работает как обычная: всё решает сервер.
(() => {
    const words = JSON.parse(document.getElementById('booking-form-data').textContent);
    const field = id => document.getElementById(id);
    const [checkIn, checkOut, rooms, guests] = ['check_in_date', 'check_out_date', 'room_id', 'guest_id'].map(field);

    // В списке остаются подходящие гости, единственный выбирается сам (поле есть только у новой брони)
    const search = field('guest_search');
    if (search) {
        const found = field('guest_found');
        const allGuests = [...guests.options];
        search.hidden = false;
        search.addEventListener('input', () => {
            const asked = search.value.toLowerCase().split(/\s+/).filter(Boolean);
            const fits = allGuests.filter(option => option.value
                && asked.every(word => option.dataset.find.toLowerCase().includes(word)));
            const chosen = guests.value;
            guests.replaceChildren(allGuests[0], ...fits);
            const only = fits.length === 1 && asked.length ? fits[0] : null;
            guests.value = only ? only.value : (fits.some(option => option.value === chosen) ? chosen : '');
            found.textContent = only ? only.textContent.trim() : (fits.length ? '' : words.nobody);
        });
        search.addEventListener('keydown', event => {
            if (event.key !== 'Enter') return;
            event.preventDefault();  // Enter в поиске не отправляет бронь
            guests.focus();
        });
    }

    const names = new Map([...rooms.options].map(option => [option, option.textContent.trim()]));
    const plural = new Intl.PluralRules(words.lang);
    const money = new Intl.NumberFormat(words.lang === 'ru' ? 'ru-RU' : 'en-US', { style: 'currency', currency: 'USD' });
    let lastAsk = 0;

    const refresh = async () => {
        const nights = Math.round((new Date(checkOut.value) - new Date(checkIn.value)) / 86400000);
        const price = Number(rooms.selectedOptions[0]?.dataset.price);
        field('estimate').textContent = nights > 0 && price
            ? words.estimate
                .replace('{nights}', words.nights[plural.select(nights)].replace('{count}', nights))
                .replace('{total}', () => money.format(nights * price))
            : '';
        if (!(nights > 0)) return;
        const ask = ++lastAsk;
        try {
            const query = new URLSearchParams({ check_in: checkIn.value, check_out: checkOut.value });
            const answer = await fetch('/bookings/api/available-rooms?' + query);
            if (!answer.ok || ask !== lastAsk) return;
            const free = new Set((await answer.json()).map(room => String(room.id)));
            names.forEach((name, option) => {
                const taken = option.value && !free.has(option.value) && Number(option.value) !== words.ownRoom;
                option.textContent = taken ? words.taken.replace('{room}', () => name) : name;
            });
        } catch { /* нет ответа - нет пометок, сохранение всё равно проверит сервер */ }
    };
    [checkIn, checkOut, rooms].forEach(input => input.addEventListener('change', refresh));
    refresh();
})();
