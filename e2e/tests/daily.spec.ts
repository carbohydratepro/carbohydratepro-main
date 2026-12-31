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
