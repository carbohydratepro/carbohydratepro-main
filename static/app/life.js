"use strict";
(() => {
    var _a, _b, _c;
    const dialog = document.querySelector('#lifeQuick');
    if (!dialog)
        return;
    const sheet = dialog;
    const entry = sheet.querySelector('[data-entry]');
    const searchForm = sheet.querySelector('[data-find]');
    const results = sheet.querySelector('[data-find-results]');
    const message = sheet.querySelector('[data-feedback]');
    const save = entry.querySelector('[data-save]');
    const field = (name) => entry.elements.namedItem(name === 'csrfmiddlewaretoken' ? name : 'life-' + name);
    const owner = sheet.dataset.account;
    const titles = {
        todo: 'やること', task: '予定の名前', memo: 'メモのタイトル', shopping: '商品名', expense: '支出の用途', income: '収入の内容'
    };
    async function call(op, values) {
        var _a;
        const response = await fetch(sheet.dataset.url, {
            signal: typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(18000) : undefined,
            method: 'POST', mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
            headers: { 'X-CSRFToken': field('csrfmiddlewaretoken').value },
            body: new URLSearchParams(Object.assign(Object.assign({}, values), { owner, op }))
        });
        if (!((_a = response.headers.get('Content-Type')) === null || _a === void 0 ? void 0 : _a.includes('application/json')))
            throw new LifeServerError('ログイン状態を確認してください。', response.status);
        const data = await response.json();
        if (!response.ok)
            throw new LifeServerError(data.error || '更新できませんでした。', response.status);
        return data;
    }
    const create = lifeOutbox(sheet, data => call('create', data));
    function explain(e) {
        return e instanceof Error && !(e instanceof TypeError) ? e.message : '通信を確認してください。入力内容はそのままです。';
    }
    function dateToday() {
        return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Tokyo' }).format(new Date());
    }
    let optionsReady = false;
    async function choose(kind) {
        results.replaceChildren();
        entry.hidden = false;
        message.textContent = '';
        field('kind').value = kind;
        entry.querySelectorAll('[data-kind]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.kind === kind)));
        const money = kind === 'expense' || kind === 'income';
        entry.querySelector('[data-title-label]').textContent = titles[kind];
        field('title').maxLength = money ? 100 : 200;
        for (const [key, show] of Object.entries({ content: kind === 'memo', start: kind === 'task',
            day: kind === 'task' || money, amount: money, category: money, payment: money })) {
            const input = field(key);
            input.disabled = !show;
            input.closest('label').hidden = !show;
        }
        if (!field('day').value)
            field('day').value = dateToday();
        const setup = entry.querySelector('[data-finance-settings]');
        setup.hidden = true;
        if (money && !optionsReady) {
            try {
                const choices = await call('options', {});
                for (const [name, list] of [['category', choices.categories], ['payment', choices.payments]]) {
                    field(name).replaceChildren(...list.map(([id, label]) => new Option(label, String(id))));
                }
                optionsReady = !!choices.categories.length && !!choices.payments.length;
                setup.hidden = optionsReady || field('amount').disabled;
            }
            catch (e) {
                message.textContent = explain(e);
            }
        }
    }
    function openQuick(keyboard) {
        if (requireDemoLogin() || sheet.open || document.querySelector('.modal.show,dialog[open]'))
            return;
        sheet.showModal();
        if (keyboard)
            searchForm.querySelector('input').focus();
        else
            sheet.querySelector('[data-kind][aria-pressed=true]').focus();
    }
    (_a = document.querySelector('[data-quick-open]')) === null || _a === void 0 ? void 0 : _a.addEventListener('click', () => openQuick(false));
    (_b = document.querySelector('[data-bottom-quick]')) === null || _b === void 0 ? void 0 : _b.addEventListener('click', () => openQuick(false));
    sheet.addEventListener('keydown', e => {
        if (e.isComposing || e.altKey || e.ctrlKey || e.metaKey || !['ArrowUp', 'ArrowDown'].includes(e.key))
            return;
        if (!(e.target instanceof Element) || (!results.contains(e.target) && !searchForm.contains(e.target)))
            return;
        const links = Array.from(results.querySelectorAll('a'));
        if (!links.length)
            return;
        e.preventDefault();
        const index = links.findIndex(a => a === document.activeElement);
        if (index === 0 && e.key === 'ArrowUp')
            searchForm.querySelector('input').focus();
        else
            links[index < 0 ? (e.key === 'ArrowDown' ? 0 : links.length - 1)
                : (index + (e.key === 'ArrowDown' ? 1 : -1)) % links.length].focus();
    });
    document.addEventListener('keydown', e => {
        if (!e.defaultPrevented && !e.isComposing && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
            e.preventDefault();
            openQuick(true);
        }
    });
    (_c = sheet.querySelector('[data-close]')) === null || _c === void 0 ? void 0 : _c.addEventListener('click', () => sheet.close());
    sheet.addEventListener('cancel', e => { if (save.disabled)
        e.preventDefault(); });
    entry.querySelectorAll('[data-kind]').forEach(b => b.addEventListener('click', () => {
        if (save.disabled)
            return;
        void choose(b.dataset.kind);
        field('title').focus();
    }));
    let queryNumber = 0;
    searchForm.addEventListener('input', () => {
        ++queryNumber;
        entry.hidden = false;
        results.replaceChildren();
        message.textContent = '';
    });
    searchForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const last = ++queryNumber;
        results.replaceChildren();
        message.textContent = '検索中…';
        try {
            const reply = await call('search', { q: searchForm.querySelector('input').value });
            if (queryNumber !== last)
                return;
            entry.hidden = true;
            message.textContent = reply.results.length ? reply.results.length + '件を表示' : '一致する項目がありません。';
            for (const item of reply.results) {
                const link = document.createElement('a');
                const group = document.createElement('small');
                group.textContent = item.group;
                link.href = item.url;
                link.append(group, item.title);
                link.addEventListener('click', () => sheet.close());
                results.append(link);
            }
            const back = document.createElement('button');
            back.type = 'button';
            back.textContent = '登録に戻る';
            back.className = 'btn btn-link';
            back.onclick = () => { searchForm.reset(); results.replaceChildren(); entry.hidden = false; message.textContent = ''; };
            results.append(back);
            if (reply.results.length && matchMedia('(min-width: 768px)').matches) {
                searchForm.querySelector('input').focus();
                message.textContent += '　↑↓で選択、Enterで開く';
            }
        }
        catch (err) {
            if (last === queryNumber)
                message.textContent = explain(err);
        }
    });
    entry.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (save.disabled)
            return;
        const values = {};
        new FormData(entry).forEach((value, key) => { if (key.startsWith('life-'))
            values[key.slice(5)] = String(value); });
        save.disabled = true;
        entry.inert = true;
        message.textContent = '保存中…';
        try {
            const sent = await create(values);
            sheet.close();
            const persistence = sheet.querySelector('[data-persist]');
            persistence.defaultChecked = persistence.checked;
            entry.reset();
            void choose('todo');
            if (sent) {
                showToast('登録しました。', 'success');
                if (document.querySelector('.dashboard-page'))
                    location.reload();
            }
            else {
                showToast(sheet.querySelector('[data-persist]').checked
                    ? 'この端末に送信待ちとして保存しました。'
                    : '送信待ちに追加しました。接続が戻るまでこのタブを開いてください。', 'info', 8000);
            }
        }
        catch (err) {
            message.textContent = explain(err);
        }
        finally {
            save.disabled = false;
            entry.inert = false;
        }
    });
    document.addEventListener('click', async (e) => {
        var _a;
        const b = e.target instanceof Element ? e.target.closest('button[data-mark]') : null;
        if (!b || b.getAttribute('aria-busy') === 'true' || requireDemoLogin())
            return;
        const home = b.closest('[data-life-day]');
        const done = b.getAttribute('aria-pressed') !== 'true';
        b.setAttribute('aria-busy', 'true');
        try {
            await call('mark', { kind: b.dataset.mark, id: b.dataset.id, day: home.dataset.lifeDay,
                done: done ? '1' : '0', restore: b.dataset.restore || '' });
            b.setAttribute('aria-pressed', String(done));
            const badge = (_a = b.parentElement) === null || _a === void 0 ? void 0 : _a.querySelector('[data-done-label]');
            if (badge)
                badge.hidden = !done;
            const add = (key, step) => {
                const count = home.querySelector('[data-' + key + '-count]');
                if (count)
                    count.textContent = String(Math.max(0, Number(count.textContent) + (done ? step : -step)));
            };
            if (b.dataset.mark === 'habit')
                add('habit', 1);
            if (b.dataset.mark === 'shopping') {
                add('buy', -1);
                if (b.dataset.low === 'insufficient')
                    add('low', -1);
            }
        }
        catch (err) {
            showToast(explain(err), 'error');
        }
        finally {
            b.removeAttribute('aria-busy');
        }
    });
})();
(() => {
    const list = document.querySelector('.life-order');
    if (!list)
        return;
    list.addEventListener('click', event => {
        var _a, _b;
        const control = event.target instanceof Element ? event.target.closest('[data-shift]') : null;
        const item = control === null || control === void 0 ? void 0 : control.closest('li');
        if (!item || !control)
            return;
        if (control.dataset.shift === 'up')
            (_a = item.previousElementSibling) === null || _a === void 0 ? void 0 : _a.before(item);
        else
            (_b = item.nextElementSibling) === null || _b === void 0 ? void 0 : _b.after(item);
        control.focus();
        const position = Array.from(list.children).indexOf(item) + 1;
        document.querySelector('[data-order-status]').textContent = item.querySelector('label').textContent + '、' + position + '番目';
    });
})();
(() => {
    var _a, _b;
    const diary = document.querySelector('#reflection');
    if (diary) {
        diary.addEventListener('keydown', e => {
            var _a;
            if (!e.isComposing && !e.repeat && (e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                e.preventDefault();
                (_a = diary.form) === null || _a === void 0 ? void 0 : _a.requestSubmit();
            }
        });
        const protect = (event) => {
            if (diary.value !== diary.defaultValue) {
                event.preventDefault();
                event.returnValue = '';
            }
        };
        window.addEventListener('beforeunload', protect);
        (_a = diary.form) === null || _a === void 0 ? void 0 : _a.addEventListener('submit', () => window.removeEventListener('beforeunload', protect));
    }
    const planner = document.querySelector('#life-meal');
    if (!planner)
        return;
    (_b = document.querySelector('.life-week')) === null || _b === void 0 ? void 0 : _b.addEventListener('submit', e => {
        if (e instanceof SubmitEvent && e.submitter instanceof HTMLButtonElement &&
            !window.confirm(e.submitter.getAttribute('aria-label') + '。よろしいですか？'))
            e.preventDefault();
    });
    document.querySelectorAll('[data-meal-day]').forEach(button => {
        button.onclick = () => {
            planner.querySelector('[name=day]').value = button.dataset.mealDay;
            planner.querySelector('[name=slot]').selectedIndex = Number(button.dataset.slot);
            planner.scrollIntoView({ block: 'center' });
            planner.querySelector('[name=dish]').focus({ preventScroll: true });
        };
    });
})();
/** Only fixed attribute names and numeric IDs from the app's own search links. */
(() => {
    const match = /^#hit-(task|bill|shop|habit|meal|note)-(\d{1,19})$/.exec(location.hash);
    if (!match)
        return;
    const [, type, id] = match;
    const targets = {
        task: '[data-task-id="' + id + '"]', bill: '[data-item-id="' + id + '"]',
        shop: '[data-item-id="' + id + '"]', habit: '[data-habit-id="' + id + '"]',
        meal: '[data-meal-id="' + id + '"]', note: '.life-diary textarea'
    };
    window.addEventListener('load', () => requestAnimationFrame(() => {
        const hit = document.querySelector(targets[type]);
        if (!hit)
            return;
        hit.classList.add('life-hit');
        if (!hit.matches('textarea, a'))
            hit.tabIndex = -1;
        if (type !== 'note')
            hit.focus({ preventScroll: true });
        hit.scrollIntoView({ block: 'center', inline: 'center' });
    }), { once: true });
})();
(() => {
    const form = document.querySelector('[data-weekly]');
    if (!form)
        return;
    const choices = Array.from(form.querySelectorAll('[name=items]'));
    const all = form.querySelector('[data-all]');
    function count() {
        const n = choices.filter(x => x.checked).length;
        all.checked = n === choices.length;
        all.indeterminate = n > 0 && !all.checked;
        form.querySelector('output').textContent = n + ' / ' + choices.length + '件を選択';
        form.querySelector('[type=submit]').disabled = !n;
    }
    all.addEventListener('change', () => { for (const input of choices)
        input.checked = all.checked; });
    form.addEventListener('change', count);
    window.addEventListener('pageshow', count);
    count();
})();
(() => {
    const panel = document.querySelector('[data-subtotal]');
    const form = panel === null || panel === void 0 ? void 0 : panel.closest('form');
    if (!panel || !form)
        return;
    const button = panel.querySelector('button');
    const total = form.querySelector('[name=total]');
    let sum = 0;
    const refresh = () => {
        const selected = Array.from(form.querySelectorAll('input[name=items]:checked'));
        panel.hidden = !selected.length;
        const missing = selected.filter(x => !x.dataset.yen).length;
        sum = selected.reduce((n, x) => n + Math.round(Number(x.dataset.yen || 0) * 100), 0) / 100;
        panel.querySelector('output').textContent = selected.length + '件・価格の合計 ' + sum.toLocaleString('ja-JP')
            + '円' + (missing ? '（価格未登録 ' + missing + '件）' : '') + '。レシートと照合してください。';
        button.hidden = !!missing || !Number.isInteger(sum) || sum <= 0 || sum > 99999999;
    };
    button.onclick = () => {
        if (total.value && !window.confirm('入力済みの金額を商品価格の合計に変更しますか？'))
            return;
        total.value = String(sum);
        total.focus();
    };
    form.addEventListener('change', refresh);
    window.addEventListener('pageshow', refresh);
    refresh();
})();
// Limit automatic navigation to explicit GET filters. Editors retain their save buttons.
(() => {
    let timer = 0;
    const apply = (event) => {
        var _a;
        const input = event.target;
        if (input instanceof HTMLSelectElement && input.hasAttribute('data-portions') &&
            ((_a = input.form) === null || _a === void 0 ? void 0 : _a.method) === 'get' && event.type === 'change') {
            input.form.requestSubmit();
            return;
        }
        if (!(input instanceof HTMLInputElement) || !input.hasAttribute('data-date-apply') ||
            !input.form || input.form.method !== 'get')
            return;
        window.clearTimeout(timer);
        const value = input.value;
        if (!value || !input.validity.valid || value === input.defaultValue ||
            !/^\d{4}-\d\d(-\d\d)?$/.test(value) || +value.slice(0, 4) < 1900 || +value.slice(0, 4) > 9998)
            return;
        timer = window.setTimeout(() => {
            var _a;
            if (input.isConnected && input.value === value)
                (_a = input.form) === null || _a === void 0 ? void 0 : _a.requestSubmit();
        }, event.type === 'change' ? 0 : 180);
    };
    document.addEventListener('input', apply);
    document.addEventListener('change', apply);
})();
