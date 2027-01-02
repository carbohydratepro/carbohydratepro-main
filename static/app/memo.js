"use strict";
// メモ管理用JavaScript
// 一覧を更新しても残るメモの完了通知だけを置き換える。エラーや削除の取り消しには触れない。
let memoSuccessToast;
function showMemoSuccess(message) {
    memoSuccessToast === null || memoSuccessToast === void 0 ? void 0 : memoSuccessToast.remove();
    memoSuccessToast = showToast(message, 'success');
}
// メモの展開/折りたたみ
function toggleMemoExpand(memoId) {
    const preview = document.getElementById(`preview-${memoId}`);
    const fullContent = document.getElementById(`full-content-${memoId}`);
    const icon = document.getElementById(`icon-${memoId}`);
    if (!fullContent)
        return;
    if (fullContent.style.display === 'none') {
        renderMemoContent(fullContent);
        if (preview)
            preview.style.display = 'none';
        fullContent.style.display = 'block';
        if (icon)
            icon.classList.add('expanded');
    }
    else {
        if (preview)
            preview.style.display = 'block';
        fullContent.style.display = 'none';
        if (icon)
            icon.classList.remove('expanded');
    }
}
let markdownEnabled = false;
let memoMdRenderer = null;
function renderMemoContent(fullContentEl) {
    if (!fullContentEl)
        return;
    let raw = '';
    if (fullContentEl.dataset.rawId) {
        const source = document.getElementById(fullContentEl.dataset.rawId);
        raw = source ? source.value : '';
    }
    else if (fullContentEl.dataset.raw) {
        raw = decodeURIComponent(fullContentEl.dataset.raw);
    }
    if (markdownEnabled) {
        if (!memoMdRenderer) {
            if (window.markdownit) {
                memoMdRenderer = window.markdownit({ html: false, linkify: true, breaks: true });
            }
            else if (window.memoMarkdownRender) {
                memoMdRenderer = { render: window.memoMarkdownRender };
            }
        }
        if (memoMdRenderer)
            fullContentEl.innerHTML = memoMdRenderer.render(raw);
        else
            fullContentEl.textContent = raw;
    }
    else {
        fullContentEl.textContent = raw;
    }
}
function setMarkdownMode(enabled) {
    markdownEnabled = enabled;
    localStorage.setItem('memoMarkdownEnabled', enabled ? '1' : '0');
    const onBtn = document.getElementById('markdownToggleOn');
    const offBtn = document.getElementById('markdownToggleOff');
    if (onBtn && offBtn) {
        if (enabled) {
            onBtn.classList.add('btn-primary');
            onBtn.classList.remove('btn-outline-secondary');
            offBtn.classList.add('btn-outline-secondary');
            offBtn.classList.remove('btn-primary');
        }
        else {
            offBtn.classList.add('btn-primary');
            offBtn.classList.remove('btn-outline-secondary');
            onBtn.classList.add('btn-outline-secondary');
            onBtn.classList.remove('btn-primary');
        }
    }
    document.querySelectorAll('.memo-full-content').forEach(el => {
        if (el.style.display !== 'none') {
            renderMemoContent(el);
        }
    });
}
// お気に入りの切り替え
function toggleFavorite(memoId, button) {
    var _a;
    if (requireDemoLogin())
        return;
    if (!(button instanceof HTMLButtonElement) || button.disabled)
        return;
    const original = button.dataset.favorite === 'true';
    const paint = (favorite) => {
        button.setAttribute('aria-pressed', String(favorite));
        button.dataset.favorite = String(favorite);
        button.title = favorite ? 'お気に入り解除' : 'お気に入り';
        const icon = button.querySelector('i');
        if (icon)
            icon.className = favorite ? 'fas fa-star' : 'far fa-star';
    };
    button.disabled = true;
    paint(!original);
    void fetch('/carbohydratepro/memos/toggle-favorite/' + memoId + '/', {
        method: 'POST', redirect: 'error',
        headers: { 'X-CSRFToken': ((_a = document.querySelector('[name=csrfmiddlewaretoken]')) === null || _a === void 0 ? void 0 : _a.value) || '' },
        body: new URLSearchParams({ favorite: original ? '0' : '1' }),
    }).then(async (response) => {
        const data = await response.json();
        if (!response.ok || !data || typeof data !== 'object' || !('success' in data) || data.success !== true ||
            !('is_favorite' in data) || typeof data.is_favorite !== 'boolean')
            throw new Error('favorite');
        if (!button.isConnected)
            return;
        paint(data.is_favorite);
        showMemoSuccess(data.is_favorite ? 'お気に入りに追加しました。' : 'お気に入りを解除しました。');
        if (!data.is_favorite && new URL(location.href).searchParams.get('favorite') === 'true')
            void refreshMemoExplorer().catch(() => showToast('変更しました。一覧を更新できませんでした。', 'error'));
    }).catch(() => {
        if (!button.isConnected)
            return;
        paint(original);
        showToast('変更結果を確認できませんでした。表示を元に戻しました。', 'error');
    }).then(() => { button.disabled = false; });
}
// フォームデータをURLSearchParams形式に変換
function serializeMemoForm(form) {
    return textFormParams(form).toString();
}
// 試作: 共通の読み込み・保存状態と、入力を失わないエラー表示。
let memoOpening = false;
// Esc・背景・閉じるボタンをBootstrapの同じイベントで扱う。下書きは端末に保存しない。
function guardMemoChanges(modal, form) {
    const initial = serializeMemoForm(form);
    const changed = () => serializeMemoForm(form) !== initial;
    let confirming = false;
    const onLeave = (event) => {
        if (form.dataset.saving !== 'true' && !changed())
            return;
        event.preventDefault();
        event.returnValue = '';
    };
    const release = () => {
        $(modal).off('hide.bs.modal', onHide);
        window.removeEventListener('beforeunload', onLeave);
    };
    const onHide = (event) => {
        if (form.dataset.saving === 'true' || confirming) {
            event.preventDefault();
            return;
        }
        if (!changed())
            return;
        event.preventDefault();
        confirming = true;
        showConfirm({
            container: modal,
            message: '保存していない変更を破棄しますか？',
            cancelLabel: '編集を続ける',
            confirmLabel: '破棄する',
            danger: true,
            onCancel: () => { confirming = false; },
            onConfirm: () => {
                release();
                $(modal).modal('hide');
            },
        });
    };
    $(modal).on('hide.bs.modal', onHide).one('hidden.bs.modal', release);
    window.addEventListener('beforeunload', onLeave);
    return release;
}
async function openMemoEditor(url, modalId) {
    var _a, _b, _c, _d, _e, _f;
    if (requireDemoLogin())
        return;
    if (memoOpening)
        return;
    memoOpening = true;
    const active = document.activeElement;
    const opener = (_b = (_a = active === null || active === void 0 ? void 0 : active.closest('.memo-item-actions')) === null || _a === void 0 ? void 0 : _a.querySelector('[data-toggle="dropdown"]')) !== null && _b !== void 0 ? _b : active;
    try {
        const response = await fetch(url, {
            headers: { 'X-Requested-With': 'XMLHttpRequest' }, signal: AppPage.signal(),
        });
        if (!response.ok || response.redirected)
            throw new Error('load');
        const html = await response.text();
        const dialog = document.querySelector(modalId + ' .modal-dialog');
        if (!dialog)
            return;
        const parsed = new DOMParser().parseFromString(html, 'text/html');
        const pageForm = parsed.querySelector('form.card');
        if (pageForm) {
            const content = document.createElement('div');
            content.className = 'modal-content';
            const header = document.createElement('div');
            header.className = 'modal-header';
            const heading = document.createElement('h2');
            heading.className = 'modal-title h5';
            heading.textContent = (_d = (_c = parsed.querySelector('h1')) === null || _c === void 0 ? void 0 : _c.textContent) !== null && _d !== void 0 ? _d : 'メモ';
            header.append(heading);
            pageForm.action = url;
            pageForm.className = 'modal-body';
            pageForm.querySelectorAll('a').forEach(link => {
                const cancel = document.createElement('button');
                cancel.type = 'button';
                cancel.className = link.className;
                cancel.textContent = link.textContent;
                cancel.dataset.dismiss = 'modal';
                link.replaceWith(cancel);
            });
            content.append(header, pageForm);
            dialog.replaceChildren(content);
        }
        else
            dialog.innerHTML = html;
        const form = dialog.querySelector('form');
        if (!form)
            return;
        const title = dialog.querySelector('.modal-title');
        if (title)
            title.id = modalId.slice(1) + 'Label';
        const notice = document.createElement('div');
        notice.className = 'alert alert-danger d-none';
        notice.setAttribute('role', 'alert');
        ((_e = form.querySelector('.modal-body')) !== null && _e !== void 0 ? _e : form).prepend(notice);
        // A user may already be typing while the opening transition is running.
        let firstTarget = null;
        const rememberFocus = (event) => {
            if (event.target instanceof HTMLElement)
                firstTarget = event.target;
        };
        form.addEventListener('focusin', rememberFocus);
        $(modalId).one('shown.bs.modal', () => {
            var _a;
            form.removeEventListener('focusin', rememberFocus);
            if (form.contains(document.activeElement))
                return;
            (_a = (firstTarget !== null && firstTarget !== void 0 ? firstTarget : form.querySelector('[name="title"], [name="name"]'))) === null || _a === void 0 ? void 0 : _a.focus();
        });
        $(modalId).one('hidden.bs.modal', () => {
            var _a;
            if (opener instanceof HTMLElement && opener.isConnected)
                opener.focus();
            else
                (_a = document.querySelector('[data-bulk-toggle]')) === null || _a === void 0 ? void 0 : _a.focus({ preventScroll: true });
        });
        const connection = document.createElement('div');
        connection.setAttribute('role', 'status');
        connection.className = 'alert alert-warning';
        ((_f = form.querySelector('.modal-body')) !== null && _f !== void 0 ? _f : form).prepend(connection);
        const updateConnection = () => {
            connection.hidden = navigator.onLine;
            connection.textContent = navigator.onLine ? '' :
                'オフラインです。この画面で編集を続け、接続が戻ったら保存してください。';
        };
        updateConnection();
        window.addEventListener('offline', updateConnection);
        window.addEventListener('online', updateConnection);
        $(modalId).one('hidden.bs.modal', () => {
            window.removeEventListener('offline', updateConnection);
            window.removeEventListener('online', updateConnection);
        });
        const modal = dialog.closest('.modal');
        if (!modal)
            throw new Error('Missing memo modal');
        const release = guardMemoChanges(modal, form);
        $(modalId).modal('show');
        form.addEventListener('submit', async (event) => {
            var _a, _b, _c, _d;
            event.preventDefault();
            if (form.dataset.saving === 'true' || !navigator.onLine)
                return;
            form.dataset.saving = 'true';
            form.setAttribute('aria-busy', 'true');
            notice.classList.add('d-none');
            form.querySelectorAll('.memo-field-error').forEach(el => el.remove());
            form.querySelectorAll('[aria-invalid]').forEach(el => {
                el.removeAttribute('aria-invalid');
                el.removeAttribute('aria-describedby');
            });
            const submit = form.querySelector('[type="submit"]');
            const label = (_a = submit === null || submit === void 0 ? void 0 : submit.textContent) !== null && _a !== void 0 ? _a : '保存';
            // 長文の日本語をパーセントエンコードで3倍に膨らませない。
            const encoded = serializeMemoForm(form);
            const body = encoded.length > 2048 ? new FormData(form) : new URLSearchParams(encoded);
            // 保存中は閉じる・編集を止めて、結果と画面の食い違いを防ぐ。
            const controls = Array.from(dialog.querySelectorAll('input, button, select, textarea'));
            const enabled = controls.filter(el => !el.disabled);
            enabled.forEach(el => { el.disabled = true; });
            if (submit)
                submit.textContent = '保存中…';
            let saved = false;
            try {
                const list = document.querySelector('[data-bulk-select-links]');
                const response = await fetch(list ? AppPage.action(form.action) : form.action, {
                    method: 'POST',
                    headers: list ? memoHeaders() : { 'X-Requested-With': 'XMLHttpRequest' },
                    body,
                });
                if ((!response.ok && response.status !== 409) || response.redirected)
                    throw new Error('save');
                const updated = !!list && response.headers.get('X-App-Owner') === ((_b = document.getElementById('mainContent')) === null || _b === void 0 ? void 0 : _b.dataset.owner);
                const data = updated ? { success: true } : await response.json();
                if (data.success) {
                    saved = true;
                    release();
                    form.dataset.saving = 'false';
                    $(modalId).modal('hide');
                    if (document.querySelector('[data-bulk-select-links]')) {
                        await refreshMemoExplorer(location.href, false, updated ? response : undefined);
                        showMemoSuccess('変更を反映しました。');
                    }
                    else
                        location.reload();
                }
                else {
                    notice.textContent = '入力内容を確認してください。';
                    notice.classList.remove('d-none');
                    Object.entries((_c = data.errors) !== null && _c !== void 0 ? _c : {}).forEach(([name, errors]) => {
                        var _a;
                        const field = form.elements.namedItem(name);
                        if (!(field instanceof HTMLElement)) {
                            notice.textContent = errors.join(' ');
                            return;
                        }
                        const error = document.createElement('div');
                        error.className = 'memo-field-error text-danger small mt-1';
                        error.id = modalId.slice(1) + '-' + name + '-error';
                        error.textContent = errors.join(' ');
                        field.setAttribute('aria-invalid', 'true');
                        field.setAttribute('aria-describedby', error.id);
                        (_a = field.closest('.form-group')) === null || _a === void 0 ? void 0 : _a.append(error);
                    });
                }
            }
            catch (_e) {
                if (saved)
                    showToast('保存しましたが、一覧を更新できませんでした。再読み込みして確認してください。', 'error');
                else {
                    notice.textContent = '保存結果を確認できませんでした。入力内容は残しています。再送前に別タブの一覧で保存済みか確認してください。';
                    notice.classList.remove('d-none');
                }
            }
            finally {
                if (!saved) {
                    form.dataset.saving = 'false';
                    form.removeAttribute('aria-busy');
                    enabled.forEach(el => { el.disabled = false; });
                    if (submit)
                        submit.textContent = label;
                    (_d = form.querySelector('[aria-invalid="true"]')) === null || _d === void 0 ? void 0 : _d.focus();
                }
            }
        });
    }
    catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError')
            return;
        if (!(error instanceof Error && error.message === 'demo'))
            showToast('メモを読み込めませんでした。もう一度お試しください。', 'error');
    }
    finally {
        memoOpening = false;
    }
}
async function openEditMemoModal(memoId) {
    if ($('#memoExplorerModal').hasClass('show')) {
        $('#memoExplorerModal').one('hidden.bs.modal', () => { void openEditMemoModal(memoId); });
        $('#memoExplorerModal').modal('hide');
        return;
    }
    await openMemoEditor('/carbohydratepro/memos/edit/' + memoId + '/', '#editMemoModal');
}
async function openCreateMemoModal() {
    const folder = new URLSearchParams(location.search).get('folder');
    await openMemoEditor('/carbohydratepro/memos/create/' + (folder ? '?folder=' + encodeURIComponent(folder) : ''), '#createMemoModal');
}
// フィルター関連のイベント処理
function initializeMemoFilters() {
    const filterForm = document.getElementById('filterForm');
    if (filterForm) {
        filterForm.addEventListener('submit', (e) => {
            e.preventDefault();
            filterForm.submit();
        });
    }
    const memoTypeFilter = document.getElementById('memo_type_filter');
    memoTypeFilter === null || memoTypeFilter === void 0 ? void 0 : memoTypeFilter.addEventListener('change', () => {
        var _a;
        (_a = document.getElementById('filterForm')) === null || _a === void 0 ? void 0 : _a.submit();
    });
    const favoriteFilter = document.getElementById('favorite_filter');
    favoriteFilter === null || favoriteFilter === void 0 ? void 0 : favoriteFilter.addEventListener('change', () => {
        var _a;
        (_a = document.getElementById('filterForm')) === null || _a === void 0 ? void 0 : _a.submit();
    });
    const searchInput = document.getElementById('search');
    searchInput === null || searchInput === void 0 ? void 0 : searchInput.addEventListener('keypress', (e) => {
        var _a;
        if (e.key === 'Enter') {
            e.preventDefault();
            (_a = document.getElementById('filterForm')) === null || _a === void 0 ? void 0 : _a.submit();
        }
    });
}
function initMemoDoubleClick() {
    document.querySelectorAll('.memo-card[data-item-id]').forEach(card => {
        var _a;
        const memoId = (_a = card.dataset['itemId']) !== null && _a !== void 0 ? _a : '';
        if (!memoId)
            return;
        let lastTapTime = 0;
        let suppressClick = false;
        let clickCount = 0;
        let clickTimer = null;
        card.addEventListener('touchend', (e) => {
            const el = e.target;
            if (isInteractiveTarget(el) || !!el.closest('.memo-preview') || card.classList.contains('delete-pending'))
                return;
            const now = Date.now();
            if (now - lastTapTime < 400) {
                e.preventDefault();
                suppressClick = true;
                lastTapTime = 0;
                openEditMemoModal(memoId);
            }
            else {
                lastTapTime = now;
            }
        }, { passive: false });
        card.addEventListener('click', (e) => {
            if (suppressClick) {
                suppressClick = false;
                return;
            }
            const el = e.target;
            if (isInteractiveTarget(el) || !!el.closest('.memo-preview') || card.classList.contains('delete-pending'))
                return;
            clickCount++;
            if (clickCount === 1) {
                clickTimer = setTimeout(() => { clickCount = 0; }, 400);
            }
            else if (clickCount >= 2) {
                if (clickTimer !== null)
                    clearTimeout(clickTimer);
                clickCount = 0;
                openEditMemoModal(memoId);
            }
        });
    });
}
// ページ読み込み時にフィルターを初期化
AppPage.init(['memo_list'], () => {
    var _a;
    document.querySelectorAll('[data-memo-notice]').forEach(notice => {
        var _a;
        const message = (_a = notice.textContent) !== null && _a !== void 0 ? _a : '';
        if (notice.dataset.noticeType === 'error')
            showToast(message, 'error');
        else
            showMemoSuccess(message);
        notice.remove();
    });
    if (sessionStorage.getItem('memoSavedNotice') === '1') {
        sessionStorage.removeItem('memoSavedNotice');
        showMemoSuccess('メモを保存しました。');
    }
    (_a = document.getElementById('mainContent')) === null || _a === void 0 ? void 0 : _a.addEventListener('click', event => {
        var _a, _b;
        const target = event.target instanceof Element ? event.target.closest('[data-memo-delete-url]') : null;
        if (!target)
            return;
        const form = document.getElementById('deleteMemoForm');
        if (form instanceof HTMLFormElement)
            form.action = (_a = target.dataset.memoDeleteUrl) !== null && _a !== void 0 ? _a : '';
        const name = document.getElementById('deleteMemoName');
        if (name)
            name.textContent = (_b = target.dataset.memoTitle) !== null && _b !== void 0 ? _b : '';
    });
    if (!document.querySelector('[data-bulk-select-links]'))
        initializeMemoFilters();
    const saved = localStorage.getItem('memoMarkdownEnabled');
    setMarkdownMode(saved === '1');
    if (!document.querySelector('[data-bulk-select-links]'))
        initLongPressDelete();
    initMemoDoubleClick();
});
