import {expect, test} from "../fixtures/base";
import {getCredentialsOrSkip, login} from "../fixtures/auth";
import {expectNoHorizontalOverflow} from "../fixtures/http";

test("E2E-DAILY-001 圏外起動の下書きを接続後に本人が確定する", async ({page, context}) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-daily-001
  await login(page, getCredentialsOrSkip());
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  const title = '起動-' + Date.now();
  const next = await context.newPage();
  await next.setViewportSize({width:320,height:630});
  await context.setOffline(true);
  try {
    await next.goto("/carbohydratepro/home/");
    await expect(next.locator("h1")).toHaveText("オフライン入力");
    await next.locator("[name=kind]").selectOption("shopping");
    await next.locator("[name=title]").fill(title);
    await next.getByText("下書きに追加").click();
    await expect(next.locator("#rows")).toContainText(title);
    await expectNoHorizontalOverflow(next);
    expect(await next.evaluate(()=>JSON.stringify(localStorage))).not.toContain(title);
  } finally { await context.setOffline(false); }
  await next.getByRole("button",{name:/に1件を登録/}).click();
  await expect(next.getByRole("heading", {name:"ホーム",exact:true})).toBeVisible();
  await next.goto("/carbohydratepro/shopping/");
  await expect(next.getByText(title,{exact:true})).toHaveCount(1);
  await next.close();
});

test("E2E-DAILY-002 送信待ちを編集してから同期する", async ({page,context})=>{
  // Spec: docs/e2e/release-test-spec.md#e2e-daily-002
  await login(page,getCredentialsOrSkip());
  const title='下書き-' + Date.now();
  const sheet = page.locator('#lifeQuick');
  await context.setOffline(true);
  try {
    await page.keyboard.press('Control+k');
    await sheet.locator('[data-kind=memo]').click();
    await sheet.locator('[name=life-title]').fill(title);
    await sheet.locator('[data-save]').click();
    await expect(sheet).toBeHidden();
    await page.keyboard.press('Control+k');
    await sheet.locator('[data-sync-review]').click();
    const list=sheet.locator('[data-sync-list]');
    await list.getByText('編集').click();
    await list.locator('[name=title]').fill(title+'済');
    await list.getByText('変更を保存').click();
    await expect(list).toBeEmpty();
  } finally { await context.setOffline(false); }
  await expect(sheet.locator('.life-sync')).toBeHidden();
  await page.goto('/carbohydratepro/memos/');
  await expect(page.getByText(title+'済',{exact:true})).toHaveCount(1);
  await expect(page.getByText(title,{exact:true})).toHaveCount(0);
});

test("E2E-DAILY-003 日付選択を即時反映し、カレンダーを上下スクロールする", async ({page})=>{
  // Spec: docs/e2e/release-test-spec.md#e2e-daily-003
  await login(page,getCredentialsOrSkip());
  await page.setViewportSize({width:1400,height:1100});
  await page.goto('/carbohydratepro/tasks/?view_mode=month&target_date=2027-12');
  const month=page.locator('.task-calendar');
  await month.hover();
  await page.mouse.wheel(0,128);
  await expect(page.locator('#target_date')).toHaveValue('2028-01');
  await page.waitForTimeout(540);
  await month.hover();
  await page.mouse.wheel(0,-128);
  await expect(page.locator('#target_date')).toHaveValue('2027-12');
  await month.focus();
  await page.keyboard.press('PageDown');
  await expect(page.locator('.calendar-bar strong')).toContainText('2028年01月');
  await page.locator('#target_date').fill('2028-02');
  await expect(page.locator('.calendar-bar strong')).toContainText('2028年02月');
  await page.goto('/carbohydratepro/tasks/?view_mode=day&target_date=2028-02-28');
  await page.locator('#target_date').fill('2028-02-29');
  await expect(page).toHaveURL(/target_date=2028-02-29/);
  await page.goto('/carbohydratepro/life/journal/');
  await page.getByLabel("振り返る日").fill('2028-02-29');
  await expect(page).toHaveURL(/day=2028-02-29/);
  await page.goto('/carbohydratepro/life/meals/');
  await page.getByLabel("表示する週の日付").fill("2028-03-15");
  await expect(page).toHaveURL(/day=2028-03-15/);
  await page.goto('/carbohydratepro/expenses/');
  await page.locator('#target_date').fill("2027-11");
  await expect(page).toHaveURL(/target_date=2027-11/);
});

test("E2E-DAILY-004 人数に合わせた材料で買い物の確認画面に移動する", async ({page}) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-daily-004
  await login(page, getCredentialsOrSkip());
  const title = "牛乳プリン" + Date.now();
  await page.goto("/carbohydratepro/cooking/new/");
  await page.getByLabel("料理名").fill(title);
  await page.locator("#id_servings").fill("2");
  await page.getByLabel("材料リスト").fill("牛乳 0.5L\n砂糖 20g\nバニラ 少々");
  await page.locator("#id_recipe_text").fill("混ぜる");
  await page.getByRole("button", {name:"登録する"}).click();
  await expect(page.getByRole("heading", {name:title})).toBeVisible();
  await page.setViewportSize({width:320,height:680});
  await page.locator("#life-people").selectOption("4");
  await expect(page).toHaveURL(/people=4/);
  await expect(page.locator('.cooking-preline').first()).toContainText("砂糖 40g");
  await expectNoHorizontalOverflow(page);
  await page.getByRole("link",{name:"材料を買い物リストへ"}).click();
  await expect(page.getByText("牛乳 1L",{exact:true})).toBeVisible();
  await expect(page.getByText("バニラ 少々",{exact:true})).toBeVisible();
  await expectNoHorizontalOverflow(page);
});
