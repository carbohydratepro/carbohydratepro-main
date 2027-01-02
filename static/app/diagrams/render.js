"use strict";
var Workspace;
(function (Workspace) {
    Workspace.indexOf = (items) => new Map(items.map((i) => [i.id, i]));
    Workspace.dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
    Workspace.rad = (i) => (i.angle * Math.PI) / 180;
    function rotate(p, c, angle) {
        const cos = Math.cos(angle), sin = Math.sin(angle);
        return { x: c.x + (p.x - c.x) * cos - (p.y - c.y) * sin, y: c.y + (p.x - c.x) * sin + (p.y - c.y) * cos };
    }
    Workspace.rotate = rotate;
    function bounds(boxes) {
        if (!boxes.length)
            return { x: 0, y: 0, w: 0, h: 0 };
        let x = Infinity, y = Infinity, right = -Infinity, bottom = -Infinity;
        for (const b of boxes) {
            x = Math.min(x, b.x);
            y = Math.min(y, b.y);
            right = Math.max(right, b.x + b.w);
            bottom = Math.max(bottom, b.y + b.h);
        }
        return { x, y, w: right - x, h: bottom - y };
    }
    Workspace.bounds = bounds;
    function extent(ps) {
        return bounds(ps.map((p) => ({ x: p.x, y: p.y, w: 0, h: 0 })));
    }
    Workspace.extent = extent;
    function rotated(i) {
        const cos = Math.abs(Math.cos(Workspace.rad(i))), sin = Math.abs(Math.sin(Workspace.rad(i)));
        const w = i.w * cos + i.h * sin, h = i.h * cos + i.w * sin;
        return { x: i.x + (i.w - w) / 2, y: i.y + (i.h - h) / 2, w, h };
    }
    Workspace.rotated = rotated;
    function pins(i) {
        const c = Workspace.center(i);
        return [
            { x: i.x, y: c.y },
            { x: i.x + i.w, y: c.y },
            { x: c.x, y: i.y },
            { x: c.x, y: i.y + i.h },
        ].map((p) => rotate(p, c, Workspace.rad(i)));
    }
    Workspace.pins = pins;
    function nearest(i, other) {
        var _a;
        const c = Workspace.center(other);
        return (_a = pins(i).sort((a, b) => Workspace.dist(a, c) - Workspace.dist(b, c))[0]) !== null && _a !== void 0 ? _a : Workspace.center(i);
    }
    function route(i, map) {
        if (i.points)
            return i.points.map(([x, y]) => rotate({ x: i.x + x * i.w, y: i.y + y * i.h }, Workspace.center(i), Workspace.rad(i)));
        const a = Workspace.reference(map, i.start), b = Workspace.reference(map, i.end);
        const start = nearest(a, b), end = nearest(b, a);
        if (i.route === 'straight')
            return [start, end];
        const x = (start.x + end.x) / 2, y = (start.y + end.y) / 2;
        return Math.abs(end.x - start.x) >= Math.abs(end.y - start.y)
            ? [start, { x, y: start.y }, { x, y: end.y }, end]
            : [start, { x: start.x, y }, { x: end.x, y }, end];
    }
    Workspace.route = route;
    function caption(i, ps) {
        const m = Workspace.center(extent(ps)), w = Math.max(64, Math.min(360, (i.text.length + 1) * i.font)), h = i.font * 2.7;
        return { x: m.x - w / 2, y: m.y - h / 2, w, h };
    }
    function box(i, map) {
        if (Workspace.target(i))
            return rotated(i);
        const ps = route(i, map);
        return i.text ? bounds([extent(ps), caption(i, ps)]) : extent(ps);
    }
    Workspace.box = box;
    function area(items, map) {
        return bounds(items.map((i) => box(i, map)));
    }
    Workspace.area = area;
    function inside(p, b, pad = 0) {
        return p.x >= b.x - pad && p.x <= b.x + b.w + pad && p.y >= b.y - pad && p.y <= b.y + b.h + pad;
    }
    Workspace.inside = inside;
    function hit(i, p, map, pad) {
        if (Workspace.target(i)) {
            const q = rotate(p, Workspace.center(i), -Workspace.rad(i));
            return inside(q, i, pad) && (i.kind !== 'frame' || !inside(q, i, -pad - i.weight));
        }
        const ps = route(i, map);
        if (i.text && inside(p, caption(i, ps)))
            return true;
        return ps.some((a, k) => {
            if (k === 0)
                return false;
            const b = ps[k - 1];
            if (!b)
                return false;
            const dx = b.x - a.x, dy = b.y - a.y;
            const t = Workspace.clamp(((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy || 1), 0, 1);
            return Workspace.dist(p, { x: a.x + t * dx, y: a.y + t * dy }) <= pad + i.weight / 2;
        });
    }
    Workspace.hit = hit;
    function grid(ctx, b, z) {
        const step = z < 0.4 ? 100 : 20;
        ctx.save();
        ctx.lineWidth = 1 / z;
        ctx.strokeStyle = '#e4eaf2';
        ctx.beginPath();
        for (let x = Math.floor(b.x / step) * step; x <= b.x + b.w; x += step) {
            ctx.moveTo(x, b.y);
            ctx.lineTo(x, b.y + b.h);
        }
        for (let y = Math.floor(b.y / step) * step; y <= b.y + b.h; y += step) {
            ctx.moveTo(b.x, y);
            ctx.lineTo(b.x + b.w, y);
        }
        ctx.stroke();
        ctx.restore();
    }
    Workspace.grid = grid;
    function path(ctx, ps) {
        ctx.beginPath();
        if (!ps[0])
            return;
        ctx.moveTo(ps[0].x, ps[0].y);
        for (const [j, point] of ps.entries())
            if (j)
                ctx.lineTo(point.x, point.y);
        ctx.stroke();
    }
    Workspace.path = path;
    function arrow(ctx, a, b, i) {
        ctx.save();
        ctx.translate(b.x, b.y);
        ctx.rotate(Math.atan2(b.y - a.y, b.x - a.x));
        const l = 8 + i.weight * 1.5;
        ctx.beginPath();
        ctx.moveTo(1, 0);
        ctx.lineTo(-l, l * 0.48);
        ctx.lineTo(-l, -l * 0.48);
        ctx.fillStyle = i.stroke;
        ctx.fill();
        ctx.restore();
    }
    // 固定パスは自作の汎用記号。ファイル内の文字列をパスとして扱わない。
    const glyphs = {
        person: 'M32 10a10 10 0 1 0 .1 0 M13 53v-4q0-12 19-12t19 12v4Z',
        display: 'M10 13H54V44H10Z M32 44V52 M22 52H42',
        rack: 'M12 12H52V28H12Z M12 36H52V52H12Z M19 20h3 M19 44h3 M32 20h12 M32 44h12',
        box: 'M32 9L54 21V44L32 55L10 44V21Z M10 21L32 33L54 21 M32 33V55 M21 15L43 27',
        nodes: 'M25 9H39V23H25Z M32 23V32H13V41 M32 32H51V41 M6 41H20V55H6Z M44 41H58V55H44Z',
        db: 'M13 18a19 8 0 1 0 38 0a19 8 0 1 0-38 0 M13 18V46a19 8 0 0 0 38 0V18 M13 32a19 8 0 0 0 38 0',
        cloud: 'M20 48a12 12 0 0 1-2-24a15 15 0 0 1 29 3a10 10 0 0 1-2 21Z',
        code: 'M20 19L7 32L20 45 M44 19L57 32L44 45 M38 11L26 53',
    };
    function symbol(ctx, icon, x, y, side) {
        const [, type, category] = Workspace.catalog[icon];
        const colors = {
            コンピュート: '#ba560d',
            データベース: '#2563a3',
            ネットワーク: '#6551af',
            ストレージ: '#217961',
            メッセージ: '#ad3666',
        };
        ctx.save();
        ctx.translate(x, y);
        ctx.scale(side / 64, side / 64);
        ctx.fillStyle = colors[category] || '#385577';
        ctx.beginPath();
        ctx.roundRect(0, 0, 64, 64, 12);
        ctx.fill();
        ctx.setLineDash([]);
        ctx.lineWidth = 3;
        ctx.strokeStyle = 'white';
        ctx.stroke(new Path2D(glyphs[type]));
        ctx.restore();
    }
    function write(ctx, i, b) {
        if (!i.text || b.w <= 0 || b.h <= 0)
            return;
        const step = i.font * 1.25;
        ctx.save();
        ctx.beginPath();
        ctx.rect(b.x, b.y, b.w, b.h);
        ctx.clip();
        ctx.font = (i.bold ? 'bold ' : '') + i.font + 'px sans-serif';
        ctx.textAlign = i.align;
        ctx.textBaseline = 'middle';
        ctx.fillStyle = i.color;
        const lines = [];
        let s = '', width = 0;
        for (const ch of i.text) {
            const cw = ctx.measureText(ch).width;
            if (ch === '\n' || (s && width + cw > b.w)) {
                lines.push(s);
                s = '';
                width = 0;
                if (ch === '\n')
                    continue;
            }
            s += ch;
            width += cw;
        }
        lines.push(s);
        const x = b.x + (i.align === 'left' ? 0 : i.align === 'center' ? b.w / 2 : b.w);
        const y = b.y + Math.max(i.font / 2, (b.h - (lines.length - 1) * step) / 2);
        lines.forEach((line, k) => ctx.fillText(line, x, y + k * step, b.w));
        ctx.restore();
    }
    function shape(ctx, i) {
        const { w, h, kind } = i;
        const d = Math.min(14, w / 4, h / 4);
        ctx.translate(i.x + w / 2, i.y + h / 2);
        ctx.rotate(Workspace.rad(i));
        ctx.translate(-w / 2, -h / 2);
        let t = 0, bottom = 0;
        ctx.beginPath();
        switch (kind) {
            case 'text':
            case 'icon':
                break;
            case 'ellipse':
                ctx.ellipse(w / 2, h / 2, w / 2, h / 2, 0, 0, 2 * Math.PI);
                break;
            case 'triangle':
                ctx.moveTo(w / 2, 0);
                ctx.lineTo(w, h);
                ctx.lineTo(0, h);
                ctx.closePath();
                t = h * 0.36;
                break;
            case 'diamond':
                ctx.moveTo(w / 2, 0);
                ctx.lineTo(w, h / 2);
                ctx.lineTo(w / 2, h);
                ctx.lineTo(0, h / 2);
                ctx.closePath();
                break;
            case 'cylinder':
                ctx.ellipse(w / 2, d, w / 2, d, 0, Math.PI, Math.PI * 2);
                ctx.lineTo(w, h - d);
                ctx.ellipse(w / 2, h - d, w / 2, d, 0, 0, Math.PI);
                ctx.closePath();
                t = 2 * d;
                bottom = d;
                break;
            case 'bubble':
                ctx.moveTo(0, 0);
                ctx.lineTo(w, 0);
                ctx.lineTo(w, h - d);
                ctx.lineTo(w * 0.4, h - d);
                ctx.lineTo(w * 0.22, h);
                ctx.lineTo(w * 0.25, h - d);
                ctx.lineTo(0, h - d);
                ctx.closePath();
                bottom = d;
                break;
            case 'note':
                ctx.moveTo(0, 0);
                ctx.lineTo(w - d, 0);
                ctx.lineTo(w, d);
                ctx.lineTo(w, h);
                ctx.lineTo(0, h);
                ctx.closePath();
                break;
            default:
                ctx.roundRect(0, 0, w, h, kind === 'round' ? d : 0);
        }
        if (i.fill !== 'none')
            ctx.fill();
        ctx.stroke();
        if (kind === 'note')
            path(ctx, [
                { x: w - d, y: 0 },
                { x: w - d, y: d },
                { x: w, y: d },
            ]);
        if (kind === 'cylinder') {
            ctx.beginPath();
            ctx.ellipse(w / 2, d, w / 2, d, 0, 0, Math.PI);
            ctx.stroke();
        }
        if (i.icon) {
            const side = Math.min(w, h * 0.6);
            symbol(ctx, i.icon, (w - side) / 2, 0, side);
            t = side + 2;
        }
        write(ctx, i, { x: 4, y: t, w: w - 8, h: h - t - bottom });
    }
    function paint(ctx, items, map) {
        for (const i of items) {
            ctx.save();
            ctx.globalAlpha = i.alpha;
            ctx.lineCap = 'round';
            ctx.lineJoin = 'round';
            ctx.strokeStyle = i.stroke;
            ctx.lineWidth = i.weight;
            if (i.dashed)
                ctx.setLineDash([6, 6]);
            if (i.fill !== 'none')
                ctx.fillStyle = i.fill;
            if (Workspace.target(i))
                shape(ctx, i);
            else {
                const ps = route(i, map);
                path(ctx, ps);
                const first = ps[0], end = ps[ps.length - 1];
                if (first && end && i.arrow && i.arrow !== 'none') {
                    arrow(ctx, ps
                        .slice()
                        .reverse()
                        .find((p) => Workspace.dist(p, end) > 0) || first, end, i);
                    if (i.arrow === 'both')
                        arrow(ctx, ps.find((p) => Workspace.dist(p, first) > 0) || end, first, i);
                }
                if (i.text) {
                    const b = caption(i, ps);
                    ctx.fillStyle = 'white';
                    ctx.fillRect(b.x, b.y, b.w, b.h);
                    write(ctx, i, b);
                }
            }
            ctx.restore();
        }
    }
    Workspace.paint = paint;
})(Workspace || (Workspace = {}));
