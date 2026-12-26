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
  type PaperPerformance,
  type PaperRisk,
  type PaperSummary,
  type ResearchLoopResponse,
} from "../api";
import {
  age,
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
  StatusPill,
  Token,
  unknownValue,
  utc,
  Value,
  word,
} from "../ui";
import { EquityChart, NO_PRICE } from "./paper";

// ---------------------------------------------------------------------------
// Views (semantics carried over unchanged from the WP171/WP173 cockpit)
// ---------------------------------------------------------------------------

/** What this account may do and how old its records are. Three separate facts, none of them a permission. */
function AuthorityStrip({
  paper,
  receipt,
  performance,
  limit,
}: {
  paper: PaperSummary;
  receipt: string | null;
  performance: PaperPerformance | undefined;
  limit: number | undefined;
}) {
  const [last, read] = [paper.last_market_receive_ns, performance?.head.verified_at_ns];
  const old = age(last, read);
  const late = last !== null && read !== undefined && limit !== undefined && read - last > limit;
  const kind = performance?.run_report?.labels?.market_source;
  return (
    <dl className="strip" aria-label="Authority and age of the records">
      <div>
        <dt>Paper control</dt>
        <dd>
          <StatusPill tone={paper.control_state === "RUNNING" ? "success" : "warning"}>{paper.control_state}</StatusPill>
        </dd>
      </div>
      <div>
        <dt>Reconciliation</dt>
        <dd>
          <StatusPill tone={paper.reconciliation_state === "OK" ? "success" : "danger"}>{paper.reconciliation_state}</StatusPill>
        </dd>
      </div>
      <div>
        <dt>Last paper market record</dt>
        <dd>
          {utc(last) ?? "None recorded"} {old !== null && <StatusPill tone={late ? "warning" : "neutral"}>{late ? `Old: ${old}` : `${old} old`}</StatusPill>}
        </dd>
      </div>
      <div>
        <dt>Last market-truth receipt</dt>
        <dd>{utc(receipt) ?? receipt ?? "None recorded"}</dd>
      </div>
      {kind !== undefined && (
        <div>
          <dt>Market data of the run</dt>
          <dd>
            <StatusPill tone={kind.includes("SYNTHETIC") ? "warning" : "neutral"}>{kind}</StatusPill>
          </dd>
        </div>
      )}
    </dl>
  );
}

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

function RiskAndGaps({ risk, performance }: { risk: UseQueryResult<PaperRisk>; performance: PaperPerformance }) {
  const { gaps } = performance;
  return (
    <Panel title="Risk and gaps">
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
              <dt>Latest risk decision</dt>
              <dd>
                <Value shown={word(data.latest_decision?.result, "none recorded")} />
              </dd>
            </div>
            <div>
              <dt>Denied orders</dt>
              <dd>{data.deny_count}</dd>
            </div>
          </dl>
        )}
      </QueryState>
      <dl className="facts">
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
        <div>
          <dt>New orders</dt>
          <dd>{gaps.orders_blocked ? <StatusPill tone="warning">Blocked until each position has a price</StatusPill> : "Not blocked by a gap"}</dd>
        </div>
      </dl>
      <Source name="verified paper journal" last={`${performance.head.sequence}, ${utc(performance.head.event_time_ns) ?? "time unknown"}`} />
    </Panel>
  );
}

function LoopSummary({ loop }: { loop: UseQueryResult<ResearchLoopResponse> }) {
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
                  <dt>Condition</dt>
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
              receipt={overview.isError ? "Source failed" : (overview.data?.market_truth.latest_received_at ?? null)}
              performance={now}
              limit={risk.isError ? undefined : risk.data?.limits.max_market_data_age_ns}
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
          {(data) => <RiskAndGaps risk={risk} performance={data} />}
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
