import { matches } from "./discoveryPreview";
import type { ChatMessage, HistoryOptions, MessageInput } from "./api";

let nextId = 1;
function message(
  match_id: number,
  body: string,
  is_mine: boolean,
): ChatMessage {
  return {
    id: nextId++,
    match_id,
    body,
    is_mine,
    sender_id: is_mine ? 1 : 2,
    created_at: new Date().toISOString(),
    read_at: null,
  };
}
const history = [
  message(2, "Привет! Какие задачи сейчас в приоритете?", true),
  message(
    2,
    "Привет! Начать можно с прототипа.\nОбсудим экраны приложения, проверим сценарии на телефоне и вместе составим план первого релиза.",
    false,
  ),
];
if (new URLSearchParams(location.search).get("demo") === "unread") {
  history.push(
    message(1, "Получилось посмотреть проект?", false),
    message(1, "Буду рад обсудить детали.", false),
  );
}
export async function getChats(limit = 20, offset = 0) {
  const all = [];
  for (let start = 0; ; start += 20) {
    const page = matches("all", start);
    all.push(...page.items);
    if (!page.has_more) break;
  }
  const items = all
    .map((m) => {
      const rows = history.filter((row) => row.match_id === m.id);
      const last = rows.at(-1) ?? null;
      return {
        match_id: m.id,
        role: m.role,
        project: m.project,
        match_status: m.status,
        last_message: last,
        last_activity_at: last?.created_at ?? m.created_at,
        unread_count: rows.filter((row) => !row.is_mine && !row.read_at).length,
      };
    })
    .sort(
      (a, b) =>
        b.last_activity_at.localeCompare(a.last_activity_at) ||
        b.match_id - a.match_id,
    );
  return {
    items: items.slice(offset, offset + limit),
    limit,
    offset,
    has_more: items.length > offset + limit,
  };
}
export async function getChatMessages(
  id: number,
  { limit = 50, beforeId, afterId }: HistoryOptions = {},
) {
  const rows = history.filter(
    (row) =>
      row.match_id === id &&
      row.id < (beforeId ?? Infinity) &&
      row.id > (afterId ?? 0),
  );
  const items = afterId ? rows.slice(0, limit) : rows.slice(-limit);
  return {
    match_id: id,
    items,
    limit,
    has_more: rows.length > limit,
    next_before_id: items[0]?.id ?? null,
    next_after_id: items.at(-1)?.id ?? null,
  };
}
export async function sendChatMessage(id: number, data: MessageInput) {
  const row = {
    ...message(id, data.body, true),
    client_message_id: data.client_message_id,
  };
  history.push(row);
  return row;
}
export async function markChatRead(id: number, upTo: number) {
  const rows = history.filter(
    (row) =>
      row.match_id === id && !row.is_mine && !row.read_at && row.id <= upTo,
  );
  rows.forEach((row) => (row.read_at = new Date().toISOString()));
  return { marked_read: rows.length };
}
