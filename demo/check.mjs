// Пройти собранное демо как посетитель, в настоящем Chromium: node demo/check.mjs [папка для снимков]
// Нужны собранная demo/dist и playwright.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { cpSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const { chromium } = createRequire(import.meta.url)('playwright');
const shots = process.argv[2];
const dist = fileURLToPath(new URL('dist', import.meta.url));
// Копия сайта, на которую «выложат» новую сборку
const copy = mkdtempSync(join(tmpdir(), 'stayhub-demo-'));
cpSync(dist, copy, { recursive: true });
const serve = (port, folder) => spawn(process.platform === 'win32' ? 'python' : 'python3',
    [fileURLToPath(new URL('serve.py', import.meta.url)), '--port', port, '--dist', folder], { stdio: 'ignore' });
const servers = [serve('8231', dist), serve('8232', copy)];
process.on('exit', () => {
    servers.forEach(server => server.kill());
    rmSync(copy, { recursive: true, force: true });
});
const [, base, build] = readFileSync(join(dist, 'index.html'), 'utf8').match(/"base": "([^"]+)".*?"build": "([^"]+)"/);
const site = `http://localhost:8231${base}`;
const browser = await chromium.launch();

const day = shift => {
    const date = new Date();
    date.setDate(date.getDate() + shift);
    return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map(part => String(part).padStart(2, '0')).join('-');
};

// Посетитель: свой профиль браузера, как у другого человека
const visitor = async options => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: 'ru-RU', ...options });
    context.setDefaultTimeout(20000);
    context.problems = [];
    context.on('weberror', problem => context.problems.push(`${problem.error()}`));
    context.on('response', answer => {
        const { hostname, pathname } = new URL(answer.url());
        if (!answer.fromServiceWorker() && hostname === 'localhost' && !pathname.startsWith(base)) context.problems.push(`мимо папки: ${answer.url()}`);
    });
    return context;
};
const open = async (context, path, where = site) => {
    const page = await context.newPage();
    await page.goto(where + path);
    return page;
};
const inside = page => page.frameLocator('#app');
const see = (page, text) => inside(page).getByText(text).first().waitFor();
const title = (page, text) => inside(page).getByRole('heading', { level: 1, name: text }).waitFor();
// Общие стили приходят с CDN: без них страница выглядит иначе, и мерить её нельзя
const styled = page => inside(page).locator('body').evaluate(async () => {
    const until = Date.now() + 15000;
    const missing = () => [...document.querySelectorAll('link[rel=stylesheet]')].filter(link => !link.sheet).map(link => link.href);
    while (missing().length) {
        if (Date.now() > until) throw new Error(`не загрузились стили: ${missing()}`);
        await new Promise(resolve => setTimeout(resolve, 100));
    }
});
const at = (page, path) => page.waitForURL(url => url.href.startsWith(site + path), { waitUntil: 'commit' });

const book = async (page, room, from, to) => {
    await page.evaluate(address => { document.getElementById('app').contentWindow.location.href = address; }, `${site}bookings/new?room_id=${room}&guest_id=3&check_in=${from}&check_out=${to}`);
    await inside(page).locator('#check_out_date').waitFor();
    await inside(page).locator('main form button[type=submit]').last().click();
};

const checks = {
    async 'вход с внутренней страницы, бронь, отказ, обновление, сброс'() {
        const context = await visitor();
        const started = Date.now();
        const page = await open(context, 'bookings?status=pending');
        if (shots) await page.screenshot({ path: `${shots}/start.png` });
        await title(page, 'Бронирования');
        console.log(`  первый запуск: ${((Date.now() - started) / 1000).toFixed(1)} с`);
        await at(page, 'bookings/?status=pending');
        assert.match(await page.locator('.bar').innerText(), /Гости и деньги выдуманы/);

        await inside(page).getByRole('link', { name: 'Номера', exact: true }).click();
        await at(page, 'rooms');
        await book(page, 2, day(40), day(43));
        await at(page, 'bookings/?saved=113');
        await see(page, /Бронь #113/);

        await book(page, 2, day(42), day(44));
        await inside(page).getByRole('alert').filter({ hasText: /\S/ }).first().waitFor();
        console.log(`  отказ: ${(await inside(page).getByRole('alert').first().innerText()).trim()}`);
        if (shots) await page.screenshot({ path: `${shots}/refused.png` });

        const again = Date.now();
        await page.goto(`${site}bookings/113/edit`);
        await see(page, '#113');
        console.log(`  обновление страницы: ${((Date.now() - again) / 1000).toFixed(1)} с`);
        await page.reload();
        await see(page, '#113');

        page.once('dialog', dialog => dialog.accept());
        await page.getByRole('button', { name: 'Начать заново' }).click();
        await page.waitForURL(site, { waitUntil: 'commit' });
        await see(page, 'Заезды');
        await page.goto(`${site}bookings/113/edit`);
        await see(page, 'StayHub');
        assert.equal(await inside(page).getByText('#113').count(), 0);
        return context;
    },
    async 'язык: рамка, программа и имена; правка не теряется при смене'() {
        const context = await visitor({ locale: 'en-US' });
        const page = await open(context, 'guests');
        await see(page, 'Ivan');
        assert.match(await page.locator('.bar').innerText(), /made up/);
        await inside(page).getByRole('link', { name: 'RU', exact: true }).click();
        await see(page, 'Иван');
        await at(page, 'guests/');
        assert.match(await page.locator('.bar').innerText(), /выдуманы/);
        await book(page, 2, day(40), day(43));
        await see(page, /Бронь #113/);
        await inside(page).getByRole('link', { name: 'EN', exact: true }).click();
        await title(page, 'Bookings');
        await see(page, '#113');
        return context;
    },
    async 'номера: фильтр, сортировка и поиск без перезагрузки, адрес и «назад», подтверждение у кнопки'() {
        const context = await visitor();
        const page = await open(context, 'rooms');
        await title(page, 'Номера');
        const app = inside(page);
        const rows = app.locator('tbody tr:not(.row-empty)');
        const count = async number => {
            const until = Date.now() + 15000;
            while (await rows.count() !== number) {
                if (Date.now() > until) assert.equal(await rows.count(), number);
                await page.waitForTimeout(50);
            }
        };
        await app.locator('body').evaluate(() => { window.samePage = true; });
        await app.getByRole('link', { name: 'Выезд сегодня' }).click();
        await count(2);
        await page.waitForURL(url => url.search.includes('status=departure'));
        await app.getByRole('link', { name: 'Цена/ночь' }).click();
        await app.locator('th[aria-sort]', { hasText: 'Цена' }).waitFor();
        await app.getByRole('searchbox', { name: 'Номер комнаты' }).pressSequentially('орлов павел', { delay: 30 });
        await count(1);
        await app.locator('body').evaluate(() => history.back());
        await count(2);
        await app.getByRole('link', { name: 'Показать все' }).click();
        await count(20);
        assert.equal(await app.locator('body').evaluate(() => window.samePage), true);
        await rows.first().getByRole('button', { name: 'Удалить' }).click();
        const ask = app.getByRole('alertdialog');
        await ask.getByRole('button', { name: 'Удалить' }).waitFor();
        await page.keyboard.press('Escape');
        await ask.waitFor({ state: 'detached' });
        // Номер открывается своей шахматкой; свободный день ведёт к брони этого номера
        await app.getByRole('link', { name: '102', exact: true }).click();
        await title(page, 'Номер 102');
        await app.getByText('Можно заселить сегодня').waitFor();
        await app.getByRole('link', { name: 'Позже' }).click();
        await page.waitForURL(url => url.search.includes('start='));
        await app.locator('.plan .book').first().click();
        await at(page, 'bookings/new');
        return context;
    },
    async 'две вкладки работают с одними данными, вторая подхватывает программу'() {
        const context = await visitor();
        const first = await open(context, '');
        await see(first, 'Заезды');
        const second = await open(context, 'bookings');
        await title(second, 'Бронирования');
        await book(second, 2, day(40), day(43));
        await see(second, /Бронь #113/);
        await first.reload();
        await see(first, 'Заезды');
        await first.close();
        await second.reload();
        await see(second, '#113');
        return context;
    },
    async 'другой посетитель чужих правок не видит; телефон'() {
        const context = await visitor({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
        const page = await open(context, 'bookings');
        await title(page, 'Бронирования');
        assert.equal(await inside(page).getByText('#113').count(), 0);
        if (shots) await page.screenshot({ path: `${shots}/phone.png` });
        await styled(page);
        const wider = await page.evaluate(() => [document, document.getElementById('app').contentDocument].map(place => place.documentElement.scrollWidth - place.documentElement.clientWidth));
        assert.deepEqual(wider, [0, 0]);
        await page.goto(`${site}?view=floors`);
        await see(page, 'Свободен');
        await page.goBack();
        await title(page, 'Бронирования');
        return context;
    },
    async 'после выкладки новой сборки демо открывается у того, кто уже был'() {
        const context = await visitor();
        const where = `http://localhost:8232${base}`;
        const page = await open(context, '', where);
        await see(page, 'Заезды');
        await page.close();
        const next = '0123456789';
        renameSync(join(copy, `demo-${build}`), join(copy, `demo-${next}`));
        const renew = name => writeFileSync(join(copy, name), readFileSync(join(copy, name), 'utf8').replaceAll(build, next));
        // Страница уже новая, а service worker у посетителя ещё от прошлой сборки
        renew('index.html');
        renew('404.html');
        const again = await open(context, 'rooms', where);
        await title(again, 'Номера');
        assert.equal(await again.evaluate(() => JSON.parse(document.getElementById('config').textContent).build), next);
        renew('sw.js');
        await again.reload();
        await title(again, 'Номера');
        return context;
    },
    async 'сброс в одной вкладке обновляет и ту, что держит программу'() {
        const context = await visitor();
        const first = await open(context, 'bookings/1/edit');
        await see(first, '#1');
        const second = await open(context, 'rooms');
        await title(second, 'Номера');
        second.once('dialog', dialog => dialog.accept());
        await second.getByRole('button', { name: 'Начать заново' }).click();
        await see(second, 'Заезды');
        await see(first, 'Заезды');
        await second.waitForFunction(() => document.activeElement?.id === 'app');
        return context;
    },
    async 'сбой загрузки в одной вкладке не мешает другой'() {
        const context = await visitor();
        await context.route('**/site.zip', route => route.abort());
        const first = await open(context, '');
        await first.getByRole('button', { name: 'Попробовать ещё раз' }).waitFor();
        await context.unroute('**/site.zip');
        const second = await open(context, 'rooms');
        await title(second, 'Номера');
        await first.getByRole('button', { name: 'Попробовать ещё раз' }).click();
        await see(first, 'Заезды');
        return context;
    },
    async 'сбой в обеих вкладках: после успеха в одной вторая не остаётся пустой'() {
        const context = await visitor();
        await context.route('**/site.zip', async route => {
            await new Promise(resolve => setTimeout(resolve, 3000));
            await route.abort();
        });
        const first = await open(context, '');
        const second = await open(context, 'rooms');
        const retry = page => page.getByRole('button', { name: 'Попробовать ещё раз' });
        await retry(first).waitFor();
        await retry(second).waitFor();
        await context.unroute('**/site.zip');
        await retry(first).click();
        await see(first, 'Заезды');
        await new Promise(resolve => setTimeout(resolve, 1500));
        assert.equal(await retry(second).isVisible(), true);
        await retry(second).click();
        await title(second, 'Номера');
        return context;
    },
    async 'без сети после второго захода: стили на месте; ссылка на описание API'() {
        const context = await visitor();
        const page = await open(context, 'docs');
        const link = inside(page).getByRole('link', { name: 'openapi.json' });
        await link.waitFor();
        assert.equal(await link.evaluate(element => new URL(element.href).pathname), `${base}openapi.json`);
        await page.goto(site);
        await see(page, 'Заезды');
        const style = () => inside(page).locator('link[href*="style.css"]').getAttribute('href');
        const before = await style();
        await page.reload();
        await see(page, 'Заезды');
        assert.equal(await style(), before);
        await context.setOffline(true);
        await page.reload();
        await see(page, 'Заезды');
        assert.equal(await inside(page).locator('body').evaluate(() => [...document.styleSheets].some(sheet => sheet.href?.includes('style.css'))), true);
        return context;
    },
    async 'старый браузер и пропавший файл: вместо вечной полосы объяснение'() {
        const context = await visitor();
        const page = await context.newPage();
        const shown = async text => {
            await page.goto(site);
            await page.getByText(text).waitFor();
            assert.equal(await page.locator('#progress').isVisible(), false);
        };
        await page.route('**/shell.js', route => route.fulfill({ contentType: 'text/javascript', body: 'let old = 1 ?! 2;' }));
        await shown('Этому браузеру не хватает');
        await page.unroute('**/shell.js');
        await page.route('**/shell.js', route => route.abort());
        await shown('Не получилось скачать');
        context.problems.length = 0;
        return context;
    },
};

let failed = 0;
await new Promise(resolve => setTimeout(resolve, 1000));
assert.ok(servers.every(server => server.exitCode === null), 'порты 8231 и 8232 заняты другой программой');
const only = process.env.ONLY;  // часть названия, чтобы пройти одну проверку
const line = Object.entries(checks).filter(([name]) => !only || name.includes(only));
const walk = async () => {
    while (line.length) {
        const [name, check] = line.shift();
        try {
            const context = await check();
            assert.deepEqual(context.problems, []);
            await context.close();
            console.log(`да   ${name}`);
        } catch (error) {
            failed += 1;
            console.log(`НЕТ  ${name}\n${error.stack}`);
        }
    }
};
await Promise.all([walk(), walk(), walk(), walk()]);  // каждое демо запускает свой Python, все сразу медленно
await browser.close();
process.exit(failed ? 1 : 0);
