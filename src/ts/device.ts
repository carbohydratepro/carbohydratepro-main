(() => {
    const box = document.querySelector<HTMLElement>('[data-webauthn]');
    if (!box) return;
    const message = box.querySelector<HTMLElement>('[role=status]');
    const keys = PublicKeyCredentialSafe();
    function PublicKeyCredentialSafe() {
        return window.PublicKeyCredential as typeof PublicKeyCredential & {
            parseCreationOptionsFromJSON?: (value: unknown) => PublicKeyCredentialCreationOptions;
            parseRequestOptionsFromJSON?: (value: unknown) => PublicKeyCredentialRequestOptions;
        };
    }
    const button = box.querySelector<HTMLButtonElement>('[data-passkey-op]');
    const endpoint = box.dataset.webauthn;
    if (!button || !message || !endpoint) return;
    const password = box.querySelector<HTMLInputElement>('[name=key-password]');
    const post = async (op: string, fields: Record<string,string>) => {
        const token = document.querySelector<HTMLInputElement>('[name=csrfmiddlewaretoken]');
        if (!token?.value) throw new Error('Missing form token');
        const res = await fetch(endpoint, {
            method:'POST', mode:'same-origin', redirect:'error', cache:'no-store',
            headers:{'X-CSRFToken':token.value}, body:new URLSearchParams({op,owner:box.dataset.owner || '',...fields})
        });
        if (!res.ok) throw new Error();
        return await res.json() as {publicKey?:unknown;url?:string};
    };
    button.addEventListener('click',async () => {
        if (!keys?.parseCreationOptionsFromJSON || !keys.parseRequestOptionsFromJSON) {
            message.textContent = 'このブラウザではパスキーを使用できません。対応ブラウザで開いてください。';
            return;
        }
        if (password && !password.reportValidity()) return;
        button.disabled = true;
        try {
            const op = button.dataset.passkeyOp;
            if (op !== 'register' && op !== 'verify' && op !== 'signin') throw new Error('Invalid operation');
            message.textContent = '端末で本人確認してください。';
            const data = await post(op,{password:password?.value || ''});
            if (password) password.value = '';
            const result = op === 'register'
                ? await navigator.credentials.create({publicKey:keys.parseCreationOptionsFromJSON(data.publicKey)})
                : await navigator.credentials.get({publicKey:keys.parseRequestOptionsFromJSON(data.publicKey)});
            if (!result) throw new Error();
            const answer = await post('complete',{response:JSON.stringify(result)});
            if (answer.url && new URL(answer.url,location.href).origin===location.origin) location.assign(answer.url);
            else throw new Error();
        } catch {
            message.textContent = '認証が完了しませんでした。パスワード、端末の設定、接続を確認してください。';
            button.disabled = false;
        }
    });
})();
