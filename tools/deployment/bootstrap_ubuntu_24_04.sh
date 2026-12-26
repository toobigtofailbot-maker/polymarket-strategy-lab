#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 027

# BEGIN_FIRST_DEPLOY_VERIFY_STAGING
# S10-DEPLOY-EXEC-01: installed units use ExecStart=/opt/polymarket/current/.venv/bin/python, which
# systemd-analyze verify requires to resolve. On a first deployment (no current link yet) the link
# is staged to the already-verified target release only for unit verification and is always removed
# again on PASS or FAIL; the governed atomic current switch later remains the only activation. An
# existing current link is never replaced for verification.
current_link=/opt/polymarket/current
staged_current_target=""

cleanup_staged_current() {
  if [[ -n $staged_current_target ]]; then
    if [[ -L $current_link && "$(readlink "$current_link")" == "$staged_current_target" ]]; then
      rm -f "$current_link"
    fi
    staged_current_target=""
  fi
}

fail() {
  cleanup_staged_current
  printf '{"status":"FAILED","error_code":"%s"}\n' "$1"
  exit 1
}

stage_current_for_verify() {
  local release=$1
  if [[ -e $current_link || -L $current_link ]]; then
    return 0
  fi
  ln -s "$release" "$current_link" || fail HOST_SETUP_FAILED
  staged_current_target=$release
}
# END_FIRST_DEPLOY_VERIFY_STAGING

# BEGIN_RELEASE_ACTIVATION_INSTALL
# S10-DEPLOY-EXEC-01 repair (real Phase-B defects RELEASE_FILE_SET_MISMATCH and
# RUNTIME_VENV_NOT_EXECUTABLE): the immutable target release is never the pip build workspace.
# The package is installed from a disposable copy of the already-verified pristine incoming
# release, which is removed on PASS and (via the EXIT trap) on every FAIL. The installed release
# is then normalized root-owned and runtime-readable/executable but never runtime-writable, and
# the runtime user must execute the venv interpreter and resolve the project before activation.
install_source_dir=""

cleanup_install_source() {
  if [[ -n $install_source_dir ]]; then
    if [[ $install_source_dir == /tmp/polymarket-install-source.* && -d $install_source_dir ]]; then
      rm -rf -- "$install_source_dir"
    fi
    install_source_dir=""
  fi
}

install_package_from_disposable_source() {
  local pristine=$1
  local target=$2
  install_source_dir=$(mktemp -d /tmp/polymarket-install-source.XXXXXXXX 2>/dev/null) || fail HOST_SETUP_FAILED
  cp -a --no-preserve=ownership "$pristine/." "$install_source_dir/" >/dev/null 2>&1 || fail HOST_SETUP_FAILED
  [[ ! -e $install_source_dir/.git ]] || fail RELEASE_DIR_INVALID
  "$target/.venv/bin/python" -m pip install --disable-pip-version-check "$install_source_dir" \
    >/dev/null 2>&1 || fail PACKAGE_INSTALL_FAILED
  cleanup_install_source
}

normalize_runtime_permissions() {
  local target=$1
  chmod -R go+rX,go-w "$target" >/dev/null 2>&1 || fail HOST_SETUP_FAILED
}

verify_runtime_user_exec() {
  local target=$1
  (cd / && runuser -u polymarket -- "$target/.venv/bin/python" -I -c \
    'import importlib.metadata as metadata; metadata.version("polymarket-strategy-lab")') \
    >/dev/null 2>&1 || fail RUNTIME_VENV_NOT_EXECUTABLE
}

cleanup_on_exit() {
  cleanup_staged_current
  cleanup_install_source
}
# END_RELEASE_ACTIVATION_INSTALL

run_or_fail() {
  local error_code=$1
  shift
  "$@" >/dev/null 2>&1 || fail "$error_code"
}

run_capture_or_fail() {
  local error_code=$1
  local output_path=$2
  shift 2
  "$@" >"$output_path" 2>/dev/null || fail "$error_code"
}

trap 'fail UNEXPECTED_OPERATION_FAILED' ERR
trap cleanup_on_exit EXIT

release_dir=""
expected_sha=""
ssh_port=""
while (($#)); do
  case "$1" in
    --release-dir)
      [[ $# -ge 2 ]] || fail ARGUMENT_REQUIRED
      release_dir=$2
      shift 2
      ;;
    --expected-sha)
      [[ $# -ge 2 ]] || fail ARGUMENT_REQUIRED
      expected_sha=$2
      shift 2
      ;;
    --ssh-port)
      [[ $# -ge 2 ]] || fail ARGUMENT_REQUIRED
      ssh_port=$2
      shift 2
      ;;
    *) fail UNKNOWN_ARGUMENT ;;
  esac
done

[[ $EUID -eq 0 ]] || fail ROOT_REQUIRED
[[ -n $release_dir && -d $release_dir ]] || fail RELEASE_DIR_INVALID
[[ $expected_sha =~ ^[0-9a-f]{40}$ ]] || fail EXPECTED_SHA_INVALID
[[ $ssh_port =~ ^[0-9]+$ ]] || fail SSH_PORT_INVALID
((ssh_port >= 1 && ssh_port <= 65535)) || fail SSH_PORT_INVALID

[[ -r /etc/os-release ]] || fail HOST_SETUP_FAILED
# shellcheck disable=SC1091
source /etc/os-release || fail HOST_SETUP_FAILED
[[ ${ID:-} == ubuntu && ${VERSION_ID:-} == 24.04 ]] || fail UBUNTU_24_04_REQUIRED
machine_arch=$(uname -m 2>/dev/null) || fail HOST_SETUP_FAILED
[[ $machine_arch == x86_64 ]] || fail X86_64_REQUIRED
# S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01: the unit ceilings of this release need a C16G host. A smaller one is
# refused here, before any change, and keeps its older release.
cpu_count=$(nproc 2>/dev/null) || fail HOST_SETUP_FAILED
((cpu_count >= 6)) || fail CPU_FLOOR_NOT_MET
mem_kib=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo 2>/dev/null) || fail HOST_SETUP_FAILED
((mem_kib >= 15360000)) || fail MEMORY_FLOOR_NOT_MET
opt_disk_kib=$(df -Pk /opt 2>/dev/null | awk 'NR==2 {print $2}') || fail HOST_SETUP_FAILED
state_disk_kib=$(df -Pk /var 2>/dev/null | awk 'NR==2 {print $2}') || fail HOST_SETUP_FAILED
((opt_disk_kib >= 73400320 && state_disk_kib >= 73400320)) || fail DISK_FLOOR_NOT_MET

for command_name in python3 systemctl systemd-analyze timedatectl ufw realpath runuser mktemp; do
  command -v "$command_name" >/dev/null || fail REQUIRED_COMMAND_UNAVAILABLE
done
ntp_state=$(timedatectl show --property=NTPSynchronized --value 2>/dev/null) || fail HOST_SETUP_FAILED
[[ $ntp_state == yes ]] || fail NTP_NOT_SYNCHRONIZED

run_capture_or_fail RELEASE_VERIFY_FAILED /tmp/polymarket-release-verify.json \
  python3 "$release_dir/tools/deployment/runtime_baseline.py" verify-release \
  --release-dir "$release_dir" \
  --expected-sha "$expected_sha"

# Validate every firewall operation before changing firewall state. The explicit
# SSH allow is then installed before deny-by-default is enabled.
run_or_fail FIREWALL_APPLY_FAILED ufw --dry-run allow "${ssh_port}/tcp"
run_or_fail FIREWALL_APPLY_FAILED ufw --dry-run default deny incoming
run_or_fail FIREWALL_APPLY_FAILED ufw --dry-run default allow outgoing
run_capture_or_fail FIREWALL_APPLY_FAILED /tmp/polymarket-ufw-added-before.txt ufw show added
run_or_fail FIREWALL_PREEXISTING_RULE_CONFLICT \
  python3 "$release_dir/tools/deployment/runtime_baseline.py" verify-firewall \
  --status-file /tmp/polymarket-ufw-added-before.txt --ssh-port "$ssh_port" --allow-empty

getent group polymarket >/dev/null 2>&1 || run_or_fail HOST_SETUP_FAILED groupadd --system polymarket
if ! id -u polymarket >/dev/null 2>&1; then
  run_or_fail HOST_SETUP_FAILED useradd \
    --system --gid polymarket --home-dir /var/lib/polymarket \
    --shell /usr/sbin/nologin polymarket
fi

run_or_fail HOST_SETUP_FAILED install -d -o root -g root -m 0755 /opt/polymarket /opt/polymarket/releases
run_or_fail HOST_SETUP_FAILED install -d -o polymarket -g polymarket -m 0750 \
  /var/lib/polymarket \
  /var/lib/polymarket/local_data \
  /var/lib/polymarket/telemetry \
  /var/lib/polymarket/backups \
  /var/lib/polymarket/restore_drills \
  /var/lib/polymarket/execution_host \
  /var/log/polymarket
run_or_fail HOST_SETUP_FAILED install -d -o root -g root -m 0755 /etc/polymarket /etc/polymarket/deployment
# S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01: cycle state root, native research memory and admitted sources
# (service-owned), and the owner-only pilot record directory (root-owned; the service can only read it).
run_or_fail HOST_SETUP_FAILED install -d -o polymarket -g polymarket -m 0750 \
  /var/lib/polymarket/research_ops \
  /var/lib/polymarket/local_data/research_memory \
  /var/lib/polymarket/local_data/research_sources \
  /var/lib/polymarket/local_data/source_receipts
run_or_fail HOST_SETUP_FAILED install -d -o root -g root -m 0755 /etc/polymarket/research-pilot

target_release="/opt/polymarket/releases/$expected_sha"
if [[ ! -e $target_release ]]; then
  run_or_fail HOST_SETUP_FAILED cp -a --no-preserve=ownership "$release_dir" "$target_release"
  run_or_fail RELEASE_VERIFY_FAILED \
    python3 "$target_release/tools/deployment/runtime_baseline.py" verify-release \
    --release-dir "$target_release" --expected-sha "$expected_sha"
else
  run_or_fail RELEASE_VERIFY_FAILED python3 "$release_dir/tools/deployment/runtime_baseline.py" verify-release \
    --release-dir "$target_release" --expected-sha "$expected_sha" \
    --allow-activation-artifacts
fi
[[ -f $target_release/DEPLOYMENT_MANIFEST.json ]] || fail RELEASE_TARGET_INVALID
run_or_fail HOST_SETUP_FAILED chown -R root:root "$target_release"
run_or_fail HOST_SETUP_FAILED chmod -R go-w "$target_release"
if [[ -L $target_release/local_data ]]; then
  local_data_target=$(realpath "$target_release/local_data" 2>/dev/null) || fail HOST_SETUP_FAILED
  [[ $local_data_target == /var/lib/polymarket/local_data ]] || fail RELEASE_TARGET_INVALID
else
  run_or_fail HOST_SETUP_FAILED ln -s /var/lib/polymarket/local_data "$target_release/local_data"
fi

if [[ ! -x $target_release/.venv/bin/python ]]; then
  run_or_fail PYTHON_ENV_SETUP_FAILED python3 -m venv "$target_release/.venv"
fi
if ! "$target_release/.venv/bin/python" -c \
  'import importlib.metadata as metadata; metadata.version("polymarket-strategy-lab")' \
  >/dev/null 2>&1; then
  install_package_from_disposable_source "$release_dir" "$target_release"
fi
run_or_fail PACKAGE_CHECK_FAILED "$target_release/.venv/bin/python" -m pip check
normalize_runtime_permissions "$target_release"
verify_runtime_user_exec "$target_release"
run_or_fail HOST_SETUP_FAILED chmod -R a-w "$target_release"
run_or_fail POST_INSTALL_RELEASE_VERIFY_FAILED python3 "$release_dir/tools/deployment/runtime_baseline.py" \
  verify-release --release-dir "$target_release" --expected-sha "$expected_sha" \
  --allow-activation-artifacts

for unit in \
  polymarket-research.slice \
  polymarket-critical.slice \
  polymarket-execution-critical-probe.service \
  polymarket-host-telemetry.service \
  polymarket-host-telemetry.timer \
  polymarket-research-cycle.service \
  polymarket-research-cycle.timer \
  polymarket-source-broker.service \
  polymarket-source-broker.timer \
  polymarket-research.target; do
  run_or_fail SYSTEMD_INSTALL_FAILED install -o root -g root -m 0644 \
    "$target_release/tools/deployment/systemd/$unit" \
    "/etc/systemd/system/$unit"
done

stage_current_for_verify "$target_release"
run_or_fail SYSTEMD_VERIFY_FAILED systemd-analyze verify \
  /etc/systemd/system/polymarket-research.slice \
  /etc/systemd/system/polymarket-critical.slice \
  /etc/systemd/system/polymarket-execution-critical-probe.service \
  /etc/systemd/system/polymarket-host-telemetry.service \
  /etc/systemd/system/polymarket-host-telemetry.timer \
  /etc/systemd/system/polymarket-research-cycle.service \
  /etc/systemd/system/polymarket-research-cycle.timer \
  /etc/systemd/system/polymarket-source-broker.service \
  /etc/systemd/system/polymarket-source-broker.timer \
  /etc/systemd/system/polymarket-research.target
cleanup_staged_current

run_or_fail FIREWALL_APPLY_FAILED ufw allow "${ssh_port}/tcp"
run_or_fail FIREWALL_APPLY_FAILED ufw default deny incoming
run_or_fail FIREWALL_APPLY_FAILED ufw default allow outgoing
run_or_fail FIREWALL_APPLY_FAILED ufw --force enable
run_capture_or_fail FIREWALL_APPLY_FAILED /tmp/polymarket-ufw-status-after.txt ufw status
run_or_fail FIREWALL_NOT_SSH_ONLY \
  python3 "$release_dir/tools/deployment/runtime_baseline.py" verify-firewall \
  --status-file /tmp/polymarket-ufw-status-after.txt --ssh-port "$ssh_port"

run_or_fail HOST_SETUP_FAILED ln -sfn "$target_release" /opt/polymarket/.current-new
run_or_fail HOST_SETUP_FAILED mv -Tf /opt/polymarket/.current-new /opt/polymarket/current
run_or_fail SERVICE_ACTIVATION_FAILED systemctl daemon-reload
run_or_fail SERVICE_ACTIVATION_FAILED systemctl enable --now polymarket-host-telemetry.timer polymarket-research.target
run_or_fail SERVICE_ACTIVATION_FAILED systemctl is-active --quiet polymarket-host-telemetry.timer
run_or_fail SERVICE_ACTIVATION_FAILED systemctl is-active --quiet polymarket-research.target
# S10-DEPLOY-EXEC-01: the non-economic critical probe is installed and verified but never
# enabled or started by bootstrap. Only a separately authorized host proof may start it.
run_or_fail SERVICE_ACTIVATION_FAILED systemctl disable --now polymarket-execution-critical-probe.service
if systemctl is-enabled --quiet polymarket-execution-critical-probe.service; then
  fail CRITICAL_PROBE_UNEXPECTEDLY_ENABLED
fi
if systemctl is-active --quiet polymarket-execution-critical-probe.service; then
  fail CRITICAL_PROBE_UNEXPECTEDLY_ACTIVE
fi

run_capture_or_fail HOST_MANIFEST_FAILED /tmp/polymarket-host-manifest.json \
  /opt/polymarket/current/.venv/bin/python \
  /opt/polymarket/current/tools/deployment/runtime_baseline.py host-manifest \
  --active-release /opt/polymarket/current \
  --output /etc/polymarket/deployment/HOST_MANIFEST.json

printf '{"status":"BOOTSTRAP_COMPLETE","repo_sha":"%s","research_only":true,"telemetry_timer":"active","critical_probe":"installed_inactive","firewall":"ssh_only_inbound"}\n' "$expected_sha"
