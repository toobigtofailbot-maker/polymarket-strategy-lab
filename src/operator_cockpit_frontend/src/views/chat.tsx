import { type FormEvent, Fragment, type ReactNode, useEffect, useRef, useState } from "react";
import { queryOptions, useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { type AgentImprovementResponse, hermesRolesQuery, ownerEvent, streamStatusQuery } from "../api";
import {
  answerParts,
  byModel,
  CHAT_END_STATES,
  ChatApiError,
  type ChatAttempt,
  type ChatContext,
  type ChatErrorCode,
  type ChatFact,
  chatHistory,
  type ChatMode,
  type ChatRecord,
  type ChatSession,
  type ChatStatus,
  contextOf,
  fateUnknown,
  followRequest,
  nextAttempt,
  profileWords,
  readStatus,
  repeats,
  sendQuestion,
  signIn,
  signOut,
  STANDING_LIMIT_MS,
  stopRequest,
  untilIdle,
  watchUse,
  whileAsked,
  windowNote,
} from "../chat_api";
import {
  AskHermes,
  Button,
  DataTable,
  NotConfigured,
  notConfigured,
  Notice,
  Panel,
  QueryState,
  Source,
  StateSurface,
  StatusPill,
  Tabs,
  Token,
  useTab,
  utc,
  Value,
  word,
} from "../ui";
import { HermesView } from "./research";

// ---------------------------------------------------------------------------
// S10-CAP-FINAL-CONTROL-CENTER-01 conversation with Hermes. The page shows what the server recorded and nothing else: no
// typing animation, no guessed progress and no hidden reasoning. A proposal is text and has no button here.
// ---------------------------------------------------------------------------

export const chatStatusQuery = queryOptions({
  queryKey: ["cc", "hermes", "conversation", "status"] as const,
  queryFn: ({ signal }) => readStatus(signal),
  // Without this read the page knows no session and could not sign out by itself.
  retry: (count, error) => count < 2 && codeOf(error) === "NO_ANSWER",
});
const historyQuery = queryOptions({
  queryKey: ["cc", "hermes", "conversation", "requests"] as const,
  queryFn: ({ signal }) => chatHistory(signal),
});

const ERROR_WORDS: Partial<Record<ChatErrorCode, string>> = {
  INVALID_INPUT: "The question has a form that is not accepted. Use 1 to 2000 characters without control characters.",
  SECRET_REFUSED: "The text looks like it holds a key, a token or a seed phrase. It was not sent on and not stored. Remove that part.",
  SECRET_WRONG: "This is not the owner secret.",
  SIGN_IN_LOCKED: "Five wrong secrets in a row. Sign-in is closed for five minutes.",
  OWNER_ACCESS_OFF: "Owner access is off, or its file is missing, changed or expired.",
  OWNER_SESSION_REQUIRED: "The owner session has ended. Sign in again; your text stays here.",
  CSRF_REFUSED: "This page no longer fits the session. Reload it and sign in again.",
  ORIGIN_REFUSED: "The server refused the address of this page.",
  HOST_REFUSED: "The server refused the address of this page.",
  PROXY_REFUSED: "The server refused the way this page came to it.",
  REPLAY_CONFLICT: "The server already has another question under this id. Change the text to ask a new one.",
  CHAT_UNAVAILABLE: "The conversation is not available now. The state above says why.",
  BUSY: "One question is already running. Wait for its end or stop it.",
  RATE_LIMITED: "Ten questions in ten minutes are the limit. Wait a little.",
  NOT_FOUND: "The server has no such question.",
  NO_ANSWER: "No answer came, so it is not known whether the server got the question. Send it again: it stays the same question.",
};
const errorWords = (code: ChatErrorCode) => ERROR_WORDS[code] ?? "The server answered in a way that this page does not know.";
const codeOf = (error: unknown): ChatErrorCode => (error instanceof ChatApiError ? error.code : "INTERNAL_ERROR");

function Failure({ code }: { code: ChatErrorCode }) {
  return (
    <p className="inline-alert" role="alert">
      {errorWords(code)} <code>{code}</code>
    </p>
  );
}

const PREREQUISITES: Record<string, [string, string]> = {
  OWNER_ACCESS_FILE: ["Owner access file", "Make it once in a terminal with python -m src.operator_cockpit_access --new, then start with --owner-access-file."],
  CHAT_DIRECTORY: ["Private folder for the records", "Start with --chat-directory. One Control Center at a time holds the folder."],
  HERMES_RUNTIME: ["The pinned Hermes", "Start with --chat-hermes-root and the exact checked-out version that the contract names."],
  PROVIDER_ROUTE: ["A model for the conversation", "The owner opens a window of at most 15 minutes: a grant, then tools/alpha/run_control_center_chat.py serve in a terminal. Or the models service of a standing record offers one. No option of this server turns a model on."],
  OFFLINE_TEST_FLAG: ["Offline test", "Start with --chat-offline-test. The pinned Hermes then runs without a model and answers from a fixed test."],
};
const STATE_WORDS: Record<ChatStatus["state"], [string, string]> = {
  OFF: ["Off", "The conversation is not set up on this server."],
  DIRECTORY_IN_USE: ["Folder in use", "Another Control Center holds the folder of the records, or the folder is not private."],
  RUNTIME_MISSING: ["Hermes missing", "The pinned Hermes was not found, or it is not the exact version."],
  PROVIDER_NOT_AUTHORIZED: ["No model authorized", "Everything is in place but a model. No window of the owner is open, so no question is accepted."],
  PROVIDER_PAUSED: ["Models wait", "The models service is there, but it answers no question now. The reason stands below."],
  OFFLINE_TEST: ["Offline test", "The pinned Hermes runs, but no model answers. Replies come from a fixed test and repeat facts of this page."],
  PROVIDER_TEST: ["Provider test", "The whole way to a provider runs, but its last step is a test in memory. No model answers."],
  PROVIDER_READY: ["Model window open", "The owner has opened a window for a model. Each question is one call to it and counts."],
};
const ASKS: readonly ChatStatus["state"][] = ["OFFLINE_TEST", "PROVIDER_TEST", "PROVIDER_READY"];

function StatePanel({ status }: { status: ChatStatus }) {
  const [name, words] = STATE_WORDS[status.state];
  const { window: open } = status;
  const standing = open?.standing;
  return (
    <section className="chat-state" aria-label="State of the conversation">
      <p>
        <StatusPill tone={status.state === "PROVIDER_READY" ? "neutral" : "warning"}>{standing && status.state === "PROVIDER_READY" ? "Models service ready" : name}</StatusPill>{" "}
        {standing && status.state === "PROVIDER_READY" ? "The standing record of the owner allows questions. Each one is one call to a model and counts." : words}
      </p>
      {standing && (
        <p>
          {standing.waits !== null && (
            <>
              Reason: <Token>{standing.waits}</Token>.{" "}
              {standing.paused_until === null ? "It does not end by itself at a known time. " : `The next look is at ${utc(standing.paused_until) ?? standing.paused_until}. `}
            </>
          )}
          {standing.busy !== null && "The models work on something else now; your question gets its turn after it. "}
          {standing.waiting.length} of {standing.most_waiting - 1} places in the queue are taken.
        </p>
      )}
      {open !== null && (
        <p>
          {status.state === "PROVIDER_READY" ? "Model" : "Named model"} {open.model}, effort {open.effort}. {open.turns_left}{" "}
          {open.turns_left === 1 ? "question" : "questions"} left{standing ? " today" : ""}. {standing ? "The record" : "The window"} ends at {utc(open.ends_at) ?? open.ends_at} at the latest. Last question: two minutes before the end.
        </p>
      )}
      {status.prerequisites !== null && !ASKS.includes(status.state) && (
        <ul className="checks">
          {status.prerequisites.map((item) => (
            <li key={item.name}>
              <strong>{item.met ? "In place" : "Missing"}:</strong> {PREREQUISITES[item.name]?.[0] ?? item.name}
              {!item.met && <span className="check-way">{PREREQUISITES[item.name]?.[1]}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function SignIn({ onDone }: { onDone: () => void }) {
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<ChatErrorCode | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const typed = secret;
    setSecret("");
    setBusy(true);
    setFailed(null);
    try {
      await signIn(typed);
      ownerEvent("SESSION_SEEN");
      onDone();
    } catch (error) {
      setFailed(codeOf(error));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel title="Sign in as the owner">
      <form className="sign-in" onSubmit={submit}>
        <label htmlFor="owner-secret">Owner secret</label>
        <input id="owner-secret" type="password" autoComplete="off" value={secret} onChange={(event) => setSecret(event.target.value)} />
        <button type="submit" className="btn btn-primary" disabled={busy || secret === ""}>
          Sign in
        </button>
      </form>
      {failed !== null && <Failure code={failed} />}
      <p className="muted">A session ends after thirty minutes without a click or a key, and after eight hours at the latest. It lets you read here and ask Hermes. It gives no right to any command of the bot.</p>
    </Panel>
  );
}

const MODE_WORDS: [ChatMode, string, string][] = [
  ["ASK", "Ask", "An answer from the facts of this page"],
  ["RESEARCH", "Propose research", "An answer and one research task as a proposal"],
  ["DIRECT", "Propose an action", "An answer and one step as a proposal, which nothing here carries out"],
];
const STATE_TEXT: Record<ChatRecord["state"], string> = {
  QUEUED: "Accepted",
  RUNNING: "Running",
  ANSWERED: "Answered",
  REFUSED: "Reply refused",
  FAILED: "Failed",
  CANCELLED: "Stopped by you",
  TIMED_OUT: "Time limit reached",
  INTERRUPTED: "Interrupted: the server stopped",
};
const REFUSAL_WORDS: Record<string, string> = {
  REPLY_FORM: "The reply did not have the agreed form.",
  REPLY_PROPOSAL: "The proposal in the reply did not fit the question.",
  EVIDENCE_NOT_SUPPLIED: "The reply named a fact that it was not given.",
  NUMBER_NOT_GROUNDED: "The reply gave a number that is in none of its facts.",
  AMOUNT_AS_WORD: "The reply wrote an amount as a word, which cannot be checked.",
  OTHER_SCRIPT: "The reply used letters that are in none of its facts.",
  NOTHING_PROVEN: "No record backs anything in the reply, and it did not say what is unknown.",
  PROVIDER_WINDOW_ENDED: "The window of the owner ended before an answer came. The question may have been counted.",
  PROVIDER_OUTCOME_UNKNOWN: "Nobody knows whether the model got the question. It is not sent again.",
  ANSWER_FOREIGN: "The answer belonged to another question and was not taken.",
  TIME_LIMIT: "No answer came in time. The question is not sent again.",
  CLAIMS_AN_ACTION: "The reply said that something was carried out. Hermes cannot do that.",
  SECRET_IN_REPLY: "The reply held something that looks like a secret.",
};

const reasonWords = (reason: string) =>
  REFUSAL_WORDS[reason] ??
  (/^(PAUSED|STOPPED|DEFERRED)_/.test(reason)
    ? "The models service took no question at that time. It is not sent again by itself."
    : reason.startsWith("PROVIDER_") 
      ? "The call to the model gave no usable answer. It is not sent again."
      : "The run ended without a usable reply.");

function List({ title, items }: { title: string; items: string[] }) {
  return items.length === 0 ? null : (
    <section>
      <h3>{title}</h3>
      <ul>
        {items.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

const missingWords = (reason: string | null) => (reason === "HELD_POSITION_WITHOUT_PRICE" ? "a held position has no price" : (reason ?? "not recorded"));
const sourceWords = (fact: ChatFact) => `${fact.source}, ${fact.kind === "VERIFIED" ? "verified store" : "recorded, not verified here"}`;

function Answer({ record }: { record: ChatRecord }) {
  const { answer, proposal } = record;
  const time = utc(record.states[record.states.length - 1].at_ns) ?? record.request_id;
  if (answer === null) return null;
  const { backed, own } = answerParts(answer);
  const unproven = own.length + answer.assumptions.length + answer.unknowns.length > 0 || answer.challenge !== null;
  return (
    <div className="answer">
      <h3>{backed.length > 0 ? "Backed by records" : "No recorded answer"}</h3>
      {backed.length === 0 && <p className="muted">No record backs anything in this reply.</p>}
      {backed.map(({ text, fact }, index) => (
        <Fragment key={index}>
          <p className="answer-text">{text}</p>
          <p className="turn-meta">
            {fact.label}, from {sourceWords(fact)}, {fact.as_of === null ? "no time recorded" : (utc(fact.as_of) ?? fact.as_of)}
          </p>
        </Fragment>
      ))}
      {unproven && (
        <section className="own-words">
          <h3>Hermes&rsquo; own words, not proven{!byModel(record.profile) && ": test text"}</h3>
          {own.map((text, index) => (
            <p key={index} className="answer-text">
              {text}
            </p>
          ))}
          <List title="Assumed" items={answer.assumptions} />
          <List title="What speaks against it" items={answer.challenge === null ? [] : [answer.challenge]} />
          <List title="Not known" items={answer.unknowns} />
        </section>
      )}
      {answer.evidence.length > 0 && (
        <DataTable label={`Facts that the reply of ${time} names`} headers={["Fact", "Value", "Source", "Recorded at"]}>
          {answer.evidence.map((fact) => (
            <tr key={fact.id}>
              <td>{fact.label}</td>
              <td className="num">
                <Value shown={word(fact.value, missingWords(fact.reason))} />
              </td>
              <td>{sourceWords(fact)}</td>
              <td>{fact.as_of === null ? "No time recorded" : (utc(fact.as_of) ?? fact.as_of)}</td>
            </tr>
          ))}
        </DataTable>
      )}
      {answer.effects === "NONE" && <p className="muted">Effects: none. This conversation has started, changed and ordered nothing.</p>}
      {proposal !== null && (
        <section className="proposal" aria-label={`Proposal of ${time}`}>
          <h3>
            Proposal <StatusPill tone="warning">{proposal.state}</StatusPill>
          </h3>
          <p>{proposal.purpose}</p>
          <dl className="facts">
            <div>
              <dt>Kind</dt>
              <dd>
                <Token>{proposal.kind}</Token>
              </dd>
            </div>
            <div>
              <dt>Permission that is needed</dt>
              <dd>{proposal.permission_needed}</dd>
            </div>
            <div>
              <dt>Where it is done</dt>
              <dd>{proposal.native_way}</dd>
            </div>
          </dl>
          <p className="muted">Nothing was started. This page cannot approve a proposal or carry it out.</p>
        </section>
      )}
    </div>
  );
}

function Turn({ record, place, onStop }: { record: ChatRecord; place: number; onStop: (() => void) | null }) {
  const ended = CHAT_END_STATES.some((state) => state === record.state);
  const last = record.states[record.states.length - 1];
  const model = byModel(record.profile);
  const backed = model && record.answer !== null && answerParts(record.answer).backed.length > 0;
  return (
    <li className="turn">
      <h2 className="visually-hidden">Question of {utc(record.states[0].at_ns)}</h2>
      <div className="question">
        <p>{record.question}</p>
        {record.context !== null && (
          <p className="turn-meta">
            About: {record.context.view}
            {record.context.id !== null && (
              <>
                {" "}
                <Token>{record.context.id}</Token>
              </>
            )}
          </p>
        )}
      </div>
      <p className="turn-meta" role={ended ? undefined : "status"}>
        <StatusPill tone={ended ? (backed ? "success" : "warning") : "neutral"}>{STATE_TEXT[record.state]}</StatusPill>
        {!model && <StatusPill tone="warning">Test</StatusPill>}
        <span>{utc(last.at_ns)}</span>
        {!ended && place > 0 && <span>Place {place} in the queue</span>}
        {record.fact_count !== null && <span>{record.fact_count} facts given</span>}
        {ended && <span>{profileWords(record.profile)}</span>}
        {onStop !== null && (
          <Button variant="link" onClick={onStop}>
            Stop this question
          </Button>
        )}
      </p>
      {record.reason !== null && record.state !== "INTERRUPTED" && (
        <p className="muted">
          {reasonWords(record.reason)} <Token>{record.reason}</Token>
        </p>
      )}
      <Answer record={record} />
    </li>
  );
}

type Typed = { question: string; mode: ChatMode; attempt: ChatAttempt | null };
const NOTHING_TYPED: Typed = { question: "", mode: "ASK", attempt: null };
// The memory of this tab and nothing more. A session that ends closes the page but takes no text with it; "Sign out" does.
let kept = NOTHING_TYPED;

/** The session on every page: who, until when, and the way out, by the owner or after thirty minutes without a touch. */
export function OwnerLine() {
  const queryClient = useQueryClient();
  const status = useQuery(chatStatusQuery);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<ChatErrorCode | null>(null);
  const session = status.data?.session ?? null;
  useEffect(() => {
    if (session !== null) ownerEvent("SESSION_SEEN");
  }, [session]);
  const idleEnd = useRef<() => Promise<boolean>>(null);
  const sessionId = session?.session_id ?? null;
  useEffect(() => {
    if (sessionId === null) return;
    const left = new AbortController();
    const lastUse = watchUse(left.signal);
    void (async () => {
      // Without an answer to the sign-out the page tries again half a minute later.
      while (await untilIdle(left.signal, lastUse)) if (await idleEnd.current?.()) return;
    })();
    return () => left.abort();
  }, [sessionId]);
  const had = useRef(false);
  useEffect(() => {
    // The session is gone: one read of the server decides whether this page may stay.
    if (had.current && sessionId === null) void queryClient.refetchQueries({ queryKey: streamStatusQuery.queryKey, type: "active" });
    had.current = sessionId !== null;
  }, [sessionId, queryClient]);
  if (session === null) {
    // One lost read must not hide the way out: the session may still be open.
    return status.isError ? (
      <span className="owner-line" role="status">
        The session could not be read.
        <Button variant="link" onClick={() => void queryClient.refetchQueries({ queryKey: chatStatusQuery.queryKey })}>
          Try again
        </Button>
      </span>
    ) : null;
  }
  /** True when the session is over on the server. */
  const leave = async (): Promise<boolean> => {
    setBusy(true);
    setFailed(null);
    try {
      await signOut(session.csrf);
    } catch (error) {
      if (codeOf(error) !== "OWNER_SESSION_REQUIRED") {
        setFailed(codeOf(error));
        setBusy(false);
        return false;
      }
    }
    setBusy(false);
    // Nothing that this session read stays in memory. Where the server needs a session, the first new read closes the page.
    queryClient.removeQueries({ type: "inactive" });
    void queryClient.resetQueries();
    return true;
  };
  const signOutNow = async () => {
    if (await leave()) kept = NOTHING_TYPED;
  };
  idleEnd.current = leave;
  return (
    <>
      <span className="owner-line">
        Signed in as {session.owner_id}. Ends by {utc(session.ends_at) ?? session.ends_at}, or after 30 minutes without use.
        <Button variant="link" onClick={() => void signOutNow()} disabled={busy}>
          Sign out
        </Button>
      </span>
      {failed !== null && (
        <span className="inline-alert" role="alert">
          {fateUnknown(failed) ? "No answer came to the sign-out. The session may still be open; press Sign out once more." : errorWords(failed)} <code>{failed}</code>
        </span>
      )}
    </>
  );
}

function Conversation({
  session,
  canAsk,
  standing,
  context,
  typed,
  setTyped,
}: {
  session: ChatSession;
  canAsk: boolean;
  standing: NonNullable<ChatStatus["window"]>["standing"];
  context: ChatContext | null;
  typed: Typed;
  setTyped: (change: (now: Typed) => Typed) => void;
}) {
  const queryClient = useQueryClient();
  const history = useQuery(historyQuery);
  const [chosen, setChosen] = useState<string | "NEW" | null>(null);
  const { question, mode, attempt } = typed;
  const [live, setLive] = useState<Record<string, ChatRecord>>({});
  const keep = (record: ChatRecord) => setLive((now) => ({ ...now, [record.request_id]: record }));
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState<ChatErrorCode | null>(null);
  const [stopLost, setStopLost] = useState(false);
  const [gaveUp, setGaveUp] = useState(false);
  const reread = () => queryClient.invalidateQueries({ queryKey: ["cc", "hermes", "conversation"] });

  const lost = history.isError && codeOf(history.error) === "OWNER_SESSION_REQUIRED";
  useEffect(() => {
    if (lost) void queryClient.refetchQueries({ queryKey: chatStatusQuery.queryKey });
  }, [lost, queryClient]);

  const stored = history.data?.items ?? [];
  const ended = (record: ChatRecord) => CHAT_END_STATES.some((state) => state === record.state);
  const fresh = Object.values(live).filter((record) => stored.every((known) => known.request_id !== record.request_id));
  const records = [...fresh.reverse(), ...stored.map((record) => (ended(record) ? record : (live[record.request_id] ?? record)))];
  // One question at a time in a window; the models service lets a few of them wait. The oldest one is the next to end.
  const openIds = records.filter((record) => !ended(record)).map((record) => record.request_id).reverse();
  const openId = openIds[0] ?? null;
  const full = standing === undefined ? openId !== null : openIds.length >= standing.most_waiting;
  // Newest conversation first, each with its first question.
  const talks = [...new Map(records.map((record) => [record.conversation_id, record] as const)).values()];
  const talk = chosen === "NEW" ? null : (chosen ?? records[0]?.conversation_id ?? null);
  const turns = records.filter((record) => record.conversation_id === talk).reverse();

  useEffect(() => {
    if (openId === null) return;
    const left = new AbortController();
    setGaveUp(false);
    followRequest(openId, left.signal, keep, undefined, standing === undefined ? undefined : STANDING_LIMIT_MS)
      .then((end) => {
        if (end === "GAVE_UP") setGaveUp(true);
        if (end === "ENDED") void reread();
      })
      .catch((error) => {
        setFailed(codeOf(error));
        void reread();
      });
    return () => left.abort();
    // The run is followed by its id alone; a new object with the same id is the same run.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openId]);

  const draft = { conversation_id: talk, mode, question, context };
  const again = repeats(attempt, draft);

  const send = async (event: FormEvent) => {
    event.preventDefault();
    const sent = nextAttempt(attempt, draft, () => crypto.randomUUID());
    setTyped((now) => ({ ...now, attempt: sent }));
    setSending(true);
    setFailed(null);
    try {
      const record = await sendQuestion(sent, session.csrf);
      keep(record);
      setChosen(record.conversation_id);
      setTyped((now) => ({ ...now, question: "", attempt: null }));
      void reread();
    } catch (error) {
      setFailed(codeOf(error));
      if (!fateUnknown(codeOf(error))) setTyped((now) => ({ ...now, attempt: null }));
      if (codeOf(error) === "OWNER_SESSION_REQUIRED") void reread();
    } finally {
      setSending(false);
    }
  };
  const stop = (requestId: string) => {
    setStopLost(false);
    stopRequest(requestId, session.csrf).then(keep, (error) => (fateUnknown(codeOf(error)) ? setStopLost(true) : setFailed(codeOf(error))));
  };

  return (
    <div className="chat">
      <aside className="talks" aria-label="Earlier conversations">
        <Button onClick={() => setChosen("NEW")}>New conversation</Button>
        {talks.length === 0 ? (
          <p className="muted">No conversation is recorded yet.</p>
        ) : (
          <ul>
            {talks.map((first) => (
              <li key={first.conversation_id}>
                <button
                  type="button"
                  className="talk"
                  aria-pressed={first.conversation_id === talk}
                  onClick={() => setChosen(first.conversation_id)}
                >
                  <span>{first.question}</span>
                  <small>{utc(first.states[0].at_ns)}</small>
                </button>
              </li>
            ))}
          </ul>
        )}
        {(history.data?.damaged_records ?? 0) > 0 && (
          <p className="muted">{history.data?.damaged_records} changed or broken records are left out.</p>
        )}
      </aside>
      <section className="talk-body" aria-label="Conversation">
        {history.isError && <Failure code={codeOf(history.error)} />}
        {turns.length === 0 ? (
          <p className="chat-start">Ask about what this Control Center shows. The server collects the facts itself and gives them to Hermes with your question.</p>
        ) : (
          <ol className="turns">
            {turns.map((record) => (
              <Turn
                key={record.request_id}
                record={record}
                place={(standing?.waiting.indexOf(record.request_id) ?? -1) + 1}
                onStop={openIds.includes(record.request_id) ? () => stop(record.request_id) : null}
              />
            ))}
          </ol>
        )}
        {stopLost && openId !== null && (
          <p className="inline-alert" role="alert">
            No answer came to the stop. The question above still shows its last known state; press Stop once more.
          </p>
        )}
        {gaveUp && (
          <p className="inline-alert" role="alert">
            The page stopped asking after {standing === undefined ? "150 seconds" : "16 minutes"}. Use Refresh to look again; the question is not sent a second time.
          </p>
        )}
        <form className="ask" onSubmit={send}>
          {context !== null && (
            <p className="turn-meta">
              About: {context.view} {context.id !== null && <Token>{context.id}</Token>} <Link to="?tab=conversation">Ask without this context</Link>
            </p>
          )}
          <fieldset className="modes">
            <legend>What do you want?</legend>
            {MODE_WORDS.map(([name, label, words]) => (
              <label key={name} title={words}>
                <input type="radio" name="mode" checked={mode === name} onChange={() => setTyped((now) => ({ ...now, mode: name }))} /> {label}
              </label>
            ))}
          </fieldset>
          <label htmlFor="question" className="visually-hidden">
            Your question
          </label>
          <textarea
            id="question"
            name="question"
            rows={3}
            maxLength={2000}
            value={question}
            placeholder="For example: why is there no equity now?"
            onChange={(event) => setTyped((now) => ({ ...now, question: event.target.value }))}
          />
          <div className="ask-row">
            <span className="muted">{MODE_WORDS.find(([name]) => name === mode)?.[2]}. Do not type keys or passwords.</span>
            <button type="submit" className="btn btn-primary" disabled={!canAsk || sending || full || question.trim() === ""}>
              {again ? "Send the same question again" : "Send"}
            </button>
          </div>
          {!canAsk && <p className="muted">No question is accepted in the state above.</p>}
          {failed !== null && <Failure code={failed} />}
        </form>
      </section>
    </div>
  );
}

function ConversationTab() {
  const queryClient = useQueryClient();
  const status = useQuery(chatStatusQuery);
  const [query] = useSearchParams();
  const context = contextOf(query.get("view"), query.get("id"));
  const [typed, setTyped] = useState<Typed>(() => kept);
  useEffect(() => {
    kept = typed;
  }, [typed]);
  const signedOut = status.data?.session === null;
  useEffect(() => {
    if (signedOut) setTyped(kept);
  }, [signedOut]);
  const signedIn = status.data?.session != null;
  const windowOpen = signedIn ? status.data?.window !== null && status.data?.state !== "PROVIDER_PAUSED" : null;
  const [seen, setSeen] = useState({ open: windowOpen, note: "" });
  if (seen.open !== windowOpen) setSeen({ open: windowOpen, note: windowNote(seen.open, windowOpen) });
  const [lostSince, setLostSince] = useState<number | null>(null);
  const lost = signedIn && (status.isError || lostSince === status.dataUpdatedAt);
  useEffect(() => {
    if (!signedIn) return;
    const left = new AbortController();
    const { queryKey } = chatStatusQuery;
    // A quiet read: it does not lock the Refresh button. Only when it differs from the page, the page itself reads again.
    void whileAsked(left.signal, async () => {
      const since = queryClient.getQueryState(queryKey)?.dataUpdatedAt ?? null;
      try {
        const now = await readStatus(left.signal);
        if (left.signal.aborted) return;
        setLostSince(null);
        const shown = queryClient.getQueryState(queryKey);
        if (shown?.status !== "error" && JSON.stringify(shown?.data) === JSON.stringify(now)) return;
        await queryClient.refetchQueries({ queryKey }, { cancelRefetch: false });
      } catch {
        setLostSince(since);
      }
    });
    return () => left.abort();
  }, [signedIn, queryClient]);
  const reread = () => void queryClient.invalidateQueries({ queryKey: ["cc", "hermes", "conversation"] });
  if (status.data === undefined) {
    return status.isError ? <Failure code={codeOf(status.error)} /> : <StateSurface kind="loading">Loading the conversation…</StateSurface>;
  }
  const { data } = status;
  return (
    <>
      <StatePanel status={data} />
      <p className="muted" role="status">
        {lost ? "The state could not be read again. This is the last known state." : seen.note}
      </p>
      {data.owner_access && data.session === null && <SignIn onDone={reread} />}
      {data.session !== null && data.state !== "OFF" && data.state !== "DIRECTORY_IN_USE" && (
        <Conversation
          key={data.session.session_id}
          session={data.session}
          canAsk={ASKS.includes(data.state) && !lost}
          standing={data.window?.standing}
          context={context}
          typed={typed}
          setTyped={setTyped}
        />
      )}
    </>
  );
}

function Roles({ data }: { data: AgentImprovementResponse }) {
  const { roles, evidence_as_of } = data.projection;
  return (
    <>
      <DataTable label="Recorded specialist roles" headers={["Role", "Asked", "Used", "Skipped", "Refused", "Failed", "Not known", "Question"]}>
        {Object.entries(roles).map(([role, row]) => (
          <tr key={role}>
            <td>
              {row.name} <Token>{role}</Token>
            </td>
            <td className="num">{row.requested}</td>
            <td className="num">{row.consumed}</td>
            <td className="num">{row.skipped}</td>
            <td className="num">{row.refused}</td>
            <td className="num">{row.failed}</td>
            <td className="num">{row.unknown}</td>
            <td>
              <AskHermes view="role" id={role} />
            </td>
          </tr>
        ))}
      </DataTable>
      <p className="muted">
        The records name each role and its results. They name no link between two roles, so none is drawn here.
      </p>
      <Source name="projection file of the improvement command" last={utc(evidence_as_of)} />
    </>
  );
}

function RolesTab() {
  const roles: UseQueryResult<AgentImprovementResponse> = useQuery(hermesRolesQuery);
  return (
    <Panel title="Specialist roles, as recorded">
      <Notice>
        <strong>Recorded results of earlier cases.</strong> No role is running now, and none has the right to act.
      </Notice>
      {notConfigured(roles) ? (
        <NotConfigured what="The record of the specialist roles" flag="--agent-improvement-projection" />
      ) : (
        <QueryState query={roles} label="specialist roles">
          {(data): ReactNode => <Roles data={data} />}
        </QueryState>
      )}
    </Panel>
  );
}

const HERMES_TABS = [
  ["conversation", "Conversation"],
  ["assessments", "Recorded assessments"],
  ["roles", "Specialist roles"],
] as const;

export function HermesWorkspace() {
  const tab = useTab(HERMES_TABS.map(([name]) => name));
  return (
    <>
      <Tabs label="Parts of Hermes" tabs={HERMES_TABS} active={tab} />
      {tab === "conversation" && <ConversationTab />}
      {tab === "assessments" && <HermesView />}
      {tab === "roles" && <RolesTab />}
    </>
  );
}
