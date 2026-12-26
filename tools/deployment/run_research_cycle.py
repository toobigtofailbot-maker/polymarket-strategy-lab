"""Bounded autonomous research cycle operator (S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01).

  authorize --record FILE   owner only: uid 0, interactive terminal, typed sha256; installs the pilot, economic
                            policy or operating cost record named by its schema_id; re-running it restores a record
  tick                      one locked cycle (the oneshot service runs this); never loops, never retries
  status                    pilot, starts used, last outcome, next tick and deadline, from records only
  stop                      writes the stop file; the next tick records STOPPED and does no research
  verify [--witness N:SHA]  offline recomputation of ledger, queue, trials, improvement lineage, review and sources; a witness
                            is a ledger head that ``status`` printed earlier and somebody kept outside this host
  report                    the owner's economic review from verified records; read-only advice, changes nothing

The only I/O surface of ``src/data_layer/analytical_research/research_cycle.py``. Lanes run as fixed argv
lists of this interpreter without a shell: the native HF-L2 ``study``, the native ``mechanism-study``, the
read-only ``verify-real-batch`` and, only for a version 6 pilot that names a frozen plan, the offline ``run`` and
``verify`` of the simulated paper programme. No socket is opened here (the unit also has PrivateNetwork=yes), no
provider, specialist batch, download, order or qualification path exists. Card, receipt, source and model text
are data only. Output is one JSON line of closed codes, counts and (report) measured figures, never paths.

Exit codes: 0 done (including recorded BLOCKED/PAUSED/STOPPED/OVERLAP_SKIPPED), 1 refused, 2 usage.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.data_layer.analytical_research import economic_review as ER  # noqa: E402
from src.data_layer.analytical_research import research_cycle as RC  # noqa: E402
from tools.alpha import run_source_broker as SBR  # noqa: E402

STATE_ROOT = Path("/var/lib/polymarket/research_ops")
PILOT_DIR = Path("/etc/polymarket/research-pilot")
PILOT_NAME = "pilot.json"
# schema_id -> (file, code prefix, schema check): one directory, one trust rule, one installation path
OWNER_RECORDS = {RC.PILOT_SCHEMA: (PILOT_NAME, "PILOT", RC.validate_pilot),
                 RC.PILOT_SCHEMA_V2: (PILOT_NAME, "PILOT", RC.validate_pilot), RC.PILOT_SCHEMA_V3: (PILOT_NAME, "PILOT", RC.validate_pilot),
                 RC.PILOT_SCHEMA_V4: (PILOT_NAME, "PILOT", RC.validate_pilot), RC.PILOT_SCHEMA_V5: (PILOT_NAME, "PILOT", RC.validate_pilot),
                 RC.PILOT_SCHEMA_V6: (PILOT_NAME, "PILOT", RC.validate_pilot),
                 ER.POLICY_SCHEMA: ("economic-policy.json", "POLICY", ER.validate_policy),
                 ER.COST_SCHEMA: ("operating-cost.json", "COST", ER.validate_cost)}
TRUSTED_OWNER_UID = 0
OVERLAP_MAX_BYTES = 1 << 20
OVERLAP_LINE_MAX = 512
TOOL_HF = REPO_ROOT / "tools" / "alpha" / "run_hf_l2_research.py"
RULES = RC.RULES  # the rule set a START of a version 1 pilot names; older entries keep their own
TOOL_SPECIALISTS = REPO_ROOT / "tools" / "alpha" / "run_hermes_provider_specialists.py"
TOOL_MECHANISM = REPO_ROOT / "tools" / "alpha" / "run_prospective_research.py"
TOOL_PAPER = REPO_ROOT / "tools" / "alpha" / "run_paper_forward.py"
CHOICES_NAME, STATUS_NAME, PAPER_DIR = "research_choices.json", "research_status.json", "paper"
PAPER_SECONDS, MAX_RECEIPT_BYTES = 900, 4 << 20
MAX_CHILD_OUTPUT = 1 << 20
MAX_PAPER_OUTPUT = 128 << 20  # a paper report names every idea of its journal
MAX_NEW_EVENTS = 200_000  # market events since the last paper run


def _now_ns() -> int:
    return time.time_ns()


def active_release() -> str:
    """The verified release this code runs from (R008 identity); a checkout uses git HEAD."""
    from tools.deployment import runtime_baseline as RB
    return RB.release_identity(REPO_ROOT, lambda: subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True, timeout=30).stdout.strip())


def _meminfo_bytes(field: str) -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith(field + ":"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def memory_available_bytes() -> int | None:
    return _meminfo_bytes("MemAvailable")


def host_facts() -> tuple[int | None, int | None]:
    """CPUs and total memory of this host, read by the kernel's own counters."""
    return os.cpu_count(), _meminfo_bytes("MemTotal")


# ------------------------------------------------------------------ durable files

def _fsync_dir(path: Path) -> None:
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _append_durable(path: Path, data: bytes) -> None:
    with open(path, "ab") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _write_once(path: Path, data: bytes) -> None:
    with open(path, "xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    _fsync_dir(path.parent)


class Ledger:
    """Chained append-only ledger; only the lock holder appends."""

    def __init__(self, root: Path) -> None:
        self.path = root / "ledger.jsonl"
        data = self.path.read_bytes() if self.path.exists() else b""
        self.entries, self.last = RC.replay_ledger(data)

    def append(self, entry: dict) -> dict:
        line = RC.ledger_line(self.last, len(self.entries), entry)
        _append_durable(self.path, line + b"\n")
        self.entries.append(dict(entry, ordinal=len(self.entries)))
        self.last = line
        return self.entries[-1]


@contextmanager
def _lock(root: Path):
    """One non-blocking exclusive lock per state root; yields False when another tick holds it."""
    import fcntl
    with open(root / "cycle.lock", "ab") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _overlap(root: Path, now_ns: int) -> None:
    """Bounded telemetry outside the ledger chain: one O_APPEND write of at most 512 bytes, capped at 1 MiB."""
    path = root / "overlap.jsonl"
    line = RC.canonical({"kind": "OVERLAP_SKIPPED", "at": RC.ns_utc(now_ns)}) + b"\n"
    if len(line) > OVERLAP_LINE_MAX:
        return
    try:
        if path.exists() and path.stat().st_size + len(line) > OVERLAP_MAX_BYTES:
            return
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except OSError:
        return


# ------------------------------------------------------------------ owner record

def _read_trusted(name: str, prefix: str) -> bytes:
    """One owner record, trusted only as a uid-0 regular file in a uid-0 directory, neither group/world writable."""
    record = PILOT_DIR / name
    for path in (PILOT_DIR, record):
        try:
            info = os.lstat(path)
        except OSError:
            raise RC.CycleStop(f"{prefix}_RECORD_MISSING") from None
        kind_ok = stat.S_ISDIR(info.st_mode) if path == PILOT_DIR else stat.S_ISREG(info.st_mode)
        if not kind_ok or info.st_uid != TRUSTED_OWNER_UID or info.st_mode & 0o022:
            raise RC.CycleStop(f"{prefix}_RECORD_UNTRUSTED")
    try:
        return record.read_bytes()
    except OSError:
        raise RC.CycleStop(f"{prefix}_RECORD_MISSING") from None


def read_pilot() -> tuple[dict, bytes]:
    raw = _read_trusted(PILOT_NAME, "PILOT")
    return RC.validate_pilot(raw), raw


def read_economic_records() -> dict:
    """Policy and cost record with digest or closed code; a refused one never stops research."""
    out = {}
    for key, schema in (("policy", ER.POLICY_SCHEMA), ("cost", ER.COST_SCHEMA)):
        name, prefix, validate = OWNER_RECORDS[schema]
        try:
            out[key] = ER.owner_record(_read_trusted(name, prefix), validate)
        except RC.CycleStop as stop:
            out[key] = ER.owner_record(None, validate, str(stop))
    return out


def _typed_digest() -> str:
    """Only an interactive terminal can supply the digest (the native owner convention)."""
    if sys.stdin is None or not sys.stdin.isatty():
        raise RC.CycleStop("OPERATOR_TERMINAL_REQUIRED")
    print("Type the SHA-256 of the owner record: ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline(200).strip()


def cmd_authorize(record_file: Path) -> dict:
    if not hasattr(os, "geteuid") or os.geteuid() != TRUSTED_OWNER_UID:
        raise RC.CycleStop("OWNER_ROOT_REQUIRED")
    try:
        raw = record_file.read_bytes()
    except OSError:
        raise RC.CycleStop("PILOT_RECORD_MISSING") from None
    try:
        schema = json.loads(raw.decode("utf-8")).get("schema_id")
    except (UnicodeDecodeError, ValueError, AttributeError):
        schema = None
    name, prefix, validate = OWNER_RECORDS.get(schema if isinstance(schema, str) else None, OWNER_RECORDS[RC.PILOT_SCHEMA])
    record = validate(raw)
    if _typed_digest() != RC.sha(raw):
        raise RC.CycleStop("TYPED_DIGEST_MISMATCH")
    if prefix == "PILOT":
        try:
            release = active_release()
        except Exception:  # noqa: BLE001 - closed code only
            raise RC.CycleStop("RELEASE_IDENTITY_UNAVAILABLE") from None
        if record["release_sha"] != release:
            raise RC.CycleStop("PILOT_FOREIGN_RELEASE")
        RC.check_host(record, *host_facts())
    PILOT_DIR.mkdir(mode=0o755, parents=True, exist_ok=True)
    os.chmod(PILOT_DIR, 0o755)
    tmp = PILOT_DIR / f".{name}.{os.getpid()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        os.write(fd, raw)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(tmp, 0o644)
    os.replace(tmp, PILOT_DIR / name)
    _fsync_dir(PILOT_DIR)
    if prefix != "PILOT":
        return {"command": "authorize", "status": f"{prefix}_RECORD_INSTALLED", "record_sha256": RC.sha(raw)}
    return {"command": "authorize", "status": "PILOT_RECORD_INSTALLED", "pilot_id": record["pilot_id"],
            "pilot_sha256": RC.sha(raw)}


# ------------------------------------------------------------------ sources

def _open_confined(parts: list[str], leaf_flags: int, base: int | None = None) -> int:
    """Descriptor of ``base``/parts (from "/" without a base); a link in any component is refused, never followed."""
    fd = os.open("/", os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC) if base is None else os.dup(base)
    try:
        for index, part in enumerate(parts):
            flags = leaf_flags if index == len(parts) - 1 else os.O_PATH | os.O_DIRECTORY
            following = os.open(part, flags | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            os.close(fd)
            fd = following
        return fd
    except OSError as error:
        os.close(fd)
        if error.errno in (errno.ELOOP, errno.ENOTDIR):
            raise RC.CycleStop("SOURCE_SYMLINK_OR_SPECIAL") from None
        raise


def _open_directory(directory: str) -> int:
    return _open_confined([part for part in directory.split("/") if part], os.O_RDONLY | os.O_DIRECTORY)


def _identity(info: os.stat_result) -> tuple[int, int, int, int]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _scan(root_fd: int, sealed: tuple[str, ...]) -> list[tuple[str, str, tuple]]:
    """Every item under the root from names and metadata only. The first sealed name, link (symbolic or hard) or
    special file refuses the whole source before any file is opened; a sealed directory is not entered."""
    items: list[tuple[str, str, tuple]] = []
    pending = [""]
    while pending:
        prefix = pending.pop()
        fd = _open_confined((prefix or ".").split("/"), os.O_RDONLY | os.O_DIRECTORY, root_fd)
        try:
            for name in sorted(os.listdir(fd)):
                if RC.sealed_hit(name, sealed):
                    raise RC.CycleStop("SOURCE_SEALED_PATH")
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                rel = f"{prefix}/{name}" if prefix else name
                if stat.S_ISDIR(info.st_mode):
                    items.append((rel, "dir", ()))
                    pending.append(rel)
                elif stat.S_ISREG(info.st_mode):
                    if info.st_nlink != 1:  # another name could change or expose the same bytes outside this tree
                        raise RC.CycleStop("SOURCE_SYMLINK_OR_SPECIAL")
                    items.append((rel, "file", _identity(info)))
                else:
                    raise RC.CycleStop("SOURCE_SYMLINK_OR_SPECIAL")
        finally:
            os.close(fd)
    return sorted(items)


def _read_verified(root_fd: int, rel: str, identity: tuple, keep: bool) -> tuple[str, bytes]:
    """(sha256, bytes if kept) of the exact file the scan saw; a swapped file is refused before its first byte."""
    fd = _open_confined(rel.split("/"), os.O_RDONLY | os.O_NONBLOCK, root_fd)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or _identity(info) != identity:
            raise RC.CycleStop("SOURCE_ALTERED")
        digest, kept = hashlib.sha256(), []
        for block in iter(lambda: os.read(fd, 1 << 20), b""):
            digest.update(block)
            if keep:
                kept.append(block)
        return digest.hexdigest(), b"".join(kept)
    finally:
        os.close(fd)


def _listing(directory: str, sealed: tuple[str, ...]) -> tuple[list[tuple[str, str, int, str]], dict[str, bytes]]:
    """(listing, bytes of the two control files). Admission by metadata is complete before any content is read."""
    if RC.sealed_hit(directory, sealed):
        raise RC.CycleStop("SOURCE_SEALED_PATH")
    root_fd = _open_directory(directory)
    try:
        items, control = [], {"MANIFEST.sha256": b"", "SOURCE.json": b""}
        for rel, kind, identity in _scan(root_fd, sealed):
            digest = ""
            if kind == "file":
                digest, kept = _read_verified(root_fd, rel, identity, rel in control)
                if rel in control:
                    control[rel] = kept
            items.append((rel, kind, identity[2] if identity else 0, digest))
        return items, control
    finally:
        os.close(root_fd)


def verify_sources(pilot: dict) -> dict[str, dict]:
    sealed = tuple(pilot["sealed_paths"])
    out: dict[str, dict] = {}
    for entry in pilot["sources"]:
        try:
            listing, control = _listing(entry["directory"], sealed)
        except RC.CycleStop as stop:
            out[entry["source_id"]] = {"source_id": entry["source_id"], "status": "BLOCKED", "code": str(stop)}
            continue
        except OSError:
            out[entry["source_id"]] = {"source_id": entry["source_id"], "status": "BLOCKED", "code": "SOURCE_FILE_MISSING"}
            continue
        out[entry["source_id"]] = RC.finish_source_verdict(entry, listing, control["MANIFEST.sha256"],
                                                              control["SOURCE.json"], sealed)
    return out


# ------------------------------------------------------------------ research memory

def load_memory(registry: Path) -> tuple[list[dict], dict[str, dict], dict[str, dict]]:
    from src.data_layer.analytical_research import alpha_factory_registry as AR
    loaded = AR.load_and_verify_alpha_factory_registry(registry)
    if not loaded.is_valid or loaded.snapshot is None:
        raise RC.CycleStop("REGISTRY_INVALID")
    episodes, families, candidates = [], {}, {}
    for e in loaded.snapshot.entries:
        mapping = dict(AR.record_to_mapping(e.record))
        for key in [k for k in mapping if k.endswith("_json")]:
            try:
                mapping[key[:-5]] = json.loads(mapping[key]) if isinstance(mapping[key], str) else None
            except ValueError:
                raise RC.CycleStop("REGISTRY_INVALID") from None
        if e.record_kind == "RESEARCH_EPISODE":
            episodes.append(mapping)
        elif e.record_kind == "HYPOTHESIS_FAMILY":
            families[e.record_id] = mapping
        elif e.record_kind == "OPPORTUNITY_CANDIDATE":
            candidates[e.record_id] = mapping
    return episodes, families, candidates


def successor_family(parent_family: str) -> object:
    """The native family of a successor hypothesis: its own mechanism, linked to the family it came from."""
    from src.data_layer.analytical_research import alpha_factory as AF
    built = AF.build_hypothesis_family({
        "family_version": "1", "family_name": "hf:one-tick-spread-imbalance", "mechanism_key": "spread-is-main-measured-cost",
        "mechanism_dimensions": {"parent_family": parent_family, "max_spread": RC.SUCCESSOR["max_spread"]},
        "falsifiable_theme": RC.SUCCESSOR["falsifier"], "predecessor_family_id": parent_family,
        "creation_provenance": "S10 research cycle successor table", "human_review_required": True})
    return built.record if built.is_valid else None


def persistent_family(parent_family: str) -> object:
    """The one native family of the persistence mechanism, linked to the family of the plain signal."""
    from src.data_layer.analytical_research import alpha_factory as AF
    built = AF.build_hypothesis_family({
        "family_version": "1", "family_name": "hf:persistent-displayed-imbalance", "mechanism_key": "persistent-displayed-imbalance",
        "mechanism_dimensions": {"parent_family": parent_family, "feature": "same side now and 30 s earlier"},
        "falsifiable_theme": RC.joint_falsifier(RC.RO.PERSISTENT), "predecessor_family_id": parent_family,
        "creation_provenance": "S10 research cycle hypothesis table", "human_review_required": True})
    return built.record if built.is_valid else None


def append_episode(registry: Path, mapping: dict, family: object = None) -> str:
    from src.data_layer.analytical_research import alpha_factory as AF
    from src.data_layer.analytical_research import alpha_factory_registry as AR
    built = AF.build_research_episode(mapping)
    if not built.is_valid:
        return "EPISODE_REFUSED"
    appended = AR.append_alpha_factory_records(registry, ([] if family is None else [family]) + [built.record])
    return "APPENDED" if appended.is_valid else "EPISODE_APPEND_REFUSED"


# ------------------------------------------------------------------ lanes

def _child_env() -> dict:
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "")
    return env


def run_child(argv: list[str], deadline: int, most: int = MAX_CHILD_OUTPUT) -> tuple[str, dict | None]:
    """One native operator as a fixed argv in its own process group; killed with the group at the deadline."""
    remaining = (deadline - _now_ns()) / 1_000_000_000
    if remaining <= 1:
        return "TIMEOUT", None
    process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                               cwd=str(REPO_ROOT), env=_child_env(), start_new_session=(os.name != "nt"))
    try:
        stdout, _ = process.communicate(timeout=remaining)
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            import signal
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            process.kill()
        process.communicate()
        return "TIMEOUT", None
    lines = stdout[:most].decode("utf-8", "replace").strip().splitlines()
    try:
        result = json.loads(lines[-1]) if lines else None
    except ValueError:
        result = None
    return ("EXITED", result if type(result) is dict else None)


def hf_argv(source_dir: str, trial_dir: Path, protocol_sha256: str, workers: int = 3) -> list[str]:
    return [sys.executable, "-B", str(TOOL_HF), "study", "--root", source_dir, "--protocol",
            str(trial_dir / "protocol.json"), "--protocol-sha256", protocol_sha256, "--out",
            str(trial_dir / "out.json"), "--workers", str(workers)]


def mechanism_argv(source_dir: str, base: str, trial_dir: Path, protocol_sha256: str) -> list[str]:
    return [sys.executable, "-B", str(TOOL_MECHANISM), "mechanism-study", "--observations", f"{source_dir}/{base}/observations.json", "--protocol",
            str(trial_dir / "protocol.json"), "--protocol-sha256", protocol_sha256, "--out", str(trial_dir / "out.json")]


def _run_mechanism(trial_id: str, trial: dict, pilot: dict, verdicts: dict, trial_dir: Path, deadline: int) -> dict:
    """One mechanism study over its admitted source; the outcome is computed from the stored receipt, not from what the child printed."""
    source_id = next(iter(trial["sources"]))
    source = next(s for s in pilot["sources"] if s["source_id"] == source_id)
    protocol = RC.mechanism_protocol(trial_id, trial)
    _write_once(trial_dir / "protocol.json", protocol)
    state, result = run_child(mechanism_argv(source["directory"], verdicts[source_id]["payload_base"], trial_dir, RC.sha(protocol)), deadline)
    if (trial_dir / "out.json").exists():
        measured = RC.mechanism_result(trial_id, trial, (trial_dir / "out.json").read_bytes())
        if state == "TIMEOUT" or (result or {}).get("out_sha256") == measured["receipt_sha256"]:
            return measured
        return {**measured, "outcome": "INCONCLUSIVE", "reasons": ["RECEIPT_MISMATCH"], "mechanism_result": None}
    if state == "TIMEOUT":
        return {"outcome": "INCONCLUSIVE", "reasons": ["TIMEOUT"], "receipt_sha256": None}
    if result is not None and result.get("status") == "REFUSED":
        return {"outcome": "NOT_TESTABLE", "reasons": ["NATIVE_REFUSED", str(result.get("code"))[:64]], "receipt_sha256": None}
    return {"outcome": "INCONCLUSIVE", "reasons": ["REPORT_MISSING"], "receipt_sha256": None}


def intake_argv(set_entry: dict) -> list[str]:
    return [sys.executable, "-B", str(TOOL_SPECIALISTS), "verify-real-batch", "--batch-dir", set_entry["batch_dir"],
            "--registry", set_entry["registry"]]


def _read_report(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _hf_result(trial_id: str, trial: dict, trial_dir: Path) -> dict:
    out = trial_dir / "out.json"
    if not out.exists():
        raise RC.CycleStop("RECEIPT_INVALID")
    data = out.read_bytes()
    if trial["schema_id"] == RC.TRIAL_SCHEMA_V3:
        twins = [path.read_bytes() if path.is_file() else None for path in (trial_dir / "out.paired.json", trial_dir / "out.joint.json")]
        return RC.study_result(trial_id, trial, data, *twins)
    report = _read_report(out)
    outcome, reasons = RC.study_outcome(report, trial_id, "max_spread" in trial["parameters"])
    paired = trial_dir / "out.paired.json"
    economics, code = RC.economic_evidence(report, RC.sha(data), paired.read_bytes() if paired.is_file() else None)
    return {"outcome": outcome, "reasons": reasons, "receipt_sha256": RC.sha(data), "economics": economics, "economics_code": code}


def run_lane(trial_id: str, trial: dict, pilot: dict, verdicts: dict, trial_dir: Path, deadline: int, second: bool = False, workers: int | None = None) -> dict:
    """Exactly one outcome for one claimed trial. ``workers``: the number of processes in use, else the owner's."""
    if trial["lane"] == RC.LANE_MECHANISM:
        return _run_mechanism(trial_id, trial, pilot, verdicts, trial_dir, deadline)
    if trial["lane"] == RC.LANE_HF:
        source = next(s for s in pilot["sources"] if s["source_id"] == RC.HF_SOURCE_ID)
        base = verdicts[RC.HF_SOURCE_ID]
        plan = next((r["sha256"] for r in base["receipts"] if r["path"] == "receipts/ACQUISITION_PLAN.json"), None)
        if plan is None:
            return {"outcome": "NOT_TESTABLE", "reasons": ["ACQUISITION_PLAN_MISSING"], "receipt_sha256": None}
        protocol = RC.study_protocol(trial_id, trial, plan)
        _write_once(trial_dir / "protocol.json", protocol)
        state, result = run_child(hf_argv(source["directory"], trial_dir, RC.sha(protocol), workers or RC.study_workers(pilot)), deadline)
        if trial["schema_id"] == RC.TRIAL_SCHEMA_V3 and (trial_dir / "out.json").exists():
            measured = _hf_result(trial_id, trial, trial_dir)  # the report is written last, so the study is complete
            if state == "TIMEOUT" or (result or {}).get("out_sha256") == measured["receipt_sha256"]:
                return measured
            return {**measured, "outcome": "INCONCLUSIVE", "reasons": ["RECEIPT_MISMATCH"], "economics": None, "economics_code": "RECEIPT_MISMATCH",
                    "comparison": None}
        if state == "TIMEOUT":
            return {"outcome": "INCONCLUSIVE", "reasons": ["TIMEOUT"], "receipt_sha256": None}
        if result is not None and result.get("code") == "STUDY_RESOURCE_EXHAUSTED":
            return {"outcome": "INCONCLUSIVE", "reasons": ["RESOURCE_EXHAUSTED"], "receipt_sha256": None}
        if result is not None and result.get("status") == "REFUSED":
            return {"outcome": "NOT_TESTABLE", "reasons": ["NATIVE_REFUSED", str(result.get("code"))[:64]],
                    "receipt_sha256": None}
        if trial["schema_id"] == RC.TRIAL_SCHEMA_V3:
            return {"outcome": "INCONCLUSIVE", "reasons": ["REPORT_MISSING"], "receipt_sha256": None}
        try:
            measured = _hf_result(trial_id, trial, trial_dir)
        except RC.CycleStop:
            return {"outcome": "INCONCLUSIVE", "reasons": ["RECEIPT_INVALID"], "receipt_sha256": None}
        if result is None or result.get("out_sha256") != measured["receipt_sha256"]:
            return {"outcome": "INCONCLUSIVE", "reasons": ["RECEIPT_MISMATCH"], "receipt_sha256": measured["receipt_sha256"]}
        return measured
    set_entry = next(s for s in pilot["specialist_sets"] if s["set_id"] == trial["parameters"]["set_id"])
    try:
        os.close(_open_directory(set_entry["batch_dir"]))  # a link must not lead the intake outside its named directory
    except (OSError, RC.CycleStop):
        return {"outcome": "NOT_TESTABLE", "reasons": ["BATCH_DIRECTORY_INVALID"], "receipt_sha256": None}
    state, result = run_child(intake_argv(set_entry), deadline)
    if state == "TIMEOUT":
        return {"outcome": "INCONCLUSIVE", "reasons": ["TIMEOUT"], "receipt_sha256": None}
    if result is None or result.get("status") != "VERIFIED":
        code = None if result is None else result.get("reason_code")
        return {"outcome": "NOT_TESTABLE", "reasons": ["NATIVE_REFUSED", str(code)[:64]], "receipt_sha256": None}
    try:
        batch_bytes = (Path(set_entry["batch_dir"]) / "batch.json").read_bytes()
        outcome, reasons, proposals, counts = RC.intake_outcome(result, json.loads(batch_bytes), set_entry, RC.sha(batch_bytes), second)
        exchange, learning = RC.intake_exchange(json.loads(batch_bytes)), RC.intake_learning(json.loads(batch_bytes))
    except (OSError, ValueError, KeyError, TypeError, RC.CycleStop):
        return {"outcome": "NOT_TESTABLE", "reasons": ["RECEIPT_INVALID"], "receipt_sha256": None}
    return {"outcome": outcome, "reasons": reasons, "receipt_sha256": RC.sha(batch_bytes), "proposals": proposals, "hypotheses": counts, "exchange": exchange, "role_learning": learning}


def reconcile(trial_id: str, trial: dict, trial_dir: Path) -> dict:
    """A claimed trial without an outcome: its own write-once receipt, else INCONCLUSIVE INTERRUPTED. Never re-run."""
    if trial["lane"] == RC.LANE_MECHANISM and (trial_dir / "out.json").exists():
        return RC.mechanism_result(trial_id, trial, (trial_dir / "out.json").read_bytes())
    if trial["lane"] == RC.LANE_HF and (trial_dir / "out.json").exists():
        try:
            return _hf_result(trial_id, trial, trial_dir)
        except RC.CycleStop:
            pass
    return {"outcome": "INCONCLUSIVE", "reasons": ["INTERRUPTED"], "receipt_sha256": None}


# ------------------------------------------------------------------ tick

def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    with open(tmp, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    _fsync_dir(path.parent)


def projections(state: dict) -> tuple[bytes, bytes]:
    """Inbox and handoff are pure projections of the ledger's OUTCOME entries (crash-safe by construction)."""
    inbox, handoff = [], []
    for o in sorted(state["outcomes"].values(), key=lambda o: o["ordinal"]):
        trial = state["trials"][o["trial_id"]]["trial"]
        inbox.append(RC.canonical(RC.inbox_record(o["trial_id"], trial, o["outcome"], o["reasons"],
                                                  o["receipt_sha256"])) + b"\n")
        if o["outcome"] == "PROMISING_RESEARCH_ONLY":
            handoff.append(RC.canonical(RC.handoff_record_v2(o["trial_id"], trial, o) if trial.get("schema_id") == RC.TRIAL_SCHEMA_V3 else RC.handoff_record(o["trial_id"], trial, o["receipt_sha256"], o["reasons"])) + b"\n")
    return b"".join(inbox), b"".join(handoff)


def project(root: Path, ledger: Ledger, registry: str | None, memory: tuple | None) -> dict:
    """Rewrite inbox, handoff and improvement lineage from the ledger and append one native episode per HF outcome (idempotent)."""
    state = RC.fold(ledger.entries)
    inbox, handoff = projections(state)
    _atomic_write(root / "inbox.jsonl", inbox)
    _atomic_write(root / "handoff.jsonl", handoff)
    _atomic_write(root / "improvements.jsonl", b"".join(RC.canonical(r) + b"\n" for r in RC.improvement_records(state)))
    learning = {"appended": 0, "present": 0, "refused": 0, "skipped": 0}
    recorded = set() if memory is None else {
        (e.get("exact_scope") or {}).get("trial_id") for e in memory[0] if e.get("producer_type") == "DETERMINISTIC_ANALYSIS"}
    families = set() if memory is None else set(memory[1])
    for o in sorted(state["outcomes"].values(), key=lambda o: o["ordinal"]):
        trial = state["trials"][o["trial_id"]]["trial"]
        if trial["lane"] != RC.LANE_HF or registry is None or memory is None:
            learning["skipped"] += 1
            continue
        if o["trial_id"] in recorded:
            learning["present"] += 1
            continue
        parent = trial["parameters"].get("successor_of")
        origin = trial["family"] if parent is None else state["trials"][parent]["trial"]["family"]
        persistent = origin.startswith(RC.PERSISTENT_PREFIX)
        origin = origin.removeprefix(RC.PERSISTENT_PREFIX)
        adopted = next((e for e in memory[0] if e["hypothesis_family_id"] == origin
                        and e.get("producer_type") == "HUMAN_RESEARCH"), None)
        if adopted is None:
            learning["skipped"] += 1
            continue
        mapping = RC.episode_input(o["trial_id"], trial, o["outcome"], o["reasons"], o["receipt_sha256"], adopted["candidate_id"],
                                   adopted["research_episode_id"] if parent is None and not persistent else None, trial["created_at"])
        family = persistent_family(origin) if persistent else None if parent is None else successor_family(origin)
        if family is not None:
            mapping["hypothesis_family_id"] = family.hypothesis_family_id
        status = append_episode(Path(registry), mapping, None if family is None or family.hypothesis_family_id in families else family)
        if family is not None and status == "APPENDED":
            families.add(family.hypothesis_family_id)
        learning["appended" if status == "APPENDED" else "refused"] += 1
    return learning


def all_cards(memory: tuple, pilot: dict, state: dict) -> list[dict]:
    """The cards under the rule set that the last START of this ledger state names."""
    if state["rules"] is not None:
        return RC.optimized_cards(memory[0], memory[1], pilot, state, RC.optimization_plan(state))
    return RC.derive_cards(memory[0], memory[1], pilot, state["ingested_sets"], state["proposals"]) + RC.successor_cards(state)


def _review(entries: list[dict], cards: list[dict] | None, as_of: str, records: dict, integrity: str | None = None) -> dict:
    state = RC.fold(entries)
    search = None if state["rules"] is None or cards is None else RC.discovery(state, cards, RC.optimization_plan(state))
    return ER.build_review(state, entries=len(entries), as_of=as_of, records=records, integrity=integrity,
                           open_paths=None if cards is None else RC.open_paths(cards, state), discovery=search)


def _stored_review(root: Path) -> dict | None:
    stored = _read_report(root / "economic_review.json")
    bound = stored.get("owner_records") if type(stored) is dict and stored.get("schema_id") == ER.REVIEW_SCHEMA else None
    return stored if type(bound) is dict and all(type(bound.get(k)) is dict for k in ("policy", "cost")) else None


def write_review(root: Path, ledger: Ledger, memory: tuple, pilot: dict) -> None:
    """The owner review after a cycle. It reads the owner records and never changes the cycle's result."""
    records, before = read_economic_records(), _stored_review(root)
    for key, record in records.items():
        known = None if before is None else before["owner_records"][key].get("sha256")
        if record["sha256"] is not None and known not in (None, record["sha256"]):
            record["code"] = f"{key.upper()}_RECORD_CHANGED"
    state = RC.fold(ledger.entries)
    review = _review(ledger.entries, all_cards(memory, pilot, state), RC.ns_utc(_now_ns()), records)
    _atomic_write(root / "economic_review.json", RC.canonical(review))


def verify_review(root: Path, ledger: Ledger, memory: tuple, pilot: dict) -> str:
    """The stored review recomputed from its own ledger prefix; other owner records mean only a newer one is due."""
    if not (root / "economic_review.json").exists():
        return "ABSENT"
    stored = _stored_review(root)
    if stored is None or type(stored.get("ledger_entries")) is not int or not 0 <= stored["ledger_entries"] <= len(ledger.entries):
        raise RC.CycleStop("ECONOMIC_REVIEW_MISMATCH")
    records = read_economic_records()
    for key, record in records.items():
        known = stored["owner_records"][key]
        if known.get("code") == f"{key.upper()}_RECORD_CHANGED" and record["sha256"] is not None:
            record["code"] = known["code"]
        if (known.get("sha256"), known.get("code")) != (record["sha256"], record["code"]):
            return "OWNER_RECORDS_CHANGED"
    entries = ledger.entries[:stored["ledger_entries"]]
    if RC.canonical(_review(entries, all_cards(memory, pilot, RC.fold(entries)), str(stored.get("as_of")), records)) \
            != (root / "economic_review.json").read_bytes():
        raise RC.CycleStop("ECONOMIC_REVIEW_MISMATCH")
    return "VERIFIED"


def queue_bytes(memory: tuple, pilot: dict, state: dict) -> bytes:
    """The research-memory card queue as of the ledger state (a projection; selection never reads it back)."""
    tried = {t["trial"]["card_id"] for t in state["trials"].values()}
    cards = all_cards(memory, pilot, state)
    return b"".join(RC.canonical({k: c[k] for k in ("card_id", "origin", "family", "lane", "parameters", "order",
                                                    "prerequisite")} | {"status": "TRIED" if c["card_id"] in tried
                                                                        else c["status"]}
                                 | {k: c[k] for k in ("contract", "next_step") if k in c}) + b"\n" for c in cards)


def _record_outcome(ledger: Ledger, trial_id: str, trial: dict, result: dict, now: int, reconciled: bool = False) -> None:
    entry = {"kind": "OUTCOME", "trial_id": trial_id, "outcome": result["outcome"], "reasons": result["reasons"],
             "receipt_sha256": result["receipt_sha256"], "cost": "UNKNOWN", "reconciled": reconciled,
             "at": RC.ns_utc(now), "economics": result.get("economics"), "economics_code": result.get("economics_code")}
    if trial["schema_id"] == RC.TRIAL_SCHEMA_V3:
        entry.update({k: result.get(k) for k in ("paired_sha256", "joint_sha256", "comparison")}, allocation_sha256=RC.sha(
            RC.canonical(trial["allocation"])) if trial["kind"] == "JOINT" else None)
        if trial["kind"] == "INTAKE":
            entry["proposals"] = result.get("proposals", [])
            entry.update({k: result.get(k) for k in RC.INTAKE_KEYS[RC.fold(ledger.entries)["rules"]]})
        elif trial["kind"] == "MECHANISM":
            entry["mechanism_result"] = result.get("mechanism_result")
        elif result["receipt_sha256"] is None:
            entry["economics_code"] = "STUDY_NOT_REPORTED"
    elif "proposals" in result:
        entry["proposals"] = result["proposals"]
    ledger.append(entry)


def _memory_or_none(pilot: dict | None):
    if pilot is None:
        return None
    try:
        return load_memory(Path(pilot["registry_path"]))
    except RC.CycleStop:
        return None


def _host_verified(pilot: dict) -> bool:
    if "resource_profile" not in pilot:
        return True
    try:
        RC.check_host(pilot, *host_facts())
    except RC.CycleStop:
        return False
    return True


def _floor(root: Path, pilot: dict) -> str | None:
    """The first floor of the owner's record that this host does not hold now."""
    if shutil.disk_usage(root).free < pilot["disk_floor_bytes"]:
        return "DISK_BELOW_FLOOR"
    available = memory_available_bytes()
    return "MEMORY_BELOW_FLOOR" if available is None or available < pilot["memory_floor_bytes"] else None


def _adapt(ledger: Ledger, state: dict, pilot: dict, now: int) -> dict:
    """At most one due decision about a research choice, from the ledger alone: no source, process or model."""
    at = RC.ns_utc(now)
    job = None if at < state["as_of"] else RC.RA.due(RC.adaptation_view(state, pilot["pilot_id"]), at)  # a clock that went back decides nothing
    if job is None:
        return state
    ledger.append(job)
    return RC.fold(ledger.entries)


def paper_argv(command: str, paper: dict, run_dir: Path, choices: Path | None = None) -> list[str]:
    argv = [sys.executable, "-B", str(TOOL_PAPER), command, "--plan", paper["plan"], "--run-dir", str(run_dir)]
    return argv if command == "verify" else [*argv, "--candidates", paper["candidates"], "--market-truth-store", paper["market_truth_store"],
                                             "--max-decisions", str(paper["max_decisions"]), "--max-market-events", str(MAX_NEW_EVENTS), "--choices", str(choices)]


def _paper_facts(report: dict, plan_sha256: str) -> dict:
    """The part of one verified report that the ledger keeps."""
    p = report["programmes"]
    return {"plan_sha256": plan_sha256, "ledger_head": report["ledger_head"], "snapshot_id": report["snapshot_id"], "decisions": report["funnel"]["unique_occurrences"],
            **{k: p[k] for k in ("entries", "explore_entries", "explore_share", "shortfall", "net")}, "ideas": p["ideas"]}


def _paper_verified(paper: dict, run_dir: Path, deadline: int) -> dict:
    _state, result = run_child(paper_argv("verify", paper, run_dir), deadline, MAX_PAPER_OUTPUT)
    if (result or {}).get("status") != "VERIFIED" or result["report"].get("plan_sha256") != paper["plan_sha256"] or "programmes" not in result["report"]:
        raise RC.CycleStop("PAPER_NOT_VERIFIED")
    return _paper_facts(result["report"], paper["plan_sha256"])


def _paper_step(root: Path, state: dict, paper: dict, deadline: int) -> tuple[dict | None, str]:
    """One bounded offline run of the frozen plan over fresh sealed input, read back through its own verification. Only ideas
    with something new go to the ledger. Any refusal leaves the ledger as it was and is named in the result of the tick."""
    try:
        if RC.sha(Path(paper["plan"]).read_bytes()) != paper["plan_sha256"]:
            return None, "PAPER_PLAN_CHANGED"
    except OSError:
        return None, "PAPER_PLAN_MISSING"
    if not Path(paper["candidates"]).is_file() or not Path(paper["market_truth_store"]).is_file():
        return None, "NO_FRESH_PAPER_INPUT"
    run_dir = root / PAPER_DIR / paper["plan_sha256"][:16]
    _state, result = run_child(paper_argv("run", paper, run_dir, root / CHOICES_NAME), deadline, MAX_PAPER_OUTPUT)
    if (result or {}).get("status") != "COMPLETED":
        return None, "PAPER_REFUSED:" + str((result or {}).get("reason_code", "TIMEOUT"))[:64]
    try:
        facts = _paper_verified(paper, run_dir, deadline)
        held = {k: {n: v for n, v in i.items() if n not in ("ordinal", "case")} for k, i in state["ideas"].items()}
        facts["ideas"] = [i for i in facts["ideas"] if held.get(f"{paper['plan_sha256'][:16]}:{i['case']}") != {k: v for k, v in i.items() if k != "case"}][:RC.MAX_IDEAS]
        before = state["paper"]
        if not facts["ideas"] and before is not None and all(before[k] == facts[k] for k in ("plan_sha256", "decisions", "entries", "explore_entries", "net")):
            return None, "PAPER_UNCHANGED"
        return RC.check_paper(facts), "PAPER_RECORDED"
    except (RC.CycleStop, KeyError, TypeError) as stop:
        return None, str(stop) if type(stop) is RC.CycleStop else "PAPER_NOT_VERIFIED"


def _new_receipts(store: str | None, known: set, at: str) -> tuple[list[dict], int]:
    """(rows of at most 16 receipts that verify from their own bytes and are new here, how many did not verify)."""
    rows, refused = [], 0
    for path in sorted((Path(store) / "receipts").glob("*.json")) if store is not None else ():
        if SBR.SB.RECEIPT_PREFIX + path.stem in known:
            continue
        try:
            if path.stat().st_size > MAX_RECEIPT_BYTES:
                raise RC.CycleStop("RECEIPT_INVALID")
            row = SBR.SB.ledger_row(SBR.verify_receipt(path, Path(store)))
        except Exception:  # noqa: BLE001 - whatever a damaged file does, it is refused alone and never stops the tick
            refused += 1
            continue
        if row["known_since"] <= at:
            rows.append(row)
    return sorted(rows, key=lambda r: (r["known_since"], r["receipt_id"]))[:RC.MAX_RECEIPTS], refused


def _folds(ledger: Ledger, entry: dict) -> bool:
    """Whether the ledger would still be one with this entry. It is asked before the write, because no entry can be taken back."""
    try:
        RC.fold([*ledger.entries, {**json.loads(RC.canonical(entry)), "ordinal": len(ledger.entries)}])
    except RC.CycleStop:
        return False
    return True


def _take_evidence(root: Path, ledger: Ledger, state: dict, pilot: dict, now: int) -> tuple[dict, dict]:
    """Sealed source receipts and the paper programme, as one entry at the moment of this tick. No network and no model."""
    profile, at = pilot["evidence_profile"], RC.ns_utc(now)
    if at < state["as_of"]:
        return state, {"code": "CLOCK_WENT_BACK"}
    receipts, refused = _new_receipts(profile["receipt_store"], {r["receipt_id"] for r in state["evidence"]}, at)
    paper, code = (None, "NO_PAPER_PROGRAMME") if profile["paper"] is None else _paper_step(root, state, profile["paper"], min(RC.deadline_ns(pilot, now), _now_ns() + PAPER_SECONDS * 1_000_000_000))
    entry = {"kind": "EVIDENCE", "pilot_id": pilot["pilot_id"], "at": at}
    if receipts and not _folds(ledger, {**entry, "receipts": receipts, "paper": None}):
        receipts, refused = [], refused + len(receipts)
    if paper is not None and not _folds(ledger, {**entry, "receipts": receipts, "paper": paper}):
        paper, code = None, "PAPER_CONTRADICTS_THE_LEDGER"
    if receipts or paper is not None:
        ledger.append({**entry, "receipts": receipts, "paper": paper})
        state = RC.fold(ledger.entries)
    return state, {"receipts": len(receipts), "receipts_refused": refused, "paper": code}


def _learn(root: Path, ledger: Ledger, state: dict, pilot: dict, now: int) -> tuple[dict, dict]:
    """Rule set 5 adapts. Rule set 6 first takes in sealed evidence and afterwards names its versions for the next readers."""
    second = state["rules"] == RC.RULES_V6
    state, taken = _take_evidence(root, ledger, state, pilot, now) if second else (state, {})
    state = _adapt(ledger, state, pilot, now)
    if second:
        _atomic_write(root / CHOICES_NAME, _choices_bytes(ledger, state))
    return state, {"evidence": taken} if second else {}


def _choices_bytes(ledger: Ledger, state: dict) -> bytes:
    return RC.canonical(RC.research_choices(state, _head(ledger)["sha256"]))


def _heads(ledger: Ledger) -> list[str]:
    """One digest for each entry; through the chain it stands for every line up to that entry."""
    return [RC.sha(line) for line in (ledger.path.read_bytes() if ledger.path.exists() else b"").split(b"\n")[:-1]]


def _head(ledger: Ledger) -> dict | None:
    heads = _heads(ledger)
    return {"ordinal": len(heads) - 1, "sha256": heads[-1]} if heads else None


def cmd_tick() -> dict:
    root = STATE_ROOT
    now = _now_ns()
    if not root.is_dir():
        raise RC.CycleStop("STATE_ROOT_MISSING")
    ER.mission()  # an altered mission text refuses before anything is recorded
    with _lock(root) as held:
        if not held:
            _overlap(root, now)
            return {"command": "tick", "status": "OVERLAP_SKIPPED"}
        ledger = Ledger(root)
        state = RC.fold(ledger.entries)
        if state["unpaused"] is not None and RC.ns_utc(now) < state["unpaused"]["at"]:
            raise RC.CycleStop("CLOCK_WENT_BACK")  # after a crash the ledger allows no earlier entry, and none could be taken back
        pilot: dict | None = None
        pilot_raw = b""
        try:
            pilot, pilot_raw = read_pilot()
        except RC.CycleStop as stop:
            pilot_code = str(stop)
        else:
            pilot_code = None
        # Recovery first: a dangling start closes once; a claimed trial without outcome reconciles once.
        if state["open_start"] is not None:
            ledger.append({"kind": "INTERRUPTED", "start_ordinal": state["open_start"], "at": RC.ns_utc(now)})
        pending = [t for tid, t in state["trials"].items() if tid not in state["outcomes"]]
        for t in pending:
            result = reconcile(t["trial_id"], t["trial"], root / "trials" / t["trial_id"])
            _record_outcome(ledger, t["trial_id"], t["trial"], result, now, reconciled=True)
        project(root, ledger, None if pilot is None else pilot["registry_path"], _memory_or_none(pilot))
        state = RC.fold(ledger.entries)
        if (root / "STOP").exists():
            ledger.append({"kind": "STOPPED", "code": "STOP_FILE_PRESENT", "at": RC.ns_utc(now)})
            return {"command": "tick", "status": "STOPPED", "code": "STOP_FILE_PRESENT"}
        if pilot_code is not None:
            ledger.append({"kind": "BLOCKED", "code": pilot_code, "at": RC.ns_utc(now)})
            return {"command": "tick", "status": "BLOCKED", "code": pilot_code}
        pilot_sha = RC.sha(pilot_raw)
        try:
            release = active_release()
        except Exception:  # noqa: BLE001 - closed code only
            release = None
        blocking = None
        kind = "BLOCKED"
        rules = RC.pilot_rules(pilot, RULES)
        known = state["pilots"].get(pilot["pilot_id"])
        if release != pilot["release_sha"]:
            blocking = "PILOT_FOREIGN_RELEASE"
        elif known is not None and known["sha256"] != pilot_sha:
            blocking = "PILOT_RECORD_CHANGED"
        elif RC.RULE_ORDER.index(rules) < RC.RULE_ORDER.index(state["rules"]):
            blocking = "PILOT_RULES_OLDER_THAN_LEDGER"
        elif not _host_verified(pilot):
            blocking = "HOST_PROFILE_NOT_VERIFIED"
        else:
            window = RC.pilot_window(pilot, now)
            if window == "PILOT_NOT_YET_VALID":
                blocking = window
            elif window == "PILOT_EXPIRED":
                blocking, kind = window, "PAUSED"
            elif known is not None and known["starts"] >= pilot["max_starts"]:
                blocking, kind = "STARTS_EXHAUSTED", "PAUSED"
                if rules in RC.ADAPTING_RULES:  # learning from finished studies needs no start, only the same floors
                    floor = _floor(root, pilot)
                    blocking, kind = (blocking, kind) if floor is None else (floor, "STOPPED")
            else:
                blocking = _floor(root, pilot)
                kind = "STOPPED" if blocking is not None else kind
        told: dict = {}
        if blocking == "STARTS_EXHAUSTED" and rules in RC.ADAPTING_RULES:
            state, told = _learn(root, ledger, state, pilot, now)
            memory = _memory_or_none(pilot)
            if memory is not None:
                write_review(root, ledger, memory, pilot)
        if blocking is not None:
            ledger.append({"kind": kind, "code": blocking, "pilot_id": pilot["pilot_id"], "at": RC.ns_utc(now)})
            return {"command": "tick", "status": kind, "code": blocking, **told}
        start = ledger.append({"kind": "START", "pilot_id": pilot["pilot_id"], "pilot_sha256": pilot_sha,
                               "at": RC.ns_utc(now), **({} if rules is None else {"rules": rules}),
                               **RC.start_profiles(pilot)})
        state = RC.fold(ledger.entries)
        if rules in RC.ADAPTING_RULES:
            state, told = _learn(root, ledger, state, pilot, now)
        deadline = RC.deadline_ns(pilot, now)
        verdicts = verify_sources(pilot)
        admitted = {sid for sid, v in verdicts.items() if v["status"] == "ADMITTED_FOR_RESEARCH"}
        summary = {"sources": {sid: v.get("code", v["status"]) for sid, v in sorted(verdicts.items())}}
        named = {} if state["rules"] is None else {"admitted": {sid: verdicts[sid]["verdict_sha256"] for sid in sorted(admitted)}}
        state["admitted"] = named.get("admitted", {})
        try:
            memory = load_memory(Path(pilot["registry_path"]))
            cards = all_cards(memory, pilot, state)
        except RC.CycleStop as stop:
            ledger.append({"kind": "END", "start_ordinal": start["ordinal"], "status": "BLOCKED", "code": str(stop),
                           **summary, "at": RC.ns_utc(_now_ns())})
            return {"command": "tick", "status": "BLOCKED", "code": str(stop)}
        if state["rules"] is None:
            card, routing = RC.route_card(cards, state, admitted, pilot["lanes"])
        else:
            card, routing = RC.route_optimized(cards, state, RC.optimization_plan(state), admitted, pilot["lanes"])
        if card is None:
            unset = RC.LANE_INTAKE in pilot["lanes"] and not (
                {s["set_id"] for s in pilot["specialist_sets"]} - state["ingested_sets"])
            status, code = ("BLOCKED", "NO_AUTHORIZED_SET") if unset else ("NO_ELIGIBLE_CANDIDATE", None)
            ledger.append({"kind": "END", "start_ordinal": start["ordinal"], "status": status, "code": code,
                           **summary, **named, "cards": len(cards), "at": RC.ns_utc(_now_ns())})
            _atomic_write(root / "queue.jsonl", queue_bytes(memory, pilot, RC.fold(ledger.entries)))
            write_review(root, ledger, memory, pilot)
            return {"command": "tick", "status": status, "code": code, **told}
        level = RC.calibration(state)
        made = RC.trial_record(card, state, verdicts, pilot, RC.ns_utc(now), ER.mission()["sha256"])
        trial_id, trial = made["trial_id"], made["trial"]
        trial_dir = root / "trials" / trial_id
        trial_dir.parent.mkdir(exist_ok=True)
        trial_dir.mkdir()
        _write_once(trial_dir / "trial.json", RC.canonical(trial))
        ledger.append({"kind": "TRIAL", "trial_id": trial_id, "trial": trial, "card_id": card["card_id"],
                       "routing": routing, "at": RC.ns_utc(now), **named, **({} if level is None else {"calibration": level})})
        _write_once(trial_dir / "claim", RC.canonical({"trial_id": trial_id, "start_ordinal": start["ordinal"]}))
        result = run_lane(trial_id, trial, pilot, verdicts, trial_dir, deadline, rules in RC.TYPED_RULES, RC.workers_in_use(state, pilot))
        _record_outcome(ledger, trial_id, trial, result, _now_ns())
        learning = project(root, ledger, pilot["registry_path"], memory)
        _atomic_write(root / "queue.jsonl", queue_bytes(memory, pilot, RC.fold(ledger.entries)))
        write_review(root, ledger, memory, pilot)
        ledger.append({"kind": "END", "start_ordinal": start["ordinal"], "status": "TRIAL_COMPLETE", **summary,
                       "trial_id": trial_id, "outcome": result["outcome"], "learning": learning,
                       "at": RC.ns_utc(_now_ns())})
        return {"command": "tick", "status": "TRIAL_COMPLETE", "outcome": result["outcome"], "card_id": card["card_id"],
                "lane": trial["lane"], **told}


# ------------------------------------------------------------------ status, stop, verify

def _require_state_root() -> None:
    if not STATE_ROOT.is_dir():
        raise RC.CycleStop("STATE_ROOT_MISSING")


def tick_and_tell() -> dict:
    """The tick, then for rule set 6 the small file that the read-only cockpit shows, also after a stop, a block or a failure.
    That the file could not be written is said and changes nothing of the tick."""
    try:
        result = cmd_tick()
    except Exception as stop:
        _restate("BLOCKED", str(stop) if type(stop) is RC.CycleStop else "IO_REFUSED" if isinstance(stop, OSError) else "INTERNAL_REFUSAL")
        raise
    if result["status"] == "OVERLAP_SKIPPED":
        return result
    said = {"status": "STOPPED", "code": "STOP_FILE_PRESENT"} if (STATE_ROOT / "STOP").exists() else result  # also when it came during the tick
    try:
        ledger = Ledger(STATE_ROOT)
        state = RC.fold(ledger.entries)
        if state["rules"] == RC.RULES_V6:
            pilot, _raw = read_pilot()
            if pilot["schema_id"] == RC.PILOT_SCHEMA_V6:
                _atomic_write(STATE_ROOT / STATUS_NAME, RC.canonical(RC.loop_status(state, pilot, said, _head(ledger), _now_ns())))
                return result
    except (RC.CycleStop, OSError, KeyError):
        pass
    if (STATE_ROOT / STATUS_NAME).exists() and not _restate(said["status"], said.get("code")):
        result["status_file"] = "NOT_WRITTEN"
    return result


def _restate(status: str, code: str | None) -> bool:
    """The last figures again with what is true now, where no new figures can be read. Without an earlier file there is none."""
    path, now = STATE_ROOT / STATUS_NAME, _now_ns()
    try:
        _atomic_write(path, RC.canonical({**json.loads(path.read_bytes()), "as_of": RC.ns_utc(now), "next_tick_utc": RC.next_tick_utc(now), "tick": {"status": status, "code": code}}))
    except (OSError, ValueError, TypeError, RecursionError):
        return False
    return True


def cmd_status() -> dict:
    _require_state_root()
    ledger = Ledger(STATE_ROOT)
    state = RC.fold(ledger.entries)
    now = _now_ns()
    out = {"command": "status", "ledger_entries": len(ledger.entries), "last_outcome": state["last_outcome"],
           "next_tick_utc": RC.next_tick_utc(now), "stop_file": (STATE_ROOT / "STOP").exists(),
           "open_start": state["open_start"] is not None}
    try:
        pilot, raw = read_pilot()
        used = state["pilots"].get(pilot["pilot_id"], {"starts": 0})["starts"]
        out.update(pilot_id=pilot["pilot_id"], pilot_sha256=RC.sha(raw), starts_used=used, max_starts=pilot["max_starts"],
                   deadline_utc=pilot["valid_until"], window=RC.pilot_window(pilot, now) or "ACTIVE", study_workers=RC.workers_in_use(state, pilot),
                   rules=RC.pilot_rules(pilot, RULES))
        if out["rules"] in RC.ADAPTING_RULES:
            view = RC.adaptation_view(state, pilot["pilot_id"], pilot)
            out["adaptation"] = RC.adaptation_report(state, view, RC.ns_utc(now))
        if out["rules"] == RC.RULES_V6:
            out["evidence"] = RC.evidence_report(state)
            out["ledger_head"] = _head(ledger)
    except RC.CycleStop as stop:
        out["pilot"] = str(stop)
    overlap = STATE_ROOT / "overlap.jsonl"
    out["overlap_skipped"] = overlap.read_bytes().count(b"\n") if overlap.exists() else 0
    return out


def cmd_stop() -> dict:
    _require_state_root()
    path = STATE_ROOT / "STOP"
    if not path.exists():
        _write_once(path, b"STOP\n")
    _restate("STOPPED", "STOP_FILE_PRESENT")
    return {"command": "stop", "status": "STOP_FILE_PRESENT"}


def _verify_outcome_v3(trial_id: str, trial: dict, outcome: dict, trial_dir: Path) -> None:
    """Every recorded fact again from the stored receipts, bootstrap included; a report without its digest refuses too."""
    if not (trial_dir / "out.json").exists():
        same = outcome["receipt_sha256"] is None
    else:
        got = _hf_result(trial_id, trial, trial_dir)
        # What the child process printed is not kept, so a mismatch is only checked for its digests and its empty facts.
        keys = RC.DIGESTS if outcome["reasons"] == ["RECEIPT_MISMATCH"] else (*RC.DIGESTS, "outcome", "reasons", "economics", "economics_code", "comparison")
        same = all(got[k] == outcome[k] for k in keys) and (keys is not RC.DIGESTS or outcome["economics"] is outcome["comparison"] is None)
    if not same:
        raise RC.CycleStop("OUTCOME_NOT_REPRODUCED")


def _verify_mechanism(trial_id: str, trial: dict, outcome: dict, trial_dir: Path) -> None:
    """The recorded result again from the stored receipt; a report without its digest, or a digest without its report, refuses."""
    path = trial_dir / "out.json"
    got = RC.mechanism_result(trial_id, trial, path.read_bytes()) if path.exists() else {"receipt_sha256": None}
    if outcome["reasons"] == ["RECEIPT_MISMATCH"]:  # what the child printed is not kept
        got = {"receipt_sha256": got["receipt_sha256"], "mechanism_result": None}
    if any(outcome[k] != v for k, v in got.items()):
        raise RC.CycleStop("OUTCOME_NOT_REPRODUCED")


def _verified_records() -> tuple[Ledger, dict]:
    """Chain, fold, trial files against the ledger, outcomes and figures recomputed from receipts, projections."""
    ledger = Ledger(STATE_ROOT)
    state = RC.fold(ledger.entries)
    for trial_id, t in state["trials"].items():
        trial_dir = STATE_ROOT / "trials" / trial_id
        try:
            recorded = (trial_dir / "trial.json").read_bytes()
        except OSError:
            raise RC.CycleStop("TRIAL_FILE_MISSING") from None
        if recorded != RC.canonical(t["trial"]) or RC.sha(recorded) != trial_id:
            raise RC.CycleStop("TRIAL_REWRITTEN")
        outcome = state["outcomes"].get(trial_id)
        if outcome is not None and t["trial"]["lane"] == RC.LANE_MECHANISM:
            _verify_mechanism(trial_id, t["trial"], outcome, trial_dir)
        elif outcome is not None and t["trial"]["lane"] == RC.LANE_HF and t["trial"]["schema_id"] == RC.TRIAL_SCHEMA_V3:
            _verify_outcome_v3(trial_id, t["trial"], outcome, trial_dir)
        elif outcome is not None and t["trial"]["lane"] == RC.LANE_HF and outcome["receipt_sha256"] is not None:
            got = _hf_result(trial_id, t["trial"], trial_dir)
            if any(got[k] != outcome.get(k, got[k]) for k in ("receipt_sha256", "outcome", "economics", "economics_code")):
                raise RC.CycleStop("OUTCOME_NOT_REPRODUCED")
    inbox, handoff = projections(state)
    for name, data in (("inbox.jsonl", inbox), ("handoff.jsonl", handoff)):
        path = STATE_ROOT / name
        if (path.read_bytes() if path.exists() else b"") != data:
            raise RC.CycleStop("PROJECTION_MISMATCH")
    improvements = STATE_ROOT / "improvements.jsonl"
    RC.check_improvements(improvements.read_bytes() if improvements.exists() else b"", state)
    return ledger, state


def _witness(ledger: Ledger, witness: str | None) -> None:
    """A head that was kept elsewhere still stands in this ledger. Without one, whoever can write the whole state root could
    also write a new ledger that agrees with itself; no check on this host alone can show that."""
    if witness is None:
        return
    ordinal, _, digest = witness.partition(":")
    if not ordinal.isdecimal() or not ordinal.isascii() or len(ordinal) > 9 or _heads(ledger)[int(ordinal):][:1] != [digest]:
        raise RC.CycleStop("WITNESS_NOT_IN_LEDGER")


def _verify_evidence(ledger: Ledger, state: dict, pilot: dict) -> str:
    """The recorded evidence again from the sealed receipts and the journal of the paper programme, not from the ledger. An ended
    idea has to be the same. Open ideas and totals are compared while the journal is where the ledger saw it; when it has gone on
    since, the answer says that only the ended ideas were reproduced."""
    exact = True
    profile = pilot["evidence_profile"]
    if state["rules"] != RC.RULES_V6 or state["pilot_id"] != pilot["pilot_id"]:
        return "NOTHING_RECORDED_FOR_THIS_PILOT"
    for e in ledger.entries:
        for row in e["receipts"] if e["kind"] == "EVIDENCE" and e["pilot_id"] == pilot["pilot_id"] else ():
            path = Path(profile["receipt_store"] or "") / "receipts" / f"{row['receipt_id'].rpartition(':')[2]}.json"
            if RC.canonical(SBR.SB.ledger_row(SBR.verify_receipt(path, Path(profile["receipt_store"])))) != RC.canonical(row):
                raise RC.CycleStop("EVIDENCE_NOT_REPRODUCED")
    if profile["paper"] is not None and state["paper"] is not None and state["paper"]["plan_sha256"] == profile["paper"]["plan_sha256"]:
        name = profile["paper"]["plan_sha256"][:16]
        now = _paper_verified(profile["paper"], STATE_ROOT / PAPER_DIR / name, _now_ns() + PAPER_SECONDS * 1_000_000_000)
        found = {f"{name}:{i['case']}": {k: v for k, v in i.items() if k != "case"} for i in now["ideas"]}
        exact = all(state["paper"][k] == now[k] for k in ("decisions", "entries", "explore_entries", "explore_share", "shortfall", "net"))
        for case, idea in state["ideas"].items():
            if case.startswith(name) and found.get(case) != {k: v for k, v in idea.items() if k not in ("case", "ordinal")}:
                if idea["label"] is not None:
                    raise RC.CycleStop("EVIDENCE_NOT_REPRODUCED")
                exact = False
    choices = STATE_ROOT / CHOICES_NAME
    if choices.exists():
        named = _read_report(choices)
        heads, wanted = _heads(ledger), named.get("ledger_head") if type(named) is dict else None
        kept = ledger.entries[:heads.index(wanted) + 1] if wanted in heads else []
        if not kept or choices.read_bytes() != RC.canonical(RC.research_choices(RC.fold(kept), named["ledger_head"])):
            raise RC.CycleStop("CHOICES_MISMATCH")
    return "REPRODUCED" if exact else "ENDED_IDEAS_REPRODUCED_THE_JOURNAL_HAS_GONE_ON"


def cmd_verify(witness: str | None = None) -> dict:
    """Offline: every durable record, then the pinned sources, the queue and the stored review."""
    _require_state_root()
    ledger, state = _verified_records()
    _witness(ledger, witness)
    out = {"command": "verify", "status": "VERIFIED", "ledger_entries": len(ledger.entries),
           "trials": len(state["trials"]), "outcomes": len(state["outcomes"])}
    try:
        pilot, raw = read_pilot()
    except RC.CycleStop as stop:
        out["sources"] = str(stop)
        return out
    if "evidence_profile" in pilot:
        out["evidence"] = _verify_evidence(ledger, state, pilot)
    out["sources"] = {sid: v.get("code", v["status"]) for sid, v in sorted(verify_sources(pilot).items())}
    try:
        memory = load_memory(Path(pilot["registry_path"]))
        cards = all_cards(memory, pilot, state)
    except RC.CycleStop as stop:
        out["queue"] = str(stop)
        return out
    known = {c["card_id"] for c in cards} | {RC.set_card(t["trial"]["parameters"], True)["card_id"] for t in state["trials"].values()
                                             if t["trial"]["lane"] == RC.LANE_INTAKE}
    if any(t["trial"]["card_id"] not in known for t in state["trials"].values()):
        raise RC.CycleStop("TRIAL_CARD_UNKNOWN")
    starts = [e for e in ledger.entries if e["kind"] == "START"]
    queue = STATE_ROOT / "queue.jsonl"
    if starts and starts[-1]["pilot_sha256"] == RC.sha(raw) and queue.exists() \
            and queue.read_bytes() != queue_bytes(memory, pilot, state):
        raise RC.CycleStop("QUEUE_MISMATCH")
    out["queue"] = {"cards": len(cards), "open": sum(c["status"] == "OPEN" for c in cards),
                    "tried": len({t["trial"]["card_id"] for t in state["trials"].values()})}
    out["economic_review"] = verify_review(STATE_ROOT, ledger, memory, pilot)
    return out


def cmd_report() -> dict:
    """The owner review now. Records that fail verification are an integrity breach and recommend a stop."""
    _require_state_root()
    entries, cards, integrity = [], None, None
    try:
        entries = Ledger(STATE_ROOT).entries
        if RC.fold(entries)["open_start"] is not None:
            return {"command": "report", "status": "CYCLE_IN_PROGRESS"}
        state = _verified_records()[1]
    except RC.CycleStop as stop:
        integrity, entries = str(stop), [] if str(stop) == "LEDGER_INVALID" else entries
    else:
        try:
            pilot, _raw = read_pilot()
            memory = load_memory(Path(pilot["registry_path"]))
            cards = all_cards(memory, pilot, state)
            verify_review(STATE_ROOT, Ledger(STATE_ROOT), memory, pilot)
        except RC.CycleStop as stop:
            integrity = str(stop) if str(stop) == "ECONOMIC_REVIEW_MISMATCH" else None
    return {"command": "report", "status": "REVIEWED",
            "review": _review(entries, cards, RC.ns_utc(_now_ns()), read_economic_records(), integrity)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    auth = sub.add_parser("authorize")
    auth.add_argument("--record", required=True, type=Path)
    for name in ("tick", "status", "stop", "verify", "report"):
        command = sub.add_parser(name)
        if name == "verify":
            command.add_argument("--witness", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "authorize":
            result = cmd_authorize(args.record)
        else:
            result = {"tick": tick_and_tell, "status": cmd_status, "stop": cmd_stop, "verify": lambda: cmd_verify(args.witness), "report": cmd_report}[args.command]()
    except RC.CycleStop as stop:
        print(json.dumps({"command": args.command, "status": "REFUSED", "code": str(stop)}, sort_keys=True))
        return 1
    except OSError:
        print(json.dumps({"command": args.command, "status": "REFUSED", "code": "IO_REFUSED"}, sort_keys=True))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
