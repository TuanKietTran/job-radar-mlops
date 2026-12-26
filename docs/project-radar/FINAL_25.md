# Final 5 tests

Status: supersedes the Final 25 below. List only, not executed. clients/ is in the main checkout, no git worktree. Bourbon Penpot is not a dependency. The app is not finished.

Date: 2026-12-09
Count: 5

Method: every node below was verified by a matching def test_ line under radar/tests, and by grep and read for submission execute: no service.execute in the retained files, only conn.execute for SQL and settings, and test_resume_after_crash_and_retry_backoff uses the workflow engine only. No test files were created or edited, and no pytest run or collection was done for this list.

Coverage: packaging 1; migration 2; model routing 3, 4; workflow resume and retry 5. Auth, approval, submission recovery, and submission idempotency and execute coverage: none in this suite - see Gaps below.

## Final 5 nodes

1. tests/test_standalone_packaging.py::test_wheel_build_and_run_without_source_checkout
2. tests/test_migration_release.py::test_migrate_applies_each_migration_once
3. tests/test_gateway.py::test_route_default_and_stored
4. tests/test_gateway_release.py::test_role_routes_are_applied_at_single_gateway_entry







5. tests/test_workflows.py::test_resume_after_crash_and_retry_backoff




Blockers - missing coverage, not invented:
- Model routing and delegation: test_agent_selected_model_and_delegation_survive_restart has no file (test_release_runtime.py missing) and no def under radar/tests. Gateway route tests 3-4 are the only routing coverage.
- Recovery and scheduler: test_scheduler_due_pause_restart_recovery and test_scheduler_reconciliation_and_adapter_provenance have no file (test_release_scheduler.py missing) and no def.
- Submission idempotency and acquisition: test_recorded_mock_acquisition_requires_approval_and_is_idempotent and test_custom_simulated_outcomes_do_not_become_real_history have no file (test_release_acquisition.py missing) and no def.
- Accounting: test_unknown_usage_and_cost_remain_unknown has no file (test_release_accounting.py missing) and no def.
- Auth gap: no auth coverage in this suite. test_auth_login_session_bearer_and_logout and test_auth_unconfigured_fails_closed were removed with test_release_auth.py; they exist as source only, authored 2026-12-09, not executed, and are not counted here.

## Gaps in this suite

- Auth: none in this suite, both test_release_auth.py cases removed.
- Approval: none in this suite, test_approved_snapshot_keeps_reviewed_version, test_destination_change_invalidates_existing_approval, and test_pipeline_reads_current_approval_and_never_invents_success removed with test_release_workflows.py.
- Recovery: only workflow resume and retry in node 5, submission recovery none, test_challenge_checkpoint_and_receipt_survive_restart and test_running_after_crash_requires_explicit_reconciliation removed with test_release_workflows.py.
- Submission: none in this suite, test_request_is_idempotent and test_duplicate_execute_is_noop removed with test_submissions.py, and test_real_submission_stays_disabled_and_cross_adapter_duplicate_is_blocked removed with test_release_workflows.py, so no execute, idempotency, or real-submission guard coverage.

## Historical 25 - SUPERSEDED

The 25 nodes below are retained as historical only and are superseded by the Final 5 above. Do not use them as the selection. Note: the two auth names in the excluded list below now exist as defs in radar/tests/test_release_auth.py; the other six still have no file and no def.

## Nodes

1. tests/test_standalone_packaging.py::test_wheel_build_and_run_without_source_checkout
2. tests/test_migration_release.py::test_migrate_applies_each_migration_once
3. tests/test_discovery.py::test_canonical_url_budget_and_date_parsing
4. tests/test_discovery.py::test_dedupe_cross_source
5. tests/test_intelligence.py::test_profile_facts_and_verified_portfolio
6. tests/test_matching.py::test_rank_persists_matches
7. tests/test_gateway_release.py::test_schema_is_validated_locally_for_every_provider
8. tests/test_gateway_release.py::test_session_tool_results_are_translated_to_model_output
9. tests/test_gateway_release.py::test_stream_failure_after_output_never_appends_fallback
10. tests/test_release_workflows.py::test_approved_snapshot_keeps_reviewed_version
11. tests/test_release_workflows.py::test_destination_change_invalidates_existing_approval
12. tests/test_release_workflows.py::test_request_and_dispatch_are_exclusive_across_connections
13. tests/test_release_workflows.py::test_challenge_checkpoint_and_receipt_survive_restart
14. tests/test_release_workflows.py::test_running_after_crash_requires_explicit_reconciliation
15. tests/test_release_workflows.py::test_ambiguous_failure_is_not_retried_and_receipt_can_be_recorded
16. tests/test_release_workflows.py::test_real_submission_stays_disabled_and_cross_adapter_duplicate_is_blocked
17. tests/test_release_workflows.py::test_global_and_workflow_pause_block_an_already_approved_attempt
18. tests/test_security.py::test_no_secrets_in_radar
19. tests/test_security.py::test_gateway_config_never_returns_api_key
20. tests/test_security.py::test_real_submissions_refused_by_default
21. tests/test_security.py::test_offline_flow_opens_no_sockets
22. tests/test_submissions.py::test_approve_then_execute_submits_mock
23. tests/test_submissions.py::test_duplicate_execute_is_noop
24. tests/test_submissions.py::test_challenge_pause_and_resume
25. tests/test_workflows.py::test_resume_after_crash_and_retry_backoff
