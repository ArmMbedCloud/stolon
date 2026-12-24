# Statement coverage

`make func-coverage` measures how much of stolon's Go code the functional suite runs. Operation coverage is a separate figure: `make func-ops-coverage` counts the operations of [api-inventory.md](api-inventory.md) that have a passing case.

| Figure | Value |
|--------|-------|
| Functional suite | **82.6 %** (3739 of 4527 statements) |
| Operations with a passing case | **122 of 122** |
| Goal | 50 %, reached |
| Stretch goal | 80 %, reached |

## Method

| Item | Value |
|------|-------|
| Tool | `go build -cover` and `go tool covdata`, the coverage of whole programs |
| Toolchain | Go 1.20.14 in the image `golang:1.20-bullseye`. The product is built with Go 1.14, which has no such coverage |
| Metric | Statement coverage, `-covermode=atomic`. A statement counts once, whatever number of processes ran it |
| Scope | The packages of this repository that the four binaries link: 4527 statements in 18 packages |
| Source | The same `cmd/`, `internal/`, `go.mod` and `go.sum` as the product image |

Each process writes its counters when it ends. A process that a case ends with SIGKILL writes none, so the figure is a lower bound.

`stolon-proxy` has no signal handler and ends by the signal, which skips the counters. The instrumented proxy contains one more file, `tests/coverage/proxy_flush.go.txt`. It writes the counters on SIGTERM and SIGINT and then ends the process by the same signal, so the exit status is the one of the product. `tests/coverage/Dockerfile` copies the file into the build image only.

### Exclusions

| Excluded | Reason |
|----------|--------|
| `internal/mock`, `cmd/stolonctl/cmd/internal/mock` | Test doubles |
| `*_test.go` | Tests |
| `internal/cluster/v0` | No binary imports it |
| `tests/integration`, `scripts/` | Test and release tooling |
| Third-party modules | Not stolon's code |
| `proxy_flush.go.txt` | Belongs to the instrumented build |
| nucloud files | Build tooling |

## Starting coverage

| Suite | Statements | Coverage |
|-------|-----------|----------|
| The Go unit tests in `cmd/` and `internal/` | 882 of 4527 | 19.5 % |
| Functional suite, iteration 0: one keeper, one sentinel and one proxy start, serve a session and end | 1898 of 4527 | 41.9 % |

The unit tests link 4334 of the 4527 statements. The other 193 are in `cmd/proxy/cmd` and the four `main` packages, which no unit test imports; they count as not covered.

[iterations.md](iterations.md) has the figure after each iteration.

## Reports

`tests/reports/coverage/` holds the last full measurement:

| File | Content |
|------|---------|
| `packages.txt` | Covered statements of each package |
| `functions.txt` | The output of `go tool cover -func` |
| `coverage.html` | The source with covered and uncovered blocks |
| `profile.txt` | The merged profile |

## What the suite does not run

| Package | Covered | Not covered | In branches that handle a failed call |
|---------|---------|-------------|-----------------------------------------|
| `internal/postgresql` | 619 of 855 (72.4 %) | 236 | 105 |
| `cmd/keeper/cmd` | 787 of 992 (79.3 %) | 205 | 137 |
| `cmd/sentinel/cmd` | 841 of 939 (89.6 %) | 98 | 15 |
| `internal/store` | 376 of 466 (80.7 %) | 90 | 40 |
| `cmd/stolonctl/cmd` | 489 of 560 (87.3 %) | 71 | 42 |
| `internal/cluster` | 186 of 217 (85.7 %) | 31 | 7 |
| `cmd/proxy/cmd` | 164 of 189 (86.8 %) | 25 | 12 |
| `internal/util` | 40 of 51 (78.4 %) | 11 | 0 |
| `cmd/stolonctl/cmd/register` | 72 of 79 (91.1 %) | 7 | 4 |
| `cmd` | 79 of 85 (92.9 %) | 6 | 6 |
| `internal/common` | 53 of 57 (93.0 %) | 4 | 4 |
| `internal/log` | 14 of 17 (82.4 %) | 3 | 2 |
| `internal/flagutil` | 10 of 11 (90.9 %) | 1 | 0 |
| `cmd/keeper`, `cmd/proxy`, `cmd/sentinel`, `cmd/stolonctl`, `internal/timer` | all | 0 | 0 |

The remainder has these causes:

- **A failed file, process or network call.** Nearly half of the uncovered statements return or log an error of the operating system, PostgreSQL or a store in the middle of an operation. The suite causes failures from outside only: wrong input, lost stores, ended or stopped processes, wrong paths.
- **Code that the binaries never call.** `ParseConnString`, `URLToConnParams` and their helpers in `internal/postgresql/connstring.go`; `parseSynchronousStandbyNames`; `CompareStringSlice`; `Cluster.DeepCopy` and `KeeperInfo.DeepCopy`; `Delete` of both store clients. Only tests call them, or nothing does.
- **Other PostgreSQL versions.** The stack runs PostgreSQL 12. `writeRecoveryConf` serves versions before 12, and `isRestartRequiredUsingPgSettingsContext` serves versions before 9.5.
- **Write conflicts.** `stolonctl` and the Kubernetes store repeat a write when another client changed the record between their read and their write. No case forces such a conflict.
- **Decisions after `convergenceTimeout`.** The sentinel replaces a running database that does not reach its wanted state in time. No case makes a healthy keeper that slow.
