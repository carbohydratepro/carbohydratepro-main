"use strict";
var Workspace;
(function (Workspace) {
    const title = Workspace.field('title');
    const buttons = Workspace.root.querySelectorAll('button[data-do],button[data-tool]');
    const properties = Workspace.root.querySelectorAll('[data-prop]');
    const editable = new Set([
        'align', 'alpha', 'angle', 'arrow', 'bold', 'color', 'dashed', 'fill', 'font',
        'h', 'route', 'stroke', 'w', 'weight', 'x', 'y',
    ]);
    function editableKey(key) {
        return key !== undefined && editable.has(key);
    }
    const small = matchMedia('(max-width: 850px)');
    const sheet = Workspace.dialog('sheet');
    function layout() {
        const side = small.matches || Workspace.root.classList.contains('ws-focus') ? sheet : Workspace.el('side');
        if (side !== sheet)
            sheet.close();
        side.append(Workspace.el('props'));
    }
    function closePanel() {
        Workspace.root.querySelectorAll('dialog[open]:not(#ws-lock)').forEach((d) => d.close());
    }
    function pickTool(next, symbol) {
        closePanel();
        if (next !== 'pan' && next !== 'select' && requireDemoLogin())
            return;
        Workspace.stop();
        Workspace.tool = next;
        Workspace.icon = symbol;
        if (next !== 'select')
            Workspace.selected.clear();
        refresh();
        Workspace.board.focus();
    }
    const guide = {
        pan: 'ドラッグして用紙を移動',
        range: '選択する要素を囲んでください',
        ink: 'ドラッグして描画 ・ 選択で終了',
        line: '始点から終点までドラッグ',
        edge: '接続元の図形を選択',
    };
    function refresh() {
        var _a, _b, _c;
        if (document.activeElement !== title)
            title.value = Workspace.drawing.title;
        const list = Workspace.picked(), one = list[0], items = Workspace.movable(), count = Workspace.units(items).length;
        const locked = list.some((i) => i.locked);
        const hint = Workspace.origin
            ? '接続先の図形を選択'
            : Workspace.tool === 'select'
                ? Workspace.multi
                    ? '追加選択中'
                    : !Workspace.drawing.items.length && small.matches
                        ? '「追加」から最初の図形を配置できます'
                        : ''
                : guide[Workspace.tool] || (Workspace.icon ? Workspace.catalog[Workspace.icon][0] : Workspace.shapes[Workspace.tool]) + 'の配置先を選択';
        Workspace.el('hint').textContent = hint;
        Workspace.el('selected').textContent = list.length ? list.length + '件を選択' : '選択と操作';
        Workspace.el('count').textContent = list.length ? list.length + '件' : '設定';
        Workspace.el('actions').hidden = !one;
        Workspace.el('guide').hidden = !!one;
        Workspace.el('change').disabled = locked;
        Workspace.el('arrange').hidden = count < 2;
        Workspace.el('geometry').hidden = !items.length;
        Workspace.el('arrow').hidden = !list.some((i) => i.arrow);
        Workspace.el('route').hidden = !list.some((i) => i.route);
        if (!list.length && Workspace.tool === 'ink')
            Workspace.el('guide').textContent = '描いた線を選ぶと、移動やサイズ変更ができます。';
        else
            Workspace.el('guide').textContent = '「追加」から図形を選び、用紙をクリックして配置します。';
        const b = Workspace.geometry(items);
        for (const input of properties) {
            const key = input.dataset.prop;
            if (!editableKey(key))
                continue;
            if (key === 'angle' && input.parentElement)
                input.parentElement.hidden = items.length !== 1;
            if (!one)
                continue;
            const value = key in b ? b[key] : ((_a = one[key]) !== null && _a !== void 0 ? _a : (_b = list.find((i) => key in i)) === null || _b === void 0 ? void 0 : _b[key]);
            if (input.type === 'checkbox')
                input.checked = !!value;
            else if (input.type === 'color' && value === 'none')
                input.value = '#ffffff';
            else
                input.value = typeof value === 'number' ? String(Workspace.round(value)) : String(value);
        }
        Workspace.el('pen-options').hidden = Workspace.tool !== 'ink';
        Workspace.board.style.cursor = Workspace.tool === 'pan' ? 'grab' : Workspace.tool === 'select' ? 'default' : 'crosshair';
        const toggle = {
            multi: Workspace.multi,
            grid: Workspace.drawing.grid,
            snap: Workspace.drawing.snap,
            focus: Workspace.root.classList.contains('ws-focus'),
        };
        const disable = {
            undo: !Workspace.undo.length,
            redo: !Workspace.redo.length,
            group: count < 2,
            ungroup: !items.some((i) => i.group),
            spaceX: count < 3,
            spaceY: count < 3,
            edit: locked || list.length !== 1,
        };
        for (const button of buttons) {
            const op = (_c = button.dataset.do) !== null && _c !== void 0 ? _c : '';
            if (op === 'lock')
                button.textContent = locked ? 'ロック解除' : 'ロック';
            if (op in disable)
                button.disabled = Boolean(disable[op]);
            if (button.dataset.tool || op in toggle)
                button.setAttribute('aria-pressed', String(button.dataset.tool ? button.dataset.tool === Workspace.tool : toggle[op]));
        }
        Workspace.draw();
    }
    Workspace.refresh = refresh;
    function library(aws) {
        const input = Workspace.field('find'), container = Workspace.el('catalog');
        input.value = aws ? 'AWS' : '';
        input.oninput = () => {
            container.replaceChildren();
            const filter = input.value.trim().toLowerCase();
            for (const name of ['基本図形', '構成図', 'AWS']) {
                const head = document.createElement('h3'), grid = document.createElement('div');
                head.textContent = name === 'AWS' ? 'AWS ・ 汎用記号で表示' : name;
                grid.className = 'ws-library';
                const add = (kind, service) => {
                    const text = service ? Workspace.catalog[service][0] : Workspace.shapes[kind];
                    if (!(name + text + (service ? Workspace.catalog[service][2] + service : ''))
                        .toLowerCase()
                        .includes(filter))
                        return;
                    const button = document.createElement('button'), canvas = document.createElement('canvas');
                    canvas.width = 90;
                    canvas.height = 60;
                    const obj = Workspace.item(kind, 0, 0, { w: 90, h: 56 });
                    if (service)
                        obj.icon = service;
                    if (kind === 'line' || kind === 'edge')
                        Object.assign(obj, {
                            kind: 'line',
                            points: [
                                [0, 1],
                                [1, 0],
                            ],
                            arrow: kind === 'line' ? 'none' : 'end',
                        });
                    if (kind === 'text')
                        Object.assign(obj, { text: 'Aa', font: 38 });
                    if (kind === 'ink')
                        obj.points = [
                            [0, 0.5],
                            [0.25, 0],
                            [0.55, 1],
                            [0.75, 0.2],
                            [1, 0.5],
                        ];
                    Workspace.preview(canvas, Object.assign(Object.assign({}, Workspace.empty()), { items: [obj] }));
                    button.append(canvas, text);
                    button.onclick = () => {
                        pickTool(kind, service);
                        if (Workspace.field('at-center').checked && Workspace.target(obj))
                            Workspace.place(Workspace.view);
                    };
                    grid.append(button);
                };
                if (name === '基本図形') {
                    for (const k of Object.keys(Workspace.shapes))
                        if (k !== 'icon')
                            add(k);
                }
                else
                    for (const key of Object.keys(Workspace.catalog)) {
                        if ((Workspace.catalog[key][2] === '基本') === (name === '構成図'))
                            add('icon', key);
                    }
                if (grid.childElementCount)
                    container.append(head, grid);
            }
            if (!container.childElementCount)
                container.textContent = '一致する図形はありません。';
        };
        input.dispatchEvent(new Event('input'));
        Workspace.dialog('add').showModal();
        Workspace.dialog('add').scrollTop = 0;
    }
    function listElements() {
        const container = Workspace.el('items');
        container.replaceChildren();
        if (!Workspace.drawing.items.length)
            container.textContent = 'まだ要素がありません。';
        for (const i of Workspace.drawing.items.slice().reverse()) {
            const button = document.createElement('button');
            button.textContent = (i.locked ? '🔒 ' : '') + Workspace.shapes[i.kind] + '　' + Workspace.label(i).slice(0, 60);
            button.onclick = () => {
                closePanel();
                Workspace.tool = 'select';
                Workspace.select(i, Workspace.multi);
                Object.assign(Workspace.view, Workspace.center(Workspace.box(i, Workspace.indexOf(Workspace.drawing.items))));
                refresh();
                Workspace.board.focus();
            };
            container.append(button);
        }
        Workspace.dialog('list').showModal();
    }
    function command(action) {
        if (action === 'close') {
            closePanel();
            return;
        }
        if (Workspace.busyBoard())
            return;
        if (!['in', 'out', 'grid', 'fit', 'menu', 'focus'].includes(action) && Workspace.demo) {
            closePanel();
            requireDemoLogin();
            return;
        }
        if (Workspace.dialog('menu').open)
            Workspace.dialog('menu').close();
        switch (action) {
            case 'in':
                Workspace.zoom(Workspace.view.z * 1.25);
                return;
            case 'out':
                Workspace.zoom(Workspace.view.z / 1.25);
                return;
            case 'fit':
                Workspace.fit();
                return;
            case 'menu':
                Workspace.dialog('menu').showModal();
                return;
            case 'focus':
                Workspace.root.classList.toggle('ws-focus');
                layout();
                break;
            case 'props':
                if (sheet.contains(Workspace.el('props')))
                    sheet.showModal();
                else
                    Workspace.el('props').scrollIntoView();
                return;
            case 'add':
            case 'aws':
                library(action === 'aws');
                return;
            case 'save':
            case 'fork':
                void Workspace.queue.save(action === 'fork');
                return;
            case 'backup':
                Workspace.backup(Workspace.drawing);
                return;
            case 'reload':
                Workspace.queue.reload();
                return;
            case 'continue':
                Workspace.el('warning').hidden = true;
                return;
            case 'export':
                Workspace.output(Workspace.drawing, Workspace.selected);
                return;
            case 'list':
                closePanel();
                listElements();
                return;
            case 'edit':
                const selection = Workspace.picked();
                if (selection.length === 1 && selection[0]) {
                    closePanel();
                    Workspace.editText(selection[0]);
                }
                return;
            case 'multi':
                Workspace.multi = !Workspace.multi;
                Workspace.tool = 'select';
                closePanel();
                break;
            case 'grid':
            case 'snap':
                Workspace.drawing[action] = !Workspace.drawing[action];
                Workspace.commit();
                return;
            case 'undo':
            case 'redo':
                Workspace.historyStep(action === 'undo');
                break;
            case 'all':
                Workspace.selected = new Set(Workspace.drawing.items.filter((i) => !i.locked).map((i) => i.id));
                Workspace.tool = 'select';
                break;
            case 'left':
            case 'right':
            case 'top':
            case 'bottom':
            case 'middleX':
            case 'middleY':
            case 'spaceX':
            case 'spaceY':
                Workspace.arrange(action);
                return;
            default:
                Workspace.operate(action);
        }
        refresh();
        if (!sheet.open)
            Workspace.board.focus();
    }
    Workspace.command = command;
    for (const button of buttons)
        button.onclick = () => {
            if (button.dataset.tool)
                pickTool(button.dataset.tool);
            else if (button.dataset.do)
                command(button.dataset.do);
        };
    for (const input of properties)
        input.onchange = () => {
            if (!input.value || (input.type === 'number' && !input.validity.valid)) {
                input.reportValidity();
                refresh();
                return;
            }
            if (!editableKey(input.dataset.prop))
                return;
            Workspace.property(input.dataset.prop, input.type === 'checkbox'
                ? input.checked
                : input.type === 'number'
                    ? Number(input.value)
                    : input.value);
        };
    title.onchange = () => {
        const value = title.value.trim();
        if (value && !Workspace.demo) {
            Workspace.drawing.title = value;
            Workspace.commit();
        }
        title.value = Workspace.drawing.title;
    };
    title.onkeydown = (e) => {
        if (!e.isComposing && e.key === 'Enter')
            title.blur();
    };
    if (Workspace.demo)
        title.onclick = () => requireDemoLogin();
    Workspace.el('status').onclick = () => {
        var _a;
        if (!Workspace.demo && ['競合', '保存失敗'].includes((_a = Workspace.el('status').textContent) !== null && _a !== void 0 ? _a : ''))
            Workspace.el('warning').hidden = false;
    };
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
            Workspace.stop();
            refresh();
        }
    });
    small.addEventListener('change', layout);
    layout();
    refresh();
    Workspace.fit();
})(Workspace || (Workspace = {}));
