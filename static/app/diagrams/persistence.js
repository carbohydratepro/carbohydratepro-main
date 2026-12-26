"use strict";
var Workspace;
(function (Workspace) {
    class StorageQueue {
        get dirty() {
            return (this.sent !== this.current ||
                !!this.pending ||
                Workspace.dialog('text').open ||
                Workspace.field('title').value !== Workspace.drawing.title);
        }
        constructor(data) {
            this.revision = Number(Workspace.el('head').dataset.revision);
            this.url = this.revision ? location.pathname : '';
            this.sent = '';
            this.current = '';
            this.pending = null;
            this.timer = 0;
            this.first = 0;
            this.stopped = false;
            this.conflict = false;
            this.leaving = false;
            this.current = this.sent = data;
            if (Workspace.demo) {
                this.status('デモ');
                return;
            }
            this.status(this.url ? '保存済み' : '未保存');
            window.addEventListener('beforeunload', (e) => {
                if (this.dirty && !this.leaving) {
                    e.preventDefault();
                    e.returnValue = '';
                }
            });
            document.addEventListener('ws-clear', () => {
                this.leaving = true;
                this.cancel();
                this.current = this.sent = '';
            });
            document.addEventListener('ws-resume', () => {
                if (this.stopped && !this.conflict && this.current !== this.sent)
                    void this.save();
            });
            document.addEventListener('click', (e) => {
                var _a;
                const link = e.target.closest('a');
                if (link &&
                    !link.target &&
                    !link.download &&
                    !((_a = link.getAttribute('href')) === null || _a === void 0 ? void 0 : _a.startsWith('#')) &&
                    !e.ctrlKey &&
                    !e.metaKey &&
                    !e.shiftKey &&
                    link.href)
                    this.guard(e, () => location.assign(link.href));
            }, true);
            document.addEventListener('submit', (e) => {
                const form = e.target;
                if (form instanceof HTMLFormElement)
                    this.guard(e, () => form.requestSubmit());
            }, true);
        }
        guard(e, go) {
            if (this.leaving || !this.dirty)
                return;
            e.preventDefault();
            e.stopImmediatePropagation();
            this.cancel();
            const ui = Workspace.dialog('leave');
            const leave = () => {
                this.leaving = true;
                ui.close();
                go();
            };
            ui.onclose = () => {
                if (!this.leaving && !this.stopped && this.sent !== this.current)
                    this.schedule();
            };
            Workspace.el('discard').onclick = leave;
            Workspace.el('save-go').onclick = async () => {
                ui.close();
                if ((await this.save()) && !this.dirty)
                    leave();
            };
            ui.showModal();
        }
        status(s) {
            Workspace.el('status').textContent = s;
        }
        cancel() {
            clearTimeout(this.timer);
            this.first = 0;
        }
        schedule() {
            if (this.pending || this.stopped || this.leaving)
                return;
            if (!this.first)
                this.first = Date.now();
            clearTimeout(this.timer);
            this.timer = window.setTimeout(() => void this.save(), Math.min(1000, this.first + 10000 - Date.now()));
        }
        changed(data) {
            if (Workspace.demo)
                return;
            this.current = data;
            if (this.stopped || this.pending)
                return;
            if (data === this.sent) {
                this.cancel();
                this.status(this.url ? '保存済み' : '未保存');
                return;
            }
            this.status('未保存');
            this.schedule();
        }
        async save(fork = false) {
            if (Workspace.demo)
                return false;
            if (this.pending)
                return this.pending;
            if (this.conflict && !fork) {
                Workspace.el('warning').hidden = false;
                return false;
            }
            if (!fork && this.url && this.sent === this.current && !this.stopped)
                return true;
            this.cancel();
            this.status('保存中…');
            this.stopped = false;
            const data = this.current, update = this.url && !fork;
            this.pending = Workspace.request(update ? this.url + 'save/' : Workspace.base + 'create/', data, update ? this.revision : undefined)
                .then((r) => {
                this.url = r.url;
                this.revision = r.revision;
                this.sent = data;
                this.conflict = false;
                history.replaceState(null, '', this.url);
                Workspace.el('warning').hidden = true;
                this.status(this.sent === this.current ? '保存済み' : '未保存');
                return true;
            })
                .catch((e) => {
                this.stopped = true;
                this.conflict = this.conflict || (e instanceof Workspace.Failure && [404, 409].includes(e.status));
                this.status(this.conflict ? '競合' : '保存失敗');
                Workspace.el('reason').textContent = Workspace.message(e);
                Workspace.el('warning').hidden = false;
                return false;
            });
            const ok = await this.pending;
            this.pending = null;
            if (ok && this.sent !== this.current)
                return this.save();
            return ok;
        }
        reload() {
            if (confirm('未保存の変更を破棄して最新版を開きますか？')) {
                this.leaving = true;
                this.cancel();
                location.reload();
            }
        }
    }
    Workspace.StorageQueue = StorageQueue;
})(Workspace || (Workspace = {}));
