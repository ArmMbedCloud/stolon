# Statement coverage

`make func-coverage` measures how much of stolon's Go code the functional suite runs. Operation coverage is a separate figure: `make func-ops-coverage` counts the operations of [api-inventory.md](api-inventory.md) that have a passing case.

| Figure | Value |
|--------|-------|
| Functional suite | **84.38 %** (3820 of 4527 statements, unrounded 84.3825933289154 %) |
| Operations with a passing case | **122 of 122** |
| Tests | 422 passed, 0 failed, 0 skipped, 0 not run |
| Floor | 65 % unrounded in one full run, met |
| Goal | 80 %, met |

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
| `internal/cluster/v0` | 174 statements. No binary imports it, so no black-box case can run it. With these statements in the scope, the figure is 81.26 % (3820 of 4701) |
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

`tests/reports/coverage-iter8/` holds the last full measurement, and `tests/reports/coverage-iter7/` the one before it:

| File | Content |
|------|---------|
| `packages.txt` | Covered statements of each package |
| `functions.txt` | The output of `go tool cover -func` |
| `coverage.html` | The source with covered and uncovered blocks |
| `profile.txt` | The merged profile |

`tests/reports/coverage/` holds the measurement of pass 6. `make func-coverage` without `COVERSET` writes to that directory.

## What the suite does not run

| Package | Covered | Not covered | In branches that handle a failed call |
|---------|---------|-------------|-----------------------------------------|
| `internal/postgresql` | 625 of 855 (73.1 %) | 230 | 102 |
| `cmd/keeper/cmd` | 815 of 992 (82.2 %) | 177 | 117 |
| `cmd/sentinel/cmd` | 850 of 939 (90.5 %) | 89 | 11 |
| `internal/store` | 389 of 466 (83.5 %) | 77 | 38 |
| `cmd/stolonctl/cmd` | 509 of 560 (90.9 %) | 51 | 29 |
| `internal/cluster` | 185 of 217 (85.3 %) | 32 | 7 |
| `cmd/proxy/cmd` | 168 of 189 (88.9 %) | 21 | 10 |
| `internal/util` | 40 of 51 (78.4 %) | 11 | 0 |
| `cmd` | 79 of 85 (92.9 %) | 6 | 6 |
| `cmd/stolonctl/cmd/register` | 74 of 79 (93.7 %) | 5 | 2 |
| `internal/common` | 53 of 57 (93.0 %) | 4 | 4 |
| `internal/log` | 14 of 17 (82.4 %) | 3 | 2 |
| `internal/flagutil` | 10 of 11 (90.9 %) | 1 | 0 |
| `cmd/keeper`, `cmd/proxy`, `cmd/sentinel`, `cmd/stolonctl`, `internal/timer` | all | 0 | 0 |

The remainder has these causes:

- **A failed file, process or network call.** Nearly half of the uncovered statements return or log an error of the operating system, PostgreSQL or a store in the middle of an operation. The suite causes failures from outside only: wrong input, lost stores, conflicting writes, ended or stopped processes, wrong paths.
- **Code that the binaries never call.** `ParseConnString`, `URLToConnParams` and their helpers in `internal/postgresql/connstring.go`; `parseSynchronousStandbyNames`; `CompareStringSlice`; `Cluster.DeepCopy` and `KeeperInfo.DeepCopy`; `Delete` of both store clients. Only tests call them, or nothing does.
- **Other PostgreSQL versions.** The stack runs PostgreSQL 12. `writeRecoveryConf` serves versions before 12, and `isRestartRequiredUsingPgSettingsContext` serves versions before 9.5.
- **Checks of the program's own state.** Several branches of the sentinel and the stores panic on a state that the code itself rules out.

The profile depends on timing in a few statements: whether a pass of the sentinel or the keeper sees a short intermediate state. Two runs of the same cases differ by a few statements, not by a percentage point.
