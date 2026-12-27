import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  alphaCandidateDetailQuery,
  alphaCandidatesQuery,
  alphaDiscoveryQueueQuery,
  alphaEpisodeDetailQuery,
  alphaMemoryQuery,
  type AlphaResolutionStatus,
  type AlphaSourceReference,
  alphaTriageDetailQuery,
  type ContextStatus,
  type DiscoveryLaneName,
  experimentCountsQuery,
  experimentDetailQuery,
  experimentsQuery,
  hermesAssessmentDetailQuery,
  hermesAssessmentsQuery,
  type HermesNonAuthority,
  type LatestHermesAssessment,
  type LifecycleAllocation,
  type ResearchResultState,
  strategiesQuery,
  strategyDetailQuery,
} from "../api";
import { QueueAllocationChart } from "../charts";
import { StrategyCommands } from "../commands";
import {
  AskHermes,
  Button,
  DataTable,
  DetailList,
  isEmptyList,
  JsonBlock,
  Metric,
  MetricGrid,
  Notice,
  Panel,
  QueryState,
  RefList,
  StatusPill,
  TextList,
  Token,
  type Tone,
  yesNo,
} from "../ui";

function ExperimentDetailPanel({ experimentId, onClose }: { experimentId: string; onClose: () => void }) {
  const detail = useQuery(experimentDetailQuery(experimentId));
  return (
    <Panel title="Experiment detail · evidence status only">
      <div className="panel-actions">
        <AskHermes view="experiment" id={experimentId} />
        <Button variant="secondary" onClick={onClose}>
          Close detail
        </Button>
      </div>
      <QueryState query={detail} label="experiment detail">
        {(item) => (
          <dl className="detail-grid">
            {Object.entries(item).map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd className="token">{Array.isArray(value) ? value.join(", ") || "—" : String(value ?? "—")}</dd>
              </div>
            ))}
          </dl>
        )}
      </QueryState>
    </Panel>
  );
}

export function ExperimentsView() {
  const experiments = useQuery(experimentsQuery);
  const counts = useQuery(experimentCountsQuery);
  const [selected, setSelected] = useState<string | null>(null);
  return (
    <>
      <QueryState query={counts} label="research ledger counts">
        {(data) => (
          <Panel title="Research ledger">
            <MetricGrid>
              <Metric label="Experiments" value={data.experiments.experiment_count} />
              <Metric label="Lifecycle receipts" value={data.experiments.lifecycle_count} />
              <Metric label="Evidence receipts" value={data.experiments.evidence_count} />
            </MetricGrid>
            <p className="muted">Three distinct counts from the experiment registry; none is derived from another.</p>
          </Panel>
        )}
      </QueryState>
      <QueryState query={experiments} label="experiments" isEmpty={isEmptyList}>
        {(data) => (
          <Panel title="Preregistered experiments">
            <DataTable label="Preregistered experiments" headers={["Experiment", "Trial", "Lifecycle", "Evidence result", "Use of held-out data"]}>
              {data.items.map((item) => (
                <tr key={item.experiment_id} className={item.experiment_id === selected ? "selected" : undefined}>
                  <td>
                    <Button variant="link" onClick={() => setSelected(item.experiment_id)}>
                      <span className="token">{item.experiment_id}</span>
                    </Button>
                  </td>
                  <td>{item.trial_number}</td>
                  <td>{item.lifecycle_state || "Not started"}</td>
                  <td>
                    <StatusPill>{item.result_status || "No evidence"}</StatusPill>
                  </td>
                  <td>
                    {item.oos_exposure_ordinal == null
                      ? "—"
                      : item.oos_exposure_ordinal === 1
                        ? "First look"
                        : "Reused / diagnostic"}
                  </td>
                </tr>
              ))}
            </DataTable>
          </Panel>
        )}
      </QueryState>
      {selected && <ExperimentDetailPanel experimentId={selected} onClose={() => setSelected(null)} />}
    </>
  );
}

// ---------------------------------------------------------------------------
// S10-CC-RESEARCH-01 research views: StrategyLifecycle state + Hermes soft judgments.
// Read only. Lifecycle state, Hermes judgments and portfolio/execution/Gate-C/live
// authority stay visibly separate; no control here changes any of them.
// ---------------------------------------------------------------------------

const CONTEXT_TONE: Record<ContextStatus, Tone> = {
  CURRENT: "success",
  STALE_CONTEXT: "warning",
  TARGET_MISSING: "danger",
};

function ContextPill({ status }: { status: ContextStatus }) {
  return <StatusPill tone={CONTEXT_TONE[status]}>{status}</StatusPill>;
}

function AllocationText({ allocation }: { allocation: LifecycleAllocation | null }) {
  if (!allocation) return <>No lifecycle allocation</>;
  return (
    <>
      Budget class {allocation.risk_band}: {allocation.active_budget_usd} USD reserved. A reservation only, live trading is off.
    </>
  );
}

function LatestAssessment({ latest }: { latest: LatestHermesAssessment | null }) {
  if (!latest) {
    return (
      <p className="muted">
        No Hermes soft assessment available (none recorded for this version, or the Hermes source is unavailable).
      </p>
    );
  }
  return (
    <DetailList
      items={[
        ["Assessment", <Token>{latest.assessment_id}</Token>],
        ["Context", <ContextPill status={latest.context_status} />],
        ["Information cutoff", <span className="mono">{latest.information_cutoff}</span>],
        ["Confidence", latest.confidence_label],
        ["Lifecycle action (soft)", latest.lifecycle_action],
        ["Recommended health (soft)", latest.recommended_health_state],
        ["Risk direction (soft)", latest.risk_direction],
        ["Target risk band (soft)", latest.target_risk_band ?? "—"],
      ]}
    />
  );
}

function StrategyDetailPanel({ strategyVersionId, onClose }: { strategyVersionId: string; onClose: () => void }) {
  const detail = useQuery(strategyDetailQuery(strategyVersionId));
  return (
    <Panel title="Strategy version · lifecycle state">
      <div className="panel-actions">
        <AskHermes view="strategy" id={strategyVersionId} />
        <Button variant="secondary" onClick={onClose}>
          Close detail
        </Button>
      </div>
      <QueryState query={detail} label="strategy detail">
        {(item) => (
          <div className="detail-stack">
            <DetailList
              items={[
                ["Strategy version", <Token>{item.strategy_version_id}</Token>],
                ["Label", item.strategy_label],
                [
                  "Family",
                  <>
                    {item.family.family_label} · <Token>{item.family.family_key}</Token>
                  </>,
                ],
                ["Family ID", <Token>{item.family.strategy_family_id}</Token>],
                ["Parent version", <Token>{item.parent_strategy_version_id ?? "Root (no parent)"}</Token>],
                ["Evidence posture", item.evidence_posture],
                ["Adaptation class", item.adaptation_class],
                ["Code identity", <Token>{item.strategy_code_identity}</Token>],
                ["Created (ns)", <span className="mono">{item.created_time_ns}</span>],
                ["Creation provenance", <Token>{item.creation_provenance}</Token>],
              ]}
            />
            <section className="evidence-section">
              <h3>Lineage · root → this version</h3>
              <ol className="lineage">
                {item.lineage_strategy_version_ids.map((id) => (
                  <li key={id} className={id === item.strategy_version_id ? "lineage-current" : undefined}>
                    <Token>{id}</Token>
                  </li>
                ))}
              </ol>
            </section>
            <section className="evidence-section">
              <h3>Current lifecycle state</h3>
              <DetailList
                items={[
                  ["Health", <StatusPill>{item.current_state.health_state ?? "Unknown"}</StatusPill>],
                  ["Active portfolio policy", <Token>{item.current_state.active_policy_id ?? "None active"}</Token>],
                  ["Lifecycle allocation", <AllocationText allocation={item.current_state.allocation} />],
                  ["Lifecycle context sha256", <Token>{item.current_state.strategy_lifecycle_context_sha256}</Token>],
                ]}
              />
              <p className="muted">Allocation is a lifecycle budget reservation, not actual exposure, positions or orders.</p>
              <h3>Active restrictions</h3>
              {item.current_state.active_restrictions.length === 0 ? (
                <p className="muted">No active restrictions.</p>
              ) : (
                <ul className="ref-list">
                  {item.current_state.active_restrictions.map((restriction) => (
                    <li key={restriction.restriction_receipt_id}>
                      <StatusPill tone="warning">{restriction.restriction_kind}</StatusPill>{" "}
                      <Token>{restriction.restriction_key}</Token>
                      {restriction.max_active_budget_usd !== null && <> · cap {restriction.max_active_budget_usd} USD</>}
                    </li>
                  ))}
                </ul>
              )}
            </section>
            <StrategyCommands item={item} />
            <section className="evidence-section">
              <h3>Strategy definition</h3>
              {Object.entries(item.strategy_definition).map(([key, value]) => (
                <div key={key} className="definition-entry">
                  <h4>{key}</h4>
                  <JsonBlock value={value} />
                </div>
              ))}
              <h4>adaptive_bounds</h4>
              <JsonBlock value={item.adaptive_bounds} />
            </section>
            <RefList title="Evidence references" refs={item.evidence_refs} />
            <section className="evidence-section">
              <h3>Latest Hermes soft assessment</h3>
              <LatestAssessment latest={item.latest_hermes_assessment} />
            </section>
          </div>
        )}
      </QueryState>
    </Panel>
  );
}

export function StrategiesView() {
  const strategies = useQuery(strategiesQuery);
  const [selected, setSelected] = useState<string | null>(null);
  return (
    <>
      <Notice>
        <strong>Lifecycle state, not trading authority.</strong> Allocation is a lifecycle budget reservation, not actual
        exposure. Hermes columns show soft advisory judgments with their context status (CURRENT, STALE_CONTEXT or
        TARGET_MISSING). Nothing here is approval to trade, Gate-C eligibility, execution readiness or live permission.
      </Notice>
      <div className={selected ? "split" : undefined}>
        <QueryState query={strategies} label="strategy versions" isEmpty={isEmptyList}>
          {(data) => (
            <Panel title="Strategy versions">
              <DataTable
                label="Strategy versions"
                headers={["Strategy", "Health", "Lifecycle allocation", "Restrictions", "Hermes soft context"]}
              >
                {data.items.map((item) => (
                  <tr key={item.strategy_version_id} className={item.strategy_version_id === selected ? "selected" : undefined}>
                    <td>
                      <Button variant="link" onClick={() => setSelected(item.strategy_version_id)}>
                        {item.strategy_label}
                      </Button>
                      <br />
                      <Token>{item.strategy_version_id}</Token>
                      <br />
                      <span className="muted">
                        {item.evidence_posture} · {item.adaptation_class} · {item.evidence_ref_count} evidence refs
                      </span>
                    </td>
                    <td>
                      <StatusPill>{item.current_health_state ?? "Unknown"}</StatusPill>
                    </td>
                    <td>
                      <AllocationText allocation={item.current_allocation} />
                    </td>
                    <td className="num">{item.active_restriction_count}</td>
                    <td>
                      {item.latest_hermes_assessment ? (
                        <>
                          <ContextPill status={item.latest_hermes_assessment.context_status} />
                          <br />
                          {item.latest_hermes_assessment.lifecycle_action} · {item.latest_hermes_assessment.confidence_label}
                        </>
                      ) : (
                        <span className="muted">No Hermes assessment</span>
                      )}
                    </td>
                  </tr>
                ))}
              </DataTable>
            </Panel>
          )}
        </QueryState>
        {selected && <StrategyDetailPanel strategyVersionId={selected} onClose={() => setSelected(null)} />}
      </div>
    </>
  );
}

const NON_AUTHORITY_LABELS: [keyof HermesNonAuthority, string][] = [
  ["canonical_soft_strategy_decision", "Canonical soft strategy decision"],
  ["no_credential_authority", "No credential authority"],
  ["no_portfolio_policy_authority", "No portfolio policy authority"],
  ["no_hard_risk_override", "No hard risk override"],
  ["no_paper_execution_authority", "No paper execution authority"],
  ["no_order_authority", "No order authority"],
  ["no_execution_authority", "No execution authority"],
  ["no_live_authority", "No live authority"],
];

function HermesDetailPanel({ assessmentId, onClose }: { assessmentId: string; onClose: () => void }) {
  const detail = useQuery(hermesAssessmentDetailQuery(assessmentId));
  return (
    <Panel title="Hermes soft assessment · research judgment only">
      <div className="panel-actions">
        <AskHermes view="assessment" id={assessmentId} />
        <Button variant="secondary" onClick={onClose}>
          Close detail
        </Button>
      </div>
      <QueryState query={detail} label="assessment detail">
        {(item) => (
          <div className="detail-stack">
            <p className="summary">{item.assessment_summary}</p>
            <DetailList
              items={[
                ["Assessment", <Token>{item.assessment_id}</Token>],
                ["Strategy version", <Token>{item.strategy_version_id}</Token>],
                ["Strategy family", <Token>{item.strategy_family_id}</Token>],
                ["Predecessor", <Token>{item.predecessor_assessment_id ?? "None (first assessment)"}</Token>],
                ["Context", <ContextPill status={item.context_status} />],
                ["Information cutoff", <span className="mono">{item.information_cutoff}</span>],
                ["Decision time (ns)", <span className="mono">{item.decision_time_ns}</span>],
                ["Trigger", item.trigger],
                ["Confidence", item.confidence_label],
              ]}
            />
            <section className="evidence-section">
              <h3>Soft lifecycle / risk recommendation</h3>
              <DetailList
                items={[
                  ["Lifecycle action", item.lifecycle_action],
                  ["Recommended health", item.recommended_health_state],
                  ["Risk direction", item.risk_direction],
                  ["Target risk band", item.target_risk_band ?? "—"],
                  [
                    "Adaptation recommendation",
                    item.adaptation_recommendation ? (
                      <>
                        {item.adaptation_recommendation.kind} · {item.adaptation_recommendation.summary}
                        <JsonBlock value={item.adaptation_recommendation.parameter_updates} />
                      </>
                    ) : (
                      "None"
                    ),
                  ],
                ]}
              />
              <p className="muted">A recommendation is advisory. It changes no lifecycle state, allocation, policy or order.</p>
            </section>
            <div className="evidence-columns">
              <TextList title="Evidence for" items={item.evidence_for} />
              <TextList title="Evidence against" items={item.evidence_against} />
              <TextList title="Uncertainties" items={item.uncertainties} />
              <TextList title="Known missing data" items={item.known_missing_data} />
              <TextList title="Falsification checks performed" items={item.falsification_checks_performed} />
              <TextList title="Limitations" items={item.limitations} />
              <TextList title="What would change the conclusion" items={item.what_would_change_the_conclusion} />
              <TextList title="Suggested next research steps" items={item.suggested_next_research_steps} />
            </div>
            <RefList title="Subject references" refs={item.subject_refs} />
            <RefList title="Input evidence references" refs={item.input_evidence_refs} />
            <section className="evidence-section">
              <h3>Context binding</h3>
              <DetailList
                items={[
                  ["Assessed context sha256", <Token>{item.strategy_lifecycle_context_sha256}</Token>],
                  ["Lifecycle store head at assessment", <Token>{item.lifecycle_store_head_entry_hash ?? "—"}</Token>],
                  ["Active policy at assessment", <Token>{item.active_policy_id ?? "None active"}</Token>],
                ]}
              />
            </section>
            <section className="evidence-section">
              <h3>Run metadata</h3>
              <DetailList
                items={[
                  [
                    "Provider / model",
                    <>
                      {item.run.provider_label} · {item.run.model_label}
                    </>,
                  ],
                  ["Hermes version", item.run.hermes_version],
                  ["Terminal status", item.run.terminal_status],
                  [
                    "Run window (UTC)",
                    <span className="mono">
                      {item.run.start_utc} → {item.run.end_utc}
                    </span>,
                  ],
                  [
                    "Estimated cost",
                    <>
                      {item.run.estimated_cost_usd ?? "—"} USD · {item.run.cost_status ?? "—"} · {item.run.cost_source ?? "—"}
                    </>,
                  ],
                  ["Run record", <Token>{item.run_record_id}</Token>],
                  [
                    "Runtime request / receipt",
                    <>
                      <Token>{item.runtime_request_id}</Token>
                      <br />
                      <Token>{item.runtime_receipt_id}</Token>
                    </>,
                  ],
                ]}
              />
            </section>
            <section className="evidence-section">
              <h3>Non-authority</h3>
              <ul className="flag-list">
                {NON_AUTHORITY_LABELS.map(([flag, label]) => (
                  <li key={flag}>
                    <StatusPill tone={item.non_authority[flag] ? "neutral" : "danger"}>
                      {item.non_authority[flag] ? "TRUE" : "FALSE"}
                    </StatusPill>{" "}
                    {label}
                  </li>
                ))}
              </ul>
            </section>
          </div>
        )}
      </QueryState>
    </Panel>
  );
}

export function HermesView() {
  const assessments = useQuery(hermesAssessmentsQuery);
  const [selected, setSelected] = useState<string | null>(null);
  return (
    <>
      <Notice>
        <strong>Hermes assessments are soft research judgments.</strong> They do not grant portfolio, execution, Gate-C
        or live authority. Context status compares each assessment with the current lifecycle context: CURRENT,
        STALE_CONTEXT (lifecycle changed since the assessment) or TARGET_MISSING.
      </Notice>
      <div className={selected ? "split" : undefined}>
        <QueryState query={assessments} label="Hermes assessments" isEmpty={isEmptyList}>
          {(data) => (
            <Panel title="Hermes soft assessments">
              <DataTable label="Hermes soft assessments" headers={["Assessment", "Strategy", "Soft recommendation", "Confidence", "Context"]}>
                {data.items.map((item) => (
                  <tr key={item.assessment_id} className={item.assessment_id === selected ? "selected" : undefined}>
                    <td>
                      <Button variant="link" onClick={() => setSelected(item.assessment_id)}>
                        <span className="token">{item.assessment_id}</span>
                      </Button>
                      <br />
                      <span className="mono muted">
                        {item.information_cutoff} · {item.decision_time_ns}
                      </span>
                    </td>
                    <td>
                      <Token>{item.strategy_version_id}</Token>
                    </td>
                    <td>
                      {item.lifecycle_action} · {item.recommended_health_state}
                      <br />
                      <span className="muted">
                        Risk {item.risk_direction}
                        {item.target_risk_band ? " → " + item.target_risk_band : ""}
                      </span>
                    </td>
                    <td>{item.confidence_label}</td>
                    <td>
                      <ContextPill status={item.context_status} />
                    </td>
                  </tr>
                ))}
              </DataTable>
            </Panel>
          )}
        </QueryState>
        {selected && <HermesDetailPanel assessmentId={selected} onClose={() => setSelected(null)} />}
      </div>
    </>
  );
}

// ---------------------------------------------------------------------------
// S10-CC-RESEARCH-02 Alpha workspace: recorded Alpha Factory research memory and the latest
// recorded Alpha Discovery queue. Read only. Research records never become qualification,
// strategy selection, trade priority, execution or live authority, and no source is fetched.
// ---------------------------------------------------------------------------

const RESULT_TONE: Record<ResearchResultState, Tone> = {
  RESEARCH_SUPPORTIVE: "success",
  NO_EDGE_CURRENTLY: "neutral",
  HYPOTHESIS_FALSIFIED: "neutral",
  DATA_INSUFFICIENT: "warning",
  EXECUTION_UNECONOMIC: "neutral",
  WATCH_FOR_CHANGE: "warning",
  RESEARCH_STALE: "warning",
  REOPEN_TRIGGERED: "warning",
  MECHANISM_FAMILY_EXHAUSTED: "neutral",
};

function ResultStatePill({ state }: { state: ResearchResultState }) {
  return <StatusPill tone={RESULT_TONE[state]}>{state}</StatusPill>;
}

function LaneTags({ lanes, multiLane }: { lanes: string[]; multiLane: boolean }) {
  return (
    <span className="tag-row">
      {lanes.map((lane) => (
        <StatusPill key={lane}>{lane}</StatusPill>
      ))}
      {multiLane && <span className="muted">multi-lane</span>}
    </span>
  );
}

/** Canonical JSON text from a record, pretty-printed for reading only. */
function JsonText({ value }: { value: string }) {
  let pretty = value;
  try {
    pretty = JSON.stringify(JSON.parse(value), null, 2);
  } catch {
    // Keep the canonical text as recorded.
  }
  return <pre className="json-block">{pretty}</pre>;
}

/** Source locators are canonical evidence metadata shown as text only: never linked or fetched. */
function SourceReferenceList({ sources }: { sources: AlphaSourceReference[] }) {
  return (
    <section className="evidence-section">
      <h3>Source references</h3>
      {sources.length === 0 ? (
        <p className="muted">None recorded.</p>
      ) : (
        <ul className="ref-list source-list">
          {sources.map((source) => (
            <li key={source.source_reference_id}>
              <strong>{source.title}</strong> <StatusPill>{source.source_kind}</StatusPill>{" "}
              <StatusPill>{source.source_class}</StatusPill>
              <br />
              <span className="locator">{source.source_locator}</span>
              <br />
              <span className="muted">
                Observed <span className="mono">{source.observed_at}</span> · {source.provenance}
              </span>
              <br />
              <Token>{source.source_reference_id}</Token>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function AlphaEpisodePanel({ researchEpisodeId, onClose }: { researchEpisodeId: string; onClose: () => void }) {
  const detail = useQuery(alphaEpisodeDetailQuery(researchEpisodeId));
  return (
    <Panel title="Research episode · recorded evidence">
      <div className="panel-actions">
        <Button variant="secondary" onClick={onClose}>
          Close episode
        </Button>
      </div>
      <QueryState query={detail} label="research episode">
        {(item) => (
          <div className="detail-stack">
            <p className="summary">{item.thesis}</p>
            <DetailList
              items={[
                ["Research episode", <Token>{item.research_episode_id}</Token>],
                ["Research state", <ResultStatePill state={item.result_state} />],
                ["Confidence", item.confidence_label],
                ["Evidence lanes", <LaneTags lanes={item.evidence_lanes} multiLane={item.is_multi_lane} />],
                ["Research question", item.research_question],
                ["Research as of", <span className="mono">{item.research_as_of}</span>],
                ["Candidate", <Token>{item.candidate_id}</Token>],
                ["Hypothesis family", <Token>{item.hypothesis_family_id}</Token>],
                ["Predecessor episode", <Token>{item.predecessor_episode_id ?? "None (lineage root)"}</Token>],
                ["Reopens episode", <Token>{item.reopened_episode_id ?? "—"}</Token>],
                ["Episode version", <Token>{item.episode_version}</Token>],
              ]}
            />
            {item.result_state === "RESEARCH_SUPPORTIVE" && (
              <p className="muted">
                RESEARCH_SUPPORTIVE means further deterministic qualification may be worthwhile. It is not a qualification
                pass, proven predictive edge, positive out-of-sample result, executable edge or trading readiness.
              </p>
            )}
            <div className="evidence-columns">
              <TextList title="Tested assumptions" items={item.tested_assumptions} />
              <TextList title="Evidence for" items={item.evidence_for} />
              <TextList title="Evidence against" items={item.evidence_against} />
              <TextList title="Uncertainties" items={item.uncertainties} />
              <TextList title="Known missing data" items={item.known_missing_data} />
              <TextList title="Falsification checks performed" items={item.falsification_checks_performed} />
              <TextList title="Limitations" items={item.limitations} />
              <TextList title="What would change the conclusion" items={item.what_would_change_the_conclusion} />
              <TextList title="Suggested next research steps" items={item.suggested_next_research_steps} />
              <TextList title="Material change basis" items={item.material_change_basis} />
            </div>
            <section className="evidence-section">
              <h3>Exact scope (this result applies here only)</h3>
              <JsonText value={item.exact_scope_json} />
              <h3>Evidence regime</h3>
              <JsonText value={item.evidence_regime_json} />
            </section>
            <SourceReferenceList sources={item.source_references} />
            <RefList title="Deterministic evidence references (opaque)" refs={item.deterministic_evidence_refs} />
            <section className="evidence-section">
              <h3>Producer provenance</h3>
              <DetailList
                items={[
                  ["Producer", item.producer_type],
                  ["Producer version", <Token>{item.producer_version}</Token>],
                  ["Producer receipt", <Token>{item.producer_receipt_ref ?? "—"}</Token>],
                  ["Creation provenance", <Token>{item.creation_provenance}</Token>],
                  ["Human review required", yesNo(item.human_review_required)],
                ]}
              />
            </section>
          </div>
        )}
      </QueryState>
    </Panel>
  );
}

function AlphaCandidatePanel({
  candidateId,
  selectedEpisode,
  onSelectEpisode,
  onClose,
}: {
  candidateId: string;
  selectedEpisode: string | null;
  onSelectEpisode: (researchEpisodeId: string) => void;
  onClose: () => void;
}) {
  const detail = useQuery(alphaCandidateDetailQuery(candidateId));
  return (
    <Panel title="Research candidate · recorded lineage">
      <div className="panel-actions">
        <Button variant="secondary" onClick={onClose}>
          Close candidate
        </Button>
      </div>
      <QueryState query={detail} label="candidate lineage">
        {(data) => {
          const leaves = new Set(data.lineage_summary.leaf_episode_ids);
          return (
            <div className="detail-stack">
              <p className="summary">{data.candidate.thesis}</p>
              <DetailList
                items={[
                  ["Candidate", <Token>{data.candidate.candidate_id}</Token>],
                  ["Title", data.candidate.title],
                  ["Research question", data.candidate.research_question],
                  ["Evidence lanes", <LaneTags lanes={data.candidate.evidence_lanes} multiLane={data.candidate.is_multi_lane} />],
                  ["Scope key", <Token>{data.candidate.scope_key}</Token>],
                  ["Mechanism hint", data.candidate.mechanism_hint],
                  ["Novelty fingerprint", <Token>{data.candidate.novelty_fingerprint}</Token>],
                  ["Discovery provenance", <Token>{data.candidate.discovery_provenance}</Token>],
                  ["Human review required", yesNo(data.candidate.human_review_required)],
                ]}
              />
              <section className="evidence-section">
                <h3>Novelty dimensions</h3>
                <JsonText value={data.candidate.novelty_dimensions_json} />
              </section>
              <RefList title="Subject references" refs={data.candidate.subject_refs} />
              <section className="evidence-section">
                <h3>
                  Research lineage · {data.lineage_summary.family_count} families · {data.lineage_summary.episode_count}{" "}
                  episodes · {data.lineage_summary.leaf_episode_count} research leaves
                </h3>
                <p className="muted">
                  A research leaf is an episode no later episode of the same lineage builds on or reopens. Several leaves
                  can coexist; a leaf is not a qualification, approval or trading signal.
                </p>
                {data.hypothesis_families.map((family) => (
                  <div key={family.hypothesis_family_id} className="family-block">
                    <h4>{family.family_name}</h4>
                    <p className="muted">
                      {family.falsifiable_theme} · mechanism <Token>{family.mechanism_key}</Token>
                    </p>
                    <p className="muted">
                      Family <Token>{family.hypothesis_family_id}</Token> · fingerprint{" "}
                      <Token>{family.mechanism_fingerprint}</Token>
                    </p>
                    <ol className="lineage">
                      {data.research_episodes
                        .filter((episode) => episode.hypothesis_family_id === family.hypothesis_family_id)
                        .map((episode) => (
                          <li
                            key={episode.research_episode_id}
                            className={episode.research_episode_id === selectedEpisode ? "lineage-current" : undefined}
                          >
                            <Button variant="link" onClick={() => onSelectEpisode(episode.research_episode_id)}>
                              <span className="token">{episode.research_episode_id}</span>
                            </Button>
                            <div className="tag-row">
                              <ResultStatePill state={episode.result_state} />
                              <span className="muted">
                                #{episode.sequence_number} · {episode.confidence_label} · {episode.producer_type}
                              </span>
                              {leaves.has(episode.research_episode_id) && <StatusPill>research leaf</StatusPill>}
                            </div>
                            {episode.predecessor_episode_id && (
                              <div className="muted">
                                Builds on <Token>{episode.predecessor_episode_id}</Token>
                              </div>
                            )}
                            {episode.reopened_episode_id && (
                              <div className="muted">
                                Reopens <Token>{episode.reopened_episode_id}</Token> (appended; the earlier episode is
                                unchanged)
                              </div>
                            )}
                          </li>
                        ))}
                    </ol>
                  </div>
                ))}
              </section>
              <SourceReferenceList sources={data.source_references} />
              <RefList title="Deterministic evidence references (opaque)" refs={data.deterministic_evidence_refs} />
            </div>
          );
        }}
      </QueryState>
    </Panel>
  );
}

function ResearchMemoryPane() {
  const memory = useQuery(alphaMemoryQuery);
  const candidates = useQuery(alphaCandidatesQuery);
  const [candidate, setCandidate] = useState<string | null>(null);
  const [episode, setEpisode] = useState<string | null>(null);
  const selectCandidate = (candidateId: string | null) => {
    setCandidate(candidateId);
    setEpisode(null);
  };
  return (
    <>
      <Notice>
        <strong>Alpha Factory records research history.</strong>{" "}
        RESEARCH_SUPPORTIVE is not qualification, executable edge, profitability or trading authority.
        Negative results describe their exact recorded scope and evidence regime only, never a permanent market or category
        blacklist. A reopen appends new lineage; earlier episodes are never rewritten.
      </Notice>
      <QueryState query={memory} label="Alpha research memory">
        {(data) => (
          <>
            <MetricGrid>
              <Metric label="Candidates" value={data.record_counts.opportunity_candidates} />
              <Metric label="Hypothesis families" value={data.record_counts.hypothesis_families} />
              <Metric label="Research episodes" value={data.record_counts.research_episodes} />
              <Metric label="Source references" value={data.record_counts.research_source_references} />
              <Metric label="Registry rows" value={data.total_rows} />
            </MetricGrid>
            <p className="muted">
              Recorded research memory · registry head <Token>{data.head_entry_hash ?? "Empty registry (no records)"}</Token>
            </p>
          </>
        )}
      </QueryState>
      <div className={candidate ? "split" : undefined}>
        <QueryState query={candidates} label="research candidates" isEmpty={isEmptyList}>
          {(data) => (
            <Panel title="Research candidates · registry order (newest record first)">
              <DataTable label="Research candidates" headers={["Candidate", "Evidence lanes", "Lineage"]}>
                {data.items.map((item) => (
                  <tr key={item.candidate_id} className={item.candidate_id === candidate ? "selected" : undefined}>
                    <td>
                      <Button variant="link" onClick={() => selectCandidate(item.candidate_id)}>
                        {item.title}
                      </Button>
                      <br />
                      <Token>{item.candidate_id}</Token>
                      <br />
                      <span className="muted">{item.research_question}</span>
                    </td>
                    <td>
                      <LaneTags lanes={item.evidence_lanes} multiLane={item.is_multi_lane} />
                    </td>
                    <td className="num">
                      {item.family_count} families
                      <br />
                      {item.episode_count} episodes
                      <br />
                      {item.leaf_episode_count} research leaves
                    </td>
                  </tr>
                ))}
              </DataTable>
            </Panel>
          )}
        </QueryState>
        {candidate && (
          <AlphaCandidatePanel
            candidateId={candidate}
            selectedEpisode={episode}
            onSelectEpisode={setEpisode}
            onClose={() => selectCandidate(null)}
          />
        )}
      </div>
      {episode && <AlphaEpisodePanel researchEpisodeId={episode} onClose={() => setEpisode(null)} />}
    </>
  );
}

const LANE_SECTIONS: [DiscoveryLaneName, string, string][] = [
  ["core", "Core priority", "Research allocation lane; not trade priority."],
  ["exploration", "Exploration", "Coverage-seeking research allocation."],
  ["audit", "Audit", "Deterministic audit sample of the remaining research pool."],
  ["deferred", "Deferred", "Waiting on capture refresh before research."],
  ["skipped_ineligible", "Skipped · ineligible", "Market status outside the recorded policy."],
  ["skipped_capacity", "Skipped · capacity", "Eligible but outside the recorded queue capacity."],
];

const RESOLUTION_TONE: Record<AlphaResolutionStatus, Tone> = {
  RESOLVED: "success",
  NOT_BOUND: "neutral",
  UNAVAILABLE: "warning",
  HEAD_MISMATCH: "danger",
};

const RESOLUTION_TEXT: Record<AlphaResolutionStatus, string> = {
  RESOLVED:
    "The verified Alpha Factory registry head equals the Alpha-memory binding head recorded on this triage; only the canonical matched ids are resolved.",
  NOT_BOUND:
    "This triage was recorded without an Alpha-memory binding head (for example a historical replay); no Alpha records are resolved.",
  UNAVAILABLE:
    "This triage binds an Alpha-memory head, but the Alpha Factory registry is not configured or could not be verified here. The canonical matched ids remain the record.",
  HEAD_MISMATCH:
    "The verified Alpha Factory registry head differs from the Alpha-memory binding head recorded on this triage, so no ids are resolved against it. This is research-lineage truth, not market freshness.",
};

function TriageDetailPanel({ marketTriageDecisionId, onClose }: { marketTriageDecisionId: string; onClose: () => void }) {
  const detail = useQuery(alphaTriageDetailQuery(marketTriageDecisionId));
  return (
    <Panel title="Triage decision · research allocation evidence">
      <div className="panel-actions">
        <Button variant="secondary" onClick={onClose}>
          Close triage
        </Button>
      </div>
      <QueryState query={detail} label="triage detail">
        {(data) => {
          const { triage, universe_market: market, material_change: change, alpha_memory_resolution: alpha } = data;
          return (
            <div className="detail-stack">
              <DetailList
                items={[
                  ["Triage decision", <Token>{triage.market_triage_decision_id}</Token>],
                  ["Market / event", <><Token>{triage.market_id}</Token><br /><Token>{triage.event_id}</Token></>],
                  ["Category", triage.category ?? "—"],
                  ["Final disposition (research lane)", <StatusPill>{triage.final_disposition}</StatusPill>],
                  ["Priority class (research)", triage.priority_class],
                  ["Readiness (research control)", triage.readiness],
                  ["Reopen disposition (research)", triage.reopen_disposition],
                  ["Eligibility", triage.eligibility],
                  ["Newly observed locally", yesNo(triage.newly_observed_locally)],
                  ["Analysis mode", triage.analysis_temporal_mode],
                  ["Alpha-memory posture", triage.alpha_memory_temporal_posture],
                  ["Alpha-memory binding head", <Token>{triage.alpha_registry_head_entry_hash ?? "None (not bound)"}</Token>],
                  ["Historical selection replay valid", yesNo(triage.historical_selection_replay_valid)],
                ]}
              />
              <RefList title="Reason codes" refs={triage.reason_codes} />
              <section className="evidence-section">
                <h3>Capture requests (data only; nothing is fetched)</h3>
                {triage.capture_requests.length === 0 ? (
                  <p className="muted">None recorded.</p>
                ) : (
                  <ul className="ref-list">
                    {triage.capture_requests.map((request) => (
                      <li key={request.pre_allocation_semantic_key}>
                        <StatusPill>{request.request_type}</StatusPill> {request.reason_code}
                        {request.token_id && (
                          <>
                            {" "}
                            · <Token>{request.token_id}</Token>
                          </>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
              <section className="evidence-section">
                <h3>Research archetype coverage</h3>
                <dl className="coverage-grid">
                  {triage.coverage.map((entry) => (
                    <div key={entry.research_archetype}>
                      <dt>{entry.research_archetype}</dt>
                      <dd>{entry.coverage_state}</dd>
                    </div>
                  ))}
                </dl>
              </section>
              <section className="evidence-section">
                <h3>Observed universe market</h3>
                <p className="summary">{market.question_text ?? "No question text recorded"}</p>
                <DetailList
                  items={[
                    ["Market status", market.market_status ?? "—"],
                    ["Condition", <Token>{market.condition_id ?? "—"}</Token>],
                    ["Outcomes", market.outcome_labels.join(" / ") || "—"],
                    ["Resolution date", <span className="mono">{market.resolution_date ?? "—"}</span>],
                    ["Metadata observed", <span className="mono">{market.metadata_observed_time}</span>],
                    ["Recorded metadata freshness", market.metadata_freshness],
                    ["Rules / books recorded", `${market.resolution_rule_count} / ${market.order_book_count}`],
                    ["Data gaps", market.data_gap_codes.join(", ") || "None"],
                  ]}
                />
                <RefList title="Token ids" refs={market.token_ids} />
              </section>
              <section className="evidence-section">
                <h3>Material change</h3>
                {change === null ? (
                  <p className="muted">No material change recorded for this triage.</p>
                ) : (
                  <>
                    <DetailList
                      items={[
                        ["Material change", <Token>{change.material_change_event_id}</Token>],
                        ["Prior → current universe", <><Token>{change.prior_universe_id}</Token><br /><Token>{change.current_universe_id}</Token></>],
                        ["Hard changes", change.hard_change_classes.join(", ") || "None"],
                        ["Soft changes", change.soft_change_classes.join(", ") || "None"],
                        ["Review-only changes", change.review_only_change_classes.join(", ") || "None"],
                        ["Reopen-material (research)", yesNo(change.reopen_material)],
                        ["Diagnostics", change.comparison_diagnostics.join(", ") || "None"],
                      ]}
                    />
                    <ul className="ref-list">
                      {change.affected_token_ids.map((entry) => (
                        <li key={entry.change_class}>
                          {entry.change_class}: {entry.token_ids.join(", ")}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </section>
              <section className="evidence-section">
                <h3>Alpha-memory resolution</h3>
                <p>
                  <StatusPill tone={RESOLUTION_TONE[alpha.status]}>{alpha.status}</StatusPill>
                </p>
                <p className="muted">{RESOLUTION_TEXT[alpha.status]}</p>
                <RefList title="Matched candidate ids (canonical)" refs={triage.matched_candidate_ids} />
                <RefList title="Matched hypothesis family ids (canonical)" refs={triage.matched_hypothesis_family_ids} />
                <RefList title="Matched research episode ids (canonical)" refs={triage.matched_research_episode_ids} />
                {alpha.status === "RESOLVED" && (
                  <ul className="ref-list">
                    {alpha.candidates.map((candidate) => (
                      <li key={candidate.candidate_id}>
                        <strong>{candidate.title}</strong> · <Token>{candidate.candidate_id}</Token>
                      </li>
                    ))}
                    {alpha.research_episodes.map((episode) => (
                      <li key={episode.research_episode_id}>
                        <ResultStatePill state={episode.result_state} /> <Token>{episode.research_episode_id}</Token>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          );
        }}
      </QueryState>
    </Panel>
  );
}

function DiscoveryQueuePane() {
  const queue = useQuery(alphaDiscoveryQueueQuery);
  const [triage, setTriage] = useState<string | null>(null);
  // Chart selection only moves keyboard focus to the matching lane detail; it never changes the recorded queue.
  const [focusedLane, setFocusedLane] = useState<DiscoveryLaneName | null>(null);
  const laneRefs = useRef<Partial<Record<DiscoveryLaneName, HTMLDivElement | null>>>({});
  const focusLane = (lane: DiscoveryLaneName) => {
    setFocusedLane(lane);
    laneRefs.current[lane]?.focus();
  };
  return (
    <>
      <Notice>
        <strong>Discovery priority is research allocation only.</strong>{" "}
        It is not strategy selection or trade priority.
        READY is research-control readiness, not trading readiness; REOPEN_ELIGIBLE is a research reopen condition, not
        strategy or live authorization. This view shows the latest recorded discovery queue from the verified Discovery
        registry over a bounded observed universe whose external completeness is UNPROVEN.
      </Notice>
      <QueryState query={queue} label="latest recorded discovery queue">
        {(data) => (
          <>
            <div className="provenance" aria-label="Queue provenance">
              <StatusPill tone="warning">Read-only research advisory</StatusPill>
              <span>
                Registry sequence <strong>{data.queue_sequence_number}</strong>
              </span>
              <span>
                Alpha memory{" "}
                <strong>{data.queue.alpha_registry_head_entry_hash === null ? "not bound (NOT_BOUND)" : "bound to recorded head"}</strong>
              </span>
              <span>
                Historical replay{" "}
                <strong>{data.queue.historical_selection_replay_valid ? "valid" : "not available"}</strong>
              </span>
            </div>
            <QueueAllocationChart
              lanes={data.lanes}
              capacity={data.queue.queue_capacity}
              observed={data.universe.market_count}
              focusedLane={focusedLane}
              onFocusLane={focusLane}
            />
            <MetricGrid>
              <Metric label="Universe as_of" value={<span className="mono">{data.universe.as_of}</span>} />
              <Metric label="Observed markets" value={data.universe.market_count} />
              <Metric
                label="External completeness"
                value={<StatusPill tone="warning">{data.universe.external_universe_completeness}</StatusPill>}
              />
              <Metric label="Queue capacity" value={data.queue.queue_capacity} />
              <Metric
                label="Unused exploration / audit"
                value={`${data.queue.unused_exploration_slots} / ${data.queue.unused_audit_slots}`}
              />
              <Metric label="Registry sequence" value={data.queue_sequence_number} />
            </MetricGrid>
            <Panel title="Latest recorded discovery queue">
              <DetailList
                items={[
                  ["Queue snapshot", <Token>{data.queue.alpha_research_queue_snapshot_id}</Token>],
                  ["Universe snapshot", <Token>{data.universe.alpha_universe_snapshot_id}</Token>],
                  ["Coverage scope", data.universe.coverage_scope],
                  ["Analysis mode", data.queue.analysis_temporal_mode],
                  ["Alpha-memory posture", data.queue.alpha_memory_temporal_posture],
                  ["Alpha-memory binding head", <Token>{data.queue.alpha_registry_head_entry_hash ?? "None (not bound)"}</Token>],
                  ["Discovery registry head", <Token>{data.discovery_registry_head_entry_hash ?? "—"}</Token>],
                  ["Unused capacity reasons", data.queue.unused_capacity_reason_codes.join(", ") || "None"],
                  ["Prior-only markets", data.queue.prior_only_market_ids.join(", ") || "None"],
                  ["Policy", <>{data.policy.policy_version} · <Token>{data.policy.alpha_discovery_policy_id}</Token></>],
                  [
                    "Policy slots (queue capacity / exploration / audit / per category)",
                    `${data.policy.queue_capacity} / ${data.policy.exploration_slots} / ${data.policy.audit_slots} / ${data.policy.max_per_category}`,
                  ],
                  [
                    "Recorded freshness thresholds (metadata / book / rule, s)",
                    `${data.policy.metadata_freshness_seconds} / ${data.policy.order_book_freshness_seconds} / ${data.policy.resolution_rule_freshness_seconds}`,
                  ],
                ]}
              />
            </Panel>
            <div className={triage ? "split" : undefined}>
              <div className="detail-stack">
                {LANE_SECTIONS.map(([lane, title, description]) => (
                  <div
                    key={lane}
                    ref={(element) => {
                      laneRefs.current[lane] = element;
                    }}
                    className={lane === focusedLane ? "lane-anchor lane-focused" : "lane-anchor"}
                    tabIndex={-1}
                    aria-label={`${title} lane detail`}
                  >
                    <Panel title={`${title} · ${data.lanes[lane].length}`}>
                      <p className="muted">{description}</p>
                      {data.lanes[lane].length === 0 ? (
                        <p className="muted">No triage decisions in this lane.</p>
                      ) : (
                        <DataTable label={title} headers={["Market", "Research priority", "Readiness / reopen", "Alpha refs"]}>
                          {data.lanes[lane].map((item) => (
                            <tr
                              key={item.market_triage_decision_id}
                              className={item.market_triage_decision_id === triage ? "selected" : undefined}
                            >
                              <td>
                                <Button variant="link" onClick={() => setTriage(item.market_triage_decision_id)}>
                                  <span className="token">{item.market_id}</span>
                                </Button>
                                <br />
                                <span className="muted">
                                  {item.category ?? "Uncategorized"}
                                  {item.newly_observed_locally ? " · newly observed locally" : ""}
                                </span>
                              </td>
                              <td>
                                {item.priority_class}
                                <br />
                                <span className="muted">{item.reason_codes.join(", ")}</span>
                              </td>
                              <td>
                                {item.readiness}
                                <br />
                                <span className="muted">{item.reopen_disposition}</span>
                              </td>
                              <td className="num">
                                {item.matched_candidate_ids.length} candidates
                                <br />
                                {item.matched_research_episode_ids.length} episodes
                              </td>
                            </tr>
                          ))}
                        </DataTable>
                      )}
                    </Panel>
                  </div>
                ))}
              </div>
              {triage && <TriageDetailPanel marketTriageDecisionId={triage} onClose={() => setTriage(null)} />}
            </div>
          </>
        )}
      </QueryState>
    </>
  );
}

export function AlphaView() {
  const [tab, setTab] = useState<"memory" | "discovery">("memory");
  return (
    <>
      <div className="tabs" role="tablist" aria-label="Alpha research workspace">
        <button type="button" role="tab" aria-selected={tab === "memory"} className="tab" onClick={() => setTab("memory")}>
          Research Memory
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "discovery"}
          className="tab"
          onClick={() => setTab("discovery")}
        >
          Discovery Queue
        </button>
      </div>
      <div role="tabpanel">{tab === "memory" ? <ResearchMemoryPane /> : <DiscoveryQueuePane />}</div>
    </>
  );
}
