import { expect, test } from "../fixtures/base";

test("E2E-UI-010 静的ファイルは圧縮しハッシュ付きURLだけ長期キャッシュする", async ({ page, request }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-ui-010
  await page.goto("/demo/expenses/");
  const path = await page.locator('script[src*="/app/vendor/chart."]').getAttribute("src");
  expect(path).toMatch(/\.[0-9a-f]{12}\.js$/);
  if (!path) throw new Error("グラフの読み込み先がありません");
  const hashed = await request.get(path, { headers: { "Accept-Encoding": "gzip" } });
  expect(hashed.ok()).toBeTruthy();
  expect(hashed.headers()["cache-control"]).toBe("public, max-age=31536000, immutable");
  expect(hashed.headers()["content-encoding"]).toBe("gzip");
  expect(hashed.headers()["vary"]).toContain("Accept-Encoding");
  const plain = await request.get("/static/app/vendor/chart.umd.js");
  expect(plain.headers()["cache-control"]).toBe("no-cache");
  const missing = await request.get("/static/app/not-found.123456789abc.js");
  expect(missing.status()).toBe(404);
  expect(missing.headers()["cache-control"] ?? "").not.toContain("immutable");
});

test("E2E-UI-011 公開の入力画面と専用スクリプトだけを保持し古いアプリキャッシュを片付ける", async ({ page, context }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-ui-011
  // 登録前に旧キャッシュを準備するためPWA登録スクリプトだけ無効にする。
  await page.route("**/app/pwa*.js", route => route.fulfill({ contentType: "application/javascript", body: "" }));
  await page.goto("/demo/home/");
  await page.evaluate(async () => {
    await caches.open("lm-cache-v1");
    await caches.open("unrelated-test-cache");
    await navigator.serviceWorker.register("/sw.js");
    await navigator.serviceWorker.ready;
  });
  await expect.poll(() => page.evaluate(() => !!navigator.serviceWorker.controller)).toBeTruthy();
  const cached = await page.evaluate(async () => {
    const keys = (await caches.keys()).sort();
    const name = keys.find(k => k.startsWith("lm-offline-v3-"));
    if (!name) throw new Error("オフライン用のキャッシュがありません");
    const requests = await (await caches.open(name)).keys();
    return { keys, urls: requests.map(request => new URL(request.url).pathname).sort() };
  });
  expect(cached.keys).toEqual([expect.stringMatching(/^lm-offline-v3-/), "unrelated-test-cache"]);
  expect(cached.urls).toEqual(["/offline/", expect.stringMatching(/^\/static\/app\/offline\.[a-f0-9]{12}\.js$/)]);
  await context.setOffline(true);
  try {
    await page.goto("/demo/expenses/");
    await expect(page.getByRole("heading", { name: /オフライン/ })).toBeVisible();
  } finally {
    await context.setOffline(false);
  }
});

test("E2E-PERF-001 スマホの初回ホームは外部ライブラリ不要で200KB以内", async ({ page }) => {
  // Spec: docs/e2e/release-test-spec.md#e2e-perf-001
  await page.setViewportSize({ width: 390, height: 844 });
  const failures: string[] = [];
  page.on("response", response => {
    if (response.status() >= 400) failures.push(new URL(response.url()).pathname);
  });
  await page.goto("/demo/home/");
  const result = await page.evaluate(async () => {
    await document.fonts.ready;
    const resources = performance.getEntriesByType("resource") as PerformanceResourceTiming[];
    const nav = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming;
    return {
      bytes: resources.reduce((n, r) => n + r.transferSize, nav.transferSize),
      thirdParty: resources.filter(r => new URL(r.name).origin !== location.origin).map(r => r.name),
      logo: document.querySelector<HTMLImageElement>(".topbar-brand img")?.naturalWidth,
      font: document.fonts.check("900 16px AppIcons"),
    };
  });
  expect(failures).toEqual([]);
  expect(result.thirdParty).toEqual([]);
  expect(result.logo).toBe(80);
  expect(result.font).toBeTruthy();
  expect(result.bytes).toBeGreaterThan(0);
  expect(result.bytes).toBeLessThan(200000);
  await expect(page.locator('script[src*="bulk_delete"]')).toHaveCount(0);
});
