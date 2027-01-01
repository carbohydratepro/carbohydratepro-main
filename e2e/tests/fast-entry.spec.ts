import {expect, test} from "../fixtures/base";
import {getCredentialsOrSkip,login} from "../fixtures/auth";

test("E2E-FAST-001 スマホの一括追加と横断検索の続き", async ({page})=>{
  await login(page,getCredentialsOrSkip());
  await page.setViewportSize({width:320,height:670});
  await page.goto("/carbohydratepro/shopping/");
  const key = "まとめ"+Date.now();
  await page.locator("[data-batch=shopping]").click();
  await page.locator("#lifeBatch textarea").fill(Array.from({length:7},(_,i)=>key+i).join("\n")+"\n"+key+"1");
  await page.locator("#lifeBatch [type=submit]").click();
  await expect(page.locator(".shopping-one-time-row").filter({hasText:key})).toHaveCount(7);
  await page.locator("[data-bottom-quick]").click();
  await page.locator("[name=life-q]").fill(key);
  await page.locator("[data-find] button").click();
  await page.locator("[data-more]").click();
  await expect(page.locator("[data-find-results] a")).toHaveCount(7);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
});

test("E2E-FAST-002 ホームに定型を固定して確認してから登録",async({page})=>{
  await login(page,getCredentialsOrSkip());
  await page.goto("/carbohydratepro/home/");
  const name = "固定"+Date.now();
  await page.keyboard.press("Control+k");
  await page.locator("[name=life-title]").fill(name);
  await page.locator("[data-preset-save]").click();
  await page.locator("[data-preset-manage]").click();
  await page.locator(".manage-pin").filter({hasText:name}).getByRole("button",{name:"固定",exact:true}).click();
  await expect(page.locator("[data-pin]").filter({hasText:name})).toBeAttached();
  await page.reload();
  await page.locator("[data-pin]").filter({hasText:name}).click();
  await expect(page.locator("[name=life-title]")).toHaveValue(name);
  await page.locator("#lifeQuick [data-save]").click();
  await expect(page.locator("#lifeQuick")).toBeHidden();
});
