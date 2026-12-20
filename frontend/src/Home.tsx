import {
  Blocks,
  Braces,
  BriefcaseBusiness,
  ChevronRight,
  Compass,
  FileText,
  Layers,
  Heart,
  MessageCircle,
  Sparkles,
  UserRound,
} from "lucide-react";
import type { User } from "./api";
import { isPreview } from "./telegram";

export function Mark() {
  return (
    <span aria-hidden="true" className="mark">
      <Layers size={22} strokeWidth={2.2} />
    </span>
  );
}

export function Home({
  user,
  unread,
  open,
}: {
  user: User;
  unread: boolean;
  open: (
    page: "upload" | "skills" | "projects" | "feed" | "matches" | "chats",
  ) => void;
}) {
  const owner = user.active_mode === "owner";
  const mode = owner
    ? "Ищу экспертов"
    : user.active_mode === "expert"
      ? "Ищу проект"
      : "Режим не выбран";
  const sections = [
    {
      Icon: FileText,
      page: "upload" as const,
      name: "Загрузить резюме",
      note: "Загрузи PDF или DOCX, чтобы определить свои навыки",
      tint: "violet",
    },
    {
      Icon: Blocks,
      page: "skills" as const,
      name: "Мои навыки",
      note: "Навыки, найденные в твоём резюме",
      tint: "mint",
    },
    {
      Icon: BriefcaseBusiness,
      page: "projects" as const,
      name: "Мои проекты",
      note: owner
        ? "Создавай проекты и управляй ими"
        : "Просмотр ранее созданных проектов",
      tint: "violet",
    },
    {
      Icon: Compass,
      page: "feed" as const,
      name: owner ? "Поиск экспертов" : "Поиск проектов",
      note: owner ? "Подбор экспертов для команды" : "Подбор подходящих команд",
      tint: "apricot",
    },
    {
      Icon: Heart,
      page: "matches" as const,
      name: "Мои мэтчи",
      note: "Взаимные совпадения с проектами и экспертами",
      tint: "mint",
    },
    {
      Icon: MessageCircle,
      page: "chats" as const,
      name: "Чаты",
      note: "Общайся с участниками взаимных мэтчей",
      tint: "violet",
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
        </div>
        <ul>
          {sections.map(({ Icon, name, note, tint, page }) => (
            <li key={name}>
              <button className="section-link" onClick={() => open(page)}>
                <span className={"tile-icon " + tint}>
                  <Icon size={24} />
                </span>
                <span className="tile-copy">
                  <strong>
                    {name}
                    {page === "chats" && unread && (
                      <span
                        className="home-unread"
                        role="img"
                        aria-label="Есть непрочитанные сообщения"
                      />
                    )}
                  </strong>
                  <span>{note}</span>
                </span>
                <ChevronRight className="lock" size={18} />
              </button>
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
