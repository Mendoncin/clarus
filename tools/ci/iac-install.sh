#!/usr/bin/env bash
# Install only the approved Linux amd64 release archives, after hash verification.
set -euo pipefail

if [[ $# != 1 || $(uname -s) != Linux || $(uname -m) != x86_64 ]]; then
  echo "Usage on Linux amd64: $0 TOOL_DIRECTORY" >&2
  exit 2
fi
destination=$(realpath -m "$1")
mkdir -p "$destination"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

download() {
  local repo=$1 tag=$2 archive=$3 digest=$4
  if [[ -n ${IAC_RELEASE_ARCHIVES:-} ]]; then
    cp "$IAC_RELEASE_ARCHIVES/$archive" "$work/$archive"
  else
    curl --fail --silent --show-error --location --connect-timeout 30 --max-time 900 \
      --proto '=https' "https://github.com/$repo/releases/download/$tag/$archive" \
      --output "$work/$archive"
  fi
  (cd "$work" && printf '%s  %s\n' "$digest" "$archive" | sha256sum --check --strict)
}

download opentofu/opentofu v1.13.12 tofu_1.13.12_linux_amd64.zip \
  8b3aaaedb04ee0744419d9af85b19f86f7c2e9573c1624bb6cadd3d7ed4634db
unzip -j "$work/tofu_1.13.12_linux_amd64.zip" tofu -d "$work"
install -m 0755 "$work/tofu" "$destination/tofu"

download terraform-linters/tflint v0.66.0 tflint_linux_amd64.zip \
  22be11cadc25cd02401e94c0ccc91aa63467debb8485c2a755d98f4c0a9d1e2e
unzip -j "$work/tflint_linux_amd64.zip" tflint -d "$work"
install -m 0755 "$work/tflint" "$destination/tflint"

download aquasecurity/trivy v0.77.0 trivy_0.77.0_Linux-64bit.tar.gz \
  c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6
tar -xzf "$work/trivy_0.77.0_Linux-64bit.tar.gz" -C "$work" trivy
install -m 0755 "$work/trivy" "$destination/trivy"

"$destination/tofu" version
"$destination/tflint" --version
"$destination/trivy" --version
