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

export interface FeedMetrics {
  score: number;
  matched_count: number;
  required_count: number;
  matching_skills: Skill[];
}
export type FeedProject = Pick<Project, "id" | "title" | "description"> & {
  skills: Skill[];
};
export interface FeedExpert {
  id: number;
  skills: Skill[];
}
export interface RecommendedProject extends FeedMetrics {
  project: FeedProject;
}
export interface RecommendedExpert extends FeedMetrics {
  expert: FeedExpert;
}
interface PageInfo {
  limit: number;
  offset: number;
  has_more: boolean;
}
export interface ProjectFeed extends PageInfo {
  mode: "expert";
  project_id: null;
  ranking_version: string;
  items: RecommendedProject[];
}
export interface ExpertFeed extends PageInfo {
  mode: "owner";
  project_id: number;
  ranking_version: string;
  items: RecommendedExpert[];
}
export type FeedResponse = ProjectFeed | ExpertFeed;
export type Direction = "left" | "right";
export interface SwipeResult {
  swipe_id: number;
  matched: boolean;
  match_id: number | null;
}
export type MatchRole = "all" | "expert" | "owner";
export interface MatchItem {
  id: number;
  role: Exclude<MatchRole, "all">;
  status: string;
  created_at: string;
  project: FeedProject & { status: ProjectStatus };
  expert: FeedExpert;
}
export interface MatchesPage extends PageInfo {
  items: MatchItem[];
}
export function getFeed(
  projectId?: number,
  limit = 20,
  offset = 0,
  signal?: AbortSignal,
): Promise<FeedResponse> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (projectId !== undefined) params.set("project_id", String(projectId));
  return request("/feed?" + params, { signal }, true);
}
function sendSwipe(
  body: { project_id: number; expert_id?: number; direction: Direction },
  signal?: AbortSignal,
): Promise<SwipeResult> {
  return request(
    "/swipes",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    },
    true,
  );
}
export function swipeProject(
  projectId: number,
  direction: Direction,
  signal?: AbortSignal,
) {
  return sendSwipe({ project_id: projectId, direction }, signal);
}
export function swipeExpert(
  projectId: number,
  expertId: number,
  direction: Direction,
  signal?: AbortSignal,
) {
  return sendSwipe(
    { project_id: projectId, expert_id: expertId, direction },
    signal,
  );
}
export function getMatches(
  role: MatchRole = "all",
  limit = 20,
  offset = 0,
  signal?: AbortSignal,
): Promise<MatchesPage> {
  return request(
    `/matches?role=${role}&limit=${limit}&offset=${offset}`,
    { signal },
    true,
  );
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
    `${path}?llm_processing=true`,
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

export interface ChatLastMessage {
  id: number;
  body: string;
  created_at: string;
  is_mine: boolean;
}
export interface ChatMessage extends ChatLastMessage {
  match_id: number;
  sender_id: number;
  read_at: string | null;
}
export interface ChatItem {
  match_id: number;
  role: MatchItem["role"];
  project: Pick<Project, "id" | "title" | "status">;
  match_status: string;
  last_message: ChatLastMessage | null;
  last_activity_at: string;
  unread_count: number;
}
export interface ChatsPage extends PageInfo {
  items: ChatItem[];
}
export interface MessagesPage {
  match_id: number;
  items: ChatMessage[];
  limit: number;
  has_more: boolean;
  next_before_id: number | null;
  next_after_id: number | null;
}
export interface SentMessage extends ChatMessage {
  client_message_id: string;
}
export interface MarkReadResult {
  marked_read: number;
}
export interface HistoryOptions {
  limit?: number;
  beforeId?: number;
  afterId?: number;
  signal?: AbortSignal;
}
export interface MessageInput {
  client_message_id: string;
  body: string;
}

export function getChats(
  limit = 20,
  offset = 0,
  signal?: AbortSignal,
): Promise<ChatsPage> {
  return request(`/chats?limit=${limit}&offset=${offset}`, { signal }, true);
}
export function getChatMessages(
  matchId: number,
  options: HistoryOptions = {},
): Promise<MessagesPage> {
  const params = new URLSearchParams({ limit: String(options.limit ?? 50) });
  if (options.beforeId !== undefined)
    params.set("before_id", String(options.beforeId));
  if (options.afterId !== undefined)
    params.set("after_id", String(options.afterId));
  return request(
    `/matches/${matchId}/messages?${params}`,
    { signal: options.signal },
    true,
  );
}
function chatPost<T>(
  path: string,
  data: MessageInput | { up_to_message_id: number },
  signal?: AbortSignal,
) {
  return request<T>(
    path,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
      signal,
    },
    true,
  );
}
export function sendChatMessage(
  matchId: number,
  data: MessageInput,
  signal?: AbortSignal,
) {
  return chatPost<SentMessage>(`/matches/${matchId}/messages`, data, signal);
}
export function markChatRead(
  matchId: number,
  upToMessageId: number,
  signal?: AbortSignal,
) {
  return chatPost<MarkReadResult>(
    `/matches/${matchId}/read`,
    { up_to_message_id: upToMessageId },
    signal,
  );
}
