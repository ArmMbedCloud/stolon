# Iterations

One row per measuring pass on stolon v0.16.0 (`nucloud` branch source), 2026-12-24. "Tests" are pytest tests: one case of [cases.tsv](cases.tsv) can hold several, one for each input.

## Passes

| Pass | Scope | Tests added | Passed | Failed | Skipped | Not run | Coverage of the pass | Coverage so far | Operations so far | Report |
|------|-------|-------------|--------|--------|---------|---------|----------------------|-----------------|-------------------|--------|
| 0 | Stack start, smoke, shutdown: `harness` | 3 | 3 | 0 | 0 | 0 | 41.9 % | 41.9 % | 4 of 122 | [iteration-0](../reports/iteration-0/packages.txt) |
| 1 | Families A, B and C: `ctl`, `spec`, `process` | 259 | 259 | 0 | 0 | 0 | 58.4 % | 58.4 % | 79 of 122 | [iteration-1](../reports/iteration-1/packages.txt) |
| 2 | Families D, E, F and G: `keeper`, `proxy`, `metrics`, `sentinel` | 65 | 65 | 0 | 0 | 0 | 65.7 % | 73.9 % | 109 of 122 | [iteration-2](../reports/iteration-2/packages.txt) |
| 3 | Families H and I: `stores`, `register` | 38 | 38 | 0 | 0 | 0 | 61.5 % | 82.6 % | 122 of 122 | [iteration-3](../reports/iteration-3/packages.txt) |
| 4 | Workflows: `e2e` | 4 | 4 | 0 | 0 | 0 | 58.3 % | 82.6 % | 122 of 122 | [iteration-4](../reports/iteration-4/packages.txt) |

The figures of passes 0 to 4 come from the committed cases, one pass after the other on one instrumented build, so each row can be measured again. Cases that the coverage loop added count in the row of their family. Coverage and failure counts at the time each family was first written: `unknown`.

## Coverage loop

| Pass | Uncovered behavior found in the report | Added | Tests | Passed | Failed | Skipped | Coverage before | Coverage after |
|------|----------------------------------------|-------|-------|--------|--------|---------|-----------------|----------------|
| 5 | Rejoin and partition paths of the keeper and the sentinel | `keeper_changed_address`, `keeper_lost_data`, `keeper_pg_rewind_after_crash`, `sentinel_dead_keeper_kept`, `sentinel_initial_election`, `sentinel_partition`, `sentinel_standby_misses_wal`, `sentinel_standby_cluster_failover` | 366 | 366 | 0 | 0 | unknown | 82.0 % |
| 6 | Choice among several standbys, default superuser, synchronous standbys in excess, `initTimeout` | `sentinel_choice_of_standby`, `process_keeper_default_superuser`, `keeper_init_timeout`; `keeper_sync_bounds` extended | 369 | 369 | 0 | 0 | 82.0 % | 82.6 % |

Pass 6 found D-026 in [discrepancies.md](discrepancies.md).

The total of pass 5 includes interoperability cases that this repository does not publish. The totals of all other passes do not.

## Commands and environment

```bash
make func-up
COVERSET=iter1 CASES=ctl,spec,process WORKERS=5 make func-coverage
tests/tools/func.sh coverage-report iter0,iter1 /tmp/so-far
```

| Item | Value |
|------|-------|
| Engine | Remote Docker engine, linux/amd64, 48 CPUs, shared with other work |
| Workers | 5 |
| Stack | PostgreSQL 12.8, etcd 3.5.21 with the v2 and v3 APIs, Consul 1.16.6, k3s |
| Instrumented build | Go 1.20.14 |
| Results compared with | `tests/expected/`: 0 differences |

## Gaps and blockers

- Blockers: none.
- Remaining gaps: [coverage.md](coverage.md), "What the suite does not run".
- Not built: the upstream Go integration suite's own coverage; timers at their default length (48 h dead-keeper removal, 5 min initialization); long replication runs; recovery of large databases.
