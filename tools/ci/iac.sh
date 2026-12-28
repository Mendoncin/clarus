#!/usr/bin/env bash
# Local validation only. Credentials and user-level provider configuration are
# excluded by creating a fresh home and running with an explicit environment.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
if [[ $# != 2 ]]; then
  echo "Usage: $0 TOOL_DIRECTORY LOG_DIRECTORY" >&2
  exit 2
fi
bin=$(realpath "$1")
logs=$(realpath -m "$2")
mkdir -p "$logs"
: > "$logs/results.txt"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/home" "$work/provider-cache"
touch "$work/tofu.rc"

# The optional local mirror is for already verified provider archives.
if [[ -n ${IAC_PROVIDER_MIRROR:-} ]]; then
  mirror=$(realpath "$IAC_PROVIDER_MIRROR")
  python3 - "$mirror" > "$work/tofu.rc" <<'PY'
import json
import sys
print("provider_installation {")
print("  filesystem_mirror {")
print("    path = " + json.dumps(sys.argv[1]))
print('    include = ["registry.opentofu.org/hashicorp/aws"]')
print("  }")
print("}")
PY
fi

clean=(
  env -i
  "PATH=$bin:/usr/sbin:/usr/bin:/sbin:/bin"
  "HOME=$work/home"
  "TF_CLI_CONFIG_FILE=$work/tofu.rc"
  "TF_PLUGIN_CACHE_DIR=$work/provider-cache"
  PYTHONDONTWRITEBYTECODE=1
  TF_IN_AUTOMATION=1
  TF_INPUT=false
  AWS_EC2_METADATA_DISABLED=true
  AWS_CONFIG_FILE=/dev/null
  AWS_SHARED_CREDENTIALS_FILE=/dev/null
)
run() {
  local name=$1
  shift
  local status
  if "${clean[@]}" "$@" 2>&1 | tee "$logs/$name.log"; then
    printf '%s: PASS\n' "$name" | tee -a "$logs/results.txt"
  else
    status=$?
    printf '%s: FAIL (%s)\n' "$name" "$status" | tee -a "$logs/results.txt"
    return "$status"
  fi
}

cd "$root"
run static python3 tools/ci/iac-policy.py
run fmt tofu fmt -check -recursive infra
for environment in production staging; do
  directory="$root/infra/envs/$environment"
  lock="$directory/.terraform.lock.hcl"
  initial=$(sha256sum "$lock")
  run "$environment-init" tofu -chdir="$directory" init -backend=false -lockfile=readonly -input=false -no-color
  test "$initial" = "$(sha256sum "$lock")"
  run "$environment-validate" tofu -chdir="$directory" validate -no-color
  run "$environment-test" tofu -chdir="$directory" test -no-color
  run "$environment-tflint" tflint --chdir="$directory" --config="$root/infra/.tflint.hcl"
done
run modules-tflint tflint --chdir="$root/infra/modules" --recursive --config="$root/infra/.tflint.hcl"
run effective python3 tools/ci/iac-effective.py "$logs/effective"
run imds python3 tools/ci/iac-imds.py
run disk-images python3 tools/ci/iac-data.py
if [[ $(id -u) == 0 ]]; then
  run disk-loop unshare --mount --propagation private python3 "$root/tools/ci/iac-data.py" --loop
else
  run disk-loop sudo -n unshare --mount --propagation private env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin PYTHONDONTWRITEBYTECODE=1 python3 "$root/tools/ci/iac-data.py" --loop
fi
run mutations python3 tools/ci/iac-mutations.py "$logs/mutations"
run scanner python3 tools/ci/iac-scan.py "$logs/scanner" --plans "$logs/effective"
