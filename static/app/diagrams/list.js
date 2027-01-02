"use strict";
var Workspace;
(function (Workspace) {
    const cards = Array.from(Workspace.root.querySelectorAll('.ws-card'));
    const search = Workspace.field('search');
    search.oninput = () => {
        const s = search.value.trim().toLowerCase();
        cards.forEach((c) => { var _a, _b; return (c.hidden = !((_b = (_a = c.querySelector('a')) === null || _a === void 0 ? void 0 : _a.textContent) !== null && _b !== void 0 ? _b : '').toLowerCase().includes(s)); });
        Workspace.el('empty').hidden = cards.some((c) => !c.hidden);
    };
    const ui = Workspace.dialog('confirm'), name = Workspace.field('name'), apply = Workspace.field('apply');
    const input = Workspace.field('file');
    let busy = false;
    async function run(action) {
        if (busy)
            return;
        busy = true;
        apply.disabled = true;
        if (input)
            input.disabled = true;
        Workspace.el('list-error').textContent = '';
        Workspace.el('confirm-error').textContent = '';
        try {
            await action();
        }
        catch (e) {
            Workspace.el(ui.open ? 'confirm-error' : 'list-error').textContent = Workspace.message(e);
        }
        finally {
            busy = false;
            apply.disabled = false;
            if (input)
                input.disabled = false;
        }
    }
    function confirmAction(title, info, action, go) {
        Workspace.el('confirm-error').textContent = '';
        Workspace.el('action').textContent = title;
        Workspace.el('info').textContent = info;
        apply.textContent = action;
        apply.classList.toggle('ws-danger', action === '削除');
        ui.onsubmit = (e) => {
            e.preventDefault();
            void run(go);
        };
        ui.showModal();
    }
    cards.forEach((c) => {
        c.querySelectorAll('button').forEach((btn) => (btn.onclick = () => {
            var _a, _b;
            const link = c.querySelector('a');
            const op = btn.dataset.op;
            if (!link || (op !== 'rename' && op !== 'duplicate' && op !== 'delete'))
                return;
            const title = (_a = link.textContent) !== null && _a !== void 0 ? _a : '';
            name.value = title;
            name.disabled = name.hidden = op !== 'rename';
            Workspace.el('preview').hidden = true;
            confirmAction((_b = btn.textContent) !== null && _b !== void 0 ? _b : '', op === 'rename'
                ? '図の名前を入力してください。'
                : '「' +
                    title +
                    '」' +
                    (op === 'delete' ? 'をごみ箱へ移動します。' : 'のコピーを作成します。'), op === 'delete' ? '削除' : op === 'rename' ? '変更' : '複製', async () => {
                const r = await Workspace.request(link.href + op + '/', JSON.stringify(op === 'rename' ? { title: name.value.trim() } : {}), Number(c.dataset.revision), op === 'delete' ? 'delete' : 'save');
                if (op === 'duplicate' && 'url' in r)
                    location.assign(r.url);
                else
                    location.reload();
            });
            if (!name.hidden)
                name.select();
        }));
    });
    Workspace.el('cancel').onclick = () => {
        if (!busy)
            ui.close();
    };
    ui.oncancel = (e) => {
        if (busy)
            e.preventDefault();
    };
    ui.onclose = () => {
        ui.onsubmit = null;
        Workspace.el('preview').width = 720;
    };
    if (input)
        Workspace.el('import').onclick = () => input.click();
    if (input)
        input.onchange = () => void run(async () => {
            var _a;
            const file = (_a = input.files) === null || _a === void 0 ? void 0 : _a[0];
            input.value = '';
            if (!file)
                return;
            if (!file.name.toLowerCase().endsWith('.workspace.json') || !file.size || file.size > Workspace.maxBytes)
                throw new Workspace.Failure(400, '1 MiB以内の .workspace.json ファイルを選んでください。');
            let raw;
            try {
                raw = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(await file.arrayBuffer());
                if (!raw.trim().startsWith('{') || /[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(raw))
                    throw Error();
            }
            catch (_b) {
                throw new Workspace.Failure(400, 'UTF-8のWorkspaceファイルを指定してください。');
            }
            // 未検証の入力をブラウザーで解析しない。確認時も同じ原文を再検査する。
            const doc = (await Workspace.request(Workspace.base + 'import/', raw, undefined, 'preview')).preview;
            name.hidden = name.disabled = true;
            Workspace.el('preview').hidden = false;
            Workspace.preview(Workspace.el('preview'), doc);
            confirmAction('読み込みの確認', doc.title + ' ・ ' + doc.items.length + '要素', '新しい図として読み込む', async () => {
                const r = await Workspace.request(Workspace.base + 'import/confirm/', raw);
                location.assign(r.url);
            });
        });
})(Workspace || (Workspace = {}));
