import { expect, test } from "@playwright/test";
import { candidate, launch, skill } from "./discovery-fixture";
test("role filters reset paging, keep server order and deduplicate matches", async ({
  page,
}) => {
  const calls: string[] = [];
  await page.route("**/matches?*", (r) => {
    const params = new URL(r.request().url()).searchParams;
    expect(r.request().headers().authorization).toBe("Bearer fixture");
    const role = params.get("role"),
      offset = params.get("offset");
    calls.push(role + ":" + offset);
    const ids =
      role === "owner"
        ? []
        : role === "expert"
          ? [1]
          : offset === "0"
            ? Array.from({ length: 20 }, (_, i) => 21 - i)
            : [2, 1];
    return r.fulfill({
      json: {
        items: ids.map((id) => ({
          id,
          role: "expert",
          created_at: "2026-12-18T18:00:00Z",
          project: { ...candidate(id).project, status: "closed" },
          expert: { id: 17, skills: [skill], username: "not-public" },
        })),
        has_more: ids.length === 20,
      },
    });
  });
  await launch(page, "owner", "matches");
  await expect(page.locator("article").first()).toContainText("Проект 21");
  await expect(page.locator("article").first()).toContainText("Как эксперт");
  await expect(page.locator("article").first()).toContainText("Закрыт");
  await page.getByText("Показать ещё").click();
  await expect(page.locator("article")).toHaveCount(21);
  await page.getByRole("button", { name: "Как эксперт" }).click();
  await expect(page.locator("article")).toHaveCount(1);
  await expect(page.getByText("not-public")).toHaveCount(0);
  await expect(page.locator("article a")).toHaveCount(0);
  await page.getByRole("button", { name: "Как владелец" }).click();
  await expect(page.getByText("Пока нет мэтчей")).toBeVisible();
  expect(calls).toEqual(["all:0", "all:20", "expert:0", "owner:0"]);
});
test("history works without an active mode and recovers after failure", async ({
  page,
}) => {
  let n = 0;
  await page.route("**/matches?*", (r) =>
    ++n === 1 ? r.abort() : r.fulfill({ json: { items: [], has_more: false } }),
  );
  await launch(page, null);
  await page.getByRole("button", { name: /Мои мэтчи/ }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.getByText("Повторить", { exact: true }).click();
  await expect(page.getByText(/Выбери режим через/)).toBeVisible();
});
