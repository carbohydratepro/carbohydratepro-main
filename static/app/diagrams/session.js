"use strict";
// 別タブのWorkspaceをロックする。本人確認は必ずサーバーで行う。
if ('BroadcastChannel' in window) {
    let changingAccount = false;
    document.addEventListener('submit', (e) => {
        if (e.defaultPrevented || !(e.target instanceof HTMLFormElement))
            return;
        if (!e.target.closest('.app-topbar') && location.pathname !== '/accounts/add/')
            return;
        // name="action" の入力欄は form.action を隠すため、属性を直接読む。
        const path = e.target.getAttribute('action') || location.pathname;
        changingAccount = /^\/(?:logout\/(?:all\/)?|accounts\/(?:add|switch\/[0-9]+)\/)$/.test(path);
    });
    window.addEventListener('pagehide', () => {
        if (!changingAccount)
            return;
        changingAccount = false;
        const channel = new BroadcastChannel('workspace-session');
        channel.postMessage('changed');
        channel.close();
    });
}
