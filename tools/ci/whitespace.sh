#!/usr/bin/env bash
# Whitespace errors and conflict markers in the delta of a push or pull request.
# BASE_REF: pull request base branch. BEFORE_SHA: previous head of a push.
set -euo pipefail
zero=0000000000000000000000000000000000000000
if [[ -n ${BASE_REF:-} ]]; then
    base=$(git merge-base "refs/remotes/origin/$BASE_REF" HEAD)
elif [[ -n ${BEFORE_SHA:-} && $BEFORE_SHA != "$zero" ]] &&
    git merge-base --is-ancestor "$BEFORE_SHA" HEAD 2>/dev/null; then
    base=$BEFORE_SHA
else
    # New branch, rewritten history or manual run: everything since main.
    base=$(git merge-base refs/remotes/origin/main HEAD)
fi
printf 'Delta %s..%s\n' "$base" "$(git rev-parse HEAD)"
git diff --check "$base" HEAD
