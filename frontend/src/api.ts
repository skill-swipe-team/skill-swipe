export interface User {
  id: number;
  username: string | null;
  active_mode: "expert" | "owner" | null;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(code);
  }
}

export interface Skill {
  id: number;
  name: string;
}

export interface SkillList {
  skills: Skill[];
}

export type ProjectStatus = "draft" | "active" | "paused" | "closed";
export interface ProjectSkill extends Skill {
  weight: number | null;
}
export interface ProjectUpdate {
  title: string;
  description: string;
  status: ProjectStatus;
}
export interface ProjectCreate extends ProjectUpdate {
  status: "draft" | "active";
}
export interface Project extends ProjectUpdate {
  id: number;
  owner_id: number;
  created_at: string;
  skills: ProjectSkill[];
}
export interface ProjectList {
  projects: Project[];
}

export function getMyProjects(
  limit = 20,
  offset = 0,
  signal?: AbortSignal,
): Promise<ProjectList> {
  return request(
    `/projects/me?limit=${limit}&offset=${offset}`,
    { signal },
    true,
  );
}
export function getProject(id: number, signal?: AbortSignal): Promise<Project> {
  return request(`/projects/${id}`, { signal }, true);
}
function writeProject(
  path: string,
  method: "POST" | "PUT",
  data: ProjectUpdate,
  signal?: AbortSignal,
): Promise<Project> {
  const { title, description, status } = data;
  return request(
    path,
    {
      method,
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, description, status }),
    },
    true,
  );
}
export function createProject(data: ProjectCreate, signal?: AbortSignal) {
  return writeProject("/projects", "POST", data, signal);
}
export function updateProject(
  id: number,
  data: ProjectUpdate,
  signal?: AbortSignal,
) {
  return writeProject(`/projects/${id}`, "PUT", data, signal);
}

export interface ResumeExtractionResult extends SkillList {
  model_version: string;
}

export function getMySkills(signal?: AbortSignal): Promise<SkillList> {
  return request("/users/me/skills", { signal }, true);
}

export function extractResume(
  file: File,
  attempt: string,
  signal?: AbortSignal,
): Promise<ResumeExtractionResult> {
  const body = new FormData();
  body.append("file", file);
  return request(
    "/resumes/me/extract?attempt=" + encodeURIComponent(attempt),
    { method: "POST", body, signal },
    true,
  );
}

const base = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");
let token: string | undefined;

async function request<T>(
  path: string,
  options: RequestInit,
  protectedRoute = false,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (protectedRoute) {
    if (!token) throw new ApiError(401, "INVALID_ACCESS_TOKEN");
    headers.set("Authorization", "Bearer " + token);
  }
  const response = await fetch(base + "/api/v1" + path, {
    ...options,
    headers,
    cache: "no-store",
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new ApiError(
      response.status,
      typeof error?.detail === "string" ? error.detail : "REQUEST_FAILED",
    );
  }
  try {
    return await response.json();
  } catch {
    throw new ApiError(response.status, "UNREADABLE_RESPONSE");
  }
}

export async function authenticate(
  initData: string,
  signal: AbortSignal,
): Promise<User> {
  token = undefined;
  const session = await request<{ access_token: string; user?: User }>(
    "/auth/telegram",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ init_data: initData }),
      signal,
    },
  );
  if (!session.access_token) throw new Error("Missing session");
  if (signal.aborted) throw new DOMException("Login cancelled", "AbortError");
  token = session.access_token;
  // The login response already contains the fields used by the home screen.
  if (session.user) return session.user;
  try {
    return await request<User>("/users/me", { signal }, true);
  } catch (error) {
    token = undefined;
    throw error;
  }
}
