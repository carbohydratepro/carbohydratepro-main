"use strict";
(() => {
    var _a;
    const dialog = document.querySelector('#inquiry-dialog');
    const body = document.querySelector('#inquiry-full');
    if (dialog && body && typeof dialog.showModal === 'function') {
        document.querySelectorAll('.history-item-link').forEach(link => {
            link.addEventListener('click', event => {
                const template = link.querySelector('template');
                if (!template || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)
                    return;
                event.preventDefault();
                body.replaceChildren(template.content.cloneNode(true));
                dialog.showModal();
                dialog.scrollTop = 0;
            });
        });
        (_a = dialog.querySelector('.inquiry-close button')) === null || _a === void 0 ? void 0 : _a.addEventListener('click', () => dialog.close());
        dialog.addEventListener('close', () => body.replaceChildren());
    }
    // This tab only. A new sign-in or a successful submission gets a new server-side scope.
    const form = document.querySelector('#contact-compose');
    if (!(form === null || form === void 0 ? void 0 : form.dataset.draftScope))
        return;
    const note = document.getElementById('contact-draft-note');
    const clear = document.querySelector('#contact-clear');
    if (!note || !clear)
        return;
    const storageKey = 'cbp.contact.draft.v1';
    const scope = form.dataset.draftScope;
    const fields = ['inquiry_type', 'subject', 'message'].map(name => form.elements.namedItem(name))
        .filter(field => field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement ||
        field instanceof HTMLSelectElement);
    if (fields.length !== 3)
        return;
    const update = () => {
        const values = fields.map(field => field.value);
        const empty = values.every(value => !value);
        try {
            if (empty)
                sessionStorage.removeItem(storageKey);
            else
                sessionStorage.setItem(storageKey, JSON.stringify({ scope, values }));
            clear.hidden = empty;
            note.textContent = empty ? '' : 'このタブに下書きを保存しました';
        }
        catch (_a) {
            note.textContent = '下書きを保存できません。画面を離れる前に内容を控えてください。';
        }
    };
    try {
        const raw = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
        const saved = raw && typeof raw === 'object' && 'scope' in raw && 'values' in raw
            && Array.isArray(raw.values) && raw.values.every((v) => typeof v === 'string')
            ? { scope: raw.scope, values: raw.values } : null;
        if (saved && saved.scope !== scope)
            sessionStorage.removeItem(storageKey);
        if (form.dataset.bound === '1')
            update();
        else if (saved && saved.scope === scope && saved.values.length === fields.length) {
            fields.forEach((field, i) => { var _a; field.value = (_a = saved.values[i]) !== null && _a !== void 0 ? _a : ''; });
            clear.hidden = false;
            note.textContent = '下書きを復元しました';
        }
    }
    catch (_b) {
        note.textContent = 'このタブの下書きを読み込めません。';
    }
    form.addEventListener('input', update);
    form.addEventListener('change', update);
    clear.addEventListener('click', () => {
        var _a;
        if (!window.confirm('入力中の下書きを破棄しますか？'))
            return;
        fields.forEach(field => { field.value = ''; });
        update();
        (_a = fields[0]) === null || _a === void 0 ? void 0 : _a.focus();
    });
})();
