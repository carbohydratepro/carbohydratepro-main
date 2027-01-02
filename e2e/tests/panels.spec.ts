import { expect, test } from '../fixtures/base';
import { getCredentialsOrSkip, login } from '../fixtures/auth';
import { uniqueName, postForm, deleteFirstItemContaining } from '../fixtures/http';

test.use({ serviceWorkers: 'block' });

test('E2E-PERF-002 主要画面の往復でナビを維持しToDoリストの追加取得を省く', async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#panels
  await login(page, getCredentialsOrSkip());
  const navigation = page.getByRole('navigation', { name: 'メイン', exact: true });
  const initial = await navigation.elementHandle();
  const documents: string[] = [];
  const apis: string[] = [];
  page.on('request', request => {
    if (request.resourceType() === 'document') documents.push(request.url());
    if (request.url().includes('/tasks/board/api/')) apis.push(request.url());
  });
  const screens = [
    ['ToDoリスト', 'temp_task_board'], ['スケジュール', 'task_list'], ['メモ', 'memo_list'],
    ['買いものリスト', 'shopping_list'], ['習慣', 'habit_dashboard'], ['家計簿', 'expenses_list'], ['ホーム', 'dashboard'],
  ];
  for (let round = 0; round < 2; round++) {
    for (const [label, screen] of screens) {
      const link = navigation.getByRole('link', { name: label, exact: true });
      const response = page.waitForResponse(res => res.request().headers()['x-app-view'] === '1');
      await link.click();
      const part = await response;
      expect(part.headers()['cache-control']).toContain('no-store');
      await expect(page.getByRole('main')).toHaveAttribute('data-screen', screen);
      await expect(link).toHaveClass(/\bactive\b/);
      await expect(link).toHaveAttribute('aria-current', 'page');
      await expect(navigation.locator('[aria-current="page"]')).toHaveCount(1);
      if (screen === 'temp_task_board') await expect(page.getByRole('textbox', { name: 'やること にタスクを追加' })).toBeEnabled();
      await expect(page.locator('.bulk-action-bar')).toHaveCount(['memo_list', 'shopping_list', 'expenses_list'].includes(screen) ? 1 : 0);
    }
  }
  await page.goBack();
  await expect(page.getByRole('main')).toHaveAttribute('data-screen', 'expenses_list');
  await page.goForward();
  await expect(page.getByRole('main')).toHaveAttribute('data-screen', 'dashboard');
  if (!initial) throw new Error('ナビゲーションを取得できません');
  expect(await initial.evaluate(nav => nav.isConnected)).toBe(true);
  expect(documents).toHaveLength(0);
  expect(apis).toHaveLength(0);
});

test('E2E-PERF-003 購入チェックは先に反映し保存エラーでは元に戻す', async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#panels
  await login(page, getCredentialsOrSkip());
  const base = '/carbohydratepro/shopping/';
  const title = uniqueName('fast-check');
  const created = await postForm(page, base + 'create/', {
    title, frequency: 'one_time', price: '120', remaining_count: '0', threshold_count: '0',
  });
  expect(created.ok()).toBe(true);
  await page.goto(base);
  try {
    const check = page.getByRole('button', { name: title + 'の購入済みを切り替え' });
    let finish!: () => void;
    const gate = new Promise<void>(resolve => { finish = resolve; });
    await page.route('**/shopping/toggle-check/*/', async route => {
      await gate;
      await route.fulfill({ json: { success: false } });
    }, { times: 1 });
    await check.click();
    try {
      await expect(check).toHaveAttribute('aria-pressed', 'true');
      await expect(check).toBeDisabled();
    } finally { finish(); }
    await expect(check).toHaveAttribute('aria-pressed', 'false');
    await expect(check).toBeEnabled();
    await check.click();
    await expect(check).toBeEnabled();
    await expect(check).toHaveAttribute('aria-pressed', 'true');
    await page.reload();
    await expect(check).toHaveAttribute('aria-pressed', 'true');
  } finally {
    await deleteFirstItemContaining(page, base, title);
  }
});

test('E2E-PERF-004 古い応答で遷移先を上書きしない', async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#panels
  await login(page, getCredentialsOrSkip());
  const nav = page.getByRole('navigation', { name: 'メイン', exact: true });
  let finish!: () => void;
  const gate = new Promise<void>(resolve => { finish = resolve; });
  await page.route('**/memos/', async route => {
    await gate;
    await route.continue();
  }, { times: 1 });
  const first = page.waitForRequest('**/memos/');
  await nav.getByRole('link', { name: 'メモ', exact: true }).click();
  await first;
  try {
    await nav.getByRole('link', { name: 'スケジュール', exact: true }).click();
    await expect(page.getByRole('main')).toHaveAttribute('data-screen', 'task_list');
  } finally { finish(); }
  await expect(page).toHaveURL(/\/tasks\/$/);
});
