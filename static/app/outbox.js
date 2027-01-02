"use strict";
// Tab-local by default, with opt-in encrypted recovery. Keys are session-bound and never stored with the payload.
class LifeServerError extends Error {
    constructor(message, status) {
        super(message);
        this.status = status;
    }
}
function lifeOutbox(sheet, submit, choices) {
    var _a;
    const binding = sheet.dataset.binding || '';
    const secret = sheet.dataset.lock || '';
    const draftPrefix = 'life.draft.v1.' + sheet.dataset.vault + '.';
    const account = 'life.saved.v1.' + sheet.dataset.vault + '.';
    const recovery = sheet.dataset.recovery || '';
    const persist = lifeElement(sheet, '[data-persist]', HTMLInputElement);
    const recover = lifeElement(sheet, '[data-recover]', HTMLButtonElement);
    delete sheet.dataset.lock;
    delete sheet.dataset.recovery;
    const prefix = 'life.pending.v1.';
    const scope = prefix + binding + '.';
    const panel = lifeElement(sheet, '.life-sync', HTMLElement);
    const label = lifeElement(panel, '[data-sync-text]', HTMLElement);
    const list = lifeElement(panel, '[data-sync-list]', HTMLElement);
    const retry = lifeElement(panel, '[data-sync-retry]', HTMLButtonElement);
    const launch = lifeElement(document, '[data-quick-open]', HTMLElement);
    const encode = (v) => btoa(Array.from(v, c => String.fromCharCode(c)).join(''));
    const decode = (v) => Uint8Array.from(atob(v), s => s.charCodeAt(0));
    const supported = !!(binding && secret && ((_a = window.crypto) === null || _a === void 0 ? void 0 : _a.subtle));
    let editing = false;
    let syncing = false;
    let locked = false;
    let version = 0;
    const writing = new Set();
    function keys(start) {
        try {
            return Object.keys(sessionStorage).filter(key => key.startsWith(start));
        }
        catch (_a) {
            return [];
        }
    }
    function saved() {
        if (!supported || !recovery || locked)
            return [];
        try {
            const ids = Object.keys(localStorage).filter(k => k.startsWith('life.saved.v1.'));
            return ids.filter(k => {
                const expires = Number(k.split('.')[4]);
                if (!Number.isFinite(expires) || expires <= Date.now()) {
                    localStorage.removeItem(k);
                    return false;
                }
                return k.startsWith(account);
            });
        }
        catch (_a) {
            return [];
        }
    }
    function store(id) {
        return (id.startsWith(account) || id.startsWith(draftPrefix)) ? localStorage : sessionStorage;
    }
    function pending() { return keys(scope).concat(saved()); }
    function draw(message = '') {
        if (editing && !locked)
            return;
        const count = pending().length;
        document.querySelectorAll('[data-pending-count]').forEach(node => node.textContent = String(count));
        recover.hidden = !saved().length;
        recover.disabled = syncing || !navigator.onLine;
        panel.hidden = !count && navigator.onLine;
        label.textContent = count ? '送信待ち ' + count + '件。' + (message || (keys(scope).length ? '同期するまでタブを閉じないでください。' : '端末に保存中です。再ログイン後は内容を確認して復元してください。'))
            : 'オフラインです。接続後に送信します。';
        launch.classList.toggle('life-waiting', !!count);
        launch.title = count ? '送信待ち ' + count + '件' : 'クイック登録と横断検索';
        retry.disabled = syncing || !count || !navigator.onLine;
        list.replaceChildren();
        ++version;
    }
    async function getKey(id) {
        const key = (id.startsWith(account) || id.startsWith(draftPrefix)) ? recovery : secret;
        const bytes = key.match(/[a-f0-9]{2}/gi);
        if (!bytes || bytes.length * 2 !== key.length)
            throw new Error('保存情報を確認できません。');
        return crypto.subtle.importKey('raw', Uint8Array.from(bytes, h => parseInt(h, 16)), 'AES-GCM', false, ['encrypt', 'decrypt']);
    }
    async function keep(id, data, before, epoch) {
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const plain = new TextEncoder().encode(JSON.stringify(data));
        const cipher = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: new TextEncoder().encode(id) }, await getKey(id), plain);
        if (locked)
            throw Error('ログインし直してください。');
        if (before !== undefined && (!before || store(id).getItem(id) !== before || !pending().includes(id)))
            throw Error('変更済み');
        if (epoch !== undefined && (epoch !== draftEpoch || !persist.checked))
            return;
        store(id).setItem(id, encode(iv) + ':' + encode(new Uint8Array(cipher)));
    }
    async function read(id) {
        var _a, _b;
        const [iv, cipher, extra] = (_b = (_a = store(id).getItem(id)) === null || _a === void 0 ? void 0 : _a.split(':')) !== null && _b !== void 0 ? _b : [];
        if (!iv || !cipher || extra !== undefined)
            throw new Error('下書きを開けません。');
        const value = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: decode(iv), additionalData: new TextEncoder().encode(id) }, await getKey(id), decode(cipher));
        return LifeApi.readEntry(JSON.parse(new TextDecoder().decode(value)));
    }
    function editDraft(row, id, data, before) {
        if (locked || syncing || editing || writing.has(id))
            return;
        const editor = document.createElement('form');
        const status = document.createElement('small');
        const finance = ['expense', 'income'].includes(data.kind);
        const add = (name, text, type) => {
            const label = document.createElement('label');
            const input = type === 'textarea' ? document.createElement('textarea') : document.createElement('input');
            if (input instanceof HTMLInputElement) {
                input.type = type;
                if (type === 'number') {
                    input.min = '1';
                    input.max = '99999999';
                }
                if (type === 'date') {
                    input.min = '1900-01-01';
                    input.max = '9998-12-31';
                }
            }
            input.name = name;
            input.required = !['start', 'content'].includes(name);
            input.maxLength = name === 'content' ? 10000 : finance ? 100 : 200;
            input.value = data[name] || '';
            input.className = 'form-control';
            label.append(text, input);
            editor.append(label);
        };
        add('title', 'タイトル・用途', 'text');
        if (data.kind === 'memo')
            add('content', '本文', 'textarea');
        if (data.kind === 'task' || finance)
            add('day', '日付', 'date');
        if (data.kind === 'task')
            add('start', '開始時刻', 'time');
        if (finance) {
            add('amount', '金額（円）', 'number');
            void choices().then(options => {
                var _a;
                for (const [key, text, items] of [['category', 'カテゴリ', options.categories], ['payment', '支払方法', options.payments]]) {
                    const label = document.createElement('label');
                    const select = document.createElement('select');
                    select.name = key;
                    select.className = 'form-control';
                    select.required = true;
                    select.add(new Option('選択してください', ''));
                    for (const [value, name] of items)
                        select.add(new Option(name, String(value)));
                    select.value = (_a = data[key]) !== null && _a !== void 0 ? _a : '';
                    label.append(text, select);
                    editor.insertBefore(label, save);
                }
            }).catch(() => { status.textContent = '分類の変更は接続後に編集を開き直してください。'; });
        }
        const save = document.createElement('button');
        const cancel = document.createElement('button');
        save.className = 'btn btn-primary';
        save.textContent = '変更を保存';
        cancel.type = 'button';
        cancel.className = 'btn btn-link';
        cancel.textContent = 'キャンセル';
        const finish = () => {
            editing = false;
            draw();
            if (navigator.onLine)
                void replay();
        };
        cancel.onclick = finish;
        editor.onsubmit = async (e) => {
            e.preventDefault();
            if (locked || !editing || save.disabled)
                return;
            const changed = Object.assign({}, data);
            new FormData(editor).forEach((value, key) => { changed[key] = String(value); });
            if (!changed.title.trim()) {
                status.textContent = 'タイトルを入力してください。';
                return;
            }
            save.disabled = cancel.disabled = true;
            try {
                await keep(id, changed, before);
                finish();
                showToast('送信待ちの内容を変更しました。', 'success');
            }
            catch (_a) {
                status.textContent = '保存状態が変わりました。キャンセルしてから確認してください。';
            }
            finally {
                save.disabled = cancel.disabled = false;
            }
        };
        editor.append(save, cancel, status);
        row.replaceChildren(editor);
        editing = true;
        retry.disabled = recover.disabled = true;
        lifeElement(editor, 'input', HTMLInputElement).focus();
    }
    async function replay(resume = false) {
        if (editing || locked || syncing || !supported || !navigator.onLine)
            return;
        syncing = true;
        draw('同期中…');
        let sent = 0;
        let issue = '';
        try {
            for (const id of pending()) {
                if (writing.has(id) || locked)
                    continue;
                try {
                    const previous = store(id).getItem(id);
                    const data = await read(id);
                    if (locked || !previous || store(id).getItem(id) !== previous)
                        continue;
                    if (id.startsWith(account)) {
                        if (data.binding !== binding && !resume)
                            continue;
                        if (!id.endsWith('.' + data.submission))
                            throw Error('保存内容を確認してください。');
                        data.binding = binding;
                    }
                    const result = await submit(data);
                    if (previous !== store(id).getItem(id))
                        continue;
                    store(id).removeItem(id);
                    if (result === null || result === void 0 ? void 0 : result.replayed)
                        showToast('登録済みのため再登録しませんでした。内容をご確認ください。', 'info');
                    sent++;
                }
                catch (err) {
                    issue = err instanceof LifeServerError ? err.message : '接続を確認して再送してください。';
                    if (!(err instanceof LifeServerError) || err.status !== 400)
                        break;
                }
            }
        }
        finally {
            syncing = false;
            draw(issue);
            if (sent && !locked) {
                showToast(sent + '件を同期しました。', 'success');
                if (sheet.open)
                    sheet.addEventListener('close', () => void AppPage.refreshList(), { once: true });
                else
                    void AppPage.refreshList();
            }
        }
    }
    async function create(values) {
        if (editing)
            throw Error('送信待ちの編集を完了してください。');
        if (locked)
            throw Error('ログイン状態を確認してください。');
        if (!supported) {
            if (!navigator.onLine)
                throw Error('この環境では接続後に登録してください。');
            await submit(values);
            return true;
        }
        if (pending().length >= 30)
            throw Error('送信待ちの30件を同期してから追加してください。');
        const submission = crypto.randomUUID();
        const id = persist.checked ? account + (Date.now() + 7 * 86400000) + '.' + submission : scope + submission;
        const data = Object.assign(Object.assign({}, values), { submission, binding });
        writing.add(id);
        try {
            try {
                await keep(id, data);
            }
            catch (_a) {
                if (!navigator.onLine || locked)
                    throw Error('一時保存できません。接続後に登録してください。');
                await submit(data);
                return true;
            }
            if (!navigator.onLine)
                return false;
            try {
                await submit(data);
                store(id).removeItem(id);
                return true;
            }
            catch (err) {
                if (err instanceof LifeServerError && err.status >= 400 && err.status < 500) {
                    store(id).removeItem(id);
                    throw err;
                }
                // A lost response may leave the browser online. Retry the same submission once.
                window.setTimeout(() => { if (pending().includes(id))
                    void replay(); }, 3000);
                return false;
            }
        }
        finally {
            writing.delete(id);
            draw();
        }
    }
    persist.disabled = !supported || !recovery;
    if (supported && recovery) {
        const flag = 'life.optin.' + sheet.dataset.vault;
        try {
            persist.checked = localStorage.getItem(flag) === 'yes';
        }
        catch (_b) {
            persist.disabled = true;
        }
        persist.onchange = () => {
            try {
                if (persist.checked)
                    localStorage.setItem(flag, 'yes');
                else
                    localStorage.removeItem(flag);
            }
            catch (_a) {
                persist.checked = false;
                persist.disabled = true;
            }
        };
        recover.onclick = () => {
            if (window.confirm('このアカウントの送信待ちを復元して再送しますか？'))
                void replay(true);
        };
        window.addEventListener('storage', e => { var _a; if ((_a = e.key) === null || _a === void 0 ? void 0 : _a.startsWith(account))
            draw(); });
    }
    if (supported) {
        for (const key of keys(prefix))
            if (!key.startsWith(scope))
                sessionStorage.removeItem(key);
        retry.onclick = () => { void replay(); };
        lifeElement(panel, '[data-sync-review]', HTMLElement).addEventListener('click', async () => {
            if (syncing || locked || editing)
                return;
            const now = ++version;
            list.replaceChildren();
            for (const id of pending()) {
                const row = document.createElement('div');
                try {
                    const before = store(id).getItem(id);
                    const current = await read(id);
                    row.textContent = current.title;
                    const edit = document.createElement('button');
                    edit.type = 'button';
                    edit.className = 'btn btn-link';
                    edit.textContent = '編集';
                    edit.onclick = () => editDraft(row, id, current, before);
                    row.append(edit);
                }
                catch (_a) {
                    row.textContent = '読み取り不可';
                }
                if (now !== version || locked)
                    return;
                const remove = document.createElement('button');
                remove.type = 'button';
                remove.className = 'btn btn-link';
                remove.textContent = '破棄';
                remove.onclick = () => {
                    if (!syncing && !writing.has(id) && window.confirm('この送信待ちの入力を破棄しますか？')) {
                        store(id).removeItem(id);
                        draw();
                    }
                };
                row.append(remove);
                list.append(row);
            }
        });
        sheet.addEventListener('close', () => {
            if (editing) {
                editing = false;
                draw();
            }
        });
        window.addEventListener('online', () => { void replay(); });
        window.addEventListener('offline', () => draw());
        window.addEventListener('pageshow', () => { if (pending().length)
            void replay(); });
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden && pending().length)
                void replay();
        });
        const clear = () => {
            var _a, _b;
            locked = true;
            (_a = sheet.querySelector('[data-entry]')) === null || _a === void 0 ? void 0 : _a.reset();
            (_b = sheet.querySelector('[data-preset-list]')) === null || _b === void 0 ? void 0 : _b.replaceChildren();
            editing = false;
            for (const key of keys(scope))
                sessionStorage.removeItem(key);
            list.replaceChildren();
            draw();
            sheet.close();
        };
        if ('BroadcastChannel' in window) {
            const channel = new BroadcastChannel('workspace-session');
            channel.onmessage = event => { if (event.data === 'changed')
                clear(); };
        }
        document.addEventListener('submit', e => {
            if (e.target instanceof HTMLFormElement && /^\/(logout\/|accounts\/(switch|add)\/)/.test(new URL(e.target.action, location.href).pathname)) {
                if (keys(scope).length && !window.confirm('このタブだけに保存した未送信の入力は破棄されます。続けますか？')) {
                    e.preventDefault();
                    e.stopImmediatePropagation();
                    return;
                }
                window.addEventListener('pagehide', clear, { once: true });
            }
        }, true);
        draw();
    }
    // Drafts are never part of the send queue. A separate, per-account key allows explicit recovery.
    const drafts = () => {
        if (!supported || !recovery || locked)
            return [];
        try {
            return Object.keys(localStorage).filter(id => {
                if (!id.startsWith('life.draft.v1.'))
                    return false;
                const expiry = Number(id.split('.')[4]);
                if (!Number.isFinite(expiry) || expiry <= Date.now()) {
                    localStorage.removeItem(id);
                    return false;
                }
                return id.startsWith(draftPrefix);
            }).sort();
        }
        catch (_a) {
            return [];
        }
    };
    let draftId = '';
    let draftEpoch = 0;
    const clearDraft = () => {
        ++draftEpoch;
        if (draftId) {
            try {
                localStorage.removeItem(draftId);
            }
            catch ( /* Storage disabled */_a) { /* Storage disabled */ }
            draftId = '';
        }
    };
    const writeDraft = async (values) => {
        if (!persist.checked || locked || !recovery || !supported)
            return;
        if (!draftId) {
            if (drafts().length >= 8)
                throw Error('未登録の下書きが8件あります。復元または破棄してください。');
            draftId = draftPrefix + (Date.now() + 7 * 86400000) + '.' + crypto.randomUUID();
        }
        const epoch = ++draftEpoch;
        await keep(draftId, values, undefined, epoch);
    };
    const restoreDraft = async (id) => {
        if (!drafts().includes(id) || locked)
            throw Error('下書きを開けません。');
        const data = await read(id);
        if (locked || !drafts().includes(id))
            throw Error('下書きを開けません。');
        draftId = id;
        return data;
    };
    const discardDraft = (id) => {
        if (drafts().includes(id))
            localStorage.removeItem(id);
        if (id === draftId)
            clearDraft();
    };
    return Object.assign(create, { drafts, clearDraft, writeDraft, restoreDraft, discardDraft });
}
