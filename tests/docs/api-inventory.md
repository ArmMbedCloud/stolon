# Public interface inventory

Each row is one public operation of stolon v0.16.0. `tests/docs/cases.tsv` holds the case specifications; `make func-inventory-sync` fills the Cases column from it, and `make func-inventory-check` compares this page with the built image's help output and with `doc/cluster_spec.md`.

Conventions:

- `{a,b}` in the Interface column expands to one interface per alternative.
- `spec.<field>` is a cluster specification field. `metric:<name>` is a Prometheus metric family. `record:<name>` is a store record.
- Every persistent root flag also reads an environment variable: the prefix (`STKEEPER_`, `STSENTINEL_`, `STPROXY_`, `STOLONCTL_`) plus the flag name in upper case with `_` for `-`. Flags of a `stolonctl` subcommand have no variable. A flag on the command line wins.
- `upstream:<Test>` is a test in `tests/integration/`.

## A. stolonctl

Every command exits 0 on success. An error prints one line on stderr and exits 1.

| ID | Interface | Inputs | Expected behavior | Contract source | Cases |
|----|-----------|--------|-------------------|-----------------|-------|
| A01 | `stolonctl --help`, `stolonctl help`, `stolonctl {init,status,spec,update,promote,failkeeper,removekeeper,clusterdata,register,version} --help`, `stolonctl clusterdata {read,write} --help` | none | Prints usage, commands and flags on stdout; needs no cluster name or store | doc/commands/stolonctl.md, doc/commands_invocation.md | `ctl_help`, `ctl_no_arguments` |
| A02 | `stolonctl --version`, `stolonctl version`, `stolonctl register --version` | none | Prints the name and version on stdout; needs no store | doc/commands/stolonctl_version.md, cmd/stolonctl/cmd/stolonctl.go | `ctl_version`, `harness_version` |
| A03 | `stolonctl` | unknown command or flag | Prints usage guidance on stderr, exit 1 | cmd/stolonctl/cmd/stolonctl.go | `ctl_no_arguments`, `ctl_unknown_command` |
| A04 | `stolonctl init` | specification as argument, or none | Warns, asks for confirmation, writes new clusterdata; without a specification uses `initMode: new` | doc/initialization.md, doc/commands/stolonctl_init.md | `ctl_init_default`, `ctl_init_argument` |
| A05 | `stolonctl init --file` | path or `-` for stdin | Reads the specification from the file or stdin | doc/commands/stolonctl_init.md | `ctl_init_file`, `ctl_init_stdin` |
| A06 | `stolonctl init --yes` | flag | Skips the confirmation; without it `yes` proceeds, `no` leaves the clusterdata unchanged and exits 0, other input asks again, end of input is an error | doc/commands/stolonctl_init.md | `ctl_init_answers_yes`, `ctl_init_answers_no`, `ctl_init_no_input`, `ctl_init_replaces_cluster` |
| A07 | `stolonctl init` | malformed JSON, invalid specification, extra argument, missing file | Exit 1 with the reason; clusterdata unchanged | cmd/stolonctl/cmd/init.go, internal/cluster/cluster.go | `ctl_init_rejects` |
| A08 | `stolonctl status` | none | Text report: sentinels, proxies, keepers, master and the keeper tree | doc/simplecluster.md, doc/commands/stolonctl_status.md | `ctl_status_uninitialized`, `ctl_status_without_components`, `ctl_status_healthy` |
| A09 | `stolonctl status --format` | `json`, `text`, other | `json` prints one object with `sentinels`, `proxies`, `keepers`, `cluster`; an unknown format exits 1 | doc/commands/stolonctl_status.md | `ctl_status_uninitialized`, `ctl_status_without_components`, `ctl_status_healthy`, `ctl_status_unknown_format`, `harness_normalizer` |
| A10 | `stolonctl spec` | none | Prints the stored cluster specification as JSON | doc/commands/stolonctl_spec.md, doc/cluster_spec.md | `ctl_spec`, `ctl_uninitialized` |
| A11 | `stolonctl spec --defaults` | flag | Prints the specification with every default filled in | doc/commands/stolonctl_spec.md, doc/cluster_spec.md | `ctl_spec_defaults` |
| A12 | `stolonctl update` | full specification as argument | Replaces the specification; omitted fields return to their defaults | doc/cluster_spec.md | `ctl_update_replace` |
| A13 | `stolonctl update --patch` | merge patch | Merges the patch; `null` removes a value | doc/cluster_spec.md | `ctl_uninitialized`, `ctl_update_patch`, `ctl_update_patch_null` |
| A14 | `stolonctl update --file` | path or `-` for stdin | Reads the specification or patch from the file or stdin | doc/cluster_spec.md | `ctl_update_file` |
| A15 | `stolonctl update` | both sources, no source, extra argument, malformed JSON, invalid result, changed `initMode`, master to standby | Exit 1 with the reason; specification unchanged | internal/cluster/cluster.go, cmd/stolonctl/cmd/update.go | `ctl_update_rejects` |
| A16 | `stolonctl promote`, `stolonctl promote --yes` | confirmation as for `init` | Sets `role` to `master`; on a master cluster reports that and exits 0 | doc/standbycluster.md, doc/commands/stolonctl_promote.md | `ctl_uninitialized`, `ctl_promote_master`, `ctl_promote_standby`, `ctl_promote_rejects`, `e2e_standby_promotion` |
| A17 | `stolonctl failkeeper` | keeper UID | Marks the keeper as failed once; no UID, an unknown UID or an extra argument exits 1 | doc/forcefailover.md, doc/commands/stolonctl_failkeeper.md | `ctl_uninitialized`, `ctl_failkeeper`, `ctl_failkeeper_rejects`, `sentinel_force_fail`, `sentinel_force_fail_alone` |
| A18 | `stolonctl removekeeper` | keeper UID | Removes the keeper and its database from clusterdata; refuses the master's keeper; no UID, an unknown UID or an extra argument exits 1 | doc/commands/stolonctl_removekeeper.md, upstream:TestKeeperRemovalStolonCtl | `ctl_uninitialized`, `ctl_removekeeper`, `ctl_removekeeper_rejects`, `sentinel_remove_live_keeper` |
| A19 | `stolonctl clusterdata read`, `stolonctl clusterdata read --pretty` | none | Prints the clusterdata as JSON, compact or indented | doc/commands/stolonctl_clusterdata_read.md | `ctl_uninitialized`, `ctl_clusterdata_read` |
| A20 | `stolonctl clusterdata write`, `stolonctl clusterdata write --file`, `stolonctl clusterdata write --yes` | file, `-` or stdin | Writes clusterdata to an empty store; refuses to replace existing clusterdata without `--yes`; malformed JSON or a missing file exits 1 | doc/commands/stolonctl_clusterdata_write.md | `ctl_clusterdata_write`, `ctl_clusterdata_write_existing`, `ctl_clusterdata_write_rejects`, `ctl_clusterdata_format_version` |
| A21 | `stolonctl --cluster-name`, `stolonctl --store-backend`, `stolonctl --kube-resource-kind` | missing or unknown value | Exit 1 naming the missing or wrong option | cmd/common.go, doc/stolonctl.md | `ctl_store_options` |
| A22 | `stolonctl --store-endpoints`, `stolonctl --store-prefix` | list of URLs; base path | Selects the store and the base path; an unreachable store or a mixed-scheme list exits 1 | doc/stolonctl.md, internal/store/kvbacked.go | `ctl_store_endpoints`, `ctl_environment`, `stores_isolation`, `stores_endpoints_list` |
| A23 | `stolonctl` | `STOLONCTL_` variables | Each root flag reads its variable; the flag wins; an unparsable value exits 1 | doc/stolonctl.md, doc/commands_invocation.md | `ctl_environment`, `ctl_environment_invalid` |
| A24 | `stolonctl --log-level`, `stolonctl --metrics-listen-address` | string | Accepted by every command and without effect on output of one-shot commands | doc/commands/stolonctl.md | `ctl_environment` |

## B. Cluster specification

A rejected value makes `init` exit 1 with `invalid cluster spec: <reason>` and `update` exit 1 with `Cannot update cluster spec: <reason>`.

| ID | Interface | Inputs | Expected behavior | Contract source | Cases |
|----|-----------|--------|-------------------|-----------------|-------|
| B01 | `spec.sleepInterval` | duration, 0 or more; default `5s` | Pause between keeper and sentinel checks | doc/cluster_spec.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects` |
| B02 | `spec.requestTimeout` | duration, 0 or more; default `10s` | Limit on store and PostgreSQL requests | doc/cluster_spec.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects` |
| B03 | `spec.convergenceTimeout` | duration, 0 or more; default `30s` | Limit for a database to reach its wanted state | internal/cluster/cluster.go | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects` |
| B04 | `spec.initTimeout` | duration, 0 or more; default `5m` | Limit for initialization | internal/cluster/cluster.go | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `keeper_init_timeout` |
| B05 | `spec.syncTimeout` | duration, 0 or more; default `0s` | Limit for a recovery; 0 is no limit | doc/cluster_spec.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects` |
| B06 | `spec.dbWaitReadyTimeout` | duration, 0 or more; default `1m0s` | Limit for PostgreSQL to accept connections | doc/cluster_spec.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects` |
| B07 | `spec.failInterval` | duration, 0 or more; default `20s` | Time after which a silent keeper counts as failed | doc/cluster_spec.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects` |
| B08 | `spec.deadKeeperRemovalInterval` | duration, 0 or more; default `48h` | Time after which a failed keeper leaves clusterdata | doc/cluster_spec.md, upstream:TestKeeperRemoval, upstream:TestKeeperRemovalStolonCtlSyncRepl | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `sentinel_dead_keeper_removal`, `sentinel_dead_keeper_kept` |
| B09 | `spec.proxyCheckInterval` | duration below `proxyTimeout`; default `5s` | Pause between proxy checks | doc/cluster_spec.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects` |
| B10 | `spec.proxyTimeout` | duration above `proxyCheckInterval`; default `15s` | Time after which a proxy without a successful check closes sessions | doc/cluster_spec.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects` |
| B11 | `spec.maxStandbys` | 1 to 65535; default 20 | Sizes `max_replication_slots` and `max_wal_senders` | doc/cluster_spec.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `keeper_senders` |
| B12 | `spec.maxStandbysPerSender` | 1 to 65535; default 3 | Limits the standbys that follow the master | doc/cluster_spec.md, upstream:TestLoweredMaxStandbysPerSender | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `keeper_max_standbys_per_sender` |
| B13 | `spec.maxStandbyLag` | bytes, 0 to 4294967295; default 1 MiB | An asynchronous standby with more lag is not elected | doc/cluster_spec.md, upstream:TestFailoverTooMuchLag | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `sentinel_lag_limit` |
| B14 | `spec.synchronousReplication` | boolean; default false | Enables synchronous replication | doc/syncrepl.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `keeper_sync_replication` |
| B15 | `spec.minSynchronousStandbys`, `spec.maxSynchronousStandbys` | 1 or more, minimum not above maximum; default 1 | Bounds the number of synchronous standbys | doc/syncrepl.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `keeper_sync_replication_blocks`, `keeper_sync_bounds` |
| B16 | `spec.additionalWalSenders` | 0 to 65535; default 5 | Added to `max_wal_senders` | doc/cluster_spec.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `keeper_senders` |
| B17 | `spec.additionalMasterReplicationSlots` | list of slot names | Slots `stolon_<name>` exist on the master; an invalid or reserved name is rejected | doc/cluster_spec.md, upstream:TestAdditionalReplicationSlots | `spec_accepts`, `spec_rejects`, `keeper_slots` |
| B18 | `spec.usePgrewind` | boolean; default false | Resynchronizes with `pg_rewind` and turns `wal_log_hints` on | doc/pg_rewind.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `keeper_pg_rewind`, `keeper_pg_rewind_after_crash` |
| B19 | `spec.initMode` | `new`, `existing`, `pitr`; required | Selects the initialization; cannot change afterward | doc/initialization.md | `ctl_update_rejects`, `spec_accepts`, `spec_rejects` |
| B20 | `spec.existingConfig`, `spec.existingConfig.keeperUID` | keeper UID; required with `existing` | Names the keeper whose data becomes the master | doc/initialization.md | `spec_accepts`, `spec_rejects`, `keeper_init_existing` |
| B21 | `spec.mergePgParameters` | boolean; default true | Copies the initialized instance's parameters into `pgParameters` | doc/postgres_parameters.md, upstream:TestInitNewMerge | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `keeper_merge_parameters` |
| B22 | `spec.role` | `master`, `standby`; default `master` | Selects a primary or a standby cluster | doc/standbycluster.md | `ctl_spec_defaults`, `ctl_update_rejects`, `ctl_promote_standby`, `spec_accepts`, `spec_rejects` |
| B23 | `spec.newConfig`, `spec.newConfig.{locale,encoding,dataChecksums}` | initdb options | Passed to `initdb` | doc/cluster_spec.md | `spec_accepts`, `spec_rejects`, `keeper_init_new`, `keeper_init_new_invalid_locale` |
| B24 | `spec.pitrConfig`, `spec.pitrConfig.dataRestoreCommand` | shell command; required with `pitr` | Runs to restore the data directory; `%d` is its path, `%%` a percent sign | doc/pitr.md | `spec_accepts`, `spec_rejects`, `keeper_init_pitr`, `keeper_init_pitr_failure` |
| B25 | `spec.pitrConfig.archiveRecoverySettings`, `spec.pitrConfig.archiveRecoverySettings.restoreCommand` | command | Becomes `restore_command` | doc/pitr.md | `spec_accepts`, `spec_rejects`, `keeper_init_pitr` |
| B26 | `spec.pitrConfig.recoveryTargetSettings`, `spec.pitrConfig.recoveryTargetSettings.{recoveryTarget,recoveryTargetLsn,recoveryTargetName,recoveryTargetTime,recoveryTargetXid,recoveryTargetTimeline}` | PostgreSQL recovery target values | Sets where recovery ends; rejected on a standby cluster | doc/cluster_spec.md, upstream:TestPITRRecoveryTarget | `spec_accepts`, `spec_rejects`, `keeper_init_pitr_target` |
| B27 | `spec.standbyConfig`, `spec.standbyConfig.standbySettings`, `spec.standbyConfig.standbySettings.{primaryConnInfo,primarySlotName,recoveryMinApplyDelay}` | connection string, slot, delay; required with role `standby` | Configures replication from the external primary | doc/standbycluster.md | `spec_accepts`, `spec_rejects`, `spec_field_name_case`, `keeper_standby_cluster` |
| B28 | `spec.standbyConfig.archiveRecoverySettings`, `spec.standbyConfig.archiveRecoverySettings.restoreCommand` | command | A standby cluster recovers from an archive | doc/cluster_spec.md, upstream:TestPromoteStandbyClusterArchiveRecovery | `spec_accepts`, `spec_rejects`, `keeper_standby_cluster_archive` |
| B29 | `spec.defaultSUReplAccessMode` | `all`, `strict`; default `all` | Widens or narrows the generated superuser and replication rules | doc/cluster_spec.md | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `keeper_hba_default`, `keeper_hba_strict` |
| B30 | `spec.pgParameters` | map of strings | Written to `postgresql.conf` on every instance; managed names are ignored | doc/postgres_parameters.md, upstream:TestServerParameters | `spec_accepts`, `spec_rejects`, `spec_unknown_field`, `keeper_parameters_reload`, `keeper_parameters_managed` |
| B31 | `spec.pgHBA` | list of lines without newline, or null | Appended to the generated rules; null adds the default md5 rules, an empty list adds none | doc/custom_pg_hba_entries.md | `spec_accepts`, `spec_rejects`, `keeper_hba_default`, `keeper_hba_custom` |
| B32 | `spec.automaticPgRestart` | boolean; default false | Restarts PostgreSQL when a changed parameter needs it | doc/postgres_parameters.md, upstream:TestAutomaticPgRestart | `ctl_spec_defaults`, `spec_accepts`, `spec_rejects`, `keeper_automatic_restart` |

## C. Component processes

| ID | Interface | Inputs | Expected behavior | Contract source | Cases |
|----|-----------|--------|-------------------|-----------------|-------|
| C01 | `stolon-{keeper,sentinel,proxy} --help` | none | Prints usage and flags, exit 0 | doc/commands/stolon-keeper.md, doc/commands/stolon-sentinel.md, doc/commands/stolon-proxy.md | `process_help_and_version` |
| C02 | `stolon-{keeper,sentinel,proxy} --version` | none | Prints the name and version, exit 0 | nucloud.env | `process_help_and_version` |
| C03 | `stolon-{keeper,sentinel,proxy} --cluster-name`, `stolon-{keeper,sentinel,proxy} --store-backend`, `stolon-{keeper,sentinel,proxy} --kube-resource-kind` | missing or unknown value | Exit 1 naming the option | cmd/common.go | `process_store_options` |
| C04 | `stolon-{keeper,sentinel,proxy} --store-endpoints`, `stolon-{keeper,sentinel,proxy} --store-prefix` | URLs; base path | Selects the store and the base path | doc/commands/stolon-keeper.md | `process_environment`, `stores_endpoints_list` |
| C05 | `stolon-{keeper,sentinel,proxy} --log-level`, `stolon-{keeper,sentinel,proxy} --log-color` | `debug`, `info`, `warn`, `error`; boolean | Sets log verbosity and color; an unknown level exits 1 | doc/commands/stolon-keeper.md | `process_log_level`, `process_log_color` |
| C06 | `stolon-{keeper,sentinel,proxy}` | prefixed variables | Every flag reads its variable; the flag wins; an unparsable value exits 1 | doc/commands_invocation.md | `process_environment`, `process_environment_invalid`, `e2e_kubernetes_pods` |
| C07 | `stolon-{keeper,sentinel,proxy} --metrics-listen-address` | address and port | Serves `/metrics` there; an address in use ends the process | doc/commands/stolon-keeper.md | `process_metrics_address_in_use`, `metrics_identifier` |
| C08 | `stolon-{keeper,sentinel}` | SIGINT, SIGTERM | Stops and exits 0; the keeper stops PostgreSQL | cmd/keeper/cmd/keeper.go, cmd/sentinel/cmd/sentinel.go | `process_signals`, `keeper_restart` |
| C09 | `stolon-proxy` | SIGINT, SIGTERM | Ends by the signal; open sessions close | cmd/proxy/cmd/proxy.go | `process_signals` |
| C10 | `stolon-keeper --data-dir` | path; required | Holds `postgres/`, `keeperstate`, `dbstate` and `lock`; a second keeper on the same directory exits 1 | doc/commands/stolon-keeper.md, upstream:TestExclusiveLock | `process_keeper_required`, `process_keeper_lock` |
| C11 | `stolon-keeper --uid` | `[a-z0-9_]+`; generated when absent | Identifies the keeper and is saved in the data directory; a bad UID or a different saved UID exits 1 | doc/commands/stolon-keeper.md | `process_keeper_uid`, `process_keeper_uid_generated` |
| C12 | `stolon-keeper --pg-listen-address`, `stolon-keeper --pg-port` | address, port | PostgreSQL listens there; the address is required | doc/commands/stolon-keeper.md | `process_keeper_required` |
| C13 | `stolon-keeper --pg-advertise-address`, `stolon-keeper --pg-advertise-port` | address, port | The keeper publishes these instead of the listen values | doc/commands/stolon-keeper.md, upstream:TestAdvertise | `keeper_advertise`, `keeper_changed_address` |
| C14 | `stolon-keeper --pg-bin-path` | directory | PostgreSQL programs run from there; a wrong path is an error | doc/commands/stolon-keeper.md | `process_keeper_bin_path` |
| C15 | `stolon-keeper --pg-repl-{auth-method,username,password,passwordfile}` | `md5` or `trust`; name; exactly one password source | Creates the replication role; wrong combinations exit 1 | doc/commands/stolon-keeper.md, upstream:TestInitUsers | `process_keeper_required`, `process_keeper_password_files`, `process_keeper_password_file_rejects`, `process_keeper_trust`, `process_keeper_default_superuser`, `keeper_roles`, `keeper_same_role` |
| C16 | `stolon-keeper --pg-su-{auth-method,username,password,passwordfile}` | `md5` or `trust`; name; exactly one password source | Creates the superuser role; wrong combinations exit 1; a password file's trailing newline is removed | doc/commands/stolon-keeper.md, upstream:TestPasswordTrailingNewLine | `process_keeper_required`, `process_keeper_password_files`, `process_keeper_password_file_rejects`, `process_keeper_trust`, `process_keeper_default_superuser`, `keeper_roles`, `keeper_same_role` |
| C17 | `stolon-sentinel --initial-cluster-spec` | path | Initializes an uninitialized cluster; ignored afterward; an unreadable or invalid file exits 1 | doc/initialization.md, upstream:TestInitialClusterSpec | `process_sentinel_initial_spec_rejects`, `sentinel_initial_spec` |
| C18 | `stolon-proxy --listen-address`, `stolon-proxy --port` | address, port | The proxy listens there | doc/commands/stolon-proxy.md | `process_proxy_address`, `proxy_serves_master` |
| C19 | `stolon-proxy --tcp-keepalive-{idle,count,interval}` | integers, 0 or more | Sets keepalive on proxied sessions; a negative value exits 1 | doc/commands/stolon-proxy.md | `process_proxy_keepalive` |
| C20 | `stolon-keeper --id`, `stolon-{keeper,sentinel,proxy} --debug` | deprecated flags | Accepted with a deprecation notice on stderr | cmd/keeper/cmd/keeper.go, cmd/sentinel/cmd/sentinel.go, cmd/proxy/cmd/proxy.go | `process_deprecated_flags` |

## D. Metrics

| ID | Interface | Inputs | Expected behavior | Contract source | Cases |
|----|-----------|--------|-------------------|-----------------|-------|
| D01 | `metric:stolon_cluster_identifier` | `GET /metrics` on each component | 1, labeled with the cluster name and component | cmd/common.go | `metrics_identifier`, `metrics_families` |
| D02 | `metric:stolon_keeper_local_role`, `metric:stolon_keeper_target_role` | keeper `/metrics` | 1 for the current role label | cmd/keeper/cmd/metrics.go | `metrics_families`, `metrics_role_change` |
| D03 | `metric:stolon_keeper_needs_reload`, `metric:stolon_keeper_needs_restart` | keeper `/metrics` | 1 while a change waits for a reload or restart | cmd/keeper/cmd/metrics.go | `metrics_families`, `metrics_reload_restart` |
| D04 | `metric:stolon_keeper_clusterdata_last_valid_update_seconds`, `metric:stolon_keeper_last_sync_success_seconds` | keeper `/metrics` | Unix time of the last valid clusterdata and the last successful sync | cmd/keeper/cmd/metrics.go | `metrics_families`, `metrics_times` |
| D05 | `metric:stolon_keeper_sleep_interval`, `metric:stolon_keeper_shutdown_seconds` | keeper `/metrics` | The interval in seconds; the shutdown time once shutdown starts | cmd/keeper/cmd/metrics.go | `metrics_families`, `metrics_times` |
| D06 | `metric:stolon_sentinel_is_leader`, `metric:stolon_sentinel_leader_count`, `metric:stolon_sentinel_last_cluster_check_success_seconds` | sentinel `/metrics` | Leadership, elections won, and the last successful check | cmd/sentinel/cmd/metrics.go | `metrics_families`, `metrics_role_change`, `metrics_times` |

## E. Proxy sessions

| ID | Interface | Inputs | Expected behavior | Contract source | Cases |
|----|-----------|--------|-------------------|-----------------|-------|
| E01 | `proxy:session` | PostgreSQL session | Reaches the current master | doc/architecture.md, doc/faq.md | `proxy_serves_master`, `proxy_wrong_password`, `harness_lifecycle` |
| E02 | `proxy:master-change` | open session, then failover | The old session closes; a new one reaches the new master | doc/architecture.md, upstream:TestFailover | `proxy_master_change`, `keeper_changed_address`, `e2e_three_keepers` |
| E03 | `proxy:no-clusterdata` | uninitialized cluster or no master | Accepts no session | upstream:TestProxyListening | `proxy_no_clusterdata` |
| E04 | `proxy:enabled-list` | proxy missing from the enabled proxies | Forwards no session until the sentinel enables it | doc/architecture.md, upstream:TestSentinelEnabledProxies | `proxy_waits_for_sentinel`, `sentinel_enabled_proxies` |
| E05 | `stolon-proxy --stop-listening` | store outage | `true` closes the listener after `proxyTimeout`; `false` keeps listening and closes sessions | doc/commands/stolon-proxy.md, upstream:TestProxyListening | `proxy_store_loss_stops`, `proxy_store_loss_listens` |

## F. Keeper-managed PostgreSQL

| ID | Interface | Inputs | Expected behavior | Contract source | Cases |
|----|-----------|--------|-------------------|-----------------|-------|
| F01 | `keeper:init-new` | `initMode: new` | Creates a database cluster on one keeper under `<data-dir>/postgres` | doc/initialization.md, upstream:TestInit, upstream:TestInitNewNoMerge | `keeper_init_new`, `keeper_init_new_invalid_locale`, `keeper_init_timeout`, `keeper_restart`, `sentinel_initial_election`, `e2e_kubernetes_pods`, `harness_lifecycle` |
| F02 | `keeper:init-existing` | `initMode: existing` | Keeps the named keeper's data | doc/initialization.md, upstream:TestInitExistingMerge, upstream:TestInitExistingNoMerge | `keeper_init_existing` |
| F03 | `keeper:init-pitr` | `initMode: pitr` | Restores the data directory, replays the archive to the target, then opens read-write | doc/pitr.md, upstream:TestPITR | `keeper_init_pitr`, `keeper_init_pitr_target`, `keeper_init_pitr_failure` |
| F04 | `keeper:roles` | superuser and replication options | Both roles exist with their attributes and passwords; a wrong password is refused | doc/architecture.md, upstream:TestInitUsers | `proxy_wrong_password`, `keeper_roles`, `keeper_same_role` |
| F05 | `keeper:pg-hba` | `defaultSUReplAccessMode`, `pgHBA` | `pg_hba.conf` holds the generated rules, then the user rules | doc/custom_pg_hba_entries.md | `keeper_hba_default`, `keeper_hba_strict`, `keeper_hba_custom` |
| F06 | `keeper:pg-parameters` | `pgParameters`, `automaticPgRestart` | Reloads on change; restarts only when allowed; ignores managed names; corrects `wal_level` and `wal_keep_segments` | doc/postgres_parameters.md, upstream:TestWalLevel, upstream:TestWalKeepSegments | `metrics_reload_restart`, `keeper_merge_parameters`, `keeper_parameters_reload`, `keeper_parameters_managed`, `keeper_wal_level`, `keeper_wal_keep_segments`, `keeper_automatic_restart`, `keeper_senders` |
| F07 | `keeper:alter-system` | `ALTER SYSTEM` | Fails | doc/postgres_parameters.md, upstream:TestAlterSystem | `keeper_alter_system` |
| F08 | `keeper:replication-slots` | standbys and additional slots | The master holds `stolon_<db uid>` per standby and `stolon_<name>` per additional slot, and drops other `stolon_` slots | doc/cluster_spec.md, upstream:TestAdditionalReplicationSlots | `keeper_slots` |
| F09 | `keeper:standby` | a second keeper | Copies the master and streams from it, read-only | doc/architecture.md, upstream:TestMasterStandby, upstream:TestMasterChangedAddress, upstream:TestMasterChangedAddressStandbyCluster | `ctl_status_healthy`, `keeper_standby`, `keeper_changed_address` |
| F10 | `keeper:sync-replication` | `synchronousReplication` | `synchronous_standby_names` lists the standbys; writes wait when too few exist | doc/syncrepl.md, upstream:TestMasterStandbySyncRepl | `keeper_sync_replication`, `keeper_sync_replication_blocks`, `keeper_sync_bounds`, `e2e_synchronous` |
| F11 | `keeper:resync` | an old master returns | Becomes a standby through a full copy or `pg_rewind` | doc/pg_rewind.md, upstream:TestOldMasterRestart, upstream:TestOldMasterRestartPgrewind, upstream:TestOldMasterRestartSyncReplPgrewind, upstream:TestPartition1Pgrewind, upstream:TestPartition1SyncReplPgrewind, upstream:TestTimelineForkPgrewind, upstream:TestTimelineForkSyncReplPgrewind | `keeper_lost_data`, `keeper_pg_rewind`, `keeper_pg_rewind_after_crash`, `sentinel_failover_and_rejoin`, `sentinel_partition`, `sentinel_standby_misses_wal` |
| F12 | `keeper:standby-cluster` | role `standby` | The master keeper follows an external primary; promotion opens it read-write | doc/standbycluster.md, upstream:TestPromoteStandbyCluster, upstream:TestInitStandbyCluster, upstream:TestForceFailStandbyCluster, upstream:TestForceFailSyncReplStandbyCluster, upstream:TestFailoverTooMuchLagStandbyCluster, upstream:TestFailoverFailedStandbyCluster, upstream:TestOldMasterRestartStandbyCluster, upstream:TestPartition1StandbyCluster | `keeper_standby_cluster`, `keeper_standby_cluster_archive`, `sentinel_standby_cluster_failover`, `e2e_standby_promotion` |

## G. Sentinel decisions

| ID | Interface | Inputs | Expected behavior | Contract source | Cases |
|----|-----------|--------|-------------------|-----------------|-------|
| G01 | `sentinel:election` | two sentinels, then the leader ends | One leader; the other takes over | doc/architecture.md | `sentinel_leader_change` |
| G02 | `sentinel:failover` | the master keeper fails | The best standby becomes master | doc/architecture.md, upstream:TestFailover, upstream:TestInitWithMultipleKeepers, upstream:TestFailoverStandbyCluster, upstream:TestFailoverSyncReplStandbyCluster, upstream:TestFailoverFailed, upstream:TestFailedStandby, upstream:TestPartition1, upstream:TestPartition1SyncRepl | `proxy_master_change`, `sentinel_failover_and_rejoin`, `sentinel_choice_of_standby`, `sentinel_initial_election`, `sentinel_partition`, `sentinel_standby_cluster_failover`, `e2e_three_keepers` |
| G03 | `sentinel:lag-limit` | a standby behind by more than `maxStandbyLag` | It is not elected | doc/cluster_spec.md, upstream:TestFailoverTooMuchLag | `sentinel_lag_limit`, `sentinel_choice_of_standby` |
| G04 | `sentinel:rejoin` | the old master returns | It becomes a standby of the new master | doc/architecture.md, upstream:TestOldMasterRestart, upstream:TestTimelineFork, upstream:TestStandbyCantSync, upstream:TestDisappearedKeeperData | `keeper_lost_data`, `sentinel_failover_and_rejoin`, `sentinel_partition`, `sentinel_standby_misses_wal`, `e2e_three_keepers` |
| G05 | `sentinel:force-fail` | `failkeeper` on the master | Another keeper becomes master; alone, the same keeper stays master | doc/forcefailover.md, upstream:TestForceFail, upstream:TestForceFailSyncRepl | `sentinel_force_fail`, `sentinel_force_fail_alone`, `e2e_three_keepers` |
| G06 | `sentinel:dead-keeper-removal` | a keeper silent past the interval | It leaves clusterdata | doc/cluster_spec.md, upstream:TestKeeperRemoval | `sentinel_dead_keeper_removal`, `sentinel_dead_keeper_kept`, `sentinel_remove_live_keeper` |
| G07 | `sentinel:enabled-proxies` | a proxy joins or leaves | The enabled list follows | upstream:TestSentinelEnabledProxies | `proxy_waits_for_sentinel`, `sentinel_enabled_proxies` |
| G08 | `sentinel:sync-failover` | master fails with synchronous replication | Only a synchronous standby is elected | doc/syncrepl.md, upstream:TestFailoverSyncRepl, upstream:TestFailoverFailedSyncRepl, upstream:TestSyncStandbyNotInSync, upstream:TestOldMasterRestartSyncRepl, upstream:TestTimelineForkSyncRepl | `sentinel_sync_failover`, `e2e_synchronous` |

## H. Store contract

| ID | Interface | Inputs | Expected behavior | Contract source | Cases |
|----|-----------|--------|-------------------|-----------------|-------|
| H01 | `record:clusterdata` | running cluster | JSON with `formatVersion`, `changeTime`, `cluster`, `keepers`, `dbs`, `proxy` | internal/cluster/cluster.go | `ctl_init_default`, `ctl_clusterdata_read`, `ctl_clusterdata_format_version`, `stores_lifecycle` |
| H02 | `record:keepers-info`, `record:sentinels-info`, `record:proxies-info` | running components | One JSON record per component; it expires after the component ends | internal/store/store.go | `stores_lifecycle`, `stores_records_expire` |
| H03 | `record:sentinel-leader` | running sentinel | Holds the leader's UID; released or expired after it ends | internal/store/store.go | `sentinel_leader_change`, `stores_lifecycle`, `stores_records_expire` |
| H04 | `store:lifecycle` | `etcdv2`, `etcd`, `etcdv3`, `consul`, `kubernetes` | Init, election, standby, failover and read-back work on each backend | doc/architecture.md, upstream:TestFailover | `stores_lifecycle`, `stores_endpoints_list`, `e2e_kubernetes_pods` |
| H05 | `store:kubernetes` | `POD_NAME`, labeled pods | ConfigMap `stolon-cluster-<name>` with annotations `stolon-clusterdata` and the leader lock; pod annotation `stolon-status`; labels `component` and `stolon-cluster` | internal/store/k8s.go | `stores_kubernetes_layout`, `stores_kubernetes_pod_name`, `e2e_kubernetes_pods` |
| H06 | `store:isolation` | two clusters; two prefixes | Clusters do not affect each other | doc/commands/stolonctl.md | `stores_isolation` |
| H07 | `stolonctl --store-ca-file`, `stolonctl --store-cert-file`, `stolonctl --store-key`, `stolonctl --store-skip-tls-verify`, `stolon-{keeper,sentinel,proxy} --store-ca-file`, `stolon-{keeper,sentinel,proxy} --store-cert-file`, `stolon-{keeper,sentinel,proxy} --store-key`, `stolon-{keeper,sentinel,proxy} --store-skip-tls-verify` | TLS store that requires a client certificate | Connects with a trusted certificate; fails without it or with an unknown CA; the skip flag accepts any server certificate | doc/commands/stolonctl.md | `stores_tls`, `stores_tls_cluster` |
| H08 | `store:outage` | the store stops answering, then returns | PostgreSQL keeps running; the cluster resumes | doc/faq.md, upstream:TestPartition1 | `stores_outage` |
| H09 | `stolonctl --kubeconfig`, `stolonctl --kube-context`, `stolonctl --kube-namespace` | kubeconfig file, context, namespace | Selects the API server, user and namespace | doc/stolonctl.md | `stores_kubeconfig` |

## I. Service discovery

| ID | Interface | Inputs | Expected behavior | Contract source | Cases |
|----|-----------|--------|-------------------|-----------------|-------|
| I01 | `stolonctl register`, `stolonctl register --register-endpoints`, `stolonctl register --sleep-interval`, `stolonctl register --debug` | Consul address, interval | Registers each healthy standby under the cluster's name and repeats | doc/service_discovery.md, doc/commands/stolonctl_register.md | `register_standby` |
| I02 | `stolonctl register --register-master` | flag | Registers the master as well | doc/service_discovery.md | `register_master_and_tags` |
| I03 | `stolonctl register --tag-master-as`, `stolonctl register --tag-slave-as` | comma-separated tags | Tags the entries; tags follow a role change | doc/commands/stolonctl_register.md | `register_standby`, `register_master_and_tags`, `register_follows_change` |
| I04 | `stolonctl register --register-backend` | `consul`, other | Another backend exits 1 | doc/commands/stolonctl_register.md | `register_rejects` |
| I05 | `stolonctl register --register-ca-file`, `stolonctl register --register-cert-file`, `stolonctl register --register-key`, `stolonctl register --register-skip-tls-verify` | TLS Consul | Connects over TLS | doc/commands/stolonctl_register.md | `register_tls` |
| I06 | `register:deregistration` | a keeper leaves; `register` ends | The entry leaves the catalog | doc/service_discovery.md | `register_follows_change`, `register_ends` |
