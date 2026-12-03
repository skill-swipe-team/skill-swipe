import { expect, test, type Page } from "@playwright/test";

const prod = "http://127.0.0.1:4183";
const dev = "http://127.0.0.1:5183";
const user = {
  id: 7,
  telegram_id: 88,
  username: "tester",
  active_mode: "expert",
};

async function telegram(page: Page, initData = "test-fixture") {
  await page.route("https://telegram.org/js/telegram-web-app.js", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: `window.Telegram={WebApp:{initData:${JSON.stringify(initData)},colorScheme:"dark",ready(){},expand(){},onEvent(){},offEvent(){}}}`,
    }),
  );
}

test("development preview stays offline", async ({ page }) => {
  const calls: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/v1/")) calls.push(request.url());
  });
  await page.goto(dev);
  await expect(page.getByText("Режим разработки")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: /Привет, @developer/ }),
  ).toBeVisible();
  expect(calls).toEqual([]);
});

test("loading, signed login and protected profile", async ({ page }) => {
  await telegram(page);
  let release!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/v1/auth/telegram", async (route) => {
    expect(route.request().postDataJSON()).toEqual({
      init_data: "test-fixture",
    });
    await pending;
    await route.fulfill({ json: { access_token: "test-response" } });
  });
  await page.route("**/api/v1/users/me", (route) => {
    expect(route.request().headers().authorization).toBe(
      "Bearer test-response",
    );
    return route.fulfill({ json: user });
  });
  await page.goto(prod);
  await expect(page.getByText("Подключаемся к Telegram…")).toBeVisible();
  release();
  await expect(page.getByRole("heading", { name: /@tester/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Ищу проект" })).toBeVisible();
  await expect(page.getByText("Режим разработки")).toHaveCount(0);
  expect(await page.locator("html").getAttribute("data-theme")).toBe("dark");
});

for (const detail of ["REGISTRATION_REQUIRED", "CONSENT_REQUIRED"]) {
  test(detail, async ({ page }) => {
    await telegram(page);
    await page.route("**/api/v1/auth/telegram", (route) =>
      route.fulfill({ status: 403, json: { detail } }),
    );
    await page.goto(prod);
    await expect(
      page.getByRole("heading", { name: "Заверши регистрацию" }),
    ).toBeVisible();
    await expect(
      page.getByRole("link", { name: "Открыть Telegram-бота" }),
    ).toHaveAttribute("href", "https://t.me/testbot");
    await expect(
      page.getByRole("button", { name: "Повторить вход" }),
    ).toBeVisible();
  });
}

test("production browser without Telegram cannot preview", async ({ page }) => {
  await telegram(page, "");
  await page.goto(prod);
  await expect(
    page.getByRole("heading", { name: "Не удалось войти" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Открыть через Telegram" }),
  ).toBeVisible();
  await expect(page.getByText("Режим разработки")).toHaveCount(0);
});

test("retry recovers after service failure", async ({ page }) => {
  await telegram(page);
  let requests = 0;
  await page.route("**/api/v1/auth/telegram", (route) => {
    requests++;
    return requests === 1
      ? route.fulfill({ status: 503, body: "Unavailable" })
      : route.fulfill({ json: { access_token: "test-response" } });
  });
  await page.route("**/api/v1/users/me", (route) =>
    route.fulfill({ json: { ...user, username: null, active_mode: null } }),
  );
  await page.goto(prod);
  await expect(
    page.getByRole("heading", { name: "Не удалось войти" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Повторить попытку" }).click();
  await expect(
    page.getByRole("heading", { name: "Режим не выбран" }),
  ).toBeVisible();
  expect(requests).toBe(2);
});
