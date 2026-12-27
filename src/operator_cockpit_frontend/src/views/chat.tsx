import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { queryOptions, useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { type AgentImprovementResponse, hermesRolesQuery } from "../api";
import {
  CHAT_END_STATES,
  ChatApiError,
  type ChatAttempt,
  type ChatContext,
  type ChatErrorCode,
  chatHistory,
  type ChatMode,
  type ChatRecord,
  type ChatSession,
  chatStatus,
  type ChatStatus,
  contextOf,
  fateUnknown,
  followRequest,
  nextAttempt,
  repeats,
  sendQuestion,
  signIn,
  signOut,
  stopRequest,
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

const statusQuery = queryOptions({
  queryKey: ["cc", "hermes", "conversation", "status"] as const,
  queryFn: ({ signal }) => chatStatus(signal),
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
  PROVIDER_ROUTE: ["A model for the conversation", "No package has authorized one. It needs a work package and an order of the owner; no option turns it on."],
  OFFLINE_TEST_FLAG: ["Offline test", "Start with --chat-offline-test. The pinned Hermes then runs without a model and answers from a fixed test."],
};
const STATE_WORDS: Record<ChatStatus["state"], [string, string]> = {
  OFF: ["Off", "The conversation is not set up on this server."],
  DIRECTORY_IN_USE: ["Folder in use", "Another Control Center holds the folder of the records, or the folder is not private."],
  RUNTIME_MISSING: ["Hermes missing", "The pinned Hermes was not found, or it is not the exact version."],
  PROVIDER_NOT_AUTHORIZED: ["No model authorized", "Everything is in place but a model. Nobody has authorized one, so no question is accepted."],
  OFFLINE_TEST: ["Offline test", "The pinned Hermes runs, but no model answers. Replies come from a fixed test and repeat facts of this page."],
};

function StatePanel({ status }: { status: ChatStatus }) {
  const [name, words] = STATE_WORDS[status.state];
  return (
    <section className="chat-state" aria-label="State of the conversation">
      <p>
        <StatusPill tone="warning">{name}</StatusPill> {words}
      </p>
      {status.prerequisites !== null && status.state !== "OFFLINE_TEST" && (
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

function SignIn({ onDone }: { onDone: () => void }) {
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
      <p className="muted">This sign-in opens the conversation only. It gives no right to any command of the bot.</p>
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
  NUMBER_WITHOUT_EVIDENCE: "The reply gave a number without naming a fact for it.",
  NUMBER_NOT_GROUNDED: "The reply gave a number that is in none of its facts.",
  CLAIMS_AN_ACTION: "The reply said that something was carried out. Hermes cannot do that.",
  SECRET_IN_REPLY: "The reply held something that looks like a secret.",
};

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

function Answer({ record }: { record: ChatRecord }) {
  const { answer, proposal } = record;
  const time = utc(record.states[record.states.length - 1].at_ns) ?? record.request_id;
  if (answer === null) return null;
  return (
    <div className="answer">
      <p className="answer-text">{answer.summary}</p>
      {answer.evidence.length > 0 && (
        <DataTable label={`Facts behind the answer of ${time}`} headers={["Fact", "Value", "Source", "Recorded at"]}>
          {answer.evidence.map((fact) => (
            <tr key={fact.id}>
              <td>{fact.label}</td>
              <td className="num">
                <Value shown={word(fact.value, fact.reason ?? "not recorded")} />
              </td>
              <td>
                {fact.source}, {fact.kind === "VERIFIED" ? "verified store" : "recorded, not verified here"}
              </td>
              <td>{fact.as_of === null ? "No time recorded" : (utc(fact.as_of) ?? fact.as_of)}</td>
            </tr>
          ))}
        </DataTable>
      )}
      <List title="Not known" items={answer.unknowns} />
      <List title="Assumed" items={answer.assumptions} />
      <List title="What speaks against it" items={answer.challenge === null ? [] : [answer.challenge]} />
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

function Turn({ record, onStop }: { record: ChatRecord; onStop: (() => void) | null }) {
  const ended = CHAT_END_STATES.some((state) => state === record.state);
  const last = record.states[record.states.length - 1];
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
        <StatusPill tone={record.state === "ANSWERED" ? "success" : ended ? "warning" : "neutral"}>{STATE_TEXT[record.state]}</StatusPill>
        <span>{utc(last.at_ns)}</span>
        {record.fact_count !== null && <span>{record.fact_count} facts given</span>}
        {record.profile === "OFFLINE_TEST_TRANSPORT" && <span>Offline test: no model answered</span>}
        {onStop !== null && (
          <Button variant="link" onClick={onStop}>
            Stop this question
          </Button>
        )}
      </p>
      {record.reason !== null && record.state !== "INTERRUPTED" && (
        <p className="muted">
          {REFUSAL_WORDS[record.reason] ?? "The run ended without a usable reply."} <Token>{record.reason}</Token>
        </p>
      )}
      <Answer record={record} />
    </li>
  );
}

type Typed = { question: string; mode: ChatMode; attempt: ChatAttempt | null };

function Conversation({
  session,
  canAsk,
  context,
  typed,
  setTyped,
}: {
  session: ChatSession;
  canAsk: boolean;
  context: ChatContext | null;
  typed: Typed;
  setTyped: (change: (now: Typed) => Typed) => void;
}) {
  const queryClient = useQueryClient();
  const history = useQuery(historyQuery);
  const [chosen, setChosen] = useState<string | "NEW" | null>(null);
  const { question, mode, attempt } = typed;
  const [live, setLive] = useState<ChatRecord | null>(null);
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState<ChatErrorCode | null>(null);
  const [stopLost, setStopLost] = useState(false);
  const [gaveUp, setGaveUp] = useState(false);
  const reread = () => queryClient.invalidateQueries({ queryKey: ["cc", "hermes", "conversation"] });

  const stored = history.data?.items ?? [];
  const records = live === null || stored.some((record) => record.request_id === live.request_id && CHAT_END_STATES.some((s) => s === record.state))
    ? stored
    : [live, ...stored.filter((record) => record.request_id !== live.request_id)];
  const open = records.find((record) => !CHAT_END_STATES.some((state) => state === record.state));
  const openId = open?.request_id ?? null;
  // Newest conversation first, each with its first question.
  const talks = [...new Map(records.map((record) => [record.conversation_id, record] as const)).values()];
  const talk = chosen === "NEW" ? null : (chosen ?? records[0]?.conversation_id ?? null);
  const turns = records.filter((record) => record.conversation_id === talk).reverse();

  useEffect(() => {
    if (openId === null) return;
    const left = new AbortController();
    setGaveUp(false);
    followRequest(openId, left.signal, setLive)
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
      setLive(record);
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
    stopRequest(requestId, session.csrf).then(setLive, (error) => (fateUnknown(codeOf(error)) ? setStopLost(true) : setFailed(codeOf(error))));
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
              <Turn key={record.request_id} record={record} onStop={record.request_id === openId ? () => stop(record.request_id) : null} />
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
            The page stopped asking after 150 seconds. Use Refresh to look again; the question is not sent a second time.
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
            <button type="submit" className="btn btn-primary" disabled={!canAsk || sending || openId !== null || question.trim() === ""}>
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
  const status = useQuery(statusQuery);
  const [query] = useSearchParams();
  const context = contextOf(query.get("view"), query.get("id"));
  const [failed, setFailed] = useState<ChatErrorCode | null>(null);
  // Held here, so that a session that ends takes no text with it.
  const [typed, setTyped] = useState<Typed>({ question: "", mode: "ASK", attempt: null });
  const reread = () => void queryClient.invalidateQueries({ queryKey: ["cc", "hermes", "conversation"] });
  const leave = (session: ChatSession) => {
    setFailed(null);
    signOut(session.csrf).then(reread, (error) => {
      setFailed(codeOf(error));
      reread();
    });
  };
  if (status.data === undefined) {
    return status.isError ? <Failure code={codeOf(status.error)} /> : <StateSurface kind="loading">Loading the conversation…</StateSurface>;
  }
  const { data } = status;
  return (
    <>
      <StatePanel status={data} />
      {failed !== null && <Failure code={failed} />}
      {data.owner_access && data.session === null && <SignIn onDone={reread} />}
      {data.session !== null && (
        <>
          <p className="session-line">
            Signed in as {data.session.owner_id}, at the latest until {utc(data.session.ends_at) ?? data.session.ends_at}.{" "}
            <Button variant="link" onClick={() => data.session !== null && leave(data.session)}>
              Sign out
            </Button>
          </p>
          {(data.state === "OFFLINE_TEST" || data.state === "PROVIDER_NOT_AUTHORIZED" || data.state === "RUNTIME_MISSING") && (
            <Conversation
              key={data.session.session_id}
              session={data.session}
              canAsk={data.state === "OFFLINE_TEST"}
              context={context}
              typed={typed}
              setTyped={setTyped}
            />
          )}
        </>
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
