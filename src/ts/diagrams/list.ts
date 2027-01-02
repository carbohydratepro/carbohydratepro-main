namespace Workspace {
    const cards = Array.from(root.querySelectorAll<HTMLElement>('.ws-card'));
    const search = field('search');
    search.oninput = () => {
        const s = search.value.trim().toLowerCase();
        cards.forEach((c) => (c.hidden = !(c.querySelector('a')?.textContent ?? '').toLowerCase().includes(s)));
        el('empty').hidden = cards.some((c) => !c.hidden);
    };
    const ui = dialog('confirm'),
        name = field('name'),
        apply = field('apply');
    const input = field('file');
    let busy = false;
    async function run(action: () => Promise<void>): Promise<void> {
        if (busy) return;
        busy = true;
        apply.disabled = true;
        if (input) input.disabled = true;
        el('list-error').textContent = '';
        el('confirm-error').textContent = '';
        try {
            await action();
        } catch (e) {
            el(ui.open ? 'confirm-error' : 'list-error').textContent = message(e);
        } finally {
            busy = false;
            apply.disabled = false;
            if (input) input.disabled = false;
        }
    }
    function confirmAction(title: string, info: string, action: string, go: () => Promise<void>): void {
        el('confirm-error').textContent = '';
        el('action').textContent = title;
        el('info').textContent = info;
        apply.textContent = action;
        apply.classList.toggle('ws-danger', action === '削除');
        ui.onsubmit = (e) => {
            e.preventDefault();
            void run(go);
        };
        ui.showModal();
    }
    cards.forEach((c) => {
        c.querySelectorAll('button').forEach(
            (btn) =>
                (btn.onclick = () => {
                    const link = c.querySelector('a');
                    const op = btn.dataset.op;
                    if (!link || (op !== 'rename' && op !== 'duplicate' && op !== 'delete')) return;
                    const title = link.textContent ?? '';
                    name.value = title;
                    name.disabled = name.hidden = op !== 'rename';
                    el('preview').hidden = true;
                    confirmAction(
                        btn.textContent ?? '',
                        op === 'rename'
                            ? '図の名前を入力してください。'
                            : '「' +
                                  title +
                                  '」' +
                                  (op === 'delete' ? 'をごみ箱へ移動します。' : 'のコピーを作成します。'),
                        op === 'delete' ? '削除' : op === 'rename' ? '変更' : '複製',
                        async () => {
                            const r = await request(
                                link.href + op + '/',
                                JSON.stringify(op === 'rename' ? { title: name.value.trim() } : {}),
                                Number(c.dataset.revision),
                                op === 'delete' ? 'delete' : 'save',
                            );
                            if (op === 'duplicate' && 'url' in r) location.assign(r.url);
                            else location.reload();
                        },
                    );
                    if (!name.hidden) name.select();
                }),
        );
    });
    el('cancel').onclick = () => {
        if (!busy) ui.close();
    };
    ui.oncancel = (e) => {
        if (busy) e.preventDefault();
    };
    ui.onclose = () => {
        ui.onsubmit = null;
        el<HTMLCanvasElement>('preview').width = 720;
    };
    if (input) el('import').onclick = () => input.click();
    if (input)
        input.onchange = () =>
            void run(async () => {
                const file = input.files?.[0];
                input.value = '';
                if (!file) return;
                if (!file.name.toLowerCase().endsWith('.workspace.json') || !file.size || file.size > maxBytes)
                    throw new Failure(400, '1 MiB以内の .workspace.json ファイルを選んでください。');
                let raw: string;
                try {
                    raw = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(
                        await file.arrayBuffer(),
                    );
                    if (!raw.trim().startsWith('{') || /[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(raw)) throw Error();
                } catch {
                    throw new Failure(400, 'UTF-8のWorkspaceファイルを指定してください。');
                }
                // 未検証の入力をブラウザーで解析しない。確認時も同じ原文を再検査する。
                const doc = (await request(base + 'import/', raw, undefined, 'preview')).preview;
                name.hidden = name.disabled = true;
                el('preview').hidden = false;
                preview(el('preview'), doc);
                confirmAction(
                    '読み込みの確認',
                    doc.title + ' ・ ' + doc.items.length + '要素',
                    '新しい図として読み込む',
                    async () => {
                        const r = await request(base + 'import/confirm/', raw);
                        location.assign(r.url);
                    },
                );
            });
}
