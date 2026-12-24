# Discrepancies

Each entry is a place where stolon v0.16.0 departs from `doc/`, from its own error texts or from evident intent. The suite pins the observed behavior so that the baseline is repeatable, and marks the observation with the ID. `make func-compare` reports a difference in a marked observation as a known discrepancy: an implementation that behaves as the contract says passes.

`make func-discrepancy-check` compares this page with the IDs in `tests/expected/`.

| ID | Contract | Observed | Evidence | Cases |
|----|----------|----------|----------|-------|
| D-001 | Invalid specifications are refused with a reason | `init null` and `update null` end with a Go panic and exit status 2 | `cmd/stolonctl/cmd/init.go`, `update.go`: a JSON `null` leaves a nil specification | `ctl_init_rejects`, `ctl_update_rejects` |
| D-002 | An uninitialized cluster is reported as such | The error reads `nil cluster data: <nil>` | `cmd/stolonctl/cmd/stolonctl.go:106` formats a nil error | `ctl_status_uninitialized`, `ctl_uninitialized` |
| D-003 | `status` fails on an uninitialized cluster | `status --format json` prints an object without a cluster and exits 0; the text form exits 1 | `cmd/stolonctl/cmd/status.go` | `ctl_status_uninitialized` |
| D-004 | `maxStandbyLag` defaults to 1 MiB (`doc/cluster_spec.md`) | The default is 1232896 | `internal/cluster/cluster.go:62`: `1024 * 1204` | `ctl_spec_defaults` |
| D-005 | `doc/cluster_spec.md` replaces a specification with `{ "requestTimeout": "10s", "sleepInterval": "10s" }` | The command is refused, because a replacement needs `initMode` | `internal/cluster/cluster.go`, `Validate` | `ctl_update_replace` |
| D-006 | Error texts start in lower case | `Unknown store backend` starts with a capital letter | `cmd/common.go:121` | `ctl_store_options`, `process_store_options` |
| D-007 | An unknown `role` is named in the error | The error names the value of `initMode` instead | `internal/cluster/cluster.go:525` formats `InitMode` | `spec_rejects` |
| D-008 | The field is `primaryConnInfo` (`doc/cluster_spec.md`) | It is stored and printed as `primaryConninfo`; input is accepted in any case | `internal/cluster/cluster.go`, `StandbySettings` | `spec_field_name_case` |
| D-009 | `help` needs no cluster | `stolonctl help` without cluster options exits 1 with `cluster name required` | `cmd/stolonctl/cmd/stolonctl.go`: the persistent pre-run covers the help command | `ctl_help` |
| D-010 | A component that cannot serve reports a failure | The keeper and the sentinel exit 0 when the metrics address is in use; the proxy exits 1 | `cmd/keeper/cmd/keeper.go:2056`, `cmd/sentinel/cmd/sentinel.go:1975` | `process_metrics_address_in_use` |
| D-011 | Log messages are complete | The proxy's metrics error ends in `%!(EXTRA …)` | `cmd/proxy/cmd/proxy.go:426` passes a log field to a format call | `process_metrics_address_in_use` |
| D-012 | A component ends cleanly on SIGTERM and SIGINT | The proxy has no signal handler: it ends by the signal and sessions end with it | `cmd/proxy/cmd/proxy.go` | `process_signals` |
| D-013 | The error lists the accepted values | The message for `--pg-su-auth-method` lists `password`, which is refused | `cmd/keeper/cmd/keeper.go` | `process_keeper_required` |
| D-014 | An empty password is refused | An empty password file is accepted, and the keeper runs with an empty password | `cmd/keeper/cmd/keeper.go` | `process_keeper_password_file_rejects` |
| D-015 | The error names the address that does not resolve | The message names `<nil>` | `cmd/proxy/cmd/proxy.go:127` formats the empty result | `process_proxy_address` |
| D-016 | `--store-endpoints` is a comma-delimited list for every store (`--help`) | Consul refuses more than one endpoint | the Consul client of `libkv` | `stores_endpoints_list` |
| D-017 | `register` keeps the service catalog true | Its entries stay in the catalog after it ends | `cmd/stolonctl/cmd/register.go`: the signal only ends the loop | `register_ends` |
| D-018 | A restored database is an ordinary one once recovery ends | `recovery.signal` stays in the data directory of a cluster created with `initMode: pitr`, so the next start of PostgreSQL enters archive recovery again | `internal/postgresql/postgresql.go:858` writes the file | `keeper_init_pitr`, `keeper_init_pitr_target` |
| D-019 | `deadKeeperRemovalInterval`: a dead keeper is removed from the cluster data | A dead keeper that holds a database stays while no other keeper can replace it | `cmd/sentinel/cmd/sentinel.go:943` | `sentinel_dead_keeper_kept` |
| D-020 | `usePgrewind` avoids a full copy (`doc/pg_rewind.md`) | After a crash of the old master, `pg_rewind` refuses the unclean data directory and the keeper copies the new master in full | `cmd/keeper/cmd/keeper.go:853` | `keeper_pg_rewind_after_crash` |
| D-021 | `wal_log_hints` in `pgParameters` is ignored (`doc/postgres_parameters.md`) | The value is applied when `usePgrewind` is false | `cmd/keeper/cmd/keeper.go:348` | `keeper_parameters_managed` |
| D-022 | Components survive a store outage | The sentinel panics with `close of closed channel` at the second election attempt during a Consul outage | `internal/store/libkv.go:110`: `Stop` ends the same candidate twice | `stores_outage` |
| D-023 | SIGTERM ends the keeper and its PostgreSQL | When the signal overlaps a pass of the keeper's loop, the loop starts PostgreSQL again; the keeper waits a minute for the stop and leaves that instance running. The window is short, so the harness ends a keeper between two passes and no result shows it | `cmd/keeper/cmd/keeper.go:1457` runs while `Stop` waits | `keeper_restart` |
| D-024 | A command fails when the store is unreachable | `status` on etcd over the v3 API gives no answer while the store is unreachable | `internal/store/etcdv3.go`, `Leader`: the session is created without a deadline | `stores_outage` |
| D-025 | The records of a component leave the store after it ends | Consul keeps the key `sentinel-leader` | `internal/store/kvbacked.go:351` | `stores_records_expire` |
| D-026 | The best standby is the one with the WAL position nearest to the master's (`doc/faq.md`) | The sentinel elects the standby that is furthest behind within `maxStandbyLag`. Rows that a healthy standby holds are lost | `cmd/sentinel/cmd/sentinel.go:696` sorts by position in ascending order, and line 1002 takes the first entry | `sentinel_choice_of_standby` |
