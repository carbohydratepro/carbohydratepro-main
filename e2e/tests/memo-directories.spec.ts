import { expect, test, visibleBounds } from '../fixtures/base';
import { getCredentialsOrSkip, login } from '../fixtures/auth';
import { expectNoHorizontalOverflow, uniqueName } from '../fixtures/http';

test('E2E-MEMO-DIR-003 狭い画面でも操作名が折り返されず選択を切り替えられる', async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-memo-dir-003
  await login(page, getCredentialsOrSkip());
  await page.goto('/carbohydratepro/memos/');
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  const select = page.getByRole('button', { name: '選択', exact: true });
  for (const width of [320, 360, 390, 1280]) {
    await page.setViewportSize({ width, height: 844 });
    await expectNoHorizontalOverflow(page);
    const buttonRows = new Set<number>();
    for (const action of [
      select,
      page.getByRole('link', { name: '新しいフォルダー', exact: true }),
      page.getByRole('button', { name: '新規メモ作成', exact: true }),
    ]) {
      await expect(action).toBeInViewport({ ratio: 1 });
      const { top, lines } = await action.evaluate(element => {
        const range = document.createRange();
        range.selectNodeContents(element);
        return {
          top: Math.round(element.getBoundingClientRect().top),
          lines: new Set(Array.from(range.getClientRects(), rect => rect.top)).size,
        };
      });
      buttonRows.add(top);
      expect(lines, width + 'px ' + await action.innerText()).toBe(1);
    }
    expect(buttonRows.size, width + 'px 操作ボタンの行数').toBe(1);
    await expect(page.getByRole('link', { name: 'メモ設定' })).toBeInViewport({ ratio: 1 });
    await select.click();
    await expect(select).toHaveAttribute('aria-pressed', 'true');
    await select.click();
    await expect(select).toHaveAttribute('aria-pressed', 'false');
  }
});

for (const width of [1280, 390]) {
  test(`E2E-MEMO-DIR-001 フォルダー階層で作成・閲覧・複製・移動・削除 (${width}px)`, async ({ page }, testInfo) => {
    // Spec: docs/e2e/release-test-spec.md#e2e-memo-dir-001
    await login(page, getCredentialsOrSkip());
    await page.setViewportSize({ width, height: 844 });
    await page.goto('/carbohydratepro/memos/');
    await page.evaluate(() => { document.body.dataset.memoPreserved = 'yes'; });
    const folder = uniqueName('資料');
    const child = uniqueName('会議');
    const title = uniqueName('議事録');
    for (const name of [folder, child]) {
      await page.getByRole('link', { name: '新しいフォルダー' }).click();
      await page.getByLabel('名前', { exact: true }).fill(name);
      await page.getByRole('button', { name: '保存', exact: true }).click();
      await page.getByRole('link', { name, exact: true }).click();
      await expect(page.locator('.memo-breadcrumb [aria-current="page"]')).toHaveText(name);
    }
    // 同じ成功通知が消えるまで待つと、連続表示の不具合を見逃す。
    const success = page.locator('.app-toast-success');
    await expect(success.getByText('変更を反映しました。', { exact: true })).toBeVisible();
    expect(await success.count()).toBe(1);
    const folderUrl = page.url();
    await expect(page.getByRole('navigation', { name: 'フォルダーの場所' })).toContainText(folder);
    await page.getByRole('button', { name: '新規メモ' }).click();
    const modal = page.locator('#createMemoModal');
    const folderId = new URL(folderUrl).searchParams.get('folder');
    if (!folderId) throw new Error('フォルダーIDがありません');
    await expect(modal.getByLabel('フォルダー', { exact: true })).toHaveValue(folderId);
    await modal.getByLabel('タイトル', { exact: true }).fill(title);
    await modal.getByLabel('種別', { exact: true }).selectOption({ label: 'メモ' });
    await modal.getByLabel('詳細', { exact: true }).fill('第一行\n第二行 <script>alert(1)</script>');
    await modal.getByRole('button', { name: '登録', exact: true }).click();
    await expect(modal).toBeHidden();
    await expect(page.getByRole('link', { name: title, exact: true })).toBeVisible();
    expect(await success.count()).toBe(1);
    await page.getByRole('link', { name: title, exact: true }).click();
    await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
    await expect(page.getByRole('article', { name: 'メモ本文' })).toContainText('第二行 <script>');
    await expectNoHorizontalOverflow(page);
    await expect(page).toHaveURL(folderUrl);
    await page.locator('#memoExplorerModal').getByRole('button', { name: '閉じる' }).click();
    await page.getByRole('button', { name: `${title}の操作`, exact: true }).click();
    const menu = page.locator('.memo-entry .dropdown-menu.show');
    await expect(menu).toBeVisible();
    for (const item of await menu.locator('a, button').all()) {
      await item.click({ trial: true });
      const bounds = await visibleBounds(item);
      expect(bounds.x).toBeGreaterThanOrEqual(0);
      expect(bounds.x + bounds.width).toBeLessThanOrEqual(width);
      expect(bounds.y + bounds.height).toBeLessThanOrEqual(844);
    }
    await page.screenshot({ path: testInfo.outputPath(`memo-menu-${width}.png`) });
    await page.getByRole('link', { name: '複製', exact: true }).click();
    await page.getByLabel('名前', { exact: true }).fill(title + 'コピー');
    await page.getByLabel('保存先').selectOption('');
    await page.getByRole('button', { name: '複製', exact: true }).click();
    await expect(page.locator('#editMemoModal')).toBeHidden();
    await expect(page).toHaveURL(folderUrl);
    await page.getByRole('navigation', { name: 'フォルダーの場所' }).getByRole('link', { name: 'メモ', exact: true }).click();
    await expect(page.getByRole('link', { name: title + 'コピー', exact: true })).toBeVisible();
    await expect(page.locator('body')).toHaveAttribute('data-memo-preserved', 'yes');
    await page.getByRole('button', { name: '選択', exact: true }).click();
    await page.getByRole('link', { name: folder, exact: true }).click();
    await page.getByRole('link', { name: title + 'コピー', exact: true }).click();
    await expect(page.getByRole('checkbox', { name: folder + 'を選択', exact: true })).toBeChecked();
    await expect(page.getByRole('checkbox', { name: title + 'コピーを選択', exact: true })).toBeChecked();
    await expect(page.locator('.bulk-action-count')).toHaveText('2件を選択中');
    await page.locator('.bulk-action-delete').click();
    await page.getByRole('button', { name: '元に戻す', exact: true }).click();
    await expect(page.getByRole('link', { name: folder, exact: true })).toBeVisible();
    await page.getByRole('button', { name: `${folder}の操作`, exact: true }).click();
    await page.getByRole('link', { name: '名前変更・移動', exact: true }).click();
    await page.getByLabel('名前', { exact: true }).fill(folder + '改');
    await page.getByRole('button', { name: '保存', exact: true }).click();
    await page.getByRole('button', { name: `${folder}改の操作`, exact: true }).click();
    await page.getByRole('link', { name: '削除', exact: true }).click();
    await expect(page.getByText(/フォルダー2件とメモ1件/)).toBeVisible();
    await page.getByRole('dialog', { name: '削除の確認' }).getByRole('button', { name: '削除', exact: true }).click();
    await expect(page.getByRole('link', { name: folder + '改', exact: true })).toHaveCount(0);
    await expect(page.getByRole('link', { name: title + 'コピー', exact: true })).toBeVisible();
  });
  test(`E2E-MEMO-DIR-002 デモで階層を移動し操作時はログイン案内のみ (${width}px)`, async ({ page }) => {
    // Spec: docs/e2e/release-test-spec.md#e2e-memo-dir-002
    await page.setViewportSize({ width, height: 844 });
    await page.goto('/demo/memos/');
    await page.getByRole('link', { name: '学習', exact: true }).click();
    await page.getByRole('link', { name: 'Python', exact: true }).click();
    await expectNoHorizontalOverflow(page);
    await page.getByRole('link', { name: 'Python学習メモ', exact: true }).click();
    await expect(page.getByRole('dialog', { name: 'この操作にはログインが必要です' })).toBeVisible();
    await expect(page.locator('.app-toast')).toHaveCount(0);
    await expect(page).toHaveURL(/\/demo\/memos\/\?folder=3/);
  });
}
