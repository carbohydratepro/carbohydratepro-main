import { readFile } from "node:fs/promises";
import type { Page } from "@playwright/test";
import { expect, test, visibleBounds } from "../fixtures/base";
import { getCredentialsOrSkip, login, logout } from "../fixtures/auth";
import { uniqueName } from "../fixtures/http";

function isObject(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function readExport(file: Buffer) {
  const doc: unknown = JSON.parse(file.toString());
  if (!isObject(doc) || !Array.isArray(doc.items) || !doc.items.every(isObject)) {
    throw new Error("書き出した図の形式が不正です。");
  }
  return { ...doc, items: doc.items };
}

const base = "/carbohydratepro/workspace/";
const button = (p: Page, name: string) => p.getByRole("button", { name, exact: true });
const canvas = (p: Page) => p.getByLabel("作図キャンバス");
async function start(p: Page, name: string) {
  await login(p, getCredentialsOrSkip());
  await p.goto(base + "new/");
  await p.getByLabel("図の名前").fill(name);
  await p.getByLabel("図の名前").press("Enter");
}
async function saved(p: Page) {
  await expect(p.getByText("保存済み", { exact: true })).toBeVisible();
}
async function remove(p: Page, name: string) {
  await p.goto(base);
  const cards = p.getByRole("article").filter({ hasText: name });
  while (await cards.count()) {
    const count = await cards.count();
    await cards.first().getByRole("button", { name: "削除" }).click();
    await p.getByRole("dialog").getByRole("button", { name: "削除" }).click();
    await expect(cards).toHaveCount(count - 1);
  }
}
async function download(p: Page, format: string, selection = false) {
  await button(p, "書き出し").click();
  await p.getByLabel("形式").selectOption(format);
  if (selection) await p.getByLabel("選択範囲と内部接続のみ").check();
  const event = p.waitForEvent("download");
  await button(p, "ダウンロード").click();
  const file = await event;
  return readFile(await file.path());
}
async function drag(p: Page, x: number, y: number, dx: number, dy: number) {
  const b = (await visibleBounds(canvas(p)));
  await p.mouse.move(b.x + x, b.y + y);
  await p.mouse.down();
  await p.mouse.move(b.x + x + dx, b.y + y + dy, { steps: 8 });
  await p.mouse.up();
}

test("E2E-WS-001 図形・AWS記号・接続線をまとめて編集し共有ファイルを往復できる", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#workspace
  const name = uniqueName("e2e-ws");
  await start(page, name);
  await button(page, "追加").click();
  await button(page, "四角").click();
  await canvas(page).click({ position: { x: 200, y: 220 } });
  await button(page, "文字を編集").click();
  const text = page.getByRole("textbox", { name: "文字", exact: true });
  await text.fill("顧客\nデータ");
  await text.press("Control+Enter");
  await button(page, "AWS").click();
  await button(page, "EC2").click();
  await canvas(page).click({ position: { x: 520, y: 220 } });
  await button(page, "接続線").click();
  for (const x of [200, 520]) await canvas(page).click({ position: { x, y: 220 } });
  await drag(page, 80, 110, 550, 230);
  await expect(page.getByRole("heading", { name: "3件を選択" })).toBeVisible();
  await button(page, "上揃え").click();
  await button(page, "グループ化").click();
  await button(page, "複製").click();
  await button(page, "削除").click();
  await button(page, "元に戻す").click();
  await button(page, "方眼").click();
  await saved(page);
  const original = page.url();
  await page.reload();
  await expect(button(page, "方眼")).toHaveAttribute("aria-pressed", "false");
  await expect(button(page, "吸着")).toHaveAttribute("aria-pressed", "true");
  await button(page, "全選択").click();
  const png = await download(page, "png", true);
  expect(png.toString("ascii", 1, 4)).toBe("PNG");
  const pdf = await download(page, "pdf");
  expect(pdf.toString("ascii", 0, 5)).toBe("%PDF-");
  const file = await download(page, "json");
  const doc = readExport(file);
  expect(Object.keys(doc).sort()).toEqual(["format", "grid", "items", "snap", "title", "version"]);
  expect(doc.items).toHaveLength(6);
  expect(doc.items[0].text).toBe("顧客\nデータ");
  expect(doc.items[1].icon).toBe("ec2");
  expect(doc.items[5].start).toBe(doc.items[3].id);
  expect(doc.items[5].end).toBe(doc.items[4].id);
  await page.goto(base);
  if (await button(page, "読み込み").isVisible()) {
    const chooser = page.waitForEvent("filechooser");
    await button(page, "読み込み").click();
    await (await chooser).setFiles({ name: "example.workspace.json", mimeType: "application/json", buffer: file });
    await button(page, "新しい図として読み込む").click();
    await saved(page);
    expect(page.url()).not.toBe(original);
    expect(readExport(await download(page, "json"))).toEqual(doc);
  }
  await remove(page, name);
});

test("E2E-WS-002 ペンを取り消してやり直し、競合を別の図に保存する", async ({ page, context }) => {
  // Spec: docs/e2e/release-test-spec.md#workspace
  const name = uniqueName("e2e-ws");
  await start(page, name);
  await saved(page);
  const second = await context.newPage();
  await second.goto(page.url());
  await button(page, "ペン").click();
  await drag(page, 150, 200, 120, 50);
  await button(page, "元に戻す").click();
  await expect(button(page, "やり直す")).toBeEnabled();
  await button(page, "やり直す").click();
  await saved(page);
  await button(second, "方眼").click();
  await expect(second.getByText("競合", { exact: true })).toBeVisible();
  await button(second, "別の図として保存").click();
  await saved(second);
  expect(second.url()).not.toBe(page.url());
  await second.close();
  const doc = readExport(await download(page, "json"));
  expect(doc.items[0].kind).toBe("ink");
  await remove(page, name);
});

test.describe("タッチ", () => {
  test.use({ hasTouch: true, viewport: { width: 320, height: 660 } });
  test("E2E-WS-003 狭い画面で図形を置き一括操作・保存・書き出しができる", async ({ page }) => {
    // Spec: docs/e2e/release-test-spec.md#workspace
    const name = uniqueName("e2e-ws");
    await start(page, name);
    for (const width of [320, 390, 768, 1280, 320]) {
      await page.setViewportSize({ width, height: 720 });
      await expect(canvas(page)).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    }
    await button(page, "追加").tap();
    await button(page, "楕円").tap();
    await canvas(page).tap({ position: { x: 150, y: 200 } });
    await button(page, "1件").tap();
    await button(page, "複製").tap();
    await button(page, "全選択").tap();
    await expect(page.getByRole("heading", { name: "2件を選択" })).toBeVisible();
    await button(page, "閉じる").tap();
    await saved(page);
    await button(page, "その他").tap();
    expect(readExport(await download(page, "json")).items).toHaveLength(2);
    await remove(page, name);
  });
});

test("E2E-WS-004 デモの閲覧と編集案内では個人用APIに通信しない", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#workspace
  const protectedRequests: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes(base)) protectedRequests.push(r.url());
  });
  await page.goto("/demo/workspace/");
  await button(page, "拡大").click();
  await button(page, "方眼").click();
  await button(page, "追加").click();
  await expect(page.getByRole("heading", { name: /この操作にはログイン/ })).toBeVisible();
  expect(protectedRequests).toEqual([]);
});

test("E2E-WS-005 送信中の変更を順次保存し、通信失敗時に退避・再試行できる", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#workspace
  const name = uniqueName("e2e-ws");
  await start(page, name);
  await saved(page);
  const state: boolean[][] = [];
  let resume!: () => void;
  const pause = new Promise<void>((resolve) => {
    resume = resolve;
  });
  await page.route("**/workspace/*/save/", async (route) => {
    const doc: unknown = route.request().postDataJSON();
    if (!isObject(doc) || typeof doc.grid !== "boolean" || typeof doc.snap !== "boolean") {
      throw new Error("図の表示設定が不正です。");
    }
    state.push([doc.grid, doc.snap]);
    if (state.length === 1) await pause;
    if (state.length === 3) await route.fulfill({ status: 200, contentType: "text/html", body: "offline" });
    else await route.continue();
  });
  await button(page, "方眼").click();
  await button(page, "保存").click();
  await expect.poll(() => state.length).toBe(1);
  await button(page, "吸着").click();
  await expect(page.getByText("保存中…", { exact: true })).toBeVisible();
  resume();
  await saved(page);
  expect(state).toEqual([
    [false, true],
    [false, false],
  ]);
  await button(page, "方眼").click();
  await button(page, "保存").click();
  await expect(page.getByText("保存失敗", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "一覧へ戻る" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "編集を続ける" }).click();
  const event = page.waitForEvent("download");
  await button(page, "ファイルに退避").click();
  expect((await event).suggestedFilename()).toContain(".workspace.json");
  await button(page, "再試行").click();
  await saved(page);
  await page.reload();
  await expect(button(page, "方眼")).toHaveAttribute("aria-pressed", "true");
  await expect(button(page, "吸着")).toHaveAttribute("aria-pressed", "false");
  await remove(page, name);
});

test("E2E-WS-006 一覧で複製と名前変更、再ログイン、複数タブでのログアウト", async ({ page, context }) => {
  // Spec: docs/e2e/release-test-spec.md#workspace
  const name = uniqueName("e2e-ws");
  await start(page, name);
  await saved(page);
  const old = page.url();
  await page.goto(base);
  const card = page.getByRole("article").filter({ hasText: name });
  await card.getByRole("button", { name: "名前変更" }).click();
  await page.getByLabel("図の名前", { exact: true }).fill(name + "-改");
  await button(page, "変更").click();
  await expect(card.getByRole("link",{name:name+"-改",exact:true})).toHaveText(name + "-改");
  await card.getByRole("button", { name: "複製" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "複製" }).click();
  await saved(page);
  expect(page.url()).not.toBe(old);
  const editor = await context.newPage();
  await editor.goto(old);
  await logout(page);
  await expect(editor).toHaveURL(/\/login\//);
  await editor.close();
  await login(page, getCredentialsOrSkip());
  await page.goto(base);
  await page.getByLabel("図を検索").fill(name);
  await expect(card).toHaveCount(2);
  await remove(page, name);
});

test("E2E-WS-007 圏外での編集を接続回復後に差分保存する", async ({ page, context }) => {
  // Spec: docs/e2e/release-test-spec.md#workspace
  const name = uniqueName("e2e-offline");
  await start(page, name);
  await button(page, "追加").click();
  await button(page, "四角").click();
  await canvas(page).click({ position: { x: 240, y: 160 } });
  for (let i = 0; i < 5; i++) await button(page, "複製").click();
  await button(page, "保存").click();
  await saved(page);
  const initial = await download(page, "json");
  const patches: string[] = [];
  page.on("request", req => {
    if (req.url().endsWith("/patch/")) patches.push(req.postData() ?? "");
  });
  await context.setOffline(true);
  try {
    await button(page, "方眼").click();
    await button(page, "保存").click();
    await expect(page.getByText("オフライン・未保存", { exact: true })).toBeVisible();
    await expect(page.getByText(/再接続後に保存します/)).toBeVisible();
    expect(patches).toHaveLength(0);
  } finally {
    await context.setOffline(false);
  }
  await saved(page);
  expect(patches).toHaveLength(1);
  expect(Buffer.byteLength(patches[0])).toBeLessThan(initial.length / 4);
  const patch: unknown = JSON.parse(patches[0]);
  if (!isObject(patch)) throw new Error("差分形式が不正です。");
  expect(patch.items).toEqual([0, 1, 2, 3, 4, 5]);
  await page.reload();
  const result = readExport(await download(page, "json"));
  expect(result).toEqual({ ...readExport(initial), grid: false });
  await remove(page, name);
});

test("E2E-WS-008 新規図の応答消失後は復帰しても自動で重複作成しない", async ({ page, context }) => {
  // Spec: docs/e2e/release-test-spec.md#workspace
  const name = uniqueName("e2e-uncertain");
  let attempts = 0;
  await page.route("**/workspace/create/", async route => {
    attempts++;
    await route.fetch();
    await route.fulfill({ status: 200, contentType: "text/html", body: "" });
  });
  await start(page, name);
  await button(page, "保存").click();
  await expect(page.getByText(/再送前に別タブで一覧/)).toBeVisible();
  await context.setOffline(true);
  const verified = page.waitForResponse(r => r.url().endsWith("/workspace/session/") && r.ok());
  await context.setOffline(false);
  await verified;
  await expect(page.getByText("保存失敗", { exact: true })).toBeVisible();
  expect(attempts).toBe(1);
  await page.getByRole("link", { name: "一覧へ戻る" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /破棄/ }).click();
  await expect(page.getByRole("article").filter({ hasText: name })).toHaveCount(1);
  await remove(page, name);
});

test("E2E-WS-009 更新前の図を比較して新しい図に復元する",async({page})=>{
  const name = uniqueName("history");
  await start(page,name);
  await button(page,"追加").click();
  await button(page,"四角").click();
  await canvas(page).click({position:{x:220,y:190}});
  await saved(page);
  await page.getByLabel("図の名前").fill(name+"-v2");
  await page.getByLabel("図の名前").press("Enter");
  await saved(page);
  await page.goto(base);
  await page.getByRole("article").filter({hasText:name+"-v2"}).getByRole("link",{name:"履歴"}).click();
  const earlier = page.locator("[data-source=old-drawing]");
  await expect(earlier).toBeVisible();
  await expect.poll(()=>earlier.evaluate((c:HTMLCanvasElement)=>c.getContext("2d")?.getImageData(0,0,c.width,c.height).data.some(n=>n>0))).toBeTruthy();
  await page.setViewportSize({width:320,height:650});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await button(page,"別の図として復元").click();
  await expect(page.getByLabel("図の名前")).toHaveValue(name+"（復元）");
  await remove(page,name);
});
