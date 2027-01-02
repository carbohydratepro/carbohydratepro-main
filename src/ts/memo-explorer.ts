// 一覧を保ったまま、閲覧・編集と階層移動を行う。
let memoRefreshVersion = 0;
function memoHeaders(): Record<string, string> {
    const rows = document.querySelectorAll<HTMLElement>('[data-bulk-select-links] [data-stamp]');
    return { ...AppPage.headers(), 'X-Requested-With': 'XMLHttpRequest',
        'X-Memo-Rows': Array.from(rows, row => row.dataset.stamp).join(',') };
}

async function refreshMemoExplorer(url = location.href, navigate = false, updated?: Response): Promise<void> {
    const version = ++memoRefreshVersion;
    const response = updated ?? await fetch(url, {
        headers: { ...AppPage.headers(), 'X-Requested-With': 'XMLHttpRequest' },
        redirect: 'error', mode: 'same-origin',
    });
    const owner = document.getElementById('mainContent')?.dataset.owner;
    if (owner && response.headers.get('X-App-Owner') !== owner) throw new Error('owner');
    if (!response.ok || response.redirected) throw new Error('load');
    const parsed = new DOMParser().parseFromString(await response.text(), 'text/html');
    if (version !== memoRefreshVersion) return;
    const next = parsed.querySelector<HTMLElement>('[data-bulk-select-links]');
    const current = document.querySelector('[data-bulk-select-links]');
    if (!next || !current) throw new Error('load');
    for (const placeholder of next.querySelectorAll<HTMLElement>('template[data-existing]')) {
        const id = placeholder.dataset.existing;
        if (!id) throw new Error('Invalid memo reference');
        const row = current.querySelector<HTMLElement>('[data-item-id="' + CSS.escape(id) + '"]');
        if (!row) return refreshMemoExplorer(url, navigate);
        placeholder.replaceWith(row.cloneNode(true));
    }
    const active = document.activeElement;
    const label = active?.getAttribute('aria-label');
    const href = active?.getAttribute('href');
    current.replaceWith(next);
    if (active && current.contains(active)) {
        const replacement = Array.from(next.querySelectorAll<HTMLElement>('a, button, input')).find(el =>
            label ? el.getAttribute('aria-label') === label : href ? el.getAttribute('href') === href : el.textContent === active.textContent);
        replacement?.focus({ preventScroll: true });
    }
    if (navigate) history.pushState(null, '', url);
    document.dispatchEvent(new Event('memo:refreshed'));
}

async function openMemoDocument(url: string): Promise<void> {
    if (requireDemoLogin() || memoOpening) return;
    memoOpening = true;
    const opener = document.activeElement;
    try {
        const response = await fetch(url, {
            headers: { 'X-Requested-With': 'XMLHttpRequest' }, signal: AppPage.signal(),
        });
        if (!response.ok || response.redirected) throw new Error('load');
        const parsed = new DOMParser().parseFromString(await response.text(), 'text/html');
        const content = parsed.querySelector('.memo-explorer');
        const modal = document.getElementById('memoExplorerModal');
        const dialog = modal?.querySelector('.modal-dialog');
        if (!content || !modal || !dialog) throw new Error('load');
        // 編集フォームが同じモーダル枠を使った後も閲覧用の枠を復元する。
        dialog.innerHTML = '<div class="modal-content"><div class="modal-header"><h2 class="modal-title h5" id="memoExplorerTitle"></h2><button type="button" class="close" data-dismiss="modal" aria-label="閉じる">&times;</button></div><div class="modal-body"></div></div>';
        modal.setAttribute('aria-labelledby', 'memoExplorerTitle');
        const title = dialog.querySelector('.modal-title');
        const body = dialog.querySelector('.modal-body');
        if (!title || !body) throw new Error('load');
        title.textContent = content.querySelector('h1')?.textContent ?? 'メモ';
        content.querySelector('h1')?.remove();
        content.querySelector('nav')?.remove();
        content.querySelector('a.btn-link')?.remove();
        body.replaceChildren(...Array.from(content.children));
        setMarkdownMode(markdownEnabled);
        $(modal).one('hidden.bs.modal', () => {
            if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
        }).modal('show');
    } catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError') return;
        showToast('メモを読み込めませんでした。もう一度お試しください。', 'error');
    } finally { memoOpening = false; }
}

AppPage.init(['memo_list'], () => {
    memoRefreshVersion++;
    AppPage.signal().addEventListener('abort', () => { memoRefreshVersion++; });
    const main = document.getElementById('mainContent');
    if (!main) return;
    main.addEventListener('click', event => {
        if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>('[data-bulk-select-links] a') : null;
        if (!link) return;
        const url = new URL(link.href);
        if (url.pathname.includes('/memos/detail/')) {
            event.preventDefault();
            void openMemoDocument(url.href);
        } else if (url.pathname.includes('/memos/entries/') || url.pathname.includes('/memos/folders/new/')) {
            event.preventDefault();
            void openMemoEditor(url.href, '#editMemoModal');
        } else if (url.pathname === location.pathname) {
            event.preventDefault();
            void refreshMemoExplorer(url.href, true).catch(() => showToast('一覧を更新できませんでした。もう一度お試しください。', 'error'));
        }
    });
    main.addEventListener('submit', event => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement)) return;
        if (form.id === 'filterForm') {
            event.preventDefault();
            const url = new URL(location.href);
            url.search = serializeMemoForm(form);
            void refreshMemoExplorer(url.href, true).catch(() => showToast('一覧を更新できませんでした。', 'error'));
        }
        if (form.id !== 'deleteMemoForm') return;
        event.preventDefault();
        if (requireDemoLogin() || form.dataset.saving === 'true') return;
        form.dataset.saving = 'true';
        const preventClose = (e: JQuery.Event): void => { e.preventDefault(); };
        $('#deleteMemoModal').on('hide.bs.modal', preventClose);
        void fetch(AppPage.action(form.action), { method: 'POST', headers: memoHeaders(), body: new FormData(form) })
            .then(async response => {
                const updated = response.headers.get('X-App-Owner') === main.dataset.owner;
                if (!response.ok || response.redirected || (!updated && !(await response.json()).success)) throw new Error('delete');
                $('#deleteMemoModal').off('hide.bs.modal', preventClose).modal('hide');
                await refreshMemoExplorer(location.href, false, updated ? response : undefined);
                showMemoSuccess('メモを削除しました。ごみ箱から元に戻せます。');
            }).catch(() => showToast('削除結果を確認できませんでした。一覧を更新して確認してください。', 'error'))
            .then(() => {
                form.dataset.saving = 'false';
                $('#deleteMemoModal').off('hide.bs.modal', preventClose);
            });
    });
    window.addEventListener('popstate', () => {
        if (location.pathname !== '/carbohydratepro/memos/') return;
        void refreshMemoExplorer().catch(() => showToast('一覧を更新できませんでした。', 'error'));
    }, { signal: AppPage.signal() });
});
