import { useCallback, useEffect, useRef, useState } from "react";
import { Heart, X } from "lucide-react";
import {
  ApiError,
  getFeed,
  getMyProjects,
  swipeExpert,
  swipeProject,
  type Direction,
  type Project,
  type RecommendedExpert,
  type RecommendedProject,
  type User,
} from "./api";
import {
  PageActions,
  Screen,
  Tags,
  message,
  modeHint,
  usePages,
} from "./Discovery";
import { demoProjects } from "./ProjectWorkspace";
import { isPreview } from "./telegram";

type Card = RecommendedExpert | RecommendedProject;
type Props = {
  user: User;
  onBack: () => void;
  onProjects: () => void;
  onMatches: () => void;
  onExpired: () => void;
};
function Picker({
  select,
  onProjects,
  onExpired,
}: {
  select: (p: Project) => void;
  onProjects: () => void;
  onExpired: () => void;
}) {
  const load = useCallback(async (offset: number, signal: AbortSignal) => {
    const data = isPreview
      ? demoProjects.slice(offset, offset + 20)
      : (await getMyProjects(20, offset, signal)).projects;
    return {
      items: data.filter((p) => p.status === "active"),
      count: data.length,
      more: data.length === 20,
    };
  }, []);
  const page = usePages(load, onExpired);
  return (
    <>
      {page.rows.map((p) => (
        <article className="panel" key={p.id}>
          <h2>{p.title}</h2>
          <p className="project-excerpt">{p.description}</p>
          <Tags skills={p.skills} />
          <button className="primary" onClick={() => select(p)}>
            Найти экспертов
          </button>
        </article>
      ))}
      {!page.rows.length && !page.error && !page.busy && !page.more && (
        <section className="panel">
          <h2>Нет активных проектов</h2>
          <p>
            Создай проект или активируй существующий, чтобы искать экспертов
          </p>
          <button className="secondary" onClick={onProjects}>
            Мои проекты
          </button>
        </section>
      )}
      <PageActions page={page} />
    </>
  );
}

function Deck({
  project,
  back,
  onMatches,
  onExpired,
  unavailable,
}: {
  project?: Project;
  back: () => void;
  onMatches: () => void;
  onExpired: () => void;
  unavailable: (msg: string) => void;
}) {
  const [queue, setQueue] = useState<Card[]>([]);
  const [attempt, reload] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [notice, setNotice] = useState("");
  const mutation = useRef<AbortController | null>(null);
  const processed = useRef(new Set<number>());
  const start = useRef<{ x: number; y: number } | null>(null);
  const key = (card: Card) =>
    "project" in card ? card.project.id : card.expert.id;
  const refresh = () => {
    setLoading(true);
    setError("");
    reload((n) => n + 1);
  };
  useEffect(() => () => mutation.current?.abort(), []);
  useEffect(() => {
    const controller = new AbortController();
    async function read() {
      try {
        const items =
          import.meta.env.DEV && isPreview
            ? (await import("./discoveryPreview")).feed(project)
            : (await getFeed(project?.id, 20, 0, controller.signal)).items;
        if (!controller.signal.aborted)
          setQueue([
            ...new Map(
              items
                .filter((i) => !processed.current.has(key(i)))
                .map((i) => [key(i), i]),
            ).values(),
          ]);
      } catch (e) {
        if (controller.signal.aborted) return;
        if (e instanceof ApiError && e.status === 401) onExpired();
        else if (
          project &&
          e instanceof ApiError &&
          ["PROJECT_NOT_FOUND", "PROJECT_NOT_ACTIVE"].includes(e.code)
        )
          unavailable(message(e));
        else setError(message(e));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void read();
    return () => controller.abort();
  }, [project, attempt, onExpired, unavailable]);
  const card = queue[0];
  async function vote(direction: Direction) {
    if (!card || mutation.current || loading || notice) return;
    const c = new AbortController();
    mutation.current = c;
    setSending(true);
    setError("");
    try {
      const result =
        import.meta.env.DEV && isPreview
          ? (await import("./discoveryPreview")).vote(card, direction, project)
          : "project" in card
            ? await swipeProject(card.project.id, direction, c.signal)
            : await swipeExpert(
                project!.id,
                card.expert.id,
                direction,
                c.signal,
              );
      if (c.signal.aborted) return;
      processed.current.add(key(card));
      setQueue(queue.slice(1));
      if (result.matched)
        setNotice(
          project?.title ?? ("project" in card ? card.project.title : "Проект"),
        );
      else if (queue.length === 1) refresh();
    } catch (e) {
      if (c.signal.aborted) return;
      if (e instanceof ApiError && e.status === 401) onExpired();
      else setError(message(e));
    } finally {
      mutation.current = null;
      if (!c.signal.aborted) setSending(false);
    }
  }
  return (
    <Screen
      title={project ? "Поиск экспертов" : "Поиск проектов"}
      back={back}
      busy={sending}
      subtitle={project && "Ищем экспертов для проекта «" + project.title + "»"}
    >
      {project && (
        <button className="secondary" disabled={sending} onClick={back}>
          Сменить проект
        </button>
      )}
      {notice ? (
        <section className="panel match-notice" role="status">
          <Heart />
          <h2>У вас мэтч!</h2>
          <p>Вы оба заинтересованы в сотрудничестве</p>
          <strong>{notice}</strong>
          <button
            className="primary"
            onClick={() => {
              setNotice("");
              if (!queue.length) refresh();
            }}
          >
            Продолжить поиск
          </button>
          <button className="secondary" onClick={onMatches}>
            Мои мэтчи
          </button>
        </section>
      ) : (
        <>
          {error && (
            <section className="panel">
              <p role="alert">{error}</p>
              <button className="secondary" onClick={refresh}>
                Обновить ленту
              </button>
            </section>
          )}
          {loading ? (
            <p role="status">Загружаем рекомендации…</p>
          ) : card ? (
            <>
              <article
                className="panel recommendation"
                onPointerDown={(e) => {
                  if (e.isPrimary && e.button === 0)
                    start.current = { x: e.clientX, y: e.clientY };
                }}
                onPointerCancel={() => {
                  start.current = null;
                }}
                onPointerUp={(e) => {
                  const origin = start.current;
                  start.current = null;
                  if (!origin || !e.isPrimary) return;
                  const dx = e.clientX - origin.x,
                    dy = e.clientY - origin.y;
                  if (Math.abs(dx) > 80 && Math.abs(dy) < 30)
                    void vote(dx > 0 ? "right" : "left");
                }}
              >
                <h2>{"project" in card ? card.project.title : "Эксперт"}</h2>
                {"project" in card && (
                  <p className="project-description">
                    {card.project.description}
                  </p>
                )}
                <h3>
                  {"project" in card ? "Требуемые навыки" : "Навыки эксперта"}
                </h3>
                <Tags
                  skills={
                    "project" in card ? card.project.skills : card.expert.skills
                  }
                  matching={card.matching_skills}
                />
                {card.required_count > 0 ? (
                  <>
                    <p>
                      Совпало {card.matched_count} из {card.required_count}{" "}
                      навыков
                    </p>
                    <strong>
                      Соответствие: {Math.round(card.score * 100)}%
                    </strong>
                  </>
                ) : (
                  <p>Недостаточно данных для оценки соответствия</p>
                )}
              </article>
              <div className="vote-actions">
                <button
                  className="secondary"
                  disabled={sending}
                  onClick={() => void vote("left")}
                >
                  <X />
                  Пропустить
                </button>
                <button
                  className="primary"
                  disabled={sending}
                  onClick={() => void vote("right")}
                >
                  <Heart />
                  Нравится
                </button>
              </div>
              {sending && <p role="status">Отправляем решение…</p>}
            </>
          ) : (
            !error && (
              <section className="panel">
                <h2>Рекомендации закончились</h2>
                <button className="secondary" onClick={refresh}>
                  Обновить ленту
                </button>
              </section>
            )
          )}
        </>
      )}
    </Screen>
  );
}

export function FeedWorkspace({
  user,
  onBack,
  onProjects,
  onMatches,
  onExpired,
}: Props) {
  const [project, select] = useState<Project>();
  const [warning, setWarning] = useState("");
  const unavailable = useCallback((msg: string) => {
    select(undefined);
    setWarning(msg);
  }, []);
  if (!user.active_mode)
    return (
      <Screen title="Поиск" back={onBack}>
        <p className="panel">{modeHint}</p>
      </Screen>
    );
  if (user.active_mode === "owner" && !project)
    return (
      <Screen
        title="Выбери проект"
        subtitle="Для какого проекта ты хочешь найти специалистов?"
        back={onBack}
      >
        {warning && <p role="alert">{warning}</p>}
        <Picker
          select={(p) => {
            select(p);
            setWarning("");
          }}
          onProjects={onProjects}
          onExpired={onExpired}
        />
      </Screen>
    );
  return (
    <Deck
      key={project?.id ?? "expert"}
      project={project}
      back={project ? () => select(undefined) : onBack}
      unavailable={unavailable}
      onMatches={onMatches}
      onExpired={onExpired}
    />
  );
}
