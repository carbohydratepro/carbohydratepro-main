"use strict";
// Only accept the fields guaranteed by the matching action.
var LifeApi;
(function (LifeApi) {
    function record(value) {
        return value !== null && typeof value === 'object' && !Array.isArray(value);
    }
    function strings(value) {
        return record(value) && Object.values(value).every(item => typeof item === 'string');
    }
    function entry(value) {
        return strings(value) && typeof value.title === 'string' && typeof value.kind === 'string'
            && ['todo', 'task', 'shopping', 'memo', 'expense', 'income'].includes(value.kind);
    }
    function readEntry(value) {
        if (!entry(value))
            throw new Error('下書きの内容を確認できません。');
        return value;
    }
    LifeApi.readEntry = readEntry;
    function list(value) {
        return Array.isArray(value) && value.every(item => typeof item === 'string');
    }
    function options(value) {
        return Array.isArray(value) && value.every(pair => Array.isArray(pair) && pair.length === 2
            && Number.isSafeInteger(pair[0]) && typeof pair[1] === 'string');
    }
    function count(value) {
        return typeof value === 'number' && Number.isInteger(value) && value >= 0;
    }
    function backState(value) {
        if (!record(value) || !record(value.lifeBack))
            return;
        const { token, pages, scroll, index } = value.lifeBack;
        if (typeof token === 'string' && list(pages) && typeof scroll === 'number' && Number.isFinite(scroll)
            && typeof index === 'number' && Number.isInteger(index))
            return { token, pages, scroll, index };
        return undefined;
    }
    LifeApi.backState = backState;
    function matches(op, data) {
        if (!record(data))
            return false;
        switch (op) {
            case 'options': return options(data.categories) && options(data.payments);
            case 'mark': return typeof data.done === 'boolean';
            case 'preview': return typeof data.title === 'string' && typeof data.content === 'string';
            case 'create': return data.saved === true &&
                (data.replayed === undefined || typeof data.replayed === 'boolean');
            case 'batch': return data.saved === true && (data.replayed === true ||
                ((data.replayed === undefined || data.replayed === false) && count(data.added) && count(data.skipped)));
            case 'search':
                if (data.expired === true)
                    return true;
                return (data.expired === undefined || data.expired === false) && typeof data.token === 'string'
                    && strings(data.params) && typeof data.params.q === 'string' && list(data.more)
                    && Array.isArray(data.results) && data.results.every((item) => record(item)
                    && typeof item.group === 'string' && typeof item.title === 'string'
                    && typeof item.url === 'string' && item.url.startsWith('/')
                    && new URL(item.url, location.href).origin === location.origin);
            case 'templates':
            case 'template_save':
            case 'template_pin':
            case 'template_up':
            case 'template_delete':
                return Array.isArray(data.templates) && data.templates.every((item) => record(item) && typeof item.id === 'string' && typeof item.pinned === 'boolean' && entry(item.values));
            default: return false;
        }
    }
    class Client {
        constructor(url, owner, csrf) {
            this.url = url;
            this.owner = owner;
            this.csrf = csrf;
        }
        async call(op, values) {
            var _a, _b;
            const response = await fetch(this.url, {
                signal: typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(18000) : null,
                method: 'POST', mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
                headers: { 'X-CSRFToken': this.csrf() },
                body: new URLSearchParams(Object.assign(Object.assign({}, values), { owner: this.owner, op }))
            });
            if (((_b = (_a = response.headers.get('Content-Type')) === null || _a === void 0 ? void 0 : _a.split(';')[0]) === null || _b === void 0 ? void 0 : _b.trim().toLowerCase()) !== 'application/json') {
                throw new LifeServerError('ログイン状態を確認してください。', response.status);
            }
            const data = await response.json();
            if (!response.ok) {
                const reason = record(data) && typeof data.error === 'string' ? data.error : '更新できませんでした。';
                throw new LifeServerError(reason, response.status);
            }
            if (!matches(op, data))
                throw new LifeServerError('登録結果を確認できません。内容を確認してください。', 502);
            return data;
        }
    }
    LifeApi.Client = Client;
})(LifeApi || (LifeApi = {}));
