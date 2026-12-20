import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, Blocks, LoaderCircle } from "lucide-react";
import {
  ApiError,
  extractResume,
  getMySkills,
  type Skill,
  type MatchRole,
  type User,
} from "./api";
import { Home } from "./Home";
import { FeedWorkspace } from "./FeedWorkspace";
import { MatchesWorkspace } from "./MatchesWorkspace";
import { useChatPolling } from "./useChatPolling";
import { chatApi, ChatsWorkspace, type Dialog } from "./ChatsWorkspace";
import { ChatConversation } from "./ChatConversation";
import { ProjectWorkspace } from "./ProjectWorkspace";
import { ResumeUpload } from "./ResumeUpload";
import { isPreview } from "./telegram";
import type { Launch } from "./startup";

type Page =
  | "home"
  | "skills"
  | "upload"
  | "profile"
  | "projects"
  | "feed"
  | "matches"
  | "chats"
  | "conversation";
const params = new URLSearchParams(location.search);
const section = params.get("section");
const demo = isPreview ? params.get("demo") : null;
const demoSkills = ["Python", "PostgreSQL", "Docker", "FastAPI", "Git"].map(
  (name, id) => ({ id, name }),
);

function errorMessage(error: unknown) {
  if (!(error instanceof ApiError))
    return "Не удалось связаться с сервером. Проверь подключение.";
  if (error.status === 413)
    return "Файл слишком большой. Максимальный размер — 5 МБ.";
  if (error.status === 415) return "Поддерживаются только файлы PDF и DOCX.";
  const messages: Record<string, string> = {
    UNREADABLE_RESPONSE:
      "Сервер ответил, но прочитать результат не удалось. Открой приложение заново и проверь «Мои навыки».",
    TEXT_EXTRACTION_FAILED:
      "Не удалось прочитать текст резюме. Попробуй другой файл.",
    TEXT_TOO_LONG: "В резюме слишком много текста для обработки.",
    NO_SKILLS_FOUND:
      "Не удалось найти навыки в резюме. Попробуй другой документ.",
    SKILL_DICTIONARY_CHANGED:
      "Справочник навыков обновился. Попробуй загрузить файл ещё раз.",
  };
  return Object.hasOwn(messages, error.code)
    ? messages[error.code]
    : "Сервис не смог выполнить запрос. Попробуй ещё раз.";
}

export function ResumeWorkspace({
  user,
  launch,
  onExpired,
}: {
  user: User;
  launch?: Launch;
  onExpired: () => void;
}) {
  const [page, setPage] = useState<Page>(
    section === "profile" ||
      section === "feed" ||
      section === "matches" ||
      section === "chats"
      ? section
      : "home",
  );
  const [unread, setUnread] = useState(false);
  const checkUnread = useCallback(async (signal: AbortSignal) => {
    const api = await chatApi();
    const seen = new Set<number>();
    for (let offset = 0; !signal.aborted;) {
      const page = await api.getChats(100, offset, signal);
      if (signal.aborted) return;
      if (page.items.some((chat) => chat.unread_count > 0)) {
        setUnread(true);
        return;
      }
      if (!page.has_more) {
        setUnread(false);
        return;
      }
      const previous = seen.size;
      page.items.forEach((chat) => seen.add(chat.match_id));
      if (previous === seen.size) return;
      offset += page.items.length;
    }
  }, []);
  useChatPolling(page === "home", checkUnread, onExpired);
  const [skills, setSkills] = useState<Skill[] | null>(null);
  const [role, setRole] = useState<MatchRole>("all");
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [origin, setOrigin] = useState<"chats" | "matches">("chats");
  function openDialog(selected: Dialog, from: typeof origin) {
    setDialog(selected);
    setOrigin(from);
    open("conversation");
  }
  const [attempt, retry] = useState(0);
  const [loadError, setLoadError] = useState("");
  const [uploadError, setUploadError] = useState("");
  const [busy, setBusy] = useState(false);
  const [success, setSuccess] = useState(false);
  const upload = useRef<AbortController | null>(null);
  const demoError = useRef(demo === "error");
  const initialPageReady =
    page !== "profile" &&
    (page === "home" ||
      page === "feed" ||
      page === "matches" ||
      page === "chats" ||
      page === "conversation" ||
      skills !== null);

  useEffect(() => () => upload.current?.abort(), []);
  useEffect(() => {
    if (!launch || !initialPageReady || page === "projects") return;
    // Let the browser paint the initial interactive screen before reporting it.
    let frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => launch.finish(page));
    });
    return () => cancelAnimationFrame(frame);
  }, [launch, page, initialPageReady]);
  useEffect(() => {
    if (
      (page !== "profile" && page !== "skills" && page !== "upload") ||
      skills !== null
    )
      return;
    const controller = new AbortController();
    async function load() {
      try {
        const fetchSkills = async () => {
          if (isPreview) return demo === "empty" ? [] : demoSkills;
          return (await getMySkills(controller.signal)).skills;
        };
        const rows =
          launch && page === "profile"
            ? await launch.measure("skills_ms", fetchSkills)
            : await fetchSkills();
        if (controller.signal.aborted) return;
        setSkills(rows);
        if (page === "profile") setPage(rows.length ? "skills" : "upload");
      } catch (error) {
        if (controller.signal.aborted) return;
        if (page === "profile") launch?.finish("skills_error");
        if (error instanceof ApiError && error.status === 401) onExpired();
        else setLoadError(errorMessage(error));
      }
    }
    void load();
    return () => controller.abort();
  }, [page, skills, attempt, onExpired, launch]);

  function open(next: Page) {
    setLoadError("");
    setUploadError("");
    setSuccess(false);
    setPage(next);
  }

  async function submit(file: File) {
    if (upload.current) return;
    const controller = new AbortController();
    upload.current = controller;
    setBusy(true);
    setUploadError("");
    const attemptId = crypto
      .getRandomValues(new Uint32Array(1))[0]
      .toString(16)
      .padStart(8, "0");
    try {
      let rows: Skill[];
      if (isPreview) {
        await new Promise((resolve) => setTimeout(resolve, 650));
        if (demoError.current) {
          demoError.current = false;
          throw new ApiError(422, "TEXT_EXTRACTION_FAILED");
        }
        rows = demoSkills;
      } else {
        rows = (await extractResume(file, attemptId, controller.signal)).skills;
      }
      if (!controller.signal.aborted) {
        setSkills(rows);
        setSuccess(true);
        setPage("skills");
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) onExpired();
      else
        setUploadError(
          isPreview
            ? errorMessage(error)
            : errorMessage(error) + " Код попытки: " + attemptId,
        );
    } finally {
      upload.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  if (page === "home") return <Home unread={unread} user={user} open={open} />;
  if (page === "chats")
    return (
      <ChatsWorkspace
        onBack={() => open("home")}
        onMatches={() => open("matches")}
        onChat={(chat) => openDialog(chat, "chats")}
        onExpired={onExpired}
      />
    );
  if (page === "conversation" && dialog)
    return (
      <ChatConversation
        key={dialog.id}
        dialog={dialog}
        onBack={() => open(origin)}
        onExpired={onExpired}
      />
    );
  if (page === "feed")
    return (
      <FeedWorkspace
        user={user}
        onBack={() => open("home")}
        onProjects={() => open("projects")}
        onMatches={() => open("matches")}
        onExpired={onExpired}
      />
    );
  if (page === "matches")
    return (
      <MatchesWorkspace
        role={role}
        setRole={setRole}
        onChat={(m) =>
          openDialog(
            { id: m.id, title: m.project.title, status: m.status },
            "matches",
          )
        }
        user={user}
        onBack={() => open("home")}
        onFeed={() => open("feed")}
        onExpired={onExpired}
      />
    );
  if (page === "projects")
    return (
      <ProjectWorkspace
        user={user}
        onBack={() => open("home")}
        onExpired={onExpired}
      />
    );
  const isUpload = page === "upload";
  return (
    <main className="home detail">
      <button
        className="back-link"
        disabled={busy}
        onClick={() => open("home")}
      >
        <ArrowLeft size={18} />
        Назад
      </button>
      <header className="intro">
        <h1>{isUpload ? "Загрузка резюме" : "Мои навыки"}</h1>
        <p>
          {isUpload
            ? "Загрузи своё резюме, и SkillSwipe определит твои профессиональные навыки."
            : "Навыки, определённые из твоего резюме."}
        </p>
      </header>
      {isPreview && (
        <aside className="notice">
          Демонстрационный режим · данные только в браузере
        </aside>
      )}
      {loadError ? (
        <section className="panel">
          <p role="alert">{loadError}</p>
          <button
            className="secondary"
            onClick={() => {
              setLoadError("");
              retry((n) => n + 1);
            }}
          >
            Повторить попытку
          </button>
        </section>
      ) : skills === null ? (
        <div className="panel" role="status">
          <LoaderCircle className="spin" />
          Загружаем навыки…
        </div>
      ) : isUpload ? (
        <ResumeUpload
          hasSkills={skills.length > 0}
          busy={busy}
          error={uploadError}
          clearError={() => setUploadError("")}
          submit={submit}
        />
      ) : (
        <>
          {success && (
            <p className="notice" role="status">
              {isPreview
                ? "Демонстрационная обработка завершена"
                : "Навыки успешно извлечены и сохранены"}
            </p>
          )}
          <section className="panel">
            <span className="tile-icon mint">
              <Blocks />
            </span>
            {skills.length ? (
              <>
                <h2>Найдено навыков: {skills.length}</h2>
                <ul className="tags">
                  {skills.map((s) => (
                    <li key={s.id}>{s.name}</li>
                  ))}
                </ul>
              </>
            ) : (
              <>
                <h2>Пока нет навыков</h2>
                <p>
                  Загрузи резюме, чтобы SkillSwipe определил твои
                  профессиональные навыки.
                </p>
              </>
            )}
            <button
              className={skills.length ? "secondary" : "primary"}
              onClick={() => open("upload")}
            >
              {skills.length ? "Загрузить новое резюме" : "Загрузить резюме"}
            </button>
          </section>
        </>
      )}
    </main>
  );
}
