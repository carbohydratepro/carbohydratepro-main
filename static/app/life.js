"use strict";
// The same page can render several optional panels. Validate required children only after finding a panel.
function lifeElement(root, selector, type) {
    const node = root.querySelector(selector);
    if (!(node instanceof type))
        throw new Error('画面の項目を確認できません。再読み込みしてください。');
    return node;
}
function lifeData(element, key) {
    const value = element.dataset[key];
    if (value === undefined)
        throw new Error('画面のデータが不足しています。再読み込みしてください。');
    return value;
}
(() => {
    var _a, _b, _c;
    const dialog = document.querySelector('#lifeQuick');
    if (!dialog)
        return;
    const sheet = dialog;
    const entry = lifeElement(sheet, '[data-entry]', HTMLFormElement);
    const searchForm = lifeElement(sheet, '[data-find]', HTMLFormElement);
    const results = lifeElement(sheet, '[data-find-results]', HTMLElement);
    const message = lifeElement(sheet, '[data-feedback]', HTMLElement);
    const save = lifeElement(entry, '[data-save]', HTMLButtonElement);
    function field(name) {
        const control = entry.elements.namedItem(name === 'csrfmiddlewaretoken' ? name : 'life-' + name);
        if (control instanceof HTMLInputElement)
            return control;
        if (name !== 'title' && (control instanceof HTMLSelectElement || control instanceof HTMLTextAreaElement))
            return control;
        throw new Error('入力欄が見つかりません。');
    }
    const owner = lifeData(sheet, 'account');
    const titles = {
        todo: 'やること', task: '予定の名前', memo: 'メモのタイトル', shopping: '商品名', expense: '支出の用途', income: '収入の内容'
    };
    const client = new LifeApi.Client(lifeData(sheet, 'url'), owner, () => field('csrfmiddlewaretoken').value);
    const call = client.call.bind(client);
    const create = lifeOutbox(sheet, data => call('create', data), () => call('options', {}));
    function explain(e) {
        return e instanceof Error && !(e instanceof TypeError) ? e.message : '通信を確認してください。入力内容はそのままです。';
    }
    function dateToday() {
        return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Tokyo' }).format(new Date());
    }
    const persisted = lifeElement(sheet, '[data-persist]', HTMLInputElement);
    const resume = lifeElement(sheet, '[data-unsaved]', HTMLElement);
    let dirty = false;
    let explicitDay = false;
    function markDraft() {
        dirty = ['title', 'content', 'amount', 'start'].some(key => !!field(key).value);
        if (!dirty) {
            create.clearDraft();
            return;
        }
        if (persisted.checked)
            void create.writeDraft(entryValues()).catch(() => {
                message.textContent = '下書きを端末に保存できませんでした。このタブを開いてください。';
            });
    }
    entry.addEventListener('input', e => {
        if (e.target === field('day'))
            explicitDay = true;
        if (e.target !== persisted)
            markDraft();
    });
    persisted.addEventListener('change', () => {
        if (persisted.checked)
            markDraft();
        else
            create.clearDraft();
    });
    window.addEventListener('beforeunload', event => {
        if (!dirty || !['title', 'content', 'amount', 'start'].some(key => !!field(key).value))
            return;
        event.preventDefault();
        event.returnValue = '';
    });
    function draftOffer() {
        const ids = create.drafts();
        const id = ids[ids.length - 1];
        resume.hidden = !id || dirty;
        if (!id || resume.hidden)
            return;
        lifeElement(resume, '[data-resume]', HTMLButtonElement).onclick = async () => {
            if (dirty || save.disabled)
                return;
            try {
                const data = await create.restoreDraft(id);
                if (dirty)
                    return;
                explicitDay = !!data.day;
                field('day').value = data.day || dateToday();
                await applyPreset({ id: '', values: data });
                markDraft();
                resume.hidden = true;
            }
            catch (_a) {
                message.textContent = '下書きの復元ができません。';
            }
        };
        lifeElement(resume, '[data-discard]', HTMLButtonElement).onclick = () => {
            if (confirm('直近の未登録の下書きを破棄しますか？')) {
                create.discardDraft(id);
                draftOffer();
            }
        };
    }
    window.addEventListener('online', () => {
        if (!field('amount').disabled && !optionsReady && !save.disabled)
            void choose(field('kind').value);
    });
    function initialDay(kind) {
        var _a;
        const day = (_a = document.querySelector('#target_date[type="date"]')) === null || _a === void 0 ? void 0 : _a.value;
        return kind === 'task' && location.pathname.endsWith('/tasks/') && day ? day : dateToday();
    }
    let optionsReady = false;
    let selection = 0;
    async function choose(kind) {
        var _a;
        const version = ++selection;
        results.replaceChildren();
        entry.hidden = false;
        message.textContent = '';
        field('kind').value = kind;
        entry.querySelectorAll('[data-kind]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.kind === kind)));
        const money = kind === 'expense' || kind === 'income';
        lifeElement(entry, '[data-title-label]', HTMLElement).textContent = (_a = titles[kind]) !== null && _a !== void 0 ? _a : 'タイトル';
        field('title').maxLength = money ? 100 : 200;
        for (const [key, show] of Object.entries({ content: kind === 'memo', start: kind === 'task',
            day: kind === 'task' || money, amount: money, category: money, payment: money })) {
            const input = field(key);
            input.disabled = !show;
            const label = input.closest('label');
            if (label)
                label.hidden = !show;
        }
        if (!explicitDay || !field('day').value)
            field('day').value = initialDay(kind);
        const setup = lifeElement(entry, '[data-finance-settings]', HTMLElement);
        setup.hidden = true;
        if (money && !optionsReady) {
            if (!navigator.onLine) {
                message.textContent = '接続が戻るとカテゴリと支払方法を再取得します。入力内容はそのままです。';
                return;
            }
            try {
                const choices = await call('options', {});
                if (version !== selection)
                    return;
                for (const [name, list] of [['category', choices.categories], ['payment', choices.payments]]) {
                    field(name).replaceChildren(...list.map(([id, label]) => new Option(label, String(id))));
                }
                optionsReady = !!choices.categories.length && !!choices.payments.length;
                setup.hidden = optionsReady || field('amount').disabled;
            }
            catch (e) {
                if (version === selection) {
                    setup.hidden = false;
                    message.textContent = '接続が戻るとカテゴリと支払方法を再取得します。入力内容はそのままです。';
                }
            }
        }
    }
    const presets = lifeElement(entry, '[data-presets]', HTMLElement);
    const list = lifeElement(entry, '[data-preset-list]', HTMLElement);
    const manage = lifeElement(entry, '[data-preset-manage]', HTMLButtonElement);
    const remember = lifeElement(entry, '[data-preset-save]', HTMLButtonElement);
    let templates = [];
    let presetVersion = 0;
    function entryValues() {
        const values = {};
        new FormData(entry).forEach((value, key) => { if (key.startsWith('life-'))
            values[key.slice(5)] = String(value); });
        return values;
    }
    async function applyPreset(item) {
        var _a;
        if (save.disabled || entry.hidden || entry.inert)
            return;
        if (['title', 'content', 'amount', 'start'].some(name => field(name).value) &&
            !confirm('入力中の内容を定型に置き換えますか？'))
            return;
        const data = item.values;
        queryNumber++;
        searchForm.reset();
        entry.inert = true;
        save.disabled = true;
        try {
            await choose(data.kind);
            for (const key of ['title', 'content', 'amount', 'start'])
                field(key).value = data[key] || '';
            if (!explicitDay)
                field('day').value = initialDay(data.kind);
            if (data.category) {
                for (const key of ['category', 'payment']) {
                    field(key).value = (_a = data[key]) !== null && _a !== void 0 ? _a : '';
                    if (!field(key).value) {
                        message.textContent = 'カテゴリと支払方法を再確認してください。';
                        optionsReady = false;
                    }
                }
            }
        }
        finally {
            save.disabled = false;
            entry.inert = false;
        }
        markDraft();
        if (matchMedia('(min-width: 768px)').matches)
            save.focus();
        else
            save.scrollIntoView({ block: 'nearest' });
        return true;
    }
    let editingId = '', direct = '';
    const cancelEdit = lifeElement(entry, '[data-edit-cancel]', HTMLButtonElement);
    function editPreset(id) {
        editingId = id;
        remember.textContent = id ? '定型を更新' : '定型に保存';
        cancelEdit.hidden = !id;
    }
    cancelEdit.onclick = () => editPreset('');
    document.addEventListener('click', e => {
        const button = e.target.closest('[data-pin]');
        if (!button || sheet.open)
            return;
        direct = lifeData(button, 'pin');
        results.replaceChildren();
        entry.hidden = false;
        openQuick(false);
    });
    function paintPins() {
        const nav = document.querySelector('[data-home-pins]');
        if (!nav)
            return;
        nav.replaceChildren();
        for (const item of templates.filter(t => t.pinned)) {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'btn btn-outline-primary';
            b.dataset.pin = item.id;
            b.textContent = '★ ' + item.values.title;
            nav.append(b);
        }
        nav.hidden = !nav.childElementCount;
    }
    function showPresets(editing) {
        presets.hidden = !templates.length;
        list.replaceChildren();
        manage.setAttribute('aria-pressed', String(editing));
        manage.textContent = editing ? '完了' : '整理';
        templates.forEach((item, i) => {
            var _a, _b;
            const button = document.createElement('button');
            button.type = 'button';
            const kind = (_a = Array.from(entry.querySelectorAll('[data-kind]'))
                .find(b => b.dataset.kind === item.values.kind)) === null || _a === void 0 ? void 0 : _a.textContent;
            const title = kind + ' · ' + item.values.title;
            button.title = title;
            button.textContent = (editing ? '削除　' : '') + title;
            if (item.pinned)
                button.textContent = '★ ' + button.textContent;
            if (!editing)
                button.setAttribute('aria-keyshortcuts', 'Alt+' + (i + 1));
            button.onclick = () => {
                if (!editing) {
                    editPreset('');
                    void applyPreset(item);
                }
                else if (confirm('「' + title + '」を定型から削除しますか？'))
                    void updatePresets('template_delete', { id: item.id });
            };
            if (!editing)
                list.append(button);
            else {
                const row = document.createElement('div');
                row.className = 'manage-pin';
                const action = (label, fn) => {
                    const control = document.createElement('button');
                    control.type = 'button';
                    control.textContent = label;
                    control.onclick = fn;
                    row.append(control);
                };
                action('編集 · ' + title, async () => {
                    showPresets(false);
                    if (await applyPreset(item))
                        editPreset(item.id);
                });
                action(item.pinned ? '固定解除' : '固定', () => void updatePresets('template_pin', { id: item.id }));
                if (i > 0 && ((_b = templates[i - 1]) === null || _b === void 0 ? void 0 : _b.pinned) === item.pinned)
                    action('↑ 上へ', () => void updatePresets('template_up', { id: item.id }));
                button.setAttribute('aria-label', '削除　' + title);
                button.textContent = '削除';
                row.append(button);
                list.append(row);
            }
        });
    }
    async function updatePresets(op, values) {
        const loading = op === 'templates';
        if (!loading && (save.disabled || entry.inert))
            return;
        const version = ++presetVersion;
        if (!loading) {
            save.disabled = true;
            entry.inert = true;
            message.textContent = '';
        }
        try {
            const reply = await call(op, values);
            if (version !== presetVersion)
                return;
            templates = reply.templates;
            showPresets(!loading && op !== 'template_save');
            paintPins();
            if (!loading)
                editPreset('');
            if (loading && direct) {
                const pin = templates.find(t => t.id === direct && t.pinned);
                direct = '';
                if (pin && sheet.open) {
                    editPreset('');
                    await applyPreset(pin);
                }
            }
            if (!loading) {
                const notice = lifeElement(entry, '[data-preset-notice]', HTMLElement);
                notice.textContent = op === 'template_save' ? '定型に保存しました。' : op === 'template_delete' ? '定型から削除しました。' : '定型の並びを更新しました。';
                window.setTimeout(() => { notice.textContent = ''; }, 3000);
            }
        }
        catch (e) {
            if (!loading)
                message.textContent = explain(e);
        }
        finally {
            if (!loading) {
                save.disabled = false;
                entry.inert = false;
            }
        }
    }
    manage.onclick = () => showPresets(manage.getAttribute('aria-pressed') !== 'true');
    remember.onclick = () => {
        if (entry.reportValidity())
            void updatePresets('template_save', Object.assign(Object.assign({}, entryValues()), { id: editingId }));
    };
    sheet.addEventListener('keydown', e => {
        if (e.defaultPrevented || e.isComposing || !e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.repeat ||
            !/^Digit[1-8]$/.test(e.code) || entry.hidden || manage.getAttribute('aria-pressed') === 'true')
            return;
        const item = templates[Number(e.code.slice(-1)) - 1];
        if (item) {
            e.preventDefault();
            void applyPreset(item);
        }
    });
    function openQuick(keyboard) {
        if (requireDemoLogin() || sheet.open || document.querySelector('.modal.show,dialog[open]'))
            return;
        sheet.showModal();
        draftOffer();
        if (!dirty && !explicitDay)
            field('day').value = initialDay(field('kind').value);
        if (!save.disabled) {
            templates = [];
            showPresets(false);
            if (navigator.onLine)
                void updatePresets('templates', {});
        }
        if (keyboard)
            lifeElement(searchForm, 'input', HTMLInputElement).focus();
        else
            lifeElement(sheet, '[data-kind][aria-pressed=true]', HTMLButtonElement).focus();
    }
    (_a = document.querySelector('[data-quick-open]')) === null || _a === void 0 ? void 0 : _a.addEventListener('click', () => openQuick(false));
    (_b = document.querySelector('[data-bottom-quick]')) === null || _b === void 0 ? void 0 : _b.addEventListener('click', () => openQuick(false));
    sheet.addEventListener('keydown', e => {
        var _a;
        if (e.isComposing || e.altKey || e.ctrlKey || e.metaKey || !['ArrowUp', 'ArrowDown'].includes(e.key))
            return;
        if (!(e.target instanceof Element) || (!results.contains(e.target) && !searchForm.contains(e.target)))
            return;
        const links = Array.from(results.querySelectorAll('a, [data-more]'));
        if (!links.length)
            return;
        e.preventDefault();
        const index = links.findIndex(a => a === document.activeElement);
        if (index === 0 && e.key === 'ArrowUp')
            lifeElement(searchForm, 'input', HTMLInputElement).focus();
        else
            (_a = links[index < 0 ? (e.key === 'ArrowDown' ? 0 : links.length - 1)
                : (index + (e.key === 'ArrowDown' ? 1 : -1)) % links.length]) === null || _a === void 0 ? void 0 : _a.focus();
    });
    document.addEventListener('keydown', e => {
        if (!e.defaultPrevented && !e.isComposing && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
            e.preventDefault();
            openQuick(true);
        }
    });
    (_c = sheet.querySelector('[data-close]')) === null || _c === void 0 ? void 0 : _c.addEventListener('click', () => sheet.close());
    sheet.addEventListener('close', () => { direct = ''; editPreset(''); });
    sheet.addEventListener('cancel', e => { if (save.disabled)
        e.preventDefault(); });
    entry.querySelectorAll('[data-kind]').forEach(b => b.addEventListener('click', () => {
        if (save.disabled)
            return;
        void choose(lifeData(b, 'kind')).then(markDraft);
        field('title').focus();
    }));
    let queryNumber = 0;
    searchForm.addEventListener('input', () => {
        ++queryNumber;
        entry.hidden = false;
        results.replaceChildren();
        message.textContent = '';
    });
    document.addEventListener('click', event => {
        if (event.target.closest('[data-show-pending]'))
            openQuick(false);
    });
    const filters = Array.from(sheet.querySelectorAll('[data-filter]'));
    lifeElement(sheet, '[data-reset-filter]', HTMLElement).addEventListener('click', () => {
        filters.forEach(x => x.value = '');
        searchForm.dispatchEvent(new Event('input'));
    });
    filters.forEach(x => x.addEventListener('change', () => {
        if (x.dataset.filter === 'folder' && x.value && filters[0])
            filters[0].value = 'メモ';
        if (x.dataset.filter === 'group' && x.value !== 'メモ' && filters[2])
            filters[2].value = '';
        searchForm.dispatchEvent(new Event('input'));
    }));
    const q = lifeElement(searchForm, 'input', HTMLInputElement);
    let searchKey = '';
    let pages = [];
    async function find(more = '', restore = '') {
        const last = ++queryNumber;
        const offset = Array.from(results.querySelectorAll('a small')).filter(x => x.textContent === more).length;
        if (!more) {
            results.replaceChildren();
            pages = [];
        }
        const options = { q: q.value, more, offset: String(offset), restore };
        for (const x of filters)
            options[lifeData(x, 'filter')] = x.value;
        message.textContent = '検索中…';
        try {
            const reply = await call('search', options);
            if (queryNumber !== last)
                return;
            if (reply.expired) {
                sheet.close();
                return;
            }
            searchKey = reply.token;
            q.value = reply.params.q;
            for (const x of filters)
                x.value = reply.params[lifeData(x, 'filter')] || '';
            entry.hidden = true;
            if (more)
                pages.push(more);
            const old = Array.from(results.querySelectorAll('[data-more]')).find(x => x.dataset.more === more);
            const first = results.querySelector('[data-back-register]');
            const nodes = document.createDocumentFragment();
            let target;
            for (const item of reply.results) {
                const link = document.createElement('a');
                const group = document.createElement('small');
                group.textContent = item.group;
                link.href = item.url;
                link.append(group, item.title);
                link.addEventListener('click', () => {
                    history.replaceState(Object.assign(Object.assign({}, history.state), { lifeBack: { token: searchKey, pages, scroll: sheet.scrollTop,
                            index: Array.from(results.querySelectorAll('a')).indexOf(link) } }), '');
                    sheet.close();
                });
                nodes.append(link);
                if (!target)
                    target = link;
            }
            for (const name of reply.more) {
                const button = document.createElement('button');
                button.className = 'btn btn-outline-primary m-1';
                button.dataset.more = name;
                button.textContent = name + 'をさらに表示';
                button.onclick = () => { void find(name, searchKey); };
                nodes.append(button);
            }
            results.insertBefore(nodes, old || first);
            old === null || old === void 0 ? void 0 : old.remove();
            if (!first) {
                const back = document.createElement('button');
                back.type = 'button';
                back.dataset.backRegister = '';
                back.textContent = '登録に戻る';
                back.className = 'btn btn-link';
                back.onclick = () => { searchForm.reset(); results.replaceChildren(); entry.hidden = false; message.textContent = ''; };
                results.append(back);
            }
            const count = results.querySelectorAll('a').length;
            message.textContent = count ? count + '件を表示' : '一致する項目がありません。';
            if (more)
                target === null || target === void 0 ? void 0 : target.focus();
            else if (count && matchMedia('(min-width: 768px)').matches) {
                q.focus();
                message.textContent += '　↑↓で選択、Enterで開く';
            }
        }
        catch (err) {
            if (last === queryNumber)
                message.textContent = explain(err);
        }
    }
    searchForm.addEventListener('submit', e => { e.preventDefault(); void find(); });
    window.addEventListener('pageshow', async (event) => {
        var _a, _b;
        const state = LifeApi.backState(history.state);
        if (!state || (!event.persisted && ((_a = performance.getEntriesByType('navigation')[0]) === null || _a === void 0 ? void 0 : _a.type) !== 'back_forward'))
            return;
        history.replaceState(Object.assign(Object.assign({}, history.state), { lifeBack: null }), '');
        results.replaceChildren();
        entry.hidden = false;
        openQuick(true);
        await find('', state.token);
        for (const name of state.pages.slice(0, 50)) {
            if (!sheet.open || entry.hidden === false)
                break;
            await find(name, state.token);
        }
        (_b = results.querySelectorAll('a')[state.index]) === null || _b === void 0 ? void 0 : _b.focus({ preventScroll: true });
        sheet.scrollTop = state.scroll;
    });
    const batchBox = document.querySelector('#lifeBatch');
    if (batchBox) {
        const batch = lifeElement(batchBox, 'form', HTMLFormElement);
        const area = lifeElement(batch, 'textarea', HTMLTextAreaElement);
        const feedback = lifeElement(batch, 'output', HTMLOutputElement);
        const submit = lifeElement(batch, '[type=submit]', HTMLButtonElement);
        let kind = '', set = '', submission = '';
        function updateLines() {
            const rows = area.value.split(/\r?\n/).map(x => x.trim()).filter(Boolean);
            const unique = new Set(rows).size;
            feedback.textContent = unique + '件' + (unique < rows.length ? '（同じ名前をまとめます）' : '');
            submit.disabled = !unique || rows.length > 30 || rows.some(x => x.length > 200);
            if (submit.disabled && unique)
                feedback.textContent = '30行、各200文字以内にしてください。';
        }
        document.addEventListener('click', event => {
            const trigger = event.target.closest('[data-batch]');
            if (!trigger || batchBox.open)
                return;
            const next = lifeData(trigger, 'batch');
            const board = trigger.dataset.set || '';
            if (kind !== next || set !== board) {
                if (area.value && !confirm('入力中の内容を破棄しますか？'))
                    return;
                area.value = '';
                submission = '';
            }
            kind = next;
            set = board;
            lifeElement(batchBox, 'h2', HTMLHeadingElement).textContent = (kind === 'shopping' ? '買い物' : 'ToDo') + 'をまとめて追加';
            updateLines();
            batchBox.showModal();
            area.focus();
        });
        lifeElement(batchBox, '[data-close]', HTMLElement).addEventListener('click', () => batchBox.close());
        area.oninput = () => { submission = ''; updateLines(); };
        area.onkeydown = e => {
            if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && !e.isComposing && !submit.disabled) {
                e.preventDefault();
                batch.requestSubmit();
            }
        };
        batch.onsubmit = async (e) => {
            e.preventDefault();
            if (submit.disabled)
                return;
            submit.disabled = true;
            area.readOnly = true;
            try {
                if (!submission)
                    submission = crypto.randomUUID();
                const reply = await call('batch', { kind, lines: area.value, submission, set, binding: lifeData(sheet, 'binding') });
                feedback.textContent = reply.replayed ? '登録済みです。' : reply.added + '件を追加しました。' + (reply.skipped ? '重複 ' + reply.skipped + '件を除外しました。' : '');
                area.value = '';
                window.setTimeout(() => location.reload(), !reply.replayed && reply.skipped ? 1500 : 400);
            }
            catch (err) {
                feedback.textContent = explain(err);
                submit.disabled = false;
                area.readOnly = false;
            }
        };
    }
    entry.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (save.disabled)
            return;
        const values = entryValues();
        save.disabled = true;
        entry.inert = true;
        message.textContent = '保存中…';
        try {
            const sent = await create(values);
            dirty = explicitDay = false;
            create.clearDraft();
            sheet.close();
            const persistence = lifeElement(sheet, '[data-persist]', HTMLInputElement);
            persistence.defaultChecked = persistence.checked;
            entry.reset();
            void choose('todo');
            if (sent) {
                showToast('登録しました。', 'success');
                if (document.querySelector('.dashboard-page'))
                    location.reload();
                else
                    await AppPage.refreshList();
            }
            else {
                showToast(lifeElement(sheet, '[data-persist]', HTMLInputElement).checked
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
        if (!home)
            return;
        const done = b.getAttribute('aria-pressed') !== 'true';
        b.setAttribute('aria-busy', 'true');
        try {
            await call('mark', { kind: lifeData(b, 'mark'), id: lifeData(b, 'id'), day: lifeData(home, 'lifeDay'),
                done: done ? '1' : '0', restore: b.dataset.restore || '' });
            home.querySelectorAll('button[data-mark]').forEach(peer => {
                var _a;
                if (peer.dataset.id !== b.dataset.id || peer.dataset.mark !== b.dataset.mark)
                    return;
                peer.setAttribute('aria-pressed', String(done));
                const badge = (_a = peer.parentElement) === null || _a === void 0 ? void 0 : _a.querySelector('[data-done-label]');
                if (badge)
                    badge.hidden = !done;
            });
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
    const slots = Array.from(document.querySelectorAll('.life-tab-options select'));
    let current = slots.map(slot => slot.value);
    slots.forEach((slot, index) => slot.addEventListener('change', () => {
        var _a, _b, _c, _d;
        const previous = current.indexOf(slot.value);
        if (previous >= 0 && previous !== index) {
            const swapped = slots[previous], old = current[index];
            if (!swapped || old === undefined)
                return;
            swapped.value = old;
            lifeElement(document, '[data-order-status]', HTMLElement).textContent =
                ((_b = (_a = swapped.selectedOptions[0]) === null || _a === void 0 ? void 0 : _a.textContent) !== null && _b !== void 0 ? _b : '') + 'と' + ((_d = (_c = slot.selectedOptions[0]) === null || _c === void 0 ? void 0 : _c.textContent) !== null && _d !== void 0 ? _d : '') + 'の位置を入れ替えました。';
        }
        current = slots.map(item => item.value);
    }));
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
        lifeElement(document, '[data-order-status]', HTMLElement).textContent = lifeElement(item, 'label', HTMLLabelElement).textContent + '、' + position + '番目';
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
    const version = document.querySelector('[data-current-version]');
    if (version && matchMedia('(min-width: 992px)').matches)
        version.open = true;
    const planner = document.querySelector('#life-meal');
    if (!planner)
        return;
    (_b = document.querySelector('#meal-remove')) === null || _b === void 0 ? void 0 : _b.addEventListener('submit', e => {
        if (e instanceof SubmitEvent && e.submitter instanceof HTMLButtonElement &&
            !window.confirm(e.submitter.getAttribute('aria-label') + '。よろしいですか？'))
            e.preventDefault();
    });
    document.querySelectorAll('[data-meal-day]').forEach(button => {
        button.onclick = () => {
            var _a;
            lifeElement(planner, '[name=day]', HTMLInputElement).value = lifeData(button, 'mealDay');
            lifeElement(planner, '[name=slot]', HTMLSelectElement).selectedIndex = Number(button.dataset.slot);
            const field = lifeElement(planner, '[name=dish]', HTMLSelectElement);
            field.value = button.dataset.dish || '';
            (_a = button.closest('section')) === null || _a === void 0 ? void 0 : _a.append(planner);
            planner.classList.add('meal-inline');
            planner.scrollIntoView({ block: 'center' });
            lifeElement(planner, '[name=dish]', HTMLSelectElement).focus({ preventScroll: true });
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
        const selector = type && targets[type];
        if (!selector)
            return;
        const hit = document.querySelector(selector);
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
    const all = lifeElement(form, '[data-all]', HTMLInputElement);
    const selectionCount = lifeElement(form, 'output', HTMLOutputElement);
    const submit = lifeElement(form, '[type=submit]', HTMLButtonElement);
    function count() {
        const n = choices.filter(x => x.checked).length;
        all.checked = n === choices.length;
        all.indeterminate = n > 0 && !all.checked;
        selectionCount.textContent = n + ' / ' + choices.length + '件を選択';
        submit.disabled = !n;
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
    const button = lifeElement(panel, 'button', HTMLButtonElement);
    const total = lifeElement(form, '[name=total]', HTMLInputElement);
    let manual = !!total.value;
    total.addEventListener('input', () => { manual = !!total.value; });
    let sum = 0;
    const refresh = () => {
        const selected = Array.from(form.querySelectorAll('input[name=items]:checked'));
        panel.hidden = !selected.length;
        const missing = selected.filter(x => !x.dataset.yen).length;
        sum = selected.reduce((n, x) => n + Math.round(Number(x.dataset.yen || 0) * 100), 0) / 100;
        lifeElement(panel, 'output', HTMLOutputElement).textContent = selected.length + '件・価格の合計 ' + sum.toLocaleString('ja-JP')
            + '円' + (missing ? '（価格未登録 ' + missing + '件）' : '') + '。レシートと照合してください。';
        button.hidden = !!missing || !Number.isInteger(sum) || sum <= 0 || sum > 99999999;
        if (!manual)
            total.value = button.hidden ? '' : String(sum);
    };
    button.onclick = () => {
        if (manual && total.value && !window.confirm('入力済みの金額を商品価格の合計に変更しますか？'))
            return;
        manual = false;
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
document.addEventListener('click', event => {
    var _a;
    if (!(event.target instanceof Element))
        return;
    const day = event.target.closest('[data-plan-day]');
    const input = (_a = day === null || day === void 0 ? void 0 : day.closest('form')) === null || _a === void 0 ? void 0 : _a.querySelector('[name=day]');
    if (day && input) {
        input.value = lifeData(day, 'planDay');
        input.dispatchEvent(new Event('change', { bubbles: true }));
    }
    const purchase = event.target.closest('[data-purchase]');
    if (purchase) {
        const path = new URL(purchase.href);
        path.search = '';
        document.querySelectorAll('.shopping-one-time-row.bulk-selected').forEach(row => {
            if (row.dataset.bulkId)
                path.searchParams.append('items', row.dataset.bulkId);
        });
        purchase.href = path.href;
    }
});
(() => {
    let origin = null;
    let requestId = 0;
    function close() {
        const aside = document.querySelector('.home-preview');
        if (aside)
            aside.hidden = true;
        ++requestId;
        origin === null || origin === void 0 ? void 0 : origin.focus({ preventScroll: true });
        origin = null;
    }
    document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && origin && !document.querySelector('dialog[open],.modal.show'))
            close();
    });
    document.addEventListener('click', async (e) => {
        if (!(e.target instanceof Element))
            return;
        if (e.target.closest('[data-preview-close]')) {
            close();
            return;
        }
        const link = e.target.closest('a[data-preview-memo]');
        if (!link || e.ctrlKey || e.metaKey || e.shiftKey || !matchMedia('(min-width:1200px)').matches)
            return;
        const sheet = document.querySelector('#lifeQuick');
        const aside = document.querySelector('.home-preview');
        const token = sheet === null || sheet === void 0 ? void 0 : sheet.querySelector('[name=csrfmiddlewaretoken]');
        if (!sheet || !aside || !token)
            return;
        e.preventDefault();
        origin = link;
        const id = ++requestId;
        aside.hidden = false;
        lifeElement(aside, 'h2', HTMLHeadingElement).textContent = link.textContent;
        const pre = lifeElement(aside, 'pre', HTMLPreElement);
        pre.textContent = '読み込み中…';
        lifeElement(aside, 'a', HTMLAnchorElement).href = link.href;
        lifeElement(aside, 'button', HTMLButtonElement).focus({ preventScroll: true });
        try {
            const client = new LifeApi.Client(lifeData(sheet, 'url'), lifeData(sheet, 'account'), () => token.value);
            const data = await client.call('preview', { id: lifeData(link, 'previewMemo') });
            if (requestId !== id)
                return;
            lifeElement(aside, 'h2', HTMLHeadingElement).textContent = data.title;
            pre.textContent = data.content;
        }
        catch (_a) {
            if (requestId === id)
                pre.textContent = '表示できませんでした。再読み込みしてください。';
        }
    });
})();
// 他の期間に移動したり別の目標を保存したりするとき、入力中の内容を保護する。
(() => {
    const board = document.querySelector('[data-goal-board]');
    if (!board || document.getElementById('demoSignupModal'))
        return;
    const forms = Array.from(board.querySelectorAll('form[data-goal-write]'));
    const dirty = (form) => Array.from(form.querySelectorAll('input[name="title"], textarea'))
        .some(field => field.value !== field.defaultValue);
    let saving = null;
    window.addEventListener('beforeunload', event => {
        if (forms.some(form => form !== saving && dirty(form))) {
            event.preventDefault();
            event.returnValue = true;
        }
    });
    board.addEventListener('submit', event => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement) || form.method !== 'post')
            return;
        if (forms.some(other => other !== form && dirty(other))) {
            if (!window.confirm('ほかの目標に入力中の内容があります。破棄して続けますか？')) {
                event.preventDefault();
                return;
            }
            forms.filter(other => other !== form && dirty(other)).forEach(other => {
                for (const field of other.querySelectorAll('input[name="title"], textarea')) {
                    field.value = field.defaultValue;
                }
            });
        }
        saving = form;
        window.setTimeout(() => { saving = null; }, 3000);
    });
    board.addEventListener('reset', event => {
        var _a;
        const form = event.target;
        if (!(form instanceof HTMLFormElement))
            return;
        if (dirty(form) && !window.confirm('編集した内容を破棄しますか？')) {
            event.preventDefault();
            return;
        }
        const detail = form.closest('details');
        if (detail) {
            detail.open = false;
            (_a = detail.querySelector('summary')) === null || _a === void 0 ? void 0 : _a.focus();
        }
    });
})();
