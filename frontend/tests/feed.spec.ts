import { test, expect } from "@playwright/test";
import { launch, candidate, skill } from "./discovery-fixture";

test("inactive project returns the owner to selection", async ({ page }) => {
  let active = true;
  await page.route("**/projects/me?*", (r) =>
    r.fulfill({
      json: {
        projects: [
          { ...candidate(7).project, status: active ? "active" : "paused" },
        ],
      },
    }),
  );
  await page.route("**/feed?*", (r) => {
    active = false;
    return r.fulfill({ status: 409, json: { detail: "PROJECT_NOT_ACTIVE" } });
  });
  await launch(page, "owner", "feed");
  await page.getByText("Найти экспертов").click();
  await expect(page.getByRole("alert")).toContainText("больше не активен");
  await expect(page.getByText("Нет активных проектов")).toBeVisible();
  await page.getByRole("button", { name: "Мои проекты" }).click();
  await expect(
    page.getByRole("heading", { name: "Мои проекты" }),
  ).toBeVisible();
});

test("expired feed session opens login recovery", async ({ page }) => {
  await page.route("**/feed?*", (r) =>
    r.fulfill({ status: 401, json: { detail: "INVALID_ACCESS_TOKEN" } }),
  );
  await launch(page, "expert", "feed");
  await expect(page.getByText(/Сессия завершилась/)).toBeVisible();
});

test("expert retries the same card and refills from offset zero", async ({
  page,
}) => {
  let reads = 0,
    posts = 0;
  await page.route("**/feed?*", (r) => {
    expect(new URL(r.request().url()).searchParams.get("offset")).toBe("0");
    expect(r.request().headers().authorization).toBe("Bearer fixture");
    reads++;
    return r.fulfill({
      json: {
        mode: "expert",
        items: (reads === 1 ? [1, 2] : reads === 2 ? [3] : []).map(candidate),
        has_more: reads === 1,
      },
    });
  });
  await page.route("**/swipes", (r) => {
    const decisions = [
      [1, "right"],
      [1, "right"],
      [2, "left"],
      [3, "left"],
    ];
    const [id, direction] = decisions[posts++];
    expect(r.request().postDataJSON()).toEqual({ project_id: id, direction });
    expect(r.request().headers().authorization).toBe("Bearer fixture");
    return posts === 1
      ? r.abort()
      : r.fulfill({
          status: posts === 2 ? 200 : 201,
          json: {
            matched: posts === 2,
            match_id: posts === 2 ? 41 : null,
            swipe_id: posts,
          },
        });
  });
  await launch(page, "expert");
  await page.getByRole("button", { name: /Поиск проектов/ }).click();
  await expect(page.getByText("Соответствие: 67%")).toBeVisible();
  await page.getByRole("button", { name: "Нравится" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Проект 1" })).toBeVisible();
  await page
    .getByRole("button", { name: "Нравится" })
    .evaluate((b: HTMLButtonElement) => {
      b.click();
      b.click();
    });
  await expect(page.getByText("У вас мэтч!")).toBeVisible();
  await page.getByRole("button", { name: "Продолжить поиск" }).click();
  await expect(
    page.getByText("Недостаточно данных для оценки соответствия"),
  ).toBeVisible();
  expect(reads).toBe(1);
  await page.getByRole("button", { name: "Пропустить" }).click();
  await expect(page.getByRole("heading", { name: "Проект 3" })).toBeVisible();
  await page.getByRole("button", { name: "Пропустить" }).click();
  await expect(page.getByText("Рекомендации закончились")).toBeVisible();
  expect(posts).toBe(4);
});

test("owner selects an active project beyond the first page", async ({
  page,
}) => {
  await page.route("**/projects/me?*", (r) =>
    r.fulfill({
      json: {
        projects:
          new URL(r.request().url()).searchParams.get("offset") === "0"
            ? Array.from({ length: 20 }, (_, i) => ({
                ...candidate(i).project,
                status: "draft",
              }))
            : [{ ...candidate(42).project, status: "active" }],
      },
    }),
  );
  await page.route("**/feed?*", (r) => {
    expect(new URL(r.request().url()).searchParams.get("project_id")).toBe(
      "42",
    );
    return r.fulfill({
      json: {
        mode: "owner",
        items: [
          {
            expert: { id: 17, skills: [skill] },
            score: 1,
            required_count: 1,
            matched_count: 1,
            matching_skills: [skill],
          },
        ],
      },
    });
  });
  let attempts = 0;
  await page.route("**/swipes", (r) => {
    expect(r.request().postDataJSON()).toEqual({
      project_id: 42,
      expert_id: 17,
      direction: "right",
    });
    return ++attempts === 1
      ? r.fulfill({ status: 409, json: { detail: "SWIPE_ALREADY_EXISTS" } })
      : r.fulfill({
          status: 201,
          json: { matched: true, match_id: 1, swipe_id: 2 },
        });
  });
  await page.route("**/matches?*", (r) =>
    r.fulfill({ json: { items: [], has_more: false } }),
  );
  await launch(page, "owner", "feed");
  await page.getByText("Показать ещё").click();
  await page.getByText("Найти экспертов").click();
  await expect(
    page.getByRole("heading", { name: "Эксперт", exact: true }),
  ).toBeVisible();
  await page.getByText("Нравится").click();
  await expect(page.getByRole("alert")).toHaveText("Решение уже сохранено.");
  await page.getByText("Обновить ленту").click();
  await page.getByText("Нравится").click();
  await page.getByRole("button", { name: "Мои мэтчи" }).click();
  await expect(page.getByText("Пока нет мэтчей")).toBeVisible();
});

test("preview stays offline on mobile in both roles", async ({ page }) => {
  const calls: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/v1/")) calls.push(r.url());
  });
  for (const [width, mode] of [
    [320, "owner"],
    [390, "expert"],
    [430, "expert"],
  ] as const) {
    await page.setViewportSize({ width, height: 750 });
    await page.goto("http://127.0.0.1:5183/?section=feed&mode=" + mode);
    if (mode === "owner") await page.getByText("Найти экспертов").click();
    await expect(page.getByText("Нравится")).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await page.getByText("Нравится").click();
    await page.getByText("Мои мэтчи", { exact: true }).click();
    await expect(page.locator("article").first()).toBeVisible();
  }
  expect(calls).toEqual([]);
});
