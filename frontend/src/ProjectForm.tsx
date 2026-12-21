import { useState, type FormEvent } from "react";
import type { Project, ProjectStatus, ProjectUpdate } from "./api";

export const statusLabels = {
  active: "Активен",
  draft: "Черновик",
  paused: "Приостановлен",
  closed: "Закрыт",
};

export function ProjectForm({
  project,
  busy,
  onSave,
}: {
  project?: Project;
  busy: boolean;
  onSave: (data: ProjectUpdate) => void;
}) {
  const [title, setTitle] = useState(project?.title ?? "");
  const [description, setDescription] = useState(project?.description ?? "");
  const [status, setStatus] = useState<ProjectStatus>(
    project?.status ?? "active",
  );
  const [consent, setConsent] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const statuses: ProjectStatus[] = project
    ? ["active", "draft", "paused", "closed"]
    : ["active", "draft"];
  const titleError = !title.trim()
    ? "Введи название проекта."
    : title.trim().length > 120
      ? "Максимум 120 символов."
      : "";
  const descriptionError = !description.trim()
    ? "Введи описание проекта."
    : description.trim().length > 10000
      ? "Максимум 10 000 символов."
      : "";
  const consentError = consent
    ? ""
    : "Подтверди согласие на передачу описания проекта в LLM.";

  function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    if (
      !busy &&
      !titleError &&
      !descriptionError &&
      !consentError &&
      statuses.includes(status)
    )
      onSave({ title: title.trim(), description: description.trim(), status });
  }
  return (
    <form className="panel project-form" onSubmit={submit} noValidate>
      <div>
        <label htmlFor="project-title">Название проекта</label>
        <input
          id="project-title"
          required
          maxLength={120}
          value={title}
          disabled={busy}
          placeholder="Например, Платформа для онлайн-обучения"
          onChange={(e) => setTitle(e.target.value)}
          aria-invalid={submitted && !!titleError}
          aria-describedby={submitted && titleError ? "title-error" : undefined}
        />
        {submitted && titleError && (
          <p id="title-error" role="alert">
            {titleError}
          </p>
        )}
      </div>
      <div>
        <label htmlFor="project-description">Описание проекта</label>
        <textarea
          id="project-description"
          required
          maxLength={10000}
          rows={7}
          value={description}
          disabled={busy}
          placeholder="Расскажи, какую проблему решает проект, что планируешь создать и какие специалисты или технологии нужны"
          onChange={(e) => setDescription(e.target.value)}
          aria-invalid={submitted && !!descriptionError}
          aria-describedby={
            submitted && descriptionError
              ? "description-error description-hint"
              : "description-hint"
          }
        />
        <p id="description-hint">
          Укажи необходимые технологии и навыки. SkillSwipe автоматически
          определит их из описания.
        </p>
        {submitted && descriptionError && (
          <p id="description-error" role="alert">
            {descriptionError}
          </p>
        )}
      </div>
      <div>
        <label htmlFor="project-status">Статус</label>
        <select
          id="project-status"
          value={status}
          disabled={busy}
          onChange={(e) => setStatus(e.target.value as ProjectStatus)}
        >
          {statuses.map((value) => (
            <option key={value} value={value}>
              {statusLabels[value]}
            </option>
          ))}
        </select>
      </div>
      <div className="consent-field">
        <div className="consent-row">
          <input
            id="project-llm-consent"
            type="checkbox"
            checked={consent}
            disabled={busy}
            onChange={(e) => setConsent(e.target.checked)}
            aria-invalid={submitted && !!consentError}
            aria-describedby={
              submitted && consentError
                ? "consent-error consent-hint"
                : "consent-hint"
            }
          />
          <label htmlFor="project-llm-consent">
            Я разрешаю передать текст проекта в LLM для извлечения навыков.
          </label>
        </div>
        <p id="consent-hint">
          Без согласия сохранить проект нельзя. Навыки определяются
          автоматически; если описание не меняется, LLM не вызывается.
        </p>
        {submitted && consentError && (
          <p id="consent-error" role="alert">
            {consentError}
          </p>
        )}
      </div>
      <button className="primary" disabled={busy}>
        {project
          ? busy
            ? "Сохраняем изменения…"
            : "Сохранить изменения"
          : busy
            ? "Создаём проект…"
            : "Создать проект"}
      </button>
    </form>
  );
}
