"use strict";
var Workspace;
(function (Workspace) {
    const ctx = Workspace.drawingContext(Workspace.board);
    const screen = () => ({ x: Workspace.board.clientWidth / 2, y: Workspace.board.clientHeight / 2 });
    const local = (e) => {
        const b = Workspace.board.getBoundingClientRect();
        return { x: e.clientX - b.left, y: e.clientY - b.top };
    };
    const world = (p) => ({
        x: (p.x - screen().x) / Workspace.view.z + Workspace.view.x,
        y: (p.y - screen().y) / Workspace.view.z + Workspace.view.y,
    });
    const snap = (n) => (Workspace.drawing.snap ? Math.round(n / 20) * 20 : Workspace.round(n));
    const bound = (n) => Workspace.clamp(n, -100000, 100000);
    const pointers = new Map();
    let pinch;
    let space = false;
    let hover;
    let drag;
    Workspace.busyBoard = () => !!drag || !!pinch;
    function stop() {
        if (drag && !Workspace.demo)
            Workspace.cancelEdit();
        drag = undefined;
        pinch = undefined;
        Workspace.origin = undefined;
        hover = undefined;
        space = false;
        pointers.clear();
    }
    Workspace.stop = stop;
    function zoom(z, anchor = screen(), at = world(anchor)) {
        Workspace.view.z = Workspace.clamp(z, 0.1, 4);
        Workspace.view.x = bound(at.x - (anchor.x - screen().x) / Workspace.view.z);
        Workspace.view.y = bound(at.y - (anchor.y - screen().y) / Workspace.view.z);
        draw();
    }
    Workspace.zoom = zoom;
    function fit() {
        const b = Workspace.area(Workspace.drawing.items, Workspace.indexOf(Workspace.drawing.items));
        Object.assign(Workspace.view, Workspace.center(b));
        Workspace.view.z = Workspace.drawing.items.length
            ? Workspace.clamp(Math.min((Workspace.board.clientWidth - 70) / (b.w || 1), (Workspace.board.clientHeight - 70) / (b.h || 1)), 0.1, 1)
            : 1;
        draw();
    }
    Workspace.fit = fit;
    function handles(items) {
        if (!items.length)
            return [];
        const b = Workspace.geometry(items), c = Workspace.center(b);
        const points = [{ x: b.x + b.w, y: b.y + b.h }];
        if (items.length === 1)
            points.push({ x: c.x, y: b.y - 24 / Workspace.view.z });
        return points.map((p) => Workspace.rotate(p, c, items.length === 1 && items[0] ? Workspace.rad(items[0]) : 0));
    }
    function outline(b) {
        const s = 4 / Workspace.view.z;
        ctx.strokeRect(b.x - s, b.y - s, b.w + 2 * s, b.h + 2 * s);
    }
    function dot(p) {
        ctx.beginPath();
        ctx.arc(p.x, p.y, 6 / Workspace.view.z, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
    }
    let frame = 0;
    function draw() {
        if (frame)
            return;
        frame = requestAnimationFrame(() => {
            frame = 0;
            const w = Workspace.board.clientWidth, h = Workspace.board.clientHeight, z = Workspace.view.z;
            const ratio = Math.min(2, window.devicePixelRatio || 1, 8192 / Math.max(w, h), Math.sqrt(16000000 / (w * h)));
            if (!w || !h)
                return;
            if (Workspace.board.width !== Math.round(w * ratio) || Workspace.board.height !== Math.round(h * ratio)) {
                Workspace.board.width = Math.round(w * ratio);
                Workspace.board.height = Math.round(h * ratio);
            }
            ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
            ctx.clearRect(0, 0, w, h);
            ctx.translate(w / 2, h / 2);
            ctx.scale(z, z);
            ctx.translate(-Workspace.view.x, -Workspace.view.y);
            Workspace.el('zoom').textContent = Math.round(z * 100) + '%';
            const map = Workspace.indexOf(Workspace.drawing.items);
            if (Workspace.drawing.grid)
                Workspace.grid(ctx, { x: Workspace.view.x - w / (2 * z), y: Workspace.view.y - h / (2 * z), w: w / z, h: h / z }, z);
            Workspace.paint(ctx, Workspace.drawing.items, map);
            ctx.strokeStyle = '#1868cb';
            ctx.lineWidth = 1.6 / z;
            ctx.fillStyle = 'white';
            const list = Workspace.picked(), items = Workspace.movable();
            for (const i of list)
                outline(Workspace.box(i, map));
            if (items.length > 1)
                outline(Workspace.geometry(items));
            handles(items).forEach(dot);
            if (Workspace.origin) {
                outline(Workspace.rotated(Workspace.origin));
                Workspace.pins(Workspace.origin).forEach(dot);
            }
            if (hover) {
                ctx.fillStyle = '#a6eaca';
                Workspace.pins(hover).forEach(dot);
            }
            if (drag) {
                if (drag.type === 'range') {
                    const b = Workspace.extent([drag.start, drag.last]);
                    ctx.fillStyle = 'rgba(51,125,230,.12)';
                    ctx.fillRect(b.x, b.y, b.w, b.h);
                    ctx.strokeRect(b.x, b.y, b.w, b.h);
                }
                else if (drag.type === 'line' || drag.type === 'ink')
                    Workspace.path(ctx, drag.path);
            }
        });
    }
    Workspace.draw = draw;
    function hitAt(p, connect = false) {
        const map = Workspace.indexOf(Workspace.drawing.items);
        return Workspace.drawing.items
            .slice()
            .reverse()
            .find((i) => !i.locked && (!connect || Workspace.target(i)) && Workspace.hit(i, p, map, (connect ? 10 : 4) / Workspace.view.z));
    }
    function place(p) {
        if (requireDemoLogin())
            return;
        const kind = Workspace.tool;
        const w = kind === 'icon' ? 140 : kind === 'text' ? 200 : kind === 'frame' ? 320 : 140;
        const h = kind === 'icon' ? 120 : kind === 'text' ? 60 : kind === 'frame' ? 220 : 80;
        const created = Workspace.item(kind, Workspace.clamp(snap(p.x - w / 2), -100000, 100000 - w), Workspace.clamp(snap(p.y - h / 2), -100000, 100000 - h), Object.assign({ w, h }, (kind === 'icon' && Workspace.icon ? { icon: Workspace.icon, text: Workspace.catalog[Workspace.icon][0] } : {})));
        Workspace.tool = 'select';
        if (kind === 'text') {
            Workspace.refresh();
            Workspace.editText(created, true);
            return;
        }
        if (kind === 'frame')
            Workspace.drawing.items.unshift(created);
        else
            Workspace.drawing.items.push(created);
        Workspace.select(created);
        Workspace.commit();
    }
    Workspace.place = place;
    Workspace.board.onpointerdown = (e) => {
        if (e.button !== 0 && e.button !== 1)
            return;
        const pos = local(e), p = world(pos);
        Workspace.board.focus({ preventScroll: true });
        Workspace.board.setPointerCapture(e.pointerId);
        pointers.set(e.pointerId, pos);
        if (pointers.size >= 2) {
            if (drag && !Workspace.demo)
                Workspace.cancelEdit();
            drag = undefined;
            Workspace.origin = undefined;
            const [a, b] = Array.from(pointers.values());
            if (!a || !b)
                return;
            pinch = { initial: world(Workspace.center(Workspace.extent([a, b]))), distance: Math.max(1, Workspace.dist(a, b)), zoom: Workspace.view.z };
            draw();
            return;
        }
        const hitItem = hitAt(p);
        let type = Workspace.tool;
        const handle = handles(Workspace.movable()).findIndex((q) => Workspace.dist(q, p) < 12 / Workspace.view.z);
        if (space || Workspace.tool === 'pan' || e.button === 1)
            type = 'pan';
        else if (Workspace.tool === 'select' || Workspace.tool === 'range') {
            if (Workspace.tool === 'select' && handle >= 0)
                type = handle === 0 ? 'resize' : 'rotate';
            else if (Workspace.tool === 'select' && hitItem) {
                if (Workspace.demo) {
                    requireDemoLogin();
                    return;
                }
                const wasSelected = Workspace.selected.has(hitItem.id);
                if (!wasSelected || Workspace.multi || e.shiftKey)
                    Workspace.select(hitItem, Workspace.multi || e.shiftKey);
                type = Workspace.selected.has(hitItem.id) && (e.pointerType !== 'touch' || wasSelected) ? 'move' : 'tap';
            }
            else
                type = Workspace.tool === 'select' && e.pointerType === 'touch' ? 'pan' : 'range';
        }
        if (Workspace.demo && type !== 'pan') {
            if (type === 'range')
                type = 'pan';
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
            original: Workspace.movable().map((i) => (Object.assign({}, i))),
            plus: Workspace.multi || e.shiftKey,
            moved: false,
        };
        Workspace.refresh();
    };
    function changeDrag(d, p, pos) {
        const dx = p.x - d.start.x, dy = p.y - d.start.y;
        if (Workspace.dist(pos, d.pos) < 3 && !d.moved)
            return;
        d.moved = true;
        d.last = p;
        if (d.type === 'pan') {
            Workspace.view.x = bound(Workspace.view.x - dx);
            Workspace.view.y = bound(Workspace.view.y - dy);
        }
        else if (d.type === 'ink') {
            const last = d.path[d.path.length - 1];
            if (last && d.path.length < 20000 && Workspace.dist(last, p) > 2 / Workspace.view.z)
                d.path.push(p);
        }
        else if (d.type === 'line')
            d.path = [d.start, p];
        else if (d.original.length && ['move', 'resize', 'rotate'].includes(d.type)) {
            const items = Workspace.movable();
            if (!items[0])
                return;
            items.forEach((i, k) => Object.assign(i, d.original[k]));
            const b = Workspace.geometry(d.original), c = Workspace.center(b);
            if (d.type === 'move')
                Workspace.move(items, snap(b.x + dx) - b.x, snap(b.y + dy) - b.y);
            else if (d.type === 'rotate')
                items[0].angle = Workspace.round((Math.atan2(p.y - c.y, p.x - c.x) * 180) / Math.PI + 90);
            else {
                const q = Workspace.rotate(p, c, items.length === 1 ? -Workspace.rad(items[0]) : 0);
                const a = Workspace.clamp(snap(q.x - b.x) / b.w, 0.01, 1000), v = Workspace.clamp(snap(q.y - b.y) / b.h, 0.01, 1000);
                const uniform = items.length > 1 || items[0].icon;
                Workspace.resize(items, b, uniform ? Math.max(a, v) : a, uniform ? Math.max(a, v) : v);
            }
        }
        draw();
    }
    Workspace.board.onpointermove = (e) => {
        const pos = local(e), p = world(pos);
        if (Workspace.tool === 'edge') {
            hover = hitAt(p, true);
            draw();
        }
        if (!pointers.has(e.pointerId))
            return;
        pointers.set(e.pointerId, pos);
        if (pinch && pointers.size === 2) {
            const [a, b] = Array.from(pointers.values());
            if (!a || !b)
                return;
            zoom((pinch.zoom * Workspace.dist(a, b)) / pinch.distance, Workspace.center(Workspace.extent([a, b])), pinch.initial);
        }
        else if (drag)
            changeDrag(drag, p, pos);
    };
    function range(d) {
        const b = Workspace.extent([d.start, d.last]), map = Workspace.indexOf(Workspace.drawing.items);
        if (!d.plus || Workspace.picked().some((i) => i.locked))
            Workspace.selected.clear();
        for (const group of Workspace.units(Workspace.drawing.items)) {
            const a = Workspace.area(group, map);
            if (!group.some((i) => i.locked) && Workspace.inside(a, b) && Workspace.inside({ x: a.x + a.w, y: a.y + a.h }, b))
                group.forEach((i) => Workspace.selected.add(i.id));
        }
        Workspace.tool = 'select';
    }
    Workspace.board.onpointerup = (e) => {
        if (!pointers.delete(e.pointerId))
            return;
        if (pinch) {
            if (!pointers.size)
                pinch = undefined;
            return;
        }
        if (!drag)
            return;
        const d = drag, pos = local(e), p = world(pos);
        drag = undefined;
        if (d.type !== 'pan')
            changeDrag(d, p, pos);
        if (d.type === 'range')
            range(d);
        else if (d.type === 'edge') {
            const i = hitAt(p, true);
            if (d.moved && !Workspace.origin)
                Workspace.origin = hitAt(d.start, true);
            if (i && Workspace.origin && i !== Workspace.origin) {
                const line = Workspace.edge(Workspace.origin, i);
                Workspace.drawing.items.push(line);
                Workspace.select(line);
                Workspace.origin = hover = undefined;
                Workspace.tool = 'select';
            }
            else
                Workspace.origin = i;
        }
        else if (d.type === 'ink' || d.type === 'line') {
            if (d.path.length > 1) {
                const b = Workspace.extent(d.path);
                b.x = Workspace.round(b.x);
                b.y = Workspace.round(b.y);
                b.w = Math.max(Workspace.round(b.w), 1);
                b.h = Math.max(Workspace.round(b.h), 1);
                const points = d.path.map((q) => [Workspace.clamp(Workspace.round((q.x - b.x) / b.w), 0, 1), Workspace.clamp(Workspace.round((q.y - b.y) / b.h), 0, 1)]);
                const line = Workspace.item(d.type, b.x, b.y, Object.assign(Object.assign(Object.assign({}, b), { points }), (d.type === 'line'
                    ? { arrow: 'none' }
                    : { stroke: Workspace.field('pen-color').value, weight: Number(Workspace.field('pen-width').value) })));
                Workspace.drawing.items.push(line);
                Workspace.select(line);
                if (d.type === 'line')
                    Workspace.tool = 'select';
            }
        }
        else if (!['tap', 'move', 'resize', 'rotate', 'pan'].includes(d.type)) {
            place(p);
            return;
        }
        else if (d.type === 'pan' && !d.moved && Workspace.tool === 'select')
            Workspace.selected.clear();
        Workspace.commit();
    };
    Workspace.board.onpointercancel = () => {
        stop();
        Workspace.refresh();
    };
    Workspace.board.onlostpointercapture = (e) => {
        if (pointers.has(e.pointerId)) {
            stop();
            Workspace.refresh();
        }
    };
    Workspace.board.ondblclick = (e) => {
        const i = hitAt(world(local(e)));
        if (i && Workspace.tool === 'select') {
            Workspace.select(i);
            Workspace.refresh();
            Workspace.editText(i);
        }
    };
    Workspace.board.onwheel = (e) => {
        if (e.ctrlKey || e.metaKey || Workspace.busyBoard())
            return;
        e.preventDefault();
        const k = (e.deltaMode ? 20 : 1) / Workspace.view.z;
        Workspace.view.x = bound(Workspace.view.x + e.deltaX * k);
        Workspace.view.y = bound(Workspace.view.y + e.deltaY * k);
        draw();
    };
    Workspace.board.onkeydown = (e) => {
        if (e.isComposing || e.keyCode === 229)
            return;
        if (e.key === 'Escape') {
            stop();
            Workspace.selected.clear();
            Workspace.tool = 'select';
            Workspace.refresh();
            return;
        }
        if (e.code === 'Space') {
            e.preventDefault();
            space = true;
            return;
        }
        if (Workspace.busyBoard())
            return;
        const shortcuts = {
            s: 'save',
            z: e.shiftKey ? 'redo' : 'undo',
            a: 'all',
            c: 'copy',
            v: 'paste',
            d: 'duplicate',
            g: e.shiftKey ? 'ungroup' : 'group',
        };
        const action = e.ctrlKey || e.metaKey ? shortcuts[e.key.toLowerCase()] : e.key === 'Delete' ? 'delete' : '';
        if (action) {
            e.preventDefault();
            Workspace.command(action);
            return;
        }
        if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key) && Workspace.movable().length) {
            e.preventDefault();
            const n = e.shiftKey ? 10 : 1;
            Workspace.move(Workspace.movable(), e.key === 'ArrowLeft' ? -n : e.key === 'ArrowRight' ? n : 0, e.key === 'ArrowUp' ? -n : e.key === 'ArrowDown' ? n : 0);
            Workspace.commit();
        }
    };
    Workspace.board.onkeyup = (e) => {
        if (e.code === 'Space')
            space = false;
    };
    Workspace.board.onblur = () => {
        space = false;
    };
    new ResizeObserver(draw).observe(Workspace.board);
})(Workspace || (Workspace = {}));
