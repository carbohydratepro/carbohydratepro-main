(() => {
    const dialog = document.querySelector<HTMLDialogElement>('#inquiry-dialog');
    const body = document.querySelector<HTMLElement>('#inquiry-full');
    if (dialog && body && typeof dialog.showModal === 'function') {
        document.querySelectorAll<HTMLAnchorElement>('.history-item-link').forEach(link => {
            link.addEventListener('click', event => {
                const template = link.querySelector('template');
                if (!template || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                event.preventDefault();
                body.replaceChildren(template.content.cloneNode(true));
                dialog.showModal();
                dialog.scrollTop = 0;
            });
        });
        dialog.querySelector('.inquiry-close button')?.addEventListener('click', () => dialog.close());
        dialog.addEventListener('close', () => body.replaceChildren());
    }

    // This tab only. A new sign-in or a successful submission gets a new server-side scope.
    const form = document.querySelector<HTMLFormElement>('#contact-compose');
    if (!form?.dataset.draftScope) return;
    const note = document.getElementById('contact-draft-note')!;
    const clear = document.querySelector<HTMLButtonElement>('#contact-clear')!;
    const storageKey = 'cbp.contact.draft.v1';
    const scope = form.dataset.draftScope;
    const fields = ['inquiry_type', 'subject', 'message'].map(name =>
        form.elements.namedItem(name) as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement);
    function update(): void {
        const values = fields.map(field => field.value);
        const empty = values.every(value => !value);
        try {
            if (empty) sessionStorage.removeItem(storageKey);
            else sessionStorage.setItem(storageKey, JSON.stringify({scope, values}));
            clear.hidden = empty;
            note.textContent = empty ? '' : 'このタブに下書きを保存しました';
        } catch {
            note.textContent = '下書きを保存できません。画面を離れる前に内容を控えてください。';
        }
    }
    try {
        const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
        if (saved && saved.scope !== scope) sessionStorage.removeItem(storageKey);
        if (form.dataset.bound === '1') update();
        else if (saved?.scope === scope && Array.isArray(saved.values) &&
                 saved.values.length === fields.length && saved.values.every((v: unknown) => typeof v === 'string')) {
            fields.forEach((field, i) => { field.value = saved.values[i]; });
            clear.hidden = false;
            note.textContent = '下書きを復元しました';
        }
    } catch {
        note.textContent = 'このタブの下書きを読み込めません。';
    }
    form.addEventListener('input', update);
    form.addEventListener('change', update);
    clear.addEventListener('click', () => {
        if (!window.confirm('入力中の下書きを破棄しますか？')) return;
        fields.forEach(field => { field.value = ''; });
        update();
        fields[0].focus();
    });
})();
