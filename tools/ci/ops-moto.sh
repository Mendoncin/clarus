#!/bin/bash
# Build the isolated S3 simulator using the existing hashed P5 lock.
set -euo pipefail
context=${1:?private build context}
tag=${2:?local simulator tag}
mkdir -m 700 "$context"
head -1 Dockerfile | sed 's/ AS python$//' > "$context/Dockerfile"
cat >> "$context/Dockerfile" <<'EOF'
COPY requirements-p5-test.lock /tmp/requirements-p5-test.lock
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements-p5-test.lock \
    && python -m pip check
ENTRYPOINT ["moto_server"]
EOF
cp requirements-p5-test.lock "$context/"
docker build -t "$tag" "$context"
