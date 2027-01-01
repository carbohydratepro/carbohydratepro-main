import {expect, test} from "../fixtures/base";
import {getCredentialsOrSkip, login} from "../fixtures/auth";

test("E2E-DEVICE-001 パスキーを登録して再ログインできる", async ({page, browserName})=>{
  test.skip(browserName !== "chromium" || !["127.0.0.1","localhost"].includes(new URL(process.env.E2E_BASE_URL || "http://localhost").hostname));
  const user = getCredentialsOrSkip();
  test.skip(!user.email.endsWith("@example.invalid"), "専用のテストユーザーで確認");
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("WebAuthn.enable");
  await cdp.send("WebAuthn.addVirtualAuthenticator",{options:{
    protocol:"ctap2",ctap2Version:"ctap2_1",transport:"internal",
    hasResidentKey:true,hasUserVerification:true,isUserVerified:true,automaticPresenceSimulation:true
  }});
  await login(page,user);
  await page.goto("/accounts/security/");
  await page.locator("[name=key-password]").fill(user.password);
  await page.locator("[data-passkey-op=register]").click();
  await expect(page.getByText("登録したパスキー")).toBeVisible();
  await page.getByRole("button",{name:"このブラウザーからログアウト"}).click();
  await page.locator("[data-passkey-op=signin]").click();
  await expect(page).toHaveURL(/\/home\//);
});
