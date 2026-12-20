import { useCallback } from "react";
import * as api from "./api";
import { PageActions, Screen, usePages } from "./Discovery";
import { isPreview } from "./telegram";

export interface Dialog {
  id: number;
  title: string;
  status: string;
}
type ChatApi = Pick<
  typeof api,
  "getChats" | "getChatMessages" | "sendChatMessage" | "markChatRead"
>;
export async function chatApi(): Promise<ChatApi> {
  return import.meta.env.DEV && isPreview
    ? import("./chatPreview")
    : Promise.resolve(api);
}

export function ChatsWorkspace({
  onBack,
  onMatches,
  onChat,
  onExpired,
}: {
  onBack: () => void;
  onMatches: () => void;
  onChat: (dialog: Dialog) => void;
  onExpired: () => void;
}) {
  const load = useCallback(async (offset: number, signal: AbortSignal) => {
    const data = await (await chatApi()).getChats(20, offset, signal);
    return {
      items: data.items.map((item) => ({ ...item, id: item.match_id })),
      more: data.has_more,
      count: data.items.length,
    };
  }, []);
  const page = usePages(load, onExpired);
  return (
    <Screen
      title="Чаты"
      subtitle="Общение с участниками твоих мэтчей"
      back={onBack}
    >
      {page.rows.map((chat) => (
        <button
          key={chat.id}
          className="panel chat-card"
          onClick={() =>
            onChat({
              id: chat.id,
              title: chat.project.title,
              status: chat.match_status,
            })
          }
        >
          <strong>{chat.project.title}</strong>
          <span>
            {chat.role === "owner" ? "Как владелец" : "Как эксперт"} · Диалог №
            {chat.id}
          </span>
          <span className="chat-excerpt">
            {chat.last_message
              ? (chat.last_message.is_mine ? "Вы: " : "") +
                chat.last_message.body
              : "Начните переписку"}
          </span>
          <time dateTime={chat.last_activity_at}>
            {new Date(chat.last_activity_at).toLocaleString("ru-RU", {
              dateStyle: "short",
              timeStyle: "short",
            })}
          </time>
          {chat.unread_count > 0 && (
            <b
              className="chat-count"
              aria-label={`Непрочитанных: ${chat.unread_count}`}
            >
              {chat.unread_count}
            </b>
          )}
        </button>
      ))}
      {!page.rows.length && !page.error && !page.busy && (
        <section className="panel">
          <h2>Пока нет чатов</h2>
          <p>Переписки появятся после взаимного мэтча</p>
          <button className="secondary" onClick={onMatches}>
            Мои мэтчи
          </button>
        </section>
      )}
      <PageActions page={page} />
    </Screen>
  );
}
