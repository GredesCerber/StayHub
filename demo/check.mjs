// Пройти собранное демо как посетитель, в настоящем Chromium: node demo/check.mjs [папка для снимков]
// Нужны собранная demo/dist и playwright.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const { chromium } = createRequire(import.meta.url)('playwright');
const shots = process.argv[2];
const server = spawn(process.platform === 'win32' ? 'python' : 'python3', [fileURLToPath(new URL('serve.py', import.meta.url)), '--port', '8231'], { stdio: 'ignore' });
const [, base] = readFileSync(new URL('dist/index.html', import.meta.url), 'utf8').match(/"base": "([^"]+)"/);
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
    context.on('weberror', ({ error }) => context.problems.push(`${error()}`));
    context.on('response', answer => {
        if (!answer.fromServiceWorker() && answer.url().startsWith('http://localhost:8231/') && !answer.url().startsWith(site)) context.problems.push(`мимо папки: ${answer.url()}`);
    });
    return context;
};
const open = async (context, path) => {
    const page = await context.newPage();
    await page.goto(site + path);
    return page;
};
const inside = page => page.frameLocator('#app');
const see = (page, text) => inside(page).getByText(text).first().waitFor();
const title = (page, text) => inside(page).getByRole('heading', { level: 1, name: text }).waitFor();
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
        await at(page, 'bookings/?saved=65');
        await see(page, /Бронь #65/);

        await book(page, 2, day(42), day(44));
        await inside(page).getByRole('alert').filter({ hasText: /\S/ }).first().waitFor();
        console.log(`  отказ: ${(await inside(page).getByRole('alert').first().innerText()).trim()}`);
        if (shots) await page.screenshot({ path: `${shots}/refused.png` });

        const again = Date.now();
        await page.goto(`${site}bookings/65/edit`);
        await see(page, '#65');
        console.log(`  обновление страницы: ${((Date.now() - again) / 1000).toFixed(1)} с`);
        await page.reload();
        await see(page, '#65');

        page.once('dialog', dialog => dialog.accept());
        await page.getByRole('button', { name: 'Начать заново' }).click();
        await page.waitForURL(site, { waitUntil: 'commit' });
        await see(page, 'Заезды');
        await page.goto(`${site}bookings/65/edit`);
        await see(page, 'StayHub');
        assert.equal(await inside(page).getByText('#65').count(), 0);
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
        await see(page, /Бронь #65/);
        await inside(page).getByRole('link', { name: 'EN', exact: true }).click();
        await title(page, 'Bookings');
        await see(page, '#65');
        return context;
    },
    async 'две вкладки работают с одними данными, вторая подхватывает программу'() {
        const context = await visitor();
        const first = await open(context, '');
        await see(first, 'Заезды');
        const second = await open(context, 'bookings');
        await title(second, 'Бронирования');
        await book(second, 2, day(40), day(43));
        await see(second, /Бронь #65/);
        await first.reload();
        await see(first, 'Заезды');
        await first.close();
        await second.reload();
        await see(second, '#65');
        return context;
    },
    async 'другой посетитель чужих правок не видит; телефон'() {
        const context = await visitor({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
        const page = await open(context, 'bookings');
        await title(page, 'Бронирования');
        assert.equal(await inside(page).getByText('#65').count(), 0);
        if (shots) await page.screenshot({ path: `${shots}/phone.png` });
        const wider = await page.evaluate(() => [document, document.getElementById('app').contentDocument].map(place => place.documentElement.scrollWidth - place.documentElement.clientWidth));
        assert.deepEqual(wider, [0, 0]);
        await page.goto(`${site}?view=floors`);
        await see(page, 'Свободен');
        await page.goBack();
        await title(page, 'Бронирования');
        return context;
    },
};

let failed = 0;
await new Promise(resolve => setTimeout(resolve, 700));
await Promise.all(Object.entries(checks).map(async ([name, check]) => {
    try {
        const context = await check();
        assert.deepEqual(context.problems, []);
        console.log(`да   ${name}`);
    } catch (error) {
        failed += 1;
        console.log(`НЕТ  ${name}\n${error.stack}`);
    }
}));
await browser.close();
server.kill();
process.exit(failed ? 1 : 0);
