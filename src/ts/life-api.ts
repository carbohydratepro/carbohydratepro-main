// Only accept the fields guaranteed by the matching action.
namespace LifeApi {
    export type Entry = Record<string, string> & { kind: string; title: string };
    export type Preset = { id: string; pinned?: boolean; values: Entry };
    export type TemplateAction = 'templates' | 'template_pin' | 'template_up' | 'template_save' | 'template_delete';
    export type Options = { categories: [number, string][]; payments: [number, string][] };
    export type Saved = { saved: true; replayed?: boolean };
    type Batch = { saved: true; replayed: true } |
        { saved: true; replayed?: false; added: number; skipped: number };
    type Search = { expired: true } | {
        expired?: false;
        results: { title: string; group: string; url: string }[];
        params: Record<string, string> & { q: string };
        more: string[];
        token: string;
    };
    type Replies = {
        create: Saved;
        batch: Batch;
        search: Search;
        options: Options;
        mark: { done: boolean };
        preview: { title: string; content: string };
    } & Record<TemplateAction, { templates: Preset[] }>;
    export type Action = keyof Replies;
    type Back = { token: string; index: number; scroll: number; pages: string[] };

    function record(value: unknown): value is Record<string, unknown> {
        return value !== null && typeof value === 'object' && !Array.isArray(value);
    }

    function strings(value: unknown): value is Record<string, string> {
        return record(value) && Object.values(value).every(item => typeof item === 'string');
    }

    function entry(value: unknown): value is Entry {
        return strings(value) && typeof value.title === 'string' && typeof value.kind === 'string'
            && ['todo', 'task', 'shopping', 'memo', 'expense', 'income'].includes(value.kind);
    }

    export function readEntry(value: unknown): Entry {
        if (!entry(value)) throw new Error('下書きの内容を確認できません。');
        return value;
    }

    function list(value: unknown): value is string[] {
        return Array.isArray(value) && value.every(item => typeof item === 'string');
    }

    function options(value: unknown): value is [number, string][] {
        return Array.isArray(value) && value.every(pair => Array.isArray(pair) && pair.length === 2
            && Number.isSafeInteger(pair[0]) && typeof pair[1] === 'string');
    }

    function count(value: unknown): boolean {
        return typeof value === 'number' && Number.isInteger(value) && value >= 0;
    }

    export function backState(value: unknown): Back | undefined {
        if (!record(value) || !record(value.lifeBack)) return;
        const { token, pages, scroll, index } = value.lifeBack;
        if (typeof token === 'string' && list(pages) && typeof scroll === 'number' && Number.isFinite(scroll)
            && typeof index === 'number' && Number.isInteger(index)) return { token, pages, scroll, index };
        return undefined;
    }

    function matches<A extends Action>(op: A, data: unknown): data is Replies[A] {
        if (!record(data)) return false;
        switch (op) {
            case 'options': return options(data.categories) && options(data.payments);
            case 'mark': return typeof data.done === 'boolean';
            case 'preview': return typeof data.title === 'string' && typeof data.content === 'string';
            case 'create': return data.saved === true &&
                (data.replayed === undefined || typeof data.replayed === 'boolean');
            case 'batch': return data.saved === true && (data.replayed === true ||
                ((data.replayed === undefined || data.replayed === false) && count(data.added) && count(data.skipped)));
            case 'search':
                if (data.expired === true) return true;
                return (data.expired === undefined || data.expired === false) && typeof data.token === 'string'
                    && strings(data.params) && typeof data.params.q === 'string' && list(data.more)
                    && Array.isArray(data.results) && data.results.every((item: unknown) => record(item)
                        && typeof item.group === 'string' && typeof item.title === 'string'
                        && typeof item.url === 'string' && item.url.startsWith('/')
                        && new URL(item.url, location.href).origin === location.origin);
            case 'templates': case 'template_save': case 'template_pin': case 'template_up': case 'template_delete':
                return Array.isArray(data.templates) && data.templates.every((item: unknown) =>
                    record(item) && typeof item.id === 'string' && typeof item.pinned === 'boolean' && entry(item.values));
            default: return false;
        }
    }

    export class Client {
        constructor(private readonly url: string, private readonly owner: string, private readonly csrf: () => string) {}

        async call<A extends Action>(op: A, values: Record<string, string>): Promise<Replies[A]> {
            const response = await fetch(this.url, {
                signal: typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(18000) : null,
                method: 'POST', mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
                headers: { 'X-CSRFToken': this.csrf() },
                body: new URLSearchParams({ ...values, owner: this.owner, op })
            });
            if (response.headers.get('Content-Type')?.split(';')[0]?.trim().toLowerCase() !== 'application/json') {
                throw new LifeServerError('ログイン状態を確認してください。', response.status);
            }
            const data: unknown = await response.json();
            if (!response.ok) {
                const reason = record(data) && typeof data.error === 'string' ? data.error : '更新できませんでした。';
                throw new LifeServerError(reason, response.status);
            }
            if (!matches(op, data)) throw new LifeServerError('登録結果を確認できません。内容を確認してください。', 502);
            return data;
        }
    }
}
