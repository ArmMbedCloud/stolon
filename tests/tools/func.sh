#!/usr/bin/env bash
# Driver of the functional suite: the func-* make targets call it. Usage: tests/tools/func.sh <command> [args]
#
# TARGET_IMAGE  image with the four binaries in /usr/local/bin (default: this source built by the root Dockerfile)
# TARGET        file name in tests/targets without .toml (default: local)
# CASES         comma-separated test files without test_ (default: all)
# K             pytest -k expression
# WORKERS       parallel cases (default: 4)
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$ROOT"
ID=$(printf %s "$ROOT" | cksum | cut -d' ' -f1)
PROJECT=stolon-func-$ID
# The engine's own builder keeps built images on the engine; a selected docker-container builder would not.
BUILDX_BUILDER=$(docker context show)
export BUILDX_BUILDER FUNC_IMAGE_PREFIX=stolon-func-$ID COMPOSE_PARALLEL_LIMIT=2
# Marks the containers that this script starts outside of Compose.
LABEL=stolon.func=$PROJECT
TARGET=${TARGET:-local}
# An ignored directory for cases that this repository does not publish.
PRIVATE=tests/functional/private
RESULTS=tests/results

die() { echo "error: $*" >&2; exit 1; }
say() { echo "==> $*" >&2; }

REFUSED='Session open refused|error during connect|failed to dial gRPC|failed to list workers|client version .* is too new|no active session for'
# The engine is reached over SSH, and its server refuses sessions past a limit. A refused session never ran the command.
dk() {
    local err rc try
    err=$(mktemp)
    for try in {1..30}; do
        rc=0
        docker "$@" 2>"$err" <"${DK_STDIN:-/dev/null}" || rc=$?
        if [[ $rc -ne 0 ]] && grep -qE "$REFUSED" "$err"; then
            sleep 3; continue
        fi
        break
    done
    cat "$err" >&2; rm -f "$err"
    return $rc
}
compose() { dk compose -p "$PROJECT" -f tests/stack/compose.yml --progress quiet "$@"; }
runner() { dk exec "$PROJECT-${RUNNER:-runner}-1" "$@"; }
runner_in() { # stdin is a file, so a retry reads it again
    local file=$1; shift
    DK_STDIN=$file dk exec -i "$PROJECT-${RUNNER:-runner}-1" "$@"
}

listed() { git ls-files -co --exclude-standard -- "$@" | while read -r f; do [[ ! -e $f ]] || echo "$f"; done; }
context() { # the files an image build needs, as a tar on stdout: committed or not, never ignored ones
    listed "$@" | COPYFILE_DISABLE=1 tar --no-mac-metadata --no-xattrs -cf - -T - 2>/dev/null
}
build() { # <dockerfile> <target> <tag> <paths> [build args]
    local file=$1 target=$2 tag=$3 paths=$4 ctx; shift 4
    ctx=$(mktemp)
    # shellcheck disable=SC2086
    context $paths >"$ctx"
    local rc=0
    DK_STDIN=$ctx dk build -q --platform linux/amd64 -f "$file" ${target:+--target "$target"} -t "$tag" "$@" - >&2 || rc=$?
    rm -f "$ctx"
    return $rc
}
source_image() {
    if [[ -n ${TARGET_IMAGE:-} ]]; then echo "$TARGET_IMAGE"; return; fi
    build Dockerfile runtime "$FUNC_IMAGE_PREFIX/bin:local" 'Dockerfile go.mod go.sum cmd internal'
    echo "$FUNC_IMAGE_PREFIX/bin:local"
}
STACK_FILES='tests/stack tests/requirements.txt'
images() {
    local bin; bin=$(source_image)
    say "target image $bin"
    build tests/stack/Dockerfile runner "$FUNC_IMAGE_PREFIX/runner:local" "$STACK_FILES" --build-arg "TARGET_IMAGE=$bin"
    [[ ! -f $PRIVATE/env.sh ]] || private_image "$FUNC_IMAGE_PREFIX/runner:local"
    build tests/stack/Dockerfile kube "$FUNC_IMAGE_PREFIX/kube:local" "$STACK_FILES" --build-arg "TARGET_IMAGE=$bin"
}
cover_images() {
    local files='go.mod go.sum cmd internal tests/coverage'
    build tests/coverage/Dockerfile tools "$FUNC_IMAGE_PREFIX/covertools:local" "$files"
    build tests/coverage/Dockerfile runtime "$FUNC_IMAGE_PREFIX/bin:cover" "$files"
    build tests/stack/Dockerfile runner "$FUNC_IMAGE_PREFIX/runner:cover" "$STACK_FILES" --build-arg "TARGET_IMAGE=$FUNC_IMAGE_PREFIX/bin:cover"
    [[ ! -f $PRIVATE/env.sh ]] || private_image "$FUNC_IMAGE_PREFIX/runner:cover"
}
sync_suite() { # copy the suite into the runner
    local tmp; tmp=$(mktemp -d)
    mkdir "$tmp/suite"
    listed tests doc/cluster_spec.md | grep -vE '^tests/(integration|expected|reports)/' | COPYFILE_DISABLE=1 tar -cf - -T - | tar -C "$tmp/suite" -xf -
    [[ ! -f $PRIVATE/env.sh ]] || private_files "$tmp/suite"
    COPYFILE_DISABLE=1 tar --no-mac-metadata --no-xattrs -C "$tmp/suite" -cf "$tmp/suite.tar" .
    runner_in "$tmp/suite.tar" sh -c 'rm -rf /suite/* && tar -C /suite -xmf -'
    rm -rf "$tmp"
}
up() {
    images
    COMPOSE_PROFILES=kv,kube,cover compose down --volumes --remove-orphans >/dev/null
    COMPOSE_PROFILES=kv,kube compose up -d --pull missing
    sync_suite
    runner python3 -m tests.functional.harness.ready
}
down() {
    local left; left=$(dk ps -aq --filter "label=$LABEL") # a dropped connection can leave one behind
    # shellcheck disable=SC2086
    [[ -z $left ]] || dk rm -f $left >/dev/null
    COMPOSE_PROFILES=kv,kube,cover compose down --volumes --remove-orphans
    [[ -z $(COMPOSE_PROFILES=kv,kube,cover compose ps -aq) ]] || die "containers remain"
    [[ -z $(dk volume ls -q --filter "name=^${PROJECT}_") ]] || die "volumes remain"
    say "stack is down"
}
detached() { # run a command in the runner detached and follow its log, so a dropped connection cannot end it
    local run=/data/run-$$ n=0 rc='' chunk TMP_CMD; TMP_CMD=$(mktemp)
    runner mkdir -p "$run"
    printf '%s\n' "$*" >"$TMP_CMD"
    runner_in "$TMP_CMD" sh -c "cat >$run/cmd; nohup sh -c 'bash $run/cmd >$run/log 2>&1; echo \$? >$run/rc' >/dev/null 2>&1 &"
    while [[ -z $rc ]]; do
        sleep 8
        rc=$(runner sh -c "cat $run/rc 2>/dev/null || true" 2>/dev/null) || rc=''
        chunk=$(runner sh -c "tail -c +$((n + 1)) $run/log; echo x" 2>/dev/null) || continue
        chunk=${chunk%x}
        printf %s "$chunk"
        n=$((n + $(printf %s "$chunk" | wc -c)))
    done
    rm -f "$TMP_CMD"
    return "$rc"
}
fetch() { # <directory in the runner> <directory here>
    local tmp; tmp=$(mktemp)
    rm -rf "$2"; mkdir -p "$2"
    runner sh -c "mkdir -p $1 && tar -C $1 -cf - ." >"$tmp"
    tar -C "$2" -xf "$tmp"; rm -f "$tmp"
}
selection() { # CASES to pytest paths
    local c
    if [[ -z ${CASES:-} ]]; then echo tests/functional; return; fi
    for c in ${CASES//,/ }; do [[ -f $PRIVATE/test_$c.py ]] && echo "$PRIVATE/test_$c.py" || echo "tests/functional/test_$c.py"; done | tr '\n' ' '
}
run_tests() { # [set name for results]
    local name=${1:-$TARGET} rc=0 k=''
    [[ -z ${K:-} ]] || k="-k \"$K\""
    sync_suite
    runner mkdir -p "${COVERDIR:-/coverage/functional}"
    detached "cd /suite && rm -rf tests/results && GOCOVERDIR=${COVERDIR:-/coverage/functional} TARGET=$TARGET python3 -m pytest -q -c tests/pytest.ini -n ${WORKERS:-4} $k $(selection)" || rc=$?
    if [[ -n ${CASES:-}${K:-} ]]; then # a partial run replaces only its own results
        local tmp; tmp=$(mktemp -d); fetch /suite/tests/results "$tmp/new"; mkdir -p "$RESULTS/$name"; cp -R "$tmp/new/." "$RESULTS/$name/"; rm -rf "$tmp"
    else
        fetch /suite/tests/results "$RESULTS/$name"
    fi
    return $rc
}

once() { # run a container to its end; every call can be repeated, so a dropped connection loses nothing
    local name=$PROJECT-once-$$ state='' code
    for _ in 1 2 3; do dk container inspect "$name" >/dev/null 2>&1 || dk create --pull never --label "$LABEL" --name "$name" "$@" >/dev/null || true; done
    dk start "$name" >/dev/null
    while [[ $state != exited ]]; do sleep 1; state=$(dk inspect -f '{{.State.Status}}' "$name"); done
    code=$(dk inspect -f '{{.State.ExitCode}}' "$name")
    dk logs "$name"
    dk rm "$name" >/dev/null
    return "$code"
}
go_test() { # the go command of the root Dockerfile's toolchain, on this source; paths in its output name this checkout
    local files='tests/stack/go.Dockerfile go.mod go.sum cmd internal' image
    # shellcheck disable=SC2086
    image=$FUNC_IMAGE_PREFIX/go:$(listed $files | sort | xargs cat | cksum | cut -d" " -f1)
    dk image inspect "$image" >/dev/null 2>&1 || build tests/stack/go.Dockerfile '' "$image" "$files"
    once "$image" go "$@" | sed "s|/src/|$ROOT/|g"
}
pytest_in_runner() { # pytest arguments with paths relative to tests/; the JUnit file is written here
    local a args='' junit='' rc=0 collect=''
    for a in "$@"; do
        case $a in
            --junitxml=*) junit=${a#*=}; a=--junitxml=/data/junit-$$.xml ;;
            --collect-only) collect=1 ;;
        esac
        args+=" $(printf %q "$a")"
    done
    sync_suite
    if [[ -n $collect ]]; then runner bash -c "cd /suite/tests && python3 -m pytest$args"; return; fi
    detached "cd /suite/tests && RESULTS_DIR=/data/results-$$ python3 -m pytest -n ${WORKERS:-4}$args" || rc=$?
    [[ -z $junit ]] || runner cat "/data/junit-$$.xml" >"$junit"
    return $rc
}

cover_report() { # <set>[,<set>...] <directory here>
    local tmp; tmp=$(mktemp)
    dk run --rm --label "$LABEL" -v "${PROJECT}_coverage:/coverage:ro" "$FUNC_IMAGE_PREFIX/covertools:local" "$1" >"$tmp"
    rm -rf "$2"; mkdir -p "$2"; tar -C "$2" -xf "$tmp"; rm -f "$tmp"
    cat "$2/packages.txt"; tail -1 "$2/functions.txt"
}

# shellcheck source=/dev/null
[[ ! -f $PRIVATE/env.sh ]] || source "$PRIVATE/env.sh"

main() { # a function, so that an edit of this file cannot reach a run in progress
local cmd=${1:-} tmp rc args bin
[[ $# -eq 0 ]] || shift
case $cmd in
    up | down | images | cover_images) "$cmd" ;;
    ready) sync_suite; runner python3 -m tests.functional.harness.ready ;;
    sync) sync_suite ;;
    exec) runner "$@" ;;
    go) go_test "$@" ;;
    pytest) pytest_in_runner "$@" ;;
    smoke) CASES=harness run_tests smoke ;;
    test)
        if [[ $TARGET == local ]]; then run_tests; else exec "$PRIVATE/live.sh" "$TARGET"; fi ;;
    baseline)
        run_tests
        if [[ -n ${UPDATE:-} ]]; then
            # An unpublished case leaves no expected result.
            python3 tests/tools/baseline.py "$RESULTS/$TARGET" tests/expected
        fi
        python3 tests/tools/compare.py tests/expected "$RESULTS/$TARGET" --all ;;
    test-attached) # the captured reads of an attached target; every other case reports why it is skipped
        TARGET=$LIVE_TARGET run_tests "$LIVE_TARGET" ;;
    help-dump)
        bin=${TARGET_IMAGE:-$(source_image)}
        tmp=$(mktemp)
        dk run --rm --label "$LABEL" --entrypoint sh "$bin" -c 'for b in stolon-keeper stolon-sentinel stolon-proxy stolonctl; do echo "=== $b"; $b --help; done
            for c in init status spec update promote failkeeper removekeeper clusterdata "clusterdata read" "clusterdata write" register version; do echo "=== stolonctl $c"; stolonctl $c --help; done' >"$tmp"
        cat "$tmp"; rm -f "$tmp" ;;
    inventory-check)
        tmp=$(mktemp -d); args=()
        "$0" help-dump >"$tmp/help"
        if [[ -n ${LIVE:-} ]]; then
            sync_suite
            runner python3 -m tests.functional.harness.dump metrics >"$tmp/metrics"
            runner python3 -m tests.functional.harness.dump defaults >"$tmp/defaults"
            args=(--metrics-file "$tmp/metrics" --defaults-file "$tmp/defaults")
        fi
        rc=0; python3 tests/tools/inventory.py check --help-file "$tmp/help" ${args[@]+"${args[@]}"} ${COMPLETE:+--complete} || rc=$?
        rm -rf "$tmp"; exit $rc ;;
    coverage)
        cover_images
        COMPOSE_PROFILES=kv,kube,cover compose up -d --pull missing runner-cover
        export RUNNER=runner-cover COVERDIR=/coverage/${COVERSET:-functional}
        runner rm -rf "$COVERDIR"
        rc=0; run_tests coverage || rc=$?
        cover_report "${COVERSET:-functional}" "tests/reports/coverage${COVERSET:+-$COVERSET}"
        exit $rc ;;
    coverage-report) cover_report "$@" ;; # <set>[,<set>...] <directory>: the merged report of earlier runs
    *) die "unknown command '$cmd'" ;;
esac
}
main "$@"; exit
