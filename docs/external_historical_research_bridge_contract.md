# External Historical Research Bridge Contract (WP175D / S10-DATA-02)

Status: normative capability contract for the WP175D external historical research
bridge. Local/offline research only. No network, downloader, credential, scheduler,
Hermes, strategy, paper, execution, or live authority. Canonical PIT authority
unchanged: YES. Merge authorized: NO.

## Purpose

WP175D closes the root cause behind
`LIVE_ACTIVATION_PREREQUISITE_NOT_YET_AVAILABLE`: the merged WP170 experiment OS
accepts only canonical point-in-time (PIT) research lineage
(`DatasetSnapshotReference` / `SOURCE_KIND_CANONICAL_PIT`), and canonical PIT
visibility is ingestion-time authoritative and must never be backdated. Validated
third-party PMXT v2 external history therefore cannot be inserted as canonical PIT
knowledge from the past. This contract defines the smallest truthful,
provenance-separated bridge from that already-validated external history into a
standard WP170 `ResearchDatasetManifest`, so a later, separately authorized
evidence run can produce a genuine WP170 -> WP172 -> WP173 chain.

WP175D does NOT choose a strategy, expose OOS, run WP172, run paper trading,
download data, activate Gate C, or trade.

## Capability boundary

The bridge adds exactly one capability: validated PMXT v2 external-history events can
become a content-addressed, provenance-separated WP170 dataset binding
(`ExternalDatasetBinding`) and a standard `ResearchDatasetManifest`, while retaining
real source availability time and without acquiring canonical-PIT authority. The
bridge is PMXT-v2-specific for this WP; generic arbitrary external-provider support
is not claimed.

## Public surface

- `build_pmxt_v2_research_lineage(source, context, member_event_digests)` ->
  `PmxtV2ResearchLineage` with `PmxtV2ResearchLineageMember` entries. A bounded
  (<= 4096), nonempty, unique selection of exact existing WP168 ordered event-digest
  identities (`<canonical-row-sha256>:<duplicate-ordinal>`), each present exactly
  once in the canonical source stream. Missing, duplicate, malformed, or over-limit
  input rejects closed. The lineage builder and `convert_pmxt_v2_events` share ONE
  internal canonical row validation/order/duplicate-ordinal implementation.
- `build_pmxt_v2_dataset_binding(lineage, code_version)` -> `ExperimentControlResult`
  containing an `ExternalDatasetBinding` on PASS.
- `build_pmxt_v2_research_dataset_manifest(lineage, dataset_binding,
  feature_definitions, label_definition, sample_inputs, group_policy)` ->
  `ExperimentControlResult` containing a standard `ResearchDatasetManifest` on PASS.
- `ExternalDatasetBinding` (public record type) in the WP170 experiment OS. Its
  generic construction/validation helper is PRIVATE/internal
  (`experiment_os._build_external_dataset_binding`) and is intentionally NOT exported
  from the `src.data_layer.analytical_research` package root, so arbitrary
  caller-supplied external metadata cannot construct a binding outside the validated
  PMXT lineage bridge. The ONLY public construction path is
  `build_pmxt_v2_dataset_binding` / `build_pmxt_v2_research_dataset_manifest`, which
  build from a validated `PmxtV2ResearchLineage`. The bridge module never makes
  `experiment_os` import `research_runtime`.

## Provenance and time semantics

- Lineage identity prefix `pmxtresearchlineage:sha256:` binds source dataset kind,
  external dataset id, instrument id, conversion policy version, the canonical
  selected-member order, member count, membership digest, and first/last event and
  availability bounds. Physical source file order and caller request order cannot
  change it.
- Member identity prefix `externalmember:sha256:` binds source external dataset id,
  instrument id, conversion policy version, source event digest, event type, event
  time, and availability time. It contains no path and no raw row. Byte-identical
  duplicate source rows stay distinct via the existing `digest:ordinal` semantics and
  therefore have distinct member ids.
- CRITICAL TIME RULE: `event_time_ns` is the PMXT source timestamp (existing
  `ts_event`) and is diagnostic/source semantics only. `availability_time_ns` is the
  PMXT `timestamp_received` (existing `ts_init`). Availability, leakage, and later
  sample admission use `availability_time_ns`, NEVER `event_time_ns`.

## ExternalDatasetBinding (additive, never canonical PIT)

`ExternalDatasetBinding` is additive to the canonical `DatasetBinding`. Its
`schema_id` is `polymarket-external-dataset-binding`; its `source_kind` is the WP167
external descriptor kind `WP167_EXTERNAL_DATASET_DESCRIPTOR` (never
`SOURCE_KIND_CANONICAL_PIT`). The `dataset_binding_id` remains the generic
`datasetbinding:sha256:` content-addressed id whose preimage includes every semantic
field except the id and the two safety booleans. No local path is stored, no
`DatasetSnapshotReference` is created, and no `AnalyticalDatasetManifest` with
`SOURCE_KIND_CANONICAL_PIT` is fabricated. `advisory_only` and
`no_execution_authority` are always true.

## External ResearchSample admission

The bridge produces the STANDARD WP170 `ResearchDatasetManifest` and `ResearchSample`
records. On the external path, `source_record_version_ids` retains its legacy schema
field name for backward compatibility, but carries external source-evidence member
ids (`externalmember:sha256:`) from THIS exact lineage and never claims canonical
record-version authority. Admission additionally enforces:

- every cited external member exists in the exact bound lineage;
- `feature_availability_time` is at or after the maximum actual `availability_time_ns`
  of all cited members;
- `feature_availability_time` is at or before `decision_time`;
- all existing target/label/group/duplicate/source-membership rules are unchanged;
- timestamp comparison is exact and integer/datetime based, never binary float.

The bridge computes no features, labels, strategy returns, metrics, or results. The
canonical `DatasetBinding` path continues to require real canonical ordinary
record-version ids exactly as before.

## Preregistration and registry compatibility

`build_preregistered_experiment` admission accepts either a canonical
`DatasetBinding` or an `ExternalDatasetBinding`; its public signature and all split,
preregistration-before-OOS, first-look sealing, evidence-receipt, and
multiple-testing/family accounting semantics are unchanged.

`ExternalDatasetBinding` persists under the EXISTING registry record kind
`DATASET_BINDING`. `REGISTRY_FORMAT_ID`, `REGISTRY_SCHEMA_VERSION`,
`REGISTRY_APPLICATION_ID`, the SQLite table/trigger/index schema, and the
`DATASET_BINDING` CHECK vocabulary are unchanged. Decoding a `DATASET_BINDING`
record dispatches by exact `schema_id`
(`polymarket-experiment-dataset-binding` -> `DatasetBinding`;
`polymarket-external-dataset-binding` -> `ExternalDatasetBinding`); any other
`schema_id` fails closed as registry integrity tamper with no ambiguous subtype
inference. Old canonical-only registries remain readable with no migration, repair,
or rewrite.

## Authority posture

Network: NONE. Credentials: NONE. Downloader: NONE. Dependencies/lock/workflow
files: UNCHANGED. Scheduler/Hermes/paper/strategy/execution/live: NONE. Capital at
risk: USD 0. Canonical PIT authority unchanged: YES. External provenance preserved:
YES. WP175 Gate-C activation: NOT AUTHORIZED. WP176: NOT STARTED. Merge authorized:
NO.

## Successor

The first successor is the separately gated evidence run S10-EVID-01 (genuine
strategy evidence production through WP170 -> WP172 -> WP173), then canonical WP176
Mature Controlled Live. WP175-D002 / S10-DATA-02 closes only when WP175D is merged.
`LIVE_ACTIVATION_PREREQUISITE_NOT_YET_AVAILABLE` remains true until genuine evidence
is later produced.

## Second source: pinned Hugging Face L2 dataset (S10-CAP-HF-L2-RESEARCH-01)

The bridge has a second, separately typed source. It never reuses the PMXT identity.

- **Source.** `huggingface:ithiria894/polymarket-l2-orderbook@16f1ba8d8073d4eba275d75d71d81392d3e9e7c7`, declared CC BY 4.0
  (credit: "Polymarket L2 Order Book Capture (ithiria894)"). Only `data/crypto_updown/{books,trades}/<date>/<HH>.parquet`
  files named in an owner-private acquisition plan, each with its pinned digest and byte length. The software never
  downloads; acquisition receipts stay outside Git.
- **Adapter.** `src/data_layer/analytical_research/hf_l2.py`. Book schema `hf-l2-crypto-books/1` and trade schema
  `hf-l2-crypto-trades/1` are versioned independently and matched exactly. WP167 keeps rejecting these files as PMXT
  (`EXTERNAL_SOURCE_SCHEMA_INVALID`). Refusals (closed codes, nothing echoed): digest or size, partition (table, date, hour,
  receive time inside the hour), schema, identity (capture, market, token, row id, hash), timestamps (nonfinite, receive
  before event), duplicate conflict (same capture and row id with other content), mapping (a token in two markets, a trade
  on a token of another market). A market with other than two observed tokens is excluded and counted.
- **Time.** `recv_ts` (float seconds) is the availability time, converted to integer nanoseconds through its shortest
  round-trip decimal text. `ev_ts` (integer milliseconds) is diagnostic. Nothing is backdated.
- **Books.** Every snapshot goes through the native WP169 `normalize_websocket_message` and one `MarketBookState` per
  token. A crossed or malformed snapshot gaps the token and nothing earlier is carried past it; a one-sided book is not
  valid. The files hold snapshots only, so continuity is `UNPROVEN_SNAPSHOTS_ONLY`; no delta stream is rebuilt and no fill is
  inferred. Trades are validated, mapped and counted only.
- **Lineage.** `build_hf_l2_research_lineage(dataset, instrument, member_event_digests)`: at most 4096 unique valid book
  events of one mapped token, in canonical order (receive, event, digest), identities `<row-sha256>:<ordinal>`. Member ids
  (`externalmember:sha256:`) and the lineage id (`hfl2researchlineage:sha256:`) bind the source kind, the external dataset
  id (pinned revision plus every file digest), the instrument, the conversion policy and the members. Paths and file order
  never enter an identity. `verify_hf_l2_research_lineage` recomputes all of it.
- **Binding and manifest.** `experiment_os.HF_L2_EXTERNAL_DATASET_BINDING_SOURCE_KIND = "HF_L2_EXTERNAL_DATASET_DESCRIPTOR"`
  is the only added value; the private builder stays private. `build_hf_l2_dataset_binding` and
  `build_hf_l2_research_dataset_manifest` in `research_runtime.nautilus_offline.experiment_bridge` accept only a verified HF
  lineage and share the PMXT admission rules: members of this exact lineage, feature availability at or after every cited
  receive time and at or before the decision. Each builder refuses the other source's lineage. PMXT and canonical binding
  ids, the registry schema and old records are unchanged.
- **Consumer.** `tools/alpha/run_hf_l2_research.py` (`verify`, `run`) reads the frozen plan and development protocol and the
  local bytes, and writes aggregate JSON only. Its development test is gross of unknown fees, its markouts are not fills or
  settlement, Up/Down is never Yes/No, and nothing it produces qualifies.

## HF-L2 trades and the passive-quote screen (S10-CAP-HF-L2-VALIDATION-01)

- **Trades.** `iter_hf_l2_file_trades(source)` returns typed `HfL2TradeEvent` rows with the same checks as `count_trades`
  (pinned digest, partition, exact trade schema, identity, finite receive time not before the event, price in (0, 1),
  positive size, side `BUY` or `SELL`) plus a canonical row digest. `unique_hf_l2_trades(trades, tokens)` maps them to the
  binary pairs, refuses a capture row id seen with other content or a token of another market, counts unmapped tokens and
  collapses the same print seen by two captures (market, token, event time, price, size, side), which can only lower volume.
  Side follows the native WP168 conversion (`BUY` is the buyer aggressor) and is checked against causal fresh books before
  any fill proxy is trusted. Every PR306 function and output is unchanged.
- **Screen.** `tools/alpha/run_hf_l2_passive.py` reuses the PR306 loader, reducer, state rule and imbalance signal and
  models one hypothetical passive bid per signal: placed after a fixed latency only if still non-marketable, never
  repriced, expiring after 10 s, exited at 30 s on fresh displayed bids. A full modeled entry needs same-token
  SELL-aggressor prints strictly below the bid, received and executed inside the live window, totalling the quote size,
  with the book continuously fresh. Unresolved exposure takes the worst of zero and the full-size outcome; a missing exit
  values the shares at zero. It is a counterfactual proxy (queue position unknown), gross of unknown fees, with no rebate,
  and it has no execution authority. A challenge run is refused unless a development result cleared the frozen screen.
