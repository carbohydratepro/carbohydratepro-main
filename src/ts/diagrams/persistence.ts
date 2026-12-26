namespace Workspace {
    export class StorageQueue {
        private revision = Number(el('head').dataset.revision);
        private url = this.revision ? location.pathname : '';
        private sent = '';
        private current = '';
        private pending: Promise<boolean> | null = null;
        private timer = 0;
        private first = 0;
        private stopped = false;
        private conflict = false;
        private leaving = false;
        private get dirty(): boolean {
            return (
                this.sent !== this.current ||
                !!this.pending ||
                dialog('text').open ||
                field('title').value !== drawing.title
            );
        }
        constructor(data: string) {
            this.current = this.sent = data;
            if (demo) {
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
                if (this.stopped && !this.conflict && this.current !== this.sent) void this.save();
            });
            document.addEventListener(
                'click',
                (e) => {
                    const link = (e.target as Element).closest('a');
                    if (
                        link &&
                        !link.target &&
                        !link.download &&
                        !link.getAttribute('href')?.startsWith('#') &&
                        !e.ctrlKey &&
                        !e.metaKey &&
                        !e.shiftKey &&
                        link.href
                    )
                        this.guard(e, () => location.assign(link.href));
                },
                true,
            );
            document.addEventListener(
                'submit',
                (e) => {
                    const form = e.target;
                    if (form instanceof HTMLFormElement) this.guard(e, () => form.requestSubmit());
                },
                true,
            );
        }
        private guard(e: Event, go: () => void): void {
            if (this.leaving || !this.dirty) return;
            e.preventDefault();
            e.stopImmediatePropagation();
            this.cancel();
            const ui = dialog('leave');
            const leave = (): void => {
                this.leaving = true;
                ui.close();
                go();
            };
            ui.onclose = () => {
                if (!this.leaving && !this.stopped && this.sent !== this.current) this.schedule();
            };
            el('discard').onclick = leave;
            el('save-go').onclick = async () => {
                ui.close();
                if ((await this.save()) && !this.dirty) leave();
            };
            ui.showModal();
        }
        private status(s: string): void {
            el('status').textContent = s;
        }
        private cancel(): void {
            clearTimeout(this.timer);
            this.first = 0;
        }
        private schedule(): void {
            if (this.pending || this.stopped || this.leaving) return;
            if (!this.first) this.first = Date.now();
            clearTimeout(this.timer);
            this.timer = window.setTimeout(
                () => void this.save(),
                Math.min(1000, this.first + 10000 - Date.now()),
            );
        }
        changed(data: string): void {
            if (demo) return;
            this.current = data;
            if (this.stopped || this.pending) return;
            if (data === this.sent) {
                this.cancel();
                this.status(this.url ? '保存済み' : '未保存');
                return;
            }
            this.status('未保存');
            this.schedule();
        }
        async save(fork = false): Promise<boolean> {
            if (demo) return false;
            if (this.pending) return this.pending;
            if (this.conflict && !fork) {
                el('warning').hidden = false;
                return false;
            }
            if (!fork && this.url && this.sent === this.current && !this.stopped) return true;
            this.cancel();
            this.status('保存中…');
            this.stopped = false;
            const data = this.current,
                update = this.url && !fork;
            this.pending = request(
                update ? this.url + 'save/' : base + 'create/',
                data,
                update ? this.revision : undefined,
            )
                .then((r) => {
                    this.url = r.url;
                    this.revision = r.revision;
                    this.sent = data;
                    this.conflict = false;
                    history.replaceState(null, '', this.url);
                    el('warning').hidden = true;
                    this.status(this.sent === this.current ? '保存済み' : '未保存');
                    return true;
                })
                .catch((e: unknown) => {
                    this.stopped = true;
                    this.conflict = this.conflict || (e instanceof Failure && [404, 409].includes(e.status));
                    this.status(this.conflict ? '競合' : '保存失敗');
                    el('reason').textContent = message(e);
                    el('warning').hidden = false;
                    return false;
                });
            const ok = await this.pending;
            this.pending = null;
            if (ok && this.sent !== this.current) return this.save();
            return ok;
        }
        reload(): void {
            if (confirm('未保存の変更を破棄して最新版を開きますか？')) {
                this.leaving = true;
                this.cancel();
                location.reload();
            }
        }
    }
}
