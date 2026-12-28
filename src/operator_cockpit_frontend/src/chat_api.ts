// S10-CAP-FINAL-CONTROL-CENTER-01: the only transport of the conversation with Hermes. It sends one question when the owner
// asks for it, and after that it only reads. The session lives in a cookie that no script can read; the CSRF value lives in
// the memory of the page. Nothing is written to a browser storage or an address, and no question is sent twice by itself.
import { API_BASE } from "./api";

export const CHAT_VIEWS = ["overview", "paper", "strategy", "assessment", "role", "market", "experiment", "operations"] as const;
export type ChatContext = { view: (typeof CHAT_VIEWS)[number]; id: string | null };
export const CHAT_MODES = ["ASK", "RESEARCH", "DIRECT"] as const;
export type ChatMode = (typeof CHAT_MODES)[number];
export const CHAT_END_STATES = ["ANSWERED", "REFUSED", "FAILED", "CANCELLED", "TIMED_OUT", "INTERRUPTED"] as const;
export type ChatState = "QUEUED" | "RUNNING" | (typeof CHAT_END_STATES)[number];
export type ChatFact = {
  id: string;
  label: string;
  value: string | null;
  reason: string | null;
  source: string;
  as_of: string | null;
  kind: "VERIFIED" | "RECORDED";
};
export type ChatRecord = {
  request_id: string;
  run_id: string;
  client_request_id: string;
  conversation_id: string;
  mode: ChatMode;
  question: string;
  context: ChatContext | null;
  state: ChatState;
  states: { state: ChatState; at_ns: number }[];
  fact_count: number | null;
  as_of: string | null;
  profile: string;
  answer: {
    summary: string;
    evidence: ChatFact[];
    unknowns: string[];
    assumptions: string[];
    challenge: string | null;
    // Not in an answer that an earlier version stored.
    statements?: { text: string; fact: string | null; proven: boolean }[];
    effects?: "NONE";
  } | null;
  proposal: {
    kind: string;
    purpose: string;
    state: "PENDING_AUTHORIZATION";
    started: false;
    permission_needed: string;
    native_way: string;
  } | null;
  reason: string | null;
};
export type ChatSession = { session_id: string; owner_id: string; ends_at: string; csrf: string };
export type ChatStatus = {
  state: "OFF" | "DIRECTORY_IN_USE" | "RUNTIME_MISSING" | "PROVIDER_NOT_AUTHORIZED" | "PROVIDER_PAUSED" | "OFFLINE_TEST" | "PROVIDER_TEST" | "PROVIDER_READY";
  owner_access: boolean;
  session: ChatSession | null;
  window: {
    model: string;
    effort: string;
    turns_left: number;
    ends_at: string;
    // Only the models service of a standing record offers this: questions wait there in their order.
    standing?: { waits: string | null; busy: string | null; waiting: string[]; most_waiting: number; paused_until: string | null };
  } | null;
  prerequisites: { name: string; met: boolean }[] | null;
};
export type ChatHistory = { items: ChatRecord[]; count: number; damaged_records: number };

/** What records back and what only Hermes says, never mixed. An answer without statements proves nothing. */
export function answerParts(answer: NonNullable<ChatRecord["answer"]>): { backed: { text: string; fact: ChatFact }[]; own: string[] } {
  const backed: { text: string; fact: ChatFact }[] = [];
  const own: string[] = [];
  for (const said of answer.statements ?? [{ text: answer.summary, fact: null, proven: false }]) {
    const fact = answer.evidence.find((known) => known.id === said.fact);
    if (said.proven === true && fact !== undefined) backed.push({ text: said.text, fact });
    else own.push(said.text);
  }
  return { backed, own };
}

/** Only the exact form of a real provider names a model; everything else is a test. */
export const byModel = (profile: string) => /^PROVIDER:[^:]+:[^:]+$/.test(profile);

/** Who answered, in words. Everything but the exact form of a real provider says that no model did. */
export function profileWords(profile: string): string {
  const [route, model, effort] = profile.split(":");
  if (byModel(profile)) return `Model ${model}, effort ${effort}`;
  if (profile === "OFFLINE_TEST_TRANSPORT") return "Offline test: no model answered";
  if (route === "PROVIDER_TEST") return "Provider test: no model answered";
  return "Unknown test: no model answered";
}

const CHAT_ERROR_CODES = [
  "INVALID_INPUT",
  "SECRET_REFUSED",
  "SECRET_WRONG",
  "SIGN_IN_LOCKED",
  "OWNER_ACCESS_OFF",
  "OWNER_SESSION_REQUIRED",
  "CSRF_REFUSED",
  "ORIGIN_REFUSED",
  "HOST_REFUSED",
  "PROXY_REFUSED",
  "NOT_FOUND",
  "REPLAY_CONFLICT",
  "CHAT_UNAVAILABLE",
  "BUSY",
  "RATE_LIMITED",
] as const;
export type ChatErrorCode = (typeof CHAT_ERROR_CODES)[number] | "NO_ANSWER" | "UNREADABLE_ANSWER" | "INTERNAL_ERROR";

/** One closed code. NO_ANSWER means that nobody knows whether the server got the request. */
export class ChatApiError extends Error {
  readonly code: ChatErrorCode;
  constructor(code: ChatErrorCode) {
    super(code);
    this.name = "ChatApiError";
    this.code = code;
  }
}

async function call<T>(path: string, sent?: { body?: unknown; csrf?: string }, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/chat${path}`, {
      method: sent === undefined ? "GET" : "POST",
      headers: {
        Accept: "application/json",
        ...(sent?.body === undefined ? {} : { "Content-Type": "application/json" }),
        ...(sent?.csrf === undefined ? {} : { "X-Control-Center-Csrf": sent.csrf }),
      },
      body: sent?.body === undefined ? undefined : JSON.stringify(sent.body),
      credentials: "same-origin",
      cache: "no-store",
      redirect: "error",
      signal,
    });
  } catch {
    throw new ChatApiError("NO_ANSWER");
  }
  let answer: unknown;
  try {
    answer = await response.json();
  } catch {
    throw new ChatApiError(response.ok ? "UNREADABLE_ANSWER" : "INTERNAL_ERROR");
  }
  if (!response.ok) {
    const code = (answer as { error?: { code?: unknown } } | null)?.error?.code;
    throw new ChatApiError(CHAT_ERROR_CODES.find((known) => known === code) ?? "INTERNAL_ERROR");
  }
  if (typeof answer !== "object" || answer === null) throw new ChatApiError("UNREADABLE_ANSWER");
  return answer as T;
}

export const chatStatus = (signal?: AbortSignal) => call<ChatStatus>("/status", undefined, signal);
export const chatHistory = (signal?: AbortSignal) => call<ChatHistory>("/requests", undefined, signal);
export const signIn = (secret: string) => call<ChatSession>("/session", { body: { secret } });
export const signOut = (csrf: string) => call<{ revoked: true }>("/session/revoke", { csrf });
export const stopRequest = (requestId: string, csrf: string) =>
  call<ChatRecord>(`/requests/${encodeURIComponent(requestId)}/cancel`, { csrf });

export type ChatDraft = { conversation_id: string | null; mode: ChatMode; question: string; context: ChatContext | null };
export type ChatAttempt = { client_request_id: string; draft: ChatDraft };

/**
 * Whether this draft repeats a question whose fate nobody knows. The conversation does not count: the lost question may have
 * opened one that the page has seen since, and the repeat must still be the same request.
 */
export function repeats(last: ChatAttempt | null, draft: ChatDraft): last is ChatAttempt {
  const same = (one: ChatDraft) => JSON.stringify([one.mode, one.question, one.context]);
  return last !== null && same(last.draft) === same(draft);
}

/** The repeat of a question without an answer is sent as it was, with its id; everything else is a new question. */
export function nextAttempt(last: ChatAttempt | null, draft: ChatDraft, makeId: () => string): ChatAttempt {
  return repeats(last, draft) ? last : { client_request_id: makeId(), draft };
}

/** Only without a readable answer is it unknown whether the server has the question. */
export const fateUnknown = (code: ChatErrorCode) => code === "NO_ANSWER" || code === "UNREADABLE_ANSWER" || code === "INTERNAL_ERROR";

export const sendQuestion = (attempt: ChatAttempt, csrf: string) =>
  call<ChatRecord>("/requests", { body: { client_request_id: attempt.client_request_id, ...attempt.draft }, csrf });

export const POLL_MS = 2000;
/** A read that takes longer counts as failed. */
export const READ_MS = 5 * POLL_MS;
export const POLL_LIMIT_MS = 150_000;
/** A question to the models service may wait fifteen minutes for its turn. */
export const STANDING_LIMIT_MS = 960_000;
const pause = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/**
 * Reads one running question every two seconds until it ended, the page left it or the limit went by. It never sends the
 * question again. A single read without an answer is no end: the next one may work.
 */
export async function followRequest(
  requestId: string,
  left: AbortSignal,
  show: (record: ChatRecord) => void,
  wait: (ms: number) => Promise<void> = pause,
  limit = POLL_LIMIT_MS,
): Promise<"ENDED" | "LEFT" | "GAVE_UP"> {
  for (let waited = 0; waited < limit; waited += POLL_MS) {
    await wait(POLL_MS);
    if (left.aborted) return "LEFT";
    try {
      const record = await call<ChatRecord>(`/requests/${encodeURIComponent(requestId)}`, undefined, left);
      if (left.aborted) return "LEFT";
      show(record);
      if (CHAT_END_STATES.some((state) => state === record.state)) return "ENDED";
    } catch (error) {
      if (left.aborted) return "LEFT";
      if (!(error instanceof ChatApiError) || error.code !== "NO_ANSWER") throw error;
    }
  }
  return "GAVE_UP";
}

export const IDLE_MS = 30 * 60_000;

/** Notes when somebody last touched this page or another tab of it, until the page leaves. The tabs share one session. */
export function watchUse(left: AbortSignal): () => number {
  let last = Date.now();
  const tabs = new BroadcastChannel("control-center-use");
  tabs.onmessage = () => {
    last = Date.now();
  };
  left.addEventListener("abort", () => tabs.close());
  const used = () => {
    last = Date.now();
    tabs.postMessage("USED");
  };
  for (const name of ["pointerdown", "keydown", "wheel"]) document.addEventListener(name, used, { signal: left, passive: true });
  return () => last;
}

/**
 * Ends with true once nobody touched the page for thirty minutes, and with false when the page left. The refresh of an open
 * page keeps the session of the server alive, so the page itself has to notice that nobody is there.
 */
export async function untilIdle(
  left: AbortSignal,
  lastUse: () => number,
  wait: (ms: number) => Promise<void> = pause,
  now: () => number = Date.now,
): Promise<boolean> {
  while (!left.aborted) {
    await wait(15 * POLL_MS);
    if (!left.aborted && now() - lastUse() >= IDLE_MS) return true;
  }
  return false;
}

/** Asks again every fifteen seconds until the page left: a window of the owner can end without any act on this page. */
export async function whileAsked(
  left: AbortSignal,
  again: () => Promise<void>,
  wait: (ms: number) => Promise<void> = pause,
): Promise<void> {
  while (!left.aborted) {
    await wait(7.5 * POLL_MS);
    if (!left.aborted) await again();
  }
}

/** The context in an address: a known view, and an id only in the form of one. Everything else is no context. */
export function contextOf(view: string | null, id: string | null): ChatContext | null {
  const known = CHAT_VIEWS.find((name) => name === view);
  if (known === undefined) return null;
  const single = known !== "overview" && known !== "paper" && known !== "operations";
  return { view: known, id: single && id !== null && /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}$/.test(id) ? id : null };
}

/** Reads of one state that land in the order in which they began: a late older answer gives way to the newer one. Each has a time limit. */
export function inOrder<T>(read: (signal: AbortSignal) => Promise<T>, limit = READ_MS): (signal?: AbortSignal) => Promise<T> {
  let begun = 0;
  let newest: { turn: number; value: T } | null = null;
  return async (signal) => {
    const turn = ++begun;
    const stop = new AbortController();
    const end = () => stop.abort();
    void pause(limit).then(end); // after the answer it stops nothing
    signal?.addEventListener("abort", end);
    if (signal?.aborted) end();
    try {
      const value = await read(stop.signal);
      if (newest === null || turn > newest.turn) newest = { turn, value };
      return newest.value;
    } finally {
      signal?.removeEventListener("abort", end);
    }
  };
}

export const readStatus = inOrder(chatStatus);

/** What to say when a window opened or ended, whichever read brought it; null is a state without an owner. */
export const windowNote = (before: boolean | null, now: boolean | null): string =>
  before === null || now === null || before === now ? "" : now ? "A window for questions is open now." : "The window for questions has ended.";
