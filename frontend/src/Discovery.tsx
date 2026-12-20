import { useEffect, useState, type ReactNode } from "react";
import { ArrowLeft } from "lucide-react";
import { ApiError, type Skill } from "./api";
import { isPreview } from "./telegram";

export const modeHint =
  "Выбери режим через Telegram-бота, чтобы открыть поиск.";
export function message(e: unknown) {
  if (e instanceof ApiError) {
    const codes: Record<string, string> = {
      CONSENT_REQUIRED: "Заверши регистрацию в Telegram-боте.",
      CHAT_NOT_FOUND: "Диалог недоступен",
      MESSAGE_NOT_FOUND: "Сообщение недоступно. Перезагрузи историю.",
      CHAT_NOT_ACTIVE: "Переписка недоступна для новых сообщений",
      CLIENT_MESSAGE_CONFLICT: "Не удалось подтвердить отправку. Проверь текст и повтори.",
      FEED_MODE_REQUIRED: modeHint,
      SWIPE_MODE_REQUIRED: modeHint,
      SELF_MATCH_NOT_ALLOWED: "Эта карточка недоступна.",
      SWIPE_ACCESS_DENIED: "Нет доступа к этой карточке.",
      EXPERT_NOT_AVAILABLE: "Эксперт больше недоступен.",
      PROJECT_NOT_FOUND: "Проект больше недоступен.",
      PROJECT_NOT_ACTIVE: "Проект больше не активен.",
      SWIPE_ALREADY_EXISTS: "Решение уже сохранено.",
    };
    if (Object.hasOwn(codes, e.code)) return codes[e.code];
    if (e.status === 422)
      return "Не удалось выполнить запрос с такими параметрами.";
  }
  return "Не удалось связаться с сервисом. Проверь подключение и повтори попытку.";
}

export function Screen({
  title,
  back,
  children,
  subtitle,
  busy = false,
}: {
  title: string;
  back: () => void;
  children: ReactNode;
  subtitle?: string;
  busy?: boolean;
}) {
  return (
    <main className="home detail projects discovery">
      <button className="back-link" disabled={busy} onClick={back}>
        <ArrowLeft size={18} />
        Назад
      </button>
      <header className="intro">
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </header>
      {isPreview && <aside className="notice">Демонстрационный режим</aside>}
      {children}
    </main>
  );
}
export function Tags({
  skills,
  matching = [],
}: {
  skills: Skill[];
  matching?: Skill[];
}) {
  return skills.length ? (
    <ul className="tags">
      {skills.map((s) => (
        <li
          key={s.id}
          className={
            matching.some((m) => m.id === s.id) ? "matched-skill" : undefined
          }
        >
          {s.name}
        </li>
      ))}
    </ul>
  ) : (
    <p>Навыки пока не определены</p>
  );
}

// Mount a fresh list for a different role; retries retain completed pages.
export function usePages<T extends { id: number }>(
  load: (
    offset: number,
    signal: AbortSignal,
  ) => Promise<{ items: T[]; more: boolean; count: number }>,
  expired: () => void,
) {
  const [rows, setRows] = useState<T[]>([]);
  const [offset, setOffset] = useState(0);
  const [next, setNext] = useState(0);
  const [more, setMore] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    const c = new AbortController();
    load(offset, c.signal)
      .then((result) => {
        if (c.signal.aborted) return;
        setRows((prev) => [
          ...new Map([...prev, ...result.items].map((i) => [i.id, i])).values(),
        ]);
        setMore(result.more);
        setNext(offset + result.count);
      })
      .catch((e) => {
        if (!c.signal.aborted) {
          if (e instanceof ApiError && e.status === 401) expired();
          else setError(message(e));
        }
      })
      .finally(() => {
        if (!c.signal.aborted) setBusy(false);
      });
    return () => c.abort();
  }, [offset, attempt, load, expired]);
  return {
    rows,
    more,
    busy,
    error,
    advance: () => {
      setBusy(true);
      setOffset(next);
    },
    retry: () => {
      setError("");
      setBusy(true);
      setAttempt((n) => n + 1);
    },
  };
}
export function PageActions({
  page,
}: {
  page: {
    busy: boolean;
    error: string;
    more: boolean;
    retry: () => void;
    advance: () => void;
  };
}) {
  if (page.busy) return <p role="status">Загрузка…</p>;
  if (page.error)
    return (
      <section className="panel">
        <p role="alert">{page.error}</p>
        <button className="secondary" onClick={page.retry}>
          Повторить
        </button>
      </section>
    );
  return page.more ? (
    <button className="secondary" onClick={page.advance}>
      Показать ещё
    </button>
  ) : null;
}
