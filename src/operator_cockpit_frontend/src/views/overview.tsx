import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { Link } from "react-router";
import {
  type AuditItem,
  type ListResponse,
  overviewEventsQuery,
  overviewLoopQuery,
  overviewPaperQuery,
  overviewPerformanceQuery,
  overviewQuery,
  overviewRiskQuery,
  overviewPositionsQuery,
  type PaperPerformance,
  type PaperPosition,
  type PaperRisk,
  type PaperSummary,
  type ResearchLoopResponse,
} from "../api";
import {
  AskHermes,
  decimal,
  isEmptyList,
  KeyFigure,
  NotConfigured,
  notConfigured,
  Panel,
  percent,
  QueryState,
  SafeError,
  Source,
  age,
  StatusPill,
  Token,
  unknownValue,
  utc,
  Value,
} from "../ui";
import { AuthorityStrip, EquityChart, NO_PRICE, OrderCheck, PaidForPositions } from "./paper";

// ---------------------------------------------------------------------------
// Views (semantics carried over unchanged from the WP171/WP173 cockpit)
// ---------------------------------------------------------------------------

function KeyFacts({ paper, performance, failed }: { paper: PaperSummary; performance: PaperPerformance | undefined; failed: boolean }) {
  const known = performance?.points.filter((point) => point.equity !== null) ?? [];
  const last = known[known.length - 1];
  const fall = performance?.drawdown ?? null;
  return (
    <dl className="figures" aria-label="Key facts of the simulated paper account">
      <KeyFigure label="Equity" shown={decimal(paper.equity, NO_PRICE)} unit="pUSD">
        {paper.equity === null && last !== undefined
          ? `Last known ${decimal(last.equity, NO_PRICE).text} pUSD at ${utc(last.time_ns)}`
          : "Cash and positions at the recorded price"}
      </KeyFigure>
      <KeyFigure label="Realized result" shown={decimal(paper.realized_pnl, "not recorded", { plus: true })} unit="pUSD">
        Closed positions, after recorded fees
      </KeyFigure>
      <KeyFigure label="Unrealized result" shown={decimal(paper.unrealized_pnl, NO_PRICE, { plus: true })} unit="pUSD">
        Open positions against their cost
      </KeyFigure>
      <KeyFigure
        label="Largest fall from a high"
        shown={fall === null ? unknownValue(failed ? "source failed" : "no known equity yet") : decimal(fall.amount, "not recorded")}
        unit="pUSD"
      >
        {fall === null
          ? "Needs one point with a price"
          : fall.state === "LOWER_BOUND"
            ? `At least this much: ${fall.unknown_points} points have no price`
            : `Complete over ${fall.known_points} points`}
      </KeyFigure>
      <KeyFigure label="Free cash" shown={decimal(paper.free_cash, "not recorded")} unit="pUSD">
        {`${decimal(paper.reserved_cash, "not recorded").text} pUSD reserved for open orders`}
      </KeyFigure>
    </dl>
  );
}

function RiskAndGaps({
  risk,
  positions,
  performance,
}: {
  risk: UseQueryResult<PaperRisk>;
  positions: UseQueryResult<ListResponse<PaperPosition>>;
  performance: PaperPerformance;
}) {
  const { gaps } = performance;
  return (
    <Panel title="Risk and gaps">
      <dl className="facts">
        <div>
          <dt>Paid for open positions</dt>
          <dd>
            <PaidForPositions positions={positions} />
          </dd>
        </div>
        <div>
          <dt>Held positions without a price</dt>
          <dd>
            {gaps.positions_without_price.length === 0 ? (
              "0"
            ) : (
              <StatusPill tone="warning">{gaps.positions_without_price.length} without a price</StatusPill>
            )}
          </dd>
        </div>
        <div>
          <dt>Assets in a gap now</dt>
          <dd>{gaps.gapped_assets.length}</dd>
        </div>
      </dl>
      <QueryState query={risk} label="paper risk">
        {(data) => (
          <dl className="facts">
            <div>
              <dt>Open orders</dt>
              <dd>
                {data.utilization.open_orders} of {data.utilization.max_open_orders} allowed
              </dd>
            </div>
            <div>
              <dt>Last recorded order check</dt>
              <dd>
                <OrderCheck risk={data} />
              </dd>
            </div>
            <div>
              <dt>Denied orders</dt>
              <dd>{data.deny_count}</dd>
            </div>
          </dl>
        )}
      </QueryState>
      <Source name="verified paper journal" last={`${performance.head.sequence}, ${utc(performance.head.event_time_ns) ?? "time unknown"}`} />
    </Panel>
  );
}

function LoopSummary({ loop }: { loop: UseQueryResult<ResearchLoopResponse> }) {
  const late = age(Date.parse(loop.data?.status.next_tick_utc ?? "") * 1e6, loop.dataUpdatedAt * 1e6);
  return (
    <Panel title="Research loop">
      {notConfigured(loop) ? (
        <NotConfigured what="The research cycle" flag="--research-status" />
      ) : (
        <QueryState query={loop} label="research cycle status">
          {({ status, condition }) => (
            <>
              <dl className="facts">
                <div>
                  <dt>Recorded condition</dt>
                  <dd>
                    <StatusPill tone={condition === "RUNNING" ? "success" : "warning"}>{condition}</StatusPill>
                  </dd>
                </div>
                <div>
                  <dt>Last tick</dt>
                  <dd>
                    <Token>{status.tick.code === null ? status.tick.status : `${status.tick.status}, ${status.tick.code}`}</Token>
                  </dd>
                </div>
                {condition === "RUNNING" && (
                  <div>
                    <dt>Next tick due</dt>
                    <dd>
                      {utc(status.next_tick_utc) ?? "not recorded"}
                      {late !== null && `, ${late} before this read; one tick may take 95 minutes`}
                    </dd>
                  </div>
                )}
                <div>
                  <dt>Ideas with a known end</dt>
                  <dd>
                    {status.ideas.ended} of {status.ideas.seen}
                  </dd>
                </div>
                <div>
                  <dt>Exploratory entries</dt>
                  <dd>
                    <Value shown={percent(status.paper?.explore_entries, status.paper?.entries, "no filled entry")} />
                    {status.paper !== null && ` of ${status.paper.entries} filled entries`}
                  </dd>
                </div>
              </dl>
              <Source name="local research cycle, recorded and not verified here" last={utc(status.as_of)} />
            </>
          )}
        </QueryState>
      )}
    </Panel>
  );
}

function LatestEvents({ events }: { events: UseQueryResult<ListResponse<AuditItem>> }) {
  return (
    <Panel title="Latest recorded events">
      <QueryState query={events} label="recorded events" isEmpty={isEmptyList}>
        {(data) => (
          <>
            <ol className="events">
              {data.items.slice(0, 6).map((item, index) => (
                <li key={(item.record_id || item.source) + index}>
                  <span className="event-time">{utc(item.occurred_at) ?? (item.occurred_at || "No time recorded")}</span>
                  <span className="event-kind">{item.kind}</span>
                  <span className="event-status">{item.status}</span>
                </li>
              ))}
            </ol>
            <p className="source-line">
              Source: experiment registry and market truth, newest first. <Link to="/audit">All recent records</Link>
            </p>
          </>
        )}
      </QueryState>
    </Panel>
  );
}

export function OverviewView() {
  const overview = useQuery(overviewQuery);
  const paper = useQuery(overviewPaperQuery);
  const performance = useQuery(overviewPerformanceQuery);
  const risk = useQuery(overviewRiskQuery);
  const positions = useQuery(overviewPositionsQuery);
  const loop = useQuery(overviewLoopQuery);
  const events = useQuery(overviewEventsQuery);
  // After a failed refresh an old answer must not stand here as the age of the records or as a fall.
  const now = performance.isError ? undefined : performance.data;
  return (
    <div className="overview">
      <QueryState query={paper} label="paper account">
        {(data) => (
          <>
            <AuthorityStrip
              paper={data}
              performance={performance}
              risk={risk}
              receipt={
                overview.isError
                  ? "Source failed"
                  : overview.data === undefined
                    ? "Loading…"
                    : (utc(overview.data.market_truth.latest_received_at) ?? overview.data.market_truth.latest_received_at ?? "None recorded")
              }
            />
            <KeyFacts paper={data} performance={now} failed={performance.isError} />
          </>
        )}
      </QueryState>
      {overview.isError && (
        <div>
          <p className="muted">The market-truth and experiment summary failed. The paper account below does not depend on it.</p>
          <SafeError error={overview.error} />
        </div>
      )}
      <div className="overview-grid">
        <QueryState query={performance} label="paper performance">
          {(data) => <EquityChart performance={data} />}
        </QueryState>
        <QueryState query={performance} label="gaps of the paper account">
          {(data) => <RiskAndGaps risk={risk} positions={positions} performance={data} />}
        </QueryState>
        <LatestEvents events={events} />
        <LoopSummary loop={loop} />
      </div>
      <p className="page-foot">
        <AskHermes view="overview">Ask Hermes about this overview</AskHermes>
      </p>
    </div>
  );
}
