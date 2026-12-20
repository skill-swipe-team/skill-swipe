import { expect, test, type Page } from "@playwright/test";
import { launch } from "./discovery-fixture";

const date = "2026-12-19T13:00:00Z";
const row = (id: number, body: string, mine = false) => ({
  id,
  body,
  match_id: 17,
  sender_id: mine ? 7 : 89271,
  created_at: date,
  read_at: null,
  is_mine: mine,
});
const chat = (id: number, status = "active") => ({
  match_id: id,
  project: { id: 1, title: "Мастерская", status: "closed" },
  role: "owner",
  match_status: status,
  last_message: id === 17 ? row(1, "До встречи", true) : null,
  unread_count: id === 17 ? 2 : 0,
  last_activity_at: date,
});
async function open(page: Page, status = "active") {
  await page.route("**/chats?*", (r) =>
    r.fulfill({ json: { items: [chat(17, status)], has_more: false } }),
  );
  await launch(page, "expert", "chats");
  await page.getByRole("button", { name: /Диалог №17/ }).click();
}

test("chat list retries, paginates without merging matches of one project and refreshes on return", async ({
  page,
}) => {
  let calls = 0;
  await page.route("**/chats?*", (r) => {
    expect(r.request().headers().authorization).toBe("Bearer fixture");
    if (new URL(r.request().url()).searchParams.get("limit") === "100")
      return r.fulfill({ json: { items: [], has_more: false } });
    if (++calls === 1) return r.abort();
    const params = new URL(r.request().url()).searchParams;
    expect(params.get("limit")).toBe("20");
    const more = params.get("offset") === "0";
    return r.fulfill({
      json: { items: more ? [chat(17)] : [chat(17), chat(18)], has_more: more },
    });
  });
  await page.route("**/matches/18/messages?*", (r) =>
    r.fulfill({ json: { items: [], has_more: false } }),
  );
  await launch(page, null);
  await page.getByRole("button", { name: /^Чаты/ }).click();
  await page.getByText("Повторить", { exact: true }).click();
  await expect(page.getByText("Вы: До встречи")).toBeVisible();
  await expect(page.getByLabel("Непрочитанных: 2")).toBeVisible();
  await expect(page.locator("time")).toHaveAttribute("datetime", date);
  await page.getByText("Показать ещё").click();
  await expect(page.locator(".chat-card")).toHaveCount(2);
  await page.getByText("Диалог №18", { exact: false }).click();
  await expect(page.getByText("Начните общение")).toBeVisible();
  await page.getByText("Назад").click();
  await expect(page.locator(".chat-card")).toHaveCount(1);
});

test("sending retries one UUID, validates input and merges POST with polling", async ({
  page,
}) => {
  const posts: { body: string; client_message_id: string }[] = [];
  let saved = false;
  await page.clock.install();
  await page.route("**/matches/17/messages*", async (r) => {
    if (r.request().method() === "GET")
      return r.fulfill({
        json: {
          items: saved ? [row(3, posts[0].body, true)] : [],
          has_more: false,
        },
      });
    expect(r.request().headers().authorization).toBe("Bearer fixture");
    posts.push(r.request().postDataJSON());
    if (posts.length === 1) return r.abort();
    saved = true;
    return r.fulfill({
      status: posts.length === 2 ? 200 : 201,
      json: {
        ...row(posts.length + 1, posts.at(-1)!.body, true),
        client_message_id: posts.at(-1)!.client_message_id,
      },
    });
  });
  await open(page);
  const input = page.getByRole("textbox");
  await input.fill("   ");
  await expect(page.getByLabel("Отправить")).toBeDisabled();
  await input.fill("а".repeat(2001));
  await expect(page.getByText("Максимум 2000 символов")).toBeVisible();
  await input.fill("Привет\nКак дела?");
  await page.getByLabel("Отправить").click();
  await expect(input).toHaveValue("Привет\nКак дела?");
  await page.getByLabel("Повторить отправку").click();
  await expect(input).toBeEmpty();
  expect(posts[0].client_message_id).toMatch(/^[a-f0-9-]{36}$/);
  expect(posts[1]).toEqual(posts[0]);
  const polled = page.waitForResponse(
    (response) =>
      response.url().includes("/17/messages?") &&
      response.request().method() === "GET",
  );
  await page.clock.fastForward(4100);
  await polled;
  await expect(page.locator(".bubble.mine")).toHaveCount(1);
  await input.fill("Спасибо");
  await input.press("Enter");
  await expect(page.locator(".bubble.mine")).toHaveCount(2);
  expect(posts[2].client_message_id).not.toBe(posts[1].client_message_id);
});

test("history pagination preserves position, polling drains pages, reads only visible incoming messages", async ({
  page,
}) => {
  const reads: number[] = [];
  const queries: string[] = [];
  let fail = true;
  await page.clock.install();
  await page.route("**/matches/17/read", (r) => {
    reads.push(r.request().postDataJSON().up_to_message_id);
    return r.fulfill({ json: { marked_read: 0 } });
  });
  await page.route("**/matches/17/messages?*", (r) => {
    const p = new URL(r.request().url()).searchParams;
    const after = p.get("after_id");
    queries.push(after ?? "initial");
    if (after === "50" && fail) {
      fail = false;
      return r.abort();
    }
    const items = p.has("before_id")
      ? [row(1, "Начало"), row(2, "Строка 2")]
      : after === "50"
        ? [row(51, "Новое")]
        : after === "51"
          ? [row(52, "Ответ", true)]
          : after
            ? []
            : Array.from({ length: 49 }, (_, i) =>
                row(i + 2, "Строка " + (i + 2)),
              );
    return r.fulfill({
      json: {
        items,
        has_more: after === "50" || queries.length === 1,
        next_before_id: 2,
      },
    });
  });
  await open(page);
  await expect(page.locator(".bubble")).toHaveCount(49);
  await expect.poll(() => reads.includes(50)).toBe(true);
  const history = page.locator(".chat-history");
  await history.evaluate((el) => (el.scrollTop = 0));
  const anchor = page.getByText("Строка 2", { exact: true });
  const y = (await anchor.boundingBox())!.y;
  await page.getByText("Загрузить предыдущие").click();
  await expect(page.locator(".bubble")).toHaveCount(50);
  expect(Math.abs((await anchor.boundingBox())!.y - y)).toBeLessThan(3);
  await page.clock.fastForward(4100);
  await expect(page.getByRole("alert")).toBeVisible();
  await page.clock.fastForward(4100);
  await expect(page.locator(".bubble")).toHaveCount(52);
  expect(queries).toContain("51");
  expect(reads).not.toContain(51);
  await page.getByRole("button", { name: "Новые сообщения" }).click();
  await expect.poll(() => reads.includes(51)).toBe(true);
  expect(reads).not.toContain(52);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: true,
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  const n = queries.length;
  await page.clock.fastForward(9000);
  expect(queries).toHaveLength(n);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: false,
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect.poll(() => queries.length).toBeGreaterThan(n);
  await page.getByText("Назад").click();
  const closed = queries.length;
  await page.clock.fastForward(9000);
  expect(queries).toHaveLength(closed);
});

test("inactive match opens from filtered matches and retains the filter; private fields stay hidden", async ({
  page,
}) => {
  await page.route("**/matches?*", (r) =>
    r.fulfill({
      json: {
        items: [
          {
            id: 17,
            role: "expert",
            status: "inactive",
            created_at: date,
            expert: { id: 89271, username: "hidden_name", skills: [] },
            project: {
              ...chat(17).project,
              skills: [],
              description: "Описание",
            },
          },
        ],
        has_more: false,
      },
    }),
  );
  await page.route("**/matches/17/messages?*", (r) =>
    r.fulfill({ json: { items: [row(4, "История", true)], has_more: false } }),
  );
  await launch(page, "owner", "matches");
  await page.getByRole("button", { name: "Как эксперт" }).click();
  await page.getByText("Написать").click();
  await expect(page.getByText("История", { exact: true })).toBeVisible();
  await expect(
    page.getByText("Переписка недоступна для новых сообщений"),
  ).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.locator("main")).not.toContainText(/89271|hidden_name/);
  await expect(page.locator("main a")).toHaveCount(0);
  await page.getByText("Назад").click();
  await expect(
    page.getByRole("button", { name: "Как эксперт" }),
  ).toHaveAttribute("aria-pressed", "true");
});

for (const width of [320, 390, 430])
  test(`preview conversation at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 700 });
    await page.emulateMedia({ colorScheme: width === 320 ? "dark" : "light" });
    const calls: string[] = [];
    page.on("request", (r) => {
      if (r.url().includes("/api/v1/")) calls.push(r.url());
    });
    await page.goto("http://127.0.0.1:5183/?mode=owner&section=chats");
    await page.getByRole("button", { name: /Диалог №2/ }).click();
    await page.getByRole("textbox").fill("Длинное".repeat(80));
    await page.getByLabel("Отправить").click();
    await expect(page.locator(".bubble.mine")).toHaveCount(2);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    await page.getByText("Назад").click();
    await expect(page.getByText(/^Вы: Длинное/)).toBeVisible();
    expect(calls).toEqual([]);
  });

test("an empty chat list links to matches", async ({ page }) => {
  await page.route("**/chats?*", (r) =>
    r.fulfill({ json: { items: [], has_more: false } }),
  );
  await page.route("**/matches?*", (r) =>
    r.fulfill({ json: { items: [], has_more: false } }),
  );
  await launch(page, "expert", "chats");
  await expect(page.getByText("Пока нет чатов")).toBeVisible();
  await page.getByRole("button", { name: "Мои мэтчи" }).click();
  await expect(page.getByText("Пока нет мэтчей")).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
});

test("hidden input is not marked read and returning refreshes the unread badge", async ({
  page,
}) => {
  let read = false;
  await page.route("**/chats?*", (r) =>
    r.fulfill({
      json: {
        items: [{ ...chat(17), unread_count: read ? 0 : 1 }],
        has_more: false,
      },
    }),
  );
  await page.route("**/matches/17/messages?*", (r) =>
    r.fulfill({ json: { items: [row(4, "Входящее")], has_more: false } }),
  );
  await page.route("**/matches/17/read", (r) => {
    expect(r.request().postDataJSON()).toEqual({ up_to_message_id: 4 });
    read = true;
    return r.fulfill({ json: { marked_read: 1 } });
  });
  await launch(page, "owner", "chats");
  await expect(page.getByLabel("Непрочитанных: 1")).toBeVisible();
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await page.getByLabel("Непрочитанных: 1").click();
  await expect(page.getByLabel("Сообщение", { exact: true })).toBeVisible();
  expect(read).toBe(false);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: false,
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect.poll(() => read).toBe(true);
  await page.getByText("Назад").click();
  await expect(page.getByText(/Диалог №17/)).toBeVisible();
  await expect(page.locator(".chat-count")).toHaveCount(0);
});

test("editing a failed send uses a fresh UUID and pending sends cannot be submitted twice", async ({
  page,
}) => {
  const keys: string[] = [];
  let release!: () => void;
  const gate = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/matches/17/messages*", async (r) => {
    if (r.request().method() === "GET")
      return r.fulfill({ json: { items: [], has_more: false } });
    const data = r.request().postDataJSON();
    keys.push(data.client_message_id);
    if (keys.length === 1) return r.abort();
    await gate;
    return r.fulfill({
      status: 201,
      json: {
        ...row(5, data.body, true),
        client_message_id: data.client_message_id,
      },
    });
  });
  await open(page);
  const input = page.getByRole("textbox");
  await input.fill("Первый текст");
  await input.press("Enter");
  await expect(page.getByRole("alert")).toBeVisible();
  await input.fill("Второй текст");
  await input.press("Enter");
  await expect(page.getByLabel("Отправить")).toBeDisabled();
  await input.press("Enter");
  release();
  await expect(page.locator(".bubble")).toHaveCount(1);
  expect(new Set(keys).size).toBe(2);
  expect(keys).toHaveLength(2);
});

test("access lost after opening a conversation hides its history and composer", async ({
  page,
}) => {
  await page.route("**/matches/17/messages?*", (r) =>
    r.fulfill({ status: 404, json: { detail: "CHAT_NOT_FOUND" } }),
  );
  await open(page);
  await expect(page.getByText("Диалог недоступен")).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.locator(".bubble")).toHaveCount(0);
});

test("home scans later pages, retains unread on failure and clears it after refresh", async ({
  page,
}) => {
  await page.clock.install();
  let state = "unread";
  await page.route("**/chats?*", (r) => {
    const p = new URL(r.request().url()).searchParams;
    expect(p.get("limit")).toBe("100");
    if (state === "failure") return r.abort();
    const first = p.get("offset") === "0";
    return r.fulfill({
      json: {
        items: [
          first
            ? chat(18)
            : { ...chat(17), unread_count: state === "unread" ? 1 : 0 },
        ],
        has_more: first,
      },
    });
  });
  await launch(page, "expert");
  const dot = page.getByLabel("Есть непрочитанные сообщения");
  await expect(dot).toBeVisible();
  state = "failure";
  const failed = page.waitForEvent("requestfailed", (r) =>
    r.url().includes("/chats?"),
  );
  await page.clock.fastForward(21000);
  await failed;
  await expect(dot).toBeVisible();
  state = "read";
  await page.clock.fastForward(21000);
  await expect(dot).toHaveCount(0);
});

test("chat refresh replaces order and formats unread counts", async ({
  page,
}) => {
  await page.clock.install();
  let changed = false;
  await page.route("**/chats?*", (r) =>
    r.fulfill({
      json: {
        items: changed
          ? [{ ...chat(18), unread_count: 110 }, chat(17)]
          : [chat(17), { ...chat(18), unread_count: 1 }],
        has_more: false,
      },
    }),
  );
  await launch(page, "expert", "chats");
  await expect(page.locator(".chat-count.dot")).toBeEmpty();
  await expect(page.locator(".chat-count.dot")).toBeVisible();
  changed = true;
  await page.clock.fastForward(21000);
  await expect(page.locator(".chat-card").first()).toContainText("99+");
  await expect(page.locator(".chat-card")).toHaveCount(2);
});

test("divider waits for successful read confirmation", async ({ page }) => {
  await page.clock.install();
  let fail = true;
  await page.route("**/matches/17/messages?*", (r) =>
    r.fulfill({
      json: {
        items: [row(1, "Свое", true), row(2, "Первое"), row(3, "Второе")],
        has_more: false,
      },
    }),
  );
  await page.route("**/matches/17/read", (r) =>
    fail ? r.abort() : r.fulfill({ json: { marked_read: 2 } }),
  );
  await open(page);
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.locator(".unread-divider + article")).toContainText(
    "Первое",
  );
  fail = false;
  await page.clock.fastForward(4100);
  await expect(page.locator(".unread-divider")).toHaveCount(0);
});
