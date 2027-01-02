import { expect, test } from "../fixtures/base";
import { getCredentialsOrSkip, login } from "../fixtures/auth";
import { expectNoHorizontalOverflow } from "../fixtures/http";

test("E2E-GOAL-001 年月週の記録をPCから追加してスマホで見直す", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-goal-001
  await login(page, getCredentialsOrSkip());
  await page.setViewportSize({ width: 1280, height: 820 });
  await page.getByRole("navigation", {name: "メイン", exact:true}).getByRole("link", { name: "目標", exact: true }).click();
  await expect(page.getByRole("heading", { name: "目標", exact: true })).toBeVisible();
  await page.getByLabel("目標の基準日").fill("2028-02-29");
  await expect(page).toHaveURL(/day=2028-02-29/);
  const id = Date.now();
  const terms = ["年間", "月間", "週間"];
  for (const term of terms) {
    const title = term + id;
    await page.getByLabel("新しい" + term + "目標").fill(title);
    await page.getByRole("button", { name: term + "目標を追加" }).click();
    await expect(page.getByText(title, { exact: true })).toBeVisible();
  }
  await expectNoHorizontalOverflow(page);
  await page.setViewportSize({ width: 320, height: 720 });
  await page.getByText("週間" + id, { exact: true }).click();
  await page.getByRole("textbox", { name: "メモ", exact: true }).fill("振り返り" + id);
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByText("振り返り" + id, { exact: true }).filter({ visible: true })).toBeVisible();
  await page.getByRole("button", { name: "週間" + id + "の達成" }).click();
  await expect(page.getByRole("button", { name: "週間" + id + "の達成" })).toHaveAttribute("aria-pressed", "true");
  await expectNoHorizontalOverflow(page);
  await page.getByRole("link", { name: "前の月", exact: true }).click();
  await expect(page.getByText("月間" + id, { exact: true })).toHaveCount(0);
  await page.getByRole("link", { name: "次の月", exact: true }).click();
  for (const term of terms) {
    const text = page.getByText(term + id, { exact: true });
    await text.click();
    await page.getByText("目標を削除", { exact: true }).filter({ visible: true }).click();
    await page.getByRole("button", { name: "削除する", exact: true }).click();
    await expect(text).toHaveCount(0);
  }
});

test("E2E-GOAL-002 デモの目標は未ログインのまま変更・送信しない", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-goal-002
  const writes: string[] = [];
  page.on("request", request => {
    if (request.method() === "POST" && request.url().includes("/goals/")) writes.push(request.url());
  });
  await page.goto("/demo/goals/");
  await page.getByRole("button", { name: "年間目標を追加" }).click();
  await expect(page.locator("#demoSignupModal")).toBeVisible();
  expect(writes).toHaveLength(0);
});
