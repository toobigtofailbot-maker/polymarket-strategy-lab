import { Fragment, type ReactNode } from "react";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import {
  type AgentImprovementResponse,
  type AgentProjection,
  auditRecentQuery,
  type CapacityStatus,
  type EconomicFigure,
  type EconomicReview,
  type GatewayAuditItem,
  type GatewayStatus,
  healthQuery,
  isPaperSystem,
  opsHealthQuery,
  type ListResponse,
  type OpsActivePolicy,
  opsAgentImprovementQuery,
  opsGatewayAuditQuery,
  opsGatewayStatusQuery,
  opsPaperRiskQuery,
  opsPaperSummaryQuery,
  type OpsPolicyLimits,
  type OpsPortfolio,
  opsPortfolioQuery,
  opsResearchLoopQuery,
  type OpsStrategyReservation,
  type PaperRisk,
  type PaperSummary,
  type PaperSystemResponse,
  type PaperSystemStatus,
  type RecordedLoop,
  type ResearchTickResponse,
  toSafeErrorCode,
} from "../api";
import { PolicyCommands } from "../commands";
import {
  AskHermes,
  DataTable,
  decimal,
  DetailList,
  isEmptyList,
  Metric,
  MetricGrid,
  notConfigured,
  NotConfigured,
  Notice,
  Panel,
  percent,
  QueryState,
  Moment,
  ReasonCodes,
  Source,
  StateSurface,
  StatusPill,
  Tabs,
  Token,
  type Tone,
  unknownValue,
  useTab,
  utc,
  Value,
  word,
  yesNo,
} from "../ui";
import { OrderCheck } from "./paper";

export function AuditView() {
  const health = useQuery(healthQuery);
  const audit = useQuery(auditRecentQuery);
  return (
    <>
      <QueryState query={health} label="health">
        {(data) => (
          <MetricGrid>
            <Metric
              label="Overall health"
              value={<StatusPill tone={data.status === "OK" ? "success" : "warning"}>{data.status}</StatusPill>}
            />
            <Metric label="Market-truth store readable" value={yesNo(data.wp169.readable)} />
            <Metric label="Experiment registry readable" value={yesNo(data.wp170.readable)} />
            {data.paper_system === undefined || data.paper_system.kind === "FIXED_STORE" ? (
              <Metric label="Paper store readable" value={yesNo(data.paper.readable)} />
            ) : (
              <Metric label="Paper system / its account" value={`${data.paper_system.system} / ${data.paper_system.account}`} />
            )}
          </MetricGrid>
        )}
      </QueryState>
      <QueryState query={audit} label="audit records" isEmpty={isEmptyList}>
        {(data) => (
          <Panel title="Recent audit records">
            <DataTable label="Recent audit records" headers={["Time", "Source", "Kind", "Status", "Evidence ID"]}>
              {data.items.map((item, index) => (
                <tr key={(item.record_id || item.source) + index}>
                  <td className="mono">{item.occurred_at}</td>
                  <td>{item.source}</td>
                  <td>{item.kind}</td>
                  <td>
                    <StatusPill>{item.status}</StatusPill>
                  </td>
                  <td>
                    <Token>{item.record_id || "—"}</Token>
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

// ---------------------------------------------------------------------------
// S10-CC-OPS-01 operations view: portfolio policy / budget reservations, recorded gateway
// state and simulated paper risk. Read only. Each source loads and fails independently, and
// no value from one source is combined with another. Capacity comes only from the backend's
// canonical evaluator at the backend evaluation time; the browser clock is never used.
// ---------------------------------------------------------------------------

const CAPACITY_TONE: Record<CapacityStatus, Tone> = {
  PORTFOLIO_CAPACITY_VALID: "success",
  PORTFOLIO_CAPACITY_REJECTED: "warning",
};

function CapacityPill({ status }: { status: CapacityStatus }) {
  return <StatusPill tone={CAPACITY_TONE[status]}>{status}</StatusPill>;
}

const POLICY_LIMIT_LABELS: [keyof OpsPolicyLimits, string][] = [
  ["global_capital_at_risk_max_usd", "Global capital-at-risk ceiling (USD)"],
  ["global_gross_exposure_max_usd", "Global gross exposure ceiling (USD)"],
  ["global_daily_loss_max_usd", "Global daily loss ceiling (USD)"],
  ["global_drawdown_max_usd", "Global drawdown ceiling (USD)"],
  ["global_cumulative_loss_max_usd", "Global cumulative loss ceiling (USD)"],
  ["exploratory_pool_max_usd", "Exploratory pool ceiling (USD)"],
  ["validated_pool_max_usd", "Validated pool ceiling (USD)"],
  ["mature_pool_max_usd", "Mature pool ceiling (USD)"],
  ["max_exploratory_per_strategy_usd", "Exploratory per-strategy ceiling (USD)"],
  ["max_validated_per_strategy_usd", "Validated per-strategy ceiling (USD)"],
  ["max_mature_per_strategy_usd", "Mature per-strategy ceiling (USD)"],
  ["max_per_market_usd", "Per-market ceiling (USD)"],
  ["max_order_notional_usd", "Order notional ceiling (USD)"],
  ["max_active_strategies", "Max active strategies"],
  ["max_active_markets", "Max active markets"],
  ["max_simultaneous_open_orders", "Max simultaneous open orders"],
  ["max_mutations_per_minute", "Max mutations per minute"],
];

/** A record whose time is over: it stays readable and is never told as the state of now. */
function Historical({ children }: { children: ReactNode }) {
  return (
    <p>
      <StatusPill tone="warning">HISTORICAL</StatusPill> {children}
    </p>
  );
}

function ActivePolicy({ policy, now }: { policy: OpsActivePolicy | null; now: number }) {
  if (!policy) {
    return (
      <p className="muted">
        No active portfolio policy in the verified lifecycle store. Capacity below is the canonical evaluator result for
        that state.
      </p>
    );
  }
  return (
    <>
      {policy.expires_at_ns !== null && policy.expires_at_ns <= now && (
        <Historical>
          This policy ended at <Moment ns={policy.expires_at_ns} />.
        </Historical>
      )}
      <DetailList
        items={[
          ["Policy", policy.policy_label],
          ["Policy ID", <Token>{policy.policy_id}</Token>],
          ["Predecessor policy", <Token>{policy.predecessor_policy_id ?? "None"}</Token>],
          ["Venue scope", policy.venue_scope.join(", ")],
          ["Account scope ref", <Token>{policy.account_scope_ref}</Token>],
          ["Effective from", <Moment ns={policy.effective_from_ns} />],
          ["Expires at", <Moment ns={policy.expires_at_ns} none="No expiry" />],
          ["Allowed order styles", policy.allowed_order_styles.join(", ")],
          ["Created", <Moment ns={policy.created_time_ns} />],
        ]}
      />
      <details>
        <summary>Policy ceilings (limits, not utilization)</summary>
        <dl className="coverage-grid">
          {POLICY_LIMIT_LABELS.map(([key, label]) => (
            <div key={key}>
              <dt>{label}</dt>
              <dd>{policy.limits[key]}</dd>
            </div>
          ))}
        </dl>
      </details>
    </>
  );
}

function PortfolioAuthorityPanel({ portfolio }: { portfolio: UseQueryResult<OpsPortfolio> }) {
  return (
    <Panel title="Portfolio Authority">
      <Notice>
        <strong>Budget reservations — not actual account exposure.</strong> Orders, fills, PnL and account balances are
        not measured here. Nothing here implies Gate-C eligibility, execution or live authority.
      </Notice>
      <QueryState query={portfolio} label="portfolio authority">
        {(data) => (
          <div className="detail-stack">
            <DetailList
              items={[
                ["Canonical capacity", <CapacityPill status={data.capacity.status} />],
                ["Capacity reasons", <ReasonCodes codes={data.capacity.reason_codes} />],
                ["Backend evaluation time", <Moment ns={data.evaluated_at_ns} />],
                ["Lifecycle store head", <Token>{data.lifecycle_store_head_entry_hash ?? "Empty store"}</Token>],
              ]}
            />
            <MetricGrid>
              <Metric label="Exploratory reserved (USD)" value={data.capacity.reserved_budget_usd.exploratory} />
              <Metric label="Validated reserved (USD)" value={data.capacity.reserved_budget_usd.validated} />
              <Metric label="Mature reserved (USD)" value={data.capacity.reserved_budget_usd.mature} />
              <Metric label="Total reserved (USD)" value={data.capacity.reserved_budget_usd.total} />
              <Metric label="Strategies holding reservations" value={data.capacity.active_real_risk_strategy_count} />
            </MetricGrid>
            <section className="evidence-section">
              <h3>Active portfolio policy</h3>
              <ActivePolicy policy={data.active_policy} now={data.evaluated_at_ns} />
            </section>
            <PolicyCommands portfolio={data} />
          </div>
        )}
      </QueryState>
    </Panel>
  );
}

export function RecordedGatewayPanel({ status }: { status: UseQueryResult<GatewayStatus> }) {
  return (
    <Panel title="Recorded Runtime / Gateway">
      <Notice>
        <strong>Recorded gateway state — not a fresh account, host or network check.</strong> Persisted gateway evidence;
        not a fresh account, host or network eligibility check.
      </Notice>
      <p className="muted">The paper system uses no gateway, so a disabled or missing gateway is its normal state and no failure.</p>
      <QueryState query={status} label="recorded gateway state">
        {(data) => (
          <div className="detail-stack">
            <DetailList
              items={[
                ["Recorded gateway state", <StatusPill>{data.authority_state}</StatusPill>],
                ["Recorded disable reason", data.disable_reason ?? "None recorded"],
                ["Recorded gateway access state", <StatusPill>{data.access_state}</StatusPill>],
                ["Recorded reconciliation", data.reconciliation_state],
                ["Recorded heartbeat", data.heartbeat_state],
                ["Recorded user stream", data.user_stream_state],
                ["Recorded open order count", data.open_order_count],
                ["Recorded prepared / mutation attempts", `${data.prepared_order_count} / ${data.mutation_attempt_count}`],
              ]}
            />
            <section className="evidence-section">
              <h3>Recorded restricted-live summary</h3>
              <DetailList
                items={[
                  ["Restricted-live recorded", yesNo(data.restricted_live_available)],
                  ["Recorded armed / halted", `${yesNo(data.restricted_live.armed)} / ${yesNo(data.restricted_live.halted)}`],
                  ["Recorded create attempts", data.restricted_live.create_attempt_count],
                  ["Recorded capital at risk (pUSD)", data.restricted_live.capital_at_risk_pusd],
                  ["Recorded capital committed (pUSD)", data.restricted_live.capital_committed_pusd],
                  ["Recorded restricted-live reconciliation", data.restricted_live.reconciliation_state],
                ]}
              />
            </section>
          </div>
        )}
      </QueryState>
    </Panel>
  );
}

function SimulatedPaperPanel({
  summary,
  risk,
}: {
  summary: UseQueryResult<PaperSummary>;
  risk: UseQueryResult<PaperRisk>;
}) {
  return (
    <Panel title="Simulated Paper Risk">
      <Notice>
        <strong>SIMULATED PAPER ONLY.</strong> Paper cash and PnL are never combined with portfolio budget reservations or
        recorded gateway state. Detailed orders, fills and positions stay on Paper Operations.
      </Notice>
      <QueryState query={summary} label="simulated paper summary">
        {(data) => (
          <MetricGrid>
            <Metric label="Paper control" value={data.control_state} />
            <Metric label="Paper reconciliation" value={data.reconciliation_state} />
            <Metric label="Paper free cash" value={<Value shown={decimal(data.free_cash, "not recorded")} />} />
            <Metric label="Paper equity" value={<Value shown={decimal(data.equity, "a held position has no price")} />} />
            <Metric label="Paper realized PnL" value={<Value shown={decimal(data.realized_pnl, "not recorded", { plus: true })} />} />
            <Metric label="Paper unrealized PnL" value={<Value shown={decimal(data.unrealized_pnl, "a held position has no price", { plus: true })} />} />
          </MetricGrid>
        )}
      </QueryState>
      <QueryState query={risk} label="simulated paper risk">
        {(data) => (
          <DetailList
            items={[
              ["Paper open orders", `${data.utilization.open_orders} / ${data.utilization.max_open_orders}`],
              ["Paper reserved cash", data.utilization.reserved_cash],
              ["Paper risk denials", data.deny_count],
              ["Last recorded order check", <OrderCheck risk={data} />],
              ["Paper resolution pending", data.resolution_pending.join(", ") || "None"],
            ]}
          />
        )}
      </QueryState>
    </Panel>
  );
}

function ReservationWindow({ item, now }: { item: OpsStrategyReservation; now: number }) {
  return (
    <>
      <Moment ns={item.valid_from_ns} /> → <Moment ns={item.valid_until_ns} none="open" />
      <br />
      <StatusPill tone={item.active_at_evaluation ? "neutral" : "warning"}>
        {item.active_at_evaluation ? "Inside window at evaluation" : item.valid_until_ns !== null && item.valid_until_ns <= now ? "HISTORICAL, window is over" : "Outside window at evaluation"}
      </StatusPill>
    </>
  );
}

function StrategyReservationsPanel({ portfolio }: { portfolio: UseQueryResult<OpsPortfolio> }) {
  return (
    <Panel title="Strategy Reservations">
      <p className="muted">
        A reservation window only says whether the allocation window covers the backend evaluation time. It is not
        policy, capacity, Gate-C or live eligibility.
      </p>
      <QueryState
        query={portfolio}
        label="strategy reservations"
        isEmpty={(data) => data.strategy_reservations.length === 0}
      >
        {(data) => (
          <DataTable
            label="Strategy reservations"
            headers={["Strategy", "Reserved budget", "Window", "Health", "Canonical capacity", "Active restrictions"]}
          >
            {data.strategy_reservations.map((item) => (
              <tr key={item.allocation_id}>
                <td>
                  {item.strategy_label}
                  <br />
                  <Token>{item.strategy_version_id}</Token>
                </td>
                <td>
                  {item.risk_band} · {item.active_budget_usd} USD
                  <br />
                  <span className="muted">{item.allocation_basis}</span>
                </td>
                <td>
                  <ReservationWindow item={item} now={data.evaluated_at_ns} />
                </td>
                <td>
                  <StatusPill>{item.health_state ?? "Unknown"}</StatusPill>
                </td>
                <td>
                  {item.capacity_status ? (
                    <>
                      <CapacityPill status={item.capacity_status} />
                      <br />
                      <ReasonCodes codes={item.capacity_reason_codes} />
                    </>
                  ) : (
                    <span className="muted">No per-strategy result from the canonical evaluator</span>
                  )}
                </td>
                <td>
                  {item.active_restrictions.length === 0 ? (
                    <span className="muted">None</span>
                  ) : (
                    <ul className="ref-list">
                      {item.active_restrictions.map((restriction) => (
                        <li key={restriction.restriction_receipt_id}>
                          <StatusPill tone="warning">{restriction.restriction_kind}</StatusPill>{" "}
                          <Token>{restriction.restriction_key}</Token>
                          {restriction.max_active_budget_usd !== null && (
                            <> · cap {restriction.max_active_budget_usd} USD</>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
              </tr>
            ))}
          </DataTable>
        )}
      </QueryState>
    </Panel>
  );
}

export function RecordedGatewayEventsPanel({ audit }: { audit: UseQueryResult<ListResponse<GatewayAuditItem>> }) {
  return (
    <Panel title="Recent Recorded Gateway Events">
      <p className="muted">Persisted gateway audit metadata in recorded sequence order.</p>
      <QueryState query={audit} label="recorded gateway events" isEmpty={isEmptyList}>
        {(data) => (
          <>
          <Historical>
            The newest event is of <Moment ns={Math.max(...data.items.map((item) => item.event_time_ns))} />.
          </Historical>
          <DataTable
            label="Recent recorded gateway events"
            headers={["Sequence", "Event type", "Event time", "Event ID", "Event hash"]}
          >
            {data.items.map((item) => (
              <tr key={item.event_id}>
                <td className="num">{item.sequence}</td>
                <td>{item.event_type}</td>
                <td className="num">
                  <Moment ns={item.event_time_ns} />
                </td>
                <td>
                  <Token>{item.event_id}</Token>
                </td>
                <td>
                  <Token>{item.event_hash}</Token>
                </td>
              </tr>
            ))}
          </DataTable>
          </>
        )}
      </QueryState>
    </Panel>
  );
}

// S10-CAP-BOT-IMPROVEMENT-01: opt-in recorded offline A9 improvement / recovery evidence. Read only:
// the backend serves one operator-pinned file whose bytes it re-checks on every request. 404 is
// "not configured", any refusal is a safe code; a valid projection is still recorded evidence.
const ROLE_STATE_TONE: Record<string, Tone> = {
  CONSUMED: "success",
  REFUSED: "warning",
  FAILED: "danger",
  QUARANTINED: "danger",
  SKIPPED: "neutral",
  UNKNOWN: "warning",
};

// A figure is shown only when it is known; every other state keeps its status and code, never a zero.
function Figure({ figure, currency }: { figure: EconomicFigure; currency: string | null }) {
  return figure.amount !== null ? (
    <span className="num">
      {figure.amount} {currency}
    </span>
  ) : (
    <StatusPill tone="warning">
      {figure.status}
      {figure.code !== null ? ` · ${figure.code}` : ""}
    </StatusPill>
  );
}

function EconomicReviewSection({ review }: { review: EconomicReview }) {
  const real = review.evidence_class === "DEVELOPMENT_STUDY";
  return (
    <section className="evidence-section">
      <h3>Economic review (advice to the owner)</h3>
      {!real && (
        <Notice>
          <strong>{review.evidence_class}: test or simulated evidence.</strong> It shows how the review works, never a real
          result.
        </Notice>
      )}
      <p>{review.mission.text}</p>
      <DetailList
        items={[
          ["Mission", <Token>{`${review.mission.version} · ${review.mission.sha256}`}</Token>],
          ["Recommendation", <StatusPill tone="warning">{review.recommendation}</StatusPill>],
          ["Reasons", <ReasonCodes codes={review.codes} />],
          ["Stage", <StatusPill>{review.stage}</StatusPill>],
          ["Evidence class", <StatusPill tone={real ? "neutral" : "warning"}>{review.evidence_class}</StatusPill>],
          ["Review as of / last outcome", `${review.as_of} / ${review.last_outcome_at ?? "None"}`],
          ["Incumbent", review.incumbent],
          [
            "Closest challenger: gap to break-even before fees",
            review.challenger === null
              ? "None measured"
              : `${review.challenger.gap_cents} cents per share (${review.challenger.evidence_label})`,
          ],
          [
            "Studies / exploratory / cumulative nominal level",
            `${review.attempts.trials} / ${review.attempts.exploratory} / ${review.attempts.cumulative_nominal}`,
          ],
          ["Owner decisions required", <ReasonCodes codes={review.owner_decisions_required} />],
          ["Policy record", <Token>{review.owner_records.policy.sha256 ?? review.owner_records.policy.code}</Token>],
          ["Cost record", <Token>{review.owner_records.cost.sha256 ?? review.owner_records.cost.code}</Token>],
        ]}
      />
      <DataTable label="Economic review windows" headers={["Window", "Real net", "Operating cost", "Real events", "Decision", "Reasons"]}>
        {review.windows.map((window) => (
          <tr key={window.days}>
            <td className="num">{window.days} days</td>
            <td>
              <Figure figure={window.net} currency={window.currency} />
            </td>
            <td>
              <Figure figure={window.costs} currency={window.currency} />
            </td>
            <td className="num">{window.independent_events}</td>
            <td>
              <StatusPill tone="warning">{window.decision}</StatusPill>
            </td>
            <td>
              <ReasonCodes codes={window.reasons} />
            </td>
          </tr>
        ))}
      </DataTable>
      <p className="muted">
        Rejected studies:{" "}
        {review.rejections.length === 0 ? "none" : review.rejections.map((row) => `${row.code} × ${row.count}`).join(", ")}
      </p>
    </section>
  );
}

function AgentImprovementBody({ response }: { response: AgentImprovementResponse }) {
  const data: AgentProjection = response.projection;
  const roles = Object.entries(data.roles);
  return (
    <div className="detail-stack">
      <DetailList
        items={[
          ["Projection ID", <Token>{data.projection_id}</Token>],
          ["Pinned SHA-256", <Token>{response.projection_sha256}</Token>],
          ["Release head", <Token>{data.release_head_sha}</Token>],
          ["Evidence as of (recorded)", data.evidence_as_of ?? "Unknown"],
          ["Verification basis", <StatusPill>{data.verification_basis}</StatusPill>],
          ["Currentness", <StatusPill tone="warning">{data.currentness}</StatusPill>],
          ["Authorship", <StatusPill tone="warning">{data.authorship}</StatusPill>],
          ["Economic value", <StatusPill tone="warning">{data.economics.status}</StatusPill>],
          ["B4 receipts", <ReasonCodes codes={data.lineage.b4_receipt_ids} />],
          ["B5-A receipt (A8 successor)", <Token>{data.lineage.b5a_receipt_id ?? "Not supplied"}</Token>],
          ["A9 receipt (W10 successor)", <Token>{data.lineage.a9_receipt_id ?? "Not supplied"}</Token>],
          ["Review intake", <Token>{data.lineage.intake_id ?? "Not supplied"}</Token>],
        ]}
      />
      {data.economic_review !== undefined && <EconomicReviewSection review={data.economic_review} />}
      <section className="evidence-section">
        <h3>Nine-role denominators (all original B4 cases)</h3>
        <DataTable
          label="Nine-role denominators"
          headers={[
            "Role",
            "Slots",
            "Requested",
            "Consumed",
            "Refused",
            "Failed",
            "Quarantined",
            "Skipped",
            "Unknown",
            "Usage recorded / unknown",
            "Latency unknown",
          ]}
        >
          {roles.map(([role, row]) => (
            <tr key={role}>
              <td>
                {role}
                <br />
                <span className="muted">{row.name}</span>
              </td>
              <td className="num">{row.slots}</td>
              <td className="num">{row.requested}</td>
              <td className="num">{row.consumed}</td>
              <td className="num">{row.refused}</td>
              <td className="num">{row.failed}</td>
              <td className="num">{row.quarantined}</td>
              <td className="num">{row.skipped}</td>
              <td className="num">{row.unknown}</td>
              <td className="num">
                {row.usage_observed} / {row.usage_unknown}
              </td>
              <td className="num">{row.latency_unknown}</td>
            </tr>
          ))}
        </DataTable>
        <p className="muted">Unknown usage, cost and latency stay unknown; they are never counted as zero.</p>
      </section>
      <section className="evidence-section">
        <h3>Original B4 cases with successor overlays</h3>
        <DataTable label="Original B4 cases" headers={["Case", "Source / route", "Case verify", "Role states"]}>
          {data.cases.map((item) => (
            <tr key={item.case_id}>
              <td>
                {item.slot}
                <br />
                <Token>{item.case_id}</Token>
              </td>
              <td>
                {item.source_kind} · {item.route}
              </td>
              <td>
                <StatusPill>{item.verify_status}</StatusPill>
                {item.verify_reason !== null && <Token>{item.verify_reason}</Token>}
              </td>
              <td>
                <span className="tag-row">
                  {item.roles.map((cell) => (
                    <StatusPill key={cell.role} tone={ROLE_STATE_TONE[cell.state] ?? "warning"}>
                      {cell.role} {cell.state}
                      {cell.reason !== null ? ` · ${cell.reason}` : ""}
                      {cell.overlay.kind !== "NONE" ? ` · ${cell.overlay.kind}` : ""}
                    </StatusPill>
                  ))}
                </span>
              </td>
            </tr>
          ))}
        </DataTable>
      </section>
      <section className="evidence-section">
        <h3>A9 proposal (pending independent review)</h3>
        {data.proposal === null ? (
          <p className="muted">No A9 receipt in this projection.</p>
        ) : (
          <DetailList
            items={[
              ["Proposal kind", <StatusPill>{data.proposal.proposal_kind}</StatusPill>],
              ["Proposal ID", <Token>{data.proposal.proposal_id}</Token>],
              ["Candidate", data.proposal.candidate_kind ?? "None (non-proposal)"],
              ["Candidate lane", data.proposal.candidate_lane ?? "None"],
              ["Findings", data.proposal.findings],
              ["Review status", <StatusPill tone="warning">{data.proposal.status}</StatusPill>],
              ["Intake status", <StatusPill tone="warning">{data.proposal.intake_status}</StatusPill>],
              [
                "Lane outcomes",
                <span className="tag-row">
                  {Object.entries(data.proposal.lane_outcomes).map(([lane, outcome]) => (
                    <Token key={lane}>
                      {lane}: {outcome}
                    </Token>
                  ))}
                </span>,
              ],
            ]}
          />
        )}
      </section>
      <section className="evidence-section">
        <h3>Recovery inspections</h3>
        {data.recovery.length === 0 ? (
          <p className="muted">No recovery inspection recorded in this projection.</p>
        ) : (
          <DataTable label="Recovery inspections" headers={["Inspection", "Kind", "Classification", "Allowed next step"]}>
            {data.recovery.map((item) => (
              <tr key={item.inspection_id}>
                <td>
                  <Token>{item.inspection_id}</Token>
                </td>
                <td>{item.kind}</td>
                <td>
                  <StatusPill tone={item.lock_present ? "warning" : "neutral"}>{item.classification}</StatusPill>
                </td>
                <td>{item.allowed_next}</td>
              </tr>
            ))}
          </DataTable>
        )}
      </section>
    </div>
  );
}

function AgentImprovementPanel({ projection }: { projection: UseQueryResult<AgentImprovementResponse> }) {
  const unconfigured =
    projection.data === undefined && projection.error !== null && toSafeErrorCode(projection.error) === "NOT_FOUND";
  return (
    <Panel title="Agent Improvement and Recovery Evidence">
      <Notice>
        <strong>Recorded offline verified projection — not a fresh host, provider or account check.</strong> The pinned
        digest binds these bytes; it does not authenticate who produced them. Diagnostic and review evidence only: no
        economic, execution, provider, Alpha or approval authority.
      </Notice>
      {unconfigured ? (
        <StateSurface kind="empty">
          Agent improvement projection not configured for this cockpit (opt-in, operator-pinned file). The start options{" "}
          <code>--agent-improvement-projection</code> and its expected digest supply it.
        </StateSurface>
      ) : (
        <QueryState query={projection} label="agent improvement projection">
          {(data) => <AgentImprovementBody response={data} />}
        </QueryState>
      )}
    </Panel>
  );
}

// S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01: the recorded research cycle. Only the word RUNNING may look healthy; an empty
// list says so instead of showing nothing.
function ResearchLoopBody({ response }: { response: ResearchTickResponse }) {
  const { status, condition } = response;
  return (
    <div className="stack">
      <MetricGrid>
        <Metric label="Condition" value={<strong>{condition}</strong>} />
        <Metric label="Starts" value={`${status.starts_used} of ${status.max_starts}`} />
        <Metric label="Open source questions" value={status.gaps} />
        <Metric label="Quarantined tool leads" value={status.tool_candidates} />
        <Metric label="Ideas with a known end" value={`${status.ideas.ended} of ${status.ideas.seen}`} />
        <Metric
          label="Exploratory share of filled entries"
          value={
                      <>
                        <Value shown={percent(status.paper?.explore_entries, status.paper?.entries, "no filled entry")} />
                        {status.paper !== null && ` of ${status.paper.entries}`}
                      </>
                    }
        />
        <Metric
          label="Simulated net, standard / exploratory"
          value={status.paper ? `${status.paper.net.STANDARD} / ${status.paper.net.EXPLORE}` : "NO_PAPER_PROGRAMME"}
        />
      </MetricGrid>
      <p>
        <strong>Last tick:</strong> {status.tick.status}
        {status.tick.code ? ` · ${status.tick.code}` : ""}, recorded at {status.as_of}. <strong>Next tick due:</strong>{" "}
        {condition === "RUNNING" ? `${utc(status.next_tick_utc) ?? status.next_tick_utc}; one tick may take 95 minutes` : "UNKNOWN"}
      </p>
      <p>
        <strong>Open gates:</strong> {status.open_gates.length ? status.open_gates.join(", ") : "none recorded"}
      </p>
      <h3>Active research versions</h3>
      <DataTable
        label="Active research versions"
        headers={["Choice", "Role", "Version in use", "Last decision", "Waits because"]}
      >
        {status.versions.map((row) => (
          <tr key={`${row.target}:${row.role ?? ""}`}>
            <td>{row.target}</td>
            <td>{row.role ?? "all"}</td>
            <td className="mono">{row.version ?? "NONE"}</td>
            <td>{row.last_decision ?? "NONE_YET"}</td>
            <td>{row.waits_because ?? "NOTHING"}</td>
          </tr>
        ))}
      </DataTable>
      <h3>Source health</h3>
      {status.sources.length === 0 ? (
        <StateSurface kind="empty">No source receipt was taken in yet.</StateSurface>
      ) : (
        <DataTable label="Source health" headers={["Source", "Reads", "Gave a row"]}>
          {status.sources.map((row) => (
            <tr key={row.source_id}>
              <td>{row.source_id}</td>
              <td>{row.reads}</td>
              <td>{row.gave_a_row}</td>
            </tr>
          ))}
        </DataTable>
      )}
      <h3>Role outcomes</h3>
      <DataTable label="Role outcomes" headers={["Role", "Known outcomes", "Independent themes", "State"]}>
        {status.roles.map((row) => (
          <tr key={row.role}>
            <td>{row.role}</td>
            <td>{row.known}</td>
            <td>{row.themes}</td>
            <td>{row.state}</td>
          </tr>
        ))}
      </DataTable>
    </div>
  );
}

// S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01: the paper system as its step service last told it. Each part says of what kind its data is,
// when it last worked and why it waits. Old, stopped or partly refused is never shown as a healthy state.
const CONDITION_WORDS: Record<PaperSystemResponse["condition"], [Tone, string]> = {
  ACTIVE: ["success", "The record of the owner allows simulated entries and exits."],
  EXITS_ONLY: ["warning", "No new entry any more. Held positions are still followed to their exit."],
  DEGRADED: ["warning", "At least one part does not work as it should. The table of the parts names it and its reason."],
  STALE: ["warning", "This file is old. Nothing below says what is true now."],
  STOPPED: ["warning", "The owner has stopped the system. Nothing new is decided until the stop is taken away."],
  NOT_YET_VALID: ["warning", "The record of the owner is not valid yet. Nothing starts before its time."],
  ENDED: ["warning", "The record of the owner has ended or was revoked. What is still held is not followed any more."],
  NO_RECORD: ["warning", "No record of the owner was read, so nothing runs."],
};
const DATA_WORDS: Record<string, string> = {
  REAL_PUBLIC_DATA: "Real public data",
  SIMULATED_EXECUTION: "Simulated execution",
  FIXTURE: "Test fixture, not real",
  STALE: "Old, not current",
  UNKNOWN: "Not known",
};
const bp = (used: number, most: number) => `${used / 100} % of ${most / 100} %`;

function CodeCounts({ title, counts }: { title: string; counts: Record<string, number> }) {
  const rows = Object.entries(counts);
  return (
    <>
      <h3>{title}</h3>
      {rows.length === 0 ? (
        <p className="muted">None recorded.</p>
      ) : (
        <ul>
          {rows.map(([code, count]) => (
            <li key={code}>
              {count} × <Token>{code}</Token>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

const KNOB_WORDS: Record<string, string> = {
  min_edge: "Smallest edge, standard entry",
  exploration_min_edge: "Smallest edge, exploratory entry",
  exploration_percent: "Exploratory share, percent",
  shrinkage: "Pull of the forecast towards the market",
  holding_hours: "Longest holding time, hours",
  ranking_weight: "Weight of narrow forecasts in the ranking",
  size_multiplier: "Size multiplier",
};
const DEPLOY_FLOOR = 70 * 2 ** 30;
const gib = (bytes: number) => `${(bytes / 2 ** 30).toFixed(1)} GiB`;

/** What the owner signed, what is in use now, and what the bounded learning tried. */
function PolicyPart({ policy }: { policy: PaperSystemStatus["policy"] }) {
  if (policy === null) return <p>The record in use signs no trading policy, so the first rules apply and no value is learned.</p>;
  const { bootstrap } = policy;
  return (
    <>
      <p>
        {policy.adaptation === "BOUNDED" ? "Values may be learned inside the signed limits, one step at a time." : "Learning of values is switched off."}{" "}
        {policy.judged} forecasts were judged, {policy.second_looks_open} wait for a second look because they are far from the market.
      </p>
      <DataTable label="Values of the policy" headers={["Value", "Signed", "In use"]}>
        {Object.entries(policy.knobs).map(([name, value]) => (
          <tr key={name}>
            <td>{KNOB_WORDS[name] ?? <Token>{name}</Token>}</td>
            <td className="num">{policy.signed[name]}</td>
            <td className="num">{value === policy.signed[name] ? value : <StatusPill tone="warning">{`${value}, learned`}</StatusPill>}</td>
          </tr>
        ))}
      </DataTable>
      <p>
        Start allowance for first small entries:{" "}
        {bootstrap.known ? `${bootstrap.fills} of ${bootstrap.max_fills} fills, ${bootstrap.attempts} of ${bootstrap.max_attempts} tries` : "not known"}.{" "}
        {bootstrap.closed !== null ? (
          <>
            Closed: <Token>{bootstrap.closed}</Token>
          </>
        ) : (
          <>
            Ends at <Moment ns={bootstrap.ends_ns} none="a time that is set with the first cycle" />
          </>
        )}
      </p>
      {policy.tried.length > 0 && (
        <DataTable label="Changes that were tried" headers={["At", "Step", "Value", "From", "To", "Reason"]}>
          {policy.tried.map((row, index) => (
            <tr key={index}>
              <td>
                <Moment ns={row.at_ns} />
              </td>
              <td>
                <Token>{row.action}</Token>
              </td>
              <td>{KNOB_WORDS[row.knob] ?? row.knob}</td>
              <td className="num">{row.before}</td>
              <td className="num">{row.value}</td>
              <td>{row.reason === null ? "None" : <Token>{row.reason}</Token>}</td>
            </tr>
          ))}
        </DataTable>
      )}
    </>
  );
}

/** The last regular check of the whole record, and the room that is left. */
function KeepingPart({ checked, store }: Pick<PaperSystemStatus, "checked" | "store">) {
  return (
    <>
      <p>
        {checked === null ? (
          "The regular check has not run yet."
        ) : checked.status === "REFUSED" ? (
          <>
            <StatusPill tone="danger">Check failed</StatusPill> At <Moment ns={checked.at_ns} />: <Token>{checked.reason}</Token>
          </>
        ) : (
          <>
            Last check at <Moment ns={checked.at_ns} />: {checked.rows} journal rows, {checked.segments} segments and {checked.cycles} cycles hold.{" "}
            {checked.scope === "SINCE_THE_LAST" ? "It looked at what was new; everything was last worked out at " : "Everything was worked out again at "}
            <Moment ns={checked.full_at_ns} />.
          </>
        )}
      </p>
      <p>
        Records use {gib(store.used_bytes)}
        {store.max_bytes === null ? "" : ` of ${gib(store.max_bytes)} allowed`}, {store.packed ?? "an unknown number of"} market segments are packed without loss, and{" "}
        {store.free_bytes < DEPLOY_FLOOR ? <StatusPill tone="warning">{`only ${gib(store.free_bytes)}`}</StatusPill> : gib(store.free_bytes)} are free on the server. A new version needs{" "}
        {gib(DEPLOY_FLOOR)}.
      </p>
    </>
  );
}

const countOf = (words: readonly string[]) => Object.fromEntries([...new Set(words)].map((word) => [word, words.filter((other) => other === word).length]));

function PaperSystemBody({ response }: { response: PaperSystemResponse }) {
  const { status, condition } = response;
  const { record, parts, feed, cycles, paper, learning } = status;
  const [tone, words] = CONDITION_WORDS[condition];
  const { usage } = parts.models;
  const old = condition === "STALE";
  return (
    <div className="stack">
      <p role="status">
        <StatusPill tone={tone}>{condition}</StatusPill> {words}
      </p>
      <p>
        <StatusPill tone={status.source_label === "REAL_PUBLIC_DATA" && !old ? "neutral" : "warning"}>
          {DATA_WORDS[status.source_label]}
        </StatusPill>{" "}
        <StatusPill tone="warning">Simulated execution</StatusPill> Told at {utc(status.at) ?? status.at}. Every order, fill and amount is simulated
        and no evidence of profit.
      </p>
      {record !== null && (
        <DetailList
          items={[
            ["Record of the owner", <Token key="id">{record.authorization_id}</Token>],
            ["Allows now", <Token key="allows">{record.allows}</Token>],
            ["Entries until", utc(record.entries_until) ?? record.entries_until],
            ["Ends", utc(record.valid_until) ?? record.valid_until],
          ]}
        />
      )}
      <h3>Services</h3>
      <DataTable label="Services of the paper system" headers={["Service", "State", "Data", "Reason", "Last worked", "Next"]}>
        {(["collect", "step", "models"] as const).map((name) => {
          const part = parts[name];
          const state = old ? "STALE" : part.state;
          return (
            <tr key={name}>
              <td>{{ collect: "Market data", step: "Decisions and simulation", models: "Models" }[name]}</td>
              <td>
                <StatusPill tone={state === "RUNNING" || state === "WAITING" ? "neutral" : "warning"}>{state}</StatusPill>
              </td>
              <td>{name === "models" && !old && part.label === "REAL_PUBLIC_DATA" ? "Model answers about public data" : DATA_WORDS[old ? "STALE" : part.label]}</td>
              <td>{part.reason === null ? "None" : <Token>{part.reason}</Token>}</td>
              <td>
                <Moment ns={part.last_ns} />
              </td>
              <td>{name === "models" && parts.models.for_ever ? "Not by itself" : <Moment ns={part.next_ns} none="not known" />}</td>
            </tr>
          );
        })}
      </DataTable>
      {!old && parts.models.state === "WAITING" && (
        <p role="status">
          <StatusPill tone="warning">Premium reasoning waits</StatusPill> An open question for the nine roles is given back unasked and is asked again later with
          fresh evidence. No local model answers in their place.
        </p>
      )}
      {Object.keys(parts.step.refused).length > 0 && (
        <p>
          <strong>Refused parts of the decisions:</strong>{" "}
          {Object.entries(parts.step.refused).map(([name, code]) => (
            <Fragment key={name}>
              {name} <Token>{code}</Token>{" "}
            </Fragment>
          ))}
        </p>
      )}
      <MetricGrid>
        <Metric label="Virtual equity" value={<Value shown={decimal(paper.equity, "a held position has no price, or no result is known")} unit="pUSD" />} />
        <Metric label="Virtual cash" value={<Value shown={decimal(paper.cash, "not known")} unit="pUSD" />} />
        <Metric label="Realized, simulated" value={<Value shown={decimal(paper.realized, "not known", { plus: true })} unit="pUSD" />} />
        <Metric label="Unrealized, simulated" value={<Value shown={decimal(paper.unrealized, "a held position has no price", { plus: true })} unit="pUSD" />} />
        <Metric label="Fees, simulated" value={<Value shown={decimal(paper.fees, "not known")} unit="pUSD" plain />} />
        <Metric label="Paper cycles finished" value={`${cycles.finished} of ${cycles.frozen} begun`} />
        <Metric label="Simulated orders / fills / settled" value={`${cycles.orders} / ${cycles.fills} / ${cycles.settled}`} />
        <Metric label="Denied by risk / exits refused" value={`${cycles.risk_denied} / ${cycles.exits_refused}`} />
        <Metric
          label="Exploratory share of filled entries"
          value={<Value shown={percent(paper.explore_entries, paper.entries, paper.entries === null ? "not known" : "no filled entry")} />}
        />
        <Metric
          label="Market segments"
          value={`${feed.segments_sealed} sealed, ${feed.passed} passed over${feed.open_segment === null ? "" : `, number ${feed.open_segment} is open`}`}
        />
        <Metric label="Last market event" value={<Moment ns={feed.last_event_ns} />} />
        <Metric label="Model work today" value={usage === null ? "not known" : `${usage.campaigns_today} of ${usage.campaigns_per_day} campaigns, ${usage.turns_today} of ${usage.turns_per_day} turns`} />
        <Metric
          label="Own model allowance, short / long window"
          value={usage === null ? "not known" : `${bp(usage.charged_bp[0], usage.allowance_bp[0])} / ${bp(usage.charged_bp[1], usage.allowance_bp[1])}`}
        />
        <Metric label="Left of the account" value="not known here" />
      </MetricGrid>
      <h3>Virtual positions</h3>
      {paper.positions.length === 0 ? (
        <StateSurface kind="empty">No virtual position is recorded.</StateSurface>
      ) : (
        <DataTable label="Virtual positions" headers={["Market", "Programme", "Quantity", "Cost", "Held until at most", "State"]}>
          {paper.positions.map((row) => (
            <tr key={row.asset_id}>
              <td>
                {row.question ?? "No text recorded"} <Token>{row.market_id}</Token>
              </td>
              <td>{row.programme === "EXPLORE" ? "Exploratory" : "Standard"}</td>
              <td className="num">
                <Value shown={decimal(row.quantity, "not known")} />
              </td>
              <td className="num">
                <Value shown={decimal(row.cost, "not known")} unit="pUSD" />
              </td>
              <td>
                <Moment ns={row.holding_until_ns} />
              </td>
              <td>{row.state === "HELD_UNMANAGED" ? "Not followed any more" : "Followed"}</td>
            </tr>
          ))}
        </DataTable>
      )}
      {cycles.last !== null && (
        <>
          <h3>Last paper cycle</h3>
          <p>
            Cycle {cycles.last.cycle} decided at <Moment ns={cycles.last.decision_ns} /> on {cycles.last.rows} candidates and finished at{" "}
            <Moment ns={cycles.last.finished_ns} />. Map of ideas: <Token>{cycles.last.idea_map}</Token>
          </p>
          <CodeCounts title="Why markets became candidates or not" counts={cycles.last.reasons} />
          <CodeCounts title="What became of the candidates" counts={countOf(Object.values(cycles.last.outcomes))} />
        </>
      )}
      {feed.scan !== null && (
        <>
          <p>
            Last look at the markets: {feed.scan.markets_read} read on {feed.scan.pages} pages.
            {feed.scan.stopped !== null && (
              <>
                {" "}
                It stopped early: <Token>{feed.scan.stopped}</Token>
              </>
            )}
          </p>
          <CodeCounts title="Why markets were chosen or left" counts={feed.scan.reasons} />
          {feed.scan.survey !== undefined && (
            <DataTable label="What each category offers" headers={["Category", "Read", "Could be chosen", "Most frequent reason against"]}>
              {Object.entries(feed.scan.survey).map(([category, found]) => {
                const { ABLE: able = 0, ...against } = found;
                const most = Object.entries(against).sort((a, b) => b[1] - a[1])[0];
                return (
                  <tr key={category}>
                    <td>{category}</td>
                    <td className="num">{Object.values(found).reduce((sum, count) => sum + count, 0)}</td>
                    <td className="num">{able}</td>
                    <td>{most === undefined ? "none" : <Token>{most[0]}</Token>}</td>
                  </tr>
                );
              })}
            </DataTable>
          )}
        </>
      )}
      <h3>Forecasts</h3>
      {status.signals.length === 0 ? (
        <StateSurface kind="empty">No forecast is recorded.</StateSurface>
      ) : (
        <DataTable label="Forecasts" headers={["Market", "Low", "Middle", "High", "Valid until", "State"]}>
          {status.signals.map((row) => (
            <tr key={row.market_id}>
              <td>
                {row.question ?? "No text recorded"} <Token>{row.market_id}</Token>
              </td>
              <td className="num">{row.p_low}</td>
              <td className="num">{row.p_yes}</td>
              <td className="num">{row.p_high}</td>
              <td>
                <Moment ns={row.valid_until_ns} />
              </td>
              <td>
                <Token>{row.state}</Token>
              </td>
            </tr>
          ))}
        </DataTable>
      )}
      <h3>Specialist roles of this system</h3>
      <DataTable label="Specialist roles of this system" headers={["Role", "Asked", "Accepted", "Refused", "Failed", "Waiting", "Last asked", "Skipped because"]}>
        {Object.entries(status.roles).map(([role, row]) => (
          <tr key={role}>
            <td>{role}</td>
            <td className="num">{row.asked}</td>
            <td className="num">{row.accepted}</td>
            <td className="num">{row.refused}</td>
            <td className="num">{row.failed}</td>
            <td className="num">{row.waiting}</td>
            <td>
              <Moment ns={row.last_ns} none="never" />
            </td>
            <td>{row.skipped === null ? "Not skipped" : <Token>{row.skipped}</Token>}</td>
          </tr>
        ))}
      </DataTable>
      <p>
        Source questions: {status.sources.asked} asked, {status.sources.delivered} answered, {status.sources.refused} refused.
      </p>
      <h3>Trading policy</h3>
      <PolicyPart policy={status.policy} />
      <h3>Check and storage</h3>
      <KeepingPart checked={status.checked} store={status.store} />
      {learning !== null && (
        <>
          <h3>What was learned</h3>
          <p>
            Map of ideas in use: <Token>{learning.idea_map}</Token>. {learning.labels} of {learning.forecasts} forecasts have an end, {learning.censored} of
            them without a usable outcome. Independent groups: {learning.groups ?? "not known"} of {learning.groups_needed ?? "not known"} needed.{" "}
            {learning.jobs_used} of {learning.max_jobs} learning runs used.
            {learning.waits_because !== null && (
              <>
                {" "}
                The next change waits: <Token>{learning.waits_because}</Token>
              </>
            )}
          </p>
          {Object.keys(learning.topics).length > 0 && (
            <DataTable label="Topics" headers={["Topic", "State", "Ended entries", "May change at"]}>
              {Object.entries(learning.topics).map(([topic, row]) => (
                <tr key={topic}>
                  <td>{topic}</td>
                  <td>
                    <StatusPill tone={row.state === "ACTIVE" ? "neutral" : "warning"}>{row.state}</StatusPill>
                  </td>
                  <td className="num">{row.ended_entries}</td>
                  <td>
                    <Moment ns={row.changes_ns} none="no date" />
                  </td>
                </tr>
              ))}
            </DataTable>
          )}
          {Object.keys(learning.families).length > 0 && (
            <DataTable label="Forecasts against the market" headers={["Family of sources", "State", "Ended events", "Error of the forecasts", "Error of the market", "Simulated result for one share", "Evidence: forecaster, falsifier, both (10 is enough)"]}>
              {Object.entries(learning.families).map(([family, row]) => (
                <tr key={family}>
                  <td>{family}</td>
                  <td>
                    <StatusPill tone={row.state === "WORSE_THAN_THE_MARKET" ? "warning" : "neutral"}>{row.state}</StatusPill>
                  </td>
                  <td className="num">{row.events}</td>
                  <td className="num">{row.model_error}</td>
                  <td className="num">{row.market_error}</td>
                  <td className="num">{row.net_per_share}</td>
                  <td className="num">
                    {row.evidence.forecaster} / {row.evidence.falsifier} / {row.evidence.both}
                  </td>
                </tr>
              ))}
            </DataTable>
          )}
          {learning.proposed_lessons.length > 0 && (
            <>
              <h3>Proposed notes, not in use</h3>
              <ul>
                {learning.proposed_lessons.map((lesson, index) => (
                  <li key={index}>
                    <Token>{lesson.role}</Token> <Token>{lesson.trigger}</Token> {lesson.text}
                  </li>
                ))}
              </ul>
              <p className="muted">Words of a model. Only a new record of the owner can admit one.</p>
            </>
          )}
        </>
      )}
      <Source name="status file of the paper system, recorded and not verified here" last={utc(status.at)} />
    </div>
  );
}

function ResearchLoopPanel({ loop }: { loop: UseQueryResult<RecordedLoop> }) {
  const waiting = useQuery(opsHealthQuery).data?.paper_system?.system === "WAITING_FOR_RECORD";
  const unconfigured = loop.data === undefined && loop.error !== null && toSafeErrorCode(loop.error) === "NOT_FOUND";
  if (loop.data !== undefined && isPaperSystem(loop.data)) {
    return (
      <Panel title="Autonomous Paper System">
        <QueryState query={loop} label="paper system status">
          {(data) => isPaperSystem(data) && <PaperSystemBody response={data} />}
        </QueryState>
      </Panel>
    );
  }
  if (waiting) {
    return (
      <Panel title="Autonomous Paper System">
        <StateSurface kind="empty">The paper system waits for the record of the owner. Nothing runs and nothing is recorded yet.</StateSurface>
      </Panel>
    );
  }
  return (
    <Panel title="Research Cycle">
      <Notice>
        <strong>Recorded by the local research cycle and not verified here.</strong> Versions are research choices only.
        Paper results are simulated and no evidence of profit.
      </Notice>
      {unconfigured ? (
        <NotConfigured what="The research cycle" flag="--research-status" />
      ) : (
        <QueryState query={loop} label="research cycle status">
          {(data) => !isPaperSystem(data) && <ResearchLoopBody response={data} />}
        </QueryState>
      )}
    </Panel>
  );
}

// S10-CAP-FINAL-CONTROL-CENTER-01: the operations section that the projection file has carried since the package
// S10-CAP-INTEGRATED-LIVE-OPS-01. Every word of it is what the file says; none is a state of this moment.
export function RecordedOperationsPanel({ projection }: { projection: UseQueryResult<AgentImprovementResponse> }) {
  return (
    <Panel title="Recorded operations">
      {notConfigured(projection) ? (
        <NotConfigured what="The recorded operations section" flag="--agent-improvement-projection" />
      ) : (
        <QueryState query={projection} label="recorded operations section">
          {({ projection: { operations } }) =>
            operations === undefined ? (
              <StateSurface kind="empty">This projection file has no operations section. It was written before the section existed.</StateSurface>
            ) : (
              <>
                <dl className="facts facts-wide">
                  <div>
                    <dt>Recorded at</dt>
                    <dd>{utc(operations.generated_at)}</dd>
                  </div>
                  <div>
                    <dt>Mode</dt>
                    <dd>
                      <StatusPill>{operations.mode}</StatusPill>
                    </dd>
                  </div>
                  <div>
                    <dt>Kill switch at that time</dt>
                    <dd>
                      {operations.kill_state === "UNKNOWN" ? (
                        <Value shown={unknownValue("the file does not know it")} />
                      ) : (
                        <StatusPill tone={operations.kill_state === "ENGAGED" ? "danger" : "neutral"}>{operations.kill_state}</StatusPill>
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>Cost for each independent event</dt>
                    <dd>
                      <Value shown={decimal(operations.cost_per_event_usd, "the cost is not known")} unit="USD" />
                    </dd>
                  </div>
                  <div>
                    <dt>Origin of the evidence</dt>
                    <dd>
                      <Token>{operations.evidence_origin}</Token>
                    </dd>
                  </div>
                  <div>
                    <dt>Most it can show</dt>
                    <dd>
                      <Token>{operations.evidence_ceiling}</Token>
                    </dd>
                  </div>
                  <div>
                    <dt>Live orders and capital</dt>
                    <dd>
                      {operations.live_orders} orders, {operations.capital_usd} USD
                    </dd>
                  </div>
                </dl>
                <h3 className="subsection-title">What still blocks ({operations.blockers.length})</h3>
                <ReasonCodes codes={operations.blockers} />
                <h3 className="subsection-title">Receipts behind this section</h3>
                <DataTable label="Receipts of the operations section" headers={["Kind", "Receipt", "Recorded at"]}>
                  {operations.receipts.map((receipt) => (
                    <tr key={receipt.kind}>
                      <td>{receipt.kind}</td>
                      <td>
                        <Token>{receipt.receipt_id}</Token>
                      </td>
                      <td>
                        <Value shown={word(utc(receipt.recorded_at), "the receipt has no time")} />
                      </td>
                    </tr>
                  ))}
                </DataTable>
                <Source name="projection file of the improvement command, checked against its digest" last={utc(operations.generated_at)} />
              </>
            )
          }
        </QueryState>
      )}
    </Panel>
  );
}

const LOCAL_REASONS: Record<string, string> = {
  NATIVE_WORK_RUNS: "Native work ran and comes first.",
  PREMIUM_WORK_RUNS: "The ChatGPT plan was answering a task and comes first.",
  TOO_LITTLE_FREE_MEMORY: "Too little memory was free.",
  MEMORY_PRESSURE: "Other work waited for memory.",
  CPU_PRESSURE: "Other work waited for the processor.",
  LOCAL_MODEL_NOT_STARTED: "The local model did not start in time.",
  ANSWER_TOO_SLOW: "The answer took too long and was dropped.",
  NO_SENTENCE_KEPT: "No sentence passed the check against its figures.",
};

/** The one thing the local model does: words for counted figures. The figures stand beside them, and nothing else reads this. */
function LocalModelPanel() {
  const notes = useQuery(opsHealthQuery).data?.local_notes;
  if (notes === undefined) return null;
  const used = notes.state === "READ" ? ([...notes.runs].reverse().find((run) => run.used !== null)?.used ?? null) : null; // of the last run that got an answer
  return (
    <Panel title="Local model, technical notes only">
      <Notice>
        <strong>Words of a small model on this server. They may be wrong and nothing acts on them.</strong> It sees no market, forecast or trade. All
        research judgments come from the ChatGPT plan or wait for it.
      </Notice>
      {notes.state === "NOT_RUN_YET" && <StateSurface kind="empty">No note has been tried yet.</StateSurface>}
      {notes.state === "FAILED" && <StateSurface kind="error">The file of the local model cannot be read.</StateSurface>}
      {notes.state === "READ" && (
        <>
          {notes.note === null ? (
            <StateSurface kind="empty">No note has been written yet.</StateSurface>
          ) : (
            <>
              <p>
                Note of <Moment ns={notes.note.at_ns} />
              </p>
              <ul>
                {notes.note.lines.map((line, index) => (
                  <li key={index}>
                    {line.text} <span className="muted">({line.facts.map((name) => notes.note?.facts[name]).join("; ")})</span>
                  </li>
                ))}
              </ul>
              {notes.note.left_out > 0 && <p className="muted">Sentences left out because they did not match their figures: {notes.note.left_out}.</p>}
            </>
          )}
          <MetricGrid>
            <Metric label="Model" value={<Token>{notes.model}</Token>} />
            <Metric label="Last try" value={<Moment ns={notes.last.at_ns} />} />
            <Metric label="Result" value={notes.last.reason === null ? "Note written" : (LOCAL_REASONS[notes.last.reason] ?? <Token>{notes.last.reason}</Token>)} />
            <Metric
              label="Load / answer time, last answer"
              value={used === null ? "no answer yet" : `${used.load_seconds} s / ${used.answer_seconds} s`}
            />
            <Metric label="Most memory, last answer" value={used?.peak_memory_gib == null ? "not known" : `${used.peak_memory_gib} GiB`} />
            <Metric label="Written of the last tries" value={`${notes.runs.filter((run) => run.state === "WRITTEN").length} of ${notes.runs.length}`} />
          </MetricGrid>
        </>
      )}
    </Panel>
  );
}

function AuthorityTab() {
  const portfolio = useQuery(opsPortfolioQuery);
  const gatewayStatus = useQuery(opsGatewayStatusQuery);
  const gatewayAudit = useQuery(opsGatewayAuditQuery);
  const paperSummary = useQuery(opsPaperSummaryQuery);
  const paperRisk = useQuery(opsPaperRiskQuery);
  return (
    <>
      <Notice>
        <strong>Separate sources, separate meanings.</strong> Portfolio policy and budget reservations, simulated paper
        state and recorded gateway state are shown side by side, never combined. None of them is current authenticated
        account risk, host or network eligibility, Gate-C eligibility or execution / live authority.
      </Notice>
      <div className="ops-grid">
        <PortfolioAuthorityPanel portfolio={portfolio} />
        <RecordedGatewayPanel status={gatewayStatus} />
        <SimulatedPaperPanel summary={paperSummary} risk={paperRisk} />
      </div>
      <StrategyReservationsPanel portfolio={portfolio} />
      <RecordedGatewayEventsPanel audit={gatewayAudit} />
    </>
  );
}

function RecordsTab({ part }: { part: "operations" | "improvement" }) {
  const agentImprovement = useQuery(opsAgentImprovementQuery);
  const researchLoop = useQuery({ ...opsResearchLoopQuery, enabled: part === "operations" });
  return part === "operations" ? (
    <>
      <ResearchLoopPanel loop={researchLoop} />
      <LocalModelPanel />
      <RecordedOperationsPanel projection={agentImprovement} />
    </>
  ) : (
    <AgentImprovementPanel projection={agentImprovement} />
  );
}

const OPS_TABS = [
  ["authority", "Policy and capacity"],
  ["operations", "Recorded operations"],
  ["improvement", "Agent improvement"],
] as const;

export function OpsView() {
  const tab = useTab(OPS_TABS.map(([name]) => name));
  return (
    <>
      <Tabs label="Parts of operations" tabs={OPS_TABS} active={tab} />
      {tab === "authority" ? <AuthorityTab /> : <RecordsTab part={tab} />}
      <p className="page-foot">
        <AskHermes view="operations">Ask Hermes about operations</AskHermes>
      </p>
    </>
  );
}
