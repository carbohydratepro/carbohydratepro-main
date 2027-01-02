"use strict";
var Workspace;
(function (Workspace) {
    const source = Workspace.el('document');
    Workspace.drawing = Workspace.demo ? Workspace.sample() : (source === null || source === void 0 ? void 0 : source.textContent) ? JSON.parse(source.textContent) : Workspace.empty();
    Workspace.selected = new Set();
    Workspace.multi = false;
    Workspace.tool = 'select';
    Workspace.board = Workspace.el('board');
    Workspace.view = { x: 0, y: 0, z: 1 };
    Workspace.picked = () => Workspace.drawing.items.filter((i) => Workspace.selected.has(i.id));
    Workspace.movable = () => Workspace.picked().filter((i) => !i.locked && i.kind !== 'edge');
    Workspace.undo = [], Workspace.redo = [];
    Workspace.committed = JSON.stringify(Workspace.drawing);
    Workspace.queue = new Workspace.StorageQueue(Workspace.committed);
    let clipboard = [];
    source === null || source === void 0 ? void 0 : source.remove();
    document.addEventListener('ws-clear', () => {
        Workspace.drawing = Workspace.empty();
        Workspace.selected.clear();
        clipboard = [];
        Workspace.undo.length = Workspace.redo.length = 0;
        Workspace.committed = '';
        Workspace.root.replaceChildren();
    });
    function cancelEdit() {
        Workspace.drawing = JSON.parse(Workspace.committed);
        Workspace.origin = undefined;
        Workspace.selected = new Set(Workspace.picked().map((i) => i.id));
    }
    Workspace.cancelEdit = cancelEdit;
    function commit() {
        const after = JSON.stringify(Workspace.drawing);
        const error = Workspace.problem(Workspace.drawing, after);
        if (error) {
            cancelEdit();
            Workspace.refresh();
            if (Workspace.dialog('text').open)
                Workspace.el('text-error').textContent = error;
            else if (Workspace.dialog('sheet').open)
                window.alert(error);
            else
                Workspace.el('hint').textContent = error;
            return false;
        }
        if (!Workspace.demo && after !== Workspace.committed) {
            Workspace.undo.push(Workspace.committed);
            if (Workspace.undo.length > 50)
                Workspace.undo.shift();
            Workspace.redo.length = 0;
            Workspace.committed = after;
            Workspace.queue.changed(after);
        }
        Workspace.refresh();
        return true;
    }
    Workspace.commit = commit;
    function historyStep(back) {
        const next = (back ? Workspace.undo : Workspace.redo).pop();
        if (!next)
            return;
        (back ? Workspace.redo : Workspace.undo).push(Workspace.committed);
        Workspace.committed = next;
        Workspace.selected.clear();
        cancelEdit();
        Workspace.queue.changed(next);
        Workspace.refresh();
    }
    Workspace.historyStep = historyStep;
    function select(i, add = false) {
        const remove = add && Workspace.selected.has(i.id);
        if (!add || i.locked || Workspace.picked().some((j) => j.locked))
            Workspace.selected.clear();
        for (const j of Workspace.drawing.items)
            if (i.id === j.id || (i.group && i.group === j.group))
                remove ? Workspace.selected.delete(j.id) : Workspace.selected.add(j.id);
    }
    Workspace.select = select;
    function units(items) {
        const groups = new Map();
        for (const i of items) {
            const key = i.group ? 'g:' + i.group : 'i:' + i.id;
            const group = groups.get(key);
            if (group)
                group.push(i);
            else
                groups.set(key, [i]);
        }
        return Array.from(groups.values());
    }
    Workspace.units = units;
    function move(items, dx, dy) {
        if (!items.length)
            return;
        const b = Workspace.bounds(items);
        dx = Workspace.clamp(dx, -100000 - b.x, 100000 - b.x - b.w);
        dy = Workspace.clamp(dy, -100000 - b.y, 100000 - b.y - b.h);
        for (const i of items) {
            i.x = Workspace.round(i.x + dx);
            i.y = Workspace.round(i.y + dy);
        }
    }
    Workspace.move = move;
    function resize(items, b, x, y) {
        for (const i of items) {
            i.x = Workspace.round(b.x + (i.x - b.x) * x);
            i.y = Workspace.round(b.y + (i.y - b.y) * y);
            i.w = Workspace.round(Math.max(1, i.w * x));
            i.h = Workspace.round(Math.max(1, i.h * y));
        }
    }
    Workspace.resize = resize;
    function geometry(items) {
        return items.length === 1 && items[0] ? items[0] : Workspace.bounds(items.map(Workspace.rotated));
    }
    Workspace.geometry = geometry;
    function property(key, value) {
        var _a;
        const items = Workspace.movable(), n = Number(value), b = geometry(items);
        if (key === 'x' || key === 'y')
            move(items, key === 'x' ? n - b.x : 0, key === 'y' ? n - b.y : 0);
        else if (key === 'w' || key === 'h') {
            const ratio = n / b[key], uniform = items.length > 1 || !!((_a = items[0]) === null || _a === void 0 ? void 0 : _a.icon);
            resize(items, b, uniform || key === 'w' ? ratio : 1, uniform || key === 'h' ? ratio : 1);
        }
        else {
            for (const i of Workspace.picked())
                if (!i.locked && key in i)
                    Object.assign(i, { [key]: value });
        }
        commit();
    }
    Workspace.property = property;
    function arrange(action) {
        const groups = units(Workspace.movable()).map((list) => (Object.assign({ list }, Workspace.bounds(list.map(Workspace.rotated)))));
        const all = Workspace.bounds(groups), x = Workspace.center(all).x, y = Workspace.center(all).y;
        if (action === 'spaceX' || action === 'spaceY') {
            if (groups.length < 3)
                return;
            const axis = action === 'spaceX' ? 'x' : 'y', dim = axis === 'x' ? 'w' : 'h';
            groups.sort((a, b) => a[axis] - b[axis]);
            let pos = all[axis];
            const gap = (all[dim] - groups.reduce((n, g) => n + g[dim], 0)) / (groups.length - 1);
            for (const g of groups) {
                move(g.list, axis === 'x' ? pos - g.x : 0, axis === 'y' ? pos - g.y : 0);
                pos += g[dim] + gap;
            }
        }
        else
            for (const g of groups) {
                const dx = action === 'left'
                    ? all.x - g.x
                    : action === 'right'
                        ? all.x + all.w - g.x - g.w
                        : action === 'middleX'
                            ? x - Workspace.center(g).x
                            : 0;
                const dy = action === 'top'
                    ? all.y - g.y
                    : action === 'bottom'
                        ? all.y + all.h - g.y - g.h
                        : action === 'middleY'
                            ? y - Workspace.center(g).y
                            : 0;
                move(g.list, dx, dy);
            }
        commit();
    }
    Workspace.arrange = arrange;
    function copy() {
        return JSON.parse(JSON.stringify(Workspace.subset(Workspace.drawing.items, Workspace.selected)));
    }
    function paste(source) {
        if (!source.length)
            return;
        const ids = new Map(), groups = new Map();
        for (const i of source) {
            ids.set(i.id, Workspace.uid());
            if (i.group)
                groups.set(i.group, Workspace.uid());
        }
        const items = source.map((i) => {
            const j = Object.assign(Object.assign({}, i), { id: Workspace.reference(ids, i.id), group: i.group ? Workspace.reference(groups, i.group) : null, locked: false });
            if (j.kind === 'edge') {
                j.start = Workspace.reference(ids, j.start);
                j.end = Workspace.reference(ids, j.end);
            }
            return j;
        });
        move(items.filter((i) => i.kind !== 'edge'), 20, 20);
        Workspace.drawing.items.push(...items);
        Workspace.selected = new Set(items.map((i) => i.id));
    }
    function operate(action) {
        const list = Workspace.picked(), items = Workspace.movable();
        if (action === 'paste')
            paste(clipboard);
        else if (action === 'lock') {
            const lock = !list.some((i) => i.locked);
            list.forEach((i) => (i.locked = lock));
        }
        else if (!list.length || list.some((i) => i.locked))
            return;
        else if (action === 'copy') {
            clipboard = copy();
            return;
        }
        else if (action === 'duplicate')
            paste(copy());
        else if (action === 'delete') {
            Workspace.drawing.items = Workspace.drawing.items.filter((i) => !Workspace.selected.has(i.id) && (!i.start || !Workspace.selected.has(i.start)) &&
                (!i.end || !Workspace.selected.has(i.end)));
            Workspace.selected.clear();
        }
        else if (action === 'front' || action === 'back') {
            const rest = Workspace.drawing.items.filter((i) => !Workspace.selected.has(i.id));
            Workspace.drawing.items = action === 'front' ? rest.concat(list) : list.concat(rest);
        }
        else if (action === 'group' || action === 'ungroup') {
            if (action === 'group' && items.length < 2)
                return;
            const group = action === 'group' ? Workspace.uid() : null;
            items.forEach((i) => (i.group = group));
        }
        else if (action === 'clear')
            list.forEach((i) => (i.fill = 'none'));
        commit();
    }
    Workspace.operate = operate;
    function editText(i, fresh = false) {
        if (i.locked || requireDemoLogin())
            return;
        const ui = Workspace.dialog('text'), input = Workspace.el('value');
        input.value = i.text;
        Workspace.el('text-error').textContent = '';
        let composing = false;
        const events = new AbortController();
        input.addEventListener('compositionstart', () => (composing = true), { signal: events.signal });
        input.addEventListener('compositionend', () => (composing = false), { signal: events.signal });
        ui.onclose = () => events.abort();
        ui.oncancel = (e) => {
            if (composing)
                e.preventDefault();
        };
        input.onkeydown = (e) => {
            if (e.isComposing || composing || e.keyCode === 229)
                return;
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                Workspace.el('accept').click();
            }
        };
        Workspace.el('accept').onclick = () => {
            if (composing)
                return;
            const entry = Object.assign(Object.assign({}, i), { text: input.value });
            if (fresh) {
                if (!entry.text.trim()) {
                    Workspace.el('text-error').textContent = '文字を入力してください。';
                    return;
                }
                Workspace.drawing.items.push(entry);
            }
            else
                Workspace.drawing.items = Workspace.drawing.items.map((j) => (j.id === entry.id ? entry : j));
            select(entry);
            if (commit()) {
                ui.close();
                Workspace.board.focus();
            }
        };
        ui.showModal();
        input.focus();
        input.select();
    }
    Workspace.editText = editText;
})(Workspace || (Workspace = {}));
