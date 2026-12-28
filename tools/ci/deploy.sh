#!/bin/bash
# Run only on a dedicated machine with systemd and a disposable Docker daemon.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
[[ $EUID == 0 && ( ${RUNNER_ENVIRONMENT:-} == github-hosted || -e /.dockerenv ) ]]
[[ $(ps -p 1 -o comm=) == systemd && -z $(docker ps -aq) ]]
scenario=${1:?expected A, B, C, artifacts, or history}
output=${2:?expected evidence directory}
[[ $output = /* ]]
if [[ $scenario == [ABC] && ! /proc/self/ns/net -ef /run/netns/clarus-lab ]]; then
    exec bash tools/ci/lab-network.sh bash "$PWD/tools/ci/deploy.sh" "$scenario" "$output"
fi
mkdir -p "$output"
git config --global --add safe.directory "$PWD"
commit=$(git rev-parse HEAD)

build_oci() {
    local ref=$1 name=$2 repo=$3 identity epoch created digest context
    identity=$(git rev-parse "$ref^{commit}")
    epoch=$(git show -s --format=%ct "$identity")
    created=$(date -u -d "@$epoch" +%FT%TZ)
    context=$(mktemp -d)
    git archive "$identity" | tar -x -C "$context"
    docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
        --tag "$repo:$name" --build-arg "VCS_REF=$identity" \
        --build-arg "SOURCE_DATE_EPOCH=$epoch" --build-arg "IMAGE_CREATED=$created" \
        --output "type=oci,dest=$output/$name.oci.tar,rewrite-timestamp=true" "$context" >&2
    rm -r "$context"
    digest=$(tar -xOf "$output/$name.oci.tar" index.json |
        python3 -c 'import json,sys; (image,) = json.load(sys.stdin)["manifests"]; print(image["digest"])')
    docker image load --input "$output/$name.oci.tar" >&2
    docker image inspect "$repo@$digest" >/dev/null
    printf '%s %s %s\n' "$identity" "$digest" "$created" > "$output/$name.identity"
    (cd "$output" && sha256sum "$name.oci.tar" > "$name.oci.sha256")
}

if ! docker info --format '{{json .DriverStatus}}' | grep -q 'io.containerd.snapshotter.v1'; then
    python3 - <<'PY'
import json
from pathlib import Path
config = Path("/etc/docker/daemon.json")
data = json.loads(config.read_text()) if config.exists() else {}
data.setdefault("features", {})["containerd-snapshotter"] = True
config.parent.mkdir(exist_ok=True)
config.write_text(json.dumps(data))
PY
    # This start must not count towards the limit of 3 in 60 s.
    systemctl reset-failed docker.service
    if ! systemctl restart docker.service; then
        systemctl show -p Result,ActiveState,SubState,ExecMainStatus,NRestarts docker.service >&2 || true
        journalctl -u docker.service -o short-iso --no-pager -n 40 >&2 || true
        exit 1
    fi
fi

repository=localhost/clarus-c7
if [[ $scenario == history ]]; then
    mkdir -p "$output/A" "$output/B"
    shared_output=$output
    output="$shared_output/A"
    build_oci be02978 N-1 "$repository"
    output="$shared_output/B"
    build_oci 5a791b2 N-1 "$repository"
    exit 0
fi
case "$scenario" in
    A) historic=be02978 ;;
    B) historic=5a791b2 ;;
    C|artifacts) historic= ;;
    *) exit 2 ;;
esac
if [[ -n ${CLARUS_C7_IMPORT:-} ]]; then
    # Import the same previously built OCI bytes into a fresh daemon.
    (cd "$CLARUS_C7_IMPORT" && sha256sum -c N.oci.sha256)
    if [[ ! "$CLARUS_C7_IMPORT/N.identity" -ef "$output/N.identity" ]]; then
        cp "$CLARUS_C7_IMPORT"/N.{identity,oci.sha256} "$output/"
    fi
    docker image load --input "$CLARUS_C7_IMPORT/N.oci.tar"
else
    docker buildx inspect --bootstrap
    build_oci "$commit" N "$repository"
fi
read -r image_commit digest created < "$output/N.identity"
[[ $image_commit == "$commit" ]]
if [[ -n ${CLARUS_C7_IMPORT:-} && $scenario != artifacts ]]; then
    cp -r "$CLARUS_C7_IMPORT/N-release" "$output/"
    cp "$CLARUS_C7_IMPORT/N-release.sha256" "$output/"
    read -r fingerprint < "$output/N-release.sha256"
else
    fingerprint=$(python3 tools/ci/release.py build --commit "$commit" --repository "$repository" \
        --image "$digest" --version development --created "$created" "$output/N-release")
    printf '%s\n' "$fingerprint" > "$output/N-release.sha256"
fi
python3 tools/ci/release.py verify "$output/N-release" --manifest-sha256 "$fingerprint"
python3 - "$output/N-release/manifest.json" "$commit" "$digest" "$created" <<'PY'
import json
import sys
from pathlib import Path
path, commit, digest, created = sys.argv[1:]
manifest = json.loads(Path(path).read_bytes())
if (manifest["commit"], manifest["image"], manifest["created"]) != (commit, digest, created):
    raise SystemExit("Imported release does not describe the imported OCI image")
PY
if [[ $scenario == artifacts ]]; then
    exit 0
fi
if [[ -n $historic ]]; then
    if [[ -n ${CLARUS_C7_HISTORY:-} ]]; then
        history="$CLARUS_C7_HISTORY/$scenario"
        (cd "$history" && sha256sum -c N-1.oci.sha256)
        readonly historical_commit=$(git rev-parse "$historic^{commit}")
        read -r image_commit _ < "$history/N-1.identity"
        [[ $image_commit == "$historical_commit" ]]
        cp "$history"/N-1.{identity,oci.sha256} "$output/"
        docker image load --input "$history/N-1.oci.tar"
    else
        build_oci "$historic" N-1 "$repository"
    fi
fi
python3 tools/ci/deploy-lab.py "$scenario" "$repository" "$output"
