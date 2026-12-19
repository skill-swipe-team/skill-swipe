import type { Page } from "@playwright/test";
export async function launch(
  page: Page,
  mode: "expert" | "owner" | null,
  section = "",
) {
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
  await page.goto("http://127.0.0.1:4183/?section=" + section);
}
export const skill = { id: 1, name: "Python" };
export function candidate(id: number) {
  return {
    project: {
      id,
      title: "Проект " + id,
      description: "Описание",
      skills: id === 2 ? [] : [skill],
    },
    score: 0.667,
    required_count: id === 2 ? 0 : 3,
    matched_count: 2,
    matching_skills: [skill],
  };
}
