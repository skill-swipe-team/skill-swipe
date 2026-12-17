import { useEffect, useState } from "react";
import { AlertCircle, Fingerprint, Send } from "lucide-react";
import { Mark } from "./Home";
import { ResumeWorkspace } from "./ResumeWorkspace";
import { ApiError, authenticate, type User } from "./api";
import { botUrl, isPreview, telegram } from "./telegram";
import { startLaunch, type Launch } from "./startup";

type State =
  | { page: "loading" | "registration" }
  | { page: "home"; user: User; launch?: Launch }
  | { page: "error"; message: string; reopen: boolean };
const developer: User = {
  id: 0,
  username: "developer",
  active_mode:
    new URLSearchParams(location.search).get("mode") === "owner"
      ? "owner"
      : "expert",
};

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
      const launch = startLaunch(attempt);
      let stage: "sdk" | "auth" = "sdk";
      try {
        const app = await launch.measure("sdk_wait_ms", telegram);
        if (!active) return;
        const theme = () => {
          document.documentElement.dataset.theme = app.colorScheme;
        };
        theme();
        app.onEvent("themeChanged", theme);
        cleanup = () => app.offEvent("themeChanged", theme);
        app.ready();
        app.expand();
        stage = "auth";
        if (!app.initData) throw new ApiError(401, "NO_INIT_DATA");
        const user = await launch.measure("auth_ms", () =>
          authenticate(app.initData, controller.signal),
        );
        if (active) set({ page: "home", user, launch });
      } catch (err) {
        if (!active) return;
        if (
          err instanceof ApiError &&
          err.status === 403 &&
          ["REGISTRATION_REQUIRED", "CONSENT_REQUIRED"].includes(err.code)
        ) {
          launch.finish("registration");
          set({ page: "registration" });
        } else {
          launch.finish(stage === "sdk" ? "sdk_error" : "auth_error");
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
  if (state.page === "home")
    return (
      <ResumeWorkspace
        user={state.user}
        launch={state.launch}
        onExpired={() =>
          set({
            page: "error",
            message: "Сессия завершилась. Необходимо повторно войти.",
            reopen: true,
          })
        }
      />
    );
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
