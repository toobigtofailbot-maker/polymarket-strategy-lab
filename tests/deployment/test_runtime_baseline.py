from __future__ import annotations

import ast
import contextlib
import gzip
import hashlib
import inspect
import math
import json
import os
import pathlib
import re
import shutil
import sqlite3
import stat
import subprocess
import tomllib

import pytest

from tools.deployment import runtime_baseline as baseline


ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_prod01_systemd_unit_is_disabled_nonroot_readonly_loopback() -> None:
    text = _unit("polymarket-control-center.service")
    for required in (
        "User=polymarket", "Group=polymarket", "Slice=polymarket-research.slice",
        "WorkingDirectory=/opt/polymarket/current", "Restart=on-failure",
        "StartLimitIntervalSec=60", "StartLimitBurst=3", "RestartSec=5s",
        "EnvironmentFile=/etc/polymarket/deployment/control-center.env",
        "--market-truth-store ${PM_CC_MARKET_TRUTH_STORE}",
        "--experiment-registry ${PM_CC_EXPERIMENT_REGISTRY}",
        "--frontend-dist ${PM_CC_FRONTEND_DIST}", "--port 8000", "--enable-streaming",
        "NoNewPrivileges=true", "ProtectSystem=strict", "ProtectHome=true",
        "IPAddressDeny=any", "IPAddressAllow=localhost", "Environment=PYTHONDONTWRITEBYTECODE=1",
    ):
        assert required in text
    assert next(line for line in text.splitlines() if line.startswith("ExecStart=")) == (
        "ExecStart=/opt/polymarket/current/.venv/bin/python -m src.operator_cockpit "
        "--market-truth-store ${PM_CC_MARKET_TRUTH_STORE} --experiment-registry ${PM_CC_EXPERIMENT_REGISTRY} "
        "--frontend-dist ${PM_CC_FRONTEND_DIST} --port 8000 --enable-streaming"
    )
    for forbidden in ("--enable-commands", "--operator-id", "ReadWritePaths=", "ExecStartPre=", "/bin/sh", "/bin/bash"):
        assert forbidden not in text


def test_the_owner_drop_in_adds_private_access_and_no_authority() -> None:
    """S10-CAP-CONTROL-CENTER-OPERATIONAL-READINESS-01 R014: read together with the base unit, and the runbook that goes with it."""
    name, base = "polymarket-control-center-owner.conf", _unit("polymarket-control-center.service")
    text = _unit(name)
    chat, provider, hidden = ("/var/lib/polymarket/" + part for part in ("control_center/chat", "control_center/chat_provider", "owner_private"))
    lines = [line for line in text.splitlines() if line and not line.startswith("#")]
    (start,) = [line for line in base.splitlines() if line.startswith("ExecStart=")]
    added = (" --owner-access-file ${PM_CC_OWNER_ACCESS_FILE} --owner-public-origin ${PM_CC_OWNER_PUBLIC_ORIGIN} --chat-hermes-root ${PM_CC_CHAT_HERMES_ROOT}"
             f" --chat-directory {chat} --chat-provider-directory {provider} --research-status /var/lib/polymarket/autonomous_paper/status.json --local-notes /var/lib/polymarket/local_notes/state.json")
    # The empty ExecStart clears the one of the base unit: without it systemd would refuse two of them. Nothing else is in the file.
    assert lines == ["[Service]", "ExecStart=", start + added, f"ReadWritePaths={chat} {provider}", f"InaccessiblePaths={hidden}"]
    assert not chat.startswith(hidden) and not hidden.startswith("/var/lib/polymarket/control_center")
    cockpit = (ROOT / "src/operator_cockpit.py").read_text(encoding="utf-8")
    flags = [word for word in (start + added).split() if word.startswith("--")]
    assert len(flags) == len(set(flags)) == 12 and all(f'"{flag}"' in cockpit for flag in flags)
    for forbidden in ("0.0.0.0", "http", "ts.net", "WantedBy", "Requires=", "User=", "IPAddress", "Environment", "OnCalendar", "gpt", "--enable-commands", "--chat-offline-test", "443"):
        assert forbidden not in text, forbidden
    folder = ROOT / "tools/deployment"
    named = [path.name for path in folder.rglob("*") if path.is_file() and path.suffix not in (".md", ".pyc") and "control-center-owner" in path.read_text(encoding="utf-8")]
    assert named == []  # no bootstrap, target, timer or program names it

    runbook = (folder / "README.md").read_text(encoding="utf-8").split("## Owner steps for the private Control Center")[1].split("\n## ")[0]
    steps = [[cell.strip() for cell in line.strip("|").split("|")] for line in runbook.splitlines() if re.match(r"\| [0-9]+ ", line)]
    assert [int(step[0].split()[0]) for step in steps] == list(range(1, 16))
    assert all(len(step) == 5 and all(step) and step[0].endswith("(PENDING)") for step in steps)  # do, check, stop, way back
    order = ["Backup", "Exact release", "Paths and rights", "Owner secret", "Read-only start", "SSH tunnel", "Private HTTPS", "Drop-in", "Health and stop",
             "Rollback drill", "Size of the host", "Pinned pilot", "New release", "Under load", "One real answer"]
    assert [re.sub(r"^[0-9]+ | \(PENDING\)$", "", step[0]) for step in steps] == order
    # Without the drop-in the server asks nobody for a session: the private name must not lead to it before.
    prepare, drop, back = steps[6], steps[7], steps[9]
    assert "tailscale serve --bg" not in " ".join(prepare) and "Do not run `tailscale serve` yet" in prepare[1]
    assert drop[1].index("drop-in") < drop[1].index("421 `HOST_REFUSED`") < drop[1].index("tailscale serve --bg 8000")
    assert drop[4].index("--https=443 127.0.0.1:8000 off") < drop[4].index("Remove the drop-in") and back[1].startswith("First `tailscale serve --https=443 127.0.0.1:8000 off`")
    assert all("`tailscale serve status` must show no entry" in cell for cell in (drop[4], back[1])) and back[1].index("remove the drop-in") < back[1].index("Point back") < back[1].index("repeat step 8")
    # The terminal counts a text of the provider; only the page says whether its records back it.
    assert steps[14][2].index("in the terminal") < steps[14][2].index("on the page the same question says \"Answered\"") < steps[14][2].index("Backed by records")
    assert '"Reply refused" or no backed line' in steps[14][3]
    old = (ROOT / "docs/control_center_production_contract.md").read_text(encoding="utf-8")
    assert "Step 4 of that gate alone would open every page without a sign-in" in old
    for part in (chat, provider, hidden, "bb025244573bf73e762fc426d3c697072ea5cfa5", "at least 6 processors, 15000 MiB", "40 GiB free", "slice 400 percent and 8 GB", "Never Funnel",
                 "added barrier and no complete separation", "does not start while that folder is missing", "3, 4 and 5 workers", "PUBLICATION_AMBIGUOUS", "Which Host", "forwarding headers", "Does the stream"):
        assert part in runbook, part
    assert "CPUQuota=400%" in _unit("polymarket-research.slice") and "MemoryMax=8G" in _unit("polymarket-research.slice")
    for variable in re.findall(r"\$\{(PM_CC_[A-Z_]+)\}", added):
        assert runbook.count(variable + "=") == 1, variable


AUTONOMOUS = {part: f"polymarket-autonomous-{part}.service" for part in ("collect", "step", "models")}


def _checked_units(units: dict[str, str]) -> None:
    """The whole text of the three units, line by line: a further line, a wider folder or a missing guard is an error."""
    lib, state = "/var/lib/polymarket/", "/var/lib/polymarket/autonomous_paper"
    private = [lib + name for name in ("owner_private", "model_quota", "autonomous_work")]
    foreign = [lib + name for name in ("controlled_research", "backups", "restore_drills", "execution_host", "research_ops")]
    public = {"RestrictAddressFamilies": "AF_INET AF_INET6 AF_UNIX",
              "IPAddressDeny": "169.254.0.0/16 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 fe80::/10 fc00::/7 multicast"}
    online = {"After": "network-online.target", "Wants": "network-online.target"}
    hide = lambda paths: " ".join("-" + path for path in paths)  # noqa: E731
    own = {
        "collect": (online, {"MemoryMax": "1G", "ReadWritePaths": state, "InaccessiblePaths": hide([*private, lib + "control_center", *foreign]), **public}, ""),
        "step": ({"After": "local-fs.target"}, {"MemoryMax": "4G", "ReadWritePaths": state, "InaccessiblePaths": hide([*private, lib + "control_center", *foreign]), "PrivateNetwork": "true"}, ""),
        "models": (online, {"MemoryMax": "2G", "ReadWritePaths": " ".join([state, *private[:2], lib + "control_center/chat_provider"]), "EnvironmentFile": "/etc/polymarket/deployment/autonomous-models.env",
                            "InaccessiblePaths": hide([lib + "control_center/owner", lib + "control_center/chat", *foreign]), **public},
                   f" --pin-root ${{PM_AP_PIN_ROOT}} --selection {lib}owner_private/selection.json --work-root /tmp --chat-directory {lib}control_center/chat_provider"),
    }
    guards = dict.fromkeys(("NoNewPrivileges", "PrivateTmp", "PrivateDevices", "ProtectHome", "ProtectKernelTunables", "ProtectKernelModules", "ProtectControlGroups", "RestrictSUIDSGID", "LockPersonality"), "true")
    assert set(units) == set(own)
    assert "PrivateTmp" in guards  # the work root of the models: its path reaches the model, so it is no folder below the home of the account
    for part, text in units.items():
        found: dict[str, dict[str, str]] = {}
        for line in filter(None, text.splitlines()):
            if line.startswith("["):
                found[line] = section = {}
            else:
                key, _, value = line.partition("=")
                assert key not in section, (part, key)
                section[key] = value
        order, service, options = own[part]
        assert found["[Unit]"].pop("Description").endswith("(S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01)")
        assert found == {
            "[Unit]": {**order, "StartLimitIntervalSec": "30min", "StartLimitBurst": "5"},
            "[Service]": {"Type": "simple", "User": "polymarket", "Group": "polymarket", "Slice": "polymarket-research.slice", "Environment": "PYTHONDONTWRITEBYTECODE=1", "Restart": "on-failure", "RestartSec": "30s",
                          "KillMode": "control-group", "UMask": "0077", "CapabilityBoundingSet": "", "ProtectSystem": "strict", "ReadOnlyPaths": "-/etc/polymarket/autonomous-paper", **guards, **service,
                          "ExecStart": f"/opt/polymarket/current/.venv/bin/python -B /opt/polymarket/current/tools/deployment/run_autonomous_paper.py {part}{options}"},
            "[Install]": {"WantedBy": "polymarket-research.target"},
        }, part


def test_the_autonomous_units_have_exact_rights_and_start_nothing_alone() -> None:
    """S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01 R023: three units, each with its own rights; no timer, no secret, nothing that names them; and the runbook."""
    from tools.deployment import run_autonomous_paper as system

    units = {part: _unit(name) for part, name in AUTONOMOUS.items()}
    _checked_units(units)
    wrong = {
        "a timer": ("step", "Type=simple", "OnCalendar=hourly\nType=simple"), "every address": ("collect", "IPAddressDeny=169.254.0.0/16 ", "IPAddressDeny="),
        "a wider folder": ("step", "ReadWritePaths=/var/lib/polymarket/autonomous_paper", "ReadWritePaths=/var/lib/polymarket"), "a network": ("step", "PrivateNetwork=true\n", ""),
        "custody in collect": ("collect", "-/var/lib/polymarket/owner_private ", ""), "custody in step": ("step", "-/var/lib/polymarket/owner_private ", ""), "the quota in step": ("step", "-/var/lib/polymarket/model_quota ", ""),
        "always again": ("models", "Restart=on-failure", "Restart=always"), "root": ("models", "User=polymarket", "User=root"), "a key": ("models", "Environment=", "Environment=OPENAI_API_KEY=x "),
    }
    for name, (part, old, new) in wrong.items():
        assert old in units[part], name
        with pytest.raises(AssertionError):
            _checked_units({**units, part: units[part].replace(old, new, 1)})
    # Paths and options are those of the program, and without a record each service is a normal end (test_autonomous_paper.py, R001).
    assert str(system.STATE_ROOT.as_posix()) == "/var/lib/polymarket/autonomous_paper" and system.RECORD_DIR.as_posix() == "/etc/polymarket/autonomous-paper" and system.PARTS == tuple(AUTONOMOUS)
    assert re.findall(r"--([a-z-]+)", units["models"].split("ExecStart=")[1].splitlines()[0]) == [name.replace("_", "-") for name in system.PRIVATE]
    folder = ROOT / "tools/deployment"
    named = [path.name for path in folder.rglob("*") if path.is_file() and path.suffix not in (".md", ".pyc") and path.name not in AUTONOMOUS.values() and "polymarket-autonomous" in path.read_text(encoding="utf-8")]
    assert named == ["runtime_baseline.py"] and not list(folder.rglob("*autonomous*.timer"))  # no bootstrap, target or timer names them, and one program does:
    sampler = (folder / "runtime_baseline.py").read_text(encoding="utf-8")  # the sample of the host reads their state and has no word to change it
    assert sampler.count("polymarket-autonomous") == 1 and sampler.count("PAPER_UNITS") == 2 and set(re.findall(r'"systemctl", "([a-z-]+)"', sampler)) == {"is-active", "show", "--version"}
    assert "--research-status /var/lib/polymarket/autonomous_paper/status.json" in _unit("polymarket-control-center-owner.conf")

    runbook = (folder / "README.md").read_text(encoding="utf-8").split("## Owner steps for the autonomous paper system")[1].split("\n## ")[0]
    steps = [[cell.strip() for cell in line.strip("|").split("|")] for line in runbook.splitlines() if re.match(r"\| A[0-9]+ ", line)]
    assert [re.sub(r"^A[0-9]+ | \(PENDING\)$", "", step[0]) for step in steps] == [
        "Pilot", "Backup and release", "Folders", "Record without a provider", "Collector", "Step", "View", "Sign-in, pinned Hermes and quota", "Record with a provider", "One question",
        "Watching for 24 hours", "Start with the host", "Way back"]
    assert all(len(step) == 5 and all(step) and step[0].startswith(f"A{n} ") and step[0].endswith("(PENDING)") for n, step in enumerate(steps, 1))  # do, check, stop, way back
    for command in re.findall(r"`P ([a-z]+)", runbook):
        assert f'"{command}"' in (folder / "run_autonomous_paper.py").read_text(encoding="utf-8"), command
    for part in ("Finished software is not a running system", "no\nevidence of performance", "unattended use", "purchased credits off", "right to use the market source", "bound of the fee", "two full turns", "UNKNOWN",
                 "max_single_order_notional", "PM_AP_PIN_ROOT=", "bb025244573bf73e762fc426d3c697072ea5cfa5", "share the one slot"):
        assert part in runbook, part


def test_the_first_acceptance_is_never_told_as_the_24_hours() -> None:
    """S10-XL-BROAD-MARKET-RESEARCH-01: two names, two lengths and one start; a change names the strictest kind that it touches."""
    runbook = (ROOT / "tools/deployment/README.md").read_text(encoding="utf-8")
    steps = {m[1]: m[0] for m in re.finditer(r"^\| (B[67]) .*$", runbook, re.M)}
    first, later = steps["B6"], steps["B7"]
    assert all(step.count(" | ") == 4 for step in (first, later))
    for part in ("OA-12, the first operational acceptance: 12 hours from T0", "F12: the same run over 24 hours from the same T0", "OA-12 is not F12", "neither says anything about F13 or F14", "a hard kill of each unit", "its restore", "one reboot"):
        assert part in first, part
    for part in ("targeted tests only", "2 hours", "6 hours", "12 hours, then on to 24", "No change may name a kind below the strictest path that it touches"):
        assert part in later, part


def test_the_check_and_backup_timers_are_offline_low_and_start_nothing_alone() -> None:
    """S10-XL-FINAL-PAPER-ACTIVATION-03: every line of both units; the backup needs one writable tree, since a link across two mounts is refused.
    The research sources in it are for reading only; their parent is a mount of its own, because it could otherwise be renamed (tried under systemd 255 on 2027-01-02)."""
    lib = "/var/lib/polymarket"
    hidden = " ".join(f"-{lib}/{name}" for name in ("owner_private", "autonomous_work", "control_center", "controlled_research", "backups", "restore_drills", "execution_host", "research_ops"))
    own = {"check": ("run_autonomous_paper.py check", {"MemoryMax": "3G", "TimeoutStartSec": "60min", "ReadWritePaths": f"{lib}/autonomous_paper", "InaccessiblePaths": hidden}, "*-*-* 00/6:20:00 UTC"),
           "backup": ("runtime_baseline.py backup-daily --keep 2", {"MemoryMax": "1G", "TimeoutStartSec": "120min", "ReadWritePaths": lib, "BindPaths": f"{lib}/local_data", "ReadOnlyPaths": f"{lib}/local_data/research_sources"}, "*-*-* 09:40:00 UTC")}
    guards = dict.fromkeys(("NoNewPrivileges", "PrivateTmp", "PrivateDevices", "PrivateNetwork", "ProtectHome", "ProtectKernelTunables", "ProtectKernelModules", "ProtectControlGroups", "RestrictSUIDSGID", "LockPersonality"), "true")
    for name, (command, more, when) in own.items():
        lines = [line for line in _unit(f"polymarket-paper-{name}.service").splitlines() if line and not line.startswith(("[", "Description="))]
        assert len(lines) == len({line.partition("=")[0] for line in lines}) and dict(line.split("=", 1) for line in lines) == {
            "After": "local-fs.target", "Type": "oneshot", "User": "polymarket", "Group": "polymarket", "Slice": "polymarket-research.slice", "Environment": "PYTHONDONTWRITEBYTECODE=1", "Nice": "19", "IOSchedulingClass": "idle",
            "KillMode": "control-group", "UMask": "0077", "CapabilityBoundingSet": "", "ProtectSystem": "strict", **guards, **more,
            "ExecStart": f"/opt/polymarket/current/.venv/bin/python -B /opt/polymarket/current/tools/deployment/{command}"}, name
        lines = [line for line in _unit(f"polymarket-paper-{name}.timer").splitlines() if line and not line.startswith(("[", "Description="))]
        assert lines == [f"OnCalendar={when}", "Persistent=true", "AccuracySec=1min", f"Unit=polymarket-paper-{name}.service", "WantedBy=timers.target"]
    folder = ROOT / "tools/deployment"
    assert not [path.name for path in folder.rglob("*") if path.is_file() and path.suffix not in (".md", ".pyc") and not path.name.startswith("polymarket-paper-") and "polymarket-paper-" in path.read_text(encoding="utf-8")]


def test_prod01_base_bootstrap_and_ssh_only_baseline_unchanged() -> None:
    # S10-CC-PROD-01 left both files byte-identical: the historical property is checked at its merge (PR #231),
    # so later certified packages (S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01) may extend them.
    frozen = "10320087b9c16672d42fd0eaa50ded7e349b7a3a"
    prod01_merge = "7d77af8b45e5eafec0855fc30e17b167a5178636"
    for relative in ("tools/deployment/bootstrap_ubuntu_24_04.sh", "tools/deployment/runtime_baseline.py"):
        original, merged = (subprocess.run(["git", "show", f"{rev}:{relative}"], cwd=ROOT,
                                           capture_output=True, check=True).stdout for rev in (frozen, prod01_merge))
        assert merged == original
    assert "polymarket-control-center.service" not in (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text()
    assert "polymarket-control-center.service" not in _unit("polymarket-research.target")
    # Reuse the existing effective-firewall verifier, including its negative cases.
    assert baseline.verify_ufw_ssh_only("Status: active\n22/tcp ALLOW IN Anywhere\n", 22, allow_empty=False)["allow_count"] == 1
    with pytest.raises(baseline.BaselineError, match="FIREWALL_NOT_SSH_ONLY"):
        baseline.verify_ufw_ssh_only("Status: active\n22/tcp ALLOW IN Anywhere\n8000/tcp ALLOW IN Anywhere\n", 22, allow_empty=False)


def _git(repo: pathlib.Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _repo(tmp_path: pathlib.Path, files: dict[str, str]) -> tuple[pathlib.Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "Test")
    for name, content in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "fixture")
    return repo, _git(repo, "rev-parse", "HEAD")


def _manifest_hash(payload: dict[str, object]) -> str:
    return hashlib.sha256(baseline._canonical_bytes(payload)).hexdigest()


def test_release_requires_clean_exact_head(tmp_path: pathlib.Path) -> None:
    repo, head = _repo(tmp_path, {"safe.txt": "safe\n"})
    with pytest.raises(baseline.BaselineError, match="HEAD_MISMATCH"):
        baseline.build_release(repo, "0" * 40, tmp_path / "wrong")
    (repo / "dirty.txt").write_text("dirty", encoding="utf-8")
    with pytest.raises(baseline.BaselineError, match="SOURCE_TREE_DIRTY"):
        baseline.build_release(repo, head, tmp_path / "dirty")


def test_release_excludes_untracked_and_secret_like_paths(tmp_path: pathlib.Path) -> None:
    repo, head = _repo(
        tmp_path,
        {".gitignore": "local_data/\n", "safe.txt": "safe\n"},
    )
    ignored = repo / "local_data" / "ignored.txt"
    ignored.parent.mkdir()
    ignored.write_text("ignored", encoding="utf-8")
    baseline.build_release(repo, head, tmp_path / "output")
    manifest = json.loads(
        (tmp_path / "output" / head / baseline.MANIFEST_NAME).read_text(encoding="utf-8")
    )
    assert {item["path"] for item in manifest["files"]} == {".gitignore", "safe.txt"}

    secret_repo, secret_head = _repo(
        tmp_path / "secret-case", {"credentials/value.txt": "placeholder"}
    )
    with pytest.raises(baseline.BaselineError, match="CREDENTIAL_LIKE_TRACKED_PATH"):
        baseline.build_release(secret_repo, secret_head, tmp_path / "secret-output")

    payload_repo, payload_head = _repo(
        tmp_path / "payload-case",
        {
            "unsafe.txt": "-----BEGIN " + "PRIVATE KEY-----\n"
            + ("QUJD" * 20)
            + "\n-----END " + "PRIVATE KEY-----\n"
        },
    )
    with pytest.raises(baseline.BaselineError, match="CREDENTIAL_LIKE_TRACKED_PAYLOAD"):
        baseline.build_release(payload_repo, payload_head, tmp_path / "payload-output")


def test_release_manifest_is_deterministic(tmp_path: pathlib.Path) -> None:
    repo, head = _repo(tmp_path, {"b.txt": "beta", "a.txt": "alpha"})
    baseline.build_release(repo, head, tmp_path / "one")
    baseline.build_release(repo, head, tmp_path / "two")
    first = (tmp_path / "one" / head / baseline.MANIFEST_NAME).read_bytes()
    second = (tmp_path / "two" / head / baseline.MANIFEST_NAME).read_bytes()
    assert first == second
    assert str(tmp_path).encode() not in first
    assert baseline.verify_release(tmp_path / "one" / head, head)["status"] == "RELEASE_VERIFIED"


def test_release_verifier_rejects_file_set_and_hash_changes(tmp_path: pathlib.Path) -> None:
    repo, head = _repo(tmp_path, {"a.txt": "alpha", "b.txt": "beta"})
    baseline.build_release(repo, head, tmp_path / "output")
    release = tmp_path / "output" / head
    added = tmp_path / "added"
    missing = tmp_path / "missing"
    tampered = tmp_path / "tampered"
    shutil.copytree(release, added)
    shutil.copytree(release, missing)
    shutil.copytree(release, tampered)
    (added / "extra.txt").write_text("extra", encoding="utf-8")
    (missing / "a.txt").unlink()
    (tampered / "a.txt").write_text("changed", encoding="utf-8")
    with pytest.raises(baseline.BaselineError, match="RELEASE_FILE_SET_MISMATCH"):
        baseline.verify_release(added, head)
    with pytest.raises(baseline.BaselineError, match="RELEASE_FILE_SET_MISMATCH"):
        baseline.verify_release(missing, head)
    with pytest.raises(baseline.BaselineError, match="RELEASE_FILE_TAMPERED"):
        baseline.verify_release(tampered, head)


def test_host_floor_accepts_frozen_target() -> None:
    assert baseline.validate_host_facts(
        {
            "os_id": "ubuntu",
            "os_version": "24.04",
            "architecture": "x86_64",
            "logical_cpu_count": 6,
            "memory_total_bytes": 15_000 * 1024**2,
            "disk_total_bytes": 75 * 1024**3,
        }
    ) is None


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("os_version", "22.04", "HOST_OS_UNSUPPORTED"),
        ("architecture", "aarch64", "HOST_ARCH_UNSUPPORTED"),
        ("logical_cpu_count", 5, "HOST_CPU_FLOOR_NOT_MET"),
        ("memory_total_bytes", 15_000 * 1024**2 - 1, "HOST_MEMORY_FLOOR_NOT_MET"),
        ("disk_total_bytes", 1, "HOST_DISK_FLOOR_NOT_MET"),
    ],
)
def test_host_floor_rejects_wrong_facts(field: str, value: object, code: str) -> None:
    facts = {
        "os_id": "ubuntu",
        "os_version": "24.04",
        "architecture": "x86_64",
        "logical_cpu_count": 6,
        "memory_total_bytes": 15_000 * 1024**2,
        "disk_total_bytes": 75 * 1024**3,
    }
    facts[field] = value
    with pytest.raises(baseline.BaselineError, match=code):
        baseline.validate_host_facts(facts)


def test_host_manifest_is_sanitized(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = tmp_path / "release"
    release.mkdir()
    (release / baseline.MANIFEST_NAME).write_text(
        json.dumps({"repo_sha": "a" * 40}), encoding="utf-8"
    )
    units = tmp_path / "units"
    units.mkdir()
    monkeypatch.setattr(
        baseline,
        "_run",
        lambda command, cwd=None: "active" if "is-active" in command else "unavailable",
    )
    result = baseline.collect_host_manifest(
        active_release=release,
        unit_dir=units,
        opt_path=tmp_path,
        state_path=tmp_path,
    )
    encoded = json.dumps(result).lower()
    for forbidden in (
        "hostname",
        "ip_address",
        "ssh_username",
        "environment",
        "provider_account",
        "credential",
    ):
        assert forbidden not in encoded
    assert result["active_release_sha"] == "a" * 40


def test_telemetry_schema_is_sanitized(tmp_path: pathlib.Path) -> None:
    result = baseline.collect_telemetry(disk_path=tmp_path)
    assert set(result) == {
        "schema_id",
        "schema_version",
        "timestamp_utc",
        "cpu_utilization_percent",
        "load_average",
        "memory_available_kib",
        "memory_utilization_percent",
        "swap_used_kib",
        "swap_in_pages",
        "swap_out_pages",
        "disk_utilization_percent",
        "io_wait_percent",
        "research_target_state",
        "telemetry_timer_state",
    }
    assert not any(key in result for key in ("hostname", "ip", "environment", "command_line"))


def test_a_sample_shows_a_boot_a_restart_and_the_paper_system_and_invents_nothing(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(baseline, "STATE_ROOT", tmp_path)
    monkeypatch.setattr(baseline, "_run", lambda command, cwd=None: "NRestarts=2\nActiveEnterTimestampMonotonic=77\nActiveState=active")
    empty = baseline.paper_sample()
    assert empty["status_at"] is None and set(empty["cycles"].values()) == set(empty["check"].values()) == {None} and empty["free_bytes"] > 0
    assert set(empty["units"]) == set(baseline.PAPER_UNITS) and set(map(str, empty["units"].values())) == {str({"state": "active", "restarts": 2, "started_monotonic_us": 77})}

    (tmp_path / "autonomous_paper").mkdir()
    status = {"at": "2027-01-01T06:00:00Z", "record": {"sha256": "a" * 64, "release": "b" * 40, "allows": "ACTIVE", "authorization_id": "x"}, "cycles": {"frozen": 8, "finished": 7, "orders": 0, "fills": 0, "settled": 0},
              "feed": {"segments_sealed": 9, "last_reason": "ENDED", "last_event_ns": 5}, "store": {"used_bytes": 12}, "paper": {"cash": "10000"}}
    (tmp_path / "autonomous_paper/status.json").write_text(json.dumps(status))
    (tmp_path / "autonomous_paper/verified.json").write_text(json.dumps({"status": "VERIFIED", "rows": 3, "at_ns": 4}))
    assert baseline.main(["telemetry", "--disk-path", str(tmp_path), "--output", str(tmp_path / "host.jsonl")]) == 0
    row = json.loads((tmp_path / "host.jsonl").read_text())["paper"]
    assert (row["status_at"], row["cycles"]["finished"], row["feed"]["segments_sealed"], row["check"]["status"], row["used_bytes"], row["record"]) == (
        "2027-01-01T06:00:00Z", 7, 9, "VERIFIED", 12, {"sha256": "a" * 64, "release": "b" * 40, "allows": "ACTIVE"})
    assert "10000" not in json.dumps(row) and "authorization_id" not in json.dumps(row)

    def broken(command: list[str], cwd: object = None) -> str:
        raise baseline.BaselineError("COMMAND_FAILED")
    monkeypatch.setattr(baseline, "_run", broken)
    (tmp_path / "autonomous_paper/status.json").write_text("{cut")
    lost = baseline.paper_sample()
    assert set(lost["units"].values()) == {None} and lost["status_at"] is None and lost["record"] == {"sha256": None, "release": None, "allows": None}


def test_cpu_and_iowait_are_computed_from_interval_delta() -> None:
    first = (1000, 200, 300, 4000, 500, 60, 70, 80)
    second = (1040, 210, 310, 4020, 510, 60, 70, 80)
    cpu, io_wait = baseline._cpu_delta_percentages(first, second)
    assert cpu == 77.778
    assert io_wait == 11.111


def test_cpu_percentages_ignore_cumulative_since_boot_magnitude() -> None:
    small = baseline._cpu_delta_percentages(
        (10, 20, 30, 40, 50), (20, 20, 30, 50, 50)
    )
    large = baseline._cpu_delta_percentages(
        (1_000_010, 2_000_020, 3_000_030, 4_000_040, 5_000_050),
        (1_000_020, 2_000_020, 3_000_030, 4_000_050, 5_000_050),
    )
    assert small == large == (50.0, 0.0)


def test_collect_telemetry_uses_two_bounded_samples(tmp_path: pathlib.Path) -> None:
    samples = iter(((100, 0, 0, 900, 0), (150, 0, 0, 950, 10)))
    sleeps: list[float] = []
    result = baseline.collect_telemetry(
        disk_path=tmp_path,
        stat_reader=lambda: next(samples),
        sleeper=sleeps.append,
        sample_interval_seconds=0.25,
    )
    assert sleeps == [0.25]
    assert result["cpu_utilization_percent"] == 54.545
    assert result["io_wait_percent"] == 9.091


def test_nonpositive_cpu_delta_is_unavailable(tmp_path: pathlib.Path) -> None:
    samples = iter(((100, 0, 0, 900, 0), (100, 0, 0, 900, 0)))
    result = baseline.collect_telemetry(
        disk_path=tmp_path,
        stat_reader=lambda: next(samples),
        sleeper=lambda _: None,
    )
    assert result["cpu_utilization_percent"] is None
    assert result["io_wait_percent"] is None


def test_telemetry_rotation_is_bounded(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(baseline, "TELEMETRY_MAX_BYTES", 1)
    output = tmp_path / "host.jsonl"
    for sample in range(10):
        baseline.append_telemetry(output, {"sample": sample})
    assert output.exists()
    rotations = sorted(tmp_path.glob("host.jsonl.*"))
    assert len(rotations) == baseline.TELEMETRY_RETAINED
    assert not (tmp_path / "host.jsonl.8").exists()


def test_backup_uses_sqlite_snapshot_and_hashes(tmp_path: pathlib.Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    database = state / "research.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE evidence (value TEXT)")
        connection.execute("INSERT INTO evidence VALUES ('bounded')")
    backups = tmp_path / "backups"
    backups.mkdir()
    result = baseline.create_backup(state, backups, "backup-1")
    manifest = json.loads(
        (backups / "backup-1" / baseline.BACKUP_MANIFEST_NAME).read_text(encoding="utf-8")
    )
    assert result["status"] == "BACKUP_COMPLETE"
    assert manifest["files"][0]["sqlite"] is True
    assert len(manifest["files"][0]["sha256"]) == 64


def test_backup_rejects_symlink_and_secret_paths(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = tmp_path / "state"
    state.mkdir()
    outside = tmp_path / "outside"
    outside.write_text("outside", encoding="utf-8")
    escape = state / "escape"
    try:
        escape.symlink_to(outside)
    except OSError:
        escape.write_text("stand-in", encoding="utf-8")
        original_is_symlink = pathlib.Path.is_symlink
        monkeypatch.setattr(
            pathlib.Path,
            "is_symlink",
            lambda self: self == escape or original_is_symlink(self),
        )
    backups = tmp_path / "backups"
    backups.mkdir()
    with pytest.raises(baseline.BaselineError, match="BACKUP_SYMLINK_REJECTED"):
        baseline.create_backup(state, backups, "backup-1")
    escape.unlink()
    (state / "credentials").mkdir()
    (state / "credentials" / "value.txt").write_text("placeholder", encoding="utf-8")
    with pytest.raises(baseline.BaselineError, match="BACKUP_SECRET_PATH_REJECTED"):
        baseline.create_backup(state, backups, "backup-2")
    shutil.rmtree(state / "credentials")
    (state / "DATA-03").mkdir()
    (state / "DATA-03" / "evidence.json").write_text("{}", encoding="utf-8")
    with pytest.raises(baseline.BaselineError, match="BACKUP_DATA03_PATH_REJECTED"):
        baseline.create_backup(state, backups, "backup-3")


def _daily_state(tmp_path: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    """A small state: a sealed store, a growing log, a file that is written anew, and one record."""
    state, backups = tmp_path / "state", tmp_path / "backups"
    (state / "segments" / "000001").mkdir(parents=True)
    backups.mkdir()
    store = state / "segments" / "000001" / "store.sqlite3"
    with contextlib.closing(sqlite3.connect(store)) as connection, connection:
        connection.execute("CREATE TABLE evidence (value TEXT)")
        connection.execute("INSERT INTO evidence VALUES ('bounded')")
    store.chmod(0o440)
    (state / "journal.jsonl").write_text("1\n", encoding="utf-8")
    (state / "status.json").write_text("first", encoding="utf-8")
    (state / "record.json").write_text("{}", encoding="utf-8")
    return state, backups, store


def test_a_later_backup_shares_what_did_not_change(tmp_path: pathlib.Path) -> None:
    """S10-XL-FINAL-PAPER-ACTIVATION-03: a daily backup costs only what is new, and each one still restores by itself."""
    state, backups, _store = _daily_state(tmp_path)
    baseline.create_backup(state, backups, "daily-20200101")
    (state / "journal.jsonl").write_text("1\n2\n", encoding="utf-8")
    baseline.create_backup(state, backups, "daily-20200102", backups / "daily-20200101")
    same = lambda name: os.path.samefile(backups / "daily-20200101" / name, backups / "daily-20200102" / name)  # noqa: E731
    assert same("record.json") and same("segments/000001/store.sqlite3") and not same("journal.jsonl")
    for live in ("record.json", "segments/000001/store.sqlite3"):  # nothing is shared with the live state: its reader refuses a store with a second name
        assert not os.path.samefile(state / live, backups / "daily-20200101" / live) and (state / live).stat().st_nlink == 1
    (tmp_path / "drills").mkdir()
    assert baseline.restore_verify(backups / "daily-20200102", tmp_path / "drills", "d")["file_count"] == 4
    # A shared file whose bytes changed in the earlier backup is not taken over.
    (backups / "daily-20200101" / "record.json").write_text("[]", encoding="utf-8")
    baseline.create_backup(state, backups, "daily-20200103", backups / "daily-20200101")
    assert (backups / "daily-20200103" / "record.json").read_text(encoding="utf-8") == "{}"


def test_a_backup_goes_only_when_every_byte_of_it_stands_in_a_kept_one(tmp_path: pathlib.Path) -> None:
    state, backups, store = _daily_state(tmp_path)
    for number in (1, 2, 3, 4):
        baseline.create_backup(state, backups, f"daily-2020010{number}")
        with (state / "journal.jsonl").open("a", encoding="utf-8") as log:
            log.write(f"{number}\n")
        (state / "status.json").write_text(f"told {number}", encoding="utf-8")
        if number == 2:  # retention of the live state packs a store
            (store.parent / "store.sqlite3.gz").write_bytes(gzip.compress(store.read_bytes()))
            store.chmod(0o640)  # Windows removes no file that nobody may write
            store.unlink()
    for person in ("sa-release", "daily-01", "daily-before-upgrade"):  # backups of a person
        (backups / person).mkdir()
    look = lambda **more: baseline.retain_backups(backups, "daily-", keep=2, **more)  # noqa: E731
    told = look()
    assert told["status"] == "RETENTION_PLANNED" and told["kept"] == ["daily-20200103", "daily-20200104"] and told["removable"] == ["daily-20200101", "daily-20200102"] and told["saved"] == ["daily-20200101/status.json", "daily-20200102/status.json"]
    told = look(rewritten=("status.json",))
    assert told["saved"] == [] and not (backups / "saved").exists() and (backups / "daily-20200101").exists()

    # Nothing goes while one is not whole, also an old one: a changed file, one that the manifest does not know, a missing manifest.
    def stays(change, undo, name="daily-20200101") -> None:
        change()
        told = look(apply=True, rewritten=("status.json",))
        assert told["status"] == "RETENTION_BLOCKED" and told["not_whole"] == [name] and told["removed"] == [] and (backups / name).exists() and (backups / "daily-20200102").exists()
        undo()
    whole = (backups / "daily-20200103" / "record.json").read_bytes()
    text = lambda path, value: (backups / path).write_text(value, encoding="utf-8")  # noqa: E731
    text("daily-20200103/record.json", "changed")
    assert look(apply=True, rewritten=("status.json",))["status"] == "RETENTION_BLOCKED" and sorted(p.name for p in backups.iterdir()) == ["daily-01", "daily-20200101", "daily-20200102", "daily-20200103", "daily-20200104", "daily-before-upgrade", "sa-release"]
    (backups / "daily-20200103" / "record.json").write_bytes(whole)
    stays(lambda: text("daily-20200101/record.json", "changed"), lambda: text("daily-20200101/record.json", "{}"))
    stays(lambda: text("daily-20200101/unknown.json", "{}"), lambda: (backups / "daily-20200101/unknown.json").unlink())
    stays(lambda: (backups / "daily-20200101" / baseline.BACKUP_MANIFEST_NAME).rename(tmp_path / "m"), lambda: (tmp_path / "m").rename(backups / "daily-20200101" / baseline.BACKUP_MANIFEST_NAME))
    # Bytes that no kept backup has are saved beside them before their backup goes: here an older text of a file.
    told = look(apply=True)
    assert told["status"] == "RETENTION_APPLIED" and told["removed"] == ["daily-20200101", "daily-20200102"] and sorted(p.name for p in backups.iterdir()) == ["daily-01", "daily-20200103", "daily-20200104", "daily-before-upgrade", "sa-release", "saved"]
    assert told["saved"] == ["daily-20200101/status.json", "daily-20200102/status.json"] and told["saved_bytes"] == sum((backups / "saved" / name).stat().st_size for name in told["saved"]) and (backups / "saved" / "daily-20200101" / "status.json").read_text(encoding="utf-8") == "first"
    assert look(apply=True)["removed"] == [] and baseline.retain_backups(backups, "daily-", keep=5, apply=True)["status"] == "RETENTION_APPLIED"
    for wrong in ("", "../", "sa*"):
        with pytest.raises(baseline.BaselineError, match="RETENTION_PREFIX_INVALID"):
            baseline.retain_backups(backups, wrong, keep=2)
    with pytest.raises(baseline.BaselineError, match="RETENTION_KEEP_INVALID"):
        baseline.retain_backups(backups, "daily-", keep=1)


def test_the_journal_is_copied_first_and_a_store_is_never_left_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state, backups, store = _daily_state(tmp_path)
    journal = state.joinpath(*baseline.FIRST.parts)
    journal.parent.mkdir(parents=True)
    journal.write_text("1\n", encoding="utf-8")
    (store.parent / "seal.json").write_text("{}", encoding="utf-8")
    raw, listed = store.read_bytes(), baseline._iter_state_files

    def meanwhile(packed: bool):
        def rows(root: pathlib.Path):
            found = list(listed(root))
            journal.write_text("1\n2\n", encoding="utf-8")
            store.chmod(0o640)
            store.unlink()
            if packed:
                (store.parent / "store.sqlite3.gz").write_bytes(gzip.compress(raw))
            return found
        return rows
    monkeypatch.setattr(baseline, "_iter_state_files", meanwhile(True))
    baseline.create_backup(state, backups, "daily-20200101")
    inside = backups / "daily-20200101"
    assert inside.joinpath(*baseline.FIRST.parts).read_text(encoding="utf-8") == "1\n" and not (inside / "segments/000001/store.sqlite3").exists()
    assert gzip.decompress((inside / "segments/000001/store.sqlite3.gz").read_bytes()) == raw and baseline._whole_backup(inside) is not None
    (store.parent / "store.sqlite3.gz").unlink()
    store.write_bytes(raw)
    monkeypatch.setattr(baseline, "_iter_state_files", meanwhile(False))
    with pytest.raises(baseline.BaselineError, match="BACKUP_STORE_LOST"):
        baseline.create_backup(state, backups, "daily-20200102")
    assert not (backups / "daily-20200102").exists()


def test_no_backup_ever_holds_the_sign_in(tmp_path: pathlib.Path) -> None:
    state, backups, _store = _daily_state(tmp_path)
    (state / "owner_private/slot").mkdir(parents=True)
    (state / "owner_private/slot/credential.json").write_text("SYNTHETIC", encoding="utf-8")
    baseline.create_backup(state, backups, "by-hand")
    baseline.backup_daily(state, backups, keep=2)
    assert not [p for p in backups.rglob("*") if "SYNTHETIC" in (p.read_text(encoding="latin-1") if p.is_file() else "") or p.name in ("owner_private", "credential.json")]


def test_a_folder_that_cannot_be_read_stops_the_backup(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state, backups, _store = _daily_state(tmp_path)
    for name in ("closed", "owner_private", "backups"):
        (state / name).mkdir()
    scan = os.scandir

    def refuses(path="."):
        if not isinstance(path, int) and pathlib.Path(path).name in ("closed", "owner_private", "backups") and pathlib.Path(path).parent == state.resolve():
            raise PermissionError(13, "Permission denied", str(path))
        return scan(path)
    with monkeypatch.context() as shut:
        shut.setattr(os, "scandir", refuses)
        with pytest.raises(baseline.BaselineError, match="BACKUP_FOLDER_NOT_READABLE"):
            baseline.create_backup(state, backups, "one")
        (state / "closed").rmdir()
        assert baseline.create_backup(state, backups, "two")["status"] == "BACKUP_COMPLETE"  # what is never copied is not even opened


def test_the_store_of_an_open_segment_goes_when_its_sealed_form_is_kept(tmp_path: pathlib.Path) -> None:
    folder = "autonomous_paper/collect/segments/000001"
    for case, (seal_before, seal_after, saved) in enumerate(((False, True, False), (False, False, True), (True, True, True))):
        state, backups = tmp_path / f"state{case}", tmp_path / f"backups{case}"
        (state / folder).mkdir(parents=True)
        backups.mkdir()
        for day in (1, 2, 3):
            store = sqlite3.connect(state / folder / "store.sqlite3")
            store.execute(f"create table t{day} (x)")
            store.close()
            if seal_before if day == 1 else seal_after:
                (state / folder / "seal.json").write_text("{}", encoding="utf-8")
            baseline.create_backup(state, backups, f"daily-2020010{day}")
        told = baseline.retain_backups(backups, "daily-", keep=2, apply=True)
        assert told["removed"] == ["daily-20200101"] and told["saved"] == ([f"daily-20200101/{folder}/store.sqlite3"] if saved else [])


@pytest.mark.skipif(os.name != "posix", reason="Windows removes no file that nobody may write; the host is Linux")
def test_the_daily_backup_is_made_once_read_again_and_bounded(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state, backups, _store = _daily_state(tmp_path)
    for day in (20200101, 20200102, 20200103):
        baseline.create_backup(state, backups, f"daily-{day}")
    told = baseline.backup_daily(state, backups, keep=2)
    names = sorted(p.name for p in backups.glob("daily-*"))
    assert told["backup"]["status"] == "BACKUP_COMPLETE" and told["status"] == "RETENTION_APPLIED" and len(names) == 2 and set(told["kept"]) == set(names)
    assert baseline.backup_daily(state, backups, keep=2)["backup"] is None and sorted(p.name for p in backups.glob("daily-*")) == names
    with baseline._acquire_writer_lock(backups / ".daily.lock"), pytest.raises(baseline.BaselineError, match="BACKUP_RUNNING"):
        baseline.backup_daily(state, backups, keep=2)
    whole_backup = baseline._whole_backup
    with monkeypatch.context() as inside:  # held until the retention is done

        def second(folder, **how):
            with pytest.raises(baseline.BaselineError, match="PROBE_WRITER_ACTIVE"):
                baseline._acquire_writer_lock(backups / ".daily.lock")
            return whole_backup(folder, **how)
        inside.setattr(baseline, "_whole_backup", second)
        baseline.backup_daily(state, backups, keep=2)
    # One without a manifest is made again, and its files stay beside it.
    (backups / told["backup"]["backup_id"] / baseline.BACKUP_MANIFEST_NAME).unlink()
    assert baseline.backup_daily(state, backups, keep=2)["backup"]["status"] == "BACKUP_COMPLETE" and sorted(p.name for p in backups.glob("daily-*")) == names
    assert (backups / f"no-manifest-{told['backup']['backup_id']}" / "record.json").exists()
    # A kept backup that is not whole makes the unit fail.
    broken = backups / names[0] / "record.json"
    whole = broken.read_bytes()
    broken.unlink()
    baseline.create_backup(state, backups, "daily-20200101")
    with pytest.raises(baseline.BaselineError, match="RETENTION_BLOCKED"):
        baseline.backup_daily(state, backups, keep=2)
    broken.write_bytes(whole)
    shutil.rmtree(backups / "daily-20200101")
    # A new backup that does not read back is no backup, and then nothing older goes.
    shutil.rmtree(backups / told["backup"]["backup_id"])
    baseline.create_backup(state, backups, "daily-20200102")
    monkeypatch.setattr(baseline, "_whole_backup", lambda folder, **how: None)
    with pytest.raises(baseline.BaselineError, match="BACKUP_NOT_WHOLE"):
        baseline.backup_daily(state, backups, keep=2)
    assert {"daily-20200102", "daily-20200103"} <= {p.name for p in backups.iterdir()}


def _three_days(tmp_path: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    """Three backups of three days; only the first one has the log as it was then, and that text is nowhere else."""
    state, backups = tmp_path / "state", tmp_path / "backups"
    (state / "logs").mkdir(parents=True)
    backups.mkdir()
    (state / "record.json").write_text("{}", encoding="utf-8")
    for day in (1, 2, 3):
        (state / "logs/only.txt").write_text(f"text of day {day}", encoding="utf-8")
        baseline.create_backup(state, backups, f"daily-2020010{day}")
    return state, backups


def _tree(folder: pathlib.Path) -> dict[str, bytes | None]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() if p.is_file() else None for p in sorted(folder.rglob("*"))}


@pytest.mark.parametrize("damage", ["changed", "missing", "more", "manifest"])
def test_a_damaged_kept_backup_is_told_when_nothing_is_old_enough_to_go(tmp_path: pathlib.Path, damage: str) -> None:
    """Side27 B01: with two backups there is nothing to remove, and a second call on the same day makes none."""
    state, backups, _store = _daily_state(tmp_path)
    baseline.create_backup(state, backups, "daily-20200101")
    assert baseline.backup_daily(state, backups, keep=2)["status"] == "RETENTION_APPLIED"
    again = baseline.backup_daily(state, backups, keep=2)
    assert again["backup"] is None and again["status"] == "RETENTION_APPLIED" and again["not_whole"] == [] and len(again["kept"]) == 2
    for name in again["kept"]:
        folder, aside = backups / name, tmp_path / "aside"
        if damage == "manifest" and name != "daily-20200101":
            continue  # the one of today is made again, which the test of the daily backup shows
        file = folder / {"more": "unknown.json", "manifest": baseline.BACKUP_MANIFEST_NAME}.get(damage, "record.json")
        whole = file.read_bytes() if file.exists() else None
        file.unlink(missing_ok=True)
        if damage in ("changed", "more"):
            file.write_text("[]", encoding="utf-8")
        before = _tree(backups)
        told = baseline.retain_backups(backups, "daily-", keep=2, apply=True)
        assert told["status"] == "RETENTION_BLOCKED" and told["not_whole"] == [name]
        for _ in range(2):  # each further run of the day says it again
            with pytest.raises(baseline.BaselineError, match=f"RETENTION_BLOCKED {name}$"):
                baseline.backup_daily(state, backups, keep=2)
        assert _tree(backups) == before and not aside.exists()
        file.unlink(missing_ok=True)
        if whole is not None:
            file.write_bytes(whole)
    assert baseline.backup_daily(state, backups, keep=2)["status"] == "RETENTION_APPLIED"


@pytest.mark.parametrize("found", ["nothing", "same", "other bytes", "shorter", "folder", "unknown file", "unknown in a folder"])
def test_the_only_copy_of_a_file_goes_after_its_saved_form_was_read_again(tmp_path: pathlib.Path, found: str) -> None:
    """Side27 B02: what already stands below ``saved`` counts by its bytes, never by its name."""
    _state, backups = _three_days(tmp_path)
    place = backups / "saved/daily-20200101"
    target = place / "logs/only.txt"
    if found != "nothing":
        target.parent.mkdir(parents=True)
    if found == "folder":
        target.mkdir()
    elif found == "unknown file":
        (place / "other.txt").write_text("x", encoding="utf-8")
    elif found == "unknown in a folder":
        (place / "logs/other.txt").write_text("x", encoding="utf-8")
    elif found != "nothing":
        target.write_text({"same": "text of day 1", "other bytes": "text of day 9", "shorter": "text"}[found], encoding="utf-8")
    before, good = _tree(backups), found in ("nothing", "same")
    planned = baseline.retain_backups(backups, "daily-", keep=2)
    assert _tree(backups) == before and planned["status"] == ("RETENTION_PLANNED" if good else "RETENTION_BLOCKED")
    told = baseline.retain_backups(backups, "daily-", keep=2, apply=True)
    if good:
        assert told["status"] == "RETENTION_APPLIED" and told["removed"] == ["daily-20200101"] and target.read_text(encoding="utf-8") == "text of day 1"
    else:
        assert told["status"] == "RETENTION_BLOCKED" and told["removed"] == [] and told["saved_not_valid"] == ["daily-20200101"] and _tree(backups) == before


def test_a_file_that_is_saved_wrongly_stops_the_removal(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _state, backups = _three_days(tmp_path)
    monkeypatch.setattr(os, "link", lambda source, target: pathlib.Path(target).write_text("text of day 9", encoding="utf-8"))
    told = baseline.retain_backups(backups, "daily-", keep=2, apply=True)
    assert told["status"] == "RETENTION_BLOCKED" and told["removed"] == [] and told["saved_not_valid"] == ["daily-20200101"]
    assert (backups / "daily-20200101/logs/only.txt").read_text(encoding="utf-8") == "text of day 1"


def test_a_removal_that_was_cut_off_is_not_ended_over_a_wrong_saved_file(tmp_path: pathlib.Path) -> None:
    _state, backups = _three_days(tmp_path)
    left = backups / ".removing-daily-20200101"
    (backups / "daily-20200101").rename(left)
    wrong = backups / "saved/daily-20200101/logs/only.txt"
    wrong.parent.mkdir(parents=True)
    wrong.write_text("text of day 9", encoding="utf-8")
    before = _tree(backups)
    assert baseline.retain_backups(backups, "daily-", keep=2, apply=True)["status"] == "RETENTION_BLOCKED" and _tree(backups) == before
    wrong.write_text("text of day 1", encoding="utf-8")
    assert baseline.retain_backups(backups, "daily-", keep=2, apply=True)["status"] == "RETENTION_APPLIED" and not left.exists() and wrong.exists()


def _day(state: pathlib.Path, backups: pathlib.Path, day: int) -> dict:
    """The work of the timer on one more day."""
    (state / "logs/only.txt").write_text(f"text of day {day}", encoding="utf-8")
    baseline.create_backup(state, backups, f"daily-2020010{day}")
    return baseline.retain_backups(backups, "daily-", keep=2, apply=True)


@pytest.mark.parametrize("damage", ["changed", "manifest", "lost", "renamed", "size"])
def test_damage_is_told_every_day_until_a_person_has_looked(tmp_path: pathlib.Path, damage: str) -> None:
    """It does not become a success because newer backups came, whether it began before or after the last look."""
    state, backups = _three_days(tmp_path)
    folder = backups / "daily-20200102"
    if damage == "changed":
        (folder / "record.json").write_text("[]", encoding="utf-8")
    elif damage == "lost":
        (folder / "record.json").unlink()
    elif damage == "manifest":
        (folder / baseline.BACKUP_MANIFEST_NAME).unlink()
    else:  # a manifest of another folder, or with a wrong size, whose own digest is right
        rows = [dict(r, size=r["size"] + (damage == "size")) for r in baseline._listed(folder).values()]
        baseline._write_manifest(folder, "daily-20200109" if damage == "renamed" else folder.name, rows)
    for day in (4, 5, 6):
        told = _day(state, backups, day)
        assert told["status"] == "RETENTION_BLOCKED" and told["not_whole"] == ["daily-20200102"] and told["removed"] == []
    assert sorted(p.name for p in backups.iterdir()) == [f"daily-2020010{n}" for n in range(1, 7)]
    folder.rename(tmp_path / "looked at")  # a person has taken it out
    assert _day(state, backups, 7)["status"] == "RETENTION_APPLIED"


def test_a_removal_that_was_cut_off_is_proven_again_before_it_is_ended(tmp_path: pathlib.Path) -> None:
    """The backup that proved it on that day can be damaged or taken out since then. What is left may be the last right copy."""
    state, backups = _three_days(tmp_path)
    for day in (1, 2):  # the same text in the first two backups only
        shutil.rmtree(backups / f"daily-2020010{day}")
        (state / "logs/only.txt").write_text("text of two days", encoding="utf-8")
        baseline.create_backup(state, backups, f"daily-2020010{day}")
    left = backups / ".removing-daily-20200101"
    (backups / "daily-20200101").rename(left)
    (left / "record.json").unlink()  # the cut came after the first file
    (backups / "daily-20200102/logs/only.txt").unlink()
    told = _day(state, backups, 4)
    assert told["status"] == "RETENTION_BLOCKED" and told["not_whole"] == ["daily-20200102"] and left.exists()
    (backups / "daily-20200102").rename(tmp_path / "looked at")
    told = _day(state, backups, 5)
    assert told["status"] == "RETENTION_APPLIED" and not left.exists() and told["saved"] == ["daily-20200101/logs/only.txt", "daily-20200103/logs/only.txt"]
    assert (backups / "saved/daily-20200101/logs/only.txt").read_text(encoding="utf-8") == "text of two days"


@pytest.mark.parametrize("damage", ["changed", "lost", "unknown", "manifest", "unknown folder"])
def test_saved_files_are_read_again_on_every_day(tmp_path: pathlib.Path, damage: str) -> None:
    """Their backup is gone, so they are the only copies. Their manifest stands beside them."""
    state, backups = _three_days(tmp_path)
    assert baseline.retain_backups(backups, "daily-", keep=2, apply=True)["status"] == "RETENTION_APPLIED" == _day(state, backups, 4)["status"]
    place = backups / "saved/daily-20200101"
    file = {"unknown": place / "logs/other.txt", "manifest": place / baseline.BACKUP_MANIFEST_NAME, "unknown folder": backups / "saved/other/x"}.get(damage, place / "logs/only.txt")
    if damage in ("lost", "manifest"):
        file.unlink()
    else:
        file.parent.mkdir(exist_ok=True)
        file.write_text("text of day 9", encoding="utf-8")
    for day in (5, 6):
        told = _day(state, backups, day)
        assert told["status"] == "RETENTION_BLOCKED" and told["saved_not_valid"] == ["other" if damage == "unknown folder" else "daily-20200101"] and told["removed"] == []


def test_a_saved_file_that_is_lost_while_its_removal_is_cut_off_is_told(tmp_path: pathlib.Path) -> None:
    _state, backups = _three_days(tmp_path)
    (backups / "daily-20200101").rename(backups / ".removing-daily-20200101")
    told = baseline.retain_backups(backups, "daily-", keep=2)
    assert told["saved"] == ["daily-20200101/logs/only.txt"] and told["status"] == "RETENTION_PLANNED"
    place = backups / "saved/daily-20200101"
    place.mkdir(parents=True)
    baseline._write_manifest(place, "daily-20200101", [baseline._listed(backups / ".removing-daily-20200101")["logs/only.txt"]])
    before = _tree(backups)
    told = baseline.retain_backups(backups, "daily-", keep=2, apply=True)
    assert told["status"] == "RETENTION_BLOCKED" and told["saved_not_valid"] == ["daily-20200101"] and _tree(backups) == before


def test_one_wrong_saved_file_keeps_every_older_backup(tmp_path: pathlib.Path) -> None:
    state, backups = _three_days(tmp_path)
    (state / "logs/only.txt").write_text("text of day 4", encoding="utf-8")
    baseline.create_backup(state, backups, "daily-20200104")
    wrong = backups / "saved/daily-20200102/logs/only.txt"
    wrong.parent.mkdir(parents=True)
    wrong.write_text("text of day 9", encoding="utf-8")
    before = _tree(backups)
    told = baseline.retain_backups(backups, "daily-", keep=2, apply=True)
    assert told["status"] == "RETENTION_BLOCKED" and told["saved_not_valid"] == ["daily-20200102"] and told["removed"] == [] and _tree(backups) == before
    with pytest.raises(baseline.BaselineError, match="RETENTION_BLOCKED"):
        baseline.backup_daily(state, backups, keep=2)
    assert {"daily-20200102", "daily-20200103", "daily-20200104"} <= {p.name for p in backups.iterdir()}


@pytest.mark.skipif(os.name != "posix", reason="symlinks need rights on Windows; the host is Linux")
@pytest.mark.parametrize("where", ["saved", "saved/daily-20200101", "saved/daily-20200101/logs", "saved/daily-20200101/logs/only.txt", "daily-20200103", "daily-20200102/logs/only.txt"])
def test_no_symlink_stands_for_a_kept_or_saved_file(tmp_path: pathlib.Path, where: str) -> None:
    """Even one that leads to the right bytes: what it names can go at any time."""
    _state, backups = _three_days(tmp_path)
    right = tmp_path / "elsewhere/daily-20200101/logs/only.txt"
    right.parent.mkdir(parents=True)
    right.write_text("text of day 1", encoding="utf-8")
    path = backups / where
    if where.startswith("saved"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to((tmp_path / "elsewhere").joinpath(*path.relative_to(backups).parts[1:]))
    else:
        path.rename(tmp_path / "moved")
        path.symlink_to(tmp_path / "moved")
    assert baseline.retain_backups(backups, "daily-", keep=2)["status"] == "RETENTION_BLOCKED"  # the plan tells it as well
    told = baseline.retain_backups(backups, "daily-", keep=2, apply=True)
    assert told["status"] == "RETENTION_BLOCKED" and told["removed"] == [] and (backups / "daily-20200101/logs/only.txt").read_text(encoding="utf-8") == "text of day 1"
    assert right.read_text(encoding="utf-8") == "text of day 1" and path.is_symlink()


def test_a_retention_that_is_cut_off_at_any_step_loses_nothing_and_is_ended_by_the_next(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Cut(BaseException):
        pass
    for step in range(20):
        _state, backups = _three_days(tmp_path / str(step))
        left = [step]

        def cut(real):
            def call(*args, **more):
                if not left[0]:
                    raise Cut
                left[0] -= 1
                return real(*args, **more)
            return call
        with monkeypatch.context() as power:
            for name in ("link", "rename", "unlink", "rmdir", "mkdir", "replace"):  # every change that the retention makes on the disk
                power.setattr(os, name, cut(getattr(os, name)))
            try:
                baseline.retain_backups(backups, "daily-", keep=2, apply=True)
                ended = True
            except Cut:
                ended = False
        only = [p for p in backups.rglob("only.txt") if p.read_text(encoding="utf-8") == "text of day 1"]
        assert only, step
        told = baseline.retain_backups(backups, "daily-", keep=2, apply=True)
        assert told["status"] == "RETENTION_APPLIED" and told["not_whole"] == [] and sorted(p.name for p in backups.iterdir()) == ["daily-20200102", "daily-20200103", "saved"]
        assert (backups / "saved/daily-20200101/logs/only.txt").read_text(encoding="utf-8") == "text of day 1"
        if ended:
            break
    assert ended and step > 5


def test_a_database_that_nobody_writes_keeps_its_exact_bytes_in_a_backup(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The receipts of the model answers seal such files by digest; a copy made by SQLite has the same rows and other bytes."""
    state, backups = tmp_path / "state", tmp_path / "backups"
    state.mkdir()
    still, busy, late = (state / f"{name}.sqlite3" for name in ("still", "busy", "late"))
    for path in (still, busy, late):
        with contextlib.closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("CREATE TABLE facts(value TEXT)")
            connection.execute("INSERT INTO facts VALUES('first')")
    rows = lambda path: [value for (value,) in sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True).execute("SELECT value FROM facts")]  # noqa: E731
    copy = shutil.copyfile

    def copyfile(source, target):
        out = copy(source, target)
        if pathlib.Path(source).name == "late.sqlite3":  # a service writes it right after its bytes were taken
            with contextlib.closing(sqlite3.connect(source)) as connection, connection:
                connection.execute("INSERT INTO facts VALUES('second')")
        return out
    monkeypatch.setattr(shutil, "copyfile", copyfile)
    with contextlib.closing(sqlite3.connect(busy)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("INSERT INTO facts VALUES('only in the log beside it')")
        writer.commit()
        assert pathlib.Path(f"{busy}-wal").exists()
        baseline.create_backup(state, backups, "one")
    assert baseline._standing(backups / "one") == {"still.sqlite3", "busy.sqlite3", "late.sqlite3"}  # an old log beside a newer copy would change it
    assert (backups / "one/still.sqlite3").read_bytes() == still.read_bytes()
    assert rows(backups / "one/busy.sqlite3") == ["first", "only in the log beside it"] and rows(backups / "one/late.sqlite3") == ["first", "second"]


def _half_written(path: pathlib.Path) -> sqlite3.Connection:
    """A change that has put a part of its pages into the file and is not committed."""
    with contextlib.closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE facts(value TEXT)")
        connection.executemany("INSERT INTO facts VALUES(?)", [("old" * 300,)] * 400)
    writer, before = sqlite3.connect(path), path.read_bytes()
    writer.execute("PRAGMA cache_size=2")
    writer.execute("UPDATE facts SET value=?", ("new" * 300,))
    assert path.read_bytes() != before and pathlib.Path(f"{path}-journal").stat().st_size
    return writer


def _facts(path: pathlib.Path) -> set[str]:
    with contextlib.closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as connection:
        return {value[:3] for (value,) in connection.execute("SELECT value FROM facts")}


def test_a_half_written_database_is_never_kept_as_a_good_copy(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The change begins after the first look and ends after both digests were taken."""
    state, writers = tmp_path / "state", []
    state.mkdir()
    copy, digest, look = shutil.copyfile, baseline._sha256, baseline._in_use

    def copyfile(source, target):
        if pathlib.Path(source).name == "facts.sqlite3" and not writers:
            writers.append(_half_written(pathlib.Path(source)))
        return copy(source, target)

    def sha256(path):
        out = digest(path)
        if writers and ".making-" in path.as_posix():
            writers[0].commit()
        return out

    def in_use(path):
        out = look(path)
        if writers and out:
            writers[0].commit()
        return out
    (state / "facts.sqlite3").touch()
    for name, value in (("_sha256", sha256), ("_in_use", in_use)):
        monkeypatch.setattr(baseline, name, value)
    monkeypatch.setattr(shutil, "copyfile", copyfile)
    baseline.create_backup(state, tmp_path / "backups", "one")
    writers[0].close()
    assert _facts(tmp_path / "backups/one/facts.sqlite3") == {"new"}


def test_a_journal_that_a_kill_left_does_not_stop_the_backup(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state, backups, work = tmp_path / "state", tmp_path / "backups", tmp_path / "work"
    state.mkdir()
    work.mkdir()
    writer = _half_written(work / "facts.sqlite3")
    for name in ("facts.sqlite3", "facts.sqlite3-journal"):  # what stands on the disk after a kill at this moment
        shutil.copyfile(work / name, state / name)
    writer.close()
    live = {path.name: path.read_bytes() for path in state.iterdir()}
    baseline.create_backup(state, backups, "one")
    assert baseline._standing(backups / "one") == {"facts.sqlite3"} and _facts(backups / "one/facts.sqlite3") == {"old"}
    assert {path.name: path.read_bytes() for path in state.iterdir()} == live  # the live state is only read
    assert baseline.restore_verify(backups / "one", tmp_path / "drills", "one")["status"] == "RESTORE_VERIFIED"
    # A service that heals its database in this very moment costs one attempt and not the backup of the day; a second failure does.
    real, tries, waits = baseline._copy_by_sqlite, [], []
    monkeypatch.setattr(baseline.time, "sleep", waits.append)

    def heals(source, target):
        tries.append(1)
        if len(tries) == 1:
            pathlib.Path(f"{target}-journal").write_bytes(b"half")
            with contextlib.closing(sqlite3.connect(source)) as service:  # the service starts again and plays the journal back
                service.execute("SELECT count(*) FROM facts").fetchone()
            raise OSError("the database changed during its copy")
        return real(source, target)
    monkeypatch.setattr(baseline, "_copy_by_sqlite", heals)
    baseline.create_backup(state, backups, "healed")
    assert (len(tries), waits) == (2, [baseline.AGAIN_SECONDS]) and baseline._standing(backups / "healed") == {"facts.sqlite3"} and _facts(backups / "healed/facts.sqlite3") == {"old"}
    for name in ("facts.sqlite3", "facts.sqlite3-journal"):
        (state / name).write_bytes(live[name])
    monkeypatch.setattr(baseline, "_copy_by_sqlite", lambda *_: (_ for _ in ()).throw(sqlite3.OperationalError("disk I/O error")))
    with pytest.raises(baseline.BaselineError, match="BACKUP_DATABASE_NOT_READABLE facts.sqlite3"):
        baseline.create_backup(state, backups, "two")
    assert sorted(p.name for p in backups.iterdir()) == ["healed", "one"]


def test_all_bytes_are_on_the_disk_before_a_manifest_stands_or_a_backup_goes(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Else a power cut could leave empty files under the name of a backup, and the unit would fail until a person has looked."""
    _state, backups = _three_days(tmp_path)
    seen: list[str] = []
    monkeypatch.setattr(os, "sync", lambda: seen.append("sync"), raising=False)
    for name in ("link", "replace", "rename"):
        monkeypatch.setattr(os, name, lambda *args, _real=getattr(os, name), _name=name: (seen.append(_name), _real(*args))[1])
    assert _day(tmp_path / "state", backups, 4)["removed"] == ["daily-20200101", "daily-20200102"]
    one_goes = ["link", "sync", "replace", "sync", "rename"]
    assert seen == ["sync", "replace", "rename", *one_goes, *one_goes]


def test_a_backup_that_a_kill_cut_off_never_has_the_name_of_one(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state, backups, _store = _daily_state(tmp_path)

    class Cut(BaseException):
        pass

    def cut(*_args):
        raise Cut
    with monkeypatch.context() as power:
        power.setattr(baseline, "_write_json", cut)
        with pytest.raises(Cut):
            baseline.backup_daily(state, backups, keep=2)
    assert [p.name[:14] for p in backups.iterdir() if p.is_dir()] == [".making-daily-"]
    with pytest.raises(baseline.BaselineError, match="BACKUP_ALREADY_EXISTS"):  # by hand nobody's unfinished work is taken over
        baseline.create_backup(state, backups, next(p.name for p in backups.iterdir() if p.is_dir()).removeprefix(".making-"))
    assert baseline.backup_daily(state, backups, keep=2)["backup"]["status"] == "BACKUP_COMPLETE"
    assert [p.name[:6] for p in backups.iterdir() if p.is_dir()] == ["daily-"]


def _create_backup_fixture(tmp_path: pathlib.Path) -> pathlib.Path:
    state = tmp_path / "state"
    state.mkdir(parents=True)
    with sqlite3.connect(state / "research.sqlite3") as connection:
        connection.execute("CREATE TABLE evidence (value TEXT)")
        connection.execute("INSERT INTO evidence VALUES ('bounded')")
    (state / "note.json").write_text("{}", encoding="utf-8")
    backups = tmp_path / "backups"
    backups.mkdir()
    baseline.create_backup(state, backups, "backup-1")
    return backups / "backup-1"


def test_restore_is_isolated_and_never_overwrites(tmp_path: pathlib.Path) -> None:
    backup = _create_backup_fixture(tmp_path)
    restore_root = tmp_path / "restore_drills"
    restore_root.mkdir()
    active = tmp_path / "active.txt"
    active.write_text("unchanged", encoding="utf-8")
    result = baseline.restore_verify(backup, restore_root, "drill-1")
    assert result["status"] == "RESTORE_VERIFIED"
    assert active.read_text(encoding="utf-8") == "unchanged"
    with pytest.raises(baseline.BaselineError, match="RESTORE_TARGET_EXISTS"):
        baseline.restore_verify(backup, restore_root, "drill-1")


def test_restore_detects_tamper_and_sqlite_corruption(tmp_path: pathlib.Path) -> None:
    backup = _create_backup_fixture(tmp_path)
    restore_root = tmp_path / "restore_drills"
    restore_root.mkdir()
    (backup / "note.json").write_text("tampered", encoding="utf-8")
    with pytest.raises(baseline.BaselineError, match="BACKUP_TAMPERED"):
        baseline.restore_verify(backup, restore_root, "tamper")

    clean = _create_backup_fixture(tmp_path / "corrupt-case")
    database = clean / "research.sqlite3"
    database.write_bytes(b"not a sqlite database")
    manifest_path = clean / baseline.BACKUP_MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = next(item for item in manifest["files"] if item["sqlite"])
    entry["size"] = database.stat().st_size
    entry["sha256"] = hashlib.sha256(database.read_bytes()).hexdigest()
    payload = {key: manifest[key] for key in ("schema_id", "schema_version", "backup_id", "files")}
    manifest["backup_manifest_sha256"] = _manifest_hash(payload)
    manifest_path.write_bytes(baseline._canonical_bytes(manifest) + b"\n")
    with pytest.raises(baseline.BaselineError, match="SQLITE_INTEGRITY_FAILED"):
        baseline.restore_verify(clean, restore_root, "corrupt")


def _successful_smoke() -> dict[str, object]:
    return {
        "status": "STOPPED",
        "stop_reason": "DURATION_EXPIRED",
        "error_codes": [],
        "raw_count": 2,
        "normalized_count": 2,
        "store_bytes": 128,
    }


def _complete_telemetry(**overrides: float) -> dict[str, float]:
    result = {
        "memory_utilization_percent": 20.0,
        "cpu_utilization_percent": 20.0,
        "disk_utilization_percent": 20.0,
        "io_wait_percent": 1.0,
    }
    result.update(overrides)
    return result


def test_smoke_requires_duration_expiry_and_positive_actual_evidence() -> None:
    passed = baseline.evaluate_research_smoke(_successful_smoke(), [_complete_telemetry()])
    assert passed["smoke_disposition"] == "PUBLIC_RESEARCH_SMOKE_PASS"
    assert passed["capacity_disposition"] == "C8G_RESEARCH_BASELINE_SUFFICIENT"

    for stop_reason in (
        "NETWORK_CALL_LIMIT",
        "RECONNECT_LIMIT",
        "QUEUE_LIMIT",
        "STORE_LIMIT",
        "CALLER_STOP",
    ):
        receipt = {**_successful_smoke(), "stop_reason": stop_reason}
        result = baseline.evaluate_research_smoke(receipt, [_complete_telemetry()])
        assert result["smoke_disposition"] == "BASELINE_INCONCLUSIVE"
        assert result["capacity_disposition"] == "BASELINE_INCONCLUSIVE"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("raw_count", 0),
        ("normalized_count", 0),
        ("store_bytes", 0),
        ("raw_count", "1"),
        ("normalized_count", None),
        ("store_bytes", 1.5),
        ("error_codes", ["SOURCE_UNAVAILABLE"]),
    ],
)
def test_smoke_rejects_zero_missing_or_malformed_actual_evidence(field: str, value: object) -> None:
    receipt = {**_successful_smoke(), field: value}
    result = baseline.evaluate_research_smoke(receipt, [_complete_telemetry()])
    assert result["smoke_disposition"] == "BASELINE_INCONCLUSIVE"
    assert result["capacity_disposition"] == "BASELINE_INCONCLUSIVE"

    missing = _successful_smoke()
    missing.pop(field)
    assert baseline.evaluate_research_smoke(missing, [_complete_telemetry()])[
        "smoke_disposition"
    ] == "BASELINE_INCONCLUSIVE"


def test_failed_smoke_and_incomplete_telemetry_are_inconclusive() -> None:
    failed = {**_successful_smoke(), "status": "FAILED"}
    assert baseline.evaluate_research_smoke(failed, [_complete_telemetry()])[
        "capacity_disposition"
    ] == "BASELINE_INCONCLUSIVE"
    for telemetry in ([], [{"memory_utilization_percent": 20}], [_complete_telemetry(cpu_utilization_percent=float("nan"))]):
        result = baseline.evaluate_research_smoke(_successful_smoke(), telemetry)
        assert result["capacity_disposition"] == "BASELINE_INCONCLUSIVE"


def test_capacity_evaluator_has_only_closed_dispositions() -> None:
    cases = [
        ({}, [], "BASELINE_INCONCLUSIVE"),
        (_successful_smoke(), [_complete_telemetry(memory_utilization_percent=90)], "UPGRADE_ELIGIBLE:MEMORY"),
        (_successful_smoke(), [_complete_telemetry(cpu_utilization_percent=90)], "UPGRADE_ELIGIBLE:CPU"),
        (_successful_smoke(), [_complete_telemetry(disk_utilization_percent=90)], "UPGRADE_ELIGIBLE:DISK"),
        (_successful_smoke(), [_complete_telemetry(io_wait_percent=20)], "UPGRADE_ELIGIBLE:IO"),
        (_successful_smoke(), [_complete_telemetry()], "C8G_RESEARCH_BASELINE_SUFFICIENT"),
    ]
    for smoke, telemetry, expected in cases:
        result = baseline.evaluate_research_smoke(smoke, telemetry)
        assert result["capacity_disposition"] == expected
        assert result["capacity_disposition"] in baseline.CAPACITY_DISPOSITIONS


def _unit(name: str) -> str:
    return (ROOT / "tools" / "deployment" / "systemd" / name).read_text(encoding="utf-8")


def test_research_slice_has_exact_controls() -> None:
    text = _unit("polymarket-research.slice")
    for value in ("CPUWeight=25", "CPUQuota=400%", "MemoryHigh=6G", "MemoryMax=8G", "IOWeight=25"):
        assert value in text


def test_critical_slice_has_exact_controls() -> None:
    text = _unit("polymarket-critical.slice")
    for value in ("CPUWeight=100", "MemoryLow=2G", "IOWeight=100"):
        assert value in text


def test_telemetry_timer_is_exactly_one_minute_and_persistent() -> None:
    text = _unit("polymarket-host-telemetry.timer")
    assert "OnBootSec=60s" in text
    assert "OnUnitActiveSec=60s" in text
    assert "Persistent=true" in text
    assert "OnUnitActiveSec=1s" not in text


def test_research_target_contains_only_baseline_telemetry() -> None:
    text = _unit("polymarket-research.target")
    dependency_lines = [line for line in text.splitlines() if line.startswith(("Wants=", "Requires="))]
    assert dependency_lines == ["Wants=polymarket-host-telemetry.timer"]
    lowered = "\n".join(dependency_lines).lower()
    for forbidden in ("market-truth", "hermes", "alpha", "paper", "execution", "trading"):
        assert forbidden not in lowered


def test_bootstrap_shell_contract_is_strict() -> None:
    path = ROOT / "tools" / "deployment" / "bootstrap_ubuntu_24_04.sh"
    text = path.read_text(encoding="utf-8")
    assert "set -Eeuo pipefail" in text
    assert all(argument in text for argument in ("--release-dir", "--expected-sha", "--ssh-port"))
    bash = shutil.which("bash")
    git_bash = pathlib.Path(r"C:\Program Files\Git\bin\bash.exe")
    if os.name == "nt" and git_bash.is_file():
        bash = str(git_bash)
    if bash is not None:
        result = subprocess.run(
            [bash, "-n", str(path)], capture_output=True, text=True
        )
        if "execvpe(/bin/bash) failed" in result.stderr:
            pytest.skip("the Windows WSL bash shim has no installed distribution")
        assert result.returncode == 0, result.stderr


def test_firewall_requires_explicit_ssh_port_before_enable() -> None:
    text = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    assert "((ssh_port >= 1 && ssh_port <= 65535))" in text
    assert "ufw --dry-run allow" in text
    assert text.index('ufw allow "${ssh_port}/tcp"') < text.index("ufw --force enable")


def test_firewall_verifier_accepts_clean_exact_and_ipv6_equivalent_rules() -> None:
    assert baseline.verify_ufw_ssh_only("Status: inactive\n", 2222, allow_empty=True)[
        "allow_count"
    ] == 0
    active = "Status: active\n2222/tcp ALLOW IN Anywhere\n2222/tcp (v6) ALLOW IN Anywhere (v6)\n"
    assert baseline.verify_ufw_ssh_only(active, 2222, allow_empty=False)["allow_count"] == 2
    configured = "Added user rules:\nufw allow 2222/tcp\n"
    assert baseline.verify_ufw_ssh_only(configured, 2222, allow_empty=True)["allow_count"] == 1


def test_firewall_verifier_accepts_exact_ssh_limit_rule() -> None:
    status = "Status: active\n2222/tcp LIMIT IN Anywhere\n2222/tcp (v6) LIMIT IN Anywhere (v6)\n"
    assert baseline.verify_ufw_ssh_only(status, 2222, allow_empty=False)["allow_count"] == 2
    configured = "Added user rules:\nufw limit 2222/tcp\n"
    assert baseline.verify_ufw_ssh_only(configured, 2222, allow_empty=True)["allow_count"] == 1


@pytest.mark.parametrize(
    "conflict",
    [
        "80/tcp ALLOW IN Anywhere",
        "53/udp ALLOW IN Anywhere",
        "80/tcp LIMIT IN Anywhere",
        "53/udp LIMIT IN Anywhere",
        "Anywhere LIMIT FWD Anywhere",
        "ufw route limit 80/tcp",
    ],
)
def test_firewall_verifier_rejects_any_other_inbound_allow(conflict: str) -> None:
    status = f"Status: active\n2222/tcp ALLOW IN Anywhere\n{conflict}\n"
    with pytest.raises(baseline.BaselineError, match="FIREWALL_NOT_SSH_ONLY"):
        baseline.verify_ufw_ssh_only(status, 2222, allow_empty=False)


def test_firewall_success_requires_effective_exact_rule() -> None:
    with pytest.raises(baseline.BaselineError, match="FIREWALL_NOT_SSH_ONLY"):
        baseline.verify_ufw_ssh_only("Status: active\n", 2222, allow_empty=False)


def test_bootstrap_installs_base_project_without_cockpit_extra() -> None:
    text = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    assert '--disable-pip-version-check "$install_source_dir"' in text
    assert '--disable-pip-version-check "$target_release"' not in text
    assert "[cockpit]" not in text
    assert "fastapi" not in text.lower()
    assert "uvicorn" not in text.lower()
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    base_dependencies = metadata["project"]["dependencies"]
    assert any(item.startswith("polymarket-client==") for item in base_dependencies)
    assert any(item.startswith("websockets==") for item in base_dependencies)


def test_bootstrap_repairs_partial_venv_without_reinstalling_complete_environment() -> None:
    text = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    create_guard = "if [[ ! -x $target_release/.venv/bin/python ]]; then"
    metadata_probe = 'metadata.version("polymarket-strategy-lab")'
    install_command = 'install_package_from_disposable_source "$release_dir" "$target_release"'
    dependency_check = 'run_or_fail PACKAGE_CHECK_FAILED "$target_release/.venv/bin/python" -m pip check'
    assert create_guard in text
    assert metadata_probe in text
    # The activation helper block also probes metadata (as the runtime user); order the main body.
    text = text[text.index("# END_RELEASE_ACTIVATION_INSTALL") :]
    assert text.index(create_guard) < text.index("python3 -m venv") < text.index(metadata_probe)
    assert text.index(metadata_probe) < text.index(install_command) < text.index(dependency_check)
    metadata_block = text[text.index("if ! \"$target_release/.venv/bin/python\" -c") :]
    assert metadata_block.index(install_command) < metadata_block.index("\nfi\n")
    assert ">/dev/null 2>&1; then" in metadata_block
    assert "[cockpit]" not in install_command


def test_bootstrap_broken_environment_cannot_bypass_closed_dependency_check() -> None:
    text = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    dependency_check = 'run_or_fail PACKAGE_CHECK_FAILED "$target_release/.venv/bin/python" -m pip check'
    success = "BOOTSTRAP_COMPLETE"
    assert dependency_check in text
    assert text.index(dependency_check) < text.index(success)
    assert '"$@" >/dev/null 2>&1 || fail "$error_code"' in text


def test_bootstrap_routes_operational_failures_to_sanitized_codes() -> None:
    text = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    assert '"$@" >/dev/null 2>&1 || fail "$error_code"' in text
    assert '"$@" >"$output_path" 2>/dev/null || fail "$error_code"' in text
    assert "trap 'fail UNEXPECTED_OPERATION_FAILED' ERR" in text
    for code in (
        "RELEASE_VERIFY_FAILED",
        "HOST_SETUP_FAILED",
        "PYTHON_ENV_SETUP_FAILED",
        "PACKAGE_INSTALL_FAILED",
        "PACKAGE_CHECK_FAILED",
        "SYSTEMD_INSTALL_FAILED",
        "SYSTEMD_VERIFY_FAILED",
        "FIREWALL_APPLY_FAILED",
        "SERVICE_ACTIVATION_FAILED",
        "HOST_MANIFEST_FAILED",
    ):
        assert code in text


def test_corrected_contract_prompt_and_spec_are_consistent() -> None:
    paths = (
        ROOT / "docs/research_platform_runtime_baseline_contract.md",
        ROOT / "docs/wp_specs/S10-DEPLOY-01/wp_prompt.txt",
        ROOT / "docs/wp_specs/S10-DEPLOY-01/wp_spec.json",
    )
    combined = " ".join(path.read_text(encoding="utf-8") for path in paths)
    for truth in (
        "DURATION_EXPIRED",
        "raw_count",
        "normalized_count",
        "store_bytes",
        "interval",
        "SSH-only",
        "base project",
        "cockpit extra",
        "sanitized",
        "LIMIT",
        "partial venv",
    ):
        assert truth.lower() in combined.lower()


def test_bootstrap_never_modifies_sshd_or_reads_secrets() -> None:
    text = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8").lower()
    assert "sshd_config" not in text
    assert "printenv" not in text
    assert "${api" not in text
    assert "${secret" not in text
    assert "${token" not in text


def test_deployment_has_no_container_or_second_host_mechanism() -> None:
    files = [
        ROOT / "tools/deployment/README.md",
        ROOT / "tools/deployment/runtime_baseline.py",
        ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh",
    ]
    combined = "\n".join(path.read_text(encoding="utf-8").lower() for path in files)
    for forbidden in ("docker compose", "dockerfile", "kubectl", "kubernetes manifest", "second vps"):
        assert forbidden not in combined


# ---------------------------------------------------------------------------
# S10-DEPLOY-EXEC-01 execution-host substrate (repository mechanism only; no
# test here claims a real host restart, reboot or capacity observation happened)
# ---------------------------------------------------------------------------

MACHINE_ID = "0123456789abcdef0123456789abcdef"
OTHER_MACHINE_ID = "fedcba9876543210fedcba9876543210"
BOOT_ID = "8f1c2d3e-4a5b-4c6d-8e7f-90a1b2c3d4e5"
OTHER_BOOT_ID = "1b2c3d4e-5f60-4718-a9b0-c1d2e3f4a5b6"
PROBE_UNIT = "polymarket-execution-critical-probe.service"


def _write_bytes(path: pathlib.Path, data: bytes) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class _ExecutionHost:
    """Synthetic local fixture: one exact release, installed units and identity sources."""

    def __init__(self, tmp_path: pathlib.Path) -> None:
        repo, head = _repo(tmp_path / "source", {"a.txt": "alpha", "tools/x.py": "print(1)\n"})
        self.releases = tmp_path / "releases"
        baseline.build_release(repo, head, self.releases)
        self.head = head
        self.release = self.releases / head
        self.units = tmp_path / "units"
        self.units.mkdir()
        shutil.copyfile(ROOT / "tools/deployment/systemd" / PROBE_UNIT, self.units / PROBE_UNIT)
        self.machine = _write_bytes(tmp_path / "machine-id", (MACHINE_ID + "\n").encode())
        self.boot = _write_bytes(tmp_path / "boot_id", (BOOT_ID + "\n").encode())
        self.state = tmp_path / "state"
        for name in baseline.PERSISTENT_STATE_DIRS:
            (self.state / name).mkdir(parents=True)

    def bind(self) -> dict[str, object]:
        return baseline.build_execution_host_binding(
            active_release=self.release,
            expected_sha=self.head,
            unit_dir=self.units,
            releases_root=self.releases,
            machine_id_path=self.machine,
        )

    def current(self, binding: object, **overrides: object) -> dict[str, object]:
        arguments: dict[str, object] = {
            "binding": binding,
            "active_release": self.release,
            "expected_sha": self.head,
            "unit_dir": self.units,
            "releases_root": self.releases,
            "state_root": self.state,
            "machine_id_path": self.machine,
            "boot_id_path": self.boot,
        }
        arguments.update(overrides)
        return baseline.evaluate_execution_host_currentness(**arguments)  # type: ignore[arg-type]


def _host_commands(
    monkeypatch: pytest.MonkeyPatch,
    *,
    ntp: str = "yes",
    ufw: str = "Status: active\n2222/tcp ALLOW IN Anywhere\n",
) -> None:
    real_run = _REAL_RUN

    def fake_run(command: list[str], cwd: pathlib.Path | None = None) -> str:
        if command[:2] == ["systemctl", "is-active"]:
            return "active"
        if command[0] == "timedatectl":
            return ntp
        if command[:2] == ["ufw", "status"]:
            return ufw
        return real_run(command, cwd=cwd)

    monkeypatch.setattr(baseline, "_run", fake_run)


_REAL_RUN = baseline._run


def test_host_instance_id_is_domain_separated_and_never_emits_raw_machine_id(tmp_path: pathlib.Path) -> None:
    first = baseline.derive_host_instance_id(MACHINE_ID.encode())
    assert first == baseline.derive_host_instance_id(f"  {MACHINE_ID}\n".encode())
    assert first == "pmhost-v1:" + hashlib.sha256(
        b"polymarket-execution-host-v1\0" + MACHINE_ID.encode()
    ).hexdigest()
    assert first != "pmhost-v1:" + hashlib.sha256(MACHINE_ID.encode()).hexdigest()
    assert baseline.derive_host_instance_id(OTHER_MACHINE_ID.encode()) != first
    assert MACHINE_ID not in first
    host = _ExecutionHost(tmp_path)
    assert MACHINE_ID not in json.dumps(host.bind())
    for malformed in (
        b"",
        b"   \n",
        MACHINE_ID.upper().encode(),
        MACHINE_ID[:-1].encode(),
        (MACHINE_ID[:-1] + "g").encode(),
        b"uninitialized",
        b"0123456789abcdef 0123456789abcdef",
    ):
        with pytest.raises(baseline.BaselineError) as error:
            baseline.derive_host_instance_id(malformed)
        assert str(error.value) == "HOST_IDENTITY_INVALID"
    with pytest.raises(baseline.BaselineError, match="HOST_IDENTITY_INVALID"):
        baseline.derive_host_instance_id(MACHINE_ID)  # type: ignore[arg-type]
    with pytest.raises(baseline.BaselineError, match="HOST_IDENTITY_INVALID"):
        baseline.read_host_instance_id(tmp_path / "missing-machine-id")


def test_boot_instance_id_changes_while_host_id_stays_stable(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    boot = baseline.derive_boot_instance_id(BOOT_ID.encode())
    assert boot == baseline.derive_boot_instance_id(f"{BOOT_ID}\n".encode())
    assert boot == "pmboot-v1:" + hashlib.sha256(b"polymarket-execution-boot-v1\0" + BOOT_ID.encode()).hexdigest()
    assert boot.split(":", 1)[1] != hashlib.sha256(b"polymarket-execution-host-v1\0" + BOOT_ID.encode()).hexdigest()
    assert baseline.derive_boot_instance_id(OTHER_BOOT_ID.encode()) != boot
    assert BOOT_ID not in boot
    for malformed in (
        b"",
        BOOT_ID.upper().encode(),
        BOOT_ID.replace("-", "").encode(),
        f"{{{BOOT_ID}}}".encode(),
        BOOT_ID[:-1].encode(),
        b"not-a-uuid",
    ):
        with pytest.raises(baseline.BaselineError) as error:
            baseline.derive_boot_instance_id(malformed)
        assert str(error.value) == "BOOT_IDENTITY_INVALID"
    # Simulated reboot of the same host: only the kernel boot id source changes.
    _host_commands(monkeypatch)
    host = _ExecutionHost(tmp_path)
    binding = host.bind()
    before = host.current(binding)
    host.boot.write_bytes((OTHER_BOOT_ID + "\n").encode())
    after = host.current(binding)
    assert before["host_instance_id"] == after["host_instance_id"] == binding["host_instance_id"]
    assert before["boot_instance_id"] != after["boot_instance_id"]
    encoded = json.dumps([before, after])
    assert BOOT_ID not in encoded and OTHER_BOOT_ID not in encoded and MACHINE_ID not in encoded


def test_execution_host_binding_is_canonical_atomic_and_timestamp_free(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = _ExecutionHost(tmp_path)
    monkeypatch.setattr(baseline, "RELEASES_ROOT", host.releases)
    monkeypatch.setattr(baseline, "MACHINE_ID_PATH", host.machine)
    output = tmp_path / "etc" / "EXECUTION_HOST_BINDING.json"
    command = [
        "execution-host-bind", "--active-release", str(host.release), "--expected-sha", host.head,
        "--unit-dir", str(host.units), "--output",
    ]
    assert baseline.main([*command, str(output)]) == 0
    binding = json.loads(output.read_text(encoding="utf-8"))
    assert output.read_bytes() == baseline._canonical_bytes(binding) + b"\n"
    assert set(binding) == {
        "schema_id", "schema_version", "host_instance_id", "bound_release_sha",
        "release_manifest_sha256", "critical_probe_unit_sha256",
    }
    assert binding["schema_id"] == "polymarket-execution-host-binding"
    assert binding["bound_release_sha"] == host.head
    assert not any("time" in key for key in binding)
    assert str(tmp_path) not in output.read_text(encoding="utf-8")
    assert not list(output.parent.glob(".EXECUTION_HOST_BINDING.json.*"))
    if os.name != "nt":
        assert output.stat().st_mode & 0o777 == 0o644
    assert binding == host.bind()
    # A tampered release is rejected before any binding is written.
    (host.release / "a.txt").write_text("changed", encoding="utf-8")
    second = tmp_path / "etc" / "SECOND.json"
    assert baseline.main([*command, str(second)]) == 1
    assert not second.exists()


def test_execution_host_currentness_rejects_host_and_release_binding_mismatch(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = _ExecutionHost(tmp_path)
    _host_commands(monkeypatch)
    binding = host.bind()
    result = host.current(binding)
    assert result["status"] == "EXECUTION_HOST_CURRENT"
    assert result["active_release_sha"] == result["bound_release_sha"] == host.head
    other_host = {**binding, "host_instance_id": baseline.derive_host_instance_id(OTHER_MACHINE_ID.encode())}
    with pytest.raises(baseline.BaselineError, match="HOST_BINDING_MISMATCH"):
        host.current(other_host)
    with pytest.raises(baseline.BaselineError, match="RELEASE_BINDING_MISMATCH"):
        host.current({**binding, "bound_release_sha": "f" * 40})
    with pytest.raises(baseline.BaselineError, match="RELEASE_MANIFEST_MISMATCH"):
        host.current({**binding, "release_manifest_sha256": "0" * 64})
    for invalid in (
        None,
        {},
        {**binding, "extra": 1},
        {**binding, "schema_id": "other"},
        {**binding, "host_instance_id": MACHINE_ID},
        {**binding, "bound_release_sha": "F" * 40},
    ):
        with pytest.raises(baseline.BaselineError, match="BINDING_INVALID"):
            host.current(invalid)
    # The active path resolves to a different root than releases/<expected sha>.
    elsewhere = tmp_path / "elsewhere"
    shutil.copytree(host.release, elsewhere)
    with pytest.raises(baseline.BaselineError, match="CURRENT_RELEASE_MISMATCH"):
        host.current(binding, active_release=elsewhere)
    current_link = tmp_path / "current"
    try:
        current_link.symlink_to(elsewhere, target_is_directory=True)
    except OSError:
        pass
    else:
        with pytest.raises(baseline.BaselineError, match="CURRENT_RELEASE_MISMATCH"):
            host.current(binding, active_release=current_link)
    # A release root named for another SHA whose manifest records a different repo SHA.
    wrong_sha = "e" * 40
    shutil.copytree(host.release, host.releases / wrong_sha)
    with pytest.raises(baseline.BaselineError, match="ACTIVE_RELEASE_MISMATCH"):
        host.current(
            {**binding, "bound_release_sha": wrong_sha},
            active_release=host.releases / wrong_sha,
            expected_sha=wrong_sha,
        )
    (host.release / "a.txt").write_text("tampered", encoding="utf-8")
    with pytest.raises(baseline.BaselineError, match="RELEASE_FILE_TAMPERED"):
        host.current(binding)


def test_execution_host_currentness_rejects_missing_or_tampered_critical_unit(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = _ExecutionHost(tmp_path)
    _host_commands(monkeypatch)
    binding = host.bind()
    assert PROBE_UNIT in baseline._unit_hashes(host.units)
    unit = host.units / PROBE_UNIT
    unit.write_text(unit.read_text(encoding="utf-8") + "Nice=5\n", encoding="utf-8")
    with pytest.raises(baseline.BaselineError, match="CRITICAL_PROBE_UNIT_MISMATCH"):
        host.current(binding)
    unit.unlink()
    with pytest.raises(baseline.BaselineError, match="CRITICAL_PROBE_UNIT_MISSING"):
        host.current(binding)
    with pytest.raises(baseline.BaselineError, match="CRITICAL_PROBE_UNIT_MISSING"):
        host.bind()
    try:
        unit.symlink_to(ROOT / "tools/deployment/systemd" / PROBE_UNIT)
    except OSError:
        return
    with pytest.raises(baseline.BaselineError, match="CRITICAL_PROBE_UNIT_MISSING"):
        host.current(binding)
    assert PROBE_UNIT not in baseline._unit_hashes(host.units)


def test_execution_host_currentness_strict_requires_ntp_and_ssh_only_firewall(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = _ExecutionHost(tmp_path)
    binding = host.bind()
    _host_commands(monkeypatch)
    strict = host.current(binding, strict=True, ssh_port=2222)
    assert strict["verification_mode"] == "strict"
    assert (strict["ntp_state"], strict["firewall_state"], strict["persistent_state"]) == (
        "synchronized", "ssh_only_inbound", "present")
    assert set(strict) == {
        "schema_id", "schema_version", "status", "verification_mode", "host_instance_id", "boot_instance_id",
        "bound_release_sha", "active_release_sha", "release_manifest_sha256", "critical_probe_unit_sha256",
        "critical_probe_state", "telemetry_timer_state", "research_target_state", "ntp_state",
        "firewall_state", "persistent_state",
    }
    encoded = re.sub("[0-9a-f]{64}", "", json.dumps(strict))  # a digest may hold the digits of the port by chance
    for raw in (MACHINE_ID, BOOT_ID, str(tmp_path), "2222"):
        assert raw not in encoded
    with pytest.raises(baseline.BaselineError, match="STRICT_SSH_PORT_REQUIRED"):
        host.current(binding, strict=True)
    _host_commands(monkeypatch, ntp="no")
    assert host.current(binding)["ntp_state"] == "not_synchronized"
    with pytest.raises(baseline.BaselineError, match="HOST_NTP_NOT_SYNCHRONIZED"):
        host.current(binding, strict=True, ssh_port=2222)
    for ufw in (
        "Status: active\n2222/tcp ALLOW IN Anywhere\n80/tcp ALLOW IN Anywhere\n",
        "Status: inactive\n",
        "Status: active\n",
    ):
        _host_commands(monkeypatch, ufw=ufw)
        with pytest.raises(baseline.BaselineError, match="HOST_FIREWALL_NOT_SSH_ONLY"):
            host.current(binding, strict=True, ssh_port=2222)
    _host_commands(monkeypatch)
    shutil.rmtree(host.state / "execution_host")
    with pytest.raises(baseline.BaselineError, match="PERSISTENT_STATE_MISSING"):
        host.current(binding, strict=True, ssh_port=2222)


class _FakeClock:
    def __init__(self, start: int) -> None:
        self.now = start

    def clock(self) -> int:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += round(seconds * 1_000_000_000)


def _run_probe(
    host: _ExecutionHost,
    tmp_path: pathlib.Path,
    *,
    start: int = 5_000_000_000,
    duration: int | None = 60,
    samples: str | None = "samples.jsonl",
    **extra: object,
) -> dict[str, object]:
    clock = _FakeClock(start)
    return baseline.run_critical_probe(
        active_release=host.release,
        heartbeat_output=host.state / "execution_host" / "critical_probe_heartbeat.json",
        samples_output=None if samples is None else tmp_path / samples,
        duration_seconds=duration,
        boot_id_path=host.boot,
        clock=clock.clock,
        sleeper=clock.sleep,
        **extra,  # type: ignore[arg-type]
    )


def test_finite_critical_probe_produces_contiguous_monotonic_sanitized_samples(tmp_path: pathlib.Path) -> None:
    host = _ExecutionHost(tmp_path)
    result = _run_probe(host, tmp_path)
    assert result["status"] == "CRITICAL_PROBE_STOPPED" and result["sample_count"] == 240
    lines = (tmp_path / "samples.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    assert [row["sequence"] for row in rows] == list(range(1, 241))
    assert all(later["monotonic_ns"] > earlier["monotonic_ns"] for earlier, later in zip(rows, rows[1:]))
    assert {row["interval_ms"] for row in rows} == {250.0}
    heartbeat_path = host.state / "execution_host" / "critical_probe_heartbeat.json"
    heartbeat = json.loads(heartbeat_path.read_text(encoding="utf-8"))
    keys = {"schema_id", "schema_version", "release_sha", "process_instance_id", "sequence", "monotonic_ns", "interval_ms"}
    assert set(heartbeat) == set(rows[0]) == keys
    assert heartbeat["schema_id"] == "polymarket-execution-critical-probe-heartbeat"
    assert rows[0]["schema_id"] == "polymarket-execution-critical-probe-sample"
    assert heartbeat["sequence"] == 240 and heartbeat["release_sha"] == host.head
    remaining = sorted(path.name for path in heartbeat_path.parent.iterdir())
    assert remaining == ["critical_probe_heartbeat.json", "critical_probe_heartbeat.json.lock"]
    assert BOOT_ID not in heartbeat_path.read_text(encoding="utf-8")
    coexistence = baseline.evaluate_execution_host_coexistence(
        rows, rows, _telemetry_rows(), _successful_smoke(), expected_release_sha=host.head
    )
    assert coexistence["evidence_failure"] is None
    for kwargs, code in (
        ({"period_ms": 100}, "PROBE_PERIOD_INVALID"),
        ({"duration": 0}, "PROBE_DURATION_INVALID"),
        ({"duration": 601}, "PROBE_DURATION_INVALID"),
        ({"duration": None}, "PROBE_SAMPLES_REQUIRE_DURATION"),
        ({}, "PROBE_OUTPUT_EXISTS"),
    ):
        with pytest.raises(baseline.BaselineError, match=code):
            _run_probe(host, tmp_path, **kwargs)  # type: ignore[arg-type]


def test_critical_probe_process_instance_id_changes_per_process_start(tmp_path: pathlib.Path) -> None:
    host = _ExecutionHost(tmp_path)
    boot = baseline.derive_boot_instance_id(BOOT_ID.encode())
    other_boot = baseline.derive_boot_instance_id(OTHER_BOOT_ID.encode())
    first = baseline.derive_process_instance_id(boot, 10, host.head)
    assert first == baseline.derive_process_instance_id(boot, 10, host.head)
    assert first != baseline.derive_process_instance_id(boot, 11, host.head)
    assert first != baseline.derive_process_instance_id(other_boot, 10, host.head)
    assert first != baseline.derive_process_instance_id(boot, 10, "f" * 40)
    assert first.startswith("pmproc-v1:") and BOOT_ID not in first
    for bad in ((BOOT_ID, 10, host.head), (boot, -1, host.head), (boot, True, host.head), (boot, 10, "short")):
        with pytest.raises(baseline.BaselineError, match="PROCESS_IDENTITY_INVALID"):
            baseline.derive_process_instance_id(*bad)  # type: ignore[arg-type]
    one = _run_probe(host, tmp_path, start=1_000_000_000, duration=None, samples=None, should_stop=lambda: True)
    two = _run_probe(host, tmp_path, start=2_000_000_000, duration=None, samples=None, should_stop=lambda: True)
    assert one["process_instance_id"] != two["process_instance_id"]
    heartbeat_path = host.state / "execution_host" / "critical_probe_heartbeat.json"
    heartbeat = json.loads(heartbeat_path.read_text(encoding="utf-8"))
    assert heartbeat["process_instance_id"] == two["process_instance_id"]
    assert "pid" not in heartbeat and "boot_id" not in heartbeat


def test_critical_probe_rejects_duplicate_writer(tmp_path: pathlib.Path) -> None:
    host = _ExecutionHost(tmp_path)
    heartbeat = host.state / "execution_host" / "critical_probe_heartbeat.json"
    holder = baseline._acquire_writer_lock(heartbeat.with_name(heartbeat.name + ".lock"))
    try:
        with pytest.raises(baseline.BaselineError, match="PROBE_WRITER_ACTIVE"):
            _run_probe(host, tmp_path, duration=None, samples=None, should_stop=lambda: True)
        assert not heartbeat.exists()
    finally:
        holder.close()
    # Once the previous writer is gone (lock released by the kernel), a recovered writer proceeds.
    recovered = _run_probe(host, tmp_path, duration=None, samples=None, should_stop=lambda: True)
    assert recovered["sample_count"] == 1


def test_critical_probe_has_no_network_credential_or_trading_surface(tmp_path: pathlib.Path) -> None:
    source = inspect.getsource(baseline.run_critical_probe) + inspect.getsource(baseline._acquire_writer_lock)
    lowered = source.lower()
    for forbidden in (
        "environ", "getenv", "socket", "urlopen", "http", "wallet", "credential", "order", "account",
        "execution_gateway", "subprocess", "_run(",
    ):
        assert forbidden not in lowered, forbidden
    module = ast.parse((ROOT / "tools/deployment/runtime_baseline.py").read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported <= {
        "__future__", "argparse", "hashlib", "json", "math", "os", "pathlib", "platform", "re", "shutil",
        "sqlite3", "subprocess", "sys", "tempfile", "time", "datetime", "fractions", "typing", "fcntl", "msvcrt", "gzip", "zlib",
    }
    unit = (ROOT / "tools/deployment/systemd" / PROBE_UNIT).read_text(encoding="utf-8")
    assert "PrivateNetwork=true" in unit and "RestrictAddressFamilies=AF_UNIX" in unit
    for forbidden in (
        "environment", "loadcredential", "setcredential", "secret", "token", "wallet", "order",
        "account", "trading", "http", "network-online", "wants=network",
    ):
        assert forbidden not in unit.lower(), forbidden
    host = _ExecutionHost(tmp_path)
    _run_probe(host, tmp_path, duration=1, samples="one.jsonl")
    written = {path.name for path in (host.state / "execution_host").iterdir()}
    assert written == {"critical_probe_heartbeat.json", "critical_probe_heartbeat.json.lock"}
    assert (tmp_path / "one.jsonl").is_file()


def _unit_lines(name: str) -> list[str]:
    return [line.strip() for line in _unit(name).splitlines() if line.strip()]


def test_critical_probe_unit_runs_in_critical_slice_with_restart_policy() -> None:
    lines = _unit_lines(PROBE_UNIT)
    for directive in (
        "User=polymarket", "Group=polymarket", "Slice=polymarket-critical.slice", "Restart=on-failure",
        "RestartSec=1s", "Type=simple", "NoNewPrivileges=true", "ProtectSystem=strict", "ProtectHome=true",
        "PrivateTmp=true",
    ):
        assert directive in lines, directive
    assert sum(line.startswith("Slice=") for line in lines) == 1
    assert sum(line.startswith("Restart=") for line in lines) == 1
    exec_start = next(line for line in lines if line.startswith("ExecStart="))
    assert exec_start.startswith(
        "ExecStart=/opt/polymarket/current/.venv/bin/python "
        "/opt/polymarket/current/tools/deployment/runtime_baseline.py critical-probe "
    )
    assert "--period-ms 250" in exec_start and "--duration-seconds" not in exec_start
    assert "--heartbeat-output /var/lib/polymarket/execution_host/critical_probe_heartbeat.json" in exec_start
    # The reused critical slice reservation is unchanged.
    assert _unit_lines("polymarket-critical.slice")[-3:] == ["CPUWeight=100", "MemoryLow=2G", "IOWeight=100"]


def test_execution_host_layout_is_reboot_safe() -> None:
    lines = _unit_lines(PROBE_UNIT)
    assert lines[lines.index("[Install]") + 1] == "WantedBy=multi-user.target"
    assert "After=local-fs.target" in lines
    assert "ReadWritePaths=/var/lib/polymarket/execution_host" in lines
    assert any(line.startswith("StartLimitBurst=") for line in lines)
    exec_start = next(line for line in lines if line.startswith("ExecStart="))
    paths = [token for token in exec_start.split("=", 1)[1].split() if token.startswith("/")]
    assert paths and all(
        path == "/opt/polymarket/current"
        or path.startswith(("/opt/polymarket/current/", "/var/lib/polymarket/execution_host/"))
        for path in paths
    )
    text = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    assert '"/etc/systemd/system/$unit"' in text
    assert "mv -Tf /opt/polymarket/.current-new /opt/polymarket/current" in text
    assert "Persistent=true" in _unit("polymarket-host-telemetry.timer")


def test_bootstrap_creates_execution_host_state_directory() -> None:
    text = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    start = text.index("install -d -o polymarket -g polymarket -m 0750")
    block = text[start : text.index("/var/log/polymarket", start)]
    assert "/var/lib/polymarket/execution_host" in block
    assert baseline.EXECUTION_HOST_STATE.as_posix() == "/var/lib/polymarket/execution_host"
    assert "execution_host" in baseline.PERSISTENT_STATE_DIRS


def test_bootstrap_installs_critical_probe_but_leaves_it_inactive() -> None:
    text = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    loop_start = text.index("for unit in")
    install_loop = text[loop_start : text.index("done", loop_start)]
    verify_start = text.index("run_or_fail SYSTEMD_VERIFY_FAILED systemd-analyze verify")
    verify = text[verify_start : text.index("polymarket-research.target", verify_start)]
    assert PROBE_UNIT in install_loop and "-m 0644" in text[loop_start:]
    assert f"/etc/systemd/system/{PROBE_UNIT}" in verify
    enable_line = next(line for line in text.splitlines() if "systemctl enable --now" in line)
    assert PROBE_UNIT not in enable_line
    disable = f"systemctl disable --now {PROBE_UNIT}"
    assert text.index(enable_line) < text.index(disable) < text.index("BOOTSTRAP_COMPLETE")
    assert "CRITICAL_PROBE_UNEXPECTEDLY_ENABLED" in text and "CRITICAL_PROBE_UNEXPECTEDLY_ACTIVE" in text
    for line in text.splitlines():
        if PROBE_UNIT in line and "systemctl" in line:
            assert "disable --now" in line or "is-enabled" in line or "is-active" in line, line
    assert '"research_only":true' in text and '"critical_probe":"installed_inactive"' in text
    assert "execution-host-bind" not in text
    assert "git clone" not in text and "git pull" not in text


def test_backup_covers_execution_host_state_without_secret_regression(tmp_path: pathlib.Path) -> None:
    state = tmp_path / "state"
    (state / "execution_host").mkdir(parents=True)
    (state / "execution_host" / "critical_probe_heartbeat.json").write_text('{"sequence":1}\n', encoding="utf-8")
    with sqlite3.connect(state / "research.sqlite3") as connection:
        connection.execute("CREATE TABLE evidence (value TEXT)")
    backups = tmp_path / "backups"
    backups.mkdir()
    baseline.create_backup(state, backups, "exec-1")
    manifest = json.loads((backups / "exec-1" / baseline.BACKUP_MANIFEST_NAME).read_text(encoding="utf-8"))
    entries = {item["path"]: item for item in manifest["files"]}
    heartbeat = entries["execution_host/critical_probe_heartbeat.json"]
    assert heartbeat["sqlite"] is False and len(heartbeat["sha256"]) == 64
    assert entries["research.sqlite3"]["sqlite"] is True
    restore_root = tmp_path / "restore_drills"
    restore_root.mkdir()
    assert baseline.restore_verify(backups / "exec-1", restore_root, "drill-1")["file_count"] == 2
    (state / "execution_host" / "wallets").mkdir()
    (state / "execution_host" / "wallets" / "value.txt").write_text("placeholder", encoding="utf-8")
    with pytest.raises(baseline.BaselineError, match="BACKUP_SECRET_PATH_REJECTED"):
        baseline.create_backup(state, backups, "exec-2")
    shutil.rmtree(state / "execution_host" / "wallets")
    (state / "data_03").mkdir()
    with pytest.raises(baseline.BaselineError, match="BACKUP_DATA03_PATH_REJECTED"):
        baseline.create_backup(state, backups, "exec-3")


SHA = "a" * 40


def _probe_rows(
    intervals: list[float],
    *,
    release: str = SHA,
    start_sequence: int = 1,
    process: str = "pmproc-v1:" + "b" * 64,
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    monotonic = 1_000_000_000
    for index, interval in enumerate(intervals):
        monotonic += int(round(interval * 1_000_000)) if math.isfinite(interval) else 250_000_000
        rows.append(
            {
                "schema_id": "polymarket-execution-critical-probe-sample",
                "schema_version": "1.0.0",
                "release_sha": release,
                "process_instance_id": process,
                "sequence": start_sequence + index,
                "monotonic_ns": monotonic,
                "interval_ms": interval,
            }
        )
    return rows


def _steady(value: float = 250.0, count: int = 240) -> list[dict[str, object]]:
    return _probe_rows([value] * count)


def _telemetry_rows(**overrides: object) -> list[dict[str, object]]:
    base: dict[str, object] = {
        "memory_utilization_percent": 40.0,
        "cpu_utilization_percent": 30.0,
        "disk_utilization_percent": 20.0,
        "io_wait_percent": 1.0,
        "swap_used_kib": 0,
        "swap_in_pages": 5,
        "swap_out_pages": 7,
    }
    return [dict(base), {**base, **overrides}]


_DEFAULT = object()


def _coexist(
    isolated: object = _DEFAULT,
    mixed: object = _DEFAULT,
    telemetry: object = _DEFAULT,
    smoke: object = _DEFAULT,
    **kwargs: object,
) -> dict[str, object]:
    return baseline.evaluate_execution_host_coexistence(
        _steady() if isolated is _DEFAULT else isolated,
        _steady() if mixed is _DEFAULT else mixed,
        _telemetry_rows() if telemetry is _DEFAULT else telemetry,
        _successful_smoke() if smoke is _DEFAULT else smoke,
        **kwargs,  # type: ignore[arg-type]
    )


def test_low_load_synthetic_fixture_maps_to_sufficient_evaluator_semantics_not_host_capacity_evidence() -> None:
    result = _coexist(expected_release_sha=SHA)
    assert result["coexistence_disposition"] == "C8G_EXECUTION_HOST_SUFFICIENT"
    assert result["isolated_p95_interval_ms"] == result["mixed_p95_interval_ms"] == 250.0
    assert result["critical_deadline_miss"] is False and result["critical_degradation_percent"] == 0.0
    assert result["research_smoke_raw_count"] == 2 and result["release_sha"] == SHA
    # Evaluator semantics only: the terminal outcome still needs every real Phase-B proof.
    terminal = baseline.evaluate_execution_host_terminal({"coexistence": result})
    assert terminal["terminal_outcome"] == "EXECUTION_HOST_INCONCLUSIVE"


def _broken_streams() -> list[object]:
    gap = _steady()
    gap[5] = {**gap[5], "sequence": 99}
    regression = _steady()
    regression[3] = {**regression[3], "sequence": 1}
    monotonic = _steady()
    monotonic[10] = {**monotonic[10], "monotonic_ns": monotonic[9]["monotonic_ns"]}
    mixed_release = _steady()
    mixed_release[7] = {**mixed_release[7], "release_sha": "c" * 40}
    two_processes = _steady()
    two_processes[8] = {**two_processes[8], "process_instance_id": "pmproc-v1:" + "d" * 64}
    extra_key = _steady()
    extra_key[0] = {**extra_key[0], "pid": 42}
    missing_key = _steady()
    missing_key[0] = {key: value for key, value in missing_key[0].items() if key != "interval_ms"}

    def replace(index: int, **fields: object) -> list[dict[str, object]]:
        rows = _steady()
        rows[index] = {**rows[index], **fields}
        return rows

    return [
        None, [], "not rows", _steady(count=219), gap, regression, monotonic, mixed_release, two_processes,
        extra_key, missing_key,
        _probe_rows([250.0] * 239 + [float("nan")]),
        _probe_rows([250.0] * 239 + [float("inf")]),
        replace(4, interval_ms=-1.0), replace(4, interval_ms="250"), replace(0, sequence=True),
        replace(0, schema_id="polymarket-execution-critical-probe-heartbeat"),
        _probe_rows([250.0] * 240, start_sequence=0),
    ]


def test_coexistence_rejects_invalid_isolated_probe_evidence() -> None:
    assert _coexist(isolated=_steady(count=220))["coexistence_disposition"] == "C8G_EXECUTION_HOST_SUFFICIENT"
    for broken in _broken_streams():
        result = _coexist(isolated=broken)
        assert result["coexistence_disposition"] == "EXECUTION_HOST_INCONCLUSIVE"
        assert result["evidence_failure"] == "ISOLATED_PROBE_EVIDENCE_INVALID"
        assert result["isolated_p95_interval_ms"] is None


def test_coexistence_requires_valid_mixed_probe_and_telemetry() -> None:
    for broken in _broken_streams():
        result = _coexist(mixed=broken)
        assert (result["coexistence_disposition"], result["evidence_failure"]) == (
            "EXECUTION_HOST_INCONCLUSIVE", "MIXED_PROBE_EVIDENCE_INVALID")
    mismatched = _coexist(mixed=_probe_rows([250.0] * 240, release="c" * 40))
    assert mismatched["evidence_failure"] == "RELEASE_BINDING_MISMATCH"
    assert _coexist(expected_release_sha="c" * 40)["evidence_failure"] == "RELEASE_BINDING_MISMATCH"
    first = _telemetry_rows()[0]
    for telemetry in (
        None, "rows", [], [first],
        [first, {**first, "cpu_utilization_percent": None}],
        [first, {key: value for key, value in first.items() if key != "io_wait_percent"}],
        [first, {**first, "memory_utilization_percent": 100.5}],
        [first, {**first, "disk_utilization_percent": float("nan")}],
        [first, {**first, "swap_used_kib": -1}],
        [first, {**first, "swap_in_pages": True}],
        [first, {**first, "swap_out_pages": 1.5}],
        [first, "row"],
    ):
        result = _coexist(telemetry=telemetry)
        assert (result["coexistence_disposition"], result["evidence_failure"]) == (
            "EXECUTION_HOST_INCONCLUSIVE", "MIXED_TELEMETRY_INCOMPLETE"), telemetry


def test_coexistence_requires_actual_research_smoke_counts() -> None:
    passed = _coexist()
    assert (
        passed["research_smoke_raw_count"],
        passed["research_smoke_normalized_count"],
        passed["research_smoke_store_bytes"],
    ) == (2, 2, 128)
    requested_limits_only = {
        "status": "STOPPED", "stop_reason": "DURATION_EXPIRED", "error_codes": [],
        "max_pages": 1, "duration_seconds": 60,
    }
    failures: list[object] = [
        None, "not a receipt", {}, requested_limits_only,
        {**_successful_smoke(), "status": "FAILED"},
        {**_successful_smoke(), "stop_reason": "NETWORK_CALL_LIMIT"},
        {**_successful_smoke(), "error_codes": ["SOURCE_UNAVAILABLE"]},
    ]
    for field in ("raw_count", "normalized_count", "store_bytes"):
        for value in (0, None, "1", 1.5, True):
            failures.append({**_successful_smoke(), field: value})
    for smoke in failures:
        result = _coexist(smoke=smoke)
        assert (result["coexistence_disposition"], result["evidence_failure"]) == (
            "EXECUTION_HOST_INCONCLUSIVE", "RESEARCH_SMOKE_NOT_PASSED"), smoke
        assert result["research_smoke_raw_count"] is None


def test_coexistence_degradation_boundary_is_strictly_more_than_twenty_percent() -> None:
    exact = _coexist(mixed=_steady(300.0, 200))
    assert exact["mixed_p95_interval_ms"] == 300.0 and exact["critical_degradation_percent"] == 20.0
    assert exact["coexistence_disposition"] == "C8G_EXECUTION_HOST_SUFFICIENT"
    over = _coexist(mixed=_steady(300.001, 200))
    assert over["coexistence_disposition"] == "UPGRADE_ELIGIBLE:CRITICAL_DEGRADATION"
    # Non-binary-exact decimal boundary: 120.12 == 100.1 * 1.20 exactly, so it is not degradation,
    # even though the binary float approximations of these decimals compare greater-than.
    decimal_isolated = _steady(100.1, 600)
    assert _coexist(isolated=decimal_isolated, mixed=_steady(120.12, 500))["coexistence_disposition"] == (
        "C8G_EXECUTION_HOST_SUFFICIENT")
    assert _coexist(isolated=decimal_isolated, mixed=_steady(120.121, 500))["coexistence_disposition"] == (
        "UPGRADE_ELIGIBLE:CRITICAL_DEGRADATION")
    # Nearest-rank p95 uses the ceil(0.95 * n)-th smallest sample.
    assert baseline.nearest_rank_p95([float(value) for value in range(1, 21)]) == 19.0
    assert baseline.nearest_rank_p95([5.0]) == 5.0
    assert baseline.nearest_rank_p95([float(value) for value in range(100, 0, -1)]) == 95.0
    with pytest.raises(baseline.BaselineError, match="P95_REQUIRES_SAMPLES"):
        baseline.nearest_rank_p95([])


def test_coexistence_deadline_boundary_is_strictly_more_than_500_ms() -> None:
    boundary = _probe_rows([250.0] * 239 + [500.0])
    assert _coexist(mixed=boundary)["coexistence_disposition"] == "C8G_EXECUTION_HOST_SUFFICIENT"
    assert _coexist(isolated=boundary)["critical_deadline_miss"] is False
    for stream in ("isolated", "mixed"):
        result = _coexist(**{stream: _probe_rows([250.0] * 239 + [500.001])})
        assert result["coexistence_disposition"] == "UPGRADE_ELIGIBLE:CRITICAL_DEADLINE"
        assert result["critical_deadline_miss"] is True


def test_coexistence_resource_triggers_have_closed_precedence() -> None:
    cases = [
        ({"memory_utilization_percent": 84.999}, "C8G_EXECUTION_HOST_SUFFICIENT"),
        ({"memory_utilization_percent": 85.0}, "UPGRADE_ELIGIBLE:MEMORY"),
        ({"swap_used_kib": 1}, "UPGRADE_ELIGIBLE:MEMORY"),
        ({"swap_in_pages": 6}, "UPGRADE_ELIGIBLE:MEMORY"),
        ({"swap_out_pages": 8}, "UPGRADE_ELIGIBLE:MEMORY"),
        ({"cpu_utilization_percent": 84.999}, "C8G_EXECUTION_HOST_SUFFICIENT"),
        ({"cpu_utilization_percent": 85.0}, "UPGRADE_ELIGIBLE:CPU"),
        ({"disk_utilization_percent": 79.999}, "C8G_EXECUTION_HOST_SUFFICIENT"),
        ({"disk_utilization_percent": 80.0}, "UPGRADE_ELIGIBLE:DISK"),
        ({"io_wait_percent": 9.999}, "C8G_EXECUTION_HOST_SUFFICIENT"),
        ({"io_wait_percent": 10.0}, "UPGRADE_ELIGIBLE:IO"),
        ({"cpu_utilization_percent": 90.0, "memory_utilization_percent": 90.0}, "UPGRADE_ELIGIBLE:MEMORY"),
        ({"cpu_utilization_percent": 90.0, "disk_utilization_percent": 90.0}, "UPGRADE_ELIGIBLE:CPU"),
        ({"disk_utilization_percent": 90.0, "io_wait_percent": 50.0}, "UPGRADE_ELIGIBLE:DISK"),
    ]
    for overrides, expected in cases:
        result = _coexist(telemetry=_telemetry_rows(**overrides))
        assert result["coexistence_disposition"] == expected, overrides
        assert result["coexistence_disposition"] in baseline.COEXISTENCE_DISPOSITIONS
    everything = _telemetry_rows(
        memory_utilization_percent=99.0, cpu_utilization_percent=99.0,
        disk_utilization_percent=99.0, io_wait_percent=99.0,
    )
    degraded = _steady(400.0, 200)
    assert _coexist(mixed=degraded, telemetry=everything)["coexistence_disposition"] == (
        "UPGRADE_ELIGIBLE:CRITICAL_DEGRADATION")
    deadline = _probe_rows([400.0] * 199 + [600.0])
    assert _coexist(mixed=deadline, telemetry=everything)["coexistence_disposition"] == (
        "UPGRADE_ELIGIBLE:CRITICAL_DEADLINE")
    # Invalid evidence outranks every upgrade label.
    assert _coexist(mixed=degraded, telemetry=everything, smoke={})["coexistence_disposition"] == (
        "EXECUTION_HOST_INCONCLUSIVE")
    assert baseline.COEXISTENCE_DISPOSITIONS == {
        "C8G_EXECUTION_HOST_SUFFICIENT", "UPGRADE_ELIGIBLE:CRITICAL_DEADLINE",
        "UPGRADE_ELIGIBLE:CRITICAL_DEGRADATION", "UPGRADE_ELIGIBLE:MEMORY", "UPGRADE_ELIGIBLE:CPU",
        "UPGRADE_ELIGIBLE:DISK", "UPGRADE_ELIGIBLE:IO", "EXECUTION_HOST_INCONCLUSIVE",
    }


def test_coexistence_cli_reads_bounded_evidence_and_never_defaults_green(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {
        "iso.jsonl": "\n".join(json.dumps(row) for row in _steady()),
        "mixed.jsonl": "\n".join(json.dumps(row) for row in _steady()),
        "telemetry.jsonl": "\n".join(json.dumps(row) for row in _telemetry_rows()),
        "smoke.json": json.dumps(_successful_smoke()),
    }
    for name, content in files.items():
        (tmp_path / name).write_text(content, encoding="utf-8")
    arguments = [
        "execution-host-coexistence-evaluate",
        "--isolated-probe-jsonl", str(tmp_path / "iso.jsonl"),
        "--mixed-probe-jsonl", str(tmp_path / "mixed.jsonl"),
        "--mixed-telemetry-jsonl", str(tmp_path / "telemetry.jsonl"),
        "--research-smoke-result", str(tmp_path / "smoke.json"),
    ]
    assert baseline.main(arguments) == 0
    assert json.loads(capsys.readouterr().out)["coexistence_disposition"] == "C8G_EXECUTION_HOST_SUFFICIENT"
    (tmp_path / "mixed.jsonl").write_text('{"truncated": ', encoding="utf-8")
    assert baseline.main(arguments) == 0
    output = capsys.readouterr().out
    assert json.loads(output)["coexistence_disposition"] == "EXECUTION_HOST_INCONCLUSIVE"
    assert "truncated" not in output
    (tmp_path / "smoke.json").unlink()
    assert baseline.main(arguments) == 0
    assert json.loads(capsys.readouterr().out)["coexistence_disposition"] == "EXECUTION_HOST_INCONCLUSIVE"


def _currentness(boot: str, **overrides: object) -> dict[str, object]:
    value: dict[str, object] = {
        "schema_id": "polymarket-execution-host-currentness",
        "schema_version": "1.0.0",
        "status": "EXECUTION_HOST_CURRENT",
        "verification_mode": "strict",
        "host_instance_id": baseline.derive_host_instance_id(MACHINE_ID.encode()),
        "boot_instance_id": baseline.derive_boot_instance_id(boot.encode()),
        "bound_release_sha": SHA,
        "active_release_sha": SHA,
        "release_manifest_sha256": "1" * 64,
        "critical_probe_unit_sha256": "2" * 64,
        "critical_probe_state": "active",
        "telemetry_timer_state": "active",
        "research_target_state": "active",
        "ntp_state": "synchronized",
        "firewall_state": "ssh_only_inbound",
        "persistent_state": "present",
    }
    value.update(overrides)
    return value


def _heartbeat(process: str, sequence: int) -> dict[str, object]:
    return {
        "schema_id": "polymarket-execution-critical-probe-heartbeat",
        "schema_version": "1.0.0",
        "release_sha": SHA,
        "process_instance_id": process,
        "sequence": sequence,
        "monotonic_ns": 10 + sequence,
        "interval_ms": 250.0,
    }


def _phase_b_evidence(**overrides: object) -> dict[str, object]:
    evidence: dict[str, object] = {
        "schema_id": "polymarket-execution-host-phase-b-evidence",
        "schema_version": "1.0.0",
        "merge_sha": SHA,
        "currentness_pre_reboot": _currentness(BOOT_ID),
        "currentness_post_reboot": _currentness(OTHER_BOOT_ID),
        "process_restart": {
            "pre_heartbeat": _heartbeat("pmproc-v1:" + "3" * 64, 40),
            "post_heartbeat": _heartbeat("pmproc-v1:" + "4" * 64, 8),
            "service_state_after": "active",
            "active_writer_count": 1,
            "observed_slice": "polymarket-critical.slice",
        },
        "backup": {
            "status": "BACKUP_COMPLETE", "backup_id": "phase-b-1", "file_count": 3,
            "backup_manifest_sha256": "5" * 64,
        },
        "restore": {
            "status": "RESTORE_VERIFIED", "drill_id": "drill-pre", "file_count": 3,
            "source_backup_id": "phase-b-1",
        },
        "post_reboot_restore": {
            "status": "RESTORE_VERIFIED", "drill_id": "drill-post", "file_count": 3,
            "source_backup_id": "phase-b-1",
        },
        "coexistence": _coexist(expected_release_sha=SHA),
        "authority": {"trading_credentials_used": False, "orders": 0, "capital_usd": 0, "live": "DISABLED"},
    }
    evidence.update(overrides)
    return evidence


def test_terminal_host_outcome_requires_every_real_phase_b_proof() -> None:
    proven = baseline.evaluate_execution_host_terminal(_phase_b_evidence())
    assert proven["terminal_outcome"] == "EXECUTION_HOST_PROVEN_C8G"
    assert set(proven["proofs"].values()) == {"PASS"}
    assert proven["live_readiness"] == "NOT_IMPLIED" and proven["required_successor"] == "S10-LIVE-ORCH-01"
    upgrade = baseline.evaluate_execution_host_terminal(
        _phase_b_evidence(coexistence=_coexist(telemetry=_telemetry_rows(cpu_utilization_percent=95.0)))
    )
    assert upgrade["terminal_outcome"] == "EXECUTION_HOST_EVIDENCE_COMPLETE_UPGRADE_ELIGIBLE:CPU"
    base = _phase_b_evidence()
    for key in base:
        missing = {name: value for name, value in base.items() if name != key}
        result = baseline.evaluate_execution_host_terminal(missing)
        assert result["terminal_outcome"] == "EXECUTION_HOST_INCONCLUSIVE", key
    restart = dict(base["process_restart"])  # type: ignore[arg-type]
    other_host = baseline.derive_host_instance_id(OTHER_MACHINE_ID.encode())
    failing: dict[str, dict[str, object]] = {
        "reboot_recovery": {"currentness_post_reboot": _currentness(BOOT_ID)},
        "host_binding": {"currentness_post_reboot": _currentness(OTHER_BOOT_ID, host_instance_id=other_host)},
        "currentness": {"currentness_pre_reboot": _currentness(BOOT_ID, verification_mode="observe")},
        "host_controls": {"process_restart": {**restart, "observed_slice": "polymarket-research.slice"}},
        "process_restart": {"process_restart": {**restart, "active_writer_count": 2}},
        "backup_restore": {"restore": {
            "status": "RESTORE_VERIFIED", "drill_id": "drill-pre", "file_count": 2, "source_backup_id": "phase-b-1"}},
        "persistent_state": {"post_reboot_restore": {
            "status": "RESTORE_VERIFIED", "drill_id": "drill-pre", "file_count": 3, "source_backup_id": "phase-b-1"}},
        "coexistence": {"coexistence": _coexist(smoke={})},
        "authority": {"authority": {
            "trading_credentials_used": False, "orders": 1, "capital_usd": 0, "live": "DISABLED"}},
    }
    for proof, override in failing.items():
        result = baseline.evaluate_execution_host_terminal(_phase_b_evidence(**override))
        assert result["terminal_outcome"] == "EXECUTION_HOST_INCONCLUSIVE", proof
        assert result["proofs"][proof] == "FAIL", (proof, result["proofs"])
    same_process = {**restart, "post_heartbeat": restart["pre_heartbeat"]}
    result = baseline.evaluate_execution_host_terminal(_phase_b_evidence(process_restart=same_process))
    assert result["proofs"]["process_restart"] == "FAIL"
    for authority in (
        {"trading_credentials_used": 0, "orders": False, "capital_usd": 0, "live": "DISABLED"},
        {"trading_credentials_used": False, "orders": 0, "capital_usd": 0, "live": "ENABLED"},
    ):
        result = baseline.evaluate_execution_host_terminal(_phase_b_evidence(authority=authority))
        assert result["proofs"]["authority"] == "FAIL"
    wrong_release = _phase_b_evidence(
        currentness_post_reboot=_currentness(OTHER_BOOT_ID, active_release_sha="f" * 40)
    )
    assert baseline.evaluate_execution_host_terminal(wrong_release)["terminal_outcome"] == (
        "EXECUTION_HOST_INCONCLUSIVE")
    for document in (None, [], "text", {**base, "merge_sha": "short"}, {**base, "schema_id": "other"}):
        result = baseline.evaluate_execution_host_terminal(document)
        assert result["terminal_outcome"] == "EXECUTION_HOST_INCONCLUSIVE"
    assert baseline.TERMINAL_OUTCOMES == {"EXECUTION_HOST_PROVEN_C8G", "EXECUTION_HOST_INCONCLUSIVE"} | {
        f"EXECUTION_HOST_EVIDENCE_COMPLETE_UPGRADE_ELIGIBLE:{reason}"
        for reason in ("CRITICAL_DEADLINE", "CRITICAL_DEGRADATION", "MEMORY", "CPU", "DISK", "IO")
    }


def test_execution_host_authority_regression_no_credentials_orders_or_live() -> None:
    spec = json.loads((ROOT / "docs/wp_specs/S10-DEPLOY-EXEC-01/wp_spec.json").read_text(encoding="utf-8"))
    for key in (
        "credentials", "execution", "live", "source_runtime", "paper", "strategy", "dependencies",
        "workflow_files", "hermes_runtime",
    ):
        assert spec["authority"][key] is False, key
    for key in ("network", "scheduler", "local_offline_tooling"):
        assert spec["authority"][key] is True, key
    scope = spec["scope"]
    assert scope["required_changed_files"] == scope["allowed_changed_files"]
    assert len(scope["required_changed_files"]) == scope["max_changed_files"] == 18
    assert not any(path.startswith(("src/", ".github/", "tools/wp/")) for path in scope["required_changed_files"])
    assert spec["identity"]["risk_level"] == 3 and spec["identity"]["capital_at_risk_usd"] == 0
    assert spec["successor_boundary"]["next_wp"] == "S10-LIVE-ORCH-01"
    live = (ROOT / "docs/live_trading_authorization.md").read_text(encoding="utf-8")
    assert live.splitlines()[2] == "LIVE TRADING STATUS: DISABLED"
    source = (ROOT / "tools/deployment/runtime_baseline.py").read_text(encoding="utf-8")
    for forbidden in (
        "GateCLivePermit", "GateCSession", "A3_RESTRICTED_LIVE", "execution_gateway", "py_clob_client",
        "polymarket_client", "mnemonic", "os.environ", "getenv",
    ):
        assert forbidden not in source, forbidden


_STAGING_HARNESS = r"""
set -Eeuo pipefail
source "$1"
root=$2
current_link="$root/current"
target="$root/releases/target"
old="$root/releases/old"
mkdir -p "$target/.venv/bin" "$old/.venv/bin"
for release in "$target" "$old"; do
  printf '#!/bin/sh\n' > "$release/.venv/bin/python"
  chmod +x "$release/.venv/bin/python"
done
# 1. First deployment, verification PASS: current resolves for verify, then the staged link is removed.
stage_current_for_verify "$target"
[[ -x "$current_link/.venv/bin/python" ]] || exit 11
[[ "$(readlink "$current_link")" == "$target" ]] || exit 12
cleanup_staged_current
[[ ! -e "$current_link" && ! -L "$current_link" ]] || exit 13
# 2. First deployment, verification FAIL: fail() removes the staged link before exiting.
set +e
( stage_current_for_verify "$target"; [[ -x "$current_link/.venv/bin/python" ]] || exit 21
  fail SYSTEMD_VERIFY_FAILED ) > "$root/fail.out"
status=$?
set -e
[[ $status -eq 1 ]] || exit 22
grep -q '"error_code":"SYSTEMD_VERIFY_FAILED"' "$root/fail.out" || exit 23
[[ ! -e "$current_link" && ! -L "$current_link" ]] || exit 24
# 3. Existing current release: never replaced for verification, kept on PASS and FAIL.
ln -s "$old" "$current_link"
stage_current_for_verify "$target"
[[ "$(readlink "$current_link")" == "$old" ]] || exit 31
set +e
( stage_current_for_verify "$target"; fail SYSTEMD_VERIFY_FAILED ) > /dev/null
set -e
[[ "$(readlink "$current_link")" == "$old" ]] || exit 32
cleanup_staged_current
[[ "$(readlink "$current_link")" == "$old" ]] || exit 33
echo STAGING_HARNESS_OK
"""


def test_bootstrap_first_deploy_verify_stages_and_always_cleans_current(tmp_path: pathlib.Path) -> None:
    text = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    stage = 'stage_current_for_verify "$target_release"'
    verify = "run_or_fail SYSTEMD_VERIFY_FAILED systemd-analyze verify"
    cleanup = "/etc/systemd/system/polymarket-research.target\ncleanup_staged_current\n"
    activate = "mv -Tf /opt/polymarket/.current-new /opt/polymarket/current"
    # Ordering: stage -> verify -> cleanup -> firewall apply -> governed atomic switch -> enable.
    assert text.index(stage) < text.index(verify) < text.index(cleanup) < text.index('ufw allow "${ssh_port}/tcp"')
    assert text.index(cleanup) < text.index(activate) < text.index("systemctl enable --now")
    assert text.count(stage) == 1 and text.index(stage) > text.index("for unit in")
    assert "trap cleanup_on_exit EXIT" in text
    on_exit = text[text.index("cleanup_on_exit() {") :]
    assert on_exit.index("cleanup_staged_current") < on_exit.index("\n}\n")
    block = text[text.index("# BEGIN_FIRST_DEPLOY_VERIFY_STAGING") : text.index("# END_FIRST_DEPLOY_VERIFY_STAGING")]
    assert "current_link=/opt/polymarket/current" in block
    assert block.index("cleanup_staged_current\n  printf") > block.index("fail() {")
    # Probe default-inactive semantics are unchanged.
    assert f"systemctl disable --now {PROBE_UNIT}" in text and '"critical_probe":"installed_inactive"' in text
    # The bootstrap targets Ubuntu 24.04 only; MSYS bash on Windows rewrites symlink path forms, so
    # the real-symlink execution proof runs on POSIX hosts (the Linux CI jobs) and never on Windows.
    if os.name == "nt":
        pytest.skip("the first-deploy staging execution proof runs only on POSIX hosts")
    bash = shutil.which("bash")
    assert bash is not None, "bash is required on POSIX hosts for the staging execution proof"
    (tmp_path / "staging.sh").write_text(block, encoding="utf-8", newline="\n")
    (tmp_path / "harness.sh").write_text(_STAGING_HARNESS, encoding="utf-8", newline="\n")
    result = subprocess.run(
        [bash, str(tmp_path / "harness.sh"), str(tmp_path / "staging.sh"), str(tmp_path / "root")],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert result.stdout.strip() == "STAGING_HARNESS_OK"


# --- S10-DEPLOY-EXEC-01 bootstrap activation repair (real Phase-B defects) -----------------------
# Phase B on the real AlphaVPS host exposed RELEASE_FILE_SET_MISMATCH (pip built in-tree inside
# the immutable target release, leaving build/ and *.egg-info) and RUNTIME_VENV_NOT_EXECUTABLE
# (umask 027 left the root-created venv unreadable to User=polymarket -> 203/EXEC).

_BOOTSTRAP = ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh"


def _bootstrap_block(begin: str, end: str) -> str:
    text = _BOOTSTRAP.read_text(encoding="utf-8")
    return text[text.index(begin) : text.index(end)]


def _activation_blocks() -> str:
    staging = _bootstrap_block("# BEGIN_FIRST_DEPLOY_VERIFY_STAGING", "# END_FIRST_DEPLOY_VERIFY_STAGING")
    activation = _bootstrap_block("# BEGIN_RELEASE_ACTIVATION_INSTALL", "# END_RELEASE_ACTIVATION_INSTALL")
    return staging + "\n" + activation + "\n"


def _posix_bash() -> str:
    # The bootstrap targets Ubuntu 24.04 only; like the first-deploy staging proof, these real
    # filesystem/permission execution proofs run on POSIX hosts (the Linux CI jobs), never Windows.
    if os.name == "nt":
        pytest.skip("the bootstrap activation execution proof runs only on POSIX hosts")
    bash = shutil.which("bash")
    assert bash is not None, "bash is required on POSIX hosts for the activation execution proof"
    return bash


def _built_release(tmp_path: pathlib.Path) -> tuple[pathlib.Path, str]:
    repo, head = _repo(
        tmp_path / "source",
        {"pyproject.toml": "[project]\nname = 'fixture'\n", "src/fixture/__init__.py": "VALUE = 1\n"},
    )
    baseline.build_release(repo, head, tmp_path / "incoming")
    return tmp_path / "incoming" / head, head


def test_activated_release_verifier_allows_only_governed_activation_artifacts(tmp_path: pathlib.Path) -> None:
    pristine, head = _built_release(tmp_path)
    target = tmp_path / "releases" / head
    shutil.copytree(pristine, target)
    (target / ".venv" / "bin").mkdir(parents=True)
    (target / ".venv" / "bin" / "python").write_bytes(b"#!/bin/sh\n")
    (target / ".venv" / "lib" / "site-packages" / "fixture-0.dist-info").mkdir(parents=True)
    (target / ".venv" / "lib" / "site-packages" / "fixture-0.dist-info" / "METADATA").write_bytes(b"x")
    if os.name != "nt":
        (target / "local_data").symlink_to("/var/lib/polymarket/local_data")
    activated = baseline.verify_release(target, head, allow_activation_artifacts=True)
    assert activated["status"] == "RELEASE_VERIFIED"
    # Strict (pre-activation) verification still rejects the activation artifacts themselves.
    strict_code = "RELEASE_FILE_SET_MISMATCH" if os.name == "nt" else "RELEASE_SYMLINK_REJECTED"
    with pytest.raises(baseline.BaselineError, match=strict_code):
        baseline.verify_release(target, head)
    # Package-build debris in the immutable target stays rejected even with activation artifacts.
    for debris in ("build/lib/fixture/__init__.py", "src/fixture.egg-info/PKG-INFO"):
        path = target / debris
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"debris")
        with pytest.raises(baseline.BaselineError, match="RELEASE_FILE_SET_MISMATCH"):
            baseline.verify_release(target, head, allow_activation_artifacts=True)
        shutil.rmtree(target / debris.split("/")[0] if debris.startswith("build/") else path.parent)
    assert baseline.verify_release(target, head, allow_activation_artifacts=True) == activated


_FAKE_PIP_PYTHON = """#!/bin/sh
# Simulates real pip/setuptools: an in-tree build writes build/ and *.egg-info into the SOURCE.
if [ "$1" = "-m" ] && [ "$2" = "pip" ] && [ "$3" = "install" ]; then
  source_dir=$5
  printf '%s\\n' "$source_dir" >> "$FAKE_PIP_LOG"
  mkdir -p "$source_dir/build/lib/fixture" "$source_dir/src/fixture.egg-info"
  : > "$source_dir/build/lib/fixture/__init__.py"
  : > "$source_dir/src/fixture.egg-info/PKG-INFO"
  [ -z "${FAKE_PIP_FAIL:-}" ] || exit 1
fi
exit 0
"""

_INSTALL_HARNESS = r"""
set -Eeuo pipefail
umask 027
source "$1"
pristine=$2
target=$3
export FAKE_PIP_LOG=$4
# 1. PASS: the build source is a disposable copy outside the target, removed after install.
install_package_from_disposable_source "$pristine" "$target"
[[ -z $install_source_dir ]] || exit 11
source_used=$(tail -n 1 "$FAKE_PIP_LOG")
[[ $source_used == /tmp/polymarket-install-source.* ]] || exit 12
[[ $source_used != "$target"* && $source_used != "$pristine"* ]] || exit 13
[[ ! -e $source_used ]] || exit 14
[[ ! -e $target/build && ! -e $target/src/fixture.egg-info ]] || exit 15
[[ ! -e $pristine/build && ! -e $pristine/src/fixture.egg-info ]] || exit 16
# 2. FAIL: closed PACKAGE_INSTALL_FAILED and the EXIT trap still removes the disposable source.
set +e
( trap cleanup_on_exit EXIT; FAKE_PIP_FAIL=1 install_package_from_disposable_source "$pristine" "$target" ) \
  > "$4.fail.out"
status=$?
set -e
[[ $status -eq 1 ]] || exit 21
grep -q '"error_code":"PACKAGE_INSTALL_FAILED"' "$4.fail.out" || exit 22
failed_source=$(tail -n 1 "$FAKE_PIP_LOG")
[[ $failed_source != "$source_used" && $failed_source == /tmp/polymarket-install-source.* ]] || exit 23
[[ ! -e $failed_source ]] || exit 24
[[ ! -e $target/build && ! -e $target/src/fixture.egg-info ]] || exit 25
# 3. The cleanup guard never deletes a path outside the disposable-source namespace.
install_source_dir=$target
cleanup_install_source
[[ -d $target && -z $install_source_dir ]] || exit 31
echo INSTALL_HARNESS_OK
"""


def test_bootstrap_installs_package_from_disposable_source_not_immutable_release(tmp_path: pathlib.Path) -> None:
    bash = _posix_bash()
    pristine, head = _built_release(tmp_path)
    target = tmp_path / "releases" / head
    shutil.copytree(pristine, target)
    (target / ".venv" / "bin").mkdir(parents=True)
    python = target / ".venv" / "bin" / "python"
    python.write_text(_FAKE_PIP_PYTHON, encoding="utf-8", newline="\n")
    python.chmod(0o755)
    (tmp_path / "blocks.sh").write_text(_activation_blocks(), encoding="utf-8", newline="\n")
    (tmp_path / "harness.sh").write_text(_INSTALL_HARNESS, encoding="utf-8", newline="\n")
    result = subprocess.run(
        [bash, str(tmp_path / "harness.sh"), str(tmp_path / "blocks.sh"), str(pristine), str(target),
         str(tmp_path / "pip.log")],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    assert result.stdout.strip() == "INSTALL_HARNESS_OK"
    # Debris really was produced in each disposable source, but never reached the target release.
    assert len((tmp_path / "pip.log").read_text(encoding="utf-8").splitlines()) == 2
    verified = baseline.verify_release(target, head, allow_activation_artifacts=True)
    assert verified["status"] == "RELEASE_VERIFIED"
    assert baseline.verify_release(pristine, head)["status"] == "RELEASE_VERIFIED"


_PERMISSION_HARNESS = r"""
set -Eeuo pipefail
umask 027
source "$1"
target=$2
calls=$3
# Root-created venv under the bootstrap umask: unreadable to group/other, as on the real host.
mkdir -p "$target/.venv/bin" "$target/.venv/lib/site-packages/fixture-0.dist-info" "$target/tools"
printf '#!/bin/sh\nexit 0\n' > "$target/.venv/bin/python"
chmod 0750 "$target/.venv/bin/python"
: > "$target/.venv/lib/site-packages/fixture-0.dist-info/METADATA"
: > "$target/tools/runtime_baseline.py"
chmod -R g+w "$target/tools"
normalize_runtime_permissions "$target"
# The runtime-user guard runs the venv python as polymarket from / in isolated mode.
runuser() { printf '%s\n' "$*" >> "$calls"; shift 3; "$@"; }
verify_runtime_user_exec "$target"
chmod -R a-w "$target"
# A runtime-user execution failure fails closed with the closed code.
set +e
( runuser() { return 1; }; verify_runtime_user_exec "$target" ) > "$calls.fail.out"
status=$?
set -e
[[ $status -eq 1 ]] || exit 41
grep -q '"error_code":"RUNTIME_VENV_NOT_EXECUTABLE"' "$calls.fail.out" || exit 42
echo PERMISSION_HARNESS_OK
"""


def test_bootstrap_runtime_venv_is_runtime_executable_and_never_runtime_writable(tmp_path: pathlib.Path) -> None:
    bash = _posix_bash()
    target = tmp_path / "releases" / ("a" * 40)
    (tmp_path / "blocks.sh").write_text(_activation_blocks(), encoding="utf-8", newline="\n")
    (tmp_path / "harness.sh").write_text(_PERMISSION_HARNESS, encoding="utf-8", newline="\n")
    calls = tmp_path / "runuser.calls"
    result = subprocess.run(
        [bash, str(tmp_path / "harness.sh"), str(tmp_path / "blocks.sh"), str(target), str(calls)],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    assert result.stdout.strip() == "PERMISSION_HARNESS_OK"
    recorded = calls.read_text(encoding="utf-8").splitlines()
    assert recorded == [
        f"-u polymarket -- {target}/.venv/bin/python -I -c "
        'import importlib.metadata as metadata; metadata.version("polymarket-strategy-lab")'
    ]
    checked = 0
    for path in [target, *target.rglob("*")]:
        mode = stat.S_IMODE(path.lstat().st_mode)
        assert mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH) == 0, (path, oct(mode))
        assert mode & stat.S_IROTH and mode & stat.S_IRGRP, (path, oct(mode))
        if path.is_dir():
            assert mode & stat.S_IXOTH and mode & stat.S_IXGRP, (path, oct(mode))
        checked += 1
    python_mode = stat.S_IMODE((target / ".venv/bin/python").stat().st_mode)
    assert python_mode & stat.S_IXOTH and python_mode & stat.S_IXGRP
    metadata_mode = stat.S_IMODE((target / ".venv/lib/site-packages/fixture-0.dist-info/METADATA").stat().st_mode)
    assert metadata_mode & stat.S_IXOTH == 0  # X only adds execute where execute already existed
    assert checked >= 8
    for path in [target, *target.rglob("*")]:
        if path.is_dir() and not path.is_symlink():
            path.chmod(0o755)  # let pytest remove the read-only tmp tree


def test_bootstrap_activation_ordering_fails_closed_before_current_switch() -> None:
    text = _BOOTSTRAP.read_text(encoding="utf-8")
    order = [
        'run_capture_or_fail RELEASE_VERIFY_FAILED /tmp/polymarket-release-verify.json',
        'install_package_from_disposable_source "$release_dir" "$target_release"',
        'run_or_fail PACKAGE_CHECK_FAILED "$target_release/.venv/bin/python" -m pip check',
        'normalize_runtime_permissions "$target_release"',
        'verify_runtime_user_exec "$target_release"',
        'run_or_fail HOST_SETUP_FAILED chmod -R a-w "$target_release"',
        "run_or_fail POST_INSTALL_RELEASE_VERIFY_FAILED",
        'stage_current_for_verify "$target_release"',
        "run_or_fail SYSTEMD_VERIFY_FAILED systemd-analyze verify",
        'run_or_fail FIREWALL_APPLY_FAILED ufw allow "${ssh_port}/tcp"',
        "mv -Tf /opt/polymarket/.current-new /opt/polymarket/current",
        "systemctl enable --now",
        "BOOTSTRAP_COMPLETE",
    ]
    positions = [text.index(item, text.index("# END_RELEASE_ACTIVATION_INSTALL")) for item in order]
    assert positions == sorted(positions)
    post_install = text[text.index("run_or_fail POST_INSTALL_RELEASE_VERIFY_FAILED") :]
    post_install = post_install[: post_install.index("\n\n")]
    assert '--release-dir "$target_release"' in post_install and "--allow-activation-artifacts" in post_install
    required = next(line for line in text.splitlines() if line.startswith("for command_name in"))
    assert " runuser" in required and " mktemp" in required
    assert "trap cleanup_on_exit EXIT" in text and "trap cleanup_staged_current EXIT" not in text
    block = _bootstrap_block("# BEGIN_RELEASE_ACTIVATION_INSTALL", "# END_RELEASE_ACTIVATION_INSTALL")
    assert "go-w" in block and "runuser -u polymarket --" in block
    assert "RUNTIME_VENV_NOT_EXECUTABLE" in block
    # The target release is never the pip install argument and is never made runtime-writable.
    assert '-m pip install --disable-pip-version-check "$install_source_dir"' in block
    assert "chown" not in block and "polymarket:polymarket" not in block
    assert "o+w" not in text and "g+w" not in text and "a+w" not in text


# -- S10-DEPLOY-01R: canonical public-smoke persistent-path repair --

CANONICAL_SMOKE_DB = "/var/lib/polymarket/local_data/polymarket/deploy_smoke.sqlite3"


def _canonical_smoke_command() -> str:
    contract = (ROOT / "docs/research_platform_runtime_baseline_contract.md").read_text(encoding="utf-8")
    section = contract.split("## Public Smoke And Capacity", 1)[1].split("\n## ", 1)[0]
    return section.split("```bash", 1)[1].split("```", 1)[0]


def test_canonical_smoke_path_bypasses_release_local_data_symlink_under_unchanged_wp169_store(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.data_layer.polymarket import market_truth as mt
    from src.data_layer.polymarket.market_truth_store import MarketTruthStore
    from tools.polymarket import run_public_market_truth as smoke

    # Governed layout: the bootstrap links the release's local_data to real persistent state.
    bootstrap = (ROOT / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    assert 'ln -s /var/lib/polymarket/local_data "$target_release/local_data"' in bootstrap
    persistent = tmp_path / "var" / "lib" / "polymarket" / "local_data"
    (persistent / "polymarket").mkdir(parents=True)
    release = tmp_path / "opt" / "polymarket" / "releases" / ("a" * 40)
    release.mkdir(parents=True)
    try:
        (release / "local_data").symlink_to(persistent, target_is_directory=True)
    except OSError:
        pytest.skip("native symlinks unavailable; proven on Linux and hosted CI")
    assert (release / "local_data").is_symlink() and not persistent.is_symlink()
    assert (release / "local_data" / "polymarket").resolve() == (persistent / "polymarket").resolve()

    # The historical release-relative path is rejected by the real, unchanged WP169 store.
    old = release / "local_data" / "polymarket" / "deploy_smoke.sqlite3"
    with pytest.raises(mt.MarketTruthError) as excinfo:
        MarketTruthStore(old)
    assert excinfo.value.code == "STORE_CONFLICT"
    assert not old.exists()

    # The direct persistent path under a real parent passes the runner gate and the store.
    new = persistent / "polymarket" / "deploy_smoke.sqlite3"
    monkeypatch.setattr(smoke, "_REPO_ROOT", release)
    monkeypatch.setattr(smoke, "_OUTPUT_ROOT", release / "local_data" / "polymarket")
    assert smoke._resolve_output(str(new)) == new
    with MarketTruthStore(new) as store:
        assert store is not None
    assert new.is_file() and not new.is_symlink()

    # A symlinked database file is still rejected (store policy unchanged).
    linked_db = persistent / "polymarket" / "linked_smoke.sqlite3"
    linked_db.symlink_to(new)
    with pytest.raises(mt.MarketTruthError) as excinfo:
        MarketTruthStore(linked_db)
    assert excinfo.value.code == "STORE_CONFLICT"


def test_canonical_contract_uses_direct_persistent_smoke_path() -> None:
    command = _canonical_smoke_command()
    tokens = command.replace("\\n", " ").split()
    assert tokens[:2] == ["python", "tools/polymarket/run_public_market_truth.py"]
    assert tokens[tokens.index("--output-db") + 1] == CANONICAL_SMOKE_DB
    for flag, value in (("--duration-seconds", "60"), ("--max-pages", "1")):
        assert tokens[tokens.index(flag) + 1] == value
    assert "--allow-network" in tokens and "--discover-active" in tokens
    assert not any(token in tokens for token in ("--wallet", "--asset-id", "--condition-id"))
    contract = " ".join(
        (ROOT / "docs/research_platform_runtime_baseline_contract.md").read_text(encoding="utf-8").split()
    )
    assert "--output-db local_data/" not in contract
    assert "S10-DEPLOY-01R" in contract and "superseded for every future host activation" in contract
    assert "real directory (not a symlink)" in contract and "store security policy is unchanged" in contract
    assert "exactly one bounded foreground public smoke" in contract
    assert "grants no generic output-path authority" in contract
