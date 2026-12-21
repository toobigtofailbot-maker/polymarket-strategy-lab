"""S10-CAP-HF-L2-RESEARCH-01 R003: HF-L2 lineage -> ExternalDatasetBinding -> manifest -> registry.

The HF kind is closed and distinguishable from PMXT; PMXT and canonical bytes are unchanged.
"""

from __future__ import annotations

import json
from dataclasses import replace

import src.data_layer.analytical_research as ar
from src.data_layer.analytical_research import experiment_os as os_contract
from src.data_layer.analytical_research import experiment_registry as registry
from src.research_runtime.nautilus_offline import experiment_bridge as EB
from tests.data_layer.analytical_research.test_experiment_os_identity import feature, label
from tests.data_layer.test_hf_l2 import TOKEN_A, TOKEN_B, dataset
from tests.research_runtime.nautilus_offline.test_experiment_bridge import external_manifest, lineage

from src.data_layer.analytical_research import hf_l2 as H

# PMXT bridge identities computed on unchanged main 260686f8 with the WP175D fixture.
PMXT_BINDING_ID = "datasetbinding:sha256:8a74da53ace775a6dc9220cac2a7354a523c25742285f185b54986afc201253a"
PMXT_LINEAGE_ID = "pmxtresearchlineage:sha256:0e3095318c79cd2a2faaba79f40a11eb064faaa68a9acc09cee1723b63627ecc"
PMXT_MANIFEST_ID = "researchdataset:sha256:79ce12e7e9925920c10223378ee726175ea47040bbcb50a8e2efb9838f0c19b2"


def hf_lineage(tmp_path):
    ds = dataset(tmp_path)
    digests = [e.source_event_digest for e in ds.books if e.asset_id == TOKEN_A and e.valid]
    lin = H.build_hf_l2_research_lineage(ds, TOKEN_A, digests)
    assert lin.is_valid
    return ds, lin


def sample(member, *, feature_time=None, decision=None):
    at = H.ns_to_utc_micros_ceiling(member.availability_time_ns)
    decision = decision or H.ns_to_utc_micros_ceiling(member.availability_time_ns + 2_000_000_000)
    target = H.ns_to_utc_micros_ceiling(member.availability_time_ns + 32_000_000_000)
    return {"source_record_version_ids": [member.member_id], "market_id": "0x" + "ab" * 32,
            "related_group_id": None, "leakage_group_id": "hour:0", "decision_time": decision,
            "feature_availability_time": feature_time or at, "target_time": target,
            "label_availability_time": target}


def test_hf_l2_native_external_binding(tmp_path) -> None:
    _ds, lin = hf_lineage(tmp_path)
    binding = EB.build_hf_l2_dataset_binding(lin, "commit:test")
    assert binding.is_valid, binding.error_codes
    record = binding.record
    assert record.source_kind == os_contract.HF_L2_EXTERNAL_DATASET_BINDING_SOURCE_KIND
    assert record.source_kind != os_contract.EXTERNAL_DATASET_BINDING_SOURCE_KIND
    assert record.source_lineage_id == lin.lineage_id and record.advisory_only and record.no_execution_authority
    assert type(record) is ar.ExternalDatasetBinding  # never a canonical DatasetBinding

    manifest = EB.build_hf_l2_research_dataset_manifest(
        lin, record, [feature()], label(), [sample(m) for m in lin.members], "EXCLUSIVE")
    assert manifest.is_valid, manifest.error_codes

    # Registry round trip under the unchanged DATASET_BINDING kind.
    path = tmp_path / "registry.sqlite3"
    assert ar.initialize_experiment_registry(path).is_valid
    assert ar.append_experiment_records(path, (record, feature(), label(), manifest.record)).is_valid
    loaded = ar.load_and_verify_experiment_registry(path)
    assert loaded.is_valid
    stored = {e.record_id: e.record for e in loaded.snapshot.entries if e.record_kind == "DATASET_BINDING"}
    assert stored[record.dataset_binding_id] == record
    decoded = registry._decode("DATASET_BINDING", json.dumps(os_contract.record_to_mapping(record)))
    assert decoded == record

    # PMXT bridge identities and kind are byte-for-byte unchanged.
    pmxt_lin, pmxt_binding, pmxt_manifest = external_manifest(tmp_path / "pmxt")
    assert pmxt_binding.source_kind == "WP167_EXTERNAL_DATASET_DESCRIPTOR"
    assert (pmxt_binding.dataset_binding_id, pmxt_lin.lineage_id, pmxt_manifest.research_dataset_manifest_id) == (
        PMXT_BINDING_ID, PMXT_LINEAGE_ID, PMXT_MANIFEST_ID)

    # Mixed source refusals: each builder takes only its own lineage type.
    _s, _c, _stream, pmxt_lineage = lineage(tmp_path / "pmxt2")
    assert not EB.build_hf_l2_dataset_binding(pmxt_lineage, "commit:test").is_valid
    assert not EB.build_pmxt_v2_dataset_binding(lin, "commit:test").is_valid
    assert not EB.build_pmxt_v2_research_dataset_manifest(
        lin, record, [feature()], label(), [sample(lin.members[0])], "EXCLUSIVE").is_valid
    assert not EB.build_hf_l2_research_dataset_manifest(
        pmxt_lineage, pmxt_binding, [feature()], label(), [sample(lin.members[0])], "EXCLUSIVE").is_valid
    # Forged lineage (fields or kind) and arbitrary metadata are refused.
    for forged in (replace(lin, member_count=lin.member_count + 1), replace(lin, lineage_id="hfl2researchlineage:sha256:" + "0" * 64),
                   replace(lin, source_dataset_kind=os_contract.EXTERNAL_DATASET_BINDING_SOURCE_KIND),
                   replace(lin, is_valid=False), {"lineage_id": lin.lineage_id}):
        assert not EB.build_hf_l2_dataset_binding(forged, "commit:test").is_valid
    # A binding of another HF lineage is refused for this lineage.
    other = H.build_hf_l2_research_lineage(_ds, TOKEN_A, [lin.members[0].source_event_digest])
    other_binding = EB.build_hf_l2_dataset_binding(other, "commit:test").record
    assert not EB.build_hf_l2_research_dataset_manifest(
        lin, other_binding, [feature()], label(), [sample(lin.members[0])], "EXCLUSIVE").is_valid
    assert not EB.build_hf_l2_research_dataset_manifest(
        lin, replace(record, instrument_id=TOKEN_B), [feature()], label(), [sample(lin.members[0])], "EXCLUSIVE").is_valid
    # Foreign member, duplicate citation, feature before receive time, feature after decision.
    foreign = dict(sample(lin.members[0]), source_record_version_ids=["externalmember:sha256:" + "1" * 64])
    early = sample(lin.members[1], feature_time=H.ns_to_utc_micros_ceiling(lin.members[1].availability_time_ns - 1_000_000))
    late = sample(lin.members[0], feature_time=H.ns_to_utc_micros_ceiling(lin.members[0].availability_time_ns + 5_000_000_000))
    for samples, code in (([foreign], "DATASET_REFERENCE_INVALID"), ([early], "FEATURE_TIMING_LEAKAGE"),
                          ([late], "FEATURE_TIMING_LEAKAGE")):
        result = EB.build_hf_l2_research_dataset_manifest(lin, record, [feature()], label(), samples, "EXCLUSIVE")
        assert not result.is_valid and result.error_codes == (code,), result.error_codes
    dup = EB.build_hf_l2_research_dataset_manifest(
        lin, record, [feature()], label(), [sample(lin.members[0]), sample(lin.members[0])], "EXCLUSIVE")
    # Native WP170 de-duplicates an identical sample; duplicate caller ids are refused at the lineage.
    assert dup.is_valid and dup.record.total_sample_count == 1
    # The generic builder stays private; the package root exposes no HF binder either.
    assert not hasattr(ar, "build_external_dataset_binding") and not hasattr(ar, "build_hf_l2_dataset_binding")
    unknown = os_contract._build_external_dataset_binding(
        "PMXT_LOOKALIKE", lin.source_external_dataset_id, lin.lineage_id, lin.membership_digest, lin.member_count,
        lin.instrument_id, lin.conversion_policy_version, lin.first_event_time_ns, lin.last_event_time_ns,
        lin.first_availability_time_ns, lin.last_availability_time_ns, "commit:test")
    assert not unknown.is_valid
