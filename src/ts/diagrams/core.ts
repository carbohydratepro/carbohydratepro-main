namespace Workspace {
    export type Point = { x: number; y: number };
    export type Box = Point & { w: number; h: number };
    export const shapes = {
        rect: '四角',
        round: '角丸四角',
        ellipse: '楕円',
        diamond: 'ひし形',
        triangle: '三角',
        cylinder: '円柱',
        note: '付箋',
        frame: '囲み枠',
        bubble: '吹き出し',
        text: '文字',
        line: '直線',
        ink: 'ペン',
        edge: '接続線',
        icon: '記号',
    };
    export type Kind = keyof typeof shapes;
    // 記号は表示名・汎用ピクトグラム・分類の組。外部素材やURLを保持しない。
    export const catalog = {
        user: ['利用者', 'person', '基本'],
        device: ['端末', 'display', '基本'],
        server: ['サーバー', 'rack', '基本'],
        storage: ['ストレージ', 'box', '基本'],
        network: ['ネットワーク', 'nodes', '基本'],
        database: ['データベース', 'db', '基本'],
        cloud: ['クラウド', 'cloud', '基本'],
        ec2: ['EC2', 'rack', 'コンピュート'],
        lightsail: ['Lightsail', 'display', 'コンピュート'],
        lambda: ['Lambda', 'code', 'コンピュート'],
        s3: ['S3', 'box', 'ストレージ'],
        rds: ['RDS', 'db', 'データベース'],
        dynamodb: ['DynamoDB', 'db', 'データベース'],
        vpc: ['VPC', 'cloud', 'ネットワーク'],
        alb: ['Application Load Balancer', 'nodes', 'ネットワーク'],
        route53: ['Route 53', 'nodes', 'ネットワーク'],
        cloudfront: ['CloudFront', 'cloud', 'ネットワーク'],
        apigateway: ['API Gateway', 'code', 'ネットワーク'],
        sqs: ['SQS', 'rack', 'メッセージ'],
    } as const;
    export type Icon = keyof typeof catalog;
    export interface Item extends Box {
        id: string;
        kind: Kind;
        angle: number;
        text: string;
        font: number;
        bold: boolean;
        align: 'left' | 'center' | 'right';
        stroke: string;
        fill: string;
        color: string;
        weight: number;
        dashed: boolean;
        alpha: number;
        locked: boolean;
        group: string | null;
        icon?: Icon;
        points?: [number, number][];
        start?: string;
        end?: string;
        route?: 'straight' | 'elbow';
        arrow?: 'none' | 'end' | 'both';
    }
    export interface Drawing {
        format: 'workspace';
        version: 1;
        title: string;
        grid: boolean;
        snap: boolean;
        items: Item[];
    }
    export function empty(): Drawing {
        return { format: 'workspace', version: 1, title: '無題の図', grid: true, snap: true, items: [] };
    }
    export function uid(): string {
        return Array.from(crypto.getRandomValues(new Uint32Array(4)), (v) => v.toString(36)).join('-');
    }
    export function item(kind: Kind, x: number, y: number, options: Partial<Item> = {}): Item {
        const clear = ['frame', 'text', 'icon'].includes(kind);
        return {
            id: uid(),
            kind,
            x,
            y,
            w: 140,
            h: 80,
            text: '',
            font: 16,
            bold: false,
            align: 'center',
            stroke: '#395880',
            fill: clear ? 'none' : kind === 'note' ? '#fff2b5' : '#eaf2ff',
            color: '#1d3450',
            weight: 2,
            dashed: kind === 'frame',
            alpha: 1,
            angle: 0,
            locked: false,
            group: null,
            ...options,
        };
    }
    export function edge(a: Item, b: Item): Item {
        return item('edge', 0, 0, { start: a.id, end: b.id, route: 'elbow', arrow: 'end', font: 14 });
    }
    export function sample(): Drawing {
        const doc = empty();
        doc.title = 'Webアプリの構成図';
        const nodes = (['user', 'cloudfront', 'ec2', 'rds'] as Icon[]).map((icon, i) =>
            item('icon', i * 200, 0, { icon, text: catalog[icon][0], w: 120, h: 100 }),
        );
        doc.items = [
            item('frame', 360, -60, { w: 400, h: 200, stroke: '#508874' }),
            item('text', 380, -52, {
                w: 220,
                h: 36,
                text: 'VPC  /  東京リージョン',
                bold: true,
                align: 'left',
                color: '#286c59',
            }),
            item('text', 0, -130, { w: 500, h: 52, font: 26, text: doc.title, bold: true, align: 'left' }),
            ...nodes,
            ...nodes.slice(1).map((n, i) => {
                const previous = nodes[i];
                if (!previous) throw new Error("接続元がありません");
                return edge(previous, n);
            }),
            item('note', 380, 190, { w: 180, h: 80, text: 'アプリケーション\nサーバー', stroke: '#c39b30' }),
            item('round', 600, 190, { w: 160, h: 80, text: '顧客データ', fill: '#dcf5ee', stroke: '#508874' }),
        ];
        return doc;
    }
    export const maxBytes = 1024 * 1024;
    export const size = (str: string): number => new TextEncoder().encode(str).length;
    export const round = (n: number): number => Math.round(n * 1000) / 1000;
    export const clamp = (n: number, min: number, max: number): number => Math.min(max, Math.max(min, n));
    export const center = (b: Box): Point => ({ x: b.x + b.w / 2, y: b.y + b.h / 2 });
    export const target = (i: Item): boolean => !['edge', 'line', 'ink'].includes(i.kind);
    export const label = (i: Item): string => i.text || (i.icon ? catalog[i.icon][0] : shapes[i.kind]);
    export function subset(items: Item[], ids: Set<string>): Item[] {
        return items.filter((i) => (i.kind === 'edge'
            ? i.start !== undefined && i.end !== undefined && ids.has(i.start) && ids.has(i.end)
            : ids.has(i.id)));
    }
    // 編集確定前のチェック。サーバーは独立して全項目を検証する。
    export function problem(doc: Drawing, data: string): string {
        if (!doc.title.trim() || Array.from(doc.title).length > 100 || /[\x00-\x1f\uD800-\uDFFF]/u.test(doc.title))
            return '図の名前を1～100文字で入力してください。';
        const groups = new Set(doc.items.map((i) => i.group).filter(Boolean));
        if (doc.items.length + groups.size > 1000) return 'グループを含めて1,000要素までです。';
        let points = 0,
            chars = 0;
        for (const i of doc.items) {
            points += i.points?.length || 0;
            const len = Array.from(i.text).length;
            chars += len;
            if (len > 2000 || chars > 50000 || /[\x00-\x08\x0b-\x1f\uD800-\uDFFF]/u.test(i.text))
                return '文字は1要素2,000文字、合計50,000文字までです。制御文字は使えません。';
            if (
                ![i.x, i.y, i.w, i.h, i.font, i.angle, i.alpha, i.weight].every(Number.isFinite) ||
                i.x < -100000 ||
                i.y < -100000 ||
                i.w < 1 ||
                i.h < 1 ||
                i.x + i.w > 100000 ||
                i.y + i.h > 100000
            )
                return '作図範囲は各方向100,000までです。位置やサイズを調整してください。';
        }
        if (points > 20000) return '線の合計が20,000点を超えます。線を減らしてください。';
        return size(data) > maxBytes ? '図は1 MiBまでです。内容を減らしてください。' : '';
    }
    export const el = <T extends HTMLElement = HTMLElement>(id: string): T =>
        document.getElementById('ws-' + id) as T;
    export const field = (id: string): HTMLInputElement => el<HTMLInputElement>(id);
    export const dialog = (id: string): HTMLDialogElement => el<HTMLDialogElement>(id);
    export const root = el('root');
    export const demo = root.dataset.demo === 'yes';
    export const base = workspaceBase();
    function workspaceBase(): string {
        const url = root.dataset.base;
        if (!url || new URL(url, location.href).origin !== location.origin)
            throw new Error('Workspace URL is missing or invalid');
        return url;
    }
    export function drawingContext(canvas: HTMLCanvasElement): CanvasRenderingContext2D {
        const context = canvas.getContext('2d');
        if (!context) throw new Error('描画領域を準備できませんでした。');
        return context;
    }
    export function reference<T>(map: ReadonlyMap<string, T>, id: string | undefined): T {
        const value = id ? map.get(id) : undefined;
        if (value === undefined) throw new Error('参照先の図形が見つかりません。');
        return value;
    }
    export class Failure extends Error {
        constructor(
            public status: number,
            message: string,
        ) {
            super(message);
        }
    }
    let token = root.querySelector<HTMLInputElement>('[name=csrfmiddlewaretoken]')?.value || '';
    let locked = false;
    export function lock(): void {
        locked = true;
        document.body.classList.add('ws-locked');
        if (!dialog('lock').open) dialog('lock').showModal();
    }
    type Saved = { url: string; revision: number };
    type Deleted = { deleted: true };
    type Preview = { preview: Drawing };
    type Session = { csrf: string };
    type Reply = Saved | Deleted | Preview | Session;
    function record(value: unknown): value is Record<string, unknown> {
        return !!value && typeof value === 'object' && !Array.isArray(value);
    }
    function previewItem(value: unknown): value is Item {
        if (!record(value) || typeof value.kind !== 'string' || !Object.prototype.hasOwnProperty.call(shapes, value.kind)) return false;
        if (!['x', 'y', 'w', 'h', 'angle', 'font', 'weight', 'alpha'].every(k => Number.isFinite(value[k]))
            || !['id', 'text', 'stroke', 'fill', 'color'].every(k => typeof value[k] === 'string')
            || !['bold', 'locked', 'dashed'].every(k => typeof value[k] === 'boolean')
            || (value.group !== null && typeof value.group !== 'string')
            || !['left', 'center', 'right'].some(a => value.align === a)) return false;
        if (value.kind === 'icon' || 'icon' in value) {
            if (typeof value.icon !== 'string' || !Object.prototype.hasOwnProperty.call(catalog, value.icon)) return false;
        }
        if (value.kind === 'edge' || 'start' in value || 'end' in value) {
            if (typeof value.start !== 'string' || typeof value.end !== 'string' ||
                (value.route !== 'straight' && value.route !== 'elbow')) return false;
        }
        if ('arrow' in value && !['none', 'end', 'both'].some(a => value.arrow === a)) return false;
        return !(value.kind === 'ink' || 'points' in value) || (Array.isArray(value.points) &&
            value.points.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite)));
    }
    function drawing(value: unknown): value is Drawing {
        return record(value) && value.format === 'workspace' && value.version === 1
            && typeof value.title === 'string' && typeof value.grid === 'boolean' && typeof value.snap === 'boolean'
            && Array.isArray(value.items) && value.items.length <= 1000 && value.items.every(previewItem);
    }
    function parseReply(body: unknown, expected: 'save' | 'delete' | 'preview' | 'session'): Reply {
        if (record(body)) {
            if (expected === 'delete' && body.deleted === true) return { deleted: true };
            if (expected === 'session' && typeof body.csrf === 'string' && body.csrf) return { csrf: body.csrf };
            if (expected === 'preview' && drawing(body.preview)) return { preview: body.preview };
            if (expected === 'save' && typeof body.url === 'string' && body.url.startsWith('/')
                && new URL(body.url, location.href).origin === location.origin && typeof body.revision === 'number'
                && Number.isSafeInteger(body.revision) && body.revision > 0) return { url: body.url, revision: body.revision };
        }
        throw new Failure(502, '応答を確認できませんでした。一覧で保存状況を確認してください。');
    }

    export function request(url: string, data?: string, revision?: number): Promise<Saved>;
    export function request(url: string, data: string, revision: number, expected: 'delete' | 'save'): Promise<Deleted | Saved>;
    export function request(url: string, data: string, revision: undefined, expected: 'preview'): Promise<Preview>;
    export function request(url: string, data: undefined, revision: undefined, expected: 'session'): Promise<Session>;
    export async function request(url: string, data?: string, revision?: number,
        expected: 'save' | 'delete' | 'preview' | 'session' = 'save'): Promise<Reply> {
        const owner = root.dataset.owner;
        if (!owner) throw new Failure(401, 'ログイン状態を確認してください。');
        const headers: Record<string, string> = { 'X-Workspace-User': owner };
        if (data !== undefined) {
            if (locked) throw new Failure(401, 'ログイン状態を確認してください。');
            headers['Content-Type'] = 'application/json';
            headers['X-CSRFToken'] = token;
            if (revision) headers['If-Match'] = '"' + revision + '"';
        }
        const res = await fetch(url, {
            method: data === undefined ? 'GET' : 'POST',
            headers,
            body: data ?? null,
            cache: 'no-store',
            mode: 'same-origin',
            redirect: 'manual',
        });
        const json = res.headers.get('content-type')?.includes('application/json');
        if ([401, 403].includes(res.status) || res.type === 'opaqueredirect') lock();
        const body: unknown = json ? await res.json() : null;
        if (!res.ok || !body)
            throw new Failure(
                res.status,
                (record(body) && typeof body.error === 'string' && body.error) || (res.status === 404 ? '図が見つかりません。' : '通信できませんでした。'),
            );
        return parseReply(body, expected);
    }
    export const message = (e: unknown): string =>
        e instanceof Failure ? e.message : '通信できませんでした。接続を確認してください。';
    if (!demo) {
        let checking = false;
        let changed = false;
        if ('BroadcastChannel' in window) {
            const channel = new BroadcastChannel('workspace-session');
            channel.onmessage = () => {
                changed = true;
                lock();
                void verify();
            };
            window.addEventListener('pagehide', () => channel.close());
        }
        async function verify(): Promise<void> {
            if (checking || !navigator.onLine || (document.hidden && !changed)) return;
            checking = true;
            const recheck = changed;
            changed = false;
            try {
                const reply = await request(base + 'session/', undefined, undefined, 'session');
                token = reply.csrf;
                if (locked && !document.hidden && !changed) {
                    locked = false;
                    dialog('lock').close();
                    document.body.classList.remove('ws-locked');
                }
                if (!locked && !changed && !document.hidden)
                    document.dispatchEvent(new Event('ws-verified'));
            } catch (e) {
                if (e instanceof Failure && (e.status === 403 || (recheck && e.status === 401))) {
                    // 別アカウントに切り替わったページは履歴・コピーを含めて破棄する。
                    document.dispatchEvent(new Event('ws-clear'));
                    location.replace(base);
                }
            } finally {
                checking = false;
                if (changed) void verify();
            }
        }
        dialog('lock').oncancel = (e) => e.preventDefault();
        el('resume').onclick = verify;
        window.addEventListener('pagehide', lock);
        window.addEventListener('pageshow', () => {
            if (locked) void verify();
        });
        document.addEventListener('visibilitychange', () => (document.hidden ? lock() : void verify()));
        window.addEventListener('focus', () => void verify());
        window.addEventListener('online', () => void verify());
        window.setInterval(verify, 30000);
    }
}
