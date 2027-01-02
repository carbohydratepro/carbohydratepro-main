"use strict";
(() => {
    const box = document.querySelector('[data-webauthn]');
    if (!box)
        return;
    const message = box.querySelector('[role=status]');
    const keys = PublicKeyCredentialSafe();
    function PublicKeyCredentialSafe() {
        return window.PublicKeyCredential;
    }
    const button = box.querySelector('[data-passkey-op]');
    const endpoint = box.dataset.webauthn;
    if (!button || !message || !endpoint)
        return;
    const password = box.querySelector('[name=key-password]');
    const post = async (op, fields) => {
        const token = document.querySelector('[name=csrfmiddlewaretoken]');
        if (!(token === null || token === void 0 ? void 0 : token.value))
            throw new Error('Missing form token');
        const res = await fetch(endpoint, {
            method: 'POST', mode: 'same-origin', redirect: 'error', cache: 'no-store',
            headers: { 'X-CSRFToken': token.value }, body: new URLSearchParams(Object.assign({ op, owner: box.dataset.owner || '' }, fields))
        });
        if (!res.ok)
            throw new Error();
        return await res.json();
    };
    button.addEventListener('click', async () => {
        if (!(keys === null || keys === void 0 ? void 0 : keys.parseCreationOptionsFromJSON) || !keys.parseRequestOptionsFromJSON) {
            message.textContent = 'このブラウザではパスキーを使用できません。対応ブラウザで開いてください。';
            return;
        }
        if (password && !password.reportValidity())
            return;
        button.disabled = true;
        try {
            const op = button.dataset.passkeyOp;
            if (op !== 'register' && op !== 'verify' && op !== 'signin')
                throw new Error('Invalid operation');
            message.textContent = '端末で本人確認してください。';
            const data = await post(op, { password: (password === null || password === void 0 ? void 0 : password.value) || '' });
            if (password)
                password.value = '';
            const result = op === 'register'
                ? await navigator.credentials.create({ publicKey: keys.parseCreationOptionsFromJSON(data.publicKey) })
                : await navigator.credentials.get({ publicKey: keys.parseRequestOptionsFromJSON(data.publicKey) });
            if (!result)
                throw new Error();
            const answer = await post('complete', { response: JSON.stringify(result) });
            if (answer.url && new URL(answer.url, location.href).origin === location.origin)
                location.assign(answer.url);
            else
                throw new Error();
        }
        catch (_a) {
            message.textContent = '認証が完了しませんでした。パスワード、端末の設定、接続を確認してください。';
            button.disabled = false;
        }
    });
})();
