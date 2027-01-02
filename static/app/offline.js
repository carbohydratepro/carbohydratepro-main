"use strict";
// Public offline shell. No account page, key or draft is persisted by this page.
(() => {
    const el = (id) => document.getElementById(id);
    const form = el('scratch');
    const field = (key) => form.elements.namedItem(key);
    const send = el('send');
    const pending = el('pending');
    const state = el('state');
    const drafts = [];
    let target = null;
    let busy = false;
    let generation = 0;
    const money = (kind) => ['expense', 'income'].includes(kind);
    const dirty = () => !!(drafts.length || field('title').value || field('content').value || field('amount').value);
    function fields() {
        const kind = field('kind').value;
        field('title').maxLength = money(kind) ? 100 : 200;
        for (const [key, show] of Object.entries({ content: kind === 'memo', day: kind === 'task' || money(kind),
            start: kind === 'task', amount: money(kind) })) {
            const control = field(key);
            control.disabled = !show;
            const label = control.closest('label');
            if (label)
                label.hidden = !show;
        }
        if (!field('day').value)
            field('day').value = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Tokyo' }).format(new Date());
    }
    function draw() {
        pending.hidden = !drafts.length;
        el('rows').replaceChildren();
        for (const data of drafts) {
            const row = document.createElement('div');
            const label = document.createElement('span');
            label.textContent = data.title + (data.amount ? ' ' + data.amount + '円' : '');
            row.append(label);
            for (const edit of [true, false]) {
                const button = document.createElement('button');
                button.textContent = edit ? '編集' : '削除';
                button.onclick = () => {
                    if (busy || (edit && (field('title').value || field('content').value || field('amount').value) && !confirm('現在の入力を置き換えますか？')))
                        return;
                    if (!edit && !confirm('この下書きを削除しますか？'))
                        return;
                    if (edit) {
                        form.reset();
                        for (const [key, value] of Object.entries(data)) {
                            if (key !== 'submission')
                                field(key).value = value;
                        }
                        fields();
                        field('title').focus();
                    }
                    drafts.splice(drafts.indexOf(data), 1);
                    draw();
                    void connect();
                };
                row.append(button);
            }
            el('rows').append(row);
        }
    }
    async function connect(retry = true) {
        if (busy)
            return;
        const current = ++generation;
        target = null;
        send.textContent = '接続を確認';
        el('money').hidden = el('sign').hidden = true;
        state.textContent = '接続後に登録先を確認してください。';
        if (!navigator.onLine || !drafts.length)
            return;
        try {
            const response = await fetch('/carbohydratepro/life/reconnect/', { cache: 'no-store', redirect: 'manual',
                credentials: 'same-origin', mode: 'same-origin', headers: { 'X-Life-Resume': '1' } });
            if (current !== generation)
                return;
            if (response.type === 'opaqueredirect' || response.status === 401) {
                el('sign').hidden = false;
                state.textContent = 'ログイン後にこのタブに戻ってください。';
                return;
            }
            if (!response.ok)
                throw Error();
            const info = await response.json();
            if (current !== generation)
                return;
            if (drafts.some(d => money(d.kind))) {
                el('money').hidden = false;
                for (const [id, options] of [['category', info.categories], ['payment', info.payments]]) {
                    el(id).replaceChildren(...options.map(([k, name]) => new Option(name, String(k))));
                }
                if (!info.categories.length || !info.payments.length) {
                    state.textContent = '先に別タブで家計簿のカテゴリと支払方法を設定してください。';
                    return;
                }
            }
            target = info;
            state.textContent = '登録先を確認してください。';
            send.textContent = info.name + ' に' + drafts.length + '件を登録';
        }
        catch (_a) {
            if (current !== generation)
                return;
            if (retry && navigator.onLine) {
                state.textContent = '接続を確認中…';
                window.setTimeout(() => { if (current === generation)
                    void connect(false); }, 800);
            }
            else
                state.textContent = '接続できません。下書きはこの画面に残っています。';
        }
    }
    send.onclick = async () => {
        if (busy)
            return;
        if (!target)
            return void connect();
        const info = target;
        busy = true;
        form.inert = pending.inert = true;
        state.textContent = '登録中…';
        try {
            while (drafts.length) {
                const data = drafts[0];
                if (!data)
                    break;
                const params = new URLSearchParams(Object.assign(Object.assign({}, data), { op: 'create', owner: info.owner, binding: info.binding }));
                if (money(data.kind)) {
                    for (const id of ['category', 'payment'])
                        params.set(id, el(id).value);
                }
                const response = await fetch('/carbohydratepro/life/action/', { method: 'POST', body: params, redirect: 'error',
                    mode: 'same-origin', headers: { 'X-CSRFToken': info.csrf } });
                if (!response.ok || !(await response.json()).saved)
                    throw Error();
                drafts.shift();
                draw();
            }
            if (!dirty())
                location.replace('/carbohydratepro/home/');
            else
                alert('下書きを登録しました。入力中の内容は残しています。');
        }
        catch (_a) {
            target = null;
            state.textContent = '未登録の下書きが残っています。接続と入力を確認してください。';
            send.textContent = '接続を確認';
        }
        finally {
            form.inert = pending.inert = busy = false;
        }
    };
    field('kind').onchange = fields;
    form.onsubmit = e => {
        e.preventDefault();
        if (busy || !field('title').value.trim())
            return;
        if (drafts.length >= 30)
            return alert('一度に登録できるのは30件です。');
        const data = { submission: crypto.randomUUID(), kind: field('kind').value, title: field('title').value };
        new FormData(form).forEach((v, k) => { data[k] = String(v); });
        drafts.push(data);
        form.reset();
        field('kind').value = data.kind;
        fields();
        draw();
        void connect();
        field('title').focus();
    };
    window.addEventListener('online', () => void connect());
    window.addEventListener('offline', () => void connect());
    window.addEventListener('focus', () => { if (!target)
        void connect(); });
    window.addEventListener('beforeunload', e => { if (dirty()) {
        e.preventDefault();
        e.returnValue = true;
    } });
    el('back').onclick = () => location.reload();
    fields();
})();
