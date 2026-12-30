"use strict";
// Tab-local pending writes. Keys are session-bound and never stored with the payload.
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
    delete sheet.dataset.lock;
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
    function draw(message = '') {
        const count = keys(scope).length;
        panel.hidden = !count && navigator.onLine;
        label.textContent = count ? '送信待ち ' + count + '件。' + (message || '同期するまでタブを閉じないでください。')
            : 'オフラインです。入力はこのタブで保留し、接続後に送信します。';
        launch.classList.toggle('life-waiting', !!count);
        launch.title = count ? '送信待ち ' + count + '件' : 'クイック登録と横断検索';
        retry.disabled = syncing || !count || !navigator.onLine;
        list.replaceChildren();
        ++version;
    }
    async function getKey() {
        return crypto.subtle.importKey('raw', Uint8Array.from(secret.match(/../g), h => parseInt(h, 16)), 'AES-GCM', false, ['encrypt', 'decrypt']);
    }
    async function keep(id, data) {
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const plain = new TextEncoder().encode(JSON.stringify(data));
        const cipher = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: new TextEncoder().encode(id) }, await getKey(), plain);
        if (locked)
            throw Error('ログインし直してください。');
        sessionStorage.setItem(id, encode(iv) + ':' + encode(new Uint8Array(cipher)));
    }
    async function read(id) {
        const [iv, cipher] = sessionStorage.getItem(id).split(':');
        const value = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: decode(iv), additionalData: new TextEncoder().encode(id) }, await getKey(), decode(cipher));
        return JSON.parse(new TextDecoder().decode(value));
    }
    async function replay() {
        if (locked || syncing || !supported || !navigator.onLine)
            return;
        syncing = true;
        draw('同期中…');
        let sent = 0;
        let issue = '';
        try {
            for (const id of keys(scope)) {
                if (writing.has(id) || locked)
                    continue;
                try {
                    const data = await read(id);
                    if (locked || !sessionStorage.getItem(id))
                        continue;
                    await submit(data);
                    sessionStorage.removeItem(id);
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
        if (keys(scope).length >= 30)
            throw Error('送信待ちの30件を同期してから追加してください。');
        const submission = crypto.randomUUID();
        const id = scope + submission;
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
                sessionStorage.removeItem(id);
                return true;
            }
            catch (err) {
                if (err instanceof LifeServerError && err.status >= 400 && err.status < 500) {
                    sessionStorage.removeItem(id);
                    throw err;
                }
                // A lost response may leave the browser online. Retry the same submission once.
                window.setTimeout(() => { if (keys(scope).includes(id))
                    void replay(); }, 3000);
                return false;
            }
        }
        finally {
            writing.delete(id);
            draw();
        }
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
            for (const id of keys(scope)) {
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
                        sessionStorage.removeItem(id);
                        draw();
                    }
                };
                row.append(remove);
                list.append(row);
            }
        });
        window.addEventListener('online', () => { void replay(); });
        window.addEventListener('offline', () => draw());
        window.addEventListener('pageshow', () => { if (keys(scope).length)
            void replay(); });
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden && keys(scope).length)
                void replay();
        });
        const clear = () => {
            locked = true;
            for (const key of keys(scope))
                sessionStorage.removeItem(key);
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
                if (keys(scope).length && !window.confirm('未送信の入力は破棄されます。続けますか？')) {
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
