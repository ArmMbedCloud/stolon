# Case matrix

One row for each operation of [api-inventory.md](api-inventory.md), one column for each class of behavior. A cell names the tests that cover the class, or says why the class does not apply. `case[parameter]` names one input of a parametrized case; [cases.tsv](cases.tsv) has the specification of every case.

| Class | Question |
|-------|----------|
| Success | Does the operation do what the contract says for valid input? |
| Invalid input | Is malformed, contradictory or missing input refused, with a reason and without a side effect? |
| Authorization | What happens without the right credential? Applies when the operation takes a credential, or reaches a store or a database that asks for one |
| Boundary | What happens at the ends of a range, with an empty value, or when the operation repeats? |
| Error response | What does a caller see when something outside the input fails: a store, a process, a file? |

`make func-inventory-check` compares this page with the inventory, with cases.tsv and with `tests/expected/`. A cell that starts with `gap:` names a class that applies and has no test.

| ID | Success | Invalid input | Authorization | Boundary | Error response |
|----|---------|---------------|---------------|----------|----------------|
| A01 | `ctl_help` | `ctl_unknown_command[init_--no-such-flag]` | n/a: takes no credential | `ctl_no_arguments` | `ctl_help[help]` |
| A02 | `ctl_version` | n/a: takes no input | n/a: takes no credential | n/a: one fixed answer | n/a: reads no store, file or process |
| A03 | `ctl_no_arguments` | `ctl_unknown_command` | n/a: takes no credential | `ctl_no_arguments` | n/a: reads no store, file or process |
| A04 | `ctl_init_default`, `ctl_init_argument` | `ctl_init_rejects` | `ctl_store_refused[init]` | `ctl_init_replaces_cluster` | `ctl_store_unreachable[init]` |
| A05 | `ctl_init_file`, `ctl_init_stdin` | `ctl_init_rejects[malformed]` | n/a: reads a file or stdin; the store access is A04 | `ctl_init_stdin` | `ctl_init_rejects[missing-file]` |
| A06 | `ctl_init_answers_yes`, `ctl_init_answers_no` | `ctl_init_answers_yes` | n/a: takes no credential | `ctl_init_replaces_cluster` | `ctl_init_no_input` |
| A07 | n/a: the row holds the refusals of A04 | `ctl_init_rejects` | n/a: takes no credential | `ctl_init_rejects[no-init-mode]` | `ctl_init_rejects[missing-file]` |
| A08 | `ctl_status_healthy` | `ctl_status_unknown_format` | `ctl_store_refused[status]` | `ctl_status_without_components`, `ctl_status_tree` | `ctl_status_uninitialized[text]`, `ctl_store_unreachable[status]` |
| A09 | `ctl_status_healthy` | `ctl_status_unknown_format` | `ctl_store_refused[status]` | `ctl_status_without_components` | `ctl_status_uninitialized[json]`, `ctl_store_unreachable[status]` |
| A10 | `ctl_spec` | n/a: takes no input | `ctl_store_refused[spec]` | `ctl_init_default` | `ctl_uninitialized[spec]`, `ctl_store_unreachable[spec]` |
| A11 | `ctl_spec_defaults` | n/a: takes no input | `ctl_store_refused[spec]` | `spec_accepts` | `ctl_uninitialized[spec_--defaults]` |
| A12 | `ctl_update_replace` | `ctl_update_rejects` | `ctl_store_refused[update]` | `ctl_write_conflict[update]` | `ctl_uninitialized[update_initMode_new_]`, `ctl_store_unreachable[update]` |
| A13 | `ctl_update_patch` | `ctl_update_rejects[malformed-patch]`, `ctl_update_rejects[invalid-patch]` | `ctl_store_refused[patch]` | `ctl_update_patch_null`, `ctl_write_conflict[patch]` | `ctl_uninitialized[update_--patch_]`, `ctl_store_unreachable[patch]` |
| A14 | `ctl_update_file` | `ctl_update_rejects[both-sources]` | n/a: reads a file or stdin; the store access is A12 | `ctl_update_file` | `ctl_update_rejects[missing-file]` |
| A15 | n/a: the row holds the refusals of A12 to A14 | `ctl_update_rejects` | n/a: takes no credential | `ctl_update_rejects[no-source]` | `ctl_update_rejects[missing-file]` |
| A16 | `ctl_promote_standby`, `e2e_standby_promotion` | `ctl_promote_rejects` | `ctl_store_refused[promote]` | `ctl_promote_master`, `ctl_write_conflict[promote]` | `ctl_uninitialized[promote_--yes]`, `ctl_store_unreachable[promote]` |
| A17 | `ctl_failkeeper`, `sentinel_force_fail` | `ctl_failkeeper_rejects` | `ctl_store_refused[failkeeper]` | `sentinel_force_fail_alone`, `ctl_write_conflict[failkeeper]` | `ctl_uninitialized[failkeeper_keeper0]`, `ctl_store_unreachable[failkeeper]` |
| A18 | `ctl_removekeeper`, `sentinel_remove_live_keeper` | `ctl_removekeeper_rejects` | `ctl_store_refused[removekeeper]` | `ctl_write_conflict[removekeeper]` | `ctl_uninitialized[removekeeper_keeper0]`, `ctl_store_unreachable[removekeeper]` |
| A19 | `ctl_clusterdata_read` | n/a: takes no input | `ctl_store_refused[clusterdata-read]` | `ctl_clusterdata_read` | `ctl_uninitialized[clusterdata_read]`, `ctl_store_unreachable[clusterdata-read]` |
| A20 | `ctl_clusterdata_write` | `ctl_clusterdata_write_rejects` | `ctl_store_refused[clusterdata-write]` | `ctl_clusterdata_write_existing` | `ctl_clusterdata_write_rejects[missing-file]`, `ctl_clusterdata_format_version`, `ctl_store_unreachable[clusterdata-write]` |
| A21 | `ctl_init_default` | `ctl_store_options` | n/a: names a cluster and a store; credentials are H07 and H09 | `ctl_store_options[no-cluster-name]` | n/a: reads no store, file or process |
| A22 | `ctl_environment`, `stores_isolation` | `ctl_store_endpoints[mixed-schemes-etcdv3]`, `ctl_store_endpoints[bad-scheme-etcdv3]` | n/a: an address and a path; credentials are H07 | `stores_default_endpoints`, `stores_endpoints_list` | `ctl_store_endpoints[unreachable-etcdv3]` |
| A23 | `ctl_environment` | `ctl_environment_invalid` | n/a: takes no credential | `ctl_environment` | n/a: reads no store, file or process |
| A24 | `ctl_environment` | n/a: any text is accepted and unused | n/a: takes no credential | n/a: the value has no effect | n/a: reads no store, file or process |
| B01 | `spec_accepts[sleepInterval_compound]`, `metrics_times` | `spec_rejects[sleepInterval_negative]`, `spec_rejects[sleepInterval_without_unit]` | n/a: a specification field; the store checks the credential | `spec_accepts[sleepInterval_zero]` | n/a: a pause has no failure |
| B02 | `spec_accepts[requestTimeout_compound]` | `spec_rejects[requestTimeout_negative]`, `spec_rejects[requestTimeout_without_unit]` | n/a: a specification field; the store checks the credential | `spec_accepts[requestTimeout_zero]` | `sentinel_postgres_frozen` |
| B03 | `spec_accepts[convergenceTimeout_compound]` | `spec_rejects[convergenceTimeout_negative]`, `spec_rejects[convergenceTimeout_without_unit]` | n/a: a specification field; the store checks the credential | `spec_accepts[convergenceTimeout_zero]` | `sentinel_convergence_timeout` |
| B04 | `spec_accepts[initTimeout_compound]` | `spec_rejects[initTimeout_negative]`, `spec_rejects[initTimeout_without_unit]` | n/a: a specification field; the store checks the credential | `spec_accepts[initTimeout_zero]` | `keeper_init_timeout` |
| B05 | `spec_accepts[syncTimeout_compound]` | `spec_rejects[syncTimeout_negative]`, `spec_rejects[syncTimeout_without_unit]` | n/a: a specification field; the store checks the credential | `spec_accepts[syncTimeout_zero]` | `keeper_start_limits[syncTimeout]` |
| B06 | `spec_accepts[dbWaitReadyTimeout_compound]` | `spec_rejects[dbWaitReadyTimeout_negative]`, `spec_rejects[dbWaitReadyTimeout_without_unit]` | n/a: a specification field; the store checks the credential | `spec_accepts[dbWaitReadyTimeout_zero]` | `keeper_start_limits[dbWaitReadyTimeout]` |
| B07 | `spec_accepts[failInterval_compound]`, `sentinel_failover_and_rejoin` | `spec_rejects[failInterval_negative]`, `spec_rejects[failInterval_without_unit]` | n/a: a specification field; the store checks the credential | `spec_accepts[failInterval_zero]` | `sentinel_postgres_frozen` |
| B08 | `spec_accepts[deadKeeperRemovalInterval_compound]`, `sentinel_dead_keeper_removal` | `spec_rejects[deadKeeperRemovalInterval_negative]`, `spec_rejects[deadKeeperRemovalInterval_without_unit]` | n/a: a specification field; the store checks the credential | `spec_accepts[deadKeeperRemovalInterval_zero]` | `sentinel_dead_keeper_kept` |
| B09 | `spec_accepts[proxyCheckInterval_compound]` | `spec_rejects[proxyCheckInterval_negative]`, `spec_rejects[proxyCheckInterval_without_unit]` | n/a: a specification field; the store checks the credential | `spec_accepts[proxyCheckInterval_zero]` | `proxy_store_loss_stops` |
| B10 | `spec_accepts[proxyTimeout_just_above]` | `spec_rejects[proxyTimeout_negative]`, `spec_rejects[proxyTimeout_without_unit]` | n/a: a specification field; the store checks the credential | `spec_accepts[proxyTimeout_just_above]`, `spec_rejects[proxyTimeout_equal]` | `proxy_store_loss_stops` |
| B11 | `keeper_senders` | `spec_rejects[maxStandbys_overflow]` | n/a: a specification field; the store checks the credential | `spec_accepts[maxStandbys_low]`, `spec_accepts[maxStandbys_high]`, `spec_rejects[maxStandbys_zero]` | n/a: the value has no failure of its own |
| B12 | `keeper_max_standbys_per_sender` | `spec_rejects[maxStandbysPerSender_zero]` | n/a: a specification field; the store checks the credential | `spec_accepts[maxStandbysPerSender_low]`, `spec_accepts[maxStandbysPerSender_high]` | `sentinel_dead_keeper_removal` |
| B13 | `sentinel_choice_of_standby` | `spec_rejects[maxStandbyLag_negative]` | n/a: a specification field; the store checks the credential | `spec_accepts[maxStandbyLag_low]`, `spec_accepts[maxStandbyLag_high]` | `sentinel_lag_limit` |
| B14 | `keeper_sync_replication` | `spec_rejects[synchronousReplication_not_boolean]` | n/a: a specification field; the store checks the credential | `keeper_sync_replication` | `keeper_sync_replication_blocks` |
| B15 | `keeper_sync_bounds` | `spec_rejects[minSynchronousStandbys_zero]`, `spec_rejects[maxSynchronousStandbys_zero]`, `spec_rejects[synchronous_standbys_crossed]` | n/a: a specification field; the store checks the credential | `spec_accepts[synchronous_standbys_high]`, `spec_accepts[synchronousReplication]` | `keeper_sync_replication_blocks` |
| B16 | `keeper_senders` | `spec_rejects[additionalWalSenders_negative]` | n/a: a specification field; the store checks the credential | `spec_accepts[additionalWalSenders_low]`, `spec_accepts[additionalWalSenders_high]` | n/a: the value has no failure of its own |
| B17 | `keeper_slots` | `spec_rejects[slot_name]` | n/a: a specification field; the store checks the credential | `spec_rejects[slot_reserved]` | `keeper_slots_exhausted` |
| B18 | `keeper_pg_rewind[True]` | `spec_rejects[usePgrewind_not_boolean]` | n/a: a specification field; the store checks the credential | `keeper_pg_rewind[False]` | `keeper_pg_rewind_after_crash` |
| B19 | `ctl_init_default` | `spec_rejects[initMode_unknown]`, `ctl_update_rejects[init-mode]` | n/a: a specification field; the store checks the credential | `spec_rejects[initMode_missing]` | n/a: selects F01, F02 or F03, which have the failures |
| B20 | `keeper_init_existing` | `spec_rejects[existing_without_configuration]`, `spec_rejects[existing_without_keeper]` | n/a: a specification field; the store checks the credential | `spec_accepts[existing]` | `keeper_init_existing_unknown` |
| B21 | `keeper_merge_parameters[True]` | `spec_rejects[mergePgParameters_not_boolean]` | n/a: a specification field; the store checks the credential | `keeper_merge_parameters[False]` | n/a: the value has no failure of its own |
| B22 | `ctl_promote_standby` | `spec_rejects[role_unknown]`, `spec_rejects[standby_with_new]` | n/a: a specification field; the store checks the credential | `ctl_promote_standby` | n/a: selects F12, which has the failures |
| B23 | `keeper_init_new` | `spec_rejects[newConfig_type]` | n/a: a specification field; the store checks the credential | `spec_accepts[newConfig]` | `keeper_init_new_invalid_locale` |
| B24 | `keeper_init_pitr` | `spec_rejects[pitr_without_configuration]`, `spec_rejects[pitr_without_command]` | n/a: a specification field; the store checks the credential | `keeper_init_pitr_failure` | `keeper_init_pitr_failure` |
| B25 | `keeper_init_pitr` | `spec_rejects[restore_command_type]` | n/a: a specification field; the store checks the credential | `spec_accepts[pitr]` | `keeper_init_pitr_unusable[archive]` |
| B26 | `keeper_init_pitr_target` | `spec_rejects[recovery_target_type]`, `spec_rejects[recovery_target_on_standby]` | n/a: a specification field; the store checks the credential | `spec_accepts[pitr]` | `keeper_init_pitr_unusable[target]` |
| B27 | `keeper_standby_cluster` | `spec_rejects[standby_without_configuration]`, `spec_rejects[standby_settings_type]` | n/a: a specification field; the store checks the credential | `spec_field_name_case` | `e2e_standby_promotion` |
| B28 | `keeper_standby_cluster_archive` | `spec_rejects[standby_archive_type]` | n/a: a specification field; the store checks the credential | `spec_accepts[standby]` | `keeper_standby_cluster_archive` |
| B29 | `keeper_hba_default`, `keeper_hba_strict` | `spec_rejects[access_mode_unknown]` | `keeper_hba_strict` | `spec_accepts[defaultSUReplAccessMode]` | n/a: the value has no failure of its own |
| B30 | `keeper_parameters_reload` | `spec_rejects[pgParameters_number]` | n/a: a specification field; the store checks the credential | `keeper_parameters_managed` | `keeper_parameters_reload` |
| B31 | `keeper_hba_custom` | `spec_rejects[pgHBA_newline]` | `keeper_hba_custom` | `keeper_hba_custom`, `spec_accepts[pgHBA]` | `keeper_hba_malformed` |
| B32 | `keeper_automatic_restart` | `spec_rejects[automaticPgRestart_not_boolean]` | n/a: a specification field; the store checks the credential | `metrics_reload_restart` | n/a: the value has no failure of its own |
| C01 | `process_help_and_version` | n/a: takes no input | n/a: takes no credential | n/a: one fixed answer | n/a: reads no store, file or process |
| C02 | `process_help_and_version` | n/a: takes no input | n/a: takes no credential | n/a: one fixed answer | n/a: reads no store, file or process |
| C03 | `process_environment` | `process_store_options` | n/a: names a cluster and a store; credentials are H07 | `process_store_options` | n/a: reads no store, file or process |
| C04 | `process_environment` | `process_store_options` | n/a: an address and a path; credentials are H07 | `stores_endpoints_list` | `process_store_unreachable` |
| C05 | `process_log_level`, `process_log_color` | `process_log_level` | n/a: takes no credential | `process_log_level` | n/a: reads no store, file or process |
| C06 | `process_environment` | `process_environment_invalid` | n/a: takes no credential | `process_environment` | n/a: a variable is read once, at the start |
| C07 | `metrics_identifier` | `process_malformed_address` | n/a: the listener asks for no credential | n/a: no range; the address is used as given | `process_metrics_address_in_use` |
| C08 | `process_signals`, `keeper_restart` | n/a: takes no input | n/a: takes no credential | `metrics_shutdown` | n/a: a signal has no reply |
| C09 | `process_signals[SIGTERM-proxy]`, `process_signals[SIGINT-proxy]` | n/a: takes no input | n/a: takes no credential | n/a: the process ends at once | n/a: a signal has no reply |
| C10 | `process_keeper_lock` | `process_keeper_required[no_data_dir]` | n/a: takes no credential | `keeper_lost_data` | `process_keeper_lock` |
| C11 | `process_keeper_uid_generated` | `process_keeper_uid` | n/a: takes no credential | `process_keeper_uid_generated` | `process_keeper_uid` |
| C12 | `keeper_changed_address` | `process_keeper_required[no_listen_address]` | n/a: takes no credential | `process_malformed_address[pg-port]` | `process_malformed_address[pg-port]` |
| C13 | `keeper_advertise` | n/a: any text is published as given | n/a: takes no credential | `keeper_changed_address` | n/a: the keeper does not use the address itself |
| C14 | `process_keeper_bin_path` | `process_keeper_bin_path` | n/a: takes no credential | n/a: one directory, no range | `process_keeper_bin_path` |
| C15 | `keeper_roles`, `process_keeper_password_files` | `process_keeper_required` | `keeper_roles`, `keeper_standby_refused[keeper]` | `keeper_same_role`, `process_keeper_password_file_rejects[replication-empty]` | `process_keeper_password_file_rejects[missing]` |
| C16 | `keeper_roles`, `process_keeper_password_files` | `process_keeper_required` | `keeper_roles`, `process_keeper_trust` | `process_keeper_default_superuser`, `process_keeper_password_file_rejects[superuser-empty]` | `process_keeper_password_file_rejects[missing]` |
| C17 | `sentinel_initial_spec` | `process_sentinel_initial_spec_rejects[malformed]`, `process_sentinel_initial_spec_rejects[invalid]` | n/a: takes no credential | `sentinel_initial_spec` | `process_sentinel_initial_spec_rejects[missing]` |
| C18 | `proxy_serves_master` | `process_malformed_address[proxy-port]` | n/a: takes no credential | `process_proxy_address` | `process_proxy_address` |
| C19 | `process_proxy_keepalive[idle]` | `process_proxy_keepalive`, `process_environment_invalid[proxy]` | n/a: takes no credential | `process_proxy_keepalive` | n/a: an option of the socket |
| C20 | `process_deprecated_flags` | n/a: C05 and C11 have the refusals | n/a: takes no credential | n/a: an alias | n/a: an alias |
| D01 | `metrics_identifier`, `metrics_families` | n/a: a GET without parameters | n/a: the endpoint asks for no credential | n/a: always 1 | n/a: a component that does not run serves nothing |
| D02 | `metrics_role_change`, `metrics_families` | n/a: a GET without parameters | n/a: the endpoint asks for no credential | `metrics_role_change` | n/a: a component that does not run serves nothing |
| D03 | `metrics_reload_restart` | n/a: a GET without parameters | n/a: the endpoint asks for no credential | `metrics_reload_restart` | n/a: a component that does not run serves nothing |
| D04 | `metrics_times` | n/a: a GET without parameters | n/a: the endpoint asks for no credential | `metrics_times` | n/a: a component that does not run serves nothing |
| D05 | `metrics_shutdown`, `metrics_times` | n/a: a GET without parameters | n/a: the endpoint asks for no credential | `metrics_times` | n/a: a component that does not run serves nothing |
| D06 | `metrics_role_change`, `metrics_times` | n/a: a GET without parameters | n/a: the endpoint asks for no credential | `sentinel_leader_change` | n/a: a component that does not run serves nothing |
| E01 | `proxy_serves_master` | `proxy_wrong_password` | `proxy_wrong_password` | n/a: the proxy forwards bytes and sets no limit | `proxy_no_clusterdata` |
| E02 | `proxy_master_change` | n/a: a transition of the cluster | n/a: a new session logs in as in E01 | `keeper_changed_address` | `proxy_master_change` |
| E03 | `proxy_no_clusterdata` | n/a: a state of the cluster | n/a: no session reaches PostgreSQL | `proxy_no_clusterdata` | `proxy_no_clusterdata` |
| E04 | `proxy_waits_for_sentinel`, `sentinel_enabled_proxies` | n/a: a state of the cluster | n/a: no session reaches PostgreSQL | `sentinel_enabled_proxies` | `proxy_waits_for_sentinel` |
| E05 | `proxy_store_loss_stops`, `proxy_store_loss_listens` | n/a: a boolean; C06 has an unparsable one | n/a: takes no credential | `proxy_store_loss_listens` | `proxy_store_loss_stops`, `proxy_store_loss_listens` |
| F01 | `keeper_init_new` | `keeper_init_new_invalid_locale` | n/a: creates the roles; F04 has the logins | `sentinel_initial_election`, `keeper_init_timeout` | `keeper_init_timeout` |
| F02 | `keeper_init_existing` | n/a: the specification is the input; B has the refusals | n/a: keeps the roles; F04 has the logins | `keeper_init_existing_unknown` | `keeper_init_existing_unknown` |
| F03 | `keeper_init_pitr` | n/a: the specification is the input; B has the refusals | n/a: keeps the roles; F04 has the logins | `keeper_init_pitr_target` | `keeper_init_pitr_failure`, `keeper_init_pitr_unusable` |
| F04 | `keeper_roles` | `keeper_same_role` | `keeper_roles`, `proxy_wrong_password` | `process_keeper_default_superuser` | `keeper_roles` |
| F05 | `keeper_hba_default`, `keeper_hba_custom` | n/a: the specification is the input; B has the refusals | `keeper_hba_strict`, `keeper_hba_custom` | `keeper_hba_custom` | `keeper_hba_malformed` |
| F06 | `keeper_parameters_reload`, `keeper_automatic_restart` | `keeper_wal_level`, `keeper_wal_keep_segments` | n/a: a specification field; the store checks the credential | `keeper_parameters_managed`, `keeper_senders` | `keeper_parameters_reload` |
| F07 | `keeper_alter_system` | `keeper_alter_system` | `keeper_alter_system` | n/a: every use fails | `keeper_alter_system` |
| F08 | `keeper_slots` | n/a: the specification is the input; B has the refusals | n/a: a specification field; the store checks the credential | `keeper_slots` | `keeper_slots_exhausted` |
| F09 | `keeper_standby` | n/a: takes no input of its own | `keeper_standby_refused[keeper]` | `keeper_changed_address` | `keeper_standby_refused[keeper]` |
| F10 | `keeper_sync_replication` | n/a: the specification is the input; B has the refusals | `keeper_sync_restart_internal` | `keeper_sync_bounds` | `keeper_sync_replication_blocks`, `e2e_synchronous` |
| F11 | `keeper_pg_rewind`, `sentinel_failover_and_rejoin` | n/a: takes no input of its own | n/a: uses the replication role; F09 has the refusal | `sentinel_standby_misses_wal` | `keeper_lost_data`, `keeper_pg_rewind_after_crash` |
| F12 | `keeper_standby_cluster`, `keeper_standby_cluster_archive` | n/a: the specification is the input; B has the refusals | `keeper_standby_refused[standby-cluster]` | `sentinel_standby_cluster_failover` | `e2e_standby_promotion` |
| G01 | `sentinel_leader_change` | n/a: a decision, not a request | n/a: a decision, not a request | `sentinel_initial_election` | `sentinel_leader_change` |
| G02 | `sentinel_failover_and_rejoin` | n/a: a decision, not a request | n/a: a decision, not a request | `sentinel_choice_of_standby`, `sentinel_convergence_timeout` | `sentinel_partition`, `sentinel_postgres_frozen` |
| G03 | `sentinel_lag_limit` | n/a: a decision, not a request | n/a: a decision, not a request | `sentinel_choice_of_standby` | `sentinel_lag_limit` |
| G04 | `sentinel_failover_and_rejoin` | n/a: a decision, not a request | n/a: a decision, not a request | `sentinel_standby_misses_wal` | `sentinel_partition` |
| G05 | `sentinel_force_fail` | `ctl_failkeeper_rejects` | `ctl_store_refused[failkeeper]` | `sentinel_force_fail_alone` | `sentinel_force_fail_alone` |
| G06 | `sentinel_dead_keeper_removal` | n/a: a decision, not a request | n/a: a decision, not a request | `sentinel_dead_keeper_kept` | `sentinel_dead_keeper_kept` |
| G07 | `sentinel_enabled_proxies` | n/a: a decision, not a request | n/a: a decision, not a request | `sentinel_enabled_proxies` | `proxy_waits_for_sentinel` |
| G08 | `sentinel_sync_failover` | n/a: a decision, not a request | n/a: a decision, not a request | `e2e_synchronous` | `keeper_sync_replication_blocks` |
| H01 | `ctl_clusterdata_read`, `stores_lifecycle` | `ctl_clusterdata_format_version`, `stores_unusable_clusterdata[json]` | `stores_tls` | `ctl_init_default` | `stores_unusable_clusterdata` |
| H02 | `stores_lifecycle` | n/a: written by the components, not by a caller | `stores_tls_cluster` | `stores_records_expire` | `stores_records_expire` |
| H03 | `stores_lifecycle`, `sentinel_leader_change` | n/a: written by the components, not by a caller | `stores_tls_cluster` | `stores_records_expire` | `stores_records_expire` |
| H04 | `stores_lifecycle` | `ctl_store_endpoints` | `stores_tls_cluster` | `stores_endpoints_list` | `stores_outage` |
| H05 | `stores_kubernetes_layout`, `e2e_kubernetes_pods` | `stores_kubernetes_pod_name` | `stores_kubernetes_credentials` | `stores_kubernetes_pod_name` | `stores_kubernetes_pod_name` |
| H06 | `stores_isolation` | n/a: any name or path is accepted | n/a: the store grants access to all clusters alike | `stores_isolation` | n/a: the value has no failure of its own |
| H07 | `stores_tls`, `stores_tls_cluster` | `stores_tls` | `stores_tls` | `stores_tls` | `stores_tls` |
| H08 | `stores_outage` | n/a: a failure, not a request | n/a: a failure, not a request | `stores_outage` | `stores_outage` |
| H09 | `stores_kubeconfig` | `stores_kubeconfig` | `stores_kubernetes_credentials` | `stores_kubeconfig` | `stores_kubeconfig` |
| I01 | `register_standby` | `register_rejects`, `register_malformed_options` | `register_tls` | `register_standby` | `register_unreachable` |
| I02 | `register_master_and_tags` | `register_malformed_options` | n/a: a flag; I05 has the credentials | `register_standby` | `register_unreachable` |
| I03 | `register_master_and_tags`, `register_follows_change` | n/a: any text is a tag | n/a: a flag; I05 has the credentials | `register_standby` | n/a: the value has no failure of its own |
| I04 | `register_standby` | `register_rejects[backend]` | n/a: a name; I05 has the credentials | n/a: one accepted value | `register_rejects[backend]` |
| I05 | `register_tls` | `register_malformed_options` | `register_tls` | `register_tls` | `register_tls` |
| I06 | `register_follows_change` | n/a: takes no input of its own | n/a: uses the access of I01 | `register_ends` | `register_ends` |
