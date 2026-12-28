#!/bin/bash
set -euo pipefail
epoch=$(git show -s --format=%ct HEAD)
docker buildx version
docker buildx create --driver docker-container --use
docker buildx inspect --bootstrap
docker buildx build --no-cache --platform linux/amd64 --provenance=false --sbom=false \
  --tag localhost/clarus-release:development \
  --build-arg "VCS_REF=$(git rev-parse HEAD)" --build-arg "SOURCE_DATE_EPOCH=$epoch" \
  --build-arg "IMAGE_CREATED=$(date -u -d "@$epoch" +%FT%TZ)" \
  --output "type=oci,dest=$RUNNER_TEMP/image.tar,rewrite-timestamp=true" .
index=$(tar -xOf "$RUNNER_TEMP/image.tar" index.json)
digest=$(jq -er '.manifests | select(length == 1) | .[0].digest' <<<"$index")
tar -xOf "$RUNNER_TEMP/image.tar" "blobs/sha256/${digest#sha256:}" | jq '{config,layers}'
echo "digest=$digest" >> "$GITHUB_OUTPUT"
