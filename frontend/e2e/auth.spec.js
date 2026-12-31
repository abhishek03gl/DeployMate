import { randomBytes } from "node:crypto";
import { expect, test } from "@playwright/test";

test("invitation, protected dashboard, proxy cookies and cross-tab logout", async ({ page, browser, context }) => {
  const password = randomBytes(32).toString("base64url");
  const signIn = page.getByRole("heading", { name: "Sign in to DeployMate" });
  await page.goto("/");
  await expect(signIn).toBeVisible();
  await page.getByRole("button", { name: "I have an invitation" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Dashboard Owner");
  await page.getByLabel("Email address").fill("owner@example.org");
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Show password" }).click();
  await expect(page.getByLabel("Password", { exact: true })).toHaveAttribute("type", "text");
  await page.getByRole("button", { name: "Hide password" }).click();
  await page.getByLabel("Invitation code").fill(process.env.DEPLOYMATE_E2E_INVITE);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("status")).toContainText("Your account is ready");
  await page.getByRole("button", { name: "Back to sign in" }).click();
  await page.getByLabel("Email address").fill("owner@example.org");
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByText("Dashboard Owner", { exact: true })).toBeVisible();
  await expect(page.getByText("FastAPI is responding successfully.")).toBeVisible();
  const cookie = (await context.cookies()).find((item) => item.name === "__Host-deploymate_session");
  expect(Boolean(cookie?.httpOnly && cookie.secure && cookie.path === "/" && cookie.sameSite === "Lax")).toBe(true);

  await page.route("**/api/dashboard", (route) => route.fulfill({ status: 503, json: {} }), { times: 1 });
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await expect(page.getByText("Reconnecting automatically.")).toBeVisible();
  await expect(page.getByText("FastAPI is responding successfully.")).toBeVisible();

  const restored = page.waitForResponse((response) => response.url().endsWith("/api/auth/me"));
  await page.reload();
  expect((await restored).headers()["cache-control"]).toBe("no-store");
  await expect(page.getByText("Dashboard Owner", { exact: true })).toBeVisible();

  const guest = await browser.newContext({ baseURL: "http://localhost:4177" });
  try {
    const anonymous = await guest.request.get("/api/dashboard");
    expect(anonymous.status()).toBe(401);
    expect(anonymous.headers()["cache-control"]).toBe("no-store");
    const directBackend = await guest.request.get("http://127.0.0.1:8177/api/dashboard");
    expect(directBackend.status()).toBe(401);
  } finally {
    await guest.close();
  }

  const tab = await context.newPage();
  await tab.goto("/");
  await expect(tab.getByText("Dashboard Owner", { exact: true })).toBeVisible();

  await page.route("**/api/auth/logout", (route) => route.abort(), { times: 1 });
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("status")).toContainText("Server sign-out could not be confirmed");
  await expect(tab.getByRole("button", { name: "Finish Sign-out" })).toBeVisible();
  await expect(tab.getByText("Dashboard Owner", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Finish Sign-out" }).click();
  await expect(signIn).toBeVisible();
  await expect(tab.getByRole("heading", { name: "Sign in to DeployMate" })).toBeVisible();
  expect((await context.request.get("http://localhost:4177/api/dashboard")).status()).toBe(401);

  await page.getByLabel("Email address").fill("owner@example.org");
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.route("**/api/dashboard", (route) => route.fulfill({ status: 401, json: {} }), { times: 1 });
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(signIn).toBeVisible();
  await expect(page.getByRole("status")).toContainText("Your session has ended");
  await expect(page.getByText("Dashboard Owner", { exact: true })).toHaveCount(0);
});
