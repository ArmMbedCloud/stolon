# Functional suite

A black-box suite for stolon. It drives `stolonctl`, `stolon-keeper`, `stolon-sentinel` and `stolon-proxy` through their public interfaces: flags, environment variables, standard streams, exit codes, signals, `/metrics`, the proxy port, PostgreSQL, and the records in the store. It imports no Go package, so the same cases run against any implementation that ships the four binaries.

| Document | Content |
|----------|---------|
| [docs/api-inventory.md](docs/api-inventory.md) | Every public operation, its contract source and its cases |
| [docs/case-matrix.md](docs/case-matrix.md) | For every operation, the cases that cover success, invalid input, authorization, boundaries and error responses |
| [docs/cases.tsv](docs/cases.tsv) | The specification of every case |
| [docs/discrepancies.md](docs/discrepancies.md) | Where the implementation departs from its contract |
| [docs/coverage.md](docs/coverage.md) | How statement coverage is measured, and the figures |
| [docs/iterations.md](docs/iterations.md) | The record of each measuring pass |

## Prerequisites

- Docker with BuildKit and the Compose plugin, on an engine that runs `linux/amd64` containers and allows one privileged container (k3s). A remote engine works: the stack uses named volumes and the runner's own network, never a host port or a bind mount.
- 16 CPUs and 32 GB of memory for the engine at the default of 4 workers.
- `make`, `git`, `bash`, `tar` and Python 3.11 or newer on the host. The suite's Python packages are in the runner image.

## Reproduce the baseline

```bash
make func-up
make func-baseline
make func-down
```

`func-baseline` runs every case and compares the results with `tests/expected/`. It ends with `0 differences`.

## Run the suite

| Command | Effect |
|---------|--------|
| `make func-smoke` | Runs the harness cases: one keeper, one sentinel, one proxy, etcd |
| `make func-test` | Runs every case |
| `make func-test CASES=ctl,spec` | Runs the cases of `test_ctl.py` and `test_spec.py` |
| `make func-test K='pitr and not target'` | Runs the cases that match a pytest expression |
| `make func-test WORKERS=2` | Runs two cases at a time |
| `make func-ops-coverage` | Lists the operations without a passing case |
| `make func-inventory-check` | Compares the inventory with the help output, `doc/cluster_spec.md` and the case matrix; `LIVE=1` adds the metrics and defaults that a cluster serves |
| `make func-discrepancy-check` | Compares `discrepancies.md` with `tests/expected/` |

Results go to `tests/results/<target>/<case>.json`; the logs of a failed case go to `tests/results/<target>/logs/<case>/`. The tests in `tests/integration/` belong to stolon's Go suite, and `./test` runs them.

## Test another implementation

`TARGET_IMAGE` names an image that holds the four binaries in `/usr/local/bin`. The stack copies them onto `postgres:12.8`.

```bash
make func-up TARGET_IMAGE=registry.example/stolon-rewrite:dev
make func-test
make func-compare
```

`func-compare` prints each difference between `tests/expected/` and `tests/results/local`, and exits 1 on any. `A=<dir>` and `B=<dir>` name other result sets. A difference in an observation that carries a discrepancy ID counts as a known discrepancy and does not fail the comparison.

`TARGET=<name>` selects `tests/targets/<name>.toml`, which names the store endpoints of the stack.

## Normalized values

The recorder replaces generated values with typed placeholders and checks the format of each one first:

| Value | Check |
|-------|-------|
| Cluster, database, sentinel and proxy UIDs | Eight hexadecimal digits that belong to a known component |
| Cluster names, directories, addresses and ports of a case | Literals the case itself chose |
| Times | RFC 3339 |
| Generations and WAL positions | Integers, 0 or more |
| PostgreSQL system identifiers, WAL file names, boot UUIDs | Their formats |

`status --format json` and the clusterdata of one case must name the same master and the same keepers. Every other value compares exactly.

What a library or the operating system says after a stolon error prefix is recorded as `<detail>`.

## Measure coverage

```bash
make func-coverage
```

The command builds the same source with statement counters, runs every case on that build and writes `tests/reports/coverage/`: `packages.txt`, `functions.txt`, `coverage.html` and `profile.txt`. The results go to `tests/results/coverage`, so `make func-compare B=tests/results/coverage` compares the instrumented build with the baseline. `COVERSET=<name>` keeps the counters of a run apart and writes the reports to `tests/reports/coverage-<name>/`.

## Layout

| Path | Content |
|------|---------|
| `functional/test_*.py` | The cases, one file per family |
| `functional/harness/` | Clusters, processes, store observers, and the recorder |
| `stack/` | The images and the Compose file |
| `coverage/` | The instrumented build |
| `targets/` | Target files |
| `fixtures/` | Input files |
| `tools/` | The driver behind the `func-` targets, the comparison and the checks |
| `expected/` | The reviewed results of stolon v0.16.0 |

## Add a case

1. Add a line to `docs/cases.tsv`: case, file, kind, operations, specification.
2. Write `test_<case>` in that file. Record what a caller observes with `rec.record`.
3. Name the case in the cells of `docs/case-matrix.md` that it covers, and run `make func-inventory-sync`.
4. Run the full suite with `make func-baseline UPDATE=1`, and review the change in `tests/expected/`.
5. Run `make func-inventory-check` and `make func-discrepancy-check`.
