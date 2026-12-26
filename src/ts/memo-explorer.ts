// 一覧を保ったまま、閲覧・編集と階層移動を行う。
let memoRefreshVersion = 0;
async function refreshMemoExplorer(url = location.href, navigate = false): Promise<void> {
    const version = ++memoRefreshVersion;
    const response = await fetch(url, { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
    if (!response.ok || response.redirected) throw new Error('load');
    const parsed = new DOMParser().parseFromString(await response.text(), 'text/html');
    if (version !== memoRefreshVersion) return;
    const next = parsed.querySelector<HTMLElement>('[data-bulk-select-links]');
    const current = document.querySelector('[data-bulk-select-links]');
    if (!next || !current) throw new Error('load');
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
        const response = await fetch(url, { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
        if (!response.ok || response.redirected) throw new Error('load');
        const parsed = new DOMParser().parseFromString(await response.text(), 'text/html');
        const content = parsed.querySelector('.memo-explorer');
        const modal = document.getElementById('memoExplorerModal');
        if (!content || !modal) throw new Error('load');
        // 編集フォームが同じモーダル枠を使った後も閲覧用の枠を復元する。
        modal.querySelector('.modal-dialog')!.innerHTML = '<div class="modal-content"><div class="modal-header"><h2 class="modal-title h5" id="memoExplorerTitle"></h2><button type="button" class="close" data-dismiss="modal" aria-label="閉じる">&times;</button></div><div class="modal-body"></div></div>';
        modal.setAttribute('aria-labelledby', 'memoExplorerTitle');
        modal.querySelector('.modal-title')!.textContent = content.querySelector('h1')?.textContent ?? 'メモ';
        content.querySelector('h1')?.remove();
        content.querySelector('nav')?.remove();
        content.querySelector('a.btn-link')?.remove();
        modal.querySelector('.modal-body')!.replaceChildren(...Array.from(content.children));
        setMarkdownMode(markdownEnabled);
        $(modal).one('hidden.bs.modal', () => {
            if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
        }).modal('show');
    } catch {
        showToast('メモを読み込めませんでした。もう一度お試しください。', 'error');
    } finally { memoOpening = false; }
}

document.addEventListener('DOMContentLoaded', () => {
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
        void fetch(form.action, { method: 'POST', headers: { 'X-Requested-With': 'XMLHttpRequest' }, body: new FormData(form) })
            .then(async response => {
                if (!response.ok || response.redirected || !(await response.json()).success) throw new Error('delete');
                $('#deleteMemoModal').off('hide.bs.modal', preventClose).modal('hide');
                await refreshMemoExplorer();
                showMemoSuccess('メモを削除しました。ごみ箱から元に戻せます。');
            }).catch(() => showToast('削除結果を確認できませんでした。一覧を更新して確認してください。', 'error'))
            .then(() => {
                form.dataset.saving = 'false';
                $('#deleteMemoModal').off('hide.bs.modal', preventClose);
            });
    });
    window.addEventListener('popstate', () => {
        void refreshMemoExplorer().catch(() => showToast('一覧を更新できませんでした。', 'error'));
    });
});
