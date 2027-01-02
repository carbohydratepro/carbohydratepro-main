import { expect, test, visibleBounds } from "../fixtures/base";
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

test("E2E-LIFE-004 圏外のメモをタブ内で保護して復帰後に同期する", async ({ page, context }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-004
  await login(page, getCredentialsOrSkip());
  await page.goto("/carbohydratepro/home/");
  await page.setViewportSize({ width: 390, height: 812 });
  const quick = page.locator("#lifeQuick");
  const open = page.getByRole("button", { name: "クイック登録と横断検索" });
  const note = "offline-life-" + Date.now();
  const pending = () => page.evaluate(() => Object.keys(sessionStorage).filter(k => k.startsWith("life.pending.")));
  await context.setOffline(true);
  try {
    await open.click();
    await quick.getByRole("button", { name: "メモ", exact: true }).click();
    await quick.getByLabel("メモのタイトル").fill(note);
    await quick.getByRole("button", { name: "登録する" }).click();
    await expect(quick).toBeHidden();
    await expect.poll(async () => (await pending()).length).toBe(1);
    expect(await page.evaluate(() => JSON.stringify(sessionStorage))).not.toContain(note);
    await open.click();
    await quick.getByRole("button", { name: "未送信を確認" }).click();
    await expect(quick.getByText(note)).toBeVisible();
  } finally { await context.setOffline(false); }
  await expect.poll(async () => (await pending()).length).toBe(0);
  await page.goto("/carbohydratepro/memos/");
  await expect(page.getByText(note, { exact: true })).toHaveCount(1);
});

for (const [id, format, title] of [
  ["005", "html", "登録の応答だけが失われても再送で重複しない"],
  ["012", "json", "登録時に別の操作のJSONを受けても同じ送信番号で再送する"],
] as const) {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-005 and #e2e-life-012
  test(`E2E-LIFE-${id} ${title}`, async ({ page }) => {
    await login(page, getCredentialsOrSkip());
    await page.goto("/carbohydratepro/home/");
    const title = "lost-life-" + Date.now();
    // Drop only the first creation response. Template and option requests use the same endpoint.
    let submission = "";
    await page.route("**/life/action/", async route => {
      const params = new URLSearchParams(route.request().postData() ?? "");
      if (params.get("op") !== "create" || submission) return route.continue();
      submission = params.get("submission") ?? "";
      expect(submission).toBeTruthy();
      const first = await route.fetch();
      expect(first.ok()).toBeTruthy();
      if (format === "html") await route.fulfill({ status: 200, contentType: "text/html", body: "" });
      else await route.fulfill({ status: 200, json: { done: true } });
    });
    await page.getByRole("button", { name: "クイック登録と横断検索" }).click();
    const dialog = page.locator("#lifeQuick");
    await dialog.getByRole("button", { name: "買い物", exact: true }).click();
    await dialog.getByLabel("商品名").fill(title);
    let responseCount = 0;
    const retry = page.waitForResponse(response => response.url().endsWith("/life/action/") &&
      new URLSearchParams(response.request().postData() ?? "").get("op") === "create" &&
      ++responseCount === 2 && response.ok() && response.headers()["content-type"]?.includes("application/json"));
    await dialog.getByRole("button", { name: "登録する" }).click();
    const saved = await retry;
    expect(new URLSearchParams(saved.request().postData() ?? "").get("submission")).toBe(submission);
    expect((await saved.json()).replayed).toBe(true);
    await page.goto("/carbohydratepro/shopping/");
    await expect(page.getByText(title, { exact: true })).toHaveCount(1);
  });
}

test("E2E-LIFE-006 ライフログと献立・月末予測を狭い画面でも操作する", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-006
  await login(page, getCredentialsOrSkip());
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/carbohydratepro/home/");
  await page.getByRole("link", { name: "ライフログ", exact: true }).click();
  const note = "journal-" + Date.now();
  await page.getByLabel("ひとこと日記").fill(note);
  await page.getByRole("button", { name: "日記を保存" }).click();
  await expect(page.getByLabel("ひとこと日記")).toHaveValue(note);
  await expectNoHorizontalOverflow(page);
  await page.getByRole("link", { name: "週間献立へ" }).click();
  await expect(page.locator(".life-meal-day")).toHaveCount(7);
  await page.getByRole("button", { name: /昼に料理を追加/ }).first().click();
  await expect(page.getByLabel("食事", { exact: true })).toHaveValue("noon");
  await expectNoHorizontalOverflow(page);
  await page.goto("/carbohydratepro/budget/");
  await expect(page.getByRole("heading", { name: "月末の収支予測" })).toBeVisible();
  await expectNoHorizontalOverflow(page);
});

test("E2E-LIFE-007 タブレットのToDo操作をサイドバーの内側に収める", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-007
  await page.goto("/demo/board/");
  for (const width of [768, 840, 992, 1024]) {
    await page.setViewportSize({ width, height: 820 });
    await expectNoHorizontalOverflow(page);
    for (const button of await page.locator(".temp-task-header .dropdown-item").all()) {
      const box = await visibleBounds(button);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
    }
  }
});

test("E2E-LIFE-008 端末保存は本人に限り再ログイン後に復元できる", async ({ page, context }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-008
  const { getSecondaryCredentialsOrSkip } = await import("../fixtures/auth");
  await login(page, getCredentialsOrSkip());
  const title = "recover-" + Date.now();
  const sheet = page.locator("#lifeQuick");
  await page.keyboard.press("Control+k");
  await sheet.locator(".life-recovery summary").click();
  await sheet.locator("[data-persist]").check();
  await sheet.locator('[data-kind=memo]').click();
  await sheet.getByLabel("メモのタイトル").fill(title);
  await context.setOffline(true);
  try {
    await sheet.locator("[data-save]").click();
    await expect(sheet).toBeHidden();
    expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain(title);
    await page.close();
  } finally { await context.setOffline(false); }
  await context.clearCookies();
  const next = await context.newPage();
  await login(next, getSecondaryCredentialsOrSkip());
  await next.keyboard.press("Control+k");
  await expect(next.locator("[data-recover]")).toBeHidden();
  await context.clearCookies();
  await login(next, getCredentialsOrSkip());
  await next.keyboard.press("Control+k");
  await next.locator("[data-sync-review]").click();
  await expect(next.locator("[data-sync-list]")).toContainText(title);
  next.once("dialog", d => d.accept());
  await next.locator("[data-recover]").click();
  await expect(next.locator("[data-recover]")).toBeHidden();
  await next.goto("/carbohydratepro/memos/");
  await expect(next.getByText(title, {exact:true})).toHaveCount(1);
  await next.close();
});

test("E2E-LIFE-009 スマホ下部からの登録とPCの検索結果移動", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-009
  await login(page, getCredentialsOrSkip());
  await page.setViewportSize({width:320,height:640});
  const launch = page.locator("[data-bottom-quick]");
  expect((await visibleBounds(launch)).width).toBeGreaterThanOrEqual(44);
  await launch.click();
  const sheet = page.locator("#lifeQuick");
  await sheet.locator("[data-kind=shopping]").click();
  const title = "find-row-" + Date.now();
  await sheet.locator('[name="life-title"]').fill(title);
  await Promise.all([page.waitForEvent("load"), sheet.locator("[data-save]").click()]);
  await page.setViewportSize({width:1280,height:850});
  await page.keyboard.press("Control+k");
  const box = sheet.getByRole("searchbox");
  await box.fill(title);
  await box.press("Enter");
  const result = sheet.locator("[data-find-results] a").first();
  await expect(result).toBeVisible();
  await box.press("ArrowDown");
  await expect(result).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator(".life-hit")).toContainText(title);
  await expect(page.locator(".life-hit")).toBeInViewport();
});

test("E2E-LIFE-010 週間献立の同一材料をまとめて買い物に追加できる", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-010
  await login(page, getCredentialsOrSkip());
  const dish = "炊き込みご飯" + Date.now();
  await page.goto("/carbohydratepro/cooking/new/");
  await page.getByLabel("料理名").fill(dish);
  await page.getByLabel("材料リスト").fill("しめじ 1袋\nにんじん 0.5本\n塩 少々");
  await page.locator("#id_recipe_text").fill("炊飯器で炊く");
  await page.getByRole("button", {name:"登録する"}).click();
  await expect(page.getByRole("heading", { name: dish })).toBeVisible();
  await page.goto("/carbohydratepro/life/meals/?day=2032-03-08");
  for (const slot of ["morning","noon"]) {
    await page.locator("#id_slot").selectOption(slot);
    await page.locator("#id_dish").selectOption({label:dish});
    await page.getByRole("button",{name:"献立を保存"}).click();
    await expect(page.locator('[data-meal-id]').filter({hasText:dish})).toHaveCount(slot === "morning" ? 1 : 2);
  }
  await page.getByRole("link",{name:"この週の材料をまとめる"}).click();
  await expect(page.getByText("しめじ 2袋")).toBeVisible();
  await expect(page.getByText("にんじん 1本")).toBeVisible();
  await page.setViewportSize({width:320,height:660});
  await expectNoHorizontalOverflow(page);
  await expect(page.locator(".life-basket-submit button")).toBeInViewport({ratio:0.99});
  await page.locator("[data-all]").uncheck();
  const submit = page.getByRole("button", {name:"選んだ材料を追加"});
  await expect(submit).toBeDisabled();
  await page.getByText("しめじ 2袋").click();
  await submit.click();
  await expect(page.locator(".shopping-one-time-row").filter({hasText:"しめじ 2袋"})).toHaveCount(1);
});

test("E2E-LIFE-011 年間から月間・日記に移動し、縦画面で再確認する", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-life-011
  await login(page, getCredentialsOrSkip());
  await page.getByLabel("暮らしの記録").getByRole("link", { name: "生活レポート", exact:true }).click();
  await page.getByRole("link", { name: "年間", exact:true }).click();
  await expect(page.locator("a.report-line")).toHaveCount(12);
  await page.locator("a.report-line").nth(1).click();
  await expect(page.locator("a.report-line").first()).toBeVisible();
  await page.locator("a.report-line").first().click();
  await expect(page.getByRole("heading",{name:"ライフログ",exact:true})).toBeVisible();
  await page.getByLabel("ひとこと日記").fill("振り返り");
  await page.getByRole("button",{name:"日記を保存"}).click();
  await page.getByRole("link",{name:/この月の生活レポート/}).click();
  await expect(page.locator(".report-metrics")).toContainText("日記");
  await expect(page.locator("a.report-line").first()).not.toHaveClass(/report-empty/);
  for (const width of [320,390,768,840,1024,1440]) {
    await page.setViewportSize({width,height:740});
    await expectNoHorizontalOverflow(page);
  }
});
