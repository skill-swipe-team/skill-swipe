import { useEffect, useRef, useState } from "react";
import { ArrowLeft } from "lucide-react";
import {
  ApiError,
  createProject,
  getMyProjects,
  getProject,
  updateProject,
  type Project,
  type ProjectUpdate,
  type User,
} from "./api";
import { ProjectForm, statusLabels } from "./ProjectForm";
import { isPreview } from "./telegram";

type Screen =
  | { page: "list"; offset: number }
  | { page: "load"; id: number }
  | { page: "detail"; project: Project; message?: string }
  | { page: "form"; project?: Project };

const pageSize = 20;
// Dev preview keeps edits across visits to Home for the lifetime of the tab.
export const demoProjects: Project[] =
  isPreview && new URLSearchParams(location.search).get("demo") !== "empty"
    ? [
        {
          id: 1,
          owner_id: 0,
          title: "Единый шлюз интеграции заказов",
          description:
            "Объединяем магазин и складскую систему. Для обмена событиями используем Kafka и REST API.",
          status: "active",
          created_at: "2026-12-17T12:00:00Z",
          skills: [
            { id: 1, name: "Kafka", weight: null },
            { id: 2, name: "REST API", weight: null },
          ],
        },
      ]
    : [];

function errorText(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 404) return "Проект не найден или недоступен.";
    if (error.code === "OWNER_MODE_REQUIRED")
      return "Для изменений переключись в режим владельца через Telegram-бота.";
    if (error.code === "LLM_PROCESSING_CONSENT_REQUIRED")
      return "Нужно подтвердить согласие на обработку описания проекта с помощью LLM.";
    if (error.status === 429)
      return "На сегодня лимит извлечения навыков исчерпан. Попробуй завтра.";
    if (error.status === 403) return "Нет доступа к этому проекту.";
    if (error.status === 409)
      return "Справочник навыков обновился. Попробуй сохранить ещё раз.";
    if (error.status === 422)
      return "Проверь название, описание и статус проекта.";
  }
  return "Не удалось выполнить запрос. Проверь подключение и попробуй ещё раз.";
}

function Skills({ project }: { project: Project }) {
  return project.skills.length ? (
    <ul className="tags">
      {project.skills.map((skill) => (
        <li key={skill.id}>{skill.name}</li>
      ))}
    </ul>
  ) : (
    <p>Навыки пока не определены</p>
  );
}

function Metadata({ project }: { project: Project }) {
  return (
    <div className="project-meta">
      <span>{statusLabels[project.status]}</span>
      <time dateTime={project.created_at}>
        {new Date(project.created_at).toLocaleDateString("ru-RU", {
          day: "numeric",
          month: "long",
          year: "numeric",
        })}
      </time>
    </div>
  );
}

export function ProjectWorkspace({
  user,
  onBack,
  onExpired,
}: {
  user: User;
  onBack: () => void;
  onExpired: () => void;
}) {
  const owner = user.active_mode === "owner";
  const [screen, setScreen] = useState<Screen>({ page: "list", offset: 0 });
  const [rows, setRows] = useState<Project[]>([]);
  const [more, setMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const mutation = useRef<AbortController | null>(null);
  useEffect(() => () => mutation.current?.abort(), []);

  function navigate(next: Screen) {
    setError("");
    setLoading(next.page === "list" || next.page === "load");
    if (next.page === "list" && next.offset === 0) setRows([]);
    setScreen(next);
  }
  useEffect(() => {
    if (screen.page !== "list" && screen.page !== "load") return;
    const controller = new AbortController();
    const { signal } = controller;
    async function read() {
      try {
        if (screen.page === "list") {
          const batch = isPreview
            ? demoProjects.slice(screen.offset, screen.offset + pageSize)
            : (await getMyProjects(pageSize, screen.offset, signal)).projects;
          if (signal.aborted) return;
          setRows((previous) => [
            ...new Map([...previous, ...batch].map((p) => [p.id, p])).values(),
          ]);
          setMore(batch.length === pageSize);
        } else if (screen.page === "load") {
          const project = isPreview
            ? demoProjects.find((p) => p.id === screen.id)
            : await getProject(screen.id, signal);
          if (!project) throw new ApiError(404, "PROJECT_NOT_FOUND");
          if (!signal.aborted) setScreen({ page: "detail", project });
        }
      } catch (e) {
        if (signal.aborted) return;
        if (e instanceof ApiError && e.status === 401) onExpired();
        else setError(errorText(e));
      } finally {
        if (!signal.aborted) setLoading(false);
      }
    }
    void read();
    return () => controller.abort();
  }, [screen, onExpired]);

  async function save(data: ProjectUpdate) {
    if (!owner || screen.page !== "form" || mutation.current) return;
    const original = screen.project;
    const controller = new AbortController();
    mutation.current = controller;
    setSaving(true);
    setError("");
    try {
      let project: Project;
      if (isPreview) {
        project = original
          ? {
              ...original,
              ...data,
              skills:
                original.description === data.description
                  ? original.skills
                  : [],
            }
          : {
              ...data,
              id: (demoProjects[0]?.id ?? 0) + 1,
              owner_id: user.id,
              created_at: new Date().toISOString(),
              skills: [],
            };
        if (original)
          demoProjects[demoProjects.findIndex((p) => p.id === original.id)] =
            project;
        else demoProjects.unshift(project);
      } else if (original) {
        project = await updateProject(original.id, data, controller.signal);
      } else {
        const { status } = data;
        if (status !== "active" && status !== "draft") return;
        project = await createProject({ ...data, status }, controller.signal);
      }
      if (!controller.signal.aborted)
        navigate({
          page: "detail",
          project,
          message: original ? "Изменения сохранены" : "Проект успешно создан",
        });
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof ApiError && e.status === 401) onExpired();
      else setError(errorText(e));
    } finally {
      mutation.current = null;
      if (!controller.signal.aborted) setSaving(false);
    }
  }

  function back() {
    if (screen.page === "list") onBack();
    else if (screen.page === "form" && screen.project)
      navigate({ page: "detail", project: screen.project });
    else navigate({ page: "list", offset: 0 });
  }
  const title =
    screen.page === "form"
      ? screen.project
        ? "Редактирование проекта"
        : "Новый проект"
      : screen.page === "detail"
        ? screen.project.title
        : screen.page === "load"
          ? "Проект"
          : "Мои проекты";
  const create = (
    <button className="primary" onClick={() => navigate({ page: "form" })}>
      Создать проект
    </button>
  );
  return (
    <main className="home detail projects">
      <button className="back-link" disabled={saving} onClick={back}>
        <ArrowLeft size={18} />
        Назад
      </button>
      <header className="intro">
        <h1>{title}</h1>
        {screen.page === "list" && <p>Твои стартап-проекты</p>}
      </header>
      {isPreview && (
        <aside className="notice">
          Демонстрационный режим · данные только в браузере
        </aside>
      )}
      {error && (
        <section className="panel">
          <p className="problem" role="alert">
            {error}
          </p>
          {(screen.page === "list" || screen.page === "load") && (
            <button
              className="secondary"
              onClick={() => navigate({ ...screen })}
            >
              Повторить попытку
            </button>
          )}
        </section>
      )}
      {screen.page === "list" && (
        <>
          {owner && rows.length > 0 && create}
          {!rows.length && !loading && !error && (
            <section className="panel">
              <h2>У тебя пока нет проектов</h2>
              <p>
                {owner
                  ? "Создай свой первый проект, чтобы в дальнейшем находить участников команды"
                  : "Здесь появятся ранее созданные проекты. Чтобы создать проект, переключись в режим владельца через Telegram-бота."}
              </p>
              {owner && create}
            </section>
          )}
          {rows.map((project) => (
            <article className="panel" key={project.id}>
              <Metadata project={project} />
              <h2>{project.title}</h2>
              <p className="project-excerpt">{project.description}</p>
              <Skills project={project} />
              <button
                className="secondary"
                aria-label={`Подробнее: ${project.title}`}
                onClick={() => navigate({ page: "load", id: project.id })}
              >
                Подробнее
              </button>
            </article>
          ))}
          {more && !loading && !error && (
            <button
              className="secondary"
              onClick={() =>
                navigate({ page: "list", offset: screen.offset + pageSize })
              }
            >
              Показать ещё
            </button>
          )}
        </>
      )}
      {loading && (
        <p className="panel" role="status">
          Загружаем {screen.page === "list" ? "проекты" : "проект"}…
        </p>
      )}
      {screen.page === "form" && (
        <ProjectForm project={screen.project} busy={saving} onSave={save} />
      )}
      {screen.page === "detail" && (
        <>
          {screen.message && (
            <p className="notice" role="status">
              {screen.message}
            </p>
          )}
          <section className="panel">
            <Metadata project={screen.project} />
            <h2>Описание</h2>
            <p className="project-description">{screen.project.description}</p>
            <h2>Необходимые навыки</h2>
            <Skills project={screen.project} />
            {owner && screen.project.owner_id === user.id && (
              <button
                className="primary"
                onClick={() =>
                  navigate({ page: "form", project: screen.project })
                }
              >
                Редактировать
              </button>
            )}
          </section>
        </>
      )}
    </main>
  );
}
