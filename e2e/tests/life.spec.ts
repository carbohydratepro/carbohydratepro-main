import { expect, test } from "../fixtures/base";
import { getCredentialsOrSkip, login } from "../fixtures/auth";
import { expectNoHorizontalOverflow } from "../fixtures/http";

test("E2E-LIFE-001 ホームの達成と取消、登録と検索をPCとスマホで行う", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-001
  await login(page, getCredentialsOrSkip());
  await page.goto("/carbohydratepro/home/");
  const habit = page.getByRole("button", { name: "E2E毎日の習慣 の記録" });
  for (const stage of ["true", "false"]) {
    await habit.click();
    await expect(habit).toHaveAttribute("aria-pressed", stage);
  }
  await page.keyboard.press("Control+k");
  const dialog = page.getByRole("dialog", { name: "登録・検索" });
  await expect(dialog.getByRole("searchbox")).toBeFocused();
  await dialog.getByRole("button", { name: "メモ", exact: true }).click();
  const title = "life<check>" + Date.now();
  await dialog.getByLabel("メモのタイトル").fill(title);
  await Promise.all([page.waitForEvent("load"), dialog.getByRole("button", { name: "登録する" }).click()]);
  await page.setViewportSize({ width: 320, height: 640 });
  await page.getByRole("button", { name: "クイック登録と横断検索" }).click();
  await dialog.getByRole("searchbox").fill(title);
  await dialog.getByRole("button", { name: "検索", exact: true }).click();
  await expect(dialog.getByRole("link", { name: new RegExp(title) })).toBeVisible();
  await expectNoHorizontalOverflow(page);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});

test("E2E-LIFE-002 ToDoを登録して日付を指定し予定にする", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-002
  await login(page, getCredentialsOrSkip());
  await page.goto("/carbohydratepro/tasks/board/");
  await page.getByRole("button", { name: "クイック登録と横断検索" }).click();
  const name = "life2-" + Date.now();
  const dialog = page.locator("#lifeQuick");
  await dialog.getByLabel("やること").fill(name);
  await dialog.getByRole("button", { name: "登録する" }).click();
  await expect(dialog).toBeHidden();
  await page.getByRole("link", { name: "予定にする", exact: true }).click();
  await page.setViewportSize({ width: 320, height: 640 });
  await page.getByLabel("予定にするToDo").selectOption({ label: name });
  await page.getByLabel("予定日").fill("2027-01-03");
  await expectNoHorizontalOverflow(page);
  await page.getByRole("button", { name: "予定に登録する" }).click();
  await expect(page).toHaveURL(/target_date=2027-01-03/);
});

test("E2E-LIFE-003 スマホで変更した表示順と外観をPCで開き直す", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-003
  await login(page, getCredentialsOrSkip());
  await page.setViewportSize({ width: 320, height: 660 });
  await page.goto("/carbohydratepro/home/");
  const settings = page.getByRole("link", { name: "ホームと外観の設定" });
  await settings.click();
  await page.getByLabel("外観", { exact: true }).selectOption("dark");
  await page.getByRole("checkbox", { name: "今月の収支" }).uncheck();
  await page.getByRole("button", { name: "今日の習慣を上に移動" }).click();
  await expectNoHorizontalOverflow(page);
  await page.getByRole("button", { name: "設定を保存" }).click();
  await expect(settings).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 824 });
  await page.reload();
  await expect(page.locator("html")).toHaveCSS("color-scheme", "dark");
  await expect(page.locator(".dashboard-totals")).toHaveCount(0);
  await expect(page.locator(".dashboard-page .card-header").first()).toContainText("今日の習慣");
  await settings.click();
  await page.getByRole("button", { name: "初期設定に戻す" }).click();
  await expect(page.locator(".dashboard-totals")).toBeVisible();
});
