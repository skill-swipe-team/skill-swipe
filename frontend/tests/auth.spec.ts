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
    if (/\/api\/v1\/|telegram\.org|\/__miniapp\//.test(request.url()))
      calls.push(request.url());
  });
  await page.goto(dev);
  await expect(page.getByText("Режим разработки")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: /Привет, @developer/ }),
  ).toBeVisible();
  expect(calls).toEqual([]);
});

test("only existing versioned JS and CSS get long-lived caching", async ({
  request,
}) => {
  const html = await request.get(prod);
  expect(html.headers()["cache-control"]).not.toContain("immutable");
  const assets =
    (await html.text()).match(/\/assets\/[\w.-]+\.(?:js|css)/g) ?? [];
  expect(assets.length).toBeGreaterThanOrEqual(2);
  for (const asset of assets) {
    const response = await request.get(prod + asset);
    expect(response.status()).toBe(200);
    expect(response.headers()["cache-control"]).toBe(
      "public, max-age=31536000, immutable",
    );
  }
  const missing = await request.get(prod + "/assets/index-aaaaaaaa.js");
  expect(missing.headers()["cache-control"] ?? "").not.toContain("immutable");
});

test("SDK downloads alongside the bundle and the login summary opens home", async ({
  page,
}) => {
  let sdkCalls = 0;
  let profileCalls = 0;
  await telegram(page);
  page.on("request", (request) => {
    if (request.url().includes("/js/telegram-web-app.js")) sdkCalls++;
    if (request.url().endsWith("/api/v1/users/me")) profileCalls++;
  });
  let release!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/assets/*.js", async (route) => {
    await pending;
    await route.continue();
  });
  await page.route("**/api/v1/auth/telegram", (route) =>
    route.fulfill({
      json: {
        access_token: "fixture-token",
        user: { id: 7, username: "tester", active_mode: "expert" },
      },
    }),
  );
  const sdk = page.waitForRequest(
    "https://telegram.org/js/telegram-web-app.js",
  );
  const report = page.waitForResponse("**/__miniapp/startup?*");
  const navigation = await page.goto(prod, { waitUntil: "commit" });
  await sdk;
  release();
  await expect(page.getByRole("heading", { name: /@tester/ })).toBeVisible();
  const response = await report;
  expect(response.status()).toBe(204);
  const fields = new URL(response.url()).searchParams;
  expect(navigation?.headers()["server-timing"]).toContain(fields.get("id"));
  expect(fields.get("outcome")).toBe("home");
  expect(Number(fields.get("total_ms"))).toBeGreaterThan(0);
  expect(fields.has("auth_ms")).toBe(true);
  for (const key of ["js_ms", "css_ms", "js_bytes", "css_bytes"])
    expect(fields.get(key)).toMatch(/^\d+$/);
  expect(fields.has("sdk_wait_ms")).toBe(true);
  expect(response.request().headers().authorization).toBeUndefined();
  expect(response.url()).not.toMatch(/fixture|tester/);
  expect(sdkCalls).toBe(1);
  expect(profileCalls).toBe(0);
});

test("the built Mini App opens inside a browser iframe", async ({
  page,
  request,
}) => {
  await telegram(page);
  // Model two HTTPS origins. The fixture only serves the local preview build.
  await page.route("https://miniapp.example.test/**", async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname !== "/" && !pathname.startsWith("/assets/"))
      return route.fulfill({ status: 204 });
    return route.fulfill({ response: await request.get(prod + pathname) });
  });
  await page.route("**/api/v1/auth/telegram", (route) =>
    route.fulfill({ json: { access_token: "fixture-token", user } }),
  );
  await page.route("https://web.example.test/", (route) =>
    route.fulfill({
      contentType: "text/html",
      body: '<iframe src="https://miniapp.example.test/"></iframe>',
    }),
  );
  await page.goto("https://web.example.test/");
  await expect(
    page.frameLocator("iframe").getByRole("heading", { name: /@tester/ }),
  ).toBeVisible();
});

test("profile timing includes the first skills request", async ({ page }) => {
  await telegram(page);
  await page.route("**/api/v1/auth/telegram", (route) =>
    route.fulfill({
      json: { access_token: "fixture-token", user },
    }),
  );
  const reports: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/__miniapp/startup"))
      reports.push(request.url());
  });
  let release!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/v1/users/me/skills", async (route) => {
    expect(route.request().headers().authorization).toBe(
      "Bearer fixture-token",
    );
    await pending;
    await route.fulfill({ json: { skills: [] } });
  });
  await page.goto(prod + "/?section=profile");
  await expect(page.getByText("Загружаем навыки…")).toBeVisible();
  expect(reports).toEqual([]);
  release();
  await expect(
    page.getByRole("heading", { name: "Загрузка резюме" }),
  ).toBeVisible();
  await expect.poll(() => reports.length).toBe(1);
  const fields = new URL(reports[0]).searchParams;
  expect(fields.get("outcome")).toBe("upload");
  expect(fields.has("skills_ms")).toBe(true);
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
  const failure = page.waitForRequest(
    "**/__miniapp/startup?*outcome=auth_error*",
  );
  await page.goto(prod);
  await expect(
    page.getByRole("heading", { name: "Не удалось войти" }),
  ).toBeVisible();
  expect(new URL((await failure).url()).searchParams.get("attempt")).toBe("0");
  const success = page.waitForRequest("**/__miniapp/startup?*outcome=home*");
  await page.getByRole("button", { name: "Повторить попытку" }).click();
  await expect(
    page.getByRole("heading", { name: "Режим не выбран" }),
  ).toBeVisible();
  expect(requests).toBe(2);
  expect(new URL((await success).url()).searchParams.get("attempt")).toBe("1");
});
