namespace Workspace {
    const source = el('document');
    export let drawing: Drawing = demo ? sample() : source?.textContent ? JSON.parse(source.textContent) : empty();
    export let selected = new Set<string>();
    export let multi = false;
    export let tool = 'select';
    export let icon: Icon | undefined;
    export let origin: Item | undefined;
    export const board = el<HTMLCanvasElement>('board');
    export const view = { x: 0, y: 0, z: 1 };
    export const picked = (): Item[] => drawing.items.filter((i) => selected.has(i.id));
    export const movable = (): Item[] => picked().filter((i) => !i.locked && i.kind !== 'edge');
    export const undo: string[] = [],
        redo: string[] = [];
    export let committed = JSON.stringify(drawing);
    export const queue = new StorageQueue(committed);
    let clipboard: Item[] = [];
    source?.remove();
    document.addEventListener('ws-clear', () => {
        drawing = empty();
        selected.clear();
        clipboard = [];
        undo.length = redo.length = 0;
        committed = '';
        root.replaceChildren();
    });
    export function cancelEdit(): void {
        drawing = JSON.parse(committed);
        origin = undefined;
        selected = new Set(picked().map((i) => i.id));
    }
    export function commit(): boolean {
        const after = JSON.stringify(drawing);
        const error = problem(drawing, after);
        if (error) {
            cancelEdit();
            refresh();
            if (dialog('text').open) el('text-error').textContent = error;
            else if (dialog('sheet').open) window.alert(error);
            else el('hint').textContent = error;
            return false;
        }
        if (!demo && after !== committed) {
            undo.push(committed);
            if (undo.length > 50) undo.shift();
            redo.length = 0;
            committed = after;
            queue.changed(after);
        }
        refresh();
        return true;
    }
    export function historyStep(back: boolean): void {
        const next = (back ? undo : redo).pop();
        if (!next) return;
        (back ? redo : undo).push(committed);
        committed = next;
        selected.clear();
        cancelEdit();
        queue.changed(next);
        refresh();
    }
    export function select(i: Item, add = false): void {
        const remove = add && selected.has(i.id);
        if (!add || i.locked || picked().some((j) => j.locked)) selected.clear();
        for (const j of drawing.items)
            if (i.id === j.id || (i.group && i.group === j.group))
                remove ? selected.delete(j.id) : selected.add(j.id);
    }
    export function units(items: Item[]): Item[][] {
        const groups = new Map<string, Item[]>();
        for (const i of items) {
            const key = i.group ? 'g:' + i.group : 'i:' + i.id;
            const group = groups.get(key);
            if (group) group.push(i);
            else groups.set(key, [i]);
        }
        return Array.from(groups.values());
    }
    export function move(items: Item[], dx: number, dy: number): void {
        if (!items.length) return;
        const b = bounds(items);
        dx = clamp(dx, -100000 - b.x, 100000 - b.x - b.w);
        dy = clamp(dy, -100000 - b.y, 100000 - b.y - b.h);
        for (const i of items) {
            i.x = round(i.x + dx);
            i.y = round(i.y + dy);
        }
    }
    export function resize(items: Item[], b: Box, x: number, y: number): void {
        for (const i of items) {
            i.x = round(b.x + (i.x - b.x) * x);
            i.y = round(b.y + (i.y - b.y) * y);
            i.w = round(Math.max(1, i.w * x));
            i.h = round(Math.max(1, i.h * y));
        }
    }
    export function geometry(items: Item[]): Box {
        return items.length === 1 && items[0] ? items[0] : bounds(items.map(rotated));
    }
    export function property(key: keyof Item, value: string | number | boolean): void {
        const items = movable(),
            n = Number(value),
            b = geometry(items);
        if (key === 'x' || key === 'y') move(items, key === 'x' ? n - b.x : 0, key === 'y' ? n - b.y : 0);
        else if (key === 'w' || key === 'h') {
            const ratio = n / b[key],
                uniform = items.length > 1 || !!items[0]?.icon;
            resize(items, b, uniform || key === 'w' ? ratio : 1, uniform || key === 'h' ? ratio : 1);
        } else {
            for (const i of picked()) if (!i.locked && key in i) Object.assign(i, { [key]: value });
        }
        commit();
    }
    export function arrange(action: string): void {
        const groups = units(movable()).map((list) => ({ list, ...bounds(list.map(rotated)) }));
        const all = bounds(groups),
            x = center(all).x,
            y = center(all).y;
        if (action === 'spaceX' || action === 'spaceY') {
            if (groups.length < 3) return;
            const axis = action === 'spaceX' ? 'x' : 'y',
                dim = axis === 'x' ? 'w' : 'h';
            groups.sort((a, b) => a[axis] - b[axis]);
            let pos = all[axis];
            const gap = (all[dim] - groups.reduce((n, g) => n + g[dim], 0)) / (groups.length - 1);
            for (const g of groups) {
                move(g.list, axis === 'x' ? pos - g.x : 0, axis === 'y' ? pos - g.y : 0);
                pos += g[dim] + gap;
            }
        } else
            for (const g of groups) {
                const dx =
                    action === 'left'
                        ? all.x - g.x
                        : action === 'right'
                          ? all.x + all.w - g.x - g.w
                          : action === 'middleX'
                            ? x - center(g).x
                            : 0;
                const dy =
                    action === 'top'
                        ? all.y - g.y
                        : action === 'bottom'
                          ? all.y + all.h - g.y - g.h
                          : action === 'middleY'
                            ? y - center(g).y
                            : 0;
                move(g.list, dx, dy);
            }
        commit();
    }
    function copy(): Item[] {
        return JSON.parse(JSON.stringify(subset(drawing.items, selected)));
    }
    function paste(source: Item[]): void {
        if (!source.length) return;
        const ids = new Map<string, string>(),
            groups = new Map<string, string>();
        for (const i of source) {
            ids.set(i.id, uid());
            if (i.group) groups.set(i.group, uid());
        }
        const items = source.map((i) => {
            const j = { ...i, id: reference(ids, i.id), group: i.group ? reference(groups, i.group) : null, locked: false };
            if (j.kind === 'edge') {
                j.start = reference(ids, j.start);
                j.end = reference(ids, j.end);
            }
            return j;
        });
        move(
            items.filter((i) => i.kind !== 'edge'),
            20,
            20,
        );
        drawing.items.push(...items);
        selected = new Set(items.map((i) => i.id));
    }
    export function operate(action: string): void {
        const list = picked(),
            items = movable();
        if (action === 'paste') paste(clipboard);
        else if (action === 'lock') {
            const lock = !list.some((i) => i.locked);
            list.forEach((i) => (i.locked = lock));
        } else if (!list.length || list.some((i) => i.locked)) return;
        else if (action === 'copy') {
            clipboard = copy();
            return;
        } else if (action === 'duplicate') paste(copy());
        else if (action === 'delete') {
            drawing.items = drawing.items.filter(
                (i) => !selected.has(i.id) && (!i.start || !selected.has(i.start)) &&
                    (!i.end || !selected.has(i.end)),
            );
            selected.clear();
        } else if (action === 'front' || action === 'back') {
            const rest = drawing.items.filter((i) => !selected.has(i.id));
            drawing.items = action === 'front' ? rest.concat(list) : list.concat(rest);
        } else if (action === 'group' || action === 'ungroup') {
            if (action === 'group' && items.length < 2) return;
            const group = action === 'group' ? uid() : null;
            items.forEach((i) => (i.group = group));
        } else if (action === 'clear') list.forEach((i) => (i.fill = 'none'));
        commit();
    }
    export function editText(i: Item, fresh = false): void {
        if (i.locked || requireDemoLogin()) return;
        const ui = dialog('text'),
            input = el<HTMLTextAreaElement>('value');
        input.value = i.text;
        el('text-error').textContent = '';
        let composing = false;
        const events = new AbortController();
        input.addEventListener('compositionstart', () => (composing = true), { signal: events.signal });
        input.addEventListener('compositionend', () => (composing = false), { signal: events.signal });
        ui.onclose = () => events.abort();
        ui.oncancel = (e) => {
            if (composing) e.preventDefault();
        };
        input.onkeydown = (e) => {
            if (e.isComposing || composing || e.keyCode === 229) return;
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                el('accept').click();
            }
        };
        el('accept').onclick = () => {
            if (composing) return;
            const entry = { ...i, text: input.value };
            if (fresh) {
                if (!entry.text.trim()) {
                    el('text-error').textContent = '文字を入力してください。';
                    return;
                }
                drawing.items.push(entry);
            } else drawing.items = drawing.items.map((j) => (j.id === entry.id ? entry : j));
            select(entry);
            if (commit()) {
                ui.close();
                board.focus();
            }
        };
        ui.showModal();
        input.focus();
        input.select();
    }
}
