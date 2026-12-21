import { expect, test, type Page } from "@playwright/test";
import type { Project } from "../src/api";

test("owner can retry a failed write without losing the form", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 700 });
  let attempts = 0;
  await page.route("**/api/v1/projects/me?*", (r) =>
    r.fulfill({ json: { projects: [] } }),
  );
  await page.route("**/api/v1/projects?*", (r) => {
    attempts++;
    expect(new URL(r.request().url()).searchParams.get("llm_processing")).toBe(
      "true",
    );
    return attempts === 1
      ? r.fulfill({ status: 409, json: { detail: "SKILL_DICTIONARY_CHANGED" } })
      : r.fulfill({
          status: 201,
          json: { ...project, ...r.request().postDataJSON(), skills: [] },
        });
  });
  await login(page, "owner");
  const create = page.getByRole("button", { name: "Создать проект" });
  await create.click();
  const title = "А".repeat(120);
  await page.getByLabel("Название проекта").fill(title);
  await page.getByLabel("Описание проекта").fill("Описание");
  await page.getByLabel("Статус").selectOption("draft");
  await create.click();
  await expect(page.getByRole("alert")).toContainText(
    "Подтверди согласие на передачу описания проекта в LLM",
  );
  expect(attempts).toBe(0);
  const consent = page.getByRole("checkbox", {
    name: /Я разрешаю передать текст проекта в LLM/,
  });
  await expect(consent).not.toBeChecked();
  await consent.check();
  await create.click();
  await expect(page.getByRole("alert")).toContainText(
    "Справочник навыков обновился",
  );
  await expect(page.getByLabel("Название проекта")).toHaveValue(title);
  await expect(consent).toBeChecked();
  await create.click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
  await expect(page.getByText("Навыки пока не определены")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
});

const prod = "http://127.0.0.1:4183";
const dev = "http://127.0.0.1:5183";
const project: Project = {
  id: 1,
  owner_id: 7,
  title: "Шлюз заказов",
  description: "Нужен Python",
  status: "active",
  created_at: "2026-12-17T18:00:00Z",
  skills: [{ id: 8, name: "Python", weight: null }],
};

async function login(page: Page, mode: "expert" | "owner") {
  await page.route("https://telegram.org/js/telegram-web-app.js", (r) =>
    r.fulfill({
      contentType: "application/javascript",
      body: 'window.Telegram={WebApp:{initData:"fixture",colorScheme:"dark",ready(){},expand(){},onEvent(){},offEvent(){}}}',
    }),
  );
  await page.route("**/api/v1/auth/telegram", (r) =>
    r.fulfill({
      json: {
        access_token: "fixture",
        user: { id: 7, username: "test", active_mode: mode },
      },
    }),
  );
  await page.goto(prod);
  await page.getByRole("button", { name: /Мои проекты/ }).click();
}

test("owner creates, reads and edits projects through authenticated API", async ({
  page,
}) => {
  let saved: Project | undefined;
  let posts = 0;
  let reads = 0;
  await page.route("**/api/v1/projects**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    expect(req.headers().authorization).toBe("Bearer fixture");
    if (url.pathname.endsWith("/me")) {
      expect(req.url()).toContain("limit=20&offset=0");
      return route.fulfill({ json: { projects: saved ? [saved] : [] } });
    }
    if (req.method() === "GET") {
      reads++;
      return route.fulfill({ json: saved });
    }
    expect(url.searchParams.get("llm_processing")).toBe("true");
    const edit = req.method() === "PUT";
    expect(req.headers()["content-type"]).toBe("application/json");
    expect(req.postDataJSON()).toEqual(
      edit
        ? { title: project.title, description: "Docker", status: "paused" }
        : {
            title: project.title,
            description: project.description,
            status: "active",
          },
    );
    if (!edit) posts++;
    saved = {
      ...project,
      ...req.postDataJSON(),
      skills: edit ? [{ id: 9, name: "Docker", weight: null }] : project.skills,
    };
    return route.fulfill({ status: edit ? 200 : 201, json: saved });
  });
  await login(page, "owner");
  await page.getByRole("button", { name: "Создать проект" }).click();
  const consent = page.getByRole("checkbox", {
    name: /Я разрешаю передать текст проекта в LLM/,
  });
  await expect(consent).not.toBeChecked();
  await consent.check();
  const submit = page.getByRole("button", { name: "Создать проект" });
  await page.getByLabel("Название проекта").fill("   ");
  await submit.click();
  await expect(page.getByText("Введи название проекта.")).toBeVisible();
  expect(posts).toBe(0);
  await expect(page.locator("select option")).toHaveCount(2);
  await page.getByLabel("Название проекта").fill(" " + project.title);
  await page.getByLabel("Описание проекта").fill(project.description + " ");
  await submit.evaluate((b: HTMLButtonElement) => {
    b.click();
    b.click();
  });
  await expect(page.getByText("Проект успешно создан")).toBeVisible();
  expect(posts).toBe(1);
  await expect(page.getByText("Python", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Назад" }).click();
  await page.getByRole("button", { name: /Подробнее/ }).click();
  await page.getByRole("button", { name: "Редактировать" }).click();
  expect(reads).toBe(1);
  await expect(page.getByLabel("Описание проекта")).toHaveValue(
    project.description,
  );
  await expect(page.locator("select option")).toHaveCount(4);
  await page.getByLabel("Описание проекта").fill("Docker");
  await page.getByLabel("Статус").selectOption("paused");
  await expect(consent).not.toBeChecked();
  await consent.check();
  await page.getByRole("button", { name: "Сохранить изменения" }).click();
  await expect(page.getByText("Изменения сохранены")).toBeVisible();
  await expect(page.locator(".tags li")).toHaveText(["Docker"]);
  await page.getByRole("button", { name: "Назад" }).click();
  await expect(page.getByText("Приостановлен")).toBeVisible();
});

test("owner sees LLM limit and consent errors and keeps the form", async ({
  page,
}) => {
  let attempts = 0;
  await page.route("**/api/v1/projects/me?*", (r) =>
    r.fulfill({ json: { projects: [] } }),
  );
  await page.route("**/api/v1/projects?*", (r) => {
    attempts++;
    expect(new URL(r.request().url()).searchParams.get("llm_processing")).toBe(
      "true",
    );
    return attempts === 1
      ? r.fulfill({
          status: 429,
          json: { detail: "DAILY_LLM_LIMIT_EXCEEDED" },
        })
      : r.fulfill({
          status: 403,
          json: { detail: "LLM_PROCESSING_CONSENT_REQUIRED" },
        });
  });
  await login(page, "owner");
  await page.getByRole("button", { name: "Создать проект" }).click();
  await page.getByLabel("Название проекта").fill("Проект");
  await page.getByLabel("Описание проекта").fill("Нужен Python");
  await page
    .getByRole("checkbox", {
      name: /Я разрешаю передать текст проекта в LLM/,
    })
    .check();
  const submit = page.getByRole("button", { name: "Создать проект" });
  await submit.click();
  await expect(page.getByRole("alert")).toContainText(
    "лимит извлечения навыков исчерпан",
  );
  await expect(page.getByLabel("Описание проекта")).toHaveValue("Нужен Python");
  await submit.click();
  await expect(page.getByRole("alert")).toContainText(
    "согласие на обработку описания проекта",
  );
  expect(attempts).toBe(2);
});

test("expert browses pages, retries errors and sees no edit controls", async ({
  page,
}) => {
  const offsets: string[] = [];
  await page.route("**/api/v1/projects/me?*", (route) => {
    const offset = new URL(route.request().url()).searchParams.get("offset")!;
    offsets.push(offset);
    if (offsets.length === 1)
      return route.fulfill({ status: 503, body: "Unavailable" });
    const projects =
      offset === "0"
        ? Array.from({ length: 20 }, (_, i) => ({ ...project, id: i + 1 }))
        : [project, { ...project, id: 21, title: "Новый" }];
    return route.fulfill({ json: { projects } });
  });
  await page.route("**/api/v1/projects/21", (r) =>
    r.fulfill({ json: { ...project, id: 21, title: "Новый", skills: [] } }),
  );
  await login(page, "expert");
  await page.getByRole("button", { name: "Повторить попытку" }).click();
  await page.getByRole("button", { name: "Показать ещё" }).click();
  await expect(page.locator("article")).toHaveCount(21);
  expect(offsets).toEqual(["0", "0", "20"]);
  await expect(
    page.getByRole("button", { name: "Создать проект" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Подробнее: Новый" }).click();
  await expect(page.getByText("Навыки пока не определены")).toBeVisible();
  await expect(page.getByRole("button", { name: "Редактировать" })).toHaveCount(
    0,
  );
});

test("expired session uses existing login recovery", async ({ page }) => {
  await page.route("**/api/v1/projects/me?*", (r) =>
    r.fulfill({ status: 401, json: { detail: "INVALID_ACCESS_TOKEN" } }),
  );
  await login(page, "expert");
  await expect(page.getByText(/Сессия завершилась/)).toBeVisible();
});

test("offline preview retains a created project when reopening the list", async ({
  page,
}) => {
  const requests: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/v1/")) requests.push(r.url());
  });
  await page.goto(dev + "/?mode=owner");
  await page.getByRole("button", { name: /Мои проекты/ }).click();
  await page.getByRole("button", { name: "Создать проект" }).click();
  await page.getByLabel("Название проекта").fill("Демо");
  await page.getByLabel("Описание проекта").fill("Описание");
  await page
    .getByRole("checkbox", {
      name: /Я разрешаю передать текст проекта в LLM/,
    })
    .check();
  await page.getByRole("button", { name: "Создать проект" }).click();
  await expect(page.getByText("Проект успешно создан")).toBeVisible();
  await page.getByRole("button", { name: "Назад" }).click();
  await page.getByRole("button", { name: "Назад" }).click();
  await page.getByRole("button", { name: /Мои проекты/ }).click();
  await expect(page.getByRole("heading", { name: "Демо" })).toBeVisible();
  expect(requests).toEqual([]);
});
