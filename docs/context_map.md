# Context map - what to read for a task, and what never to load whole

A routing file. It holds no rules and no package status. Rules live in [AGENTS.md](../AGENTS.md), the startup read in Phase 1 of the [state machine](ai/codex/WP_EXECUTION_STATE_MACHINE.md); where this map and a source differ, the source wins.

## Never load whole

| File | Size | Newest entries are | Read it like this |
|---|---|---|---|
| [project_status.md](project_status.md) | over 400 KB | at the **bottom** (the "current" headings at the top are old) | `grep -n '<WP-ID>' docs/project_status.md`, or `tail -n 12` |
| [repo_truth_index.md](repo_truth_index.md) | over 400 KB | at the **bottom** | `grep -n '^## .*<WP-ID>' docs/repo_truth_index.md`, then `sed -n` that section |
| [deferred_items_log.md](deferred_items_log.md) | over 500 KB | at the **top** | `head -n 32`, or `grep -n '<WP-ID or area>'` |

Merge state comes from `git log --merges --oneline --grep=<wp-slug>`, not from a "current" or "not merged" label in these files.

## Task -> read

| Task | Read | Then |
|---|---|---|
| Any session | [AGENTS.md](../AGENTS.md) | the one row below that matches |
| Answer a question / explore code | the area row below | nothing else |
| Start or execute a WP | [shared start](../AI_CODING_AGENT_START_HERE.md), your adapter: [Claude](../CLAUDE_START_HERE.md) or [Codex](../CODEX_START_HERE.md), [state machine](ai/codex/WP_EXECUTION_STATE_MACHINE.md), [workflow README](ai/codex/README.md) | log sections for this WP and its predecessor |
| Draft a WP | [drafting standard](ai/codex/WP_DRAFTING_STANDARD.md), [spec standard](ai/codex/WP_SPEC_STANDARD.md) | [protected paths](ai/codex/PROTECTED_PATHS.md) |
| Write PR evidence | [reporting discipline](ai/codex/PR_EVIDENCE_REPORTING_DISCIPLINE.md), [posted evidence](ai/codex/POSTED_GITHUB_EVIDENCE_VERIFICATION.md) | [status fragment format](status_entries/README.md) |
| Choose validation | [validation matrix](ai/codex/VALIDATION_MATRIX.md) | [negative tests](ai/codex/NEGATIVE_TEST_MATRIX_POLICY.md) if validators or guards change |
| Anything near orders, capital, credentials | [live trading authorization](live_trading_authorization.md) | the area contract |
| History of one WP | `docs/status_entries/<WP-ID>.md` and `docs/wp_specs/<WP-ID>/` ([folder](status_entries/)) | do not open neighbours |

## Areas an editor most often needs

| Area | Entry module | Contract | Tests |
|---|---|---|---|
| Research cycle | [run_research_cycle.py](../tools/deployment/run_research_cycle.py), [research_cycle.py](../src/data_layer/analytical_research/research_cycle.py), [research_optimization.py](../src/data_layer/analytical_research/research_optimization.py), [research_calibration.py](../src/data_layer/analytical_research/research_calibration.py), [research_feedback.py](../src/data_layer/analytical_research/research_feedback.py) | [runtime baseline](research_platform_runtime_baseline_contract.md) (from "Autonomous Research Cycle") | [cycle](../tests/deployment/test_research_cycle.py), [optimization](../tests/data_layer/analytical_research/test_research_optimization.py), [HF-L2 lane](../tests/tools/alpha/test_hf_l2_research.py) |
| Other mechanisms, registered comparison | [mechanism_evaluators.py](../src/data_layer/analytical_research/mechanism_evaluators.py), [prospective_protocol.py](../src/data_layer/analytical_research/prospective_protocol.py), [operator](../tools/alpha/run_prospective_research.py) | [runtime baseline](research_platform_runtime_baseline_contract.md) (from "Mechanism Studies") | [modules](../tests/data_layer/analytical_research/test_mechanism_research.py), [operator](../tests/tools/alpha/test_prospective_research.py) |
| Learning loop: versions of research choices, role notes | [research_adaptation.py](../src/data_layer/analytical_research/research_adaptation.py), used by the cycle and the provider runner | [runtime baseline](research_platform_runtime_baseline_contract.md) ("Recorded Learning Of Research Choices"; its part "See the learning loop work" is the end-to-end check, "Open activation steps" says who does what), [specialists](hermes_delegated_specialists_contract.md) section 13 | [rules](../tests/data_layer/analytical_research/test_research_adaptation.py), [cycle](../tests/deployment/test_research_cycle.py) |
| Public sources, sealed receipts | [source_broker.py](../src/data_layer/analytical_research/source_broker.py), [run_source_broker.py](../tools/alpha/run_source_broker.py) | [runtime baseline](research_platform_runtime_baseline_contract.md) ("Sealed Evidence"), [register of candidates](research_technology_register.md) | [broker](../tests/tools/alpha/test_source_broker.py) |
| Hermes specialists | [delegated_specialists.py](../src/research_runtime/hermes_controlled_runtime/delegated_specialists.py), [reasoning_policy.py](../src/research_runtime/hermes_controlled_runtime/reasoning_policy.py), [provider runner](../tools/alpha/run_hermes_provider_specialists.py) | [specialists](hermes_delegated_specialists_contract.md), [Stage B](hermes_real_provider_stage_b_contract.md) | [runtime](../tests/research_runtime/hermes_controlled_runtime/), [specialists CLI](../tests/tools/alpha/test_hermes_delegated_specialists.py), [provider CLI](../tests/tools/alpha/test_hermes_provider_specialists.py) |
| Paper trading | [engine.py](../src/paper_trading/engine.py), [cli.py](../src/paper_trading/cli.py), [forward loop](../tools/alpha/run_paper_forward.py) | [serious paper](serious_paper_trading_contract.md), [paper forward](research_paper_forward_contract.md) | [package](../tests/paper_trading/), [forward loop](../tests/tools/alpha/test_paper_forward.py) |
| Execution gateway (protected) | [gateway.py](../src/execution_gateway/gateway.py), [live_orch.py](../src/execution_gateway/live_orch.py), [store.py](../src/execution_gateway/store.py) | [live orchestration](live_orchestration_contract.md) | [gateway tests](../tests/execution_gateway/) |
| Skills, lessons of earlier packages | [registry](ai/codex/skill_registry.json), [outcomes](ai/codex/wp_outcomes.json), [install, check, receipt, lessons, usage](../tools/validation/check_skill_registry.py) | [startup step](ai/codex/README.md) | [check](../tests/tools/validation/test_check_skill_registry.py) |
| Autonomous paper system: record, three services, status | [rules](../src/research_runtime/autonomous_paper.py), [services and commands](../tools/deployment/run_autonomous_paper.py) | [autonomous paper](autonomous_paper_system_contract.md), [runbook](../tools/deployment/README.md) ("Owner steps for the autonomous paper system") | [system](../tests/deployment/test_autonomous_paper.py), [allowance](../tests/research_runtime/hermes_controlled_runtime/test_reasoning_policy.py) |
| Local model for technical notes, who does which intelligent work, room on the host | [notes](../tools/deployment/run_local_notes.py) | [hybrid intelligence](hybrid_intelligence_contract.md), [runbook](../tools/deployment/README.md) ("Owner steps for the local model") | [notes](../tests/deployment/test_local_notes.py) |
| WP governance tools | [readiness gate](../tools/wp/wp_readiness_gate.py), [spec guard](../tools/wp/wp_spec_guard.py), [evidence guard](../tools/git/pr_evidence_consistency_guard.py), [main sync](../tools/git/preflight_sync_main.py) | [state machine](ai/codex/WP_EXECUTION_STATE_MACHINE.md), [spec standard](ai/codex/WP_SPEC_STANDARD.md) | [wp](../tests/tools/wp/), [git](../tests/tools/git/) |

## Out of date: do not take as fact

- [data_layer/README.md](../src/data_layer/README.md) still says that no implementation exists. It does.
  Under `src/`, only `risk_engine/`, `strategy_modules/`, `monitoring/` and `shared/` hold no code; `execution_gateway/` and `live_pilot/` are dormant.
