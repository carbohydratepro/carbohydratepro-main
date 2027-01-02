namespace Workspace {
    const title = field('title');
    const buttons = root.querySelectorAll<HTMLButtonElement>('button[data-do],button[data-tool]');
    const properties = root.querySelectorAll<HTMLInputElement>('[data-prop]');
    const editable: ReadonlySet<string> = new Set([
        'align', 'alpha', 'angle', 'arrow', 'bold', 'color', 'dashed', 'fill', 'font',
        'h', 'route', 'stroke', 'w', 'weight', 'x', 'y',
    ] satisfies (keyof Item)[]);
    function editableKey(key?: string): key is keyof Item {
        return key !== undefined && editable.has(key);
    }
    const small = matchMedia('(max-width: 850px)');
    const sheet = dialog('sheet');
    function layout(): void {
        const side = small.matches || root.classList.contains('ws-focus') ? sheet : el('side');
        if (side !== sheet) sheet.close();
        side.append(el('props'));
    }
    function closePanel(): void {
        root.querySelectorAll<HTMLDialogElement>('dialog[open]:not(#ws-lock)').forEach((d) => d.close());
    }
    function pickTool(next: string, symbol?: Icon): void {
        closePanel();
        if (next !== 'pan' && next !== 'select' && requireDemoLogin()) return;
        stop();
        tool = next;
        icon = symbol;
        if (next !== 'select') selected.clear();
        refresh();
        board.focus();
    }
    const guide: Record<string, string> = {
        pan: 'ドラッグして用紙を移動',
        range: '選択する要素を囲んでください',
        ink: 'ドラッグして描画 ・ 選択で終了',
        line: '始点から終点までドラッグ',
        edge: '接続元の図形を選択',
    };
    export function refresh(): void {
        if (document.activeElement !== title) title.value = drawing.title;
        const list = picked(),
            one = list[0],
            items = movable(),
            count = units(items).length;
        const locked = list.some((i) => i.locked);
        const hint = origin
            ? '接続先の図形を選択'
            : tool === 'select'
              ? multi
                  ? '追加選択中'
                  : !drawing.items.length && small.matches
                    ? '「追加」から最初の図形を配置できます'
                    : ''
              : guide[tool] || (icon ? catalog[icon][0] : shapes[tool as Kind]) + 'の配置先を選択';
        el('hint').textContent = hint;
        el('selected').textContent = list.length ? list.length + '件を選択' : '選択と操作';
        el('count').textContent = list.length ? list.length + '件' : '設定';
        el('actions').hidden = !one;
        el('guide').hidden = !!one;
        el<HTMLFieldSetElement>('change').disabled = locked;
        el('arrange').hidden = count < 2;
        el('geometry').hidden = !items.length;
        el('arrow').hidden = !list.some((i) => i.arrow);
        el('route').hidden = !list.some((i) => i.route);
        if (!list.length && tool === 'ink')
            el('guide').textContent = '描いた線を選ぶと、移動やサイズ変更ができます。';
        else el('guide').textContent = '「追加」から図形を選び、用紙をクリックして配置します。';
        const b = geometry(items);
        for (const input of properties) {
            const key = input.dataset.prop;
            if (!editableKey(key)) continue;
            if (key === 'angle' && input.parentElement) input.parentElement.hidden = items.length !== 1;
            if (!one) continue;
            const value = key in b ? b[key as keyof Box] : (one[key] ?? list.find((i) => key in i)?.[key]);
            if (input.type === 'checkbox') input.checked = !!value;
            else if (input.type === 'color' && value === 'none') input.value = '#ffffff';
            else input.value = typeof value === 'number' ? String(round(value)) : String(value);
        }
        el('pen-options').hidden = tool !== 'ink';
        board.style.cursor = tool === 'pan' ? 'grab' : tool === 'select' ? 'default' : 'crosshair';
        const toggle: Record<string, boolean> = {
            multi,
            grid: drawing.grid,
            snap: drawing.snap,
            focus: root.classList.contains('ws-focus'),
        };
        const disable: Record<string, boolean> = {
            undo: !undo.length,
            redo: !redo.length,
            group: count < 2,
            ungroup: !items.some((i) => i.group),
            spaceX: count < 3,
            spaceY: count < 3,
            edit: locked || list.length !== 1,
        };
        for (const button of buttons) {
            const op = button.dataset.do ?? '';
            if (op === 'lock') button.textContent = locked ? 'ロック解除' : 'ロック';
            if (op in disable) button.disabled = Boolean(disable[op]);
            if (button.dataset.tool || op in toggle)
                button.setAttribute(
                    'aria-pressed',
                    String(button.dataset.tool ? button.dataset.tool === tool : toggle[op]),
                );
        }
        draw();
    }
    function library(aws: boolean): void {
        const input = field('find'),
            container = el('catalog');
        input.value = aws ? 'AWS' : '';
        input.oninput = () => {
            container.replaceChildren();
            const filter = input.value.trim().toLowerCase();
            for (const name of ['基本図形', '構成図', 'AWS']) {
                const head = document.createElement('h3'),
                    grid = document.createElement('div');
                head.textContent = name === 'AWS' ? 'AWS ・ 汎用記号で表示' : name;
                grid.className = 'ws-library';
                const add = (kind: Kind, service?: Icon): void => {
                    const text = service ? catalog[service][0] : shapes[kind];
                    if (
                        !(name + text + (service ? catalog[service][2] + service : ''))
                            .toLowerCase()
                            .includes(filter)
                    )
                        return;
                    const button = document.createElement('button'),
                        canvas = document.createElement('canvas');
                    canvas.width = 90;
                    canvas.height = 60;
                    const obj = item(kind, 0, 0, { w: 90, h: 56 });
                    if (service) obj.icon = service;
                    if (kind === 'line' || kind === 'edge')
                        Object.assign(obj, {
                            kind: 'line',
                            points: [
                                [0, 1],
                                [1, 0],
                            ],
                            arrow: kind === 'line' ? 'none' : 'end',
                        });
                    if (kind === 'text') Object.assign(obj, { text: 'Aa', font: 38 });
                    if (kind === 'ink')
                        obj.points = [
                            [0, 0.5],
                            [0.25, 0],
                            [0.55, 1],
                            [0.75, 0.2],
                            [1, 0.5],
                        ];
                    preview(canvas, { ...empty(), items: [obj] });
                    button.append(canvas, text);
                    button.onclick = () => {
                        pickTool(kind, service);
                        if (field('at-center').checked && target(obj)) place(view);
                    };
                    grid.append(button);
                };
                if (name === '基本図形') {
                    for (const k of Object.keys(shapes) as Kind[]) if (k !== 'icon') add(k);
                } else
                    for (const key of Object.keys(catalog) as Icon[]) {
                        if ((catalog[key][2] === '基本') === (name === '構成図')) add('icon', key);
                    }
                if (grid.childElementCount) container.append(head, grid);
            }
            if (!container.childElementCount) container.textContent = '一致する図形はありません。';
        };
        input.dispatchEvent(new Event('input'));
        dialog('add').showModal();
        dialog('add').scrollTop = 0;
    }
    function listElements(): void {
        const container = el('items');
        container.replaceChildren();
        if (!drawing.items.length) container.textContent = 'まだ要素がありません。';
        for (const i of drawing.items.slice().reverse()) {
            const button = document.createElement('button');
            button.textContent = (i.locked ? '🔒 ' : '') + shapes[i.kind] + '　' + label(i).slice(0, 60);
            button.onclick = () => {
                closePanel();
                tool = 'select';
                select(i, multi);
                Object.assign(view, center(box(i, indexOf(drawing.items))));
                refresh();
                board.focus();
            };
            container.append(button);
        }
        dialog('list').showModal();
    }
    export function command(action: string): void {
        if (action === 'close') {
            closePanel();
            return;
        }
        if (busyBoard()) return;
        if (!['in', 'out', 'grid', 'fit', 'menu', 'focus'].includes(action) && demo) {
            closePanel();
            requireDemoLogin();
            return;
        }
        if (dialog('menu').open) dialog('menu').close();
        switch (action) {
            case 'in':
                zoom(view.z * 1.25);
                return;
            case 'out':
                zoom(view.z / 1.25);
                return;
            case 'fit':
                fit();
                return;
            case 'menu':
                dialog('menu').showModal();
                return;
            case 'focus':
                root.classList.toggle('ws-focus');
                layout();
                break;
            case 'props':
                if (sheet.contains(el('props'))) sheet.showModal();
                else el('props').scrollIntoView();
                return;
            case 'add':
            case 'aws':
                library(action === 'aws');
                return;
            case 'save':
            case 'fork':
                void queue.save(action === 'fork');
                return;
            case 'backup':
                backup(drawing);
                return;
            case 'reload':
                queue.reload();
                return;
            case 'continue':
                el('warning').hidden = true;
                return;
            case 'export':
                output(drawing, selected);
                return;
            case 'list':
                closePanel();
                listElements();
                return;
            case 'edit':
                const selection = picked();
                if (selection.length === 1 && selection[0]) {
                    closePanel();
                    editText(selection[0]);
                }
                return;
            case 'multi':
                multi = !multi;
                tool = 'select';
                closePanel();
                break;
            case 'grid':
            case 'snap':
                drawing[action] = !drawing[action];
                commit();
                return;
            case 'undo':
            case 'redo':
                historyStep(action === 'undo');
                break;
            case 'all':
                selected = new Set(drawing.items.filter((i) => !i.locked).map((i) => i.id));
                tool = 'select';
                break;
            case 'left':
            case 'right':
            case 'top':
            case 'bottom':
            case 'middleX':
            case 'middleY':
            case 'spaceX':
            case 'spaceY':
                arrange(action);
                return;
            default:
                operate(action);
        }
        refresh();
        if (!sheet.open) board.focus();
    }
    for (const button of buttons)
        button.onclick = () => {
            if (button.dataset.tool) pickTool(button.dataset.tool);
            else if (button.dataset.do) command(button.dataset.do);
        };
    for (const input of properties)
        input.onchange = () => {
            if (!input.value || (input.type === 'number' && !input.validity.valid)) {
                input.reportValidity();
                refresh();
                return;
            }
            if (!editableKey(input.dataset.prop)) return;
            property(
                input.dataset.prop,
                input.type === 'checkbox'
                    ? input.checked
                    : input.type === 'number'
                      ? Number(input.value)
                      : input.value,
            );
        };
    title.onchange = () => {
        const value = title.value.trim();
        if (value && !demo) {
            drawing.title = value;
            commit();
        }
        title.value = drawing.title;
    };
    title.onkeydown = (e) => {
        if (!e.isComposing && e.key === 'Enter') title.blur();
    };
    if (demo) title.onclick = () => requireDemoLogin();
    el('status').onclick = () => {
        if (!demo && ['競合', '保存失敗'].includes(el('status').textContent ?? '')) el('warning').hidden = false;
    };
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
            stop();
            refresh();
        }
    });
    small.addEventListener('change', layout);
    layout();
    refresh();
    fit();
}
