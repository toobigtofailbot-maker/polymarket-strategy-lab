# S10-CAP-HF-L2-RESEARCH-01 status entry

## Identity and authority

- WP ID: S10-CAP-HF-L2-RESEARCH-01
- Branch: claude/s10-cap-hf-l2-research-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 260686f8c8e456e7ca810a787ce693c74eea9375 (PR #305 merge, accepted head e152dc158a418ed36c4a26051543f986aecf6b90).
- Committed prompt SHA-256 6c1808f31efbd94cdc31d3db6d4a6149bf01622afb2b17eeafaaa9c15ed2b120 (Amendment 01).
- Committed spec SHA-256 690a51f5eb1a91d9706d89c9a1192250adc1711602e8f683a66a00b59300255e (Amendment 01).
- Native deterministic RUNTIME readiness: IMPLEMENTATION_READY (15 files, 5 evidence items); certificate required false.
- Final suite, security and hosted result: see exact-head PR body.
- Merge and independent acceptance: pending Karl and Side27; no merge authority.

Exact fifteen paths in the frozen pair (fourteen at first freeze, one added by Amendment 01 before it was edited). No provider, venue, account, credential, scheduler, paper, execution, workflow, dependency
or lock file changed. Workflow network: Git synchronization, PR publication and CI. Runtime network: none; the committed software
never makes a request. The separately authorized acquisition made 98 ledgered unauthenticated public GET attempts (196 requests
with redirect hops, 338,809,702 bytes, 2026-12-20T23:51Z to 2026-12-21T00:00Z) plus the pre-plan revision metadata read, all against
the pinned Hugging Face revision; no 401/403/429/451/503 was received. No order, zero capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Implementation and evidence

| Requirement | Implementation / evidence |
|---|---|
| R001 | Owner-private root outside Git: frozen acquisition plan (96 pinned files), frozen development protocol, request ledger. The tool `verify` re-hashes every file and refuses tampered, missing or unpinned input. `test_hf_l2_data_custody`. |
| R002 | `hf_l2.py`: separate book and trade schemas, exact column match, closed refusals, integer-ns receive time through decimal text, native WP169 reduction, binary-pair mapping, lineage limited to 4096 and independent of path and order. WP167 keeps rejecting these files. `test_hf_l2_validated_adapter`. |
| R003 | Closed kind `HF_L2_EXTERNAL_DATASET_DESCRIPTOR`. The HF bridge builders accept only a verified HF lineage, each source refuses the other's lineage, and the registry round trip works. PMXT binding, lineage and manifest ids equal those on the base. `test_hf_l2_native_external_binding`. |
| R004 | The frozen protocol ran once on the window, with no tuning. `test_hf_l2_development_diagnostic` checks the grid, freshness, censoring and depth walk against a timeline computed by hand. |
| R005 | Cold replay with another worker count gives a byte-identical report (`test_hf_l2_retain_and_replay`, and the real window below). The old PMXT, conversion and canonical suites pass. |

## Real development window (owner-private bytes, development only)

Window 2026-11-18T00:00Z to 2026-11-20T00:00Z (half-open). There are 48 book hours and 48 trade hours at
revision `16f1ba8d8073d4eba275d75d71d81392d3e9e7c7`: 338,804,068 bytes, dataset
`externaldataset:sha256:b61907ab7939b0bff84bf5221fe0527407295bea25d16541b8c4c5f4b01eda56`, protocol frozen before any window byte was
read (protocol SHA-256 `ad8e946c…6812`, full value in the run report).

- Coverage:
  - 1,514 binary markets (3,028 tokens) and 1,982,136 snapshots reduced natively.
  - 51,717 one-sided snapshots refused. 0 crossed. 0 duplicates. 0 negative receive lags.
  - 974,546 trades, all mapped.
  - Receive minus event time: p50 73 ms, p90 5.5 s.
- Grid: 42,048 points every 30 s. 14,594 valid pairs. 22,891 stale. 4,563 invalid.
  - 14,581 of the 14,594 pairs mirror exactly.
  - 1 point has a gross complement ask sum below 1.
- Test (lower-id token, imbalance at or beyond ±0.5, 30 s midpoint markout):
  - 5,836 signals scored, 3,451 censored.
  - Mean signed markout +0.00979: hour-clustered SE 0.00200, 95% CI [+0.00587, +0.01371], 48 clusters.
  - Hit rate 56.4%.
- Baseline drift: +0.00135, CI [−0.00158, +0.00428]. Neutral baseline: zero.
- Economics, gross, displayed depth, round trip:
  - $100: −0.0208 per share (CI [−0.0249, −0.0167]), 166 short or censored.
  - $500: −0.0442 per share, 603 short or censored.
  - With adverse 1c or 3c the result is worse still.
  - Fees UNKNOWN, so the break-even fee is 0.
- Native binding: BOUND; lineage of 24 members, binding `datasetbinding:sha256:5806bcbd…843d`, manifest
  `researchdataset:sha256:4841b76c…a790`, registry ROUNDTRIP_VERIFIED.
- Replay: run 1 (4 workers) and a cold run 2 (3 workers, fresh registry) wrote byte-identical reports, SHA-256
  `1a1816ea7193baf672573af1f5eb6320c9e2f1e44abf798c4e827fa0c128df90`, at code head `8ede9d43784263d45b5030ab557cf8060f9a930f`.
- Predeclared verdict: `SIGNAL_DEVELOPMENT_ONLY`. Imbalance predicts the 30 s midpoint direction. Taking it by crossing displayed
  depth loses about twice the predicted move before any fee. This is development evidence on seen data: no holdout, no
  qualification, no paper or live consequence.

## Found and fixed in this package

- Amendment 01. The full suite showed that an earlier B1-METHODS-01 test pins `experiment_os.py` byte for byte to commit
  `0d5ddfaada8289454d8b4b2b08548c36ff18b16a`. The closed HF kind needs that file, because registry decoding enforces the kind
  enum. The pair was re-frozen with that test as the fifteenth path before it was edited. The pin now undoes exactly the HF
  additions (one constant block and two allowed-kind tuples) and compares every other byte. The other three pinned files keep
  their exact byte pin. A docstring edit in `experiment_os.py` was reverted to keep the pinned change minimal.

- The first run with 20 workers exhausted memory: one decoded hour peaks near 4 GB, and long-lived workers kept their heaps. Each
  worker now handles one file and exits; the run used 4 workers. It produced no output before the fix, and the protocol and
  window are unchanged.
- One file failed at the CDN hop (DNS) during acquisition. A single retry was recorded before it ran; the file was verified.

## Weather lane

The S10-QUAL-DATA-02 bundle `weatherqualbundle:sha256:a5911ab0…` (783 rows, QUAL_DATA_READY) carries
`EXTERNAL_ONLY_REQUIRES_SEPARATE_COMPATIBILITY_DECISION`. S10-QUAL-B0X-01 (PR #204) added the external B0 rule, and
S10-QUAL-PLAN-01 (PR #205) froze a prospective plan. No later qualification run consumed this bundle: S10-QUAL-DATA-03 accrual stays
`ACCRUAL_INCOMPLETE`, `NOT_SEALABLE`. The status was read once. Nothing was rerun and no weather software was added.

## Deferred

S10-CAP-HF-L2-RESEARCH-01-D001 to D004 in `docs/deferred_items_log.md`: fees unknown, continuity unproven, market metadata
absent, reserved unseen dates.
