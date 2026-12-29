// 画面遷移時のスケルトンスクリーン（全ページ共通で読み込む）
// 速い遷移ではちらつかせず、待ち時間がある場合だけ表示する。
(() => {
    // 遷移が発生しなかった場合の保険（JSエラー等でナビゲーションが中断したとき用）
    const SKELETON_TIMEOUT_MS = 10000;
    const SKELETON_DELAY_MS = 180;

    let overlay: HTMLDivElement | null = null;
    let hideTimer: number | undefined;
    let showTimer: number | undefined;

    const buildOverlay = (): HTMLDivElement => {
        const el = document.createElement('div');
        el.className = 'skeleton-overlay';
        el.setAttribute('aria-hidden', 'true');
        el.innerHTML = [
            '<div class="skeleton-page">',
            '  <div class="sk sk-title"></div>',
            '  <div class="sk sk-block"></div>',
            '  <div class="sk-grid">',
            '    <div class="sk sk-card"></div>',
            '    <div class="sk sk-card"></div>',
            '    <div class="sk sk-card"></div>',
            '    <div class="sk sk-card"></div>',
            '  </div>',
            '</div>',
        ].join('');
        return el;
    };

    const hideSkeleton = (): void => {
        window.clearTimeout(hideTimer);
        window.clearTimeout(showTimer);
        showTimer = undefined;
        if (overlay) {
            overlay.classList.remove('show');
        }
    };

    const showSkeleton = (): void => {
        if (showTimer !== undefined || overlay?.classList.contains('show')) return;
        showTimer = window.setTimeout(() => {
            showTimer = undefined;
            if (!overlay) {
                overlay = buildOverlay();
                document.body.appendChild(overlay);
            }
            overlay.classList.add('show');
            window.clearTimeout(hideTimer);
            hideTimer = window.setTimeout(hideSkeleton, SKELETON_TIMEOUT_MS);
        }, SKELETON_DELAY_MS);
    };

    document.addEventListener('click', (event: MouseEvent) => {
        // 修飾キー付き・別ハンドラー処理済み（モーダル表示やデモモード等）は対象外
        if (event.defaultPrevented || event.button !== 0) {
            return;
        }
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
            return;
        }
        const target = event.target instanceof Element ? event.target : null;
        const anchor = target ? target.closest('a[href]') : null;
        if (!(anchor instanceof HTMLAnchorElement)) {
            return;
        }
        if (anchor.target && anchor.target !== '_self') {
            return;
        }
        if (anchor.hasAttribute('download') || anchor.getAttribute('data-toggle') !== null) {
            return;
        }
        const href = anchor.getAttribute('href') ?? '';
        if (href === '' || href.startsWith('#') || href.startsWith('javascript:')) {
            return;
        }
        let url: URL;
        try {
            url = new URL(anchor.href, window.location.href);
        } catch (e) {
            return;
        }
        if (url.origin !== window.location.origin) {
            return;
        }
        // 同一ページ内のアンカー移動は対象外
        if (
            url.pathname === window.location.pathname &&
            url.search === window.location.search &&
            url.hash !== ''
        ) {
            return;
        }
        showSkeleton();
    });

    document.addEventListener('submit', (event: Event) => {
        // fetch で処理されるフォームは preventDefault 済みのため対象外
        if (event.defaultPrevented) {
            return;
        }
        const form = event.target;
        if (!(form instanceof HTMLFormElement)) {
            return;
        }
        // ログアウト後に同じタブのセッションストレージに本文を残さない。
        if (form.hasAttribute('data-clear-contact-draft')) {
            try { sessionStorage.removeItem('cbp.contact.draft.v1'); } catch { /* storage disabled */ }
        }
        if (form.target && form.target !== '_self') {
            return;
        }
        showSkeleton();
    });

    // 戻るボタン（bfcache 復元）で前のページに戻ったときは必ず消す
    window.addEventListener('pageshow', () => {
        hideSkeleton();
    });

    // 画面内の通信（fetch）中は上部に進捗バーを出し、操作が受け付けられたことを示す。
    // 速い通信ではちらつかせない。外部APIは対象外。
    const PROGRESS_DELAY_MS = 150;
    let pendingRequests = 0;
    let progressTimer: number | undefined;
    let progressBar: HTMLDivElement | null = null;

    const setProgressVisible = (visible: boolean): void => {
        if (visible && !progressBar) {
            progressBar = document.createElement('div');
            progressBar.className = 'app-progress';
            progressBar.setAttribute('role', 'progressbar');
            progressBar.setAttribute('aria-label', '通信中');
            document.body.appendChild(progressBar);
        }
        progressBar?.classList.toggle('show', visible);
        document.documentElement.classList.toggle('is-loading', visible);
        if (visible) {
            document.body.setAttribute('aria-busy', 'true');
        } else {
            document.body.removeAttribute('aria-busy');
        }
    };

    const isSameOriginRequest = (input: RequestInfo | URL): boolean => {
        try {
            const raw = input instanceof Request ? input.url : String(input);
            return new URL(raw, window.location.href).origin === window.location.origin;
        } catch {
            return false;
        }
    };

    const originalFetch = window.fetch.bind(window);
    window.fetch = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        if (!isSameOriginRequest(input)) {
            return originalFetch(input, init);
        }
        pendingRequests += 1;
        if (pendingRequests === 1) {
            progressTimer = window.setTimeout(() => setProgressVisible(true), PROGRESS_DELAY_MS);
        }
        const settle = (): void => {
            pendingRequests = Math.max(0, pendingRequests - 1);
            if (pendingRequests === 0) {
                window.clearTimeout(progressTimer);
                setProgressVisible(false);
            }
        };
        return originalFetch(input, init).then(
            (response) => { settle(); return response; },
            (error: unknown) => { settle(); throw error; },
        );
    };
})();
