(() => {
    const dialog = document.querySelector<HTMLDialogElement>('#lifeQuick');
    if (!dialog) return;
    const sheet = dialog;
    const entry = sheet.querySelector<HTMLFormElement>('[data-entry]')!;
    const searchForm = sheet.querySelector<HTMLFormElement>('[data-find]')!;
    const results = sheet.querySelector<HTMLElement>('[data-find-results]')!;
    const message = sheet.querySelector<HTMLElement>('[data-feedback]')!;
    const save = entry.querySelector<HTMLButtonElement>('[data-save]')!;
    const field = (name: string) => entry.elements.namedItem(name === 'csrfmiddlewaretoken' ? name : 'life-' + name) as HTMLInputElement;
    const owner = sheet.dataset.account!;
    const titles: Record<string, string> = {
        todo: 'やること', task: '予定の名前', memo: 'メモのタイトル', shopping: '商品名', expense: '支出の用途', income: '収入の内容'
    };
    type Result = { title: string; group: string; url: string };
    type Preset = { id: string; values: Record<string, string> };
    type Reply = { templates: Preset[]; results: Result[]; categories: [number, string][]; payments: [number, string][]; error?: string };
    async function call(op: string, values: Record<string, string>): Promise<Reply> {
        const response = await fetch(sheet.dataset.url!, {
            signal: typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(18000) : undefined,
            method: 'POST', mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
            headers: { 'X-CSRFToken': field('csrfmiddlewaretoken').value },
            body: new URLSearchParams({ ...values, owner, op })
        });
        if (!response.headers.get('Content-Type')?.includes('application/json')) throw new LifeServerError('ログイン状態を確認してください。', response.status);
        const data: Reply = await response.json();
        if (!response.ok) throw new LifeServerError(data.error || '更新できませんでした。', response.status);
        return data;
    }
    const create = lifeOutbox(sheet, data => call('create', data), () => call('options', {}));
    function explain(e: unknown): string {
        return e instanceof Error && !(e instanceof TypeError) ? e.message : '通信を確認してください。入力内容はそのままです。';
    }
    function dateToday(): string {
        return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Tokyo' }).format(new Date());
    }
    const persisted = sheet.querySelector<HTMLInputElement>('[data-persist]')!;
    const resume = sheet.querySelector<HTMLElement>('[data-unsaved]')!;
    let dirty = false;
    let explicitDay = false;
    function markDraft(): void {
        dirty = ['title','content','amount','start'].some(key=>!!field(key).value);
        if (!dirty) { create.clearDraft(); return; }
        if (persisted.checked) void create.writeDraft(entryValues()).catch(()=> {
            message.textContent = '下書きを端末に保存できませんでした。このタブを開いてください。';
        });
    }
    entry.addEventListener('input', e => {
        if (e.target === field('day')) explicitDay = true;
        if (e.target !== persisted) markDraft();
    });
    persisted.addEventListener('change', () => {
        if (persisted.checked) markDraft();
        else create.clearDraft();
    });
    window.addEventListener('beforeunload', event => {
        if (!dirty || !['title','content','amount','start'].some(key=>!!field(key).value)) return;
        event.preventDefault();
        event.returnValue = '';
    });
    function draftOffer(): void {
        const ids = create.drafts();
        const id = ids[ids.length-1];
        resume.hidden = !id || dirty;
        if (resume.hidden) return;
        resume.querySelector<HTMLButtonElement>('[data-resume]')!.onclick = async () => {
            if (dirty || save.disabled) return;
            try {
                const data = await create.restoreDraft(id);
                if (dirty) return;
                explicitDay = !!data.day;
                field('day').value = data.day || dateToday();
                await applyPreset({id:'',values:data});
                markDraft();
                resume.hidden = true;
            } catch { message.textContent = '下書きの復元ができません。'; }
        };
        resume.querySelector<HTMLButtonElement>('[data-discard]')!.onclick = () => {
            if (confirm('直近の未登録の下書きを破棄しますか？')) { create.discardDraft(id); draftOffer(); }
        };
    }
    window.addEventListener('online', () => {
        if (!field('amount').disabled && !optionsReady && !save.disabled) void choose(field('kind').value);
    });
    function initialDay(kind:string): string {
        const day = document.querySelector<HTMLInputElement>('#target_date[type="date"]')?.value;
        return kind === 'task' && location.pathname.endsWith('/tasks/') && day ? day : dateToday();
    }
    let optionsReady = false;
    let selection = 0;
    async function choose(kind: string): Promise<void> {
        const version = ++selection;
        results.replaceChildren();
        entry.hidden = false;
        message.textContent = '';
        field('kind').value = kind;
        entry.querySelectorAll<HTMLElement>('[data-kind]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.kind === kind)));
        const money = kind === 'expense' || kind === 'income';
        entry.querySelector('[data-title-label]')!.textContent = titles[kind];
        field('title').maxLength = money ? 100 : 200;
        for (const [key, show] of Object.entries({ content: kind === 'memo', start: kind === 'task',
            day: kind === 'task' || money, amount: money, category: money, payment: money })) {
            const input = field(key);
            input.disabled = !show;
            input.closest('label')!.hidden = !show;
        }
        if (!explicitDay || !field('day').value) field('day').value = initialDay(kind);
        const setup = entry.querySelector<HTMLElement>('[data-finance-settings]')!;
        setup.hidden = true;
        if (money && !optionsReady) {
            if (!navigator.onLine) {
                message.textContent = '接続が戻るとカテゴリと支払方法を再取得します。入力内容はそのままです。';
                return;
            }
            try {
                const choices = await call('options', {});
                if (version !== selection) return;
                for (const [name, list] of [['category', choices.categories], ['payment', choices.payments]] as const) {
                    field(name).replaceChildren(...list.map(([id, label]) => new Option(label, String(id))));
                }
                optionsReady = !!choices.categories.length && !!choices.payments.length;
                setup.hidden = optionsReady || field('amount').disabled;
            } catch (e) { if (version === selection) {
                setup.hidden = false;
                message.textContent = '接続が戻るとカテゴリと支払方法を再取得します。入力内容はそのままです。';
            } }
        }
    }
    const presets = entry.querySelector<HTMLElement>('[data-presets]')!;
    const list = entry.querySelector<HTMLElement>('[data-preset-list]')!;
    const manage = entry.querySelector<HTMLButtonElement>('[data-preset-manage]')!;
    const remember = entry.querySelector<HTMLButtonElement>('[data-preset-save]')!;
    let templates: Preset[] = [];
    let presetVersion = 0;
    function entryValues(): Record<string, string> {
        const values: Record<string, string> = {};
        new FormData(entry).forEach((value, key) => { if (key.startsWith('life-')) values[key.slice(5)] = String(value); });
        return values;
    }
    async function applyPreset(item: Preset): Promise<void> {
        if (save.disabled || entry.hidden || entry.inert) return;
        if (['title','content','amount','start'].some(name => field(name).value) &&
            !confirm('入力中の内容を定型に置き換えますか？')) return;
        const data = item.values;
        queryNumber++;
        searchForm.reset();
        entry.inert = true;
        save.disabled = true;
        try {
            await choose(data.kind);
            for (const key of ['title','content','amount','start']) field(key).value = data[key] || '';
            if (!explicitDay) field('day').value = initialDay(data.kind);
            if (data.category) {
                for (const key of ['category', 'payment']) {
                    field(key).value = data[key];
                    if (!field(key).value) {
                        message.textContent = 'カテゴリと支払方法を再確認してください。';
                        optionsReady = false;
                    }
                }
            }
        } finally {
            save.disabled = false;
            entry.inert = false;
        }
        markDraft();
        if (matchMedia('(min-width: 768px)').matches) save.focus();
        else save.scrollIntoView({block: 'nearest'});
    }
    function showPresets(editing: boolean): void {
        presets.hidden = !templates.length;
        list.replaceChildren();
        manage.setAttribute('aria-pressed', String(editing));
        manage.textContent = editing ? '完了' : '整理';
        templates.forEach((item, i) => {
            const button = document.createElement('button');
            button.type = 'button';
            const kind = Array.from(entry.querySelectorAll<HTMLElement>('[data-kind]'))
                .find(b => b.dataset.kind === item.values.kind)?.textContent;
            const title = kind + ' · ' + item.values.title;
            button.title = title;
            button.textContent = (editing ? '削除　' : '') + title;
            if (!editing) button.setAttribute('aria-keyshortcuts', 'Alt+' + (i+1));
            button.onclick = () => {
                if (!editing) void applyPreset(item);
                else if (confirm('「' + title + '」を定型から削除しますか？')) void updatePresets('template_delete', {id:item.id});
            };
            list.append(button);
        });
    }
    async function updatePresets(op: string, values: Record<string, string>): Promise<void> {
        const loading = op === 'templates';
        if (!loading && (save.disabled || entry.inert)) return;
        const version = ++presetVersion;
        if (!loading) {
            save.disabled = true;
            entry.inert = true;
            message.textContent = '';
        }
        try {
            const reply = await call(op, values);
            if (version !== presetVersion) return;
            templates = reply.templates;
            showPresets(op === 'template_delete');
            if (!loading) {
                const notice = entry.querySelector<HTMLElement>('[data-preset-notice]')!;
                notice.textContent = op === 'template_save' ? '定型に保存しました。' : '定型から削除しました。';
                window.setTimeout(() => { notice.textContent = ''; }, 3000);
            }
        } catch (e) {
            if (!loading) message.textContent = explain(e);
        } finally {
            if (!loading) {
                save.disabled = false;
                entry.inert = false;
            }
        }
    }
    manage.onclick = () => showPresets(manage.getAttribute('aria-pressed') !== 'true');
    remember.onclick = () => {
        if (entry.reportValidity()) void updatePresets('template_save', entryValues());
    };
    sheet.addEventListener('keydown', e => {
        if (e.defaultPrevented || e.isComposing || !e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.repeat ||
            !/^Digit[1-8]$/.test(e.code) || entry.hidden || manage.getAttribute('aria-pressed') === 'true') return;
        const item = templates[Number(e.code.slice(-1))-1];
        if (item) {
            e.preventDefault();
            void applyPreset(item);
        }
    });
    function openQuick(keyboard: boolean): void {
        if (requireDemoLogin() || sheet.open || document.querySelector('.modal.show,dialog[open]')) return;
        sheet.showModal();
        draftOffer();
        if (!dirty && !explicitDay) field('day').value = initialDay(field('kind').value);
        if (!save.disabled) {
            templates = [];
            showPresets(false);
            if (navigator.onLine) void updatePresets('templates', {});
        }
        if (keyboard) searchForm.querySelector('input')!.focus();
        else sheet.querySelector<HTMLButtonElement>('[data-kind][aria-pressed=true]')!.focus();
    }
    document.querySelector('[data-quick-open]')?.addEventListener('click', () => openQuick(false));
    document.querySelector('[data-bottom-quick]')?.addEventListener('click', () => openQuick(false));
    sheet.addEventListener('keydown', e => {
        if (e.isComposing || e.altKey || e.ctrlKey || e.metaKey || !['ArrowUp', 'ArrowDown'].includes(e.key)) return;
        if (!(e.target instanceof Element) || (!results.contains(e.target) && !searchForm.contains(e.target))) return;
        const links = Array.from(results.querySelectorAll<HTMLAnchorElement>('a'));
        if (!links.length) return;
        e.preventDefault();
        const index = links.findIndex(a => a === document.activeElement);
        if (index === 0 && e.key === 'ArrowUp') searchForm.querySelector('input')!.focus();
        else links[index < 0 ? (e.key === 'ArrowDown' ? 0 : links.length - 1)
            : (index + (e.key === 'ArrowDown' ? 1 : -1)) % links.length].focus();
    });
    document.addEventListener('keydown', e => {
        if (!e.defaultPrevented && !e.isComposing && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
            e.preventDefault();
            openQuick(true);
        }
    });
    sheet.querySelector('[data-close]')?.addEventListener('click', () => sheet.close());
    sheet.addEventListener('cancel', e => { if (save.disabled) e.preventDefault(); });
    entry.querySelectorAll<HTMLElement>('[data-kind]').forEach(b => b.addEventListener('click', () => {
        if (save.disabled) return;
        void choose(b.dataset.kind!).then(markDraft);
        field('title').focus();
    }));
    let queryNumber = 0;
    searchForm.addEventListener('input', () => {
        ++queryNumber;
        entry.hidden = false;
        results.replaceChildren();
        message.textContent = '';
    });
    searchForm.addEventListener('submit', async e => {
        e.preventDefault();
        const last = ++queryNumber;
        results.replaceChildren();
        message.textContent = '検索中…';
        try {
            const reply = await call('search', {q: searchForm.querySelector('input')!.value});
            if (queryNumber !== last) return;
            entry.hidden = true;
            message.textContent = reply.results.length ? reply.results.length + '件を表示' : '一致する項目がありません。';
            for (const item of reply.results) {
                const link = document.createElement('a');
                const group = document.createElement('small');
                group.textContent = item.group;
                link.href = item.url;
                link.append(group, item.title);
                link.addEventListener('click', () => sheet.close());
                results.append(link);
            }
            const back = document.createElement('button');
            back.type = 'button';
            back.textContent = '登録に戻る';
            back.className = 'btn btn-link';
            back.onclick = () => { searchForm.reset(); results.replaceChildren(); entry.hidden = false; message.textContent = ''; };
            results.append(back);
            if (reply.results.length && matchMedia('(min-width: 768px)').matches) {
                searchForm.querySelector('input')!.focus();
                message.textContent += '　↑↓で選択、Enterで開く';
            }
        } catch (err) { if (last === queryNumber) message.textContent = explain(err); }
    });
    entry.addEventListener('submit', async e => {
        e.preventDefault();
        if (save.disabled) return;
        const values = entryValues();
        save.disabled = true;
        entry.inert = true;
        message.textContent = '保存中…';
        try {
            const sent = await create(values);
            dirty = explicitDay = false;
            create.clearDraft();
            sheet.close();
            const persistence = sheet.querySelector<HTMLInputElement>('[data-persist]')!;
            persistence.defaultChecked = persistence.checked;
            entry.reset();
            void choose('todo');
            if (sent) {
                showToast('登録しました。', 'success');
                if (document.querySelector('.dashboard-page')) location.reload();
                else await AppPage.refreshList();
            } else {
                showToast(sheet.querySelector<HTMLInputElement>('[data-persist]')!.checked
                    ? 'この端末に送信待ちとして保存しました。'
                    : '送信待ちに追加しました。接続が戻るまでこのタブを開いてください。', 'info', 8000);
            }
        } catch (err) { message.textContent = explain(err); }
        finally { save.disabled = false; entry.inert = false; }
    });
    document.addEventListener('click', async e => {
        const b = e.target instanceof Element ? e.target.closest<HTMLButtonElement>('button[data-mark]') : null;
        if (!b || b.getAttribute('aria-busy') === 'true' || requireDemoLogin()) return;
        const home = b.closest<HTMLElement>('[data-life-day]')!;
        const done = b.getAttribute('aria-pressed') !== 'true';
        b.setAttribute('aria-busy', 'true');
        try {
            await call('mark', { kind: b.dataset.mark!, id: b.dataset.id!, day: home.dataset.lifeDay!,
                done: done ? '1' : '0', restore: b.dataset.restore || '' });
            b.setAttribute('aria-pressed', String(done));
            const badge = b.parentElement?.querySelector<HTMLElement>('[data-done-label]');
            if (badge) badge.hidden = !done;
            const add = (key: string, step: number): void => {
                const count = home.querySelector('[data-' + key + '-count]');
                if (count) count.textContent = String(Math.max(0, Number(count.textContent) + (done ? step : -step)));
            };
            if (b.dataset.mark === 'habit') add('habit', 1);
            if (b.dataset.mark === 'shopping') {
                add('buy', -1);
                if (b.dataset.low === 'insufficient') add('low', -1);
            }
        } catch (err) { showToast(explain(err), 'error'); }
        finally { b.removeAttribute('aria-busy'); }
    });
})();

(() => {
    const slots = Array.from(document.querySelectorAll<HTMLSelectElement>('.life-tab-options select'));
    let current = slots.map(slot => slot.value);
    slots.forEach((slot, index) => slot.addEventListener('change', () => {
        const previous = current.indexOf(slot.value);
        if (previous >= 0 && previous !== index) {
            slots[previous].value = current[index];
            document.querySelector('[data-order-status]')!.textContent =
                slots[previous].selectedOptions[0].textContent + 'と' + slot.selectedOptions[0].textContent + 'の位置を入れ替えました。';
        }
        current = slots.map(item => item.value);
    }));
    const list = document.querySelector('.life-order');
    if (!list) return;
    list.addEventListener('click', event => {
        const control = event.target instanceof Element ? event.target.closest<HTMLButtonElement>('[data-shift]') : null;
        const item = control?.closest('li');
        if (!item || !control) return;
        if (control.dataset.shift === 'up') item.previousElementSibling?.before(item);
        else item.nextElementSibling?.after(item);
        control.focus();
        const position = Array.from(list.children).indexOf(item) + 1;
        document.querySelector('[data-order-status]')!.textContent = item.querySelector('label')!.textContent + '、' + position + '番目';
    });
})();

(() => {
    const diary = document.querySelector<HTMLTextAreaElement>('#reflection');
    if (diary) {
        diary.addEventListener('keydown', e => {
            if (!e.isComposing && !e.repeat && (e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                e.preventDefault();
                diary.form?.requestSubmit();
            }
        });
        const protect = (event: BeforeUnloadEvent) => {
            if (diary.value !== diary.defaultValue) { event.preventDefault(); event.returnValue = ''; }
        };
        window.addEventListener('beforeunload', protect);
        diary.form?.addEventListener('submit', () => window.removeEventListener('beforeunload', protect));
    }
    const planner = document.querySelector<HTMLFormElement>('#life-meal');
    if (!planner) return;
    document.querySelector('.life-week')?.addEventListener('submit', e => {
        if (e instanceof SubmitEvent && e.submitter instanceof HTMLButtonElement &&
            !window.confirm(e.submitter.getAttribute('aria-label') + '。よろしいですか？')) e.preventDefault();
    });
    document.querySelectorAll<HTMLButtonElement>('[data-meal-day]').forEach(button => {
        button.onclick = () => {
            planner.querySelector<HTMLInputElement>('[name=day]')!.value = button.dataset.mealDay!;
            planner.querySelector<HTMLSelectElement>('[name=slot]')!.selectedIndex = Number(button.dataset.slot);
            planner.scrollIntoView({ block: 'center' });
            planner.querySelector<HTMLSelectElement>('[name=dish]')!.focus({ preventScroll: true });
        };
    });
})();

/** Only fixed attribute names and numeric IDs from the app's own search links. */
(() => {
    const match = /^#hit-(task|bill|shop|habit|meal|note)-(\d{1,19})$/.exec(location.hash);
    if (!match) return;
    const [, type, id] = match;
    const targets: Record<string, string> = {
        task: '[data-task-id="' + id + '"]', bill: '[data-item-id="' + id + '"]',
        shop: '[data-item-id="' + id + '"]', habit: '[data-habit-id="' + id + '"]',
        meal: '[data-meal-id="' + id + '"]', note: '.life-diary textarea'
    };
    window.addEventListener('load', () => requestAnimationFrame(() => {
        const hit = document.querySelector<HTMLElement>(targets[type]);
        if (!hit) return;
        hit.classList.add('life-hit');
        if (!hit.matches('textarea, a')) hit.tabIndex = -1;
        if (type !== 'note') hit.focus({ preventScroll:true });
        hit.scrollIntoView({block:'center', inline:'center'});
    }), {once:true});
})();

(() => {
    const form = document.querySelector<HTMLFormElement>('[data-weekly]');
    if (!form) return;
    const choices = Array.from(form.querySelectorAll<HTMLInputElement>('[name=items]'));
    const all = form.querySelector<HTMLInputElement>('[data-all]')!;
    function count(): void {
        const n = choices.filter(x => x.checked).length;
        all.checked = n === choices.length;
        all.indeterminate = n > 0 && !all.checked;
        form!.querySelector('output')!.textContent = n + ' / ' + choices.length + '件を選択';
        form!.querySelector<HTMLButtonElement>('[type=submit]')!.disabled = !n;
    }
    all.addEventListener('change', () => { for (const input of choices) input.checked = all.checked; });
    form.addEventListener('change', count);
    window.addEventListener('pageshow', count);
    count();
})();

(() => {
    const panel = document.querySelector<HTMLElement>('[data-subtotal]');
    const form = panel?.closest('form');
    if (!panel || !form) return;
    const button = panel.querySelector('button')!;
    const total = form.querySelector<HTMLInputElement>('[name=total]')!;
    let sum = 0;
    const refresh = () => {
        const selected = Array.from(form.querySelectorAll<HTMLInputElement>('input[name=items]:checked'));
        panel.hidden = !selected.length;
        const missing = selected.filter(x => !x.dataset.yen).length;
        sum = selected.reduce((n, x) => n + Math.round(Number(x.dataset.yen || 0) * 100), 0) / 100;
        panel.querySelector('output')!.textContent = selected.length + '件・価格の合計 ' + sum.toLocaleString('ja-JP')
            + '円' + (missing ? '（価格未登録 ' + missing + '件）' : '') + '。レシートと照合してください。';
        button.hidden = !!missing || !Number.isInteger(sum) || sum <= 0 || sum > 99999999;
    };
    button.onclick = () => {
        if (total.value && !window.confirm('入力済みの金額を商品価格の合計に変更しますか？')) return;
        total.value = String(sum);
        total.focus();
    };
    form.addEventListener('change', refresh);
    window.addEventListener('pageshow', refresh);
    refresh();
})();

// Limit automatic navigation to explicit GET filters. Editors retain their save buttons.
(() => {
    let timer = 0;
    const apply = (event: Event) => {
        const input = event.target;
        if (input instanceof HTMLSelectElement && input.hasAttribute('data-portions') &&
            input.form?.method === 'get' && event.type === 'change') {
            input.form.requestSubmit();
            return;
        }
        if (!(input instanceof HTMLInputElement) || !input.hasAttribute('data-date-apply') ||
            !input.form || input.form.method !== 'get') return;
        window.clearTimeout(timer);
        const value = input.value;
        if (!value || !input.validity.valid || value === input.defaultValue ||
            !/^\d{4}-\d\d(-\d\d)?$/.test(value) || +value.slice(0,4)<1900 || +value.slice(0,4)>9998) return;
        timer = window.setTimeout(() => {
            if (input.isConnected && input.value === value) input.form?.requestSubmit();
        }, event.type === 'change' ? 0 : 180);
    };
    document.addEventListener('input',apply);
    document.addEventListener('change',apply);
})();
