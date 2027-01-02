"use strict";
// 同じアカウントの一覧間だけを対象とする。HTML・履歴に個人データのスナップショットを残さない。
var AppPage;
(function (AppPage) {
    var _a;
    const paths = {
        'home/': 'dashboard', 'tasks/': 'task_list', 'tasks/board/': 'temp_task_board',
        'shopping/': 'shopping_list', 'expenses/': 'expenses_list', 'memos/': 'memo_list',
        'habits/': 'habit_dashboard',
    };
    // 初回表示と一覧の差し替えで同じ検証を通す。任意のCSS文字列は受け付けない。
    function applyAppearance(root) {
        const hex = /^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/i;
        root.querySelectorAll('[data-ui-color], [data-ui-width], [data-ui-left]').forEach(el => {
            const { uiColor, uiEdge, uiWidth, uiLeft } = el.dataset;
            if (uiColor && hex.test(uiColor))
                el.style.backgroundColor = uiColor;
            if (uiEdge && hex.test(uiEdge))
                el.style.setProperty('--ui-edge', uiEdge);
            for (const [property, value] of [['width', uiWidth], ['left', uiLeft]]) {
                if (value && /^\d+(?:\.\d+)?$/.test(value) && Number(value) <= 100)
                    el.style[property] = value + '%';
            }
        });
    }
    applyAppearance(document);
    function main() {
        const element = document.getElementById('mainContent');
        if (!element)
            throw new Error('Missing main content');
        return element;
    }
    const owner = (_a = document.getElementById('mainContent')) === null || _a === void 0 ? void 0 : _a.dataset.owner;
    const pendingScripts = new Map();
    const scripts = new Set(Array.from(document.scripts, el => el.src).filter(Boolean));
    const hooks = [];
    let lifetime = new AbortController();
    let loading;
    let writing = false;
    let invalid = false;
    let canLeave = () => true;
    function guard(test) { canLeave = test; }
    AppPage.guard = guard;
    function signal() { return lifetime.signal; }
    AppPage.signal = signal;
    function init(screens, start) {
        hooks.push({ screens, start });
        // 通常のページ読み込みでは従来通り、そのページで読み込んだものだけ起動する。
        if (document.readyState !== 'complete' && !mounted)
            document.addEventListener('DOMContentLoaded', start, { once: true });
    }
    AppPage.init = init;
    let mounted = false;
    document.addEventListener('DOMContentLoaded', () => { mounted = true; }, { once: true });
    function target(url) {
        if (url.origin !== location.origin || !url.pathname.startsWith('/carbohydratepro/'))
            return;
        return paths[url.pathname.slice('/carbohydratepro/'.length)];
    }
    function headers() {
        return owner ? { 'X-App-View': '1', 'X-App-Owner': owner } : {};
    }
    AppPage.headers = headers;
    function action(path) {
        const url = new URL(path, location.href);
        if (url.origin !== location.origin)
            throw new Error('Invalid action');
        url.search = location.search;
        return url.href;
    }
    AppPage.action = action;
    const styleAnchor = document.querySelector('link[href*="/app/ui-components."]');
    async function assets(doc) {
        const styles = Array.from(doc.querySelectorAll('link[data-screen-style]'));
        const css = styles.map(link => { var _a; return new URL((_a = link.getAttribute('href')) !== null && _a !== void 0 ? _a : '', location.href); });
        const js = Array.from(doc.querySelectorAll('script[src]'), tag => { var _a; return new URL((_a = tag.getAttribute('src')) !== null && _a !== void 0 ? _a : '', location.href); });
        for (const url of css.concat(js)) {
            if (url.origin !== location.origin || url.search || url.hash ||
                !/^\/static\/app\/(?:vendor\/chart\.umd|dashboard|task|shopping|memo|memo-explorer|memo-directory|markdown-lite|bulk_delete|transaction|temp_task|habit|modal|habit-dashboard)\.[a-f0-9]{12}\.(?:js|css)$/.test(url.pathname))
                throw new Error('Unexpected asset');
        }
        const cssReady = css.map(url => new Promise((resolve, reject) => {
            const existing = Array.from(document.querySelectorAll('link[data-screen-style]'))
                .find(link => link.href === url.href);
            if (existing === null || existing === void 0 ? void 0 : existing.sheet) {
                resolve();
                return;
            }
            const link = existing !== null && existing !== void 0 ? existing : document.createElement('link');
            link.addEventListener('load', () => resolve(), { once: true });
            link.addEventListener('error', () => { link.remove(); reject(new Error('CSS')); }, { once: true });
            if (!existing) {
                link.rel = 'stylesheet';
                link.media = 'not all';
                link.dataset.screenStyle = '';
                link.href = url.href;
                document.head.insertBefore(link, styleAnchor);
            }
        }));
        const jsReady = js.map(url => {
            const pending = pendingScripts.get(url.href);
            if (pending)
                return pending;
            if (scripts.has(url.href))
                return Promise.resolve();
            const promise = new Promise((resolve, reject) => {
                const tag = document.createElement('script');
                tag.async = false;
                tag.src = url.href;
                tag.onload = () => {
                    pendingScripts.delete(url.href);
                    scripts.add(url.href);
                    resolve();
                };
                tag.onerror = () => {
                    pendingScripts.delete(url.href);
                    tag.remove();
                    reject(new Error('JS'));
                };
                document.head.appendChild(tag);
            });
            pendingScripts.set(url.href, promise);
            return promise;
        });
        await Promise.all([...cssReady, ...jsReady]);
        return css.map(url => url.href);
    }
    function blocked() {
        return !canLeave() || !!document.querySelector('.modal.show, .modal-backdrop, dialog[open], .app-confirm-overlay, .bulk-mode-active, .app-toast-undo, [data-saving="true"]');
    }
    async function show(response, url, navigate, token, restore = false) {
        const screen = target(url);
        if (invalid || !owner || !screen || !response.ok || response.redirected ||
            response.headers.get('X-App-Owner') !== owner)
            throw new Error('Session changed');
        const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
        const next = doc.getElementById('mainContent');
        if (!next || next.dataset.screen !== screen || next.dataset.owner !== owner)
            throw new Error('Invalid panel');
        if (token === null || token === void 0 ? void 0 : token.aborted)
            return;
        const css = await assets(doc);
        if ((token === null || token === void 0 ? void 0 : token.aborted) || invalid)
            return;
        if (navigate && blocked()) {
            if (restore)
                location.reload();
            return;
        }
        next.querySelectorAll('script:not([type="application/json"])').forEach(node => node.remove());
        lifetime.abort();
        lifetime = new AbortController();
        canLeave = () => true;
        document.querySelectorAll('link[data-screen-style]').forEach(link => {
            link.media = css.includes(link.href) ? 'all' : 'not all';
        });
        document.querySelectorAll('.bulk-action-bar, #messageDialog').forEach(bar => bar.remove());
        document.body.classList.remove('bulk-mode-active');
        const panel = document.importNode(next, true);
        applyAppearance(panel);
        main().replaceWith(panel);
        document.title = doc.title;
        if (navigate && !restore)
            history.pushState(null, '', url);
        document.querySelectorAll('.side-link, .app-bottomnav a').forEach(link => {
            const current = link.pathname === url.pathname;
            if (!link.classList.contains('dropdown-item'))
                link.classList.toggle('active', current);
            if (current)
                link.setAttribute('aria-current', 'page');
            else
                link.removeAttribute('aria-current');
        });
        hooks.filter(hook => hook.screens.includes(screen)).forEach(hook => hook.start());
        if (navigate) {
            window.scrollTo(0, 0);
            panel.focus({ preventScroll: true });
        }
    }
    // Refresh without changing browser history, focus or the current filters.
    async function refreshList() {
        const url = new URL(location.href);
        if (!target(url) || !owner || invalid)
            return;
        if (blocked() || writing || main().hasAttribute('aria-busy')) {
            showToast('一覧を開き直すと最新の内容を確認できます。', 'info');
            return;
        }
        const before = main();
        const controller = new AbortController();
        loading === null || loading === void 0 ? void 0 : loading.abort();
        loading = controller;
        const cancel = () => controller.abort();
        before.addEventListener('input', cancel, { once: true });
        try {
            const extra = headers();
            if (target(url) === 'temp_task_board') {
                const id = localStorage.getItem('tempTaskCurrentSetId');
                if (id && /^\d{1,18}$/.test(id))
                    extra['X-Task-Set'] = id;
            }
            const res = await fetch(url.href, { headers: extra, cache: 'no-store', signal: controller.signal, mode: 'same-origin', redirect: 'manual' });
            if (controller.signal.aborted || main() !== before || location.href !== url.href || blocked() || writing)
                return;
            await show(res, url, false, controller.signal);
        }
        catch (_a) {
            if (!controller.signal.aborted && !invalid)
                showToast('保存済みです。一覧を再読み込みしてください。', 'info');
        }
        finally {
            before.removeEventListener('input', cancel);
            if (loading === controller)
                loading = undefined;
        }
    }
    AppPage.refreshList = refreshList;
    function go(url, restore = false) {
        if (writing)
            return;
        if (!owner || !target(url) || blocked() || invalid) {
            location.assign(url.href);
            return;
        }
        loading === null || loading === void 0 ? void 0 : loading.abort();
        const attempt = new AbortController();
        loading = attempt;
        const extra = headers();
        const previous = main();
        previous.setAttribute('aria-busy', 'true');
        if (target(url) === 'temp_task_board') {
            let setId = null;
            try {
                setId = localStorage.getItem('tempTaskCurrentSetId');
            }
            catch ( /* 先頭のセットを使う */_a) { /* 先頭のセットを使う */ }
            if (setId && /^\d{1,18}$/.test(setId))
                extra['X-Task-Set'] = setId;
        }
        void (async () => {
            try {
                const res = await fetch(url.href, { headers: extra, signal: attempt.signal, cache: 'no-store', mode: 'same-origin', redirect: 'manual' });
                if (res.status >= 500 && !restore && !attempt.signal.aborted) {
                    showToast('画面を取得できませんでした。もう一度お試しください。', 'error');
                    return;
                }
                await show(res, url, true, attempt.signal, restore);
            }
            catch (_a) {
                if (attempt.signal.aborted || invalid)
                    return;
                if (restore)
                    location.reload();
                else if (navigator.onLine)
                    location.assign(url.href);
                else
                    showToast('オフラインです。接続後にもう一度お試しください。', 'error');
            }
            finally {
                if (loading === attempt) {
                    previous.removeAttribute('aria-busy');
                    loading = undefined;
                }
            }
        })();
    }
    AppPage.go = go;
    function validErrors(value) {
        return !!value && typeof value === 'object' && !Array.isArray(value) &&
            Object.values(value).every(messages => Array.isArray(messages) && messages.every(msg => typeof msg === 'string'));
    }
    async function save(path, body, modal = '', errors, deletion = false) {
        var _a, _b, _c;
        if (writing || invalid || !owner)
            return;
        loading === null || loading === void 0 ? void 0 : loading.abort();
        writing = true;
        const root = modal ? document.querySelector(modal) : null;
        const prevent = (event) => event.preventDefault();
        const controls = Array.from((_a = root === null || root === void 0 ? void 0 : root.querySelectorAll('input:enabled,select:enabled,textarea:enabled,button:enabled')) !== null && _a !== void 0 ? _a : []);
        const unlock = () => {
            if (root)
                $(root).off('hide.bs.modal', prevent);
            controls.forEach(el => { el.disabled = false; });
        };
        if (root)
            $(root).on('hide.bs.modal', prevent);
        controls.forEach(el => { el.disabled = true; });
        let saved = false;
        try {
            const res = await fetch(action(path), {
                method: 'POST', body, mode: 'same-origin', redirect: 'error',
                headers: Object.assign(Object.assign({}, headers()), { 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': ((_b = document.querySelector('[name=csrfmiddlewaretoken]')) === null || _b === void 0 ? void 0 : _b.value) || getCookie('csrftoken') || '' }),
            });
            if (!res.ok)
                throw new Error('Save');
            const json = (_c = res.headers.get('content-type')) === null || _c === void 0 ? void 0 : _c.includes('application/json');
            if (json) {
                const result = await res.json();
                if (!result || typeof result !== 'object' || !('success' in result) || typeof result.success !== 'boolean') {
                    throw new Error('Unexpected response');
                }
                if (!result.success) {
                    if (errors && 'errors' in result && validErrors(result.errors))
                        errors(result.errors);
                    else
                        showToast('入力内容を確認してください。', 'error');
                    return;
                }
            }
            else if (res.headers.get('X-App-Owner') !== owner)
                throw new Error('Unexpected response');
            saved = true;
            unlock();
            if (root) {
                root.classList.remove('fade');
                $(root).modal('hide');
            }
            if (json) {
                // 旧形式の成功応答が返った場合も更新処理は再実行しない。
                location.replace(location.href);
                return;
            }
            await show(res, new URL(location.href), false);
            showToast(deletion ? '削除しました。ごみ箱から元に戻せます。' : '保存しました。', 'success');
        }
        catch (_d) {
            showToast(saved ? '保存済みです。画面を再読み込みして確認してください。'
                : '更新結果を確認できませんでした。再送前に一覧を確認してください。', 'error');
        }
        finally {
            unlock();
            writing = false;
        }
    }
    AppPage.save = save;
    if (owner) {
        // 別アカウントのヘッダーと取得済みの一覧を組み合わせない。
        if ('BroadcastChannel' in window) {
            const channel = new BroadcastChannel('workspace-session');
            channel.onmessage = () => {
                invalid = true;
                loading === null || loading === void 0 ? void 0 : loading.abort();
                document.body.hidden = true;
                location.replace(location.href);
            };
        }
        window.addEventListener('pageshow', event => {
            if (event.persisted)
                location.reload();
        });
        // 同一文書内の戻る操作でも権限と内容を取得し直す。
        window.addEventListener('popstate', () => {
            loading === null || loading === void 0 ? void 0 : loading.abort();
            const url = new URL(location.href);
            if (main().dataset.screen === 'memo_list' && target(url) === 'memo_list')
                return;
            if (blocked() || writing || !target(url))
                location.reload();
            else
                go(url, true);
        });
        document.addEventListener('click', e => {
            if (e.defaultPrevented || e.button || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey)
                return;
            const a = e.target instanceof Element ? e.target.closest('a[href]') : null;
            if (!a || a.target || a.download || a.hasAttribute('data-toggle') || a.hasAttribute('download'))
                return;
            const url = new URL(a.href);
            if (url.hash || !target(url))
                return;
            if (writing) {
                e.preventDefault();
                return;
            }
            if (blocked())
                return;
            if (!a.closest('.app-sidebar,.app-bottomnav,.app-topbar,#mainContent'))
                return;
            e.preventDefault();
            go(url);
        });
        document.addEventListener('submit', e => {
            const form = e.target;
            if (e.defaultPrevented || !(form instanceof HTMLFormElement) || form.method !== 'get' ||
                !main().contains(form) || form.target || blocked() || writing)
                return;
            const url = new URL(form.action);
            if (!target(url))
                return;
            e.preventDefault();
            url.search = textFormParams(form).toString();
            go(url);
        });
    }
})(AppPage || (AppPage = {}));
