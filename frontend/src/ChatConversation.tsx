import {
  Fragment,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { ArrowLeft, Send } from "lucide-react";
import { ApiError, type ChatMessage, type MessageInput } from "./api";
import { chatApi, type Dialog } from "./ChatsWorkspace";
import { message } from "./Discovery";

function nearBottom(el: HTMLElement) {
  return el.scrollHeight - el.scrollTop - el.clientHeight < 48;
}
export function ChatConversation({
  dialog,
  onBack,
  onExpired,
}: {
  dialog: Dialog;
  onBack: () => void;
  onExpired: () => void;
}) {
  const [rows, setRows] = useState<ChatMessage[]>([]);
  const [ready, setReady] = useState(false);
  const [before, setBefore] = useState<number | null>(null);
  const [olderBusy, setOlderBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const [body, setBody] = useState("");
  const [sendError, setSendError] = useState("");
  const [historyError, setHistoryError] = useState("");
  const [olderError, setOlderError] = useState("");
  const [readError, setReadError] = useState("");
  const [blocked, setBlocked] = useState("");
  const [inactive, setInactive] = useState(dialog.status !== "active");
  const [unseen, setUnseen] = useState(false);
  const [revision, refresh] = useState(0);
  const list = useRef<HTMLDivElement>(null);
  const screen = useRef<HTMLElement>(null);
  const lifetime = useRef<AbortController | null>(null);
  const pending = useRef<MessageInput | null>(null);
  const sendLock = useRef(false);
  const olderLock = useRef(false);
  const scrollBottom = useRef(false);
  const anchor = useRef<{ node: Element; top: number } | null>(null);
  const cursor = useRef<number | undefined>(undefined);
  const [confirmed, setConfirmed] = useState<number | null>(null);
  const boundary = rows.findIndex((row) => row.id === confirmed);
  const firstUnread = rows.find(
    (row, i) => i > boundary && !row.is_mine && row.read_at === null,
  );
  const readThrough = useRef<number | null>(null);

  useLayoutEffect(() => {
    const viewport = window.visualViewport;
    function resize() {
      screen.current?.style.setProperty(
        "--chat-height",
        (viewport?.height ?? innerHeight) + "px",
      );
    }
    resize();
    viewport?.addEventListener("resize", resize);
    return () => viewport?.removeEventListener("resize", resize);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => controller.abort();
  }, []);
  const explain = useCallback(
    (error: unknown) => {
      if (error instanceof ApiError) {
        if (error.status === 401) onExpired();
        if (
          error.code === "CHAT_NOT_FOUND" ||
          error.code === "CONSENT_REQUIRED"
        )
          setBlocked(message(error));
        if (error.code === "CHAT_NOT_ACTIVE") setInactive(true);
      }
      return message(error);
    },
    [onExpired],
  );
  const merge = useCallback((items: ChatMessage[], append: boolean) => {
    if (!items.length) return;
    if (append && list.current) {
      if (nearBottom(list.current)) scrollBottom.current = true;
      else setUnseen(true);
    }
    setRows((prev) =>
      [
        ...new Map([...prev, ...items].map((row) => [row.id, row])).values(),
      ].sort(
        (a, b) =>
          Date.parse(a.created_at) - Date.parse(b.created_at) || a.id - b.id,
      ),
    );
  }, []);
  useLayoutEffect(() => {
    const el = list.current;
    if (!el) return;
    if (anchor.current) {
      el.scrollTop +=
        anchor.current.node.getBoundingClientRect().top - anchor.current.top;
      anchor.current = null;
    } else if (scrollBottom.current) {
      el.scrollTop = el.scrollHeight;
      setUnseen(false);
    }
    scrollBottom.current = false;
  }, [rows]);

  useEffect(() => {
    if (blocked) return;
    let active: AbortController | undefined;
    let timer: ReturnType<typeof setTimeout>;
    let closed = false;
    async function poll() {
      if (active || closed || document.hidden) return;
      const controller = new AbortController();
      active = controller;
      try {
        const api = await chatApi();
        for (;;) {
          const afterId = cursor.current;
          const page = await api.getChatMessages(dialog.id, {
            afterId,
            signal: controller.signal,
          });
          if (controller.signal.aborted) return;
          if (afterId === undefined) {
            setBefore(page.has_more ? page.next_before_id : null);
          }
          merge(page.items, true);
          setReady(true);
          setHistoryError("");
          const last = page.items.at(-1)?.id;
          if (last !== undefined) cursor.current = last;
          if (!afterId || !page.has_more || !last || last === afterId) break;
        }
      } catch (error) {
        if (!controller.signal.aborted) setHistoryError(explain(error));
      } finally {
        if (active === controller) active = undefined;
        if (!closed && !document.hidden && !controller.signal.aborted)
          timer = setTimeout(poll, 4000);
      }
    }
    function visibility() {
      clearTimeout(timer);
      if (document.hidden) {
        active?.abort();
        active = undefined;
      } else void poll();
    }
    void poll();
    document.addEventListener("visibilitychange", visibility);
    return () => {
      closed = true;
      clearTimeout(timer);
      active?.abort();
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [dialog.id, blocked, revision, explain, merge]);

  useEffect(() => {
    const el = list.current;
    if (!el || !ready || blocked) return;
    const controller = new AbortController();
    let busy = false;
    let timer: ReturnType<typeof setTimeout>;
    function schedule() {
      clearTimeout(timer);
      timer = setTimeout(check, 120);
    }
    async function check() {
      if (document.hidden || busy || controller.signal.aborted || !el) return;
      const bounds = el.getBoundingClientRect();
      let id = 0;
      for (const node of el.querySelectorAll<HTMLElement>("[data-unread]")) {
        const rect = node.getBoundingClientRect();
        if (rect.bottom > bounds.top && rect.top < bounds.bottom)
          id = Number(node.dataset.unread);
      }
      if (
        !id ||
        rows.findIndex((row) => row.id === id) <=
          rows.findIndex((row) => row.id === readThrough.current)
      )
        return;
      busy = true;
      try {
        const api = await chatApi();
        if (document.hidden || controller.signal.aborted) return;
        await api.markChatRead(dialog.id, id, controller.signal);
        if (!controller.signal.aborted) {
          readThrough.current = id;
          setConfirmed(id);
          setReadError("");
          schedule();
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setReadError(explain(error));
          timer = setTimeout(check, 4000);
        }
      } finally {
        busy = false;
      }
    }
    const observer = new ResizeObserver(schedule);
    observer.observe(el);
    schedule();
    el.addEventListener("scroll", schedule);
    document.addEventListener("visibilitychange", schedule);
    return () => {
      controller.abort();
      observer.disconnect();
      clearTimeout(timer);
      el.removeEventListener("scroll", schedule);
      document.removeEventListener("visibilitychange", schedule);
    };
  }, [rows, ready, blocked, dialog.id, explain, revision]);

  async function older() {
    const signal = lifetime.current!.signal;
    if (!before || olderLock.current) return;
    olderLock.current = true;
    setOlderBusy(true);
    try {
      const page = await (
        await chatApi()
      ).getChatMessages(dialog.id, { beforeId: before, signal });
      if (signal.aborted) return;
      const el = list.current;
      if (!el) return;
      const node = Array.from(el.querySelectorAll(".bubble")).find(
        (node) =>
          node.getBoundingClientRect().bottom > el.getBoundingClientRect().top,
      );
      if (node && page.items.length)
        anchor.current = { node, top: node.getBoundingClientRect().top };
      merge(page.items, false);
      setBefore(page.has_more ? page.next_before_id : null);
      setOlderError("");
    } catch (error) {
      if (!signal.aborted) setOlderError(explain(error));
    } finally {
      olderLock.current = false;
      if (!signal.aborted) setOlderBusy(false);
    }
  }
  const tooLong = Array.from(body).length > 2000;
  async function send() {
    if (
      !ready ||
      blocked ||
      inactive ||
      sendLock.current ||
      !body.trim() ||
      tooLong
    )
      return;
    const signal = lifetime.current!.signal;
    const data = pending.current ?? {
      client_message_id: crypto.randomUUID(),
      body,
    };
    pending.current = data;
    sendLock.current = true;
    setSending(true);
    setSendError("");
    try {
      const row = await (
        await chatApi()
      ).sendChatMessage(dialog.id, data, signal);
      if (signal.aborted) return;
      merge([row], true);
      pending.current = null;
      setBody("");
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiError && error.code === "CLIENT_MESSAGE_CONFLICT")
        pending.current = null;
      setSendError(explain(error));
    } finally {
      sendLock.current = false;
      if (!signal.aborted) setSending(false);
    }
  }
  function reload() {
    cursor.current = undefined;
    setOlderError("");
    setReadError("");
    refresh((n) => n + 1);
  }
  return (
    <main className="home detail conversation" ref={screen}>
      <button className="back-link" onClick={onBack}>
        <ArrowLeft size={18} />
        Назад
      </button>
      <header>
        <h1>{dialog.title}</h1>
        <p>Диалог по взаимному мэтчу</p>
      </header>
      {blocked ? (
        <p role="alert">{blocked}</p>
      ) : (
        <>
          {(historyError || readError || olderError) && (
            <div role="alert">
              {historyError || readError || olderError}
              <button className="secondary" onClick={reload}>
                Перезагрузить историю
              </button>
            </div>
          )}
          <div
            className="chat-history"
            ref={list}
            aria-label="История сообщений"
            onScroll={(e) => {
              if (nearBottom(e.currentTarget)) setUnseen(false);
            }}
          >
            {before && (
              <button
                className="secondary"
                disabled={olderBusy}
                onClick={older}
              >
                Загрузить предыдущие
              </button>
            )}
            {!ready && !historyError && <p role="status">Загрузка…</p>}
            {ready && !rows.length && <p>Начните общение</p>}
            {rows.map((row) => (
              <Fragment key={row.id}>
                {row.id === firstUnread?.id && (
                  <div className="unread-divider">Новые сообщения</div>
                )}
                <article
                  className={"bubble" + (row.is_mine ? " mine" : "")}
                  data-unread={
                    !row.is_mine && !row.read_at ? row.id : undefined
                  }
                >
                  <p>{row.body}</p>
                  <time dateTime={row.created_at}>
                    {new Date(row.created_at).toLocaleTimeString("ru-RU", {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </time>
                </article>
              </Fragment>
            ))}
          </div>
          {unseen && (
            <button
              className="secondary"
              onClick={() => {
                list.current!.scrollTop = list.current!.scrollHeight;
                setUnseen(false);
              }}
            >
              Новые сообщения
            </button>
          )}
          {inactive ? (
            <p>Переписка недоступна для новых сообщений</p>
          ) : (
            <form
              className="chat-compose"
              onSubmit={(e) => {
                e.preventDefault();
                void send();
              }}
            >
              {(tooLong || sendError) && (
                <p role="alert">
                  {tooLong ? "Максимум 2000 символов" : sendError}
                </p>
              )}
              <textarea
                aria-label="Сообщение"
                placeholder="Сообщение"
                rows={2}
                value={body}
                readOnly={sending}
                onChange={(e) => {
                  pending.current = null;
                  setBody(e.target.value);
                  setSendError("");
                }}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing &&
                    matchMedia("(pointer: fine)").matches
                  ) {
                    e.preventDefault();
                    void send();
                  }
                }}
              />
              <button
                className="primary"
                aria-label={sendError ? "Повторить отправку" : "Отправить"}
                disabled={!ready || sending || tooLong || !body.trim()}
              >
                <Send size={20} />
              </button>
            </form>
          )}
        </>
      )}
    </main>
  );
}
