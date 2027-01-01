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

test("E2E-DAILY-005 下部の3枠を入れ替え、外した機能もその他から開ける", async ({page}) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-daily-005
  await login(page, getCredentialsOrSkip());
  await page.setViewportSize({width:320,height:620});
  await page.goto('/carbohydratepro/life/appearance/');
  await page.locator('[name=navigation]').first().selectOption('task_list');
  await expect(page.locator('[name=navigation]').nth(1)).toHaveValue('expense_list');
  for (const [i, key] of ['memo_list','life_meals','shopping_list'].entries()) {
    await page.locator('[name=navigation]').nth(i).selectOption(key);
  }
  await expectNoHorizontalOverflow(page);
  await page.getByRole("button",{name:"設定を保存"}).click();
  const bar = page.locator('.app-bottomnav');
  await expect(bar.locator(':scope > a')).toHaveText(['ホーム','メモ','献立','買い物']);
  await bar.getByRole('link',{name:'メモ',exact:true}).click();
  await expect(bar.locator('a[aria-current=page]')).toHaveText('メモ');
  await bar.getByRole('button',{name:'その他のメニュー'}).click();
  await bar.getByRole('link',{name:'家計簿'}).click();
  await expect(page).toHaveURL(/\/expenses\//);
  await expectNoHorizontalOverflow(page);
  await page.goto('/carbohydratepro/life/appearance/');
  await page.getByRole("button",{name:"初期設定に戻す"}).click();
  await expect(bar.locator(':scope > a')).toHaveText(['ホーム','家計簿','予定','習慣']);
});

test("E2E-DAILY-006 定型はPCのキーとスマホのタップから使え、確定前に編集できる", async ({page}) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-daily-006
  await login(page, getCredentialsOrSkip());
  const title = "記録<em>朝</em>" + Date.now();
  await page.goto('/carbohydratepro/home/');
  await page.keyboard.press('Control+k');
  const sheet = page.locator('#lifeQuick');
  const preset = sheet.locator('[data-preset-list] button').filter({hasText:title});
  const name = sheet.locator('[name=life-title]');
  await sheet.locator('[data-kind=memo]').click();
  await name.fill(title);
  await sheet.locator('[name=life-content]').fill("記入欄");
  await sheet.locator('[data-preset-save]').click();
  await expect(preset).toBeVisible();
  await expect(preset.locator('em')).toHaveCount(0);
  await page.reload();
  await page.keyboard.press('Control+k');
  await expect(preset).toBeVisible();
  await page.keyboard.press('Alt+1');
  await expect(name).toHaveValue(title);
  await expect(sheet.locator('[name=life-content]')).toHaveValue('記入欄');
  await expect(sheet.locator('[data-save]')).toBeFocused();
  await page.setViewportSize({width:320,height:650});
  await page.reload();
  await page.locator('[data-bottom-quick]').click();
  await preset.click();
  await expectNoHorizontalOverflow(page);
  await expect(name).toHaveValue(title);
  await name.fill("作業中");
  page.once('dialog', d => d.dismiss());
  await preset.click();
  await expect(name).toHaveValue("作業中");
  await sheet.locator('[data-preset-manage]').click();
  page.once('dialog', d => d.accept());
  await sheet.locator('.manage-pin').filter({hasText:title}).getByText('削除',{exact:true}).click();
  await expect(preset).toHaveCount(0);
  await expect(name).toHaveValue("作業中");
  await sheet.locator('[data-save]').click();
  await expect(sheet).not.toBeVisible();
});

test("E2E-DAILY-007 表示日を引き継ぎ、再接続時の入力と保存後の一覧を更新", async ({page,context}) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-daily-007
  await login(page,getCredentialsOrSkip());
  const dlg=page.locator('#lifeQuick');
  await page.goto('/carbohydratepro/tasks/?view_mode=day&target_date=2027-03-15');
  await page.keyboard.press('Control+k');
  await dlg.locator('[data-kind=task]').click();
  await expect(dlg.locator('[name=life-day]')).toHaveValue('2027-03-15');
  await page.goto('/carbohydratepro/expenses/');
  await context.setOffline(true);
  await page.keyboard.press('Control+k');
  await dlg.locator('[data-kind=expense]').click();
  const title='日付の確認'+Date.now();
  await dlg.locator('[name=life-title]').fill(title);
  await dlg.locator('[name=life-amount]').fill('900');
  await expect(dlg.locator('[data-feedback]')).toContainText('接続');
  await context.setOffline(false);
  await expect(dlg.locator('[name=life-category]')).not.toHaveValue('');
  await dlg.locator('[data-save]').click();
  await expect(page.locator('#mainContent')).toContainText(title);
});

test("E2E-DAILY-008 許可した端末で未提出のメモを復旧し自動送信しない", async ({page}) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-daily-008
  await login(page,getCredentialsOrSkip());
  await page.goto('/carbohydratepro/memos/');
  const dlg=page.locator('#lifeQuick');
  await page.keyboard.press('Control+k');
  await dlg.locator('[data-kind=memo]').click();
  await dlg.locator('.life-recovery summary').click();
  await dlg.locator('[data-persist]').check();
  const title='復元テスト'+Date.now();
  await dlg.locator('[name=life-title]').fill(title);
  await page.waitForFunction(()=>Object.keys(localStorage).some(k=>k.startsWith('life.draft.')));
  expect(await page.evaluate(t=>JSON.stringify(localStorage).includes(t),title)).toBe(false);
  page.once('dialog',d=>d.accept());
  await page.reload();
  await page.keyboard.press('Control+k');
  await dlg.locator('[data-resume]').click();
  await expect(dlg.locator('[name=life-title]')).toHaveValue(title);
  await expect(page.locator('#mainContent')).not.toContainText(title);
  await dlg.locator('[data-save]').click();
  await expect(page.locator('#mainContent')).toContainText(title);
});
