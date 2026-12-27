// 買い物リスト管理用JavaScript

interface UpdateCountResponse {
    success: boolean;
    remaining_count: number;
    threshold_count: number;
    status: string;
    status_code: string;
}

interface ShoppingModalResponse {
    success: boolean;
}

interface ToggleCheckResponse {
    success: boolean;
    is_checked: boolean;
}

function getCsrfToken(): string {
    return document.querySelector<HTMLInputElement>('[name=csrfmiddlewaretoken]')?.value || '';
}

// 購入済みトグル
async function toggleCheck(itemId: number): Promise<void> {
    if (requireDemoLogin()) return;
    const button = document.getElementById('check-btn-' + itemId) as HTMLButtonElement | null;
    const row = document.getElementById('item-row-' + itemId);
    if (!button || !row || button.disabled) return;
    const original = row.classList.contains('shopping-checked');
    const paint = (checked: boolean): void => {
        row.classList.toggle('shopping-checked', checked);
        button.setAttribute('aria-pressed', String(checked));
        const icon = button.querySelector('i');
        if (icon) icon.className = checked ? 'fas fa-check-circle text-success fa-lg' : 'fas fa-circle text-muted fa-lg';
        const title = document.getElementById('item-title-' + itemId);
        if (title) {
            title.classList.toggle('text-muted', checked);
            title.style.textDecoration = checked ? 'line-through' : '';
        }
        const clear = document.getElementById('clear-checked');
        if (clear) clear.hidden = !document.querySelector('.shopping-one-time-row.shopping-checked');
    };
    button.disabled = true;
    paint(!original);
    try {
        const response = await fetch('/carbohydratepro/shopping/toggle-check/' + itemId + '/', {
            method: 'POST', redirect: 'error',
            headers: { 'X-CSRFToken': getCsrfToken() },
            body: new URLSearchParams({ checked: original ? '0' : '1' }),
        });
        const data: ToggleCheckResponse = await response.json();
        if (!response.ok || !data.success) throw new Error('toggle');
        if (row.isConnected) paint(data.is_checked);
    } catch {
        if (row.isConnected) {
            paint(original);
            showToast('購入状態を確認できませんでした。表示を元に戻しました。', 'error');
        }
    } finally {
        button.disabled = false;
    }
}

// 残数の更新
function updateCount(itemId: number, fieldType: string, action: string): void {
    if (requireDemoLogin()) return;
    fetch(`/carbohydratepro/shopping/update-count/${itemId}/`, {
        method: 'POST',
        headers: {
            'X-CSRFToken': getCsrfToken(),
            'Content-Type': 'application/x-www-form-urlencoded',
        },
        body: `field_type=${fieldType}&action=${action}`,
    })
    .then(response => response.json())
    .then((data: UpdateCountResponse) => {
        if (data.success) {
            const remainingEl = document.getElementById(`remaining-count-${itemId}`);
            if (remainingEl) remainingEl.textContent = String(data.remaining_count);

            // ステータスバッジを更新
            const badge = document.getElementById(`status-badge-${itemId}`);
            if (badge) {
                if (data.status_code === 'insufficient') {
                    badge.className = 'badge badge-danger mr-1';
                    badge.textContent = '不足';
                } else {
                    badge.className = 'badge badge-success mr-1';
                    badge.textContent = '残あり';
                }
            }
        }
    })
    .catch(error => console.error('Error:', error));
}

// フォームデータをURLSearchParams形式に変換
function serializeShoppingForm(form: HTMLFormElement): string {
    return new URLSearchParams(new FormData(form) as unknown as Record<string, string>).toString();
}

// 編集モーダル
async function openEditShoppingModal(itemId: number): Promise<void> {
    if (requireDemoLogin()) return;
    try {
        const response = await fetch(`/carbohydratepro/shopping/edit/${itemId}/`, {
            headers: { 'X-Requested-With': 'XMLHttpRequest' },
        });
        if (!response.ok) throw new Error(`ステータス: ${response.status}`);
        const html = await response.text();

        const modalDialog = document.querySelector<HTMLElement>('#editShoppingModal .modal-dialog');
        if (modalDialog) modalDialog.innerHTML = html;
        $('#editShoppingModal').modal('show');

        const form = document.getElementById('editShoppingItemForm');
        if (form instanceof HTMLFormElement) {
            form.addEventListener('submit', async (e) => {
                e.preventDefault();
                await AppPage.save(form.action, new URLSearchParams(serializeShoppingForm(form)), '#editShoppingModal');
            });
        }
    } catch {
        alert('データの読み込みに失敗しました。');
    }
}

// 新規作成モーダル
async function openCreateShoppingModal(): Promise<void> {
    if (requireDemoLogin()) return;
    try {
        const response = await fetch('/carbohydratepro/shopping/create/', {
            headers: { 'X-Requested-With': 'XMLHttpRequest' },
        });
        if (!response.ok) throw new Error(`ステータス: ${response.status}`);
        const html = await response.text();

        const modalDialog = document.querySelector<HTMLElement>('#createShoppingModal .modal-dialog');
        if (modalDialog) modalDialog.innerHTML = html;
        $('#createShoppingModal').modal('show');

        const form = document.getElementById('createShoppingItemForm');
        if (form instanceof HTMLFormElement) {
            form.addEventListener('submit', async (e) => {
                e.preventDefault();
                await AppPage.save(form.action, new URLSearchParams(serializeShoppingForm(form)), '#createShoppingModal');
            });
        }
    } catch {
        alert('データの読み込みに失敗しました。');
    }
}

function initShoppingDoubleClick(): void {
    document.querySelectorAll<HTMLElement>('.lp-delete-item[data-item-id]').forEach(item => {
        const itemId = parseInt(item.dataset['itemId'] ?? '0', 10);
        if (!itemId) return;

        let lastTapTime = 0;
        let suppressClick = false;
        let clickCount = 0;
        let clickTimer: ReturnType<typeof setTimeout> | null = null;

        item.addEventListener('touchend', (e: TouchEvent) => {
            const target = e.target as HTMLElement;
            if (isInteractiveTarget(target) || item.classList.contains('delete-pending')) return;
            const now = Date.now();
            if (now - lastTapTime < 400) {
                e.preventDefault();
                suppressClick = true;
                lastTapTime = 0;
                openEditShoppingModal(itemId);
            } else {
                lastTapTime = now;
            }
        }, { passive: false });

        item.addEventListener('click', (e: MouseEvent) => {
            if (suppressClick) { suppressClick = false; return; }
            const target = e.target as HTMLElement;
            if (isInteractiveTarget(target) || item.classList.contains('delete-pending')) return;
            clickCount++;
            if (clickCount === 1) {
                clickTimer = setTimeout(() => { clickCount = 0; }, 400);
            } else if (clickCount >= 2) {
                if (clickTimer !== null) clearTimeout(clickTimer);
                clickCount = 0;
                openEditShoppingModal(itemId);
            }
        });
    });
}

AppPage.init(['shopping_list'], () => {
    document.getElementById('clear-checked')?.addEventListener('submit', event => {
        event.preventDefault();
        if (requireDemoLogin()) return;
        const form = event.currentTarget as HTMLFormElement;
        void AppPage.save(form.action, new URLSearchParams(serializeShoppingForm(form)), '', undefined, true);
    });
    initLongPressDelete();
    initShoppingDoubleClick();
});
