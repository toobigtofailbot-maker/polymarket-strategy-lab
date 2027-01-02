from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

ARCHITECTURE_DOCS = [
    "docs/architecture_skeleton.md",
    "docs/runtime_boundaries.md",
    "docs/interface_contracts.md",
    "docs/mode_separation.md",
    "docs/security_tooling_requirements.md",
]

SRC_READMES = [
    "src/README.md",
    "src/execution_gateway/README.md",
    "src/risk_engine/README.md",
    "src/strategy_modules/README.md",
    "src/data_layer/README.md",
    "src/paper_trading/README.md",
    "src/monitoring/README.md",
    "src/shared/README.md",
    # WP168 introduces the research-runtime boundary (offline Nautilus replay kernel).
    "src/research_runtime/README.md",
]


def test_architecture_docs_exist():
    missing = [path for path in ARCHITECTURE_DOCS if not (ROOT / path).is_file()]
    assert missing == []


def test_required_src_readmes_exist():
    missing = [path for path in SRC_READMES if not (ROOT / path).is_file()]
    assert missing == []



# WP8 approves executable source files under src/data_layer/polymarket/.
# WP23 approves executable local/offline exporter source under src/data_layer/agent_context/.
# WP49 approves the local/offline/read-only core scorer at src/data_layer/market_research_priority_scoring.py.
# WP51 approves the local/offline/read-only feature extraction foundation at src/data_layer/market_research_priority_features.py.
# WP56 approves the local/offline/read-only label schema validator at src/data_layer/resolution_ambiguity_labels.py.
# WP64 approves the local/offline/read-only research queue/report/session packet at src/data_layer/market_research_priority_review_queue.py.
# WP67 approves the local/offline/read-only calibration record schema validator at src/data_layer/calibration_record_validation.py.
# WP68 approves the local/offline/read-only resolved outcome fixture loader at src/data_layer/resolved_outcome_fixture_loader.py.
# WP70 approves the local/offline/read-only calibration metric computation helper at src/data_layer/calibration_metric_computation.py.
# WP71 approves the local/offline/read-only calibration report generator at src/data_layer/calibration_report_generator.py.
# WP74 approves the local/offline/read-only human review label record validator at src/data_layer/human_review_label_validation.py.
# WP75 approves the local/offline/read-only human review label fixture loader at src/data_layer/human_review_label_fixture_loader.py.
# WP78 approves the local/offline/read-only wallet trade event fixture loader at src/data_layer/wallet_trade_event_fixtures.py.
# WP79 approves the local/offline/read-only wallet signal research profile builder at src/data_layer/wallet_signal_research_profile.py.
# WP81 approves the local/offline/read-only copyability delay evaluator at src/data_layer/wallet_copyability_delay_evaluation.py.
# WP82 approves the local/offline/read-only wallet intelligence report generator at src/data_layer/wallet_intelligence_report_generator.py.
# WP84 approves the local/offline/read-only wallet signal paper strategy contract validator at src/data_layer/wallet_signal_paper_strategy_contract_validator.py.
# WP87 approves the local/offline/read-only wallet signal paper strategy candidate fixture loader at src/data_layer/wallet_signal_paper_strategy_candidate_fixture_loader.py.
# WP89 approves the local/offline/read-only wallet signal candidate review report at src/data_layer/wallet_signal_candidate_review_report.py.
# WP90 approves the local/offline/read-only candidate review report export layer at src/data_layer/wallet_signal_candidate_review_report_export.py.
# WP99 approves the local/offline/read-only Hermes advisory output validator at src/data_layer/hermes_advisory_output_validator.py.
# WP100 approves the local/offline/read-only in-memory Hermes context-packet builder at src/data_layer/hermes_context_packet_exporter.py.
# WP101 approves the local/offline/read-only in-memory Hermes context-packet dry-run receipt at src/data_layer/hermes_context_packet_dry_run_receipt.py.
# WP102 approves the local/offline/read-only in-memory Hermes manual research dry-run operator review at src/data_layer/hermes_manual_research_dry_run_review.py.
# WP103 approves the local/offline/read-only in-memory Hermes candidate-review context packet integration adapter at src/data_layer/hermes_candidate_review_context_packet_integration.py.
# WP121 approves the local/offline/read-only in-memory Hermes candidate-review research question record validator at src/data_layer/hermes_candidate_review_research_question_record.py.
# WP122 approves the local/offline/read-only in-memory Hermes candidate-review advisory output validation receipt validator at src/data_layer/hermes_candidate_review_advisory_output_validation_receipt.py.
# WP123 approves the local/offline/read-only in-memory Hermes candidate-review human decision and follow-up record validator at src/data_layer/hermes_candidate_review_human_decision_follow_up_record.py.
# WP124 approves the local/offline/read-only in-memory Hermes candidate-review manual research session package validator at src/data_layer/hermes_candidate_review_manual_research_session_package.py.
# WP126 approves the local/offline/read-only in-memory Hermes candidate-review research candidate queue validator at src/data_layer/hermes_candidate_review_research_candidate_queue.py.
# WP128 approves the local/offline/read-only in-memory manual queue selection and research-question handoff validator at src/data_layer/hermes_candidate_review_manual_queue_selection_handoff.py.
# WP130 approves the local/offline/read-only in-memory manual research briefing packet validator at src/data_layer/hermes_candidate_review_manual_research_briefing_packet.py.
# WP132 approves the local/offline/read-only in-memory manual research request validator at src/data_layer/hermes_candidate_review_manual_research_request.py.
# WP133 approves the local/offline/read-only in-memory manual research response validator at src/data_layer/hermes_candidate_review_manual_research_response.py.
# WP145 approves the local/offline/test-oriented deterministic no-network harness at src/data_layer/hermes_candidate_review_assisted_research_local_dry_run_harness.py.
# WP152 approves the local/offline deterministic temporary Wave 1 measurement harness namespace.
# WP156 approves the local/offline deterministic point-in-time record validator and synthetic corpus namespace.
# WP167 approves the local/offline/read-only-against-canonical derived analytical research
# namespace at src/data_layer/analytical_research/ (PyArrow/DuckDB/Polars materialization,
# external pmxt v2 provenance descriptor, and analytical query helpers with no execution authority).
# WP172 approves the local/offline executable-edge research namespace. It adapts existing
# WP168/WP170 evidence and has no network, credentials, paper, order, execution, or live authority.
# WP173 approves deterministic simulated-paper runtime/accounting/risk/reconciliation only.
# It reads WP169 locally, extends the loopback read-only cockpit, and has no real/live authority.
# WP174 approves the protected Gate-A-only auth/signing/execution gateway. It can
# reach only A0/A1/A2 and cannot invoke SDK venue mutations without later Gate B.
# WP175H approves the local/offline dormant-by-default controlled Hermes research
# runtime core at src/research_runtime/hermes_controlled_runtime/. It owns a
# deterministic request/policy/response-capture/runner/controller boundary around one
# bounded external one-shot web-only research session and has no trading, paper,
# execution, live, credential, scheduler, or merge authority; the real provider
# call count is zero and remote activation is separately gated (S10-GATE-H1).
# S10-HERMES-STRAT-01 adds strategy_manager.py INSIDE that same already-approved exact
# family as the separately authorized V2.1 soft-strategy layer (canonical soft strategy
# decisions only; no credential, order, paper, execution, live, policy or scheduler
# authority). The raw research modules keep their no-execution/no-live posture and no
# other source family or wildcard is opened.
APPROVED_SRC_SCOPES = (
    # S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01 F01 approves exactly the overview text of this folder. No other file directly
    # under src/ is approved by it, and a README holds no code.
    "src/README.md",
    "src/data_layer/polymarket",
    "src/data_layer/agent_context",
    "src/data_layer/market_research_priority_scoring.py",
    "src/data_layer/market_research_priority_features.py",
    "src/data_layer/resolution_ambiguity_labels.py",
    "src/data_layer/market_research_priority_review_queue.py",
    "src/data_layer/calibration_record_validation.py",
    "src/data_layer/resolved_outcome_fixture_loader.py",
    "src/data_layer/calibration_metric_computation.py",
    "src/data_layer/calibration_report_generator.py",
    "src/data_layer/human_review_label_validation.py",
    "src/data_layer/human_review_label_fixture_loader.py",
    "src/data_layer/wallet_trade_event_fixtures.py",
    "src/data_layer/wallet_signal_research_profile.py",
    "src/data_layer/wallet_copyability_delay_evaluation.py",
    "src/data_layer/wallet_intelligence_report_generator.py",
    "src/data_layer/wallet_signal_paper_strategy_contract_validator.py",
    "src/data_layer/wallet_signal_paper_strategy_candidate_fixture_loader.py",
    "src/data_layer/wallet_signal_candidate_review_report.py",
    "src/data_layer/wallet_signal_candidate_review_report_export.py",
    "src/data_layer/hermes_advisory_output_validator.py",
    "src/data_layer/hermes_context_packet_exporter.py",
    "src/data_layer/hermes_context_packet_dry_run_receipt.py",
    "src/data_layer/hermes_manual_research_dry_run_review.py",
    "src/data_layer/hermes_candidate_review_context_packet_integration.py",
    # WP104 approves the local/offline/read-only in-memory Hermes candidate-review manual chain smoke at src/data_layer/hermes_candidate_review_manual_chain_smoke.py.
    "src/data_layer/hermes_candidate_review_manual_chain_smoke.py",
    # WP106 approves the local/offline/read-only in-memory Hermes candidate-review operator handoff object at src/data_layer/hermes_candidate_review_operator_handoff.py.
    "src/data_layer/hermes_candidate_review_operator_handoff.py",
    # WP108 approves the local/offline/read-only in-memory Hermes candidate-review handoff manual export artifact builder at src/data_layer/hermes_candidate_review_handoff_manual_export_artifact.py.
    "src/data_layer/hermes_candidate_review_handoff_manual_export_artifact.py",
    # WP109 approves the local/offline/manual-only Hermes candidate-review handoff manual export file writer at src/data_layer/hermes_candidate_review_handoff_manual_export_writer.py.
    "src/data_layer/hermes_candidate_review_handoff_manual_export_writer.py",
    # WP121 approves the local/offline/read-only in-memory Hermes candidate-review research question record validator at src/data_layer/hermes_candidate_review_research_question_record.py.
    "src/data_layer/hermes_candidate_review_research_question_record.py",
    # WP122 approves the local/offline/read-only in-memory Hermes candidate-review advisory output validation receipt validator at src/data_layer/hermes_candidate_review_advisory_output_validation_receipt.py.
    "src/data_layer/hermes_candidate_review_advisory_output_validation_receipt.py",
    # WP123 approves the local/offline/read-only in-memory Hermes candidate-review human decision and follow-up record validator at src/data_layer/hermes_candidate_review_human_decision_follow_up_record.py.
    "src/data_layer/hermes_candidate_review_human_decision_follow_up_record.py",
    # WP124 approves the local/offline/read-only in-memory Hermes candidate-review manual research session package validator.
    "src/data_layer/hermes_candidate_review_manual_research_session_package.py",
    # WP126 approves the local/offline/read-only in-memory research candidate queue validator.
    "src/data_layer/hermes_candidate_review_research_candidate_queue.py",
    "src/data_layer/hermes_candidate_review_manual_queue_selection_handoff.py",
    "src/data_layer/hermes_candidate_review_manual_research_briefing_packet.py",
    "src/data_layer/hermes_candidate_review_manual_research_request.py",
    "src/data_layer/hermes_candidate_review_manual_research_response.py",
    "src/data_layer/hermes_candidate_review_assisted_research_local_dry_run_harness.py",
    "src/data_layer/local_research_value_measurement",
    "src/data_layer/point_in_time_market_research",
    # S10-WALLET-01 approves the local/offline/read-only public wallet evidence
    # foundation package. It records observable PUBLIC evidence only via the
    # existing bounded GET-only client and has no order/signing/paper/live/
    # qualification/Hermes/WP170/scheduler/execution authority.
    "src/data_layer/wallet_intelligence",
    "src/data_layer/analytical_research",
    # WP168 approves the local/offline/read-only NautilusTrader offline replay kernel,
    # ParquetDataCatalog adoption, and deterministic replay package (no live/auth clients,
    # no Polymarket extra, no Redis, no network, no strategy/order/fill/paper/live), plus
    # the new research-runtime boundary README.
    "src/research_runtime/nautilus_offline",
    "src/research_runtime/executable_edge",
    "src/research_runtime/hermes_controlled_runtime",
    "src/research_runtime/README.md",
    # S10-PAPER-RESEARCH-01 permits this research-paper evidence bridge only; it has no live authority.
    "src/research_runtime/paper_performance_bridge.py",
    "src/paper_trading",
    "src/execution_gateway",
    # WP171 approves one local, read-only cockpit and its browser source. It reads
    # caller-selected WP169/WP170 SQLite evidence and has no trading authority.
    "src/operator_cockpit.py",
    # S10-CC-RESEARCH-01 approves exactly the read-only Control Center research projection
    # module; S10-CC-RESEARCH-02 extends that same exact module (no new entry). It reads
    # StrategyLifecycle, Hermes strategy-manager, Alpha Factory and Alpha Discovery state only
    # through their verified loaders and has no mutation, Hermes-runtime, network, credential,
    # qualification, paper, execution or live authority. It is not a src/operator_cockpit*
    # wildcard approval.
    "src/operator_cockpit_research.py",
    # S10-CC-OPS-01 approves exactly the read-only Control Center portfolio-operations
    # projection module. It reads StrategyLifecycle portfolio authority only through the
    # verified loader and evaluates capacity only through the canonical evaluator; it has no
    # mutation, account, network, credential, paper, execution or live authority. It is not a
    # src/operator_cockpit* wildcard approval.
    "src/operator_cockpit_ops.py",
    # S10-CC-STREAM-01 (RUNTIME, risk 3) approves exactly the request-scoped Control Center
    # refresh/resync signal transport module. Its only loop is one default-off SSE wait/emit
    # generator per connected browser request; it reads no canonical store, file, environment
    # or network resource, persists nothing and has no background task, command, credential,
    # paper, execution or live authority. It is not a src/operator_cockpit* wildcard approval.
    "src/operator_cockpit_stream.py",
    # S10-CC-CMD-01 (PROTECTED, risk 4) approves exactly the default-off Control Center
    # lifecycle-governance command module: in-memory operator auth plus five canonical
    # StrategyLifecycle commands appended only through the conditional expected-head store
    # primitive. It has no command database, product network, account, credential, paper,
    # execution, Gate-C, LIVE-ORCH, order or live authority. It is not a
    # src/operator_cockpit* wildcard approval.
    "src/operator_cockpit_commands.py",
    # S10-CAP-BOT-IMPROVEMENT-01 (RUNTIME, risk 3) approves exactly the stdlib-only read-only
    # agent improvement projection loader: one operator-pinned file re-read and checked by
    # digest and closed schema per request. It imports no native runner or verifier and has no
    # write, network, credential, scheduler, paper, execution or live authority. It is not a
    # src/operator_cockpit* wildcard approval.
    "src/operator_cockpit_agent_ops.py",
    # S10-XL-BROAD-MARKET-RESEARCH-01 (PROTECTED, risk 4) approves exactly the read-only form of a status envelope: standard
    # library only, no file, process, network, store, credential or authority.
    "src/status_envelope.py",
    # S10-CAP-FINAL-CONTROL-CENTER-01 (PROTECTED, risk 4) approves exactly three modules: the verified read-only view
    # of one paper store, the default-off owner sign-in, and the default-off broker of the tool-free conversation. They
    # have no provider, credential, order, command, scheduler or live authority. It is no src/operator_cockpit* wildcard.
    "src/operator_cockpit_access.py",
    "src/operator_cockpit_chat.py",
    "src/operator_cockpit_paper.py",
    "src/operator_cockpit_frontend",
    # S10-STRAT-LIFE-01 approves exactly the stdlib-only src/strategy_lifecycle family:
    # local/offline strategy lifecycle and global portfolio-policy state only. It has no
    # network, credential, scheduler, Hermes-runtime, paper, order, execution or live
    # authority, and it is not a parent src/ wildcard approval.
    # S10-HERMES-AUTO-01: exact offline opportunity connector only.
    "src/research_runtime/autonomous_opportunity_cycle.py",
    # S10-HERMES-LIVE-BRIDGE-01: exact foreground read-only live-preflight composer only.
    "src/research_runtime/live_preflight_bridge.py",
    # S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01 (PROTECTED, risk 4) approves exactly the pure rules of the standing paper system: no
    # file, clock, process, network, credential, order or live access. It is no src/research_runtime wildcard.
    "src/research_runtime/autonomous_paper.py",
    # S10-XL-FINAL-PAPER-ACTIVATION-03 (PROTECTED, risk 4) approves exactly the pure numbers and limits of its signed policy.
    "src/research_runtime/paper_policy.py",
    # S10-ALPHA-AUTO-PILOT-01: exact default-off attended pilot family only.
    "src/live_pilot",
    "src/strategy_lifecycle",
    # S10-EXEC-FEAS-01 approves exactly the stdlib-only src/execution_feasibility family: the
    # current-public, read-only execution-feasibility evaluator (two fixed-host unauthenticated
    # public GETs, deterministic evaluation, no persistence). It has no credential, account,
    # order, Gate-C, execution or live authority and is not a parent src/ wildcard approval.
    "src/execution_feasibility",
    # S10-GATE-C-EXPLORE-01 approves exactly the stdlib-only src/exploratory_gate_c family:
    # the credential-free exploratory Gate-C policy-permit core. It reads the existing
    # STRAT-LIFE and Hermes strategy-manager stores only through their verified read-only
    # loaders and emits content-addressed eligibility records. It has no network, credential,
    # account, geoblock, signing, order, GateCLivePermit/A3, execution-transport, persistence
    # or live authority and is not a parent src/ wildcard approval.
    "src/exploratory_gate_c",
)


def test_no_executable_files_exist_under_src_except_approved_scope():
    """Executable files under src/ are forbidden except in approved scopes.

    WP8 explicitly permits .py files under src/data_layer/polymarket/ for the
    read-only public data adapter. WP23 permits .py files under
    src/data_layer/agent_context/ for the local/offline/read-only exporter.
    WP64 permits market_research_priority_review_queue.py for the local/offline/read-only
    research queue/report/session packet module.
    WP67 permits calibration_record_validation.py for the local/offline/read-only
    calibration record schema validator.
    WP68 permits resolved_outcome_fixture_loader.py for the local/offline/read-only
    resolved outcome fixture loader.
    WP70 permits calibration_metric_computation.py for the local/offline/read-only
    calibration metric computation helper.
    WP71 permits calibration_report_generator.py for the local/offline/read-only
    calibration report generator.
    WP74 permits human_review_label_validation.py for the local/offline/read-only
    human review label record validator.
    WP75 permits human_review_label_fixture_loader.py for the local/offline/read-only
    human review label fixture loader.
    WP78 permits wallet_trade_event_fixtures.py for the local/offline/read-only
    wallet trade event fixture validator/loader.
    WP79 permits wallet_signal_research_profile.py for the local/offline/read-only
    wallet signal research profile builder and annotation builder.
    WP81 permits wallet_copyability_delay_evaluation.py for the local/offline/read-only
    copyability delay evaluator from validated fixtures.
    WP82 permits wallet_intelligence_report_generator.py for the local/offline/read-only
    wallet intelligence report generator.
    WP84 permits wallet_signal_paper_strategy_contract_validator.py for the local/offline/read-only
    wallet signal paper strategy contract validator.
    WP87 permits wallet_signal_paper_strategy_candidate_fixture_loader.py for the local/offline/read-only
    wallet signal paper strategy candidate fixture loader.
    WP89 permits wallet_signal_candidate_review_report.py for the local/offline/read-only
    wallet signal candidate review report.
    WP90 permits wallet_signal_candidate_review_report_export.py for the local/offline/read-only
    candidate review report export layer.
    WP99 permits hermes_advisory_output_validator.py for local/offline/read-only
    advisory output validation.
    WP100 permits hermes_context_packet_exporter.py for local/offline/read-only
    in-memory context-packet construction.
    WP101 permits hermes_context_packet_dry_run_receipt.py for local/offline/read-only
    in-memory context-packet dry-run receipt construction.
    WP102 permits hermes_manual_research_dry_run_review.py for local/offline/read-only
    in-memory manual research dry-run operator review record construction.
    WP103 permits hermes_candidate_review_context_packet_integration.py for local/offline/read-only
    in-memory candidate-review context packet integration adapter construction.
    WP104 permits hermes_candidate_review_manual_chain_smoke.py for local/offline/read-only
    in-memory candidate-review manual chain smoke helper construction.
    WP121 permits hermes_candidate_review_research_question_record.py for
    local/offline/read-only in-memory research question record validation.
    WP122 permits hermes_candidate_review_advisory_output_validation_receipt.py
    for local/offline/read-only in-memory advisory output receipt validation.
    WP123 permits hermes_candidate_review_human_decision_follow_up_record.py
    for local/offline/read-only in-memory human decision and follow-up task
    record validation.
    WP124 permits hermes_candidate_review_manual_research_session_package.py
    for local/offline/read-only in-memory manual research session package validation.
    WP126 permits hermes_candidate_review_research_candidate_queue.py for
    local/offline/read-only in-memory research candidate queue validation.
    WP128 permits hermes_candidate_review_manual_queue_selection_handoff.py for
    explicit-human-selection-only in-memory queue selection and question handoff validation.
    WP130 permits hermes_candidate_review_manual_research_briefing_packet.py for
    explicit-caller-content-only in-memory manual research briefing packet validation.
    WP132 permits hermes_candidate_review_manual_research_request.py for
        explicit-caller-content-only in-memory manual research request validation.
    WP133 permits hermes_candidate_review_manual_research_response.py for
        explicit-caller-content-only in-memory manual research response validation.
    WP145 permits hermes_candidate_review_assisted_research_local_dry_run_harness.py
    for the one-case local/offline test-oriented deterministic no-network harness.
    S10-STRAT-LIFE-01 permits src/strategy_lifecycle/ for local/offline strategy
    lifecycle and global portfolio-policy state only (no order/execution/live authority).
    S10-EXEC-FEAS-01 permits src/execution_feasibility/ for the current-public read-only
    execution-feasibility evaluator only (no credential/order/execution/live authority).
    S10-GATE-C-EXPLORE-01 permits src/exploratory_gate_c/ for the credential-free exploratory
    Gate-C policy-permit core only (no network/credential/order/A3/live authority).
    S10-CC-RESEARCH-01 permits src/operator_cockpit_research.py for the read-only Control
    Center research projections; S10-CC-RESEARCH-02 extends the same exact module to the
    StrategyLifecycle, Hermes strategy-manager, Alpha Factory and Alpha Discovery projections
    (verified loaders only; no mutation, Hermes-runtime, network, credential, qualification,
    paper, execution or live authority).
    S10-CC-OPS-01 permits src/operator_cockpit_ops.py for the read-only Control Center
    portfolio-operations projection only (verified StrategyLifecycle loader and canonical
    capacity evaluator only; no mutation, account, network, credential, paper, execution or
    live authority).
    S10-CC-STREAM-01 permits src/operator_cockpit_stream.py for the default-off request-scoped
    Control Center refresh/resync SSE transport only (transport metadata only; no canonical
    store read, persistence, background task, network, command, paper, execution or live
    authority).
    S10-CC-CMD-01 (PROTECTED, risk 4) permits src/operator_cockpit_commands.py for the default-off
    Control Center lifecycle-governance commands only (in-memory operator auth; five canonical
    StrategyLifecycle records through the conditional expected-head append; no command
    database, network, account, paper, execution, Gate-C, LIVE-ORCH, order or live authority).
    S10-CAP-BOT-IMPROVEMENT-01 permits src/operator_cockpit_agent_ops.py for the stdlib-only
    digest-pinned read-only A9 operations projection loader only (no native runner, write,
    network, credential, scheduler, paper, execution or live authority).
    S10-CAP-FINAL-CONTROL-CENTER-01 permits src/operator_cockpit_paper.py, src/operator_cockpit_access.py and
    src/operator_cockpit_chat.py for the paper view, the owner sign-in and the tool-free conversation only (default off;
    no provider, order, command, scheduler or live authority).
    All other src/ subdirectories must remain README-only.
    """
    src = ROOT / "src"
    executable_suffixes = {".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".sh", ".ps1"}
    findings = []
    for path in src.rglob("*"):
        if not path.is_file():
            continue
        if path.name == "README.md":
            continue
        rel = path.relative_to(ROOT).as_posix()
        if any(rel.startswith(scope + "/") or rel == scope for scope in APPROVED_SRC_SCOPES):
            continue
        if path.suffix.lower() in executable_suffixes:
            findings.append(rel)
    assert findings == [], (
        f"Unexpected executable files outside approved scopes ({APPROVED_SRC_SCOPES}): {findings}"
    )


def test_overview_text_is_the_only_new_file_directly_under_src():
    """The allowance is one exact name: a neighbour, a folder of that name with code and any other README stay refused."""
    def approved(path):
        return any(path == scope or path.startswith(scope + "/") for scope in APPROVED_SRC_SCOPES)
    assert approved("src/README.md")
    for path in ("src/readme.md", "src/README.md.py", "src/main.py", "src/__init__.py", "src/risk_engine/README.md", "src/risk_engine/engine.py", "src/strategy_modules/x.py", "src/monitoring/x.py", "src/shared/x.py"):
        assert not approved(path), path


def test_architecture_docs_forbid_direct_strategy_order_placement():
    combined = "\n".join(
        (ROOT / path).read_text(encoding="utf-8")
        for path in ["docs/architecture_skeleton.md", "docs/runtime_boundaries.md"]
    )
    assert "Strategies produce proposals only." in combined
    assert "Strategies cannot place orders directly." in combined


def test_live_trading_remains_disabled():
    text = (ROOT / "docs" / "live_trading_authorization.md").read_text(encoding="utf-8")
    assert "LIVE TRADING STATUS: DISABLED" in text
    assert "LIVE TRADING STATUS: ENABLED" not in text


def test_security_tools_are_mandatory_before_runtime_dependency_integration():
    text = (ROOT / "docs" / "security_tooling_requirements.md").read_text(encoding="utf-8")
    assert "mandatory before runtime dependency integration" in text
    assert "vendoring" in text
    assert "live/API execution" in text


def test_wp173_paper_runtime_is_separate_from_live_and_external_clients():
    paper = ROOT / "src" / "paper_trading"
    assert paper.is_dir()
    imports = "\n".join(
        path.read_text(encoding="utf-8").lower() for path in paper.glob("*.py")
    )
    for forbidden in (
        "import requests",
        "import httpx",
        "import websockets",
        "py_clob_client",
        "src.execution_gateway",
        "src.oms",
        "src.risk_engine",
    ):
        assert forbidden not in imports
    contract = (ROOT / "docs" / "serious_paper_trading_contract.md").read_text(
        encoding="utf-8"
    )
    assert "SIMULATED_PAPER_ONLY" in contract
    assert "WP174 Auth / Signing / Execution Gateway" in contract
    assert "does not authorize" in contract


def test_wp174_gateway_boundary_preserves_wp173_and_excludes_wp175():
    gateway = ROOT / "src" / "execution_gateway"
    assert gateway.is_dir()
    source = "\n".join(
        path.read_text(encoding="utf-8") for path in gateway.glob("*.py")
    )
    assert 'AUTHORITY_STATES = ("A0_DISABLED", "A1_READ_ONLY", "A2_SHADOW", "A3_RESTRICTED_LIVE")' in source
    assert "from polymarket import AsyncSecureClient, SecureClient" in source
    # WP174B replaced the Gate-B-locked stub with a real production mutation
    # boundary while keeping every real economic create/post Gate-C unreachable.
    assert "class _ProductionSdkMutationTransport" in source
    assert "class ProductionSdkMutationAdapter" not in source
    assert "def mutation_adapter" not in source
    for sdk_cancel in (
        "self._client.cancel_order(",
        "self._client.cancel_orders(",
        "self._client.cancel_market_orders(",
        "self._client.cancel_all(",
    ):
        assert source.count(sdk_cancel) == 1
    assert "class GateCLivePermit" in source
    assert 'raise GatewayError("GATE_C_REQUIRED")' in source
    # The Gate-A state machine's own mutation entry points still fail closed.
    assert 'raise GatewayError("GATE_B_REQUIRED")' in source
    # WP175 adds A3 only in the separately gated Gate-C module; Gate-A's
    # generic authority setter still cannot enter it.
    assert "A3_RESTRICTED_LIVE" in source
    assert 'authority_state == "A3_RESTRICTED_LIVE"' in source
    assert "class GateBSession" in source
    for forbidden in (
        "os.environ",
        "load_dotenv",
        "import requests",
        "import httpx",
        "while True",
        "time.sleep",
    ):
        assert forbidden not in source
    paper = "\n".join(
        path.read_text(encoding="utf-8").lower()
        for path in (ROOT / "src" / "paper_trading").glob("*.py")
    )
    assert "src.execution_gateway" not in paper


# ── WP88: Evidence Architecture Repair ───────────────────────────────────────


def test_wp88_evidence_architecture_doc_exists():
    path = ROOT / "docs" / "ai" / "codex" / "EVIDENCE_ARCHITECTURE.md"
    assert path.is_file(), "docs/ai/codex/EVIDENCE_ARCHITECTURE.md must exist after WP88"


def test_wp88_result_output_invariant_standard_doc_exists():
    path = ROOT / "docs" / "ai" / "codex" / "RESULT_OUTPUT_INVARIANT_STANDARD.md"
    assert path.is_file(), "docs/ai/codex/RESULT_OUTPUT_INVARIANT_STANDARD.md must exist after WP88"


def test_wp88_followup_prompt_standard_doc_exists():
    path = ROOT / "docs" / "ai" / "codex" / "FOLLOWUP_PROMPT_STANDARD.md"
    assert path.is_file(), "docs/ai/codex/FOLLOWUP_PROMPT_STANDARD.md must exist after WP88"


def test_wp88_status_fragment_exists():
    path = ROOT / "docs" / "status_entries" / "WP88.md"
    assert path.is_file(), "docs/status_entries/WP88.md must exist after WP88"


def test_wp88_does_not_add_new_src_files():
    """WP88 is workflow-docs-tests-only; it must not add new src/ modules."""
    import subprocess
    result = subprocess.run(
        ["git", "diff", "--name-only", "origin/main", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    changed = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    new_src = [f for f in changed if f.startswith("src/") and not any(
        f.startswith(scope + "/") or f == scope for scope in APPROVED_SRC_SCOPES
    )]
    assert new_src == [], f"WP88 must not add new src/ files outside approved scopes: {new_src}"


# ── WP89: Candidate Review Report V1 ─────────────────────────────────────────


def test_wp89_status_fragment_exists():
    path = ROOT / "docs" / "status_entries" / "WP89.md"
    assert path.is_file(), "docs/status_entries/WP89.md must exist after WP89"


def test_wp89_report_module_exists():
    path = ROOT / "src" / "data_layer" / "wallet_signal_candidate_review_report.py"
    assert path.is_file(), "WP89 report module must exist"


# ── WP90: Candidate Review Report Local Export V1 ────────────────────────────


def test_wp90_status_fragment_exists():
    path = ROOT / "docs" / "status_entries" / "WP90.md"
    assert path.is_file(), "docs/status_entries/WP90.md must exist after WP90"


def test_wp90_export_module_exists():
    path = ROOT / "src" / "data_layer" / "wallet_signal_candidate_review_report_export.py"
    assert path.is_file(), "WP90 export module must exist"


# ── WP91: Final Comment Transition Retirement Decision ────────────────────────


def test_wp91_status_fragment_exists():
    path = ROOT / "docs" / "status_entries" / "WP91.md"
    assert path.is_file(), "docs/status_entries/WP91.md must exist after WP91"


def test_wp91_final_comment_policy_doc_exists():
    path = ROOT / "docs" / "ai" / "codex" / "FINAL_COMMENT_POLICY.md"
    assert path.is_file(), "docs/ai/codex/FINAL_COMMENT_POLICY.md must exist after WP91"


def test_wp91_does_not_add_new_src_files():
    import subprocess
    result = subprocess.run(
        ["git", "diff", "origin/main...HEAD", "--name-only"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    changed = [line.strip().replace("\\", "/") for line in result.stdout.splitlines() if line.strip()]
    new_src = [f for f in changed if f.startswith("src/") and not any(
        f.startswith(scope + "/") or f == scope for scope in APPROVED_SRC_SCOPES
    )]
    assert new_src == [], f"WP91 must not add new src/ files outside approved scopes: {new_src}"


# ── WP92: Repo-Truth Policy Guard And One-Shot Execution Gate ────────────────


def test_wp92_status_fragment_exists():
    path = ROOT / "docs" / "status_entries" / "WP92.md"
    assert path.is_file(), "docs/status_entries/WP92.md must exist after WP92"


def test_wp92_repo_truth_policy_guard_doc_exists():
    path = ROOT / "docs" / "ai" / "codex" / "REPO_TRUTH_POLICY_GUARD.md"
    assert path.is_file(), "docs/ai/codex/REPO_TRUTH_POLICY_GUARD.md must exist after WP92"


def test_wp92_does_not_add_new_src_files():
    import subprocess
    result = subprocess.run(
        ["git", "diff", "origin/main...HEAD", "--name-only"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    changed = [line.strip().replace("\\", "/") for line in result.stdout.splitlines() if line.strip()]
    new_src = [f for f in changed if f.startswith("src/") and not any(
        f.startswith(scope + "/") or f == scope for scope in APPROVED_SRC_SCOPES
    )]
    assert new_src == [], f"WP92 must not add new src/ files outside approved scopes: {new_src}"


# -- WP93: Candidate Review Report Operator Runbook V1 ------------------------


def test_wp93_status_fragment_exists():
    path = ROOT / "docs" / "status_entries" / "WP93.md"
    assert path.is_file(), "docs/status_entries/WP93.md must exist after WP93"


def test_wp93_candidate_review_report_operator_runbook_exists():
    path = ROOT / "docs" / "runbooks" / "candidate_review_report_operator_runbook.md"
    assert path.is_file(), "WP93 runbook must exist"


def test_wp93_does_not_add_new_src_files():
    import subprocess
    result = subprocess.run(
        ["git", "diff", "origin/main...HEAD", "--name-only"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    changed = [line.strip().replace("\\", "/") for line in result.stdout.splitlines() if line.strip()]
    new_src = [f for f in changed if f.startswith("src/") and not any(
        f.startswith(scope + "/") or f == scope for scope in APPROVED_SRC_SCOPES
    )]
    assert new_src == [], f"WP93 must not add new src/ files outside approved scopes: {new_src}"


# -- WP94: Candidate Review Workflow Local Smoke Receipt V1 -------------------


def test_wp94_status_fragment_exists():
    path = ROOT / "docs" / "status_entries" / "WP94.md"
    assert path.is_file(), "docs/status_entries/WP94.md must exist after WP94"


def test_wp94_candidate_review_workflow_smoke_receipt_exists():
    path = ROOT / "docs" / "runbooks" / "candidate_review_workflow_local_smoke_receipt.md"
    assert path.is_file(), "WP94 smoke receipt must exist"


def test_wp94_does_not_add_new_src_files():
    import subprocess
    result = subprocess.run(
        ["git", "diff", "origin/main...HEAD", "--name-only"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    changed = [line.strip().replace("\\", "/") for line in result.stdout.splitlines() if line.strip()]
    new_src = [f for f in changed if f.startswith("src/") and not any(
        f.startswith(scope + "/") or f == scope for scope in APPROVED_SRC_SCOPES
    )]
    assert new_src == [], f"WP94 must not add new src/ files outside approved scopes: {new_src}"


# -- WP115: Hermes Candidate-Review Local Manual Export CLI Wrapper ------------


def test_wp115_manual_export_cli_tool_exists():
    path = ROOT / "tools" / "hermes_candidate_review_manual_export_cli.py"
    assert path.is_file(), "WP115 CLI wrapper must exist under tools/"


def test_wp115_does_not_add_new_src_files():
    import subprocess
    result = subprocess.run(
        ["git", "diff", "origin/main...HEAD", "--name-only"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    changed = [line.strip().replace("\\", "/") for line in result.stdout.splitlines() if line.strip()]
    new_src = [f for f in changed if f.startswith("src/") and not any(
        f.startswith(scope + "/") or f == scope for scope in APPROVED_SRC_SCOPES
    )]
    assert new_src == [], f"WP115 must not add new src/ files outside approved scopes: {new_src}"


def test_wp175_boundary_has_no_scheduler_hermes_paper_or_wallet_ops():
    """The canary adds one private limit surface, not a new orchestration stack."""
    source = (ROOT / "src" / "execution_gateway" / "gate_c.py").read_text(
        encoding="utf-8"
    )
    assert "GateCSession" in source
    assert "GATE_C_CREATE_STARTED" in source
    assert "create_market" not in source
    assert "PaperEngine" not in source
    assert "Hermes" not in source
    assert "schedule(" not in source
    assert "wallet_ops" not in source


def test_strategy_lifecycle_is_only_new_approved_source_family() -> None:
    """S10-STRAT-LIFE-01 approves exactly src/strategy_lifecycle, never a src/ wildcard."""
    assert "src/strategy_lifecycle" in APPROVED_SRC_SCOPES
    assert APPROVED_SRC_SCOPES.count("src/strategy_lifecycle") == 1
    # S10-EXEC-FEAS-01 and S10-GATE-C-EXPLORE-01 each append exactly one later family.
    assert APPROVED_SRC_SCOPES[-3:] == (
        "src/strategy_lifecycle", "src/execution_feasibility", "src/exploratory_gate_c",
    )
    for scope in APPROVED_SRC_SCOPES:
        assert scope not in {"src", "src/", "src/*"}
        assert scope.startswith("src/") and not scope.endswith("/")
    lifecycle = ROOT / "src" / "strategy_lifecycle"
    assert sorted(path.name for path in lifecycle.iterdir() if path.is_file()) == [
        "__init__.py", "models.py", "policy.py", "store.py",
    ]
    assert not any(path.is_dir() and path.name != "__pycache__" for path in lifecycle.iterdir())
    for drifted in ("src/strategy_lifecycle_extra.py", "src/strategy_lifecycle2/x.py"):
        assert not any(drifted.startswith(scope + "/") or drifted == scope for scope in APPROVED_SRC_SCOPES)


def test_hermes_strategy_manager_is_registered_in_existing_hermes_family() -> None:
    """S10-HERMES-STRAT-01 opens no new source family: strategy_manager.py lives in the
    pre-existing exact Hermes family, and the raw research modules keep no authority."""
    family = "src/research_runtime/hermes_controlled_runtime"
    assert APPROVED_SRC_SCOPES.count(family) == 1
    assert "src/research_runtime" not in APPROVED_SRC_SCOPES
    assert not any(scope in {"src", "src/", "src/*", "src/research_runtime/"} for scope in APPROVED_SRC_SCOPES)
    manager = ROOT / family / "strategy_manager.py"
    assert manager.is_file()
    assert not any(scope.endswith("strategy_manager.py") or "strategy_manager" in scope for scope in APPROVED_SRC_SCOPES)
    source = manager.read_text(encoding="utf-8")
    for forbidden in ("execution_gateway", "paper_trading", "risk_engine", "operator_cockpit",
                      "append_strategy_lifecycle_record", "initialize_strategy_lifecycle_store"):
        assert forbidden not in source, forbidden
    for raw_module in ("models.py", "policy.py", "controller.py", "runner.py", "response_capture.py"):
        raw = (ROOT / family / raw_module).read_text(encoding="utf-8")
        assert "execution_gateway" not in raw and "paper_trading" not in raw
        assert "strategy_lifecycle" not in raw, raw_module


def test_execution_feasibility_is_exact_new_source_family() -> None:
    """S10-EXEC-FEAS-01 approves exactly src/execution_feasibility: current-public read-only
    feasibility evaluation with no credential, order, execution or live authority (R061)."""
    family = "src/execution_feasibility"
    assert APPROVED_SRC_SCOPES.count(family) == 1
    # S10-GATE-C-EXPLORE-01 appends exactly one later family after it.
    assert APPROVED_SRC_SCOPES[-2:] == (family, "src/exploratory_gate_c")
    assert not any(scope in {"src", "src/", "src/*"} for scope in APPROVED_SRC_SCOPES)
    package = ROOT / family
    assert sorted(path.name for path in package.iterdir() if path.is_file()) == [
        "__init__.py", "evaluator.py", "models.py", "public_market.py",
    ]
    assert not any(path.is_dir() and path.name != "__pycache__" for path in package.iterdir())
    for drifted in ("src/execution_feasibility_extra.py", "src/execution_feasibility2/x.py"):
        assert not any(drifted.startswith(scope + "/") or drifted == scope for scope in APPROVED_SRC_SCOPES)
    for path in package.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for forbidden in ("execution_gateway", "paper_trading", "risk_engine", "operator_cockpit",
                          "SecureClient", "sqlite3", "os.environ", "getenv", "threading",
                          "append_strategy_lifecycle_record", "initialize_strategy_lifecycle_store"):
            assert forbidden not in source, (path.name, forbidden)


def test_architecture_boundary_family_approval() -> None:
    """S10-GATE-C-EXPLORE-01 approves exactly src/exploratory_gate_c: the credential-free
    exploratory Gate-C policy-permit core. It is the only new executable src family, reads
    canonical stores only through verified loaders and holds no network, credential,
    account, geoblock, signing, order, GateCLivePermit/A3, persistence or live authority
    (R042)."""
    family = "src/exploratory_gate_c"
    assert APPROVED_SRC_SCOPES.count(family) == 1
    assert APPROVED_SRC_SCOPES[-1] == family
    assert not any(scope in {"src", "src/", "src/*"} for scope in APPROVED_SRC_SCOPES)
    package = ROOT / family
    assert sorted(path.name for path in package.iterdir() if path.is_file()) == [
        "__init__.py", "evaluator.py", "models.py",
    ]
    assert not any(path.is_dir() and path.name != "__pycache__" for path in package.iterdir())
    for drifted in ("src/exploratory_gate_c_extra.py", "src/exploratory_gate_c2/x.py"):
        assert not any(drifted.startswith(scope + "/") or drifted == scope for scope in APPROVED_SRC_SCOPES)
    for path in package.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for forbidden in ("execution_gateway", "GateCLivePermit", "GateCSession",
                          "A3_RESTRICTED_LIVE", "paper_trading", "risk_engine",
                          "operator_cockpit", "SecureClient", "sqlite3", "os.environ", "getenv",
                          "threading", "urllib", "http.client", "socket",
                          "append_strategy_lifecycle_record", "initialize_strategy_lifecycle_store",
                          "run_hermes_strategy_assessment", "fetch_public_venue_snapshot"):
            assert forbidden not in source, (path.name, forbidden)


def test_agent_improvement_loader_is_exact_stdlib_read_only_module() -> None:
    """S10-CAP-BOT-IMPROVEMENT-01: one exact module, standard library only; the cockpit imports
    it and nothing mutable, native or tool-side (R012)."""
    import ast

    scope = "src/operator_cockpit_agent_ops.py"
    assert APPROVED_SRC_SCOPES.count(scope) == 1
    assert not any(s in {"src/operator_cockpit", "src/operator_cockpit*"} for s in APPROVED_SRC_SCOPES)
    source = (ROOT / scope).read_text(encoding="utf-8")
    modules = {
        node.module if isinstance(node, ast.ImportFrom) else alias.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    assert modules == {"__future__", "hashlib", "json", "os", "pathlib", "re", "stat", "typing"}
    code = source.split('"""', 2)[2]
    for forbidden in ("tools.", "data_layer", "run_", "socket", "subprocess", "environ", "getenv",
                      "write", "unlink", "no_network", "qualification", "af1"):
        assert forbidden not in code, forbidden
    cockpit = (ROOT / "src" / "operator_cockpit.py").read_text(encoding="utf-8")
    assert "from src import operator_cockpit_agent_ops as agent_ops" in cockpit
    assert "tools." not in cockpit and "bot_improvement" not in cockpit


def test_control_center_modules_are_exact_and_bounded() -> None:
    """S10-CAP-FINAL-CONTROL-CENTER-01 (R019, D5): exact names and imports; writes only in the private chat directory and
    the one new access file; no socket, no process start outside the pinned runner, no provider and no key lookup.
    S10-CAP-CONTROL-CENTER-OPERATIONAL-READINESS-01 (R015): the worker builds the provider client of Hermes over a transport in
    memory only, and the attended command is the one place that joins the hand-over directory with the custody module."""
    import ast

    std = {"__future__", "collections.abc", "dataclasses", "hashlib", "json", "os", "pathlib", "re", "threading", "time", "typing"}
    exact = {
        "src/operator_cockpit_paper.py": (std - {"collections.abc"} | {"decimal", "sqlite3", "types"}, {
            "src", "src.paper_trading.accounting", "src.paper_trading.engine", "src.paper_trading.models", "src.paper_trading.store"}),
        "src/operator_cockpit_access.py": (std - {"typing"} | {"argparse", "calendar", "hmac", "secrets", "stat", "sys"}, set()),
        "src/operator_cockpit_chat.py": (std - {"dataclasses"} | {"decimal", "fcntl", "msvcrt", "unicodedata", "uuid"}, {
            "src", "src.research_runtime.hermes_controlled_runtime"}),
        "src/research_runtime/hermes_controlled_runtime/conversation.py": (std - {"hashlib", "typing"} | {"importlib.util", "platform", "secrets", "sys"}, {
            "src.research_runtime.hermes_controlled_runtime", "src.research_runtime.hermes_controlled_runtime.runner"}),
    }
    writes = {"src/operator_cockpit_paper.py": set(), "src/operator_cockpit_access.py": {"write"},
              "src/operator_cockpit_chat.py": {"write", "replace", "unlink", "mkdir"},
              "src/research_runtime/hermes_controlled_runtime/conversation.py": {"write_bytes", "replace", "touch"}}
    foreign = {"src/research_runtime/hermes_controlled_runtime/conversation.py": {
        "agent", "openai", "openai.types.chat", "run_agent"}}  # only inside the worker, from the pinned checkout
    for scope, (standard, own) in exact.items():
        assert any(scope == s or scope.startswith(s + "/") for s in APPROVED_SRC_SCOPES)
        source = (ROOT / scope).read_text(encoding="utf-8")
        tree = ast.parse(source)
        modules = {node.module if isinstance(node, ast.ImportFrom) else alias.name for node in ast.walk(tree)
                   if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
        assert modules == standard | own | foreign.get(scope, set()), scope
        for forbidden in ("tools.", "execution_gateway", "live_pilot", "strategy_lifecycle", "SecureClient", "getenv", "environ",
                          "import socket", "import subprocess", "Popen", "os.system", "urllib", "httpx", "requests.", "http.client", "auth.json"):
            assert forbidden not in source or (forbidden, scope) == ("httpx", next(iter(foreign))), (scope, forbidden)
        called = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
        assert called & {"write", "write_text", "write_bytes", "writelines", "replace", "rename", "unlink", "rmdir", "rmtree",
                         "mkdir", "makedirs", "touch", "chmod"} <= writes[scope], scope
    worker = (ROOT / list(exact)[3]).read_text(encoding="utf-8")
    client = worker[worker.index("def _provider_client("):]
    client = client[:client.index("\n\n\n")]
    assert "import httpx" not in worker and worker.count('httpx = sys.modules["httpx"]') == client.count('httpx = sys.modules["httpx"]') == 1 and worker.count("httpx.") == client.count("httpx.")
    assert client.count("transport=httpx.MockTransport(") == 1 and "HTTPTransport" not in worker and "oauth_plan_stage_b" not in worker
    command = (ROOT / "tools/alpha/run_control_center_chat.py").read_text(encoding="utf-8")
    tree = ast.parse(command)
    names = {(node.module, alias.name) if isinstance(node, ast.ImportFrom) else (None, alias.name) for node in ast.walk(tree)
             if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
    runtime = "src.research_runtime.hermes_controlled_runtime"
    assert names == {("__future__", "annotations"), ("collections.abc", "Callable"), ("collections.abc", "Iterator"), ("contextlib", "contextmanager"), ("pathlib", "Path"),
                     *((None, name) for name in ("argparse", "hashlib", "json", "re", "signal", "sys", "threading", "time")),
                     ("src", "operator_cockpit_access"), ("src", "operator_cockpit_chat"), (runtime, "conversation"),
                     (runtime, "delegated_specialists"), (runtime, "oauth_plan_stage_b"),
                     ("src.data_layer.analytical_research.research_optimization", "CycleStop"), ("tools.deployment", "run_autonomous_paper")}  # its standing record alone
    called = [node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "") for node in ast.walk(tree) if isinstance(node, ast.Call)]
    assert sorted(set(called) & {"open", "write", "write_text", "write_bytes", "replace", "unlink", "mkdir", "touch", "chmod", "rmtree", "eval", "exec", "system", "run"}) == [
        "mkdir", "open", "write", "write_text"]  # the journal of the window and nothing else
    for forbidden in ("execution_gateway", "live_pilot", "strategy_lifecycle", "SecureClient", "environ", "getenv", "socket", "subprocess", "httpx", "openai", "auth.json",
                      "access_token", "refresh_token", "mock"):
        assert forbidden not in command, forbidden
    for scope in list(exact)[:3]:
        assert APPROVED_SRC_SCOPES.count(scope) == 1
        assert not any(s in {"src/operator_cockpit", "src/operator_cockpit*"} for s in APPROVED_SRC_SCOPES)
    paper = (ROOT / "src/operator_cockpit_paper.py").read_text(encoding="utf-8")
    assert "?mode=ro" in paper and "PRAGMA query_only=ON" in paper
    for writer in ("append(self", "create_paper", "INSERT", "UPDATE ", "DELETE", "process_market_event", "resume", ".submit("):
        assert writer not in paper.split('"""', 2)[2], writer
    chat = (ROOT / "src/operator_cockpit_chat.py").read_text(encoding="utf-8")
    assert "operator_cockpit_commands" not in chat and "execute_command" not in chat


def test_the_autonomous_paper_system_has_no_live_import_or_write_path(tmp_path) -> None:
    """S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01 (R021): exact stdlib and project imports of the rules and the command, then a run where every live function raises."""
    import ast
    import os
    import subprocess
    import sys

    def names_of(path):
        tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
        found = {(node.module, alias.name) if isinstance(node, ast.ImportFrom) else (None, alias.name) for node in ast.walk(tree)
                 if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
        called = [node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "") for node in ast.walk(tree) if isinstance(node, ast.Call)]
        return found, set(called), (ROOT / path).read_text(encoding="utf-8")
    research, runtime = "src.data_layer.analytical_research", "src.research_runtime.hermes_controlled_runtime"
    stop = {(f"{research}.research_optimization", name) for name in ("CycleStop", "_require", "canonical", "sha")}
    effects = {"open", "write", "write_text", "write_bytes", "unlink", "mkdir", "touch", "chmod", "rename", "rmtree", "connect", "Popen", "system", "popen", "spawn", "fork",
               "eval", "exec", "import_module", "__import__", "urlopen", "getenv", "kill", "symlink", "link"}
    rules, called, text = names_of("src/research_runtime/autonomous_paper.py")
    assert rules == stop | {("__future__", "annotations"), ("collections.abc", "Callable"), ("datetime", "datetime"), ("datetime", "timezone"), ("decimal", "Decimal"), ("decimal", "InvalidOperation"),
                            (None, "json"), (None, "re"), *((research, name) for name in ("research_adaptation", "source_broker", "specialist_delegation", "v2_prospective_campaign")),
                            ("src.research_runtime", "paper_policy"), (f"{research}.oracle3_upstream_bridge", "load_upstream"), (f"{research}.source_grounding", "SECRET_RE")}
    assert called & effects == set() and APPROVED_SRC_SCOPES.count("src/research_runtime/autonomous_paper.py") == 1
    policy, called, numbers = names_of("src/research_runtime/paper_policy.py")
    assert policy == {("__future__", "annotations"), ("decimal", "Decimal"), ("decimal", "ROUND_CEILING"), ("decimal", "ROUND_FLOOR"), ("decimal", "localcontext"), ("src.data_layer.analytical_research.research_optimization", "_require"), ("src.data_layer.analytical_research.research_optimization", "canonical"), ("src.data_layer.analytical_research.research_optimization", "sha"), ("src.paper_trading.accounting", "exact_fee"), (None, "random"), (None, "re")} and called & effects == set() and APPROVED_SRC_SCOPES.count("src/research_runtime/paper_policy.py") == 1
    command, called, source = names_of("tools/deployment/run_autonomous_paper.py")
    assert command == stop | {("__future__", "annotations"), ("collections.abc", "Callable"), ("concurrent.futures", "ThreadPoolExecutor"), ("contextlib", "closing"), ("dataclasses", "dataclass"),
                              ("dataclasses", "field"), ("datetime", "datetime"), ("datetime", "timezone"), ("decimal", "Decimal"), ("pathlib", "Path"),
                              *((None, name) for name in ("argparse", "asyncio", "gzip", "hashlib", "json", "os", "secrets", "shutil", "sqlite3", "stat", "sys", "tempfile", "time", "traceback", "zlib")),
                              ("src", "operator_cockpit_agent_ops"), ("src", "operator_cockpit_chat"), ("src", "status_envelope"), ("src.research_runtime", "autonomous_paper"),
                              *((research, name) for name in ("research_adaptation", "source_broker", "economic_review", "prospective_study")),
                              *(("src.data_layer.polymarket", name) for name in ("market_truth_data_api", "market_truth_websocket")),
                              *(("src.data_layer.polymarket.market_truth", name) for name in ("AcquisitionLimits", "MarketTruthError")), ("src.data_layer.polymarket.market_truth_store", "MarketTruthStore"),
                              *((runtime, name) for name in ("conversation", "oauth_plan_stage_b", "reasoning_policy")),
                              *(("tools.alpha", name) for name in ("run_paper_forward", "run_source_broker", "run_control_center_chat", "run_hermes_provider_specialists", "run_v2_forecast_bridge")),
                              *(("tools.deployment", name) for name in ("run_research_cycle", "runtime_baseline"))}
    assert called & effects == {"open", "write", "unlink", "mkdir", "chmod", "rename", "rmtree", "connect"}  # connect: read-only SQLite
    for forbidden in ("execution_gateway", "live_pilot", "exploratory_gate", "strategy_lifecycle", "SecureClient", "private_key", "mnemonic", "place_order", "create_order", "environ", "getenv",
                      "subprocess", "import socket", "httpx", "urllib", "auth.json", "access_token", "refresh_token"):
        assert forbidden not in text.split('"""', 2)[2] and forbidden not in numbers and forbidden not in source.split('"""', 2)[2], forbidden
    if os.name != "posix":
        return
    from tests.deployment import test_autonomous_paper as chain
    from tests.tools.alpha import test_hermes_provider_specialists as roles
    script = tmp_path / "sentinel.py"
    script.write_text(chain.SENTINEL, encoding="utf-8")
    for kind in ("step", *(["full"] if roles.APPROVED is not None else [])):
        (tmp_path / kind).mkdir()
        ran = subprocess.run([sys.executable, "-B", str(script), str(tmp_path / kind), kind], cwd=ROOT, capture_output=True, text=True, timeout=600)
        assert ran.returncode == 0 and ran.stdout.splitlines()[-1].startswith(f"PASS {kind} "), (ran.stdout[-2000:], ran.stderr[-4000:])
