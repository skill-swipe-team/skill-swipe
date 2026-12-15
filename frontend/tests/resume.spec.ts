import { expect, test, type Page } from "@playwright/test";

const prod = "http://127.0.0.1:4183";
const dev = "http://127.0.0.1:5183";
const sample = {
  name: "resume.pdf",
  mimeType: "application/pdf",
  buffer: Buffer.from("sample-pdf"),
};
const saved = [
  { id: 8, name: "Python" },
  { id: 42, name: "PostgreSQL" },
];

async function login(page: Page, skills = saved, theme = "light") {
  await page.route("https://telegram.org/js/telegram-web-app.js", (r) =>
    r.fulfill({ contentType: "application/javascript", body: "" }),
  );
  await page.addInitScript((colorScheme) => {
    Object.assign(window, {
      Telegram: {
        WebApp: {
          initData: "fixture",
          colorScheme,
          ready() {},
          expand() {},
          onEvent() {},
          offEvent() {},
        },
      },
    });
  }, theme);
  await page.route("**/api/v1/auth/telegram", (r) =>
    r.fulfill({
      json: {
        access_token: "fixture",
        user: { id: 5, username: "test", active_mode: "owner" },
      },
    }),
  );
  await page.route("**/api/v1/users/me/skills", (r) => {
    expect(r.request().headers().authorization).toBe("Bearer fixture");
    expect(r.request().method()).toBe("GET");
    return r.fulfill({ json: { skills } });
  });
}
const fileInput = (page: Page) => page.locator('input[type="file"]');

test("upload replaces skills with a single authenticated multipart request", async ({
  page,
}) => {
  await login(page);
  const uploads: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.endsWith("/resumes/me/extract"))
      uploads.push(request.url());
  });
  await page.goto(prod);
  await expect(
    page.getByRole("button", { name: /Поиск экспертов/ }),
  ).toBeDisabled();
  await page.getByRole("button", { name: /Загрузить резюме/ }).click();
  await expect(
    page.getByText(/сохранённые навыки будут заменены/),
  ).toBeVisible();
  const submit = page.getByRole("button", { name: "Извлечь навыки" });
  await expect(submit).toBeDisabled();
  const pdf = {
    ...sample,
    name: "резюме.pdf",
    buffer: Buffer.alloc(601000, "x"),
  };
  await fileInput(page).setInputFiles(pdf);
  await expect(page.getByText(pdf.name)).toBeVisible();
  expect(uploads).toEqual([]);
  let requests = 0;
  let finish!: () => void;
  const gate = new Promise<void>((resolve) => {
    finish = resolve;
  });
  await page.route("**/api/v1/resumes/me/extract?*", async (r) => {
    requests++;
    const req = r.request();
    expect(req.method()).toBe("POST");
    expect(req.headers().authorization).toBe("Bearer fixture");
    expect(req.headers()["content-type"]).toContain(
      "multipart/form-data; boundary=",
    );
    expect(req.postDataBuffer()?.toString()).toContain(
      'name="file"; filename="резюме.pdf"',
    );
    expect(req.postDataBuffer()?.includes(pdf.buffer)).toBe(true);
    await gate;
    await r.fulfill({
      json: {
        skills: [{ id: 123, name: "Docker" }],
        model_version: "internal-model",
      },
    });
  });
  const writes: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "PUT") writes.push(r.url());
  });
  await submit.evaluate((button: HTMLButtonElement) => {
    button.click();
    button.click();
  });
  await expect(page.getByText("Анализируем резюме")).toBeVisible();
  await expect(page.getByRole("button", { name: "Назад" })).toBeDisabled();
  finish();
  await expect(
    page.getByText("Навыки успешно извлечены и сохранены"),
  ).toBeVisible();
  await expect(page.getByText("Docker", { exact: true })).toBeVisible();
  await expect(page.getByText("internal-model")).toHaveCount(0);
  expect(requests).toBe(1);
  expect(writes).toEqual([]);
  await page.reload();
  await page.getByRole("button", { name: /Мои навыки/ }).click();
  await expect(page.getByText("PostgreSQL")).toBeVisible();
});

test("validates format and size and lets the user replace a file", async ({
  page,
}) => {
  await login(page, []);
  await page.goto(prod + "/?section=profile");
  await expect(
    page.getByRole("heading", { name: "Загрузка резюме" }),
  ).toBeVisible();
  for (const [name, size, error] of [
    ["r.txt", 1, "Поддерживаются только файлы PDF и DOCX."],
    ["r.pdf", 0, "Файл пуст."],
    ["r.pdf", 5 * 1024 * 1024 + 1, "Файл слишком большой."],
  ] as const) {
    await fileInput(page).setInputFiles({
      name,
      mimeType: "application/octet-stream",
      buffer: Buffer.alloc(size),
    });
    await expect(page.getByRole("alert")).toContainText(error);
    await expect(
      page.getByRole("button", { name: "Извлечь навыки" }),
    ).toBeDisabled();
  }
  await fileInput(page).setInputFiles({ ...sample, name: "new.DOCX" });
  await expect(page.getByText("new.DOCX")).toBeVisible();
  await page.getByRole("button", { name: "Удалить файл" }).click();
  await expect(page.getByText("new.DOCX")).toHaveCount(0);
  await fileInput(page).setInputFiles(sample);
  await expect(
    page.getByRole("button", { name: "Извлечь навыки" }),
  ).toBeEnabled();
});

for (const [code, message] of [
  ["NO_SKILLS_FOUND", "Не удалось найти навыки"],
  ["TEXT_EXTRACTION_FAILED", "Не удалось прочитать текст"],
  ["network", "Не удалось связаться с сервером"],
  ["invalid-response", "Сервер ответил, но прочитать результат не удалось"],
]) {
  test("retry after " + code, async ({ page }) => {
    await login(page, []);
    await page.goto(prod);
    await page.getByRole("button", { name: /Мои навыки/ }).click();
    await expect(page.getByText("Пока нет навыков")).toBeVisible();
    await page.getByRole("button", { name: "Загрузить резюме" }).click();
    await fileInput(page).setInputFiles(sample);
    let attempt = 0;
    let attemptId = "";
    await page.route("**/resumes/me/extract?*", (r) => {
      attemptId = new URL(r.request().url()).searchParams.get("attempt") ?? "";
      if (++attempt === 1)
        return code === "network"
          ? r.abort()
          : code === "invalid-response"
            ? r.fulfill({ status: 200, body: "<html></html>" })
            : r.fulfill({ status: 422, json: { detail: code } });
      return r.fulfill({
        json: { skills: saved, model_version: "dictionary-fallback-v1" },
      });
    });
    const submit = page.getByRole("button", { name: "Извлечь навыки" });
    await submit.click();
    await expect(page.getByRole("alert")).toContainText(message);
    expect(attemptId).toMatch(/^[a-f0-9]{8}$/);
    await expect(page.getByRole("alert")).toContainText(attemptId);
    await submit.click();
    await expect(page.getByText("Найдено навыков: 2")).toBeVisible();
  });
}

test("expired session uses the existing login screen", async ({ page }) => {
  await login(page);
  await page.route(
    "**/users/me/skills",
    (r) => r.fulfill({ status: 401, json: { detail: "INVALID_ACCESS_TOKEN" } }),
    { times: 1 },
  );
  await page.goto(prod + "/?section=profile");
  await expect(page.getByText(/Сессия завершилась/)).toBeVisible();
  await page.getByRole("button", { name: "Повторить попытку" }).click();
  await expect(page.getByText("PostgreSQL")).toBeVisible();
});

for (const [width, theme] of [
  [320, "dark"],
  [390, "light"],
] as const) {
  test("profile and bot links at " + width, async ({ page }) => {
    await login(page, saved, theme);
    await page.setViewportSize({ width, height: 750 });
    await page.goto(prod + "/?section=profile");
    await expect(page.getByText("PostgreSQL")).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    await page.getByRole("button", { name: "Загрузить новое резюме" }).click();
    await fileInput(page).setInputFiles({
      ...sample,
      name: "x".repeat(120) + ".docx",
    });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    for (const section of ["feed", "matches"]) {
      await page.goto(prod + "/?section=" + section);
      await expect(
        page.getByRole("button", { name: /Поиск экспертов/ }),
      ).toBeDisabled();
      if (section === "matches")
        await expect(page.getByText(/Раздел мэтчей/)).toBeVisible();
    }
  });
}

test("demo states stay offline", async ({ page }) => {
  const calls: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/v1/")) calls.push(r.url());
  });
  await page.goto(dev + "/?demo=empty");
  await page.getByRole("button", { name: /Мои навыки/ }).click();
  await expect(page.getByText("Пока нет навыков")).toBeVisible();
  await page.goto(dev + "/?demo=error");
  await page.getByRole("button", { name: /Загрузить резюме/ }).click();
  await expect(page.getByText(/Демонстрационный режим/)).toBeVisible();
  await fileInput(page).setInputFiles(sample);
  const submit = page.getByRole("button", { name: "Извлечь навыки" });
  await submit.click();
  await expect(page.getByRole("alert")).toContainText("Не удалось прочитать");
  await submit.click();
  await expect(
    page.getByText("Демонстрационная обработка завершена"),
  ).toBeVisible();
  expect(calls).toEqual([]);
});
