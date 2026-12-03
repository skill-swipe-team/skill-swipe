import { useEffect, useState } from "react";
import {
  AlertCircle,
  Blocks,
  Braces,
  BriefcaseBusiness,
  Compass,
  FileText,
  Fingerprint,
  Layers,
  LockKeyhole,
  Send,
  Sparkles,
  UserRound,
} from "lucide-react";
import { ApiError, authenticate, type User } from "./api";
import { botUrl, isPreview, telegram } from "./telegram";

type State =
  | { page: "loading" | "registration" }
  | { page: "home"; user: User }
  | { page: "error"; message: string; reopen: boolean };
const developer: User = {
  id: 0,
  telegram_id: 0,
  username: "developer",
  active_mode: "expert",
};

function Mark() {
  return (
    <span aria-hidden="true" className="mark">
      <Layers size={22} strokeWidth={2.2} />
    </span>
  );
}

function Home({ user }: { user: User }) {
  const owner = user.active_mode === "owner";
  const mode = owner
    ? "Ищу экспертов"
    : user.active_mode === "expert"
      ? "Ищу проект"
      : "Режим не выбран";
  const sections = [
    {
      Icon: FileText,
      name: "Моё резюме",
      note: "Загрузка и обработка резюме",
      tint: "violet",
    },
    {
      Icon: Blocks,
      name: "Мои навыки",
      note: "Навыки из твоего резюме",
      tint: "mint",
    },
    {
      Icon: Compass,
      name: owner ? "Поиск экспертов" : "Поиск проектов",
      note: owner ? "Подбор экспертов для команды" : "Подбор подходящих команд",
      tint: "apricot",
    },
  ];
  return (
    <main className="home">
      <header className="bar">
        <span className="brand">
          <Mark />
          SkillSwipe
        </span>
        <span className="avatar" aria-label="Профиль">
          <UserRound size={20} />
        </span>
      </header>
      <section className="intro">
        <p>Добро пожаловать в SkillSwipe</p>
        <h1>
          Привет
          {user.username && (
            <>
              , <span>@{user.username}</span>
            </>
          )}
          ! <small>👋</small>
        </h1>
      </section>
      <section className="mode">
        <div className="mode-copy">
          <span className="mode-icon">
            <BriefcaseBusiness size={19} />
          </span>
          <p>Твой текущий режим</p>
          <h2>{mode}</h2>
        </div>
        <div className="art" aria-hidden="true">
          <i />
          <i />
          <i />
          <div className="card back" />
          <div className="card front">
            <Sparkles size={26} />
            <b />
            <b />
          </div>
        </div>
      </section>
      <section className="sections">
        <div className="section-head">
          <h2>Мои разделы</h2>
          <span>
            <LockKeyhole size={13} />В разработке
          </span>
        </div>
        <ul>
          {sections.map(({ Icon, name, note, tint }) => (
            <li key={name}>
              <span className={"tile-icon " + tint}>
                <Icon size={24} />
              </span>
              <div>
                <h3>{name}</h3>
                <p>{note}</p>
              </div>
              <LockKeyhole
                className="lock"
                size={15}
                aria-label="В разработке"
              />
            </li>
          ))}
        </ul>
      </section>
      {isPreview && (
        <aside className="dev">
          <Braces size={21} />
          <div>
            <strong>Режим разработки</strong>
            <p>Локальный предпросмотр без подключения к Telegram.</p>
          </div>
        </aside>
      )}
    </main>
  );
}

function BotLink({ label }: { label: string }) {
  const url = botUrl;
  return url ? (
    <a
      className="primary"
      href={url}
      onClick={(event) => {
        const app = window.Telegram?.WebApp;
        if (app) {
          event.preventDefault();
          app.openTelegramLink(url);
        }
      }}
    >
      <Send size={17} />
      {label}
    </a>
  ) : (
    <p>Открой Mini App из чата с ботом SkillSwipe.</p>
  );
}

export function App() {
  const [attempt, retry] = useState(0);
  const [state, set] = useState<State>(
    isPreview ? { page: "home", user: developer } : { page: "loading" },
  );
  useEffect(() => {
    if (isPreview) return;
    const controller = new AbortController();
    let active = true;
    let cleanup = () => {};
    const timeout = setTimeout(() => controller.abort(), 20000);
    async function login() {
      set({ page: "loading" });
      try {
        const app = await telegram();
        if (!active) return;
        const theme = () => {
          document.documentElement.dataset.theme = app.colorScheme;
        };
        theme();
        app.onEvent("themeChanged", theme);
        cleanup = () => app.offEvent("themeChanged", theme);
        app.ready();
        app.expand();
        if (!app.initData) throw new ApiError(401, "NO_INIT_DATA");
        const user = await authenticate(app.initData, controller.signal);
        if (active) set({ page: "home", user });
      } catch (err) {
        if (!active) return;
        if (
          err instanceof ApiError &&
          err.status === 403 &&
          ["REGISTRATION_REQUIRED", "CONSENT_REQUIRED"].includes(err.code)
        ) {
          set({ page: "registration" });
        } else {
          const reopen =
            !window.Telegram?.WebApp?.initData ||
            (err instanceof ApiError && err.status === 401);
          set({
            page: "error",
            reopen,
            message: reopen
              ? "Открой приложение заново из Telegram, чтобы обновить данные входа."
              : "Не удалось связаться с сервисом. Проверь подключение и попробуй ещё раз.",
          });
        }
      } finally {
        clearTimeout(timeout);
      }
    }
    void login();
    return () => {
      active = false;
      controller.abort();
      clearTimeout(timeout);
      cleanup();
    };
  }, [attempt]);
  if (state.page === "home") return <Home user={state.user} />;
  if (state.page === "loading")
    return (
      <main className="status" role="status">
        <Mark />
        <h1>SkillSwipe</h1>
        <p>Найди своих людей</p>
        <div className="progress" />
        <span>Подключаемся к Telegram…</span>
      </main>
    );
  const registration = state.page === "registration";
  return (
    <main className="status">
      <div className="large-icon">
        {registration ? <Fingerprint /> : <AlertCircle />}
      </div>
      <h1>{registration ? "Заверши регистрацию" : "Не удалось войти"}</h1>
      <p>
        {state.page === "error"
          ? state.message
          : "Чтобы пользоваться SkillSwipe, заверши регистрацию в нашем Telegram-боте и прими согласие на обработку данных."}
      </p>
      {registration && <BotLink label="Открыть Telegram-бота" />}
      <button
        className={registration ? "secondary" : "primary"}
        onClick={() => retry((n) => n + 1)}
      >
        {registration ? "Повторить вход" : "Повторить попытку"}
      </button>
      {state.page === "error" && state.reopen && (
        <BotLink label="Открыть через Telegram" />
      )}
    </main>
  );
}
