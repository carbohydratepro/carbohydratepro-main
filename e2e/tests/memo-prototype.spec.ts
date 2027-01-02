import { expect, test } from "../fixtures/base";
import { getCredentialsOrSkip, login } from "../fixtures/auth";
import { expectNoHorizontalOverflow, uniqueName } from "../fixtures/http";

test.use({ serviceWorkers: "block" });

for (const width of [390, 1280]) {
  test(`E2E-MEMO-UI-002 変更したメモを閉じる前に破棄を確認する (${width}px)`, async ({ page }) => {
    // Spec: docs/e2e/release-test-spec.md#e2e-memo-ui-002
    await login(page, getCredentialsOrSkip());
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/carbohydratepro/memos/");
    const create = page.getByRole("button", { name: /新規メモ/ });
    const modal = page.locator("#createMemoModal");
    const title = modal.getByLabel("タイトル", { exact: true });
    const content = modal.getByLabel("詳細", { exact: true });
    const confirm = page.getByRole("alertdialog", { name: /破棄しますか/ });
    const resume = confirm.getByRole("button", { name: "編集を続ける" });
    await create.click();
    await expect(title).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(modal).toBeHidden();
    await create.click();
    await expect(title).toBeFocused();
    await title.fill("作業中のメモ");
    await content.fill("消さない本文");
    await modal.getByLabel("お気に入り").check();
    await page.keyboard.press("Escape");
    await expect(resume).toBeFocused();
    await expectNoHorizontalOverflow(page);
    await page.keyboard.press("Escape");
    await expect(confirm).toBeHidden();
    await expect(modal).toBeVisible();
    await modal.getByRole("button", { name: "閉じる" }).click();
    await resume.click();
    await expect(confirm).toBeHidden();
    await expect(title).toHaveValue("作業中のメモ");
    await expect(content).toHaveValue("消さない本文");
    await expect(modal.getByLabel("お気に入り")).toBeChecked();
    await modal.click({ position: { x: 2, y: 2 } });
    await confirm.getByRole("button", { name: "破棄する" }).click();
    await expect(modal).toBeHidden();
    await create.click();
    await expect(title).toBeFocused();
    await expect(title).toHaveValue("");
    await expect(content).toHaveValue("");
    await modal.getByRole("button", { name: "キャンセル" }).click();
    await expect(modal).toBeHidden();
  });
}

test("E2E-MEMO-UI-001 メモの保存状態・エラー・操作メニューを確認する", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-memo-ui-001
  await login(page, getCredentialsOrSkip());
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/carbohydratepro/memos/");
  const title = uniqueName("memo-prototype");
  await page.getByRole("button", { name: /新規メモ/ }).click();
  const modal = page.locator("#createMemoModal");
  await modal.getByLabel("タイトル", { exact: true }).fill(title);
  await modal.getByLabel("種別", { exact: true }).selectOption({ label: "メモ" });
  await modal.locator('[name="content"]').fill('<img src=x onerror="window.memoUnsafe=true"> 試作メモ');
  await page.route("**/memos/create/", async route => {
    await new Promise(resolve => setTimeout(resolve, 400));
    await route.fulfill({ json: { success: false, errors: { title: ["入力内容を確認してください（検証用）"] } } });
  });
  await modal.getByRole("button", { name: "登録", exact: true }).click();
  await expect(modal.getByRole("button", { name: "保存中…", exact: true })).toBeDisabled();
  await expect(modal.locator('[name="title"]')).toHaveAttribute("aria-invalid", "true");
  await expect(modal.locator('[name="title"]')).toHaveValue(title);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "編集を続ける" }).click();
  await expect(modal.getByLabel("タイトル", { exact: true })).toHaveValue(title);
  await page.unroute("**/memos/create/");
  await modal.getByRole("button", { name: "登録", exact: true }).click();
  await expect(page.getByText("変更を反映しました。", { exact: true })).toBeVisible();
  await page.getByRole('link', { name: title, exact: true }).click();
  await expect(page.getByRole('article', { name: 'メモ本文' })).toContainText('<img src=x');
  await expect(page.locator('.memo-full-content img')).toHaveCount(0);
  await page.locator('#memoExplorerModal').getByRole('button', { name: '閉じる' }).click();
  await page.evaluate(() => document.body.dataset.preserved = "yes");
  const favorite = page.getByRole("button", { name: `${title}のお気に入りを切り替え` });
  await favorite.click();
  await expect(favorite).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("body")).toHaveAttribute("data-preserved", "yes");
  await page.getByRole("button", { name: `${title}の操作`, exact: true }).click();
  await page.getByRole("button", { name: "編集する", exact: true }).click();
  await expect(page.locator("#editMemoModal").getByRole("heading", { name: "メモ編集" })).toBeVisible();
  const edit = page.locator("#editMemoModal");
  const editTitle = edit.getByLabel("タイトル", { exact: true });
  await editTitle.fill(title + "変更");
  await edit.getByRole("button", { name: "キャンセル" }).click();
  await page.getByRole("button", { name: "編集を続ける" }).click();
  await expect(editTitle).toHaveValue(title + "変更");
  await editTitle.fill(title);
  await edit.getByRole("button", { name: "キャンセル" }).click();
  await expect(page.locator("#editMemoModal")).toBeHidden();
  await page.getByRole("button", { name: `${title}の操作`, exact: true }).click();
  await page.getByRole("button", { name: "削除する", exact: true }).click();
  const deletion = page.locator("#deleteMemoModal");
  await expect(deletion).toContainText(title);
  await expectNoHorizontalOverflow(page);
  await deletion.getByRole("button", { name: "削除する", exact: true }).click();
  await expect(page.getByRole('link', { name: title, exact: true })).toHaveCount(0);
  await expect(page.getByText("メモを削除しました。ごみ箱から元に戻せます。", { exact: true })).toBeVisible();
  await expect(page.locator("#messageDialog")).toHaveCount(0);
});

test("E2E-MEMO-UI-003 圏外でも編集中の本文を保持し、復帰後に一度だけ送る", async ({ page, context }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-memo-ui-003
  await login(page, getCredentialsOrSkip());
  await page.goto("/carbohydratepro/memos/");
  const title = uniqueName("offline-memo");
  const text = "日本語の下書き".repeat(300);
  await page.getByRole("button", { name: /新規メモ/ }).click();
  const modal = page.locator("#createMemoModal");
  const submit = modal.getByRole("button", { name: "登録", exact: true });
  const content = modal.getByLabel("詳細", { exact: true });
  await modal.getByLabel("タイトル", { exact: true }).fill(title);
  await modal.getByLabel("種別", { exact: true }).selectOption({ label: "メモ" });
  const sizes: number[] = [];
  page.on("request", r => {
    if (r.method() === "POST" && r.url().endsWith("/memos/create/")) {
      const body = r.postDataBuffer();
      if (!body) throw new Error("メモ登録の送信内容がありません");
      sizes.push(body.length);
    }
  });
  await context.setOffline(true);
  try {
    await expect(modal.getByRole("status")).toContainText("オフライン");
    await content.fill(text);
    await submit.click();
    await expect(content).toHaveValue(text);
    expect(sizes).toHaveLength(0);
  } finally {
    await context.setOffline(false);
  }
  await expect(modal.getByRole("status")).toBeHidden();
  await submit.click();
  const entry = page.getByRole("link", { name: title });
  await expect(entry).toBeVisible();
  expect(sizes).toHaveLength(1);
  expect(sizes[0]).toBeLessThan(Buffer.byteLength(text) + 2000);
  await entry.click();
  await expect(page.getByRole("article", { name: "メモ本文" })).toContainText(text);
});
