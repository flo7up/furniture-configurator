// Feedback and evals: ratings from the chat, and the owner's Quality page (/api/quality/...).

export interface Criterion {
  id: string;
  name: string;
  question: string;
  scale: number;
  low: string;
  high: string;
  weight: number;
  graded: boolean;
}

export interface CriteriaDoc {
  version: number;
  pass_score: number;
  criteria: Criterion[];
  shares: Record<string, number>;
}

export interface Me {
  owner: boolean;
  key_required: boolean;
  recording: boolean;
}

/** Points given on a criterion, with the scale they were given on. */
export type Points = Record<string, { points: number; of: number }>;

export interface Rating {
  id: string;
  generation_id: string;
  updated_at: string;
  source: "people" | "claude";
  rater: string;
  owner: boolean;
  thumb: 1 | -1 | null;
  scores: Points;
  reasons: Record<string, string>;
  comment: string;
  criteria_version: number;
  score: number | null;
}

export interface DesignSummary {
  title: string | null;
  product: string | null;
  spec: Record<string, unknown> & { option?: string; tier?: string; size_mark?: number | null };
  buildable: boolean;
  dimensions_mm: { length?: number; width?: number; height?: number };
  checks: { failed: { title: string; summary: string; fix: string }[]; warnings: unknown[]; passed: number };
  price?: { currency: string; total: number };
  cost_levels?: { id: string; label: string; total: number | null; buildable: boolean }[];
}

export interface Step {
  kind: "tool" | "review" | "advice" | "skipped";
  tool?: string;
  input?: Record<string, unknown> | null;
  ok?: boolean;
  error?: string;
  applied?: boolean;
  failed_checks?: string[];
  agent?: string;
  summary?: string;
  notes?: string[];
  suggestions?: string[];
  round?: number;
  issues?: string[];
  fixed?: boolean;
  explanation?: string;
  label?: string;
}

export interface GenerationItem {
  id: string;
  created_at: string;
  origin: string;
  case_id: string | null;
  brief: string;
  error: string;
  example: boolean;
  lesson: string;
  title: string | null;
  product: string | null;
  option: string | null;
  buildable: boolean | null;
  price: number | null;
  people_score: number | null;
  claude_score: number | null;
  thumbs: { up: number; down: number };
  rated: boolean;
  comments: string[];
  /** Reference images the person attached to the message. */
  image_count: number;
}

export interface Generation {
  id: string;
  created_at: string;
  conversation_id: string;
  turn: number;
  origin: string;
  case_id: string | null;
  model: string;
  fingerprint: string;
  brief: string;
  reply: string;
  start_spec: Record<string, unknown> | null;
  final_spec: Record<string, unknown> | null;
  design: DesignSummary | null;
  steps: Step[];
  usage: Record<string, number>;
  duration_ms: number;
  error: string;
  example: boolean;
  lesson: string;
  ratings: Rating[];
  earlier: string[];
  /** Previews of the reference images the person attached (base64). */
  images: { media_type: string; data: string }[];
}

export interface Period {
  generations: number;
  rated: number;
  people_score: number | null;
  claude_score: number | null;
  good_share: number | null;
  thumbs_up: number;
  thumbs_down: number;
  thumbs_up_share: number | null;
  errors: number;
}

export interface Summary {
  days: number;
  from: string;
  to: string;
  pass_score: number;
  current: Period;
  previous: Period;
  daily: { date: string; generations: number; people: number | null; claude: number | null; people_n: number; claude_n: number }[];
  criteria: {
    id: string;
    name: string;
    weight: number;
    share: number;
    graded: boolean;
    people: number | null;
    people_n: number;
    claude: number | null;
    claude_n: number;
    previous: number | null;
    change: number | null;
    disagreement: number | null;
    pairs: number;
  }[];
}

export interface Expectation {
  name: string;
  ok: boolean;
  detail: string;
}

export interface RunSummary {
  cases?: number;
  passed?: number;
  score?: number | null;
  expectations_met?: number | null;
  errors?: number;
  criteria?: Record<string, number | null>;
  tokens?: { input_tokens: number; output_tokens: number };
}

export interface Run {
  id: string;
  created_at: string;
  finished_at: string | null;
  status: "running" | "done" | "stopped" | "failed";
  fingerprint: string;
  model: string;
  grader_model: string | null;
  criteria_version: number;
  cases: number;
  note: string;
  summary: RunSummary;
}

export interface RunDetail extends Run {
  results: {
    case_id: string;
    generation_id: string | null;
    passed: boolean;
    score: number | null;
    expectations: Expectation[];
    error: string;
    brief: string | null;
  }[];
  comparison: {
    previous: string | null;
    previous_at?: string;
    same_fingerprint?: boolean;
    score_change?: number | null;
    passed_change?: number;
    newly_failing?: string[];
    newly_passing?: string[];
    case_changes?: Record<string, number>;
  };
}

export interface RunsState {
  runs: Run[];
  prompt_version: string;
  last_run: { id: string; created_at: string; fingerprint: string; summary: RunSummary } | null;
  changed: boolean;
  running: string | null;
}

export interface EvalCase {
  id: string;
  brief: string;
  start?: Record<string, unknown>;
  expect?: Record<string, unknown>;
  note?: string;
}

const KEY = "fc.ownerKey";

export function ownerKey(): string {
  return localStorage.getItem(KEY) ?? "";
}

export function setOwnerKey(key: string) {
  if (key) localStorage.setItem(KEY, key);
  else localStorage.removeItem(KEY);
}

/** A random id for this browser, so a person's second rating of a reply replaces their first. */
export function raterId(): string {
  let id = localStorage.getItem("fc.rater");
  if (!id) {
    id = Math.random().toString(36).slice(2, 12) + Math.random().toString(36).slice(2, 8);
    localStorage.setItem("fc.rater", id);
  }
  return id;
}

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const key = ownerKey();
  if (key) headers["X-Owner-Key"] = key;
  const r = await fetch(`/api/quality${path}`, { ...init, headers: { ...headers, ...(init.headers ?? {}) } });
  if (!r.ok) {
    let detail = `Request failed (${r.status})`;
    try {
      const body = await r.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* keep the status line */
    }
    throw new Error(detail);
  }
  return r.json();
}

/** A wish the designer could not fully meet, and what it built instead (its note_wish calls). */
export interface Wish {
  generation_id: string;
  created_at: string;
  brief: string;
  wish: string;
  closest: string;
}

let criteriaCache: Promise<CriteriaDoc> | null = null;

export const quality = {
  me: () => api<Me>("/me"),
  criteria: (fresh = false) => {
    if (fresh || !criteriaCache) criteriaCache = api<CriteriaDoc>("/criteria").catch((e) => {
      criteriaCache = null;
      throw e;
    });
    return criteriaCache;
  },
  saveCriteria: (doc: Omit<CriteriaDoc, "shares">) =>
    api<CriteriaDoc>("/criteria", { method: "PUT", body: JSON.stringify(doc) }).then((saved) => {
      criteriaCache = Promise.resolve(saved);
      return saved;
    }),
  rate: (gid: string, body: { thumb: 1 | -1 | null; scores: Record<string, number | null>; comment: string }) =>
    api<Rating>(`/generations/${gid}/rating`, { method: "POST", body: JSON.stringify({ rater: raterId(), ...body }) }),
  summary: (days: number) => api<Summary>(`/summary?days=${days}`),
  wishes: () => api<{ wishes: Wish[] }>("/wishes?limit=50"),
  generations: (view: string, origin = "chat", offset = 0) =>
    api<{ items: GenerationItem[]; total: number }>(`/generations?view=${view}&origin=${origin}&offset=${offset}&limit=100`),
  generation: (gid: string) => api<Generation>(`/generations/${gid}`),
  curate: (gid: string, body: { example?: boolean; lesson?: string }) =>
    api<Generation>(`/generations/${gid}`, { method: "PATCH", body: JSON.stringify(body) }),
  grade: (gid: string) => api<Rating>(`/generations/${gid}/grade`, { method: "POST" }),
  cases: () => api<{ cases: EvalCase[] }>("/cases"),
  addCase: (gid: string) => api<EvalCase>("/cases", { method: "POST", body: JSON.stringify({ generation_id: gid }) }),
  runs: () => api<RunsState>("/runs"),
  run: (rid: string) => api<RunDetail>(`/runs/${rid}`),
  startRun: (body: { cases?: string[]; grade: boolean; note: string }) =>
    api<{ id: string; cases: number }>("/runs", { method: "POST", body: JSON.stringify(body) }),
  stopRun: (rid: string) => api<{ id: string }>(`/runs/${rid}/stop`, { method: "POST" }),
};

/** "2026-12-12T14:03:00Z" as a short local date and time. */
export function when(iso: string, withTime = true): string {
  const d = new Date(iso);
  return d.toLocaleString(undefined, withTime
    ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }
    : { day: "numeric", month: "short" });
}
