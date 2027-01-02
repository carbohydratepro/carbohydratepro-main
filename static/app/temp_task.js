"use strict";
// ToDoリスト（カンバンボード）用 TypeScript
// サーバー側（DB）に非同期保存する実装
function isBoardRecord(value) {
    return !!value && typeof value === 'object' && 'id' in value && 'order' in value
        && typeof value.id === 'number' && Number.isSafeInteger(value.id) && value.id > 0
        && typeof value.order === 'number' && Number.isSafeInteger(value.order);
}
function isServerTask(value) {
    return isBoardRecord(value) && 'title' in value && typeof value.title === 'string'
        && 'status' in value && (value.status === 'todo' || value.status === 'doing' || value.status === 'done');
}
function isTaskList(value) {
    return !!value && typeof value === 'object' && 'tasks' in value
        && Array.isArray(value.tasks) && value.tasks.every(isServerTask);
}
function isBoardSet(value) {
    return isBoardRecord(value) && 'name' in value && typeof value.name === 'string';
}
function isSetList(value) {
    return !!value && typeof value === 'object' && 'sets' in value
        && Array.isArray(value.sets) && value.sets.every(isBoardSet);
}
function boardElement(id) {
    const element = document.getElementById(id);
    if (!element)
        throw new Error('タスク画面を再読み込みしてください。');
    return element;
}
let sets = [];
let currentSetId = null;
const SET_STORAGE_KEY = 'tempTaskCurrentSetId';
// ドラッグ状態管理
let draggedLocalId = null;
let dragSourceEl = null;
// 長押し検出用
let longPressTimerId = null;
let deletePendingLocalId = null;
let deleteModeAutoTimeoutId = null;
const LONG_PRESS_DURATION = 500; // ms
const DELETE_MODE_TIMEOUT = 3000; // ms: 操作がなければ自動キャンセル
// =========================================================
// ローカル状態管理
// =========================================================
let tasks = [];
let boardLoading = true;
let boardLoadVersion = 0;
let boardMutation = false;
let boardSelectedTask = null;
let boardRenameSet = false;
let boardReturnFocus = null;
function boardFeedback(message) {
    const status = document.getElementById('boardFeedback');
    if (status)
        status.textContent = message;
}
function boardCanLeave() {
    if (boardMutation || tasks.some(t => t.savedState !== 'saved')) {
        showToast('保存中、または未保存のタスクがあります。保存を完了してから操作してください。', 'info');
        return false;
    }
    return true;
}
function boardRefreshControls() {
    boardElement('boardSaveRetry').hidden = !tasks.some(t => t.savedState === 'error');
    const batch = document.querySelector('[data-batch="todo"]');
    if (batch) {
        batch.dataset.set = currentSetId == null ? '' : String(currentSetId);
        batch.disabled = boardLoading || boardMutation;
    }
    const unavailable = boardLoading || boardMutation || currentSetId === null || !boardElement('boardRetry').hidden;
    boardElement('kanbanBoard').setAttribute('aria-busy', String(boardLoading));
    document.querySelectorAll('.kanban-input, .kanban-add-btn').forEach(el => {
        el.disabled = unavailable;
    });
    const unsaved = tasks.some(t => t.savedState !== 'saved');
    document.querySelectorAll('.set-add-btn, #boardAll, #tempTaskContainer .dropdown-item').forEach(el => {
        el.disabled = unavailable || unsaved;
    });
    document.querySelectorAll('.set-tab').forEach(el => {
        el.disabled = boardLoading || boardMutation || unsaved;
    });
    document.querySelectorAll('.kanban-task-card').forEach(card => {
        const task = getTaskByLocalId(card.dataset.localId || '');
        card.querySelectorAll('.board-card-action').forEach(button => { button.disabled = boardMutation || (task === null || task === void 0 ? void 0 : task.savedState) !== 'saved'; });
    });
}
function openBoardSheet(id) {
    boardReturnFocus = document.activeElement;
    document.getElementById(id).showModal();
    document.body.classList.add('board-sheet-open');
}
function openBoardTaskEditor(localId) {
    if (requireDemoLogin())
        return;
    const task = getTaskByLocalId(localId);
    if (!task || task.savedState !== 'saved' || boardMutation)
        return;
    boardSelectedTask = localId;
    document.getElementById('boardTaskTitle').value = task.title;
    document.getElementById('boardTaskStatus').value = task.status;
    boardElement('boardTaskError').textContent = '';
    openBoardSheet('boardTaskSheet');
}
function openBoardSetEditor(rename) {
    if (requireDemoLogin())
        return;
    if (!boardCanLeave() || boardLoading)
        return;
    boardRenameSet = rename;
    const current = sets.find(s => s.id === currentSetId);
    if (rename && !current)
        return;
    boardElement('boardSetSheetTitle').textContent = rename ? 'セット名を変更' : 'セットを追加';
    document.getElementById('boardSetName').value = rename && current ? current.name : '';
    boardElement('boardSetError').textContent = '';
    openBoardSheet('boardSetSheet');
}
function deleteCurrentBoardSet() {
    if (requireDemoLogin())
        return;
    if (!boardCanLeave() || boardLoading)
        return;
    const current = sets.find(s => s.id === currentSetId);
    if (sets.length <= 1) {
        showToast('最後のセットは削除できません。', 'info');
        return;
    }
    if (current)
        confirmDeleteSet(current.id, current.name);
}
function boardSheetBusy(sheet, busy) {
    boardMutation = busy;
    sheet.setAttribute('aria-busy', String(busy));
    sheet.querySelectorAll('button, input, textarea, select').forEach(el => { el.disabled = busy; });
    boardRefreshControls();
}
function initializeAllBoardTasks() {
    const sheet = boardElement('boardAllSheet');
    const input = boardElement('boardAllSearch');
    if (!(sheet instanceof HTMLDialogElement) || !(input instanceof HTMLInputElement))
        return;
    const dialog = sheet;
    const search = input;
    const list = boardElement('boardAllItems');
    const count = boardElement('boardAllCount');
    const labels = { todo: 'やること', doing: '進行中', done: '完了' };
    let items = [];
    let generation = 0;
    function render() {
        const query = search.value.trim().toLocaleLowerCase();
        const fragment = document.createDocumentFragment();
        const names = new Map(sets.map(group => [group.id, group.name]));
        for (const item of items) {
            const name = names.get(item.task_set_id);
            if (!name || !(name + ' ' + item.title).toLocaleLowerCase().includes(query))
                continue;
            const entry = document.createElement('button');
            entry.type = 'button';
            entry.className = 'board-result';
            const meta = document.createElement('small');
            meta.textContent = name + ' · ' + labels[item.status];
            entry.append(item.title, meta);
            entry.addEventListener('click', async () => {
                var _a;
                dialog.close();
                if (currentSetId !== item.task_set_id)
                    await switchSet(item.task_set_id);
                (_a = document.querySelector('[data-board-status="' + item.status + '"]')) === null || _a === void 0 ? void 0 : _a.click();
                const selected = tasks.find(t => t.serverId === item.id);
                if (selected)
                    openBoardTaskEditor(selected.localId);
                else
                    boardFeedback('タスクが見つかりません。再読み込みしてください。');
            });
            fragment.appendChild(entry);
        }
        count.textContent = fragment.childElementCount + '件';
        list.replaceChildren(fragment);
    }
    search.addEventListener('input', render);
    dialog.addEventListener('close', () => { generation++; items = []; list.replaceChildren(); });
    boardElement('boardAll').addEventListener('click', async () => {
        if (requireDemoLogin() || !boardCanLeave() || boardLoading)
            return;
        const requestId = ++generation;
        search.value = '';
        search.disabled = true;
        count.textContent = '読み込み中…';
        openBoardSheet('boardAllSheet');
        try {
            const res = await fetch(getApiBaseUrl(), { cache: 'no-store' });
            if (!res.ok)
                throw new Error('list');
            const data = await res.json();
            if (!isTaskList(data))
                throw new Error('list');
            if (requestId !== generation || !dialog.isConnected)
                return;
            items = data.tasks.filter((task) => 'task_set_id' in task && Number.isSafeInteger(task.task_set_id));
            render();
            search.disabled = false;
            search.focus();
        }
        catch (_a) {
            if (requestId === generation)
                count.textContent = '取得できませんでした。開き直してください。';
        }
    });
}
function initializeBoardExperience() {
    initializeAllBoardTasks();
    boardElement('tempTaskContainer').dataset.activeStatus = 'todo';
    document.querySelectorAll('[data-board-status]').forEach(button => {
        button.addEventListener('click', () => {
            boardElement('tempTaskContainer').dataset.activeStatus = button.dataset.boardStatus;
            document.querySelectorAll('[data-board-status]').forEach(peer => peer.setAttribute('aria-pressed', String(peer === button)));
        });
    });
    document.querySelectorAll('.kanban-input').forEach(input => { input.maxLength = 200; input.enterKeyHint = 'done'; });
    document.querySelectorAll('.board-sheet').forEach(sheet => {
        sheet.addEventListener('cancel', event => { if (boardMutation)
            event.preventDefault(); });
        sheet.addEventListener('close', () => {
            var _a;
            if (document.querySelector('.board-sheet[open]'))
                return;
            document.body.classList.remove('board-sheet-open');
            if (boardReturnFocus === null || boardReturnFocus === void 0 ? void 0 : boardReturnFocus.isConnected)
                boardReturnFocus.focus();
            else
                (_a = document.querySelector('[data-board-status][aria-pressed="true"]')) === null || _a === void 0 ? void 0 : _a.focus();
        });
        sheet.querySelectorAll('[data-close-board-sheet]').forEach(button => button.addEventListener('click', () => { if (!boardMutation)
            sheet.close(); }));
    });
    boardElement('boardRetry').addEventListener('click', () => {
        void loadFromServer();
    });
    boardElement('boardSaveRetry').addEventListener('click', () => { void retryFailedTasks(); });
    window.addEventListener('beforeunload', event => {
        if (boardMutation || tasks.some(t => t.savedState !== 'saved')) {
            event.preventDefault();
            event.returnValue = '';
        }
    }, { signal: AppPage.signal() });
    boardElement('boardTaskForm').addEventListener('submit', event => {
        event.preventDefault();
        void (async () => {
            const task = boardSelectedTask ? getTaskByLocalId(boardSelectedTask) : undefined;
            if (!task || task.serverId === null || boardMutation)
                return;
            const title = document.getElementById('boardTaskTitle').value.trim();
            const status = document.getElementById('boardTaskStatus').value;
            if (!title) {
                boardElement('boardTaskError').textContent = 'タスク名を入力してください。';
                return;
            }
            const sheet = document.getElementById('boardTaskSheet');
            boardSheetBusy(sheet, true);
            try {
                const saved = await apiUpdateTask(task.serverId, { title, status });
                task.title = saved.title;
                task.status = saved.status;
                renderAll();
                sheet.close();
                boardFeedback('保存しました。');
            }
            catch (error) {
                if (error instanceof Error && error.message === 'demo')
                    sheet.close();
                else
                    boardElement('boardTaskError').textContent = '保存できませんでした。入力は保持しています。もう一度保存してください。';
            }
            finally {
                boardSheetBusy(sheet, false);
            }
        })();
    });
    boardElement('boardTaskDelete').addEventListener('click', () => {
        if (boardMutation || !boardSelectedTask)
            return;
        document.getElementById('boardTaskSheet').close();
        deleteTask(boardSelectedTask);
    });
    boardElement('boardSetForm').addEventListener('submit', event => {
        event.preventDefault();
        void (async () => {
            if (boardMutation)
                return;
            const name = document.getElementById('boardSetName').value.trim();
            if (!name)
                return;
            const sheet = document.getElementById('boardSetSheet');
            boardSheetBusy(sheet, true);
            try {
                if (boardRenameSet && currentSetId !== null) {
                    const current = sets.find(s => s.id === currentSetId);
                    if (!current)
                        throw new Error('セットが見つかりません。');
                    const saved = await apiUpdateSet(current.id, name);
                    current.name = saved.name;
                }
                else {
                    const set = await apiCreateSet(name);
                    sets.push(set);
                    currentSetId = set.id;
                    localStorage.setItem(SET_STORAGE_KEY, String(set.id));
                    tasks = [];
                    renderAll();
                }
                renderSetTabs();
                sheet.close();
                boardFeedback('セットを保存しました。');
            }
            catch (error) {
                if (error instanceof Error && error.message === 'demo')
                    sheet.close();
                else
                    boardElement('boardSetError').textContent = '保存できませんでした。もう一度お試しください。';
            }
            finally {
                boardSheetBusy(sheet, false);
            }
        })();
    });
}
function generateLocalId() {
    return 'local_' + Date.now().toString(36) + Math.random().toString(36).slice(2);
}
function getTaskByLocalId(localId) {
    return tasks.find(t => t.localId === localId);
}
function isDesktopLayout() {
    return window.innerWidth >= 768;
}
// =========================================================
// API ユーティリティ
// =========================================================
function tempTaskApiHeaders() {
    return {
        'Content-Type': 'application/json',
        'X-CSRFToken': getCookie('csrftoken') || '',
        'X-Requested-With': 'XMLHttpRequest',
    };
}
function getApiBaseUrl() {
    const container = document.getElementById('tempTaskContainer');
    return (container === null || container === void 0 ? void 0 : container.dataset.apiUrl) || '';
}
function getApiClearUrl() {
    const container = document.getElementById('tempTaskContainer');
    return (container === null || container === void 0 ? void 0 : container.dataset.apiClearUrl) || '';
}
function getApiSetsUrl() {
    const container = document.getElementById('tempTaskContainer');
    return (container === null || container === void 0 ? void 0 : container.dataset.apiSetsUrl) || '';
}
function getApiSetDetailUrl(setId) {
    const container = document.getElementById('tempTaskContainer');
    const base = (container === null || container === void 0 ? void 0 : container.dataset.apiSetDetailBaseUrl) || '';
    // base は /carbohydratepro/tasks/board/api/sets/0/ → 末尾の 0 を setId に置換
    return base.replace(/\/0\/$/, `/${setId}/`);
}
async function apiFetch(url, options) {
    return fetch(url, Object.assign(Object.assign({}, options), { headers: tempTaskApiHeaders() }));
}
async function apiGetTasks() {
    const url = currentSetId !== null
        ? `${getApiBaseUrl()}?set_id=${currentSetId}`
        : getApiBaseUrl();
    const res = await fetch(url);
    if (!res.ok)
        throw new Error('タスク取得失敗');
    const data = await res.json();
    if (!isTaskList(data))
        throw new Error('一覧の応答を確認できませんでした');
    return data.tasks;
}
async function apiCreateTask(title, status) {
    const body = { title, status };
    if (currentSetId !== null)
        body.set_id = currentSetId;
    const res = await apiFetch(getApiBaseUrl(), {
        method: 'POST',
        body: JSON.stringify(body),
    });
    if (!res.ok)
        throw new Error('タスク作成失敗');
    const data = await res.json();
    if (!isServerTask(data))
        throw new Error('タスクの登録結果を確認できませんでした。');
    return data;
}
async function apiUpdateTask(serverId, updates) {
    const res = await apiFetch(`${getApiBaseUrl()}${serverId}/`, {
        method: 'PUT',
        body: JSON.stringify(updates),
    });
    if (!res.ok)
        throw new Error('タスク更新失敗');
    const data = await res.json();
    if (!isServerTask(data))
        throw new Error('タスクの登録結果を確認できませんでした。');
    return data;
}
async function apiDeleteTask(serverId) {
    // keepalive: 削除直後にページを離脱してもリクエストを送り切る
    const res = await apiFetch(`${getApiBaseUrl()}${serverId}/`, {
        method: 'DELETE',
        keepalive: true,
    });
    if (!res.ok)
        throw new Error('タスク削除失敗');
    const data = await res.json();
    if (!data || typeof data !== 'object' || !('restore_url' in data)
        || typeof data.restore_url !== 'string' || !data.restore_url.startsWith('/')
        || new URL(data.restore_url, location.href).origin !== location.origin) {
        throw new Error('復元先を確認できませんでした。');
    }
    return { restore_url: data.restore_url };
}
async function apiClearTasks() {
    const body = {};
    if (currentSetId !== null)
        body.set_id = currentSetId;
    const res = await apiFetch(getApiClearUrl(), {
        method: 'DELETE',
        body: JSON.stringify(body),
    });
    if (!res.ok)
        throw new Error('全削除失敗');
}
// =========================================================
// セット API
// =========================================================
async function apiGetSets() {
    const res = await fetch(getApiSetsUrl());
    if (!res.ok)
        throw new Error('セット取得失敗');
    const data = await res.json();
    if (!isSetList(data))
        throw new Error('セット一覧を確認できませんでした。');
    return data.sets;
}
async function apiCreateSet(name) {
    const res = await apiFetch(getApiSetsUrl(), {
        method: 'POST',
        body: JSON.stringify({ name }),
    });
    if (!res.ok)
        throw new Error('セット作成失敗');
    const data = await res.json();
    if (!isBoardSet(data))
        throw new Error('セットの登録結果を確認できませんでした。');
    return data;
}
async function apiUpdateSet(setId, name) {
    const res = await apiFetch(getApiSetDetailUrl(setId), {
        method: 'PUT',
        body: JSON.stringify({ name }),
    });
    if (!res.ok)
        throw new Error('セット更新失敗');
    const data = await res.json();
    if (!isBoardSet(data))
        throw new Error('セットの登録結果を確認できませんでした。');
    return data;
}
async function apiDeleteSet(setId) {
    const res = await apiFetch(getApiSetDetailUrl(setId), { method: 'DELETE' });
    if (!res.ok) {
        const data = await res.json();
        if (data && typeof data === 'object' && 'error' in data && typeof data.error === 'string') {
            throw new Error(data.error);
        }
        throw new Error('セット削除失敗');
    }
}
// =========================================================
// セット UI
// =========================================================
function renderSetTabs() {
    const container = document.getElementById('setTabs');
    if (!container)
        return;
    container.innerHTML = '';
    sets.forEach(s => {
        const tab = document.createElement('button');
        tab.className = 'set-tab' + (s.id === currentSetId ? ' active' : '');
        tab.dataset.setId = String(s.id);
        tab.textContent = s.name;
        tab.setAttribute('aria-pressed', String(s.id === currentSetId));
        tab.addEventListener('click', () => {
            if (s.id !== currentSetId)
                void switchSet(s.id);
        });
        container.appendChild(tab);
    });
}
function confirmDeleteSet(setId, name) {
    if (sets.length <= 1)
        return;
    showConfirm({
        message: `「${name}」を削除しますか？\nこのセットのタスクもすべて削除されます。`,
        confirmLabel: '削除',
        danger: true,
        onConfirm: () => { void deleteSet(setId); },
    });
}
async function deleteSet(setId) {
    var _a, _b;
    if (!boardCanLeave())
        return;
    boardMutation = true;
    boardRefreshControls();
    try {
        await apiDeleteSet(setId);
        sets = sets.filter(s => s.id !== setId);
        if (currentSetId === setId) {
            currentSetId = (_b = (_a = sets[0]) === null || _a === void 0 ? void 0 : _a.id) !== null && _b !== void 0 ? _b : null;
            if (currentSetId !== null)
                localStorage.setItem(SET_STORAGE_KEY, String(currentSetId));
        }
        tasks = [];
        renderSetTabs();
        renderAll();
        if (currentSetId !== null)
            await loadFromServer();
        showToast('セットを削除しました。ごみ箱から元に戻せます。', 'success');
    }
    catch (err) {
        showToast(err instanceof Error ? err.message : 'セット削除に失敗しました', 'error');
    }
    finally {
        boardMutation = false;
        boardRefreshControls();
    }
}
async function switchSet(setId) {
    if (!boardCanLeave())
        return;
    currentSetId = setId;
    localStorage.setItem(SET_STORAGE_KEY, String(setId));
    renderSetTabs();
    tasks = [];
    renderAll();
    await loadFromServer();
}
async function promptAddSet() {
    openBoardSetEditor(false);
}
// =========================================================
// タスク操作（楽観的UI更新 + 非同期保存）
// =========================================================
async function addTask(status) {
    if (requireDemoLogin())
        return;
    if (boardLoading || currentSetId === null)
        return;
    const input = document.getElementById(`input-${status}`);
    if (!input)
        return;
    const title = input.value.trim();
    if (title.length > 200) {
        showToast('タスク名は200文字以内で入力してください。', 'error');
        return;
    }
    if (!title) {
        input.focus();
        return;
    }
    const localId = generateLocalId();
    const newTask = {
        localId,
        serverId: null,
        title,
        status,
        order: tasks.length,
        savedState: 'saving',
    };
    tasks.push(newTask);
    input.value = '';
    renderAll();
    input.focus();
    try {
        const saved = await apiCreateTask(title, status);
        const task = getTaskByLocalId(localId);
        if (task) {
            task.serverId = saved.id;
            task.savedState = 'saved';
            updateCardSavedState(localId);
        }
    }
    catch (error) {
        const task = getTaskByLocalId(localId);
        if (task) {
            if (error instanceof Error && error.message === 'demo') {
                tasks = tasks.filter(t => t.localId !== localId);
                renderAll();
                return;
            }
            task.savedState = 'error';
            updateCardSavedState(localId);
            boardFeedback('保存できませんでした。この画面を開いたまま再試行してください。');
        }
    }
}
async function deleteTask(localId) {
    if (requireDemoLogin())
        return;
    const index = tasks.findIndex(t => t.localId === localId);
    if (index === -1)
        return;
    const task = tasks[index];
    if (!task || task.savedState !== 'saved' || boardMutation)
        return;
    const setId = currentSetId;
    boardMutation = true;
    boardRefreshControls();
    let receipt;
    try {
        if (task.serverId === null)
            return;
        receipt = await apiDeleteTask(task.serverId);
    }
    catch (error) {
        if (!(error instanceof Error && error.message === 'demo'))
            showToast('削除できませんでした。タスクは残しています。', 'error');
        return;
    }
    finally {
        boardMutation = false;
        boardRefreshControls();
    }
    // UIから消し、サーバー側では削除履歴へ保存する。Undoでは同じデータを復元する。
    tasks.splice(index, 1);
    renderAll();
    const shortTitle = task.title.length > 20 ? task.title.slice(0, 20) + '…' : task.title;
    showUndoToast({
        message: `「${shortTitle}」を削除しました`,
        onUndo: () => {
            void (async () => {
                try {
                    const response = await apiFetch(receipt.restore_url, { method: 'POST' });
                    if (!response.ok)
                        throw new Error('restore');
                    if (currentSetId === setId) {
                        tasks.splice(Math.min(index, tasks.length), 0, task);
                        renderAll();
                    }
                    showToast('元に戻しました。', 'success');
                }
                catch (_a) {
                    showToast('復元できませんでした。ごみ箱から復元してください。', 'error');
                }
            })();
        },
        onCommit: () => { },
    });
}
// 削除履歴から同じIDのタスクを復元する（Undo用）
async function moveTask(localId, newStatus) {
    if (requireDemoLogin())
        return;
    const task = getTaskByLocalId(localId);
    if (!task || task.status === newStatus || task.savedState !== 'saved' || boardMutation)
        return;
    const oldStatus = task.status;
    task.status = newStatus;
    task.savedState = 'saving';
    renderAll();
    if (task.serverId !== null) {
        try {
            await apiUpdateTask(task.serverId, { status: newStatus });
            const t = getTaskByLocalId(localId);
            if (t) {
                t.savedState = 'saved';
                updateCardSavedState(localId);
            }
        }
        catch (error) {
            const t = getTaskByLocalId(localId);
            if (t) {
                if (error instanceof Error && error.message === 'demo') {
                    t.status = oldStatus;
                    t.savedState = 'saved';
                    renderAll();
                    return;
                }
                t.savedState = 'error';
                updateCardSavedState(localId);
            }
        }
    }
}
function clearAllTasks() {
    if (requireDemoLogin())
        return;
    if (!boardCanLeave())
        return;
    if (tasks.length === 0)
        return;
    showConfirm({
        message: 'このセットのタスクをすべて削除しますか？',
        confirmLabel: 'すべて削除',
        danger: true,
        onConfirm: () => { void runClearAllTasks(); },
    });
}
async function runClearAllTasks() {
    if (!boardCanLeave())
        return;
    boardMutation = true;
    boardRefreshControls();
    try {
        await apiClearTasks();
        tasks = [];
        renderAll();
        showToast('削除しました。ごみ箱から元に戻せます。', 'success');
    }
    catch (_a) {
        showToast('削除できませんでした。タスクは残しています。', 'error');
    }
    finally {
        boardMutation = false;
        boardRefreshControls();
    }
}
// =========================================================
// 初期ロード（サーバーからデータ取得）
// =========================================================
async function loadFromServer() {
    var _a;
    const requestId = ++boardLoadVersion;
    boardLoading = true;
    boardElement('boardRetry').hidden = true;
    boardElement('boardProgressText').textContent = 'タスクを読み込んでいます…';
    boardFeedback('');
    boardRefreshControls();
    try {
        // 初回と再試行はセットとタスクの両方が揃うまで操作を有効にしない。
        const initial = document.getElementById('initial-board');
        let serverTasks;
        if (initial) {
            initial.remove();
            const data = JSON.parse(initial.textContent || '');
            if (!isSetList(data) || !data.sets[0] || !isTaskList(data) || !('selected' in data)
                || !data.sets.some(set => set.id === data.selected))
                throw new Error('board');
            sets = data.sets;
            const preferred = Number(new URLSearchParams(location.search).get('set') || localStorage.getItem(SET_STORAGE_KEY));
            currentSetId = sets.some(set => set.id === preferred) ? preferred : data.sets[0].id;
            renderSetTabs();
            serverTasks = data.selected === currentSetId ? data.tasks : await apiGetTasks();
        }
        else {
            if (currentSetId === null)
                await initSets();
            serverTasks = await apiGetTasks();
        }
        if (requestId !== boardLoadVersion)
            return;
        tasks = serverTasks.map(st => ({
            localId: generateLocalId(),
            serverId: st.id,
            title: st.title,
            status: st.status,
            order: st.order,
            savedState: 'saved',
        }));
        renderAll();
        boardFeedback('');
        const match = /^#hit-todo-([0-9]{1,18})$/.exec(location.hash);
        const selected = match && tasks.find(t => t.serverId === Number(match[1]));
        if (selected) {
            (_a = document.querySelector('[data-board-status="' + selected.status + '"]')) === null || _a === void 0 ? void 0 : _a.click();
            const card = document.querySelector('[data-local-id="' + CSS.escape(selected.localId) + '"]');
            if (card) {
                card.classList.add('life-hit');
                card.tabIndex = -1;
                card.focus({ preventScroll: true });
                card.scrollIntoView({ block: 'center' });
            }
            history.replaceState(history.state, '', location.pathname + location.search);
        }
    }
    catch (_b) {
        if (requestId !== boardLoadVersion)
            return;
        boardElement('boardProgressText').textContent = '読み込みに失敗しました';
        boardFeedback('通信を確認して再試行してください。');
        boardElement('boardRetry').hidden = false;
        return;
    }
    finally {
        if (requestId === boardLoadVersion) {
            boardLoading = false;
            boardRefreshControls();
        }
    }
}
async function initSets() {
    sets = await apiGetSets();
    if (!sets[0])
        throw new Error('セットを取得できませんでした');
    const savedId = Number(localStorage.getItem(SET_STORAGE_KEY));
    currentSetId = sets.some(s => s.id === savedId) ? savedId : sets[0].id;
    renderSetTabs();
    boardRefreshControls();
}
// =========================================================
// レンダリング
// =========================================================
function escapeHtml(text) {
    const div = document.createElement('div');
    div.appendChild(document.createTextNode(text));
    return div.innerHTML;
}
function renderColumn(status) {
    const container = document.getElementById(`tasks-${status}`);
    const countEl = document.getElementById(`count-${status}`);
    if (!container)
        return;
    const columnTasks = tasks.filter(t => t.status === status);
    container.innerHTML = '';
    columnTasks.forEach(task => container.appendChild(createTaskCard(task)));
    if (!columnTasks.length) {
        const empty = document.createElement('p');
        empty.className = 'board-empty';
        empty.textContent = status === 'done' ? '完了したタスクがここに並びます' : 'まだタスクはありません';
        container.appendChild(empty);
    }
    const filterCount = document.getElementById(`filter-count-${status}`);
    if (filterCount)
        filterCount.textContent = String(columnTasks.length);
    if (countEl)
        countEl.textContent = String(columnTasks.length);
}
function renderAll() {
    var _a;
    const focused = document.activeElement;
    const focusedCard = focused === null || focused === void 0 ? void 0 : focused.closest('.kanban-task-card');
    const focusedId = focusedCard === null || focusedCard === void 0 ? void 0 : focusedCard.dataset.localId;
    const wasComplete = focused === null || focused === void 0 ? void 0 : focused.classList.contains('board-complete');
    renderColumn('todo');
    renderColumn('doing');
    renderColumn('done');
    const done = tasks.filter(t => t.status === 'done').length;
    boardElement('boardProgressText').textContent = tasks.length ? `${tasks.length}件のうち ${done}件が完了` : '頭の中の「やること」を、ここに。';
    const progress = document.getElementById('boardProgress');
    progress.max = tasks.length || 1;
    progress.value = done;
    boardRefreshControls();
    if (focusedId) {
        const replacement = document.querySelector(`[data-local-id="${CSS.escape(focusedId)}"] ${wasComplete ? '.board-complete' : '.kanban-task-text'}`);
        const fallback = window.innerWidth < 768
            ? document.querySelector('[data-board-status][aria-pressed="true"]')
            : document.getElementById('input-todo');
        (_a = ((replacement === null || replacement === void 0 ? void 0 : replacement.getClientRects().length) ? replacement : fallback)) === null || _a === void 0 ? void 0 : _a.focus({ preventScroll: true });
    }
}
function updateCardSavedState(localId) {
    const card = document.querySelector(`[data-local-id="${CSS.escape(localId)}"]`);
    const task = getTaskByLocalId(localId);
    if (!card || !task)
        return;
    card.classList.remove('saving', 'save-error');
    if (task.savedState === 'saving') {
        card.classList.add('saving');
    }
    else if (task.savedState === 'error') {
        card.classList.add('save-error');
    }
    // 未保存ドットを更新
    const dot = card.querySelector('.kanban-task-unsaved-dot');
    if (task.savedState !== 'saved') {
        if (!dot) {
            const newDot = document.createElement('span');
            newDot.className = 'kanban-task-unsaved-dot';
            newDot.title = task.savedState === 'error' ? '保存失敗' : '保存中...';
            const deleteOverlay = card.querySelector('.kanban-task-delete-overlay');
            if (deleteOverlay)
                card.insertBefore(newDot, deleteOverlay);
        }
        else {
            dot.title = task.savedState === 'error' ? '保存失敗' : '保存中...';
        }
    }
    else {
        dot === null || dot === void 0 ? void 0 : dot.remove();
    }
    card.querySelectorAll('.board-card-action').forEach(button => { button.disabled = task.savedState !== 'saved'; });
    card.draggable = task.savedState === 'saved' && !window.matchMedia('(pointer: coarse)').matches;
    boardRefreshControls();
}
function createTaskCard(task) {
    var _a, _b;
    const card = document.createElement('div');
    card.className = 'kanban-task-card';
    if (task.savedState === 'saving')
        card.classList.add('saving');
    if (task.savedState === 'error')
        card.classList.add('save-error');
    card.dataset.localId = task.localId;
    card.draggable = task.savedState === 'saved' && !window.matchMedia('(pointer: coarse)').matches;
    const unsavedIndicator = task.savedState !== 'saved'
        ? `<span class="kanban-task-unsaved-dot" title="${task.savedState === 'error' ? '保存失敗' : '保存中...'}"></span>`
        : '';
    card.innerHTML = `
        <button type="button" class="board-card-action board-complete" aria-label="${task.status === 'done' ? '未完了に戻す' : '完了にする'}" ${task.savedState !== 'saved' ? 'disabled' : ''}><i class="${task.status === 'done' ? 'fas fa-check-circle' : 'far fa-circle'}" aria-hidden="true"></i></button>
        <button type="button" class="board-card-action kanban-task-text" ${task.savedState !== 'saved' ? 'disabled' : ''}>${escapeHtml(task.title)}</button>
        ${unsavedIndicator}
        <button type="button" class="kanban-task-delete-overlay" aria-label="「${escapeHtml(task.title)}」を削除" title="削除">
            <i class="fas fa-trash-alt" aria-hidden="true"></i> 削除
        </button>
    `;
    const plan = document.querySelector('[data-plan-link]');
    if (plan && task.serverId && task.status !== 'done') {
        const link = document.createElement('a');
        link.className = 'plan-row';
        link.setAttribute('aria-label', task.title + 'を予定にする');
        link.title = '予定にする';
        link.href = plan.href + '?todo=' + task.serverId;
        const icon = document.createElement('i');
        icon.className = 'far fa-calendar-plus';
        link.append(icon);
        card.append(link);
    }
    (_a = card.querySelector('.kanban-task-text')) === null || _a === void 0 ? void 0 : _a.addEventListener('click', () => openBoardTaskEditor(task.localId));
    (_b = card.querySelector('.board-complete')) === null || _b === void 0 ? void 0 : _b.addEventListener('click', () => {
        void moveTask(task.localId, task.status === 'done' ? 'todo' : 'done').then(() => boardFeedback(task.savedState === 'saved' ? '状態を更新しました。' : '保存できませんでした。再試行してください。'));
    });
    // 削除オーバーレイ（長押し後に表示）のクリックで削除
    const deleteOverlay = card.querySelector('.kanban-task-delete-overlay');
    if (deleteOverlay) {
        deleteOverlay.addEventListener('click', (e) => {
            e.stopPropagation();
            deactivateDeleteMode();
            void deleteTask(task.localId);
        });
        // タッチ時にカードのタッチハンドラへの伝播を防ぐ
        deleteOverlay.addEventListener('touchstart', (e) => { e.stopPropagation(); }, { passive: false });
        deleteOverlay.addEventListener('touchend', (e) => { e.stopPropagation(); }, { passive: false });
    }
    // ダブルクリックで編集（PC）
    card.addEventListener('dblclick', (e) => {
        if (e.target.closest('button, input, textarea'))
            return;
        if (deletePendingLocalId === task.localId) {
            deactivateDeleteMode();
            return;
        }
        openBoardTaskEditor(task.localId);
    });
    // PC: 長押し検出（mousedown/mouseup/mouseleave）
    card.addEventListener('mousedown', (e) => {
        if (e.button !== 0)
            return;
        if (e.target.closest('button, input, textarea') || window.matchMedia('(pointer: coarse)').matches)
            return;
        if (deletePendingLocalId) {
            deactivateDeleteMode();
            return;
        }
        startLongPressTimer(task.localId);
    });
    card.addEventListener('mouseup', cancelLongPressTimer);
    card.addEventListener('mouseleave', cancelLongPressTimer);
    // PC: HTML5 Drag & Drop
    card.addEventListener('dragstart', (e) => {
        cancelLongPressTimer();
        handleDragStart(e);
    });
    card.addEventListener('dragend', handleDragEnd);
    // タッチはブラウザのスクロール・ズームへ委ねる。操作は明示的なボタンから。
    return card;
}
// =========================================================
// 長押し削除モード
// =========================================================
function startLongPressTimer(localId) {
    cancelLongPressTimer();
    longPressTimerId = setTimeout(() => {
        activateDeleteMode(localId);
    }, LONG_PRESS_DURATION);
}
function cancelLongPressTimer() {
    if (longPressTimerId !== null) {
        clearTimeout(longPressTimerId);
        longPressTimerId = null;
    }
}
function activateDeleteMode(localId) {
    deactivateDeleteMode();
    const card = document.querySelector(`[data-local-id="${CSS.escape(localId)}"]`);
    if (!card)
        return;
    deletePendingLocalId = localId;
    card.classList.add('delete-pending');
    card.draggable = false;
    // 軽いバイブレーションフィードバック（対応端末のみ）
    if (navigator.vibrate)
        navigator.vibrate(40);
    // 3秒後に自動キャンセル
    deleteModeAutoTimeoutId = setTimeout(deactivateDeleteMode, DELETE_MODE_TIMEOUT);
    // カード外クリックでキャンセル
    setTimeout(() => {
        document.addEventListener('click', handleOutsideClickForDeleteMode, { once: true });
    }, 0);
}
function deactivateDeleteMode() {
    if (deleteModeAutoTimeoutId !== null) {
        clearTimeout(deleteModeAutoTimeoutId);
        deleteModeAutoTimeoutId = null;
    }
    if (!deletePendingLocalId)
        return;
    const card = document.querySelector(`[data-local-id="${CSS.escape(deletePendingLocalId)}"]`);
    if (card) {
        card.classList.remove('delete-pending');
        card.draggable = !window.matchMedia('(pointer: coarse)').matches;
    }
    deletePendingLocalId = null;
}
function handleOutsideClickForDeleteMode(e) {
    const target = e.target;
    if (!target.closest('.kanban-task-delete-overlay')) {
        deactivateDeleteMode();
    }
}
// =========================================================
// インライン編集
// =========================================================
function showDeleteZone() {
    const zone = document.getElementById('kanbanDeleteZone');
    if (zone)
        zone.classList.add('active');
}
function hideDeleteZone() {
    const zone = document.getElementById('kanbanDeleteZone');
    if (zone)
        zone.classList.remove('active', 'drag-over');
}
function initializeDeleteZone() {
    const zone = document.getElementById('kanbanDeleteZone');
    if (!zone)
        return;
    zone.addEventListener('dragover', (e) => {
        e.preventDefault();
        if (e.dataTransfer)
            e.dataTransfer.dropEffect = 'move';
        zone.classList.add('drag-over');
    });
    zone.addEventListener('dragleave', (e) => {
        if (zone.contains(e.relatedTarget))
            return;
        zone.classList.remove('drag-over');
    });
    zone.addEventListener('drop', (e) => {
        e.preventDefault();
        zone.classList.remove('drag-over');
        if (draggedLocalId) {
            void deleteTask(draggedLocalId);
        }
        hideDeleteZone();
    });
}
function initializeColumnDropZones() {
    document.querySelectorAll('.kanban-tasks').forEach(col => {
        col.addEventListener('dragover', (e) => {
            if (!isDesktopLayout())
                return;
            e.preventDefault();
            if (e.dataTransfer)
                e.dataTransfer.dropEffect = 'move';
            col.classList.add('drag-over');
        });
        col.addEventListener('dragleave', (e) => {
            if (col.contains(e.relatedTarget))
                return;
            col.classList.remove('drag-over');
        });
        col.addEventListener('drop', (e) => {
            e.preventDefault();
            col.classList.remove('drag-over');
            if (!isDesktopLayout())
                return;
            const status = col.dataset.status || '';
            if (draggedLocalId && status) {
                void moveTask(draggedLocalId, status);
            }
        });
    });
}
function handleDragStart(e) {
    if (!isDesktopLayout() || window.matchMedia('(pointer: coarse)').matches || !boardCanLeave()) {
        e.preventDefault();
        return;
    }
    dragSourceEl = e.currentTarget;
    draggedLocalId = dragSourceEl.dataset.localId || null;
    dragSourceEl.classList.add('dragging');
    if (e.dataTransfer) {
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', draggedLocalId || '');
    }
    requestAnimationFrame(() => {
        if (isDesktopLayout()) {
            showDeleteZone();
        }
    });
}
function handleDragEnd(_e) {
    if (dragSourceEl)
        dragSourceEl.classList.remove('dragging');
    dragSourceEl = null;
    draggedLocalId = null;
    hideDeleteZone();
    document.querySelectorAll('.kanban-tasks').forEach(c => c.classList.remove('drag-over'));
}
// =========================================================
// ドラッグオーバーレイ（モバイル用5ゾーン）
// =========================================================
function handleInputKeypress(e) {
    if (e.key === 'Enter' && !e.isComposing) {
        e.preventDefault();
        const input = e.currentTarget;
        void addTask(input.dataset.status || '');
    }
}
// =========================================================
// リトライ
// =========================================================
const RETRY_INTERVAL_MS = 30000;
async function retryFailedTasks() {
    const failedTasks = tasks.filter(t => t.savedState === 'error');
    if (failedTasks.length === 0)
        return;
    for (const task of failedTasks) {
        if (!getTaskByLocalId(task.localId))
            continue;
        task.savedState = 'saving';
        updateCardSavedState(task.localId);
        try {
            if (task.serverId === null) {
                const saved = await apiCreateTask(task.title, task.status);
                const t = getTaskByLocalId(task.localId);
                if (t) {
                    t.serverId = saved.id;
                    t.savedState = 'saved';
                    updateCardSavedState(t.localId);
                }
            }
            else {
                await apiUpdateTask(task.serverId, { title: task.title, status: task.status });
                const t = getTaskByLocalId(task.localId);
                if (t) {
                    t.savedState = 'saved';
                    updateCardSavedState(t.localId);
                }
            }
        }
        catch (_a) {
            const t = getTaskByLocalId(task.localId);
            if (t) {
                t.savedState = 'error';
                updateCardSavedState(t.localId);
            }
        }
    }
    boardFeedback(tasks.some(t => t.savedState === 'error') ? '保存できませんでした。通信を確認して再試行してください。' : '保存しました。');
}
// =========================================================
// 初期化
// =========================================================
function initializeInputs() {
    document.querySelectorAll('.kanban-input').forEach(el => {
        el.addEventListener('keypress', (e) => handleInputKeypress(e));
    });
}
AppPage.init(['temp_task_board'], () => {
    const signal = AppPage.signal();
    sets = [];
    tasks = [];
    currentSetId = null;
    boardLoading = true;
    boardMutation = false;
    boardSelectedTask = null;
    deletePendingLocalId = null;
    initializeBoardExperience();
    initializeDeleteZone();
    initializeColumnDropZones();
    initializeInputs();
    void loadFromServer();
    AppPage.guard(() => !boardLoading && !boardMutation && tasks.every(t => t.savedState === 'saved'));
    document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && deletePendingLocalId)
            deactivateDeleteMode();
    }, { signal });
    const timer = setInterval(() => { void retryFailedTasks(); }, RETRY_INTERVAL_MS);
    window.addEventListener('online', () => { void retryFailedTasks(); }, { signal });
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible')
            void retryFailedTasks();
    }, { signal });
    signal.addEventListener('abort', () => {
        boardLoadVersion++;
        clearInterval(timer);
        if (longPressTimerId !== null)
            clearTimeout(longPressTimerId);
        if (deleteModeAutoTimeoutId !== null)
            clearTimeout(deleteModeAutoTimeoutId);
        document.removeEventListener('click', handleOutsideClickForDeleteMode);
        boardReturnFocus = dragSourceEl = null;
        tasks = [];
        sets = [];
    });
});
