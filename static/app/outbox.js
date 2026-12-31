"use strict";
// Tab-local by default, with opt-in encrypted recovery. Keys are session-bound and never stored with the payload.
class LifeServerError extends Error {
    constructor(message, status) {
        super(message);
        this.status = status;
    }
}
function lifeOutbox(sheet, submit) {
    var _a;
    const binding = sheet.dataset.binding || '';
    const secret = sheet.dataset.lock || '';
    const account = 'life.saved.v1.' + sheet.dataset.vault + '.';
    const recovery = sheet.dataset.recovery || '';
    const persist = sheet.querySelector('[data-persist]');
    const recover = sheet.querySelector('[data-recover]');
    delete sheet.dataset.lock;
    delete sheet.dataset.recovery;
    const prefix = 'life.pending.v1.';
    const scope = prefix + binding + '.';
    const panel = sheet.querySelector('.life-sync');
    const label = panel.querySelector('[data-sync-text]');
    const list = panel.querySelector('[data-sync-list]');
    const retry = panel.querySelector('[data-sync-retry]');
    const launch = document.querySelector('[data-quick-open]');
    const encode = (v) => btoa(Array.from(v, c => String.fromCharCode(c)).join(''));
    const decode = (v) => Uint8Array.from(atob(v), s => s.charCodeAt(0));
    const supported = !!(binding && secret && ((_a = window.crypto) === null || _a === void 0 ? void 0 : _a.subtle));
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
        return id.startsWith(account) ? localStorage : sessionStorage;
    }
    function pending() { return keys(scope).concat(saved()); }
    function draw(message = '') {
        const count = pending().length;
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
        const key = id.startsWith(account) ? recovery : secret;
        return crypto.subtle.importKey('raw', Uint8Array.from(key.match(/../g), h => parseInt(h, 16)), 'AES-GCM', false, ['encrypt', 'decrypt']);
    }
    async function keep(id, data) {
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const plain = new TextEncoder().encode(JSON.stringify(data));
        const cipher = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: new TextEncoder().encode(id) }, await getKey(id), plain);
        if (locked)
            throw Error('ログインし直してください。');
        store(id).setItem(id, encode(iv) + ':' + encode(new Uint8Array(cipher)));
    }
    async function read(id) {
        const [iv, cipher] = store(id).getItem(id).split(':');
        const value = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: decode(iv), additionalData: new TextEncoder().encode(id) }, await getKey(id), decode(cipher));
        return JSON.parse(new TextDecoder().decode(value));
    }
    async function replay(resume = false) {
        if (locked || syncing || !supported || !navigator.onLine)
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
                    const data = await read(id);
                    if (locked || !store(id).getItem(id))
                        continue;
                    if (id.startsWith(account)) {
                        if (data.binding !== binding && !resume)
                            continue;
                        if (!id.endsWith('.' + data.submission))
                            throw Error('保存内容を確認してください。');
                        data.binding = binding;
                    }
                    await submit(data);
                    store(id).removeItem(id);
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
            if (sent && !locked)
                showToast(sent + '件を同期しました。一覧は再読み込みで更新されます。', 'success');
        }
    }
    async function create(values) {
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
        panel.querySelector('[data-sync-review]').addEventListener('click', async () => {
            if (syncing || locked)
                return;
            const now = ++version;
            list.replaceChildren();
            for (const id of pending()) {
                const row = document.createElement('div');
                try {
                    row.textContent = (await read(id)).title;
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
        window.addEventListener('online', () => { void replay(); });
        window.addEventListener('offline', () => draw());
        window.addEventListener('pageshow', () => { if (pending().length)
            void replay(); });
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden && pending().length)
                void replay();
        });
        const clear = () => {
            locked = true;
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
    return create;
}
