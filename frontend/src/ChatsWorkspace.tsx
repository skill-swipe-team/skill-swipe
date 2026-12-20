import { useCallback, useRef, useState } from "react";
import { useChatPolling } from "./useChatPolling";
import * as api from "./api";
import { PageActions, Screen, message } from "./Discovery";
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
  const [rows, setRows] = useState<api.ChatItem[]>([]);
  const [busy, setBusy] = useState(true);
  const [more, setMore] = useState(false);
  const [error, setError] = useState("");
  const next = useRef(0);
  const attempt = useRef(0);
  const load = useCallback(async (signal: AbortSignal, offset: number) => {
    attempt.current = offset;
    setBusy(true);
    const data = await (await chatApi()).getChats(20, offset, signal);
    if (signal.aborted) return;
    setRows((prev) => [
      ...new Map(
        [...(offset ? prev : []), ...data.items].map((chat) => [
          chat.match_id,
          chat,
        ]),
      ).values(),
    ]);
    next.current = offset + data.items.length;
    setMore(data.has_more && data.items.length > 0);
    setError("");
    setBusy(false);
  }, []);
  const failed = useCallback((e: unknown) => {
    setError(message(e));
    setBusy(false);
  }, []);
  const request = useChatPolling(true, load, onExpired, failed);
  const page = {
    rows,
    busy,
    error,
    more,
    retry: () => request.current(attempt.current),
    advance: () => request.current(next.current),
  };
  return (
    <Screen
      title="Чаты"
      subtitle="Общение с участниками твоих мэтчей"
      back={onBack}
    >
      {page.rows.map((chat) => (
        <button
          key={chat.match_id}
          className={"panel chat-card" + (chat.unread_count ? " unread" : "")}
          onClick={() =>
            onChat({
              id: chat.match_id,
              title: chat.project.title,
              status: chat.match_status,
            })
          }
        >
          <strong>{chat.project.title}</strong>
          <span>
            {chat.role === "owner" ? "Как владелец" : "Как эксперт"} · Диалог №
            {chat.match_id}
          </span>
          <span
            className={
              "chat-excerpt" +
              (chat.last_message && !chat.last_message.is_mine
                ? " incoming"
                : "")
            }
          >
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
              className={"chat-count" + (chat.unread_count === 1 ? " dot" : "")}
              aria-label={`Непрочитанных: ${chat.unread_count}`}
            >
              {chat.unread_count === 1
                ? null
                : chat.unread_count > 99
                  ? "99+"
                  : chat.unread_count}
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
