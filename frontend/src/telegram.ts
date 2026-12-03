interface TelegramApp {
  initData: string;
  colorScheme: "dark" | "light";
  ready(): void;
  expand(): void;
  openTelegramLink(url: string): void;
  onEvent(event: "themeChanged", handler: () => void): void;
  offEvent(event: "themeChanged", handler: () => void): void;
}

declare global {
  interface Window {
    Telegram?: { WebApp?: TelegramApp };
  }
}

const launch = new URLSearchParams(location.hash.slice(1));
export const isPreview =
  import.meta.env.DEV &&
  !window.Telegram?.WebApp?.initData &&
  !Array.from(launch.keys()).some((key) => key.startsWith("tgWebApp"));
export const botUrl: string | undefined = import.meta.env.VITE_BOT_URL;
let loading: Promise<TelegramApp> | undefined;

export async function telegram(): Promise<TelegramApp> {
  if (window.Telegram?.WebApp) return window.Telegram.WebApp;
  if (!loading)
    loading = new Promise<TelegramApp>((resolve, reject) => {
      const script = document.createElement("script");
      const fail = () => {
        clearTimeout(timer);
        script.remove();
        loading = undefined;
        reject(new Error("Telegram SDK unavailable"));
      };
      const timer = setTimeout(fail, 12000);
      script.src = "https://telegram.org/js/telegram-web-app.js";
      script.onload = () => {
        clearTimeout(timer);
        if (window.Telegram?.WebApp) resolve(window.Telegram.WebApp);
        else fail();
      };
      script.onerror = fail;
      document.head.appendChild(script);
    });
  return loading;
}
