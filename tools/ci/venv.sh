#!/usr/bin/env bash
# venv.sh LOCK DESTINATION: a new environment holding exactly the hashed lock.
# No pip or setuptools inside: the EF03 scorer refuses unknown startup components.
set -euo pipefail
lock=${1:?hashed lock required}
destination=${2:?new environment path required}
[[ ! -e $destination ]] || { echo "Refusing to reuse $destination" >&2; exit 1; }
python=${PYTHON:-python}
"$python" -m venv --without-pip "$destination"
"$python" -m pip --python "$destination" install --quiet --no-cache-dir \
    --disable-pip-version-check --require-hashes --only-binary=:all: -r "$lock"
"$python" -m pip --python "$destination" --disable-pip-version-check check
"$destination/bin/python" -VV
if [[ -n ${GITHUB_PATH:-} ]]; then
    printf '%s\n' "$destination/bin" >> "$GITHUB_PATH"
fi
