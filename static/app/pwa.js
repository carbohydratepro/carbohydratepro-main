"use strict";
// PWA: Service Worker の登録（全ページ共通で読み込む）
(() => {
    if (!('serviceWorker' in navigator)) {
        return;
    }
    window.addEventListener('load', () => {
        navigator.serviceWorker.register('/sw.js').catch(() => {
            // 登録に失敗してもアプリは通常どおり動作する
        });
    });
})();
document.addEventListener('submit', (event) => {
    if (event.target instanceof HTMLFormElement && event.target.matches('[data-confirm-unlink]')
        && !window.confirm('このアカウントの連携を解除しますか？'))
        event.preventDefault();
});
document.addEventListener('click', (event) => {
    if (event.target instanceof Element && event.target.closest('[data-go-back]'))
        history.back();
});
