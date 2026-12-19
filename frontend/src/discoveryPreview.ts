import type {
  RecommendedExpert,
  RecommendedProject,
  Project,
  MatchItem,
  MatchRole,
  Direction,
} from "./api";
const python = { id: 1, name: "Python" },
  sql = { id: 2, name: "PostgreSQL" };
const projects: RecommendedProject[] = [
  "Школа программирования",
  "Аналитика продаж",
  "Городской обмен",
].map((title, i) => ({
  project: {
    id: 100 + i,
    title,
    description: [
      "Практические курсы по разработке на Python.",
      "Отчёты и прогнозирование спроса.",
      "Обмен вещами между соседями.",
    ][i],
    skills: [[python], [python, sql], []][i],
  },
  score: [1, 0.5, 0][i],
  required_count: [1, 2, 0][i],
  matched_count: i === 2 ? 0 : 1,
  matching_skills: i === 2 ? [] : [python],
}));
const experts: RecommendedExpert[] = [[python, sql], [sql]].map(
  (skills, i) => ({
    expert: { id: 20 + i, skills },
    score: 0,
    matched_count: 0,
    required_count: 0,
    matching_skills: [],
  }),
);
const decided = new Set<string>();
const empty = new URLSearchParams(location.search).get("demo") === "empty";
const history: MatchItem[] = empty
  ? []
  : (["expert", "owner"] as const).map((role, i) => ({
      id: 2 - i,
      role,
      status: "active",
      created_at: "2026-12-18T12:00:00Z",
      project: { ...projects[i].project, status: i ? "closed" : "active" },
      expert: experts[i].expert,
    }));
export function feed(project?: Project) {
  if (empty) return [];
  if (!project)
    return projects.filter((i) => !decided.has("project" + i.project.id));
  return experts
    .filter((i) => !decided.has(project.id + ":" + i.expert.id))
    .map((i) => {
      const matching_skills = i.expert.skills.filter((s) =>
        project.skills.some((p) => p.name === s.name),
      );
      return {
        ...i,
        matching_skills,
        matched_count: matching_skills.length,
        required_count: project.skills.length,
        score: matching_skills.length / (project.skills.length || 1),
      };
    });
}
export function vote(
  card: RecommendedExpert | RecommendedProject,
  direction: Direction,
  project?: Project,
) {
  decided.add(
    "project" in card
      ? "project" + card.project.id
      : project!.id + ":" + card.expert.id,
  );
  if (direction === "right") {
    history.unshift({
      id: (history[0]?.id ?? 0) + 1,
      created_at: new Date().toISOString(),
      status: "active",
      role: project ? "owner" : "expert",
      project: project ?? {
        ...("project" in card ? card.project : projects[0].project),
        status: "active",
      },
      expert: "expert" in card ? card.expert : experts[0].expert,
    });
  }
  return { matched: direction === "right" };
}
export function matches(role: MatchRole, offset: number) {
  const list = history.filter((m) => role === "all" || m.role === role);
  return {
    items: list.slice(offset, offset + 20),
    has_more: list.length > offset + 20,
  };
}
