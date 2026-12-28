#!/usr/bin/env bash
# Requires a running disposable P4 stack whose document queue has been drained.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
project=${1:?Disposable project name required}
input=${2:?Private input directory from prepare.py required}
evidence=${3:?Fresh external evidence directory required}
[[ $project =~ ^clarus-bk024-p4-[a-z0-9]+(-[a-z0-9]+)*$ ]]
[[ $input == /tmp/clarus-bk024-p4-input.* && -f $input/compose.env ]]
[[ $evidence == /tmp/* && ! -e $evidence ]]
mkdir "$evidence"
mkdir -m 0777 "$evidence/timing"
unset COMPOSE_PROFILES

cat > "$evidence/workload.yaml" <<EOF_SETTINGS
services:
  worker:
    restart: "no"
    environment:
      DJANGO_SETTINGS_MODULE: workload_settings
      CLARUS_P4_TEST_VISIBILITY: "20"
    volumes:
      - "$PWD/deploy/bk024-p4/workload_settings.py:/app/workload_settings.py:ro"
      - "$evidence/timing:/run/p4-timing"
EOF_SETTINGS

compose() {
    docker compose --env-file "$input/compose.env" -p "$project" \
        -f compose.yaml -f compose.bk024-p4.yaml "$@"
}
timed_worker() {
    compose -f "$evidence/workload.yaml" "$@"
}
probe() {
    compose run --rm -T --no-deps --user "$(id -u):$(id -g)" -e PYTHONPATH=/app \
        -v "$input/compose.env:/run/p4-probe.env:ro" \
        -v "$PWD/deploy/bk024-p4:/opt/p4:ro" api python /opt/p4/probes.py "$@"
}
worker_id() {
    local id label
    id=$(timed_worker ps --all --quiet worker)
    label=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}/{{index .Config.Labels "com.docker.compose.service"}}' "$id")
    [[ $label == "$project/worker" ]]
    printf '%s\n' "$id"
}
marker() {
    for ((i=0;i<530;i++)); do
        [[ ! -s "$evidence/timing/$1" ]] || return 0
        sleep .1
    done
    return 1
}
show_queue() {
    probe queue-state > "$evidence/$1.json"
    tail -1 "$evidence/$1.json"
}

before=$(show_queue before)
[[ $before == *'"queued": 0, "unacked": [], "unacked_index": 0'* ]]
timed_worker up --no-build -d --no-deps worker
probe workload SMALL 1 > "$evidence/small.log"
probe workload MEDIUM 64 > "$evidence/medium.log" &
medium=$!
probe workload LONG 1200 > "$evidence/long.log" &
long=$!
wait "$medium"
wait "$long"
probe workload RETRY 1 > "$evidence/retry.log"
marker P4-RETRY.resumed

probe workload TERM 16 > "$evidence/term.log" &
term_probe=$!
marker P4-TERM.started
term_worker=$(worker_id)
date +%s.%N > "$evidence/term-sent"
docker kill --signal TERM "$term_worker" >/dev/null
sleep 4
: > "$evidence/timing/P4-TERM.release"
[[ $(docker wait "$term_worker") == 0 ]]
date +%s.%N > "$evidence/term-exited"
wait "$term_probe"
docker logs "$term_worker" > "$evidence/term-worker.log" 2>&1
show_queue after-term
timed_worker start worker

probe workload KILL 1200 > "$evidence/kill.log" &
kill_probe=$!
marker P4-KILL.started
show_queue before-kill
kill_worker=$(worker_id)
date +%s.%N > "$evidence/kill-sent"
docker kill --signal KILL "$kill_worker" >/dev/null
[[ $(docker wait "$kill_worker") == 137 ]]
date +%s.%N > "$evidence/kill-exited"
docker logs "$kill_worker" > "$evidence/kill-worker-before-restart.log" 2>&1
show_queue after-kill
timed_worker start worker
wait "$kill_probe"
marker P4-KILL.resumed
show_queue after-redelivery
docker logs "$kill_worker" > "$evidence/kill-worker-after-restart.log" 2>&1
python3 - "$evidence" <<'PY_TIMING'
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
started = json.loads((root / "timing/P4-KILL.started").read_text())
resumed = json.loads((root / "timing/P4-KILL.resumed").read_text())
assert started["task_id"] == resumed["task_id"]
assert resumed["redelivered"] and started["task_retries"] == resumed["task_retries"] == 0

for phase in ("before-kill", "after-kill"):
    state = json.loads((root / (phase + ".json")).read_text().splitlines()[-1])
    assert [entry["id"] for entry in state["unacked"]] == [started["task_id"]]
    assert state["unacked_index"] == 1

for phase in ("after-term", "after-redelivery"):
    state = json.loads((root / (phase + ".json")).read_text().splitlines()[-1])
    assert state["queued"] == state["unacked_index"] == 0 and not state["unacked"]

retry = json.loads((root / "timing/P4-RETRY.resumed").read_text())
initial = json.loads((root / "timing/P4-RETRY.started").read_text())
assert retry["task_id"] == initial["task_id"]
assert retry["task_retries"] == initial["task_retries"] + 1
PY_TIMING
compose up --no-build -d --no-deps worker
printf 'Synthetic workload evidence in %s\n' "$evidence"
