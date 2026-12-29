import { type ReactNode, useMemo, useState } from "react";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import {
  type ClosedCycle,
  type Health,
  isPaperSystem,
  type ListResponse,
  type OfCycle,
  type PaperAccountState,
  paperFillsQuery,
  paperGatewayAuditQuery,
  paperGatewayStatusQuery,
  paperHealthQuery,
  paperLoopQuery,
  paperOrdersQuery,
  type PaperPerformance,
  paperPerformanceQuery,
  type PaperPoint,
  type PaperPosition,
  paperPositionsQuery,
  type PaperRisk,
  paperRiskQuery,
  type PaperRunReport,
  type PaperSummary,
  paperSummaryQuery,
} from "../api";
import { TimeChart } from "../charts";
import {
  age,
  AskHermes,
  DataTable,
  decimal,
  falls,
  isEmptyList,
  KeyFigure,
  NotConfigured,
  Notice,
  Panel,
  percent,
  type PlotPoint,
  QueryState,
  Source,
  StateSurface,
  StatusPill,
  Tabs,
  Token,
  total,
  unknownValue,
  useTab,
  utc,
  Value,
  word,
} from "../ui";
import { RecordedGatewayEventsPanel, RecordedGatewayPanel } from "./ops";

export const NO_PRICE = "a held position has no price";
const reasonOf = (point: PaperPoint) => (point.reason === "HELD_POSITION_WITHOUT_PRICE" ? NO_PRICE : (point.reason ?? "not recorded"));

const SYSTEM_WORDS: Record<string, string> = {
  CONFIGURED: "The paper system is set up and its record is not valid yet.",
  WAITING_FOR_RECORD: "The paper system waits for the record of the owner. Nothing runs and nothing is simulated.",
  IDLE: "The paper system works and waits for its next cycle.",
  RUNNING: "A paper cycle is running.",
  PAUSED: "No new entries. Held positions may still be closed.",
  REFUSED: "A part of the paper system refused to go on.",
  STOPPED: "The operator stopped the paper system.",
  ENDED: "The record of the owner has ended.",
  STALE: "The paper system has not reported for more than three minutes. What stands here is old.",
  FAILED: "The state of the paper system cannot be read, or one of its services or its stream is missing.",
};

/** True once the server has named a checked account to show. Without one the amounts are left out; they are never shown as zero. */
export const hasAccount = (health: Health | undefined) =>
  health !== undefined &&
  (health.paper_system === undefined ||
    health.paper_system.kind !== "CYCLES" ||
    health.paper_system.account === "CLOSED_CYCLE" ||
    health.paper_system.account === "HISTORICAL");

/** An answer about another cycle than the one named above it counts as not there yet; the next refresh brings both together. */
export function ofCycle<T extends OfCycle>(query: UseQueryResult<T>, state: PaperAccountState | undefined): UseQueryResult<T> {
  if (state?.kind !== "CYCLES" || query.data === undefined || query.data.cycle === state.cycle) return query;
  return { ...query, data: undefined, isPending: true } as unknown as UseQueryResult<T>;
}

/** Which account stands below, how far it has come, and what still runs. */
export function AccountState({ health, failed }: { health: Health | undefined; failed: boolean }) {
  const state = health?.paper_system;
  if (health === undefined) {
    if (failed) return <Notice>The state of the paper system could not be read, so no amount is shown.</Notice>;
    return <StateSurface kind="loading">Loading the state of the paper account…</StateSurface>;
  }
  return (
    <>
      {failed && <Notice>The state of the paper system could not be read again. What stands here is the last known state; it may have stopped since.</Notice>}
      {state !== undefined && state.kind === "CYCLES" && <CycleAccount state={state} />}
    </>
  );
}

function CycleAccount({ state }: { state: PaperAccountState }) {
  const good = state.system === "RUNNING" || state.system === "IDLE";
  const data = state.source_label === "REAL_PUBLIC_DATA" ? "Real public data" : state.source_label === "FIXTURE" ? "Invented test data" : "Source of the data not known";
  return (
    <Panel title="Autonomous paper account">
      <p role="status">
        <StatusPill tone={good ? "neutral" : "warning"}>{state.system}</StatusPill> {SYSTEM_WORDS[state.system] ?? "This state has no words here yet."}
        {state.reason !== null && (
          <>
            {" "}
            Reason: <Token>{state.reason}</Token>
          </>
        )}
      </p>
      {state.account === "EMPTY" && <StateSurface kind="empty">No paper cycle has closed yet, so there is no account to show.</StateSurface>}
      {state.account === "FAILED" && (
        <StateSurface kind="error">The last closed cycle could not be verified. No amount is shown, also not that of an earlier cycle.</StateSurface>
      )}
      {state.cycle !== null && (
        <dl className="facts">
          <div>
            <dt>{state.account === "HISTORICAL" ? "Historical, last closed cycle" : "Shown below, last closed cycle"}</dt>
            <dd>
              {state.cycle}, closed at {utc(state.closed_at_ns) ?? "an unknown time"}
            </dd>
          </div>
          <div>
            <dt>Running now</dt>
            <dd>{state.active_cycle === null ? "No cycle" : `Cycle ${state.active_cycle}, not in the amounts below`}</dd>
          </div>
          <div>
            <dt>Data and execution</dt>
            <dd>{data}, simulated execution</dd>
          </div>
        </dl>
      )}
    </Panel>
  );
}

/** The equity of the account after each closed cycle; the charts of the account itself reach back only to the opening of one cycle. */
export function CycleEquity({ rows }: { rows: readonly ClosedCycle[] }) {
  const points = useMemo(() => rows.map((row) => ({ sequence: row.cycle, time_ns: row.at_ns, value: row.equity })), [rows]);
  if (rows.length === 0) return null;
  return <TimeChart title="Equity after each closed cycle" unit="pUSD" points={points} reasonAt={() => NO_PRICE} />;
}

const SHOWN_CYCLES = 50; // the page draws this again every few seconds; the chart keeps every row

function CycleHistory({ state }: Shown) {
  const loop = useQuery(paperLoopQuery);
  const rows = loop.data !== undefined && isPaperSystem(loop.data) ? (loop.data.history ?? []) : [];
  if (loop.isError) return <StateSurface kind="error">The closed cycles could not be read, so none is shown.</StateSurface>;
  if (rows.length === 0 || rows[rows.length - 1].cycle !== state?.cycle) return null; // the state above says why, or the two answers are of different cycles
  return (
    <>
      <CycleEquity rows={rows} />
      <Panel title="Closed paper cycles">
        <DataTable label="Closed paper cycles" headers={["Cycle", "Closed at", "Orders / fills in it", "Fees in it (pUSD)", "Cash after it (pUSD)", "Realized so far (pUSD)", "Unrealized (pUSD)", "Equity (pUSD)"]}>
          {rows.slice(-SHOWN_CYCLES).reverse().map((row) => (
            <tr key={row.cycle}>
              <td className="num">{row.cycle}</td>
              <td>{utc(row.at_ns) ?? "time unknown"}</td>
              <td className="num">
                {row.orders} / {row.fills}
              </td>
              <td className="num">
                <Value plain shown={decimal(row.fees, "not recorded")} />
              </td>
              <td className="num">
                <Value shown={decimal(row.cash, "not recorded")} />
              </td>
              <td className="num">
                <Value shown={decimal(row.realized, "not recorded", { plus: true })} />
              </td>
              <td className="num">
                <Value shown={decimal(row.unrealized, NO_PRICE, { plus: true })} />
              </td>
              <td className="num">
                <Value shown={decimal(row.equity, NO_PRICE)} />
              </td>
            </tr>
          ))}
        </DataTable>
        {rows.length > SHOWN_CYCLES && (
          <p className="muted">
            The newest {SHOWN_CYCLES} of {rows.length} recorded cycles.
          </p>
        )}
        <Source name="verified journal of the paper system, simulated" last={`cycle ${rows[rows.length - 1].cycle}`} />
      </Panel>
    </>
  );
}

/** What this account may do and how old its records are, the most limiting fact first. None of them is a permission. */
export function AuthorityStrip({
  paper,
  performance,
  risk,
  receipt,
}: {
  paper: PaperSummary;
  performance: UseQueryResult<PaperPerformance>;
  risk: UseQueryResult<PaperRisk>;
  receipt?: string;
}) {
  // After a failed refresh an old answer must not stand here as the present state.
  const now = performance.isError ? undefined : performance.data;
  const limit = risk.isError ? undefined : risk.data?.limits.max_market_data_age_ns;
  const [last, read] = [paper.last_market_receive_ns, now?.head.read_at_ns];
  const old = age(last, read);
  const late = last !== null && read !== undefined && limit !== undefined && read - last > limit;
  // The store of a stopped or ended system still ends with the word RUNNING; that was so then and is not the present.
  const past = paper.account === "HISTORICAL";
  const good = now !== undefined && !now.gaps.orders_blocked && !late && !past ? "success" : "neutral";
  const kind = now?.run_report?.labels?.market_source;
  return (
    <dl className="strip" aria-label="Authority and age of the records">
      <div>
        <dt>New orders</dt>
        <dd>
          {past ? (
            "None, this account is historical"
          ) : now === undefined ? (
            performance.isError ? "Source failed" : "Loading…"
          ) : now.gaps.orders_blocked ? (
            <StatusPill tone="warning">{`Blocked: ${now.gaps.positions_without_price.length} ${now.gaps.positions_without_price.length === 1 ? "position has" : "positions have"} no price`}</StatusPill>
          ) : (
            "Not blocked by a gap"
          )}
        </dd>
      </div>
      {kind !== undefined && (
        <div>
          <dt>Market data of the run</dt>
          <dd>{kind.includes("SYNTHETIC") ? <StatusPill tone="warning">SYNTHETIC, invented for tests</StatusPill> : <Token>{kind}</Token>}</dd>
        </div>
      )}
      <div>
        <dt>Last paper market record</dt>
        <dd>
          {utc(last) ?? "None recorded"}{" "}
          {old !== null && !risk.isPending && <StatusPill tone={late ? "warning" : "neutral"}>{late ? `Old: ${old}` : `${old} old`}</StatusPill>}
        </dd>
      </div>
      <div>
        <dt>{past ? "Paper control at its end" : "Paper control"}</dt>
        <dd>
          <StatusPill tone={paper.control_state === "RUNNING" ? good : "warning"}>{paper.control_state}</StatusPill>
        </dd>
      </div>
      <div>
        <dt>{past ? "Reconciliation at its end" : "Reconciliation"}</dt>
        <dd>
          <StatusPill tone={paper.reconciliation_state === "OK" ? good : "danger"}>{paper.reconciliation_state}</StatusPill>
        </dd>
      </div>
      {receipt !== undefined && (
        <div>
          <dt>Last market-truth receipt</dt>
          <dd>{receipt}</dd>
        </div>
      )}
    </dl>
  );
}

/** What one order check said and when. It is no permission for the next order. */
export function OrderCheck({ risk }: { risk: PaperRisk }) {
  const check = risk.latest_decision;
  return check === null ? <Value shown={unknownValue("none recorded")} /> : <>{`${check.result}, at ${utc(check.decided_time_ns) ?? "an unknown time"}`}</>;
}

/** The exact sum of the recorded costs. A list that is cut has no sum. */
export function PaidForPositions({ positions }: { positions: UseQueryResult<ListResponse<PaperPosition>> }) {
  if (positions.data === undefined || positions.isError) return <>{positions.isError ? "Source failed" : "Loading…"}</>;
  const { items, count, limit } = positions.data;
  const open = items.filter((item) => Number(item.quantity) !== 0);
  const sum = count < limit ? total(open.map((item) => item.cost_basis)) : null;
  return (
    <>
      <Value shown={decimal(sum, "the list is not complete")} unit="pUSD" /> {sum !== null && `in ${open.length} positions`}
    </>
  );
}

type Measure = "equity" | "realized" | "unrealized" | "cash";
const MEASURES: readonly (readonly [Measure, string])[] = [
  ["equity", "Equity"],
  ["realized", "Realized result"],
  ["unrealized", "Unrealized result"],
  ["cash", "Cash"],
];
const seriesOf = (points: readonly PaperPoint[], measure: Measure): PlotPoint[] =>
  points.map((point) => ({ sequence: point.sequence, time_ns: point.time_ns, value: point[measure] }));

const thinnedNote = (performance: PaperPerformance) =>
  performance.thinned && `Drawn from ${performance.points.length} of ${performance.point_count} changes; a run with a gap keeps its gap.`;

export function EquityChart({ performance }: { performance: PaperPerformance }) {
  const points = useMemo(() => seriesOf(performance.points, "equity"), [performance.points]);
  return (
    <TimeChart
      title="Paper equity"
      unit={performance.unit}
      points={points}
      reasonAt={(index) => reasonOf(performance.points[index])}
      note={thinnedNote(performance)}
      thinned={performance.thinned}
    />
  );
}

function MeasureCharts({ performance }: { performance: PaperPerformance }) {
  const [measure, setMeasure] = useState<Measure>("equity");
  const points = useMemo(() => seriesOf(performance.points, measure), [performance.points, measure]);
  const under = useMemo(() => falls(seriesOf(performance.points, "equity")), [performance.points]);
  const reasonAt = (index: number) => reasonOf(performance.points[index]);
  const fall = performance.drawdown;
  return (
    <>
      <div className="choices" role="group" aria-label="Value to draw">
        {MEASURES.map(([name, label]) => (
          <button key={name} type="button" className="choice" aria-pressed={name === measure} onClick={() => setMeasure(name)}>
            {label}
          </button>
        ))}
      </div>
      <TimeChart
        title={MEASURES.find(([name]) => name === measure)?.[1] ?? "Equity"}
        unit={performance.unit}
        points={points}
        reasonAt={reasonAt}
        note={thinnedNote(performance)}
        thinned={performance.thinned}
      />
      <TimeChart
        title="Equity under its highest value so far"
        unit={performance.unit}
        points={under}
        thinned={performance.thinned}
        reasonAt={reasonAt}
        tone="fall"
        note={
          fall === null
            ? "No point has a known equity."
            : `The largest fall over all ${fall.known_points + fall.unknown_points} changes is ${decimal(fall.amount, "").text} pUSD (${
                percent(fall.share, 1, "no share: the high was not above zero").text
              } of the high)${fall.state === "LOWER_BOUND" ? "; it may be larger, because points without a price are not counted" : ""}.`
        }
      />
    </>
  );
}

const GAP_WORDS: Record<string, string> = {
  EMPTY_BOOK: "Book without any offer",
  EMPTY_BID: "Book without a buyer",
  EMPTY_ASK: "Book without a seller",
  CROSSED: "Crossed book",
  LOCKED: "Locked book",
  AWAITING_SNAPSHOT: "Waiting for a new full book",
  HEAL_HELD: "Good book held back until a new full one",
};

function GapsPanel({ performance }: { performance: PaperPerformance }) {
  const { gaps } = performance;
  const added = Object.entries(gaps.added_by_reason);
  return (
    <Panel title="Gaps in the market data of this run">
      <dl className="facts facts-wide">
        <div>
          <dt>Gaps that the source reported</dt>
          <dd>{gaps.source_gaps}</dd>
        </div>
        <div>
          <dt>Gaps that the runner added</dt>
          <dd>{added.reduce((sum, [, count]) => sum + count, 0)}</dd>
        </div>
        <div>
          <dt>Assets in a gap now</dt>
          <dd>{gaps.gapped_assets.length === 0 ? "0" : gaps.gapped_assets.map((asset) => <Token key={asset}>{asset}</Token>)}</dd>
        </div>
        <div>
          <dt>Held positions without a price</dt>
          <dd>{gaps.positions_without_price.length === 0 ? "0" : gaps.positions_without_price.map((asset) => <Token key={asset}>{asset}</Token>)}</dd>
        </div>
        <div>
          <dt>Rule for added gaps</dt>
          <dd>
            <Value shown={word(gaps.rule, "the journal holds no added gap")} />
          </dd>
        </div>
        <div>
          <dt>New orders</dt>
          <dd>{gaps.orders_blocked ? <StatusPill tone="warning">Blocked until each position has a price</StatusPill> : "Not blocked by a gap"}</dd>
        </div>
      </dl>
      <DataTable label="Added gaps by reason" headers={["Reason", "Gaps added"]}>
        {added.map(([reason, count]) => (
          <tr key={reason}>
            <td>
              {GAP_WORDS[reason] ?? reason} <Token>{reason}</Token>
            </td>
            <td className="num">{count}</td>
          </tr>
        ))}
      </DataTable>
      <Source name="verified paper journal" last={`${performance.head.sequence}, ${utc(performance.head.event_time_ns) ?? "time unknown"}`} />
    </Panel>
  );
}

const REPORT_STATE: Record<PaperRunReport["state"], string> = {
  MATCHES_STORE: "The report describes exactly this state of the store.",
  OLDER_THAN_STORE: "The report is older than the store; the store went on after it.",
  FOREIGN: "The report belongs to another store, so nothing of it is shown.",
  UNREADABLE: "The report cannot be read in its closed form, so nothing of it is shown.",
};

function ProgrammesPanel({ report }: { report: PaperRunReport | null }) {
  if (report === null) {
    return (
      <Panel title="Programmes of the run">
        <NotConfigured what="The run report" flag="--paper-report" />
      </Panel>
    );
  }
  const programmes = report.programmes ?? null;
  return (
    <Panel title="Programmes of the run">
      <p>
        <StatusPill tone={report.state === "MATCHES_STORE" ? "success" : "warning"}>{report.state}</StatusPill> {REPORT_STATE[report.state]}
      </p>
      {report.labels?.market_source?.includes("SYNTHETIC") && (
        <Notice>
          <strong>SYNTHETIC.</strong> The market data of this run are invented for tests. Nothing here is a result.
        </Notice>
      )}
      {programmes === null ? (
        report.programmes === null && <p className="muted">This run has no programmes.</p>
      ) : (
        <>
          <dl className="facts facts-wide">
            <div>
              <dt>Exploration share that was asked for</dt>
              <dd>{programmes.target_percent} % of the entries</dd>
            </div>
            <div>
              <dt>Exploration share that came out</dt>
              <dd>
                <Value shown={percent(programmes.explore_entries, programmes.entries, "no filled entry")} />
                {programmes.entries > 0 && ` (${programmes.explore_entries} of ${programmes.entries} entries)`}
              </dd>
            </div>
            <div>
              <dt>Upper bound for exploration</dt>
              <dd>{programmes.upper_percent} % of the entries</dd>
            </div>
            <div>
              <dt>Entries short of the share asked for</dt>
              <dd>{programmes.shortfall}</dd>
            </div>
          </dl>
          <DataTable label="Programmes of the run" headers={["Programme", "Closed positions", "Net of closed positions (pUSD)", "Worst single result (pUSD)"]}>
            {(["STANDARD", "EXPLORE"] as const).map((name) => (
              <tr key={name}>
                <td>{name === "STANDARD" ? "Standard" : "Exploration, uncertain signals on purpose"}</td>
                <td className="num">{programmes.closed[name]}</td>
                <td className="num">
                  <Value shown={programmes.closed[name] === 0 ? unknownValue("no closed position") : decimal(programmes.net[name], "not recorded", { plus: true })} />
                </td>
                <td className="num">
                  <Value
                    shown={programmes.closed[name] === 0 ? unknownValue("no closed position") : decimal(programmes.worst_result[name], "not recorded", { plus: true })}
                  />
                </td>
              </tr>
            ))}
          </DataTable>
          <p className="muted">These results come from the run report. They are parts of the account above and are not added to it.</p>
        </>
      )}
    </Panel>
  );
}

type Shown = { state: PaperAccountState | undefined };

function AccountFigures({ data }: { data: PaperSummary }) {
  return (
    <dl className="figures" aria-label="Simulated paper account">
      <KeyFigure label="Equity" shown={decimal(data.equity, NO_PRICE)} unit="pUSD" />
      <KeyFigure label="Realized result" shown={decimal(data.realized_pnl, "not recorded", { plus: true })} unit="pUSD" />
      <KeyFigure label="Unrealized result" shown={decimal(data.unrealized_pnl, NO_PRICE, { plus: true })} unit="pUSD" />
      <KeyFigure label="Free cash" shown={decimal(data.free_cash, "not recorded")} unit="pUSD" />
      <KeyFigure label="Reserved cash" shown={decimal(data.reserved_cash, "not recorded")} unit="pUSD" />
    </dl>
  );
}

function PerformanceTab({ state }: Shown) {
  const summary = ofCycle(useQuery(paperSummaryQuery), state);
  const performance = ofCycle(useQuery(paperPerformanceQuery), state);
  return (
    <>
      <QueryState query={summary} label="paper summary">
        {(data) => <AccountFigures data={data} />}
      </QueryState>
      <QueryState query={performance} label="paper performance">
        {(data) => (
          <>
            <MeasureCharts performance={data} />
            <div className="pair">
              <GapsPanel performance={data} />
              <ProgrammesPanel report={data.run_report} />
            </div>
          </>
        )}
      </QueryState>
      <p className="page-foot">
        <AskHermes view="paper">Ask Hermes about the paper account</AskHermes>
      </p>
    </>
  );
}

function OrdersTab({ state }: Shown) {
  const orders = ofCycle(useQuery(paperOrdersQuery), state);
  const fills = ofCycle(useQuery(paperFillsQuery), state);
  return (
    <>
      <QueryState query={orders} label="paper orders" isEmpty={isEmptyList}>
        {(data) => (
          <Panel title="Paper orders">
            <DataTable label="Paper orders" headers={["Order", "Side / Style", "Quantity", "Filled / Average price", "Status"]}>
              {data.items.map((item) => (
                <tr key={item.order_id}>
                  <td>
                    <Token>{item.order_id}</Token>
                  </td>
                  <td>
                    {item.side}
                    <br />
                    {item.order_style}
                  </td>
                  <td className="num">
                    <Value shown={decimal(item.quantity, "not recorded")} />
                  </td>
                  <td className="num">
                    <Value shown={decimal(item.filled_quantity, "not recorded")} />
                    <br />
                    <Value shown={decimal(item.average_fill_price, "nothing filled")} />
                  </td>
                  <td>
                    <StatusPill>{item.status}</StatusPill>
                  </td>
                </tr>
              ))}
            </DataTable>
          </Panel>
        )}
      </QueryState>
      <QueryState query={fills} label="simulated fills" isEmpty={isEmptyList}>
        {(data) => (
          <Panel title="Recent simulated fills">
            <p className="muted">Each cost is its own estimate in pUSD. They are shown side by side and not added. A minus means that the price moved in favour of the order.</p>
            <DataTable
              label="Recent simulated fills"
              headers={["Fill", "Side", "Quantity", "Price", "Fee", "Half spread", "Depth", "Delay", "Move against the fill"]}
            >
              {data.items.map((item) => (
                <tr key={item.fill_id}>
                  <td>
                    <Token>{item.fill_id}</Token>
                  </td>
                  <td>{item.side}</td>
                  {[item.quantity, item.price, item.fee, item.spread_cost, item.depth_slippage_cost, item.latency_cost].map((value, index) => (
                    <td key={index} className="num">
                      <Value plain shown={decimal(value, "not recorded")} />
                    </td>
                  ))}
                  <td className="num">
                    <Value plain shown={decimal(item.adverse_selection_cost, item.markout_status)} />
                  </td>
                </tr>
              ))}
            </DataTable>
          </Panel>
        )}
      </QueryState>
    </>
  );
}

function RiskPanel({ data }: { data: PaperRisk }) {
  const rows: [string, ReactNode][] = [
    ["Open orders", `${data.utilization.open_orders} of ${data.utilization.max_open_orders} allowed`],
    ["Reserved cash", <Value shown={decimal(data.utilization.reserved_cash, "not recorded")} unit="pUSD" />],
    ["Cash that always stays free", <Value shown={decimal(data.limits.minimum_free_cash_reserve, "not in this answer")} unit="pUSD" />],
    ["Limit for a loss in one session", <Value shown={decimal(data.limits.max_session_drawdown, "not in this answer")} unit="pUSD" />],
    ["Limit for a loss in one UTC day", <Value shown={decimal(data.limits.max_utc_day_loss, "not in this answer")} unit="pUSD" />],
    ["Limit for all positions together", <Value shown={decimal(data.limits.max_total_gross_exposure, "not in this answer")} unit="pUSD" />],
    ["Denied orders", data.deny_count],
    ["Last recorded order check", <OrderCheck risk={data} />],
    ["Reasons of that check", data.latest_decision?.reason_codes.join(", ") || "None"],
    ["Waiting for a resolution", data.resolution_pending.join(", ") || "None"],
  ];
  return (
    <Panel title="Paper risk limits">
      <dl className="facts facts-wide">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

function PositionsTab({ state }: Shown) {
  const risk = ofCycle(useQuery(paperRiskQuery), state);
  const positions = ofCycle(useQuery(paperPositionsQuery), state);
  return (
    <>
      <QueryState query={positions} label="paper positions" isEmpty={isEmptyList}>
        {(data) => (
          <Panel title="Paper positions">
            <DataTable label="Paper positions" headers={["Asset", "Quantity", "Cost (pUSD)", "Recorded price", "Value (pUSD)", "Realized result (pUSD)"]}>
              {data.items.map((item) => (
                <tr key={item.asset_id}>
                  <td>
                    <Token>{item.asset_id}</Token>
                  </td>
                  <td className="num">
                    <Value shown={decimal(item.quantity, "not recorded")} />
                  </td>
                  <td className="num">
                    <Value shown={decimal(item.cost_basis, "not recorded")} />
                  </td>
                  <td className="num">
                    <Value shown={decimal(item.mark, "no price now")} />
                  </td>
                  <td className="num">
                    <Value shown={decimal(item.marked_value, "no price now")} />
                  </td>
                  <td className="num">
                    <Value shown={decimal(item.realized_pnl, "not recorded", { plus: true })} />
                  </td>
                </tr>
              ))}
            </DataTable>
            <p>
              Paid for open positions: <PaidForPositions positions={positions} />.
            </p>
          </Panel>
        )}
      </QueryState>
      <QueryState query={risk} label="paper risk">
        {(data) => <RiskPanel data={data} />}
      </QueryState>
    </>
  );
}

function LiveTab() {
  const status = useQuery(paperGatewayStatusQuery);
  const audit = useQuery(paperGatewayAuditQuery);
  return (
    <>
      <Notice>
        <strong>Live trading is not authorized.</strong> This tab shows what the gateway recorded and has no control: nothing here can place,
        change or end an order.
      </Notice>
      <RecordedGatewayPanel status={status} />
      <RecordedGatewayEventsPanel audit={audit} />
    </>
  );
}

function PaperStrip({ state }: Shown) {
  const summary = ofCycle(useQuery(paperSummaryQuery), state);
  const performance = ofCycle(useQuery(paperPerformanceQuery), state);
  const risk = ofCycle(useQuery(paperRiskQuery), state);
  if (summary.data === undefined) return null; // the part below says that it loads or failed
  return <AuthorityStrip paper={summary.data} performance={performance} risk={risk} />;
}

const PAPER_TABS = [
  ["performance", "Performance"],
  ["orders", "Orders and fills"],
  ["positions", "Positions and risk"],
  ["live", "Live, read only"],
] as const;

export function PaperView() {
  const tab = useTab(PAPER_TABS.map(([name]) => name));
  const health = useQuery(paperHealthQuery);
  const state = health.data?.paper_system;
  const shown = hasAccount(health.data);
  return (
    <>
      <Tabs label="Parts of paper operations" tabs={PAPER_TABS} active={tab} />
      {tab !== "live" && <AccountState health={health.data} failed={health.isError} />}
      {tab !== "live" && shown && <PaperStrip state={state} />}
      {tab === "performance" && shown && state?.kind === "CYCLES" && <CycleHistory state={state} />}
      {tab === "performance" && shown && state?.kind === "CYCLES" && <h2 className="subsection-title">Inside the last closed cycle</h2>}
      {tab === "performance" && shown && <PerformanceTab state={state} />}
      {tab === "orders" && shown && <OrdersTab state={state} />}
      {tab === "positions" && shown && <PositionsTab state={state} />}
      {tab === "live" && <LiveTab />}
    </>
  );
}
