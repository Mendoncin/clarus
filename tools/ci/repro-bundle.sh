#!/bin/bash
# Import the already built OCI image on the dedicated qualification runner.
set -euo pipefail
[[ ${RUNNER_ENVIRONMENT:-} == github-hosted ]]
image=${1:?OCI digest required}
[[ $image =~ ^sha256:[0-9a-f]{64}$ ]]
if ! docker info --format '{{json .DriverStatus}}' | grep -q 'io.containerd.snapshotter.v1'; then
  sudo python3 - <<'PY'
import json
from pathlib import Path
config = Path("/etc/docker/daemon.json")
data = json.loads(config.read_text()) if config.exists() else {}
data.setdefault("features", {})["containerd-snapshotter"] = True
config.parent.mkdir(exist_ok=True)
config.write_text(json.dumps(data))
PY
  sudo systemctl restart docker.service
fi
docker image load --input "$RUNNER_TEMP/image.tar"
commit=$(git rev-parse HEAD)
epoch=$(git show -s --format=%ct HEAD)
created=$(date -u -d "@$epoch" +%FT%TZ)
args=(--commit "$commit" --repository localhost/clarus-release --image "$image" --version development --created "$created")
first=$(python3 tools/ci/release.py build "${args[@]}" "$RUNNER_TEMP/release-a")
second=$(python3 tools/ci/release.py build "${args[@]}" "$RUNNER_TEMP/release-b")
test "$first" = "$second"
cmp "$RUNNER_TEMP/release-a/operations.tar" "$RUNNER_TEMP/release-b/operations.tar"
python3 tools/ci/release.py verify "$RUNNER_TEMP/release-a" --manifest-sha256 "$first" --extract "$RUNNER_TEMP/extracted-release"
