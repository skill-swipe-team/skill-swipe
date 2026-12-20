import { useCallback } from "react";
import { getMatches, type MatchItem, type MatchRole, type User } from "./api";
import { PageActions, Screen, Tags, modeHint, usePages } from "./Discovery";
import { statusLabels } from "./ProjectForm";
import { isPreview } from "./telegram";

const roles = { all: "Все", expert: "Как эксперт", owner: "Как владелец" };
type Props = {
  user: User;
  onFeed: () => void;
  onBack: () => void;
  onExpired: () => void;
  onChat: (match: MatchItem) => void;
};
function History({
  role,
  user,
  onFeed,
  onExpired,
  onChat,
}: Omit<Props, "onBack"> & { role: MatchRole }) {
  const load = useCallback(
    async (offset: number, signal: AbortSignal) => {
      const data =
        import.meta.env.DEV && isPreview
          ? (await import("./discoveryPreview")).matches(role, offset)
          : await getMatches(role, 20, offset, signal);
      return {
        items: data.items,
        more: data.has_more,
        count: data.items.length,
      };
    },
    [role],
  );
  const page = usePages(load, onExpired);
  return (
    <>
      {page.rows.map((m) => (
        <article className="panel" key={m.id}>
          <div className="project-meta">
            <span>{roles[m.role]}</span>
            <time dateTime={m.created_at}>
              {new Date(m.created_at).toLocaleDateString("ru-RU")}
            </time>
          </div>
          <h2>{m.project.title}</h2>
          <p>{statusLabels[m.project.status]}</p>
          <p className="project-description">{m.project.description}</p>
          <h3>Навыки эксперта</h3>
          <Tags skills={m.expert.skills} />
          <h3>Навыки проекта</h3>
          <Tags skills={m.project.skills} />
          <button className="secondary" onClick={() => onChat(m)}>
            Написать
          </button>
        </article>
      ))}
      {!page.rows.length && !page.error && !page.busy && (
        <section className="panel">
          <h2>Пока нет мэтчей</h2>
          <p>
            Взаимные совпадения появятся здесь, когда вы оба выразите интерес
          </p>
          {user.active_mode ? (
            <button className="primary" onClick={onFeed}>
              Перейти к поиску
            </button>
          ) : (
            <p>{modeHint}</p>
          )}
        </section>
      )}
      <PageActions page={page} />
    </>
  );
}
export function MatchesWorkspace({
  role,
  setRole,
  ...props
}: Props & {
  role: MatchRole;
  setRole: (role: MatchRole) => void;
}) {
  return (
    <Screen
      title="Мои мэтчи"
      subtitle="Здесь собраны ваши взаимные совпадения"
      back={props.onBack}
    >
      <div className="role-filter">
        {(Object.keys(roles) as MatchRole[]).map((r) => (
          <button key={r} aria-pressed={r === role} onClick={() => setRole(r)}>
            {roles[r]}
          </button>
        ))}
      </div>
      <History key={role} role={role} {...props} />
    </Screen>
  );
}
