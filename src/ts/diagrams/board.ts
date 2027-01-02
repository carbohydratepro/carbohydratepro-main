namespace Workspace {
    const ctx = drawingContext(board);
    const screen = (): Point => ({ x: board.clientWidth / 2, y: board.clientHeight / 2 });
    const local = (e: PointerEvent | MouseEvent): Point => {
        const b = board.getBoundingClientRect();
        return { x: e.clientX - b.left, y: e.clientY - b.top };
    };
    const world = (p: Point): Point => ({
        x: (p.x - screen().x) / view.z + view.x,
        y: (p.y - screen().y) / view.z + view.y,
    });
    const snap = (n: number): number => (drawing.snap ? Math.round(n / 20) * 20 : round(n));
    const bound = (n: number): number => clamp(n, -100000, 100000);
    const pointers = new Map<number, Point>();
    let pinch: { initial: Point; distance: number; zoom: number } | undefined;
    let space = false;
    let hover: Item | undefined;
    interface Drag {
        type: string;
        start: Point;
        last: Point;
        pos: Point;
        path: Point[];
        original: Item[];
        plus: boolean;
        moved: boolean;
    }
    let drag: Drag | undefined;
    export const busyBoard = (): boolean => !!drag || !!pinch;
    export function stop(): void {
        if (drag && !demo) cancelEdit();
        drag = undefined;
        pinch = undefined;
        origin = undefined;
        hover = undefined;
        space = false;
        pointers.clear();
    }
    export function zoom(z: number, anchor = screen(), at = world(anchor)): void {
        view.z = clamp(z, 0.1, 4);
        view.x = bound(at.x - (anchor.x - screen().x) / view.z);
        view.y = bound(at.y - (anchor.y - screen().y) / view.z);
        draw();
    }
    export function fit(): void {
        const b = area(drawing.items, indexOf(drawing.items));
        Object.assign(view, center(b));
        view.z = drawing.items.length
            ? clamp(
                  Math.min((board.clientWidth - 70) / (b.w || 1), (board.clientHeight - 70) / (b.h || 1)),
                  0.1,
                  1,
              )
            : 1;
        draw();
    }
    function handles(items: Item[]): Point[] {
        if (!items.length) return [];
        const b = geometry(items),
            c = center(b);
        const points = [{ x: b.x + b.w, y: b.y + b.h }];
        if (items.length === 1) points.push({ x: c.x, y: b.y - 24 / view.z });
        return points.map((p) => rotate(p, c, items.length === 1 && items[0] ? rad(items[0]) : 0));
    }
    function outline(b: Box): void {
        const s = 4 / view.z;
        ctx.strokeRect(b.x - s, b.y - s, b.w + 2 * s, b.h + 2 * s);
    }
    function dot(p: Point): void {
        ctx.beginPath();
        ctx.arc(p.x, p.y, 6 / view.z, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
    }
    let frame = 0;
    export function draw(): void {
        if (frame) return;
        frame = requestAnimationFrame(() => {
            frame = 0;
            const w = board.clientWidth,
                h = board.clientHeight,
                z = view.z;
            const ratio = Math.min(
                2,
                window.devicePixelRatio || 1,
                8192 / Math.max(w, h),
                Math.sqrt(16000000 / (w * h)),
            );
            if (!w || !h) return;
            if (board.width !== Math.round(w * ratio) || board.height !== Math.round(h * ratio)) {
                board.width = Math.round(w * ratio);
                board.height = Math.round(h * ratio);
            }
            ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
            ctx.clearRect(0, 0, w, h);
            ctx.translate(w / 2, h / 2);
            ctx.scale(z, z);
            ctx.translate(-view.x, -view.y);
            el('zoom').textContent = Math.round(z * 100) + '%';
            const map = indexOf(drawing.items);
            if (drawing.grid)
                grid(ctx, { x: view.x - w / (2 * z), y: view.y - h / (2 * z), w: w / z, h: h / z }, z);
            paint(ctx, drawing.items, map);
            ctx.strokeStyle = '#1868cb';
            ctx.lineWidth = 1.6 / z;
            ctx.fillStyle = 'white';
            const list = picked(),
                items = movable();
            for (const i of list) outline(box(i, map));
            if (items.length > 1) outline(geometry(items));
            handles(items).forEach(dot);
            if (origin) {
                outline(rotated(origin));
                pins(origin).forEach(dot);
            }
            if (hover) {
                ctx.fillStyle = '#a6eaca';
                pins(hover).forEach(dot);
            }
            if (drag) {
                if (drag.type === 'range') {
                    const b = extent([drag.start, drag.last]);
                    ctx.fillStyle = 'rgba(51,125,230,.12)';
                    ctx.fillRect(b.x, b.y, b.w, b.h);
                    ctx.strokeRect(b.x, b.y, b.w, b.h);
                } else if (drag.type === 'line' || drag.type === 'ink') path(ctx, drag.path);
            }
        });
    }
    function hitAt(p: Point, connect = false): Item | undefined {
        const map = indexOf(drawing.items);
        return drawing.items
            .slice()
            .reverse()
            .find((i) => !i.locked && (!connect || target(i)) && hit(i, p, map, (connect ? 10 : 4) / view.z));
    }
    export function place(p: Point): void {
        if (requireDemoLogin()) return;
        const kind = tool as Kind;
        const w = kind === 'icon' ? 140 : kind === 'text' ? 200 : kind === 'frame' ? 320 : 140;
        const h = kind === 'icon' ? 120 : kind === 'text' ? 60 : kind === 'frame' ? 220 : 80;
        const created = item(
            kind,
            clamp(snap(p.x - w / 2), -100000, 100000 - w),
            clamp(snap(p.y - h / 2), -100000, 100000 - h),
            { w, h, ...(kind === 'icon' && icon ? { icon, text: catalog[icon][0] } : {}) },
        );
        tool = 'select';
        if (kind === 'text') {
            refresh();
            editText(created, true);
            return;
        }
        if (kind === 'frame') drawing.items.unshift(created);
        else drawing.items.push(created);
        select(created);
        commit();
    }
    board.onpointerdown = (e) => {
        if (e.button !== 0 && e.button !== 1) return;
        const pos = local(e),
            p = world(pos);
        board.focus({ preventScroll: true });
        board.setPointerCapture(e.pointerId);
        pointers.set(e.pointerId, pos);
        if (pointers.size >= 2) {
            if (drag && !demo) cancelEdit();
            drag = undefined;
            origin = undefined;
            const [a, b] = Array.from(pointers.values());
            if (!a || !b) return;
            pinch = { initial: world(center(extent([a, b]))), distance: Math.max(1, dist(a, b)), zoom: view.z };
            draw();
            return;
        }
        const hitItem = hitAt(p);
        let type = tool;
        const handle = handles(movable()).findIndex((q) => dist(q, p) < 12 / view.z);
        if (space || tool === 'pan' || e.button === 1) type = 'pan';
        else if (tool === 'select' || tool === 'range') {
            if (tool === 'select' && handle >= 0) type = handle === 0 ? 'resize' : 'rotate';
            else if (tool === 'select' && hitItem) {
                if (demo) {
                    requireDemoLogin();
                    return;
                }
                const wasSelected = selected.has(hitItem.id);
                if (!wasSelected || multi || e.shiftKey) select(hitItem, multi || e.shiftKey);
                type = selected.has(hitItem.id) && (e.pointerType !== 'touch' || wasSelected) ? 'move' : 'tap';
            } else type = tool === 'select' && e.pointerType === 'touch' ? 'pan' : 'range';
        }
        if (demo && type !== 'pan') {
            if (type === 'range') type = 'pan';
            else {
                requireDemoLogin();
                return;
            }
        }
        drag = {
            type,
            start: p,
            last: p,
            pos,
            path: [p],
            original: movable().map((i) => ({ ...i })),
            plus: multi || e.shiftKey,
            moved: false,
        };
        refresh();
    };
    function changeDrag(d: Drag, p: Point, pos: Point): void {
        const dx = p.x - d.start.x,
            dy = p.y - d.start.y;
        if (dist(pos, d.pos) < 3 && !d.moved) return;
        d.moved = true;
        d.last = p;
        if (d.type === 'pan') {
            view.x = bound(view.x - dx);
            view.y = bound(view.y - dy);
        } else if (d.type === 'ink') {
            const last = d.path[d.path.length - 1];
            if (last && d.path.length < 20000 && dist(last, p) > 2 / view.z) d.path.push(p);
        } else if (d.type === 'line') d.path = [d.start, p];
        else if (d.original.length && ['move', 'resize', 'rotate'].includes(d.type)) {
            const items = movable();
            if (!items[0]) return;
            items.forEach((i, k) => Object.assign(i, d.original[k]));
            const b = geometry(d.original),
                c = center(b);
            if (d.type === 'move') move(items, snap(b.x + dx) - b.x, snap(b.y + dy) - b.y);
            else if (d.type === 'rotate')
                items[0].angle = round((Math.atan2(p.y - c.y, p.x - c.x) * 180) / Math.PI + 90);
            else {
                const q = rotate(p, c, items.length === 1 ? -rad(items[0]) : 0);
                const a = clamp(snap(q.x - b.x) / b.w, 0.01, 1000),
                    v = clamp(snap(q.y - b.y) / b.h, 0.01, 1000);
                const uniform = items.length > 1 || items[0].icon;
                resize(items, b, uniform ? Math.max(a, v) : a, uniform ? Math.max(a, v) : v);
            }
        }
        draw();
    }
    board.onpointermove = (e) => {
        const pos = local(e),
            p = world(pos);
        if (tool === 'edge') {
            hover = hitAt(p, true);
            draw();
        }
        if (!pointers.has(e.pointerId)) return;
        pointers.set(e.pointerId, pos);
        if (pinch && pointers.size === 2) {
            const [a, b] = Array.from(pointers.values());
            if (!a || !b) return;
            zoom((pinch.zoom * dist(a, b)) / pinch.distance, center(extent([a, b])), pinch.initial);
        } else if (drag) changeDrag(drag, p, pos);
    };
    function range(d: Drag): void {
        const b = extent([d.start, d.last]),
            map = indexOf(drawing.items);
        if (!d.plus || picked().some((i) => i.locked)) selected.clear();
        for (const group of units(drawing.items)) {
            const a = area(group, map);
            if (!group.some((i) => i.locked) && inside(a, b) && inside({ x: a.x + a.w, y: a.y + a.h }, b))
                group.forEach((i) => selected.add(i.id));
        }
        tool = 'select';
    }
    board.onpointerup = (e) => {
        if (!pointers.delete(e.pointerId)) return;
        if (pinch) {
            if (!pointers.size) pinch = undefined;
            return;
        }
        if (!drag) return;
        const d = drag,
            pos = local(e),
            p = world(pos);
        drag = undefined;
        if (d.type !== 'pan') changeDrag(d, p, pos);
        if (d.type === 'range') range(d);
        else if (d.type === 'edge') {
            const i = hitAt(p, true);
            if (d.moved && !origin) origin = hitAt(d.start, true);
            if (i && origin && i !== origin) {
                const line = edge(origin, i);
                drawing.items.push(line);
                select(line);
                origin = hover = undefined;
                tool = 'select';
            } else origin = i;
        } else if (d.type === 'ink' || d.type === 'line') {
            if (d.path.length > 1) {
                const b = extent(d.path);
                b.x = round(b.x);
                b.y = round(b.y);
                b.w = Math.max(round(b.w), 1);
                b.h = Math.max(round(b.h), 1);
                const points = d.path.map(
                    (q) =>
                        [clamp(round((q.x - b.x) / b.w), 0, 1), clamp(round((q.y - b.y) / b.h), 0, 1)] as [
                            number,
                            number,
                        ],
                );
                const line = item(d.type, b.x, b.y, {
                    ...b,
                    points,
                    ...(d.type === 'line'
                        ? { arrow: 'none' as const }
                        : { stroke: field('pen-color').value, weight: Number(field('pen-width').value) }),
                });
                drawing.items.push(line);
                select(line);
                if (d.type === 'line') tool = 'select';
            }
        } else if (!['tap', 'move', 'resize', 'rotate', 'pan'].includes(d.type)) {
            place(p);
            return;
        } else if (d.type === 'pan' && !d.moved && tool === 'select') selected.clear();
        commit();
    };
    board.onpointercancel = () => {
        stop();
        refresh();
    };
    board.onlostpointercapture = (e) => {
        if (pointers.has(e.pointerId)) {
            stop();
            refresh();
        }
    };
    board.ondblclick = (e) => {
        const i = hitAt(world(local(e)));
        if (i && tool === 'select') {
            select(i);
            refresh();
            editText(i);
        }
    };
    board.onwheel = (e) => {
        if (e.ctrlKey || e.metaKey || busyBoard()) return;
        e.preventDefault();
        const k = (e.deltaMode ? 20 : 1) / view.z;
        view.x = bound(view.x + e.deltaX * k);
        view.y = bound(view.y + e.deltaY * k);
        draw();
    };
    board.onkeydown = (e) => {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === 'Escape') {
            stop();
            selected.clear();
            tool = 'select';
            refresh();
            return;
        }
        if (e.code === 'Space') {
            e.preventDefault();
            space = true;
            return;
        }
        if (busyBoard()) return;
        const shortcuts: Record<string, string> = {
            s: 'save',
            z: e.shiftKey ? 'redo' : 'undo',
            a: 'all',
            c: 'copy',
            v: 'paste',
            d: 'duplicate',
            g: e.shiftKey ? 'ungroup' : 'group',
        };
        const action =
            e.ctrlKey || e.metaKey ? shortcuts[e.key.toLowerCase()] : e.key === 'Delete' ? 'delete' : '';
        if (action) {
            e.preventDefault();
            command(action);
            return;
        }
        if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key) && movable().length) {
            e.preventDefault();
            const n = e.shiftKey ? 10 : 1;
            move(
                movable(),
                e.key === 'ArrowLeft' ? -n : e.key === 'ArrowRight' ? n : 0,
                e.key === 'ArrowUp' ? -n : e.key === 'ArrowDown' ? n : 0,
            );
            commit();
        }
    };
    board.onkeyup = (e) => {
        if (e.code === 'Space') space = false;
    };
    board.onblur = () => {
        space = false;
    };
    new ResizeObserver(draw).observe(board);
}
