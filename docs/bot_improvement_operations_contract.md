# A9 bot improvement and operations read-side contract (S10-CAP-BOT-IMPROVEMENT-01)

B5-B/W10 (A9 governed engineering improvement) and B6/W11 (operations read-side and recovery). This is one
finite, manual, offline diagnostic. It authorizes nothing. It produces at most one proposal for independent Side27
review, plus recovery inspections and one immutable projection that the read-only Control Center serves by digest.

## Modules

- `src/data_layer/analytical_research/bot_improvement.py` is the pure core. It does no I/O and imports only
  `collections`, `hashlib`, `json`, `re` and the native B4/B5-A/source-grounding modules. It holds:
  - the closed selection and packet schemas;
  - A9 handoff selection and the A8 return binding;
  - the closed fact derivatives;
  - localization and six-lane triage;
  - the proposal and non-proposal, the intake and fixture verdicts;
  - the evaluation plan and comparison;
  - inspection and authorization records;
  - the 36-row capability reconciliation;
  - the receipt core and the operations projection.
- `tools/alpha/run_bot_improvement.py` is the CLI: `run`, `resume`, `verify`, `intake`, `inspect`, `recover` and
  `export`. Every operation runs inside the native B4 nested sticky network guard (`B4._guarded`). A socket attempt
  that is caught and swallowed still ends the operation `NETWORK_ATTEMPT_BLOCKED`.
- `src/operator_cockpit_agent_ops.py` is a stdlib-only loader and closed-schema validator for the projection. The
  cockpit imports it; it imports no native verifier, runner or socket guard.
- The cockpit route is `GET /api/ops/agent-improvement`. It is registered only when both
  `agent_improvement_projection_path` and `agent_improvement_projection_sha256` are configured by the operator.
  The `/ops` view gains one read-only panel.

No native module changed (B4, B5-A, LEARN, FE, FMI, B1-A, B2, B3, source grounding, WP30/32/34/36). None imports A9.

## Inputs to `run`

Every path is caller-named, absolute, outside the repository, non-overlapping, and free of links, hardlinks and
reparse points. All of them are frozen into the scratch before use:

- `--b5a-scratch` is one sealed B5-A scratch. It nests the sealed B4 v1 campaign at `inputs/b4`.
- `--engineering` is a packet directory: `packet.json` (`side27-a9-engineering-packet-v1`) plus `raw/<item_key>.txt`.
  - It holds 1 to 16 items. Each item records kind, fixed command code, exact head sha, origin (`LOCAL_COMMAND` or
    `HOSTED_RUN` with run/job id), pin environment, raw sha256, byte count, exit code, subject and range base.
  - The kinds are `VALIDATION_LOG` (a pytest node log), `DIFF_SCOPE` (WP30 JSON), `BLAST_RADIUS` (WP34 JSON),
    `STATUS_SNAPSHOT` (WP36 JSON) and `SOURCE_SNAPSHOT` (an exact `git show` blob).
  - Raw bytes must match their declared digests. Each item is capped at 256 KiB.
- `--expected-b5a-receipt`, `--expected-b4-receipt` and `--case-slot` are the separately supplied selection.

The packet names no function, consumer or change. Those are derived.

## Flow (`run`)

1. Strict selection, path and layout checks, an lstat-capped hash of each caller tree, and a write-once lock.
2. Byte-identical copies into `inputs/`, rechecked against the caller hashes.
3. The packet is validated and every raw digest checked. This is the witness.
4. The unmodified native `LRCLI.verify` checks the B5-A copy; it re-verifies B4, the forecast, methods and LEARN.
   The unmodified `B4.verify` then checks the nested B4 copy. Each receipt then used is the byte witnessed before
   the call, and its id must equal the expected id.
5. `select_a9_handoff` binds the exact A9 `W10_PENDING` slot: the planned attempt id from the plan, the actual
   attempt null, the handoff bytes exactly, and `handoff_is_approval: false`.
6. `a8_return` binds the B5-A A8 return of the same case. It requires the same lineage, the frozen forecast, the
   separate methods fixture, one synthetic outcome, zero paired samples and no A3 child forecast.
7. A durable intent is written.
8. Closed facts are derived:
   - WP32 `build_summary` runs in-process on each captured log text, followed by bounded regex extraction of
     frames and closed stop codes.
   - Source blobs are parsed with `ast` only, never executed.
   - WP30, WP34 and WP36 JSON are reduced to closed fields.
   - Text with secrets, prompt-injection phrasing or invalid UTF-8 refuses.
9. Triage runs, the comparison plan is predeclared, and the proposal or non-proposal is built. The capability rows
   come from the frozen matrix bytes (sha256 pinned).
10. Inputs and the scratch are rechecked against the witness, then one write-once receipt is sealed. Any failure
    after the intent is one durable quarantine, never retried.

## Localization and triage (R002/R003)

Localization takes the deepest non-test traceback frame whose function span, in the exact blob at the failing head,
spells one of the observed closed stop codes. That is the function where the refusal originates, not the generic
raise helper below it. Without a matching blob the failure is unlocalized, which is a request for evidence, never
a guess.

Resolution needs comparable evidence, never ancestry or a file name:

- **Diff.** One WP30 range whose base is exactly the failing head and whose head is exactly the passing head. It
  lists the localized file. An older pass cannot qualify: WP30 is directional and the reverse range is empty.
- **Blobs.** The exact blobs of that file at both heads, with different raw sha256 values.
- **Pass.** A PASSED log of the same node, environment and origin at the passing head. A skip is not a pass.
- **No contradiction.** No FAILED or UNKNOWN result of that node at the passing head or at the release, in any
  environment.
- Every distinct failing head of the root cause needs its own proof.

The resolution status is then one of:

- `CURRENT_OPEN`: the node fails at the release.
- `RESOLVED_AT_RELEASE`: proven, and the passing head is the release.
- `RESOLVED_HISTORICAL`: proven at another head. It says nothing about the release.
- `HISTORICAL_UNRESOLVED_UNKNOWN`: anything is missing. Unknown is never a resolution or coverage.

A precise regression node is either the failing node itself under `tests/`, or a test function in a file of the same
diff that newly spells a closed code of the localized function. The second form needs the test file's exact blob at
the failing head and at the release. A test that merely sits in a changed file is unrelated.

Contradictory outcomes for the same node, head and environment are preserved and excluded from localization.

The six lanes each yield `CANDIDATE`, `NO_CHANGE`, `REQUEST_FOR_EVIDENCE` or `REFUSAL` with a closed reason:

| Lane | Source of the outcome |
|---|---|
| Recurring failures | Localized current failures, known-resolved work preserved, or a request for the missing resolution proof |
| Integration gaps | Whether the A8 return is connected. WP36 is orientation only: naming an input-lineage WP is `NO_CHANGE`; a different WP or the unconditional stale warning is a request, never a finding |
| Quality/regression | For a defect resolved at the release, the outcome of its precise regression nodes without the pin |
| Efficiency | Observed usage only; unknown latency and cost stay a request for evidence, never zero |
| Pinned upstream | Concept-only references (owner pending); no upstream invocation |
| Architecture/debt | Protected or dependency hits refuse; diff-check errors at the release are a candidate, at an older range a request |

The quality lane separates every unpinned outcome of the precise nodes:

| Outcome at the release, pin absent | Result |
|---|---|
| All PASSED | `NO_CHANGE` `RESOLVED_DEFECT_GUARDED_WITHOUT_PIN` |
| Any FAILED, UNKNOWN or mixed | `REQUEST_FOR_EVIDENCE` `UNPINNED_REGRESSION_NOT_PROVEN` |
| Not observed, or no precise node | `REQUEST_FOR_EVIDENCE` `UNPINNED_REGRESSION_NODE_NOT_OBSERVED` |
| SKIPPED for a reason other than the absent pin | `REQUEST_FOR_EVIDENCE` `UNPINNED_SKIP_REASON_NOT_PIN_ABSENCE` |
| Pin-only skip, no WP34 test target at the release | `REQUEST_FOR_EVIDENCE` `UNPINNED_TEST_TARGET_NOT_ESTABLISHED` |
| Pin-only skip with an established target | `CANDIDATE` `RESOLVED_DEFECT_UNGUARDED_WITHOUT_PIN` |

Equivalent findings merge on one identity: lane, kind, root cause and release. Each finding carries:

- root cause, release, evidence keys, recurrence, severity, confidence, safety priority and uncertainty;
- affected roles and consumers;
- source facts, kept separate from the hypothesis;
- the smallest change and its required authority (`SEPARATE_WP_KARL_AUTHORIZATION_AND_SIDE27_REVIEW`);
- falsifier, baseline, comparator, validation, rollback and an alternative;
- `cost_roi: NOT_ESTIMATED_NO_INVENTED_ROI`.

## Proposal, intake and review (R004)

The proposal (`a9proposal:sha256:`) is the top-ranked finding as `candidate_decision`, with all findings retained.
When there are no findings, the result is a non-proposal (`a9nonproposal:sha256:`):

- `NO_GROUNDED_CANDIDATE` when the recurring, quality and integration lanes are all `NO_CHANGE`;
- `INSUFFICIENT_EVIDENCE` otherwise.

Both are `PENDING_SIDE27_REVIEW`, `authorizes: NOTHING` and `applies_changes: false`. The `a8_link` connects the A8
learning fact to the next independently verified release comparison. It is not an improvement claim.

**Content-addressed consumption (intake and export).** Before any native verifier runs, the consumer captures the
root receipt bytes, the bytes of every nested receipt it will use, and a full witness: every file hash, every
directory (empty ones included), the root receipt hash and the absence of a lock. After the verifier it checks the
witness. Each receipt is parsed only from the captured bytes. Its id is recomputed from that core, the bytes must be
the native canonical form, and the id must equal both the verifier's result and the caller's expected id. The witness
is checked once more directly before the output is written. A change gives `EVIDENCE_CHANGED_AFTER_CAPTURE` (or
`ACTIVE_WRITER_PRESENT` for a lock) and no output. An output path inside the evidence refuses.

The boundary is a trusted local filesystem: an actor who can write during the final check and the write itself is not
excluded, and no author is authenticated.

`intake` cold-verifies the sealed A9 scratch against the exact receipt and proposal ids. It writes one new canonical
`a9intake:sha256:` record outside the repository with:

- the exact ids and the release head;
- the evidence keys;
- `reviewer: null` and `authorizes: NOTHING`;
- next step `INDEPENDENT_SIDE27_READS_EXACT_PROPOSAL_AND_DECIDES_VIA_ADOPT_LOOP`.

`check_fixture_verdict` validates only scoped test-fixture reviewer data (`EXTERNAL_TEST_FIXTURE`). It refuses self,
forged, stale, foreign, duplicate and non-fixture verdicts, and never changes the intake status. A9 issues no
approval.

## Comparison (R005)

`evaluation_plan` is frozen before scoring. It records:

- the cases and the cutoff release;
- the baseline: B4 v1 A9 skipped, so never a proposal;
- the challenger: A9 triage;
- the falsifier, the held-out cases (W12, undisclosed) and the rollback trigger;
- zero model/provider/network calls;
- labels kept separate from triage inputs.

`evaluate` reports correct, false-accept and missed counts for the prior and new routes, `false_refusal`
not applicable, latency unknown, and `DEVELOPMENT_FIXTURE_COMPARISON_NOT_AN_IMPROVEMENT_CLAIM`.

## Recovery (R009)

`inspect` reads a B4, B5-A or A9 scratch read-only. It confirms that the inventory (files and directories) is
unchanged before and after, then
writes a separate `a9inspection:sha256:` record:

| Classification | Allowed next |
|---|---|
| `SEALED_VERIFIED` (native verify) | `NONE_SEALED` |
| `SEALED_TAMPERED` | `DISTINCT_NEXT_CYCLE_ONLY` |
| `WRITER_MAY_BE_ACTIVE` (any lock present) | `NONE_REFUSE_WHILE_WRITER_MAY_BE_ACTIVE` |
| `UNLOCKED_INCOMPLETE` (B4 journal replays) / `UNLOCKED_INTERRUPTED` (intent, no receipt) | `NATIVE_RESUME` |
| `QUARANTINED` / `TORN_UNCERTAIN` (native journal load refuses) | `DISTINCT_NEXT_CYCLE_ONLY` |
| `LAYOUT_UNKNOWN` | `NONE_REFUSE_UNKNOWN_LAYOUT` |

A lock, its age or a hash never proves the writer is dead (`death_witness: NONE_...`). The tool never steals or
removes a lock, and never trims, retries or fabricates completion. Removing a stale lock is an operator act, outside
this tool.

`recover` requires the exact stored inspection and re-inspects. The target must equal what was inspected. Then:

- `NATIVE_RESUME` calls the native `resume` (B4, B5-A or A9), then native `verify`.
- `DISTINCT_NEXT_CYCLE_ONLY` is for B4 only and needs an explicit fixture pre-authorization. Missing authority
  refuses with `NEXT_PLAN_AUTHORITY_MISSING`.

**The next-cycle authorization** (`side27-a9-next-cycle-authorization-v2`) is computed by `next_cycle` and bound to:

- the operation, the inspection id and the prior state sha256 (files and directories);
- the prior plan and campaign ids, which must be the plan its own frozen inputs rebuild;
- the next manifest sha256, the evidence hashes and the evidence directory layout;
- the prospective native plan, campaign, case, task and attempt ids, from the unmodified native planner;
- sha256 values of the exact target path and the exact destination path.

The prospective plan must share no id with the prior plan. A reformatted copy of the prior manifest refuses too. All
of this is checked before any native effect, in this order:

1. The manifest and evidence are copied to a private temporary directory. The binding is computed from that copy.
2. The caller's bytes and the copy are compared again, and the target is inspected again.
3. One claim file is created exclusively and durably, beside the prior target (`<target>.a9-next-cycle-claim.json`).
4. The inputs are compared once more, the target is inspected once more, and the destination must still be new. A
   writer lock, a changed prior state or an occupied destination refuses here, before any native call, and the claim
   stays consumed. Then the native B4 `run` consumes only the private copy.
5. The result is cold-verified. Its sealed plan must equal the prospective plan, and the target is inspected again.

The claim is never removed, stolen or retried. Any later call for that target refuses with
`NEXT_CYCLE_ALREADY_CLAIMED`: another destination, another grant, a concurrent call, or a call after an interruption.
A target inside another native scratch refuses, because the claim would change that sealed layout.

**Trusted local storage boundary.** The claim is single-use only while this local directory keeps it. Someone who can
delete the claim, or copy the target elsewhere, is inside the trusted boundary. It is not global replay resistance
and it authenticates no author. A crash after the claim needs a human decision; the tool offers no retry.
The moment between the last inspection and the native call is also inside this boundary: it is a check, not a lock.

## Export and cockpit (R007/R008/R011/R012)

`export` cold-verifies every named B4 scratch and, optionally, the A9 scratch (which re-verifies B5-A and B4) and the
intake record. Every receipt has its own expected id, and the B4 receipt bytes nested in A9 must be exactly those of
an exported B4. Each inspection record needs its expected id and its target. Its closed schema, types, invariants and
detail are validated, and a fresh native read-only inspection of that target must equal the stored record. A
self-consistent id is not native truth. Witnesses and inspected targets are checked again directly before the write.
It then writes one canonical `a9-operations-projection-v1` with:

- release and evidence as-of;
- `verification_basis: OFFLINE_NATIVE_COLD_VERIFY_BEFORE_EXPORT`;
- `currentness: RECORDED_OFFLINE_NOT_A_FRESH_HOST_PROVIDER_OR_ACCOUNT_CHECK`;
- `authorship: NOT_AUTHENTICATED_PIN_BINDS_BYTES_ONLY`;
- the lineage, and each original B4 case with its nine role cells and exact denominator;
- A8 and A9 successor overlays, linked and never recounted;
- per-role usage, observed or unknown;
- the proposal summary, recovery entries, `economics: UNKNOWN_NOT_EVALUATED` and closed evidence classes.

The projection holds no raw text, paths or secrets. It passes the cockpit's own validator before it is written.

On every read the cockpit:

- checks the configured path (regular file, nlink 1, no reparse point, size cap, no-follow open, inode check);
- checks the exact expected sha256;
- checks strict canonical JSON (types before any enum, set or id use; overflow, lone surrogates and excessive nesting
  refuse), the closed fields and the recomputed denominators, role summaries and projection id.

Any mismatch gives `SOURCE_UNAVAILABLE` (503). The browser supplies no path or digest, and any query is
`INVALID_INPUT`. With no configuration, the default 31 routes are exactly unchanged and the agent route is 404.

## Capability reconciliation (R013)

All 36 frozen rows keep their original status (0 changes):

- R3-21 (pmxt-mcp) and R3-29 (valory trader request types): KEEP as concept-only taxonomy, with exact-pin static
  inspection digests; owner disposition PENDING.
- R3-25 (real-time-data-client status/ping/reconnect): ADAPT the status vocabulary to recorded-versus-unknown
  currentness labels only. No stream client is built, and cockpit SSE is not provider currentness.
- All other rows: DEFER, unchanged by W10/W11.

W07 source rights stay open. Lane B and PR #268 remain separate.

## Authority and claims (R014)

Zero for each of: provider, network, Hermes, model, orders, capital, paper, execution, live, scheduler, strategy
mutation, code edits, prompt/policy/skill edits, automatic adoption, release, self approval and canonical-store
writes. Human review is required.

Every claim is false: improvement demonstrated, economic value, operational or full-system acceptance, Alpha
permission, provider or host currentness, author authentication, nine autonomous roles and W12.

W12 independent full-system acceptance is separately gated after Karl's merge.
