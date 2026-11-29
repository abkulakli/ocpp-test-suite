# MC/DC of the phase 1 code

Scope: every decision in `src/ocpp_test_suite/` (`if`, conditional expressions, `while`,
comprehension filters, and the operands of `and` / `or` whose value is used as a decision).
A condition is one atomic predicate inside such a decision.

```
lines 98%, MC/DC 100% (332/332 conditions) by the pinning rule and 76% (253/332) with both values pinned, 332 of 332 pinned conditions turned a test red
```

* Line coverage is 98% (1491 statements, 19 missed; branch-aware, `pytest --cov=ocpp_test_suite
  --cov-branch --ignore=tests/acceptance`). The acceptance suite is not part of the number.
* The two MC/DC numbers differ on purpose. The pinning rule (one red mutant per condition)
  gives 100%. The stricter reading, where both the True pin and the False pin must turn a test
  red, gives 76%: the 79 other conditions are shown for one value only. Quote both.
* No tool measures MC/DC, so the number is derived by hand and verified by pinning, as the
  table below shows. It is not a measured value.
* Derived, not pinned: none. Every row below was pinned.
* Conditions removed from the denominator: none. Two pieces of dead or equivalent code were
  deleted instead: the unused `_is_type_id` helper in `frames.py` (three conditions), and the
  `full != "$"` test in `_matching._name`, whose two branches returned the same text.

## How it was verified

For each condition a throwaway copy of the committed tree had that one condition replaced by
`True`, and then by `False`, and the unit suite ran with `-x`. A condition counts as shown when
at least one of the two pins turned a test red. Nothing was ever changed in the real tree (the
mutants lived in copies), and `git status` stayed clean.

* 332 conditions, 664 mutants, rerun on the final committed tree after the review fixes. Every
  condition turned a test red. 253 turned a test red under both pins; 79 under one pin only,
  which means the suite distinguishes one value of the condition and relies on the unchanged
  code for the other.
* The first run found 37 conditions with no red mutant (some were default values of an `or`,
  which are values and not conditions, and the harness stopped counting them). The rest got
  tests or lost a redundant condition: boot resend interval and failure text, the `CallError`
  description, the terminal notes and plurals, the JUnit plans link, report colour and secret
  lists, template list indexing, JSONPath error steps, schema error paths, profile number kinds,
  the unreadable-file reason, and the coverage command output.
* Not seen by this check: arithmetic, statement order, `for` loops, `try`/`except` branches,
  `max`/`min` clamping, and conditions inside call arguments. Pin those by hand when changing them.

## Table

Column "Red when pinned True" names the first test that failed when the condition was forced to
`True`; it exercises the condition when it is false. The next column is the mirror case.

### _framelog.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| _framelog.py:19 | `frame.detail` | test_executor::test_close_instead_of_answer_fails_or_warns | test_executor::test_close_instead_of_answer_fails_or_warns | pinned, both values |
| _framelog.py:20 | `detail.get("reason")` | - | test_executor::test_unexpected_close_fails | pinned, one value |
| _framelog.py:74 | `action not in known_actions(self.ocpp)` | test_cli_run::test_exit_code_matrix | test_executor::test_call_error_expectation | pinned, both values |
| _framelog.py:77 | `errors` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| _framelog.py:79 | `self.lenient` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| _framelog.py:85 | `frame.direction == "event"` | test_cli_run::test_exit_code_matrix | test_executor::test_close_instead_of_answer_fails_or_warns | pinned, both values |
| _framelog.py:86 | `frame.event == "closed"` | test_cli_run::test_exit_code_matrix | test_executor::test_close_instead_of_answer_fails_or_warns | pinned, both values |
| _framelog.py:87 | `self.close_credit > 0` | test_executor::test_close_instead_of_answer_fails_or_warns | test_executor::test_planned_disconnect_and_reconnect_are_not_failures | pinned, both values |
| _framelog.py:95 | `frame.direction == "from_csms"` | test_executor::test_send_raw_outcomes | test_executor::test_malformed_frame_from_csms_fails | pinned, both values |
| _framelog.py:99 | `isinstance(message, Call)` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| _framelog.py:100 | `from_station` | test_executor::test_set_reply_then_await_and_capture | test_cli_run::test_exit_code_matrix | pinned, both values |
| _framelog.py:106 | `isinstance(message, CallResult)` | test_executor::test_call_error_expectation | test_cli_run::test_exit_code_matrix | pinned, both values |
| _framelog.py:108 | `from_station` | test_cli_run::test_exit_code_matrix | test_executor::test_schema_failure_in_a_station_reply_is_labelled_as_the_simulator | pinned, both values |
| _framelog.py:112 | `self.sent.get(message.uid)` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| _framelog.py:114 | `action is not None` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| _framelog.py:116 | `from_station` | test_executor::test_call_error_expectation | - | pinned, one value |

### _hooks.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| _hooks.py:27 | `self.timed_out` | test_executor::test_set_reply_then_await_and_capture | - | pinned, one value |
| _hooks.py:27 | `self.error is not None` | test_executor::test_set_reply_then_await_and_capture | - | pinned, one value |
| _hooks.py:31 | `self.error is not None` | test_executor::test_hook_env_failure_timeout | test_executor::test_hook_that_cannot_be_spawned_fails_with_a_reason | pinned, both values |
| _hooks.py:33 | `self.timed_out` | test_executor::test_hook_env_failure_timeout | test_executor::test_hook_env_failure_timeout | pinned, both values |
| _hooks.py:35 | `self.stderr_tail` | test_executor::test_hook_env_failure_timeout | test_executor::test_hook_env_failure_timeout | pinned, both values |

### _matching.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| _matching.py:13 | `isinstance(expected, bool)` | test_executor::test_send_match_pass_and_mismatch_fail | test_matching::test_mismatches | pinned, both values |
| _matching.py:13 | `isinstance(actual, bool)` | test_executor::test_send_match_pass_and_mismatch_fail | test_matching::test_mismatches | pinned, both values |
| _matching.py:14 | `isinstance(expected, bool)` | test_matching::test_mismatches | test_matching::test_matches | pinned, both values |
| _matching.py:14 | `isinstance(actual, bool)` | test_matching::test_mismatches | test_matching::test_matches | pinned, both values |
| _matching.py:27 | `isinstance(expected, dict)` | test_executor::test_set_reply_then_await_and_capture | test_matching::test_matches | pinned, both values |
| _matching.py:27 | `len(expected) == 1` | - | test_matching::test_matches | pinned, one value |
| _matching.py:28 | `isinstance(options, list)` | test_executor::test_send_match_pass_and_mismatch_fail | test_matching::test_matches | pinned, both values |
| _matching.py:30 | `any(problem is None for problem in problems)` | test_matching::test_mismatches | test_matching::test_matches | pinned, both values |
| _matching.py:33 | `isinstance(expected, dict)` | test_executor::test_send_match_pass_and_mismatch_fail | test_executor::test_send_match_pass_and_mismatch_fail | pinned, both values |
| _matching.py:34 | `isinstance(actual, dict)` | test_matching::test_mismatches | test_executor::test_send_match_pass_and_mismatch_fail | pinned, both values |
| _matching.py:37 | `key not in actual` | test_executor::test_send_match_pass_and_mismatch_fail | test_matching::test_matches | pinned, both values |
| _matching.py:40 | `problem` | - | test_executor::test_send_match_pass_and_mismatch_fail | pinned, one value |
| _matching.py:43 | `isinstance(expected, list)` | test_executor::test_send_match_pass_and_mismatch_fail | test_matching::test_matches | pinned, both values |
| _matching.py:44 | `isinstance(actual, list)` | - | test_matching::test_matches | pinned, one value |
| _matching.py:47 | `any(mismatch(item, candidate, path) is None for candidate in actual)` | test_matching::test_mismatches | test_matching::test_matches | pinned, both values |
| _matching.py:50 | `_same_scalar(expected, actual)` | test_executor::test_send_match_pass_and_mismatch_fail | test_executor::test_send_match_pass_and_mismatch_fail | pinned, both values |
| _matching.py:56 | `key is None` | - | test_executor::test_await_timeout_reports_how_many_calls_arrived_and_why_none_matched | pinned, one value |
| _matching.py:62 | `len(text) <= 80` | - | test_executor::test_await_timeout_reports_how_many_calls_arrived_and_why_none_matched | pinned, one value |

### adapters/__init__.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| adapters/__init__.py:137 | `ep.name == name` | test_adapters_contract::test_load_adapter_unknown_name_lists_installed | test_adapters_contract::test_load_adapter_known_entry_point_name | pinned, both values |
| adapters/__init__.py:138 | `matches` | test_adapters_contract::test_load_adapter_unknown_name_lists_installed | test_adapters_contract::test_load_adapter_known_entry_point_name | pinned, both values |
| adapters/__init__.py:139 | `", ".join(installed_adapter_names())` | test_adapters_contract::test_load_adapter_unknown_name_lists_installed | test_adapters_contract::test_load_adapter_unknown_name_lists_installed | pinned, both values |

### cli.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| cli.py:113 | `scenarios` | test_cli_run::test_zero_matched | test_cli_run::test_exit_code_matrix | pinned, both values |
| cli.py:122 | `password` | test_cli_run::test_password_from_env | test_cli_run::test_password_from_env | pinned, both values |
| cli.py:124 | `security_profile is None` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_cli_run::test_exit_code_matrix | pinned, both values |
| cli.py:141 | `s` | test_cli_run::test_only_secrets_that_are_set_are_redacted | test_cli_run::test_only_secrets_that_are_set_are_redacted | pinned, both values |
| cli.py:143 | `no_color` | test_cli_run::test_color_needs_a_terminal_and_no_no_color_flag | test_cli_run::test_color_needs_a_terminal_and_no_no_color_flag | pinned, both values |
| cli.py:146 | `junit_path is not None` | test_cli_run::test_exit_code_matrix | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | pinned, both values |
| cli.py:148 | `html_path is not None` | test_cli_run::test_exit_code_matrix | test_cli_run::test_secrets_never_reach_reports | pinned, both values |
| cli.py:152 | `outcome.setup_error` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| cli.py:154 | `any(r.status == "fail" for r in outcome.results)` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| cli.py:168 | `', '.join(s.tags)` | test_cli_run::test_list_offline | test_cli_run::test_list_offline | pinned, both values |
| cli.py:169 | `', '.join(s.requires)` | test_cli_run::test_list_offline | test_cli_run::test_list_offline | pinned, both values |
| cli.py:171 | `', '.join(s.spec_refs)` | test_cli_run::test_list_offline | test_cli_run::test_list_offline | pinned, both values |
| cli.py:173 | `len(scenarios) == 1` | test_cli_run::test_list_offline | - | pinned, one value |
| cli.py:216 | `write` | - | test_coverage::test_not_wire_testable_requires_reason | pinned, one value |
| cli.py:216 | `check` | - | test_coverage::test_readme_block_stale | pinned, one value |
| cli.py:221 | `coverage_matrix.readme_block(text) is None` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_an_end_marker_before_the_start_marker_is_missing_markers | pinned, both values |
| cli.py:227 | `write` | test_coverage::test_readme_block_stale | test_coverage::test_not_wire_testable_requires_reason | pinned, both values |
| cli.py:229 | `coverage_matrix.readme_block(text) != table` | test_coverage::test_not_wire_testable_requires_reason | test_coverage::test_readme_block_stale | pinned, both values |
| cli.py:233 | `check` | test_coverage::test_markdown_flag_prints_the_table | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| cli.py:233 | `write` | test_coverage::test_markdown_flag_prints_the_table | test_coverage::test_an_end_marker_before_the_start_marker_is_missing_markers | pinned, both values |
| cli.py:235 | `check` | - | test_coverage::test_unknown_ref_fails_check | pinned, one value |
| cli.py:237 | `found if check else marker_problems` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| cli.py:237 | `check` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| cli.py:239 | `check` | test_coverage::test_check_and_write_say_what_they_did | test_coverage::test_check_and_write_say_what_they_did | pinned, both values |

### coverage.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| coverage.py:91 | `total` | - | test_coverage::test_markdown_counts | pinned, one value |
| coverage.py:99 | `isinstance(doc, dict)` | - | test_coverage::test_unknown_ref_fails_check | pinned, one value |
| coverage.py:100 | `isinstance(entries, dict)` | - | test_coverage::test_unknown_ref_fails_check | pinned, one value |
| coverage.py:104 | `value` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_not_wire_testable_requires_reason | pinned, both values |
| coverage.py:105 | `isinstance(value, dict)` | - | test_coverage::test_unknown_ref_fails_check | pinned, one value |
| coverage.py:115 | `version == "1.6"` | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | test_coverage::test_markdown_counts | pinned, both values |
| coverage.py:116 | `ref.startswith("1.6J:")` | test_coverage::test_markdown_counts | test_coverage::test_markdown_counts | pinned, both values |
| coverage.py:120 | `ref.startswith("OCPP-J:")` | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | pinned, both values |
| coverage.py:122 | `_GENERIC.match(ref)` | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | pinned, both values |
| coverage.py:125 | `match` | - | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | pinned, one value |
| coverage.py:139 | `req.status not in STATUSES` | test_coverage::test_not_wire_testable_requires_reason | test_coverage::test_an_unknown_status_fails_check | pinned, both values |
| coverage.py:143 | `req.status == NOT_WIRE_TESTABLE` | test_coverage::test_not_wire_testable_requires_reason | test_coverage::test_not_wire_testable_requires_reason | pinned, both values |
| coverage.py:144 | `isinstance(req.reason, str)` | test_coverage::test_not_wire_testable_requires_reason | test_coverage::test_not_wire_testable_requires_reason | pinned, both values |
| coverage.py:144 | `req.reason.strip()` | test_coverage::test_a_reason_that_is_not_a_non_blank_string_fails_check | test_coverage::test_not_wire_testable_requires_reason | pinned, both values |
| coverage.py:146 | `req.id in cited` | test_coverage::test_not_wire_testable_requires_reason | test_coverage::test_citing_a_not_wire_testable_requirement_fails_check | pinned, both values |
| coverage.py:156 | `req.status == NOT_WIRE_TESTABLE` | test_coverage::test_markdown_counts | test_coverage::test_markdown_counts | pinned, both values |
| coverage.py:162 | `b in order` | - | test_coverage::test_the_committed_matrices_and_readme_pass_check | pinned, one value |
| coverage.py:175 | `r.block not in OUTSIDE_TOTAL` | test_coverage::test_markdown_counts | test_coverage::test_markdown_counts | pinned, both values |
| coverage.py:176 | `r.block in OUTSIDE_TOTAL` | test_coverage::test_the_committed_matrices_and_readme_pass_check | test_coverage::test_markdown_counts | pinned, both values |
| coverage.py:203 | `start < 0` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_the_readme_needs_the_markers | pinned, both values |
| coverage.py:203 | `end < start` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_an_end_marker_before_the_start_marker_is_missing_markers | pinned, both values |

### executor.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| executor.py:129 | `task.cancelled()` | test_executor::test_hook_env_failure_timeout | - | pinned, one value |
| executor.py:132 | `error is not None` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_unexpected_hook_task_error_fails_with_a_reason | pinned, both values |
| executor.py:136 | `outcome.failed` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_hook_env_failure_timeout | pinned, both values |
| executor.py:140 | `task.done()` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_hook_env_failure_timeout | pinned, both values |
| executor.py:141 | `problem` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_hook_env_failure_timeout | pinned, both values |
| executor.py:145 | `self.hooks` | test_cli_run::test_exit_code_matrix | test_executor::test_hook_env_failure_timeout | pinned, both values |
| executor.py:157 | `True` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| executor.py:161 | `hit` | test_executor::test_log_lag_tolerated | test_cli_run::test_exit_code_matrix | pinned, both values |
| executor.py:163 | `time.monotonic() >= end` | test_executor::test_log_lag_tolerated | TIMEOUT | pinned, both values |
| executor.py:170 | `isinstance(step, Send)` | test_executor::test_malformed_frame_from_csms_fails | test_cli_run::test_exit_code_matrix | pinned, both values |
| executor.py:174 | `step.setup` | test_executor::test_send_match_pass_and_mismatch_fail | test_executor::test_failing_setup_step_aborts_the_run | pinned, both values |
| executor.py:179 | `isinstance(step, SendRaw)` | test_executor::test_malformed_frame_from_csms_fails | test_executor::test_capability_raised_mid_run_is_a_skip | pinned, both values |
| executor.py:181 | `isinstance(step, SetReply)` | test_executor::test_malformed_frame_from_csms_fails | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| executor.py:182 | `step.reply is not None` | - | test_executor::test_set_reply_then_await_and_capture | pinned, one value |
| executor.py:184 | `isinstance(step, Await)` | test_executor::test_malformed_frame_from_csms_fails | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| executor.py:186 | `isinstance(step, Capture)` | test_executor::test_malformed_frame_from_csms_fails | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| executor.py:188 | `isinstance(step, Sleep)` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_sleep_step_waits | pinned, both values |
| executor.py:190 | `isinstance(step, Disconnect)` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_planned_disconnect_and_reconnect_are_not_failures | pinned, both values |
| executor.py:193 | `isinstance(step, Reconnect)` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_planned_disconnect_and_reconnect_are_not_failures | pinned, both values |
| executor.py:195 | `isinstance(step, Trigger)` | - | test_executor::test_set_reply_then_await_and_capture | pinned, one value |
| executor.py:216 | `path.lstrip().startswith("{{")` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_capture_of_a_placeholder_is_rendered_once_and_reused | pinned, both values |
| executor.py:221 | `self.last is None` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_capture_after_a_call_error_does_not_read_the_previous_reply | pinned, both values |
| executor.py:231 | `step.match is not None` | - | test_executor::test_await_timeout_and_mismatch_and_capture_errors | pinned, one value |
| executor.py:239 | `call.action == step.action` | - | test_executor::test_set_reply_then_await_and_capture | pinned, one value |
| executor.py:239 | `mark is None` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | pinned, both values |
| executor.py:239 | `frame.seq > mark` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| executor.py:245 | `match is None` | test_executor::test_await_timeout_and_mismatch_and_capture_errors | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | pinned, both values |
| executor.py:245 | `mismatch(match, call.payload) is None` | test_executor::test_await_timeout_and_mismatch_and_capture_errors | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| executor.py:249 | `taken is None` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | pinned, both values |
| executor.py:251 | `calls` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_await_timeout_and_mismatch_and_capture_errors | pinned, both values |
| executor.py:263 | `True` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| executor.py:265 | `step.setup` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| executor.py:265 | `step.action == "BootNotification"` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| executor.py:267 | `reply is not None` | test_executor::test_boot_without_a_response_message_is_named_as_such | test_cli_run::test_exit_code_matrix | pinned, both values |
| executor.py:268 | `status == self.profile.expected_boot_status` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| executor.py:270 | `reply is None` | test_executor::test_boot_pending_then_accepted | - | pinned, one value |
| executor.py:270 | `status != "Pending"` | test_executor::test_boot_pending_then_accepted | test_executor::test_boot_rejected_raises | pinned, both values |
| executor.py:270 | `resends >= BOOT_MAX_RESENDS` | test_executor::test_boot_pending_then_accepted | TIMEOUT | pinned, both values |
| executor.py:273 | `isinstance(interval, int \| float)` | test_executor::test_boot_pending_with_an_interval_that_is_no_number_waits_the_lower_bound | test_executor::test_boot_pending_wait_is_the_answered_interval_up_to_the_upper_bound | pinned, both values |
| executor.py:278 | `resends` | test_executor::test_boot_failure_text_counts_resends_only_when_there_were_some | test_executor::test_boot_failure_text_counts_resends_only_when_there_were_some | pinned, both values |
| executor.py:281 | `status is not None` | test_executor::test_boot_without_a_response_message_is_named_as_such | test_executor::test_boot_pending_forever_raises_after_three_resends | pinned, both values |
| executor.py:296 | `match is not None` | - | test_executor::test_send_match_pass_and_mismatch_fail | pinned, one value |
| executor.py:298 | `expect.within is not None` | test_cli_run::test_exit_code_matrix | - | pinned, one value |
| executor.py:305 | `self.log.replies.get(uid)` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| executor.py:306 | `f.seq > mark` | - | test_executor::test_close_instead_of_answer_fails_or_warns | pinned, one value |
| executor.py:310 | `hit is None` | test_cli_run::test_exit_code_matrix | test_executor::test_send_timeout_names_action | pinned, both values |
| executor.py:312 | `hit[0] == "closed"` | test_cli_run::test_exit_code_matrix | test_executor::test_close_instead_of_answer_fails_or_warns | pinned, both values |
| executor.py:316 | `expect.close_is_warn` | test_executor::test_close_instead_of_answer_fails_or_warns | test_executor::test_close_instead_of_answer_fails_or_warns | pinned, both values |
| executor.py:322 | `frame.at > deadline` | test_cli_run::test_exit_code_matrix | test_executor::test_late_response_reported_as_late | pinned, both values |
| executor.py:327 | `isinstance(message, CallError)` | test_cli_run::test_exit_code_matrix | test_executor::test_call_error_expectation | pinned, both values |
| executor.py:328 | `expect.call_error is None` | test_executor::test_call_error_expectation | test_executor::test_call_error_expectation | pinned, both values |
| executor.py:331 | `message.description` | test_executor::test_an_unexpected_call_error_names_its_description_only_when_it_has_one | test_executor::test_an_unexpected_call_error_names_its_description_only_when_it_has_one | pinned, both values |
| executor.py:333 | `message.code not in expect.call_error` | test_executor::test_call_error_expectation | test_executor::test_call_error_expectation | pinned, both values |
| executor.py:339 | `expect.call_error is not None` | test_cli_run::test_exit_code_matrix | test_executor::test_call_error_expectation | pinned, both values |
| executor.py:345 | `expect.match is not None` | test_cli_run::test_exit_code_matrix | test_executor::test_send_match_pass_and_mismatch_fail | pinned, both values |
| executor.py:346 | `problem` | test_cli_run::test_exit_code_matrix | test_executor::test_send_match_pass_and_mismatch_fail | pinned, both values |
| executor.py:353 | `expect.within is not None` | test_executor::test_send_raw_outcomes | - | pinned, one value |
| executor.py:360 | `frame.seq > mark` | - | test_executor::test_send_raw_outcomes | pinned, one value |
| executor.py:362 | `f.seq > mark` | - | test_executor::test_send_raw_outcomes | pinned, one value |
| executor.py:365 | `hit is None` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | pinned, both values |
| executor.py:367 | `expect.no_answer_is_warn` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | pinned, both values |
| executor.py:371 | `hit[0] == "closed"` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | pinned, both values |
| executor.py:374 | `expect.close_is_warn` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | pinned, both values |
| executor.py:379 | `expect.call_error is not None` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | pinned, both values |
| executor.py:379 | `error.code not in expect.call_error` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | pinned, both values |
| executor.py:387 | `isinstance(st, Trigger)` | test_cli_run::test_exit_code_matrix | test_executor::test_trigger_without_a_hook_is_skipped_before_any_station | pinned, both values |
| executor.py:389 | `profile.has(key)` | test_cli_run::test_unmet_profile_requirement_skips | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| executor.py:399 | `level == "fail"` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| executor.py:400 | `failures` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| executor.py:402 | `level == "warn"` | - | test_executor::test_close_instead_of_answer_fails_or_warns | pinned, one value |
| executor.py:403 | `warnings` | test_cli_run::test_exit_code_matrix | test_executor::test_close_instead_of_answer_fails_or_warns | pinned, both values |
| executor.py:425 | `unmet` | test_cli_run::test_exit_code_matrix | test_cli_run::test_unmet_profile_requirement_skips | pinned, both values |
| executor.py:428 | `missing` | test_cli_run::test_exit_code_matrix | test_executor::test_requires_and_capability_skips_without_opening_station | pinned, both values |
| executor.py:439 | `log.has_failure()` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | - | pinned, one value |

### frames.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| frames.py:50 | `isinstance(data, list)` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| frames.py:50 | `data` | test_frames::test_parse_rejects_bad_frames | test_cli_run::test_exit_code_matrix | pinned, both values |
| frames.py:53 | `isinstance(type_id, bool)` | test_cli_run::test_exit_code_matrix | - | pinned, one value |
| frames.py:53 | `isinstance(type_id, int)` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| frames.py:55 | `type_id not in (2, 3, 4)` | test_cli_run::test_exit_code_matrix | test_frames::test_parse_rejects_bad_frames | pinned, both values |
| frames.py:58 | `len(data) != expected_len` | test_cli_run::test_exit_code_matrix | test_frames::test_parse_rejects_bad_frames | pinned, both values |
| frames.py:61 | `isinstance(uid, str)` | test_frames::test_parse_rejects_bad_frames | test_cli_run::test_exit_code_matrix | pinned, both values |
| frames.py:63 | `type_id == 2` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| frames.py:65 | `isinstance(action, str)` | test_frames::test_parse_rejects_bad_frames | test_cli_run::test_exit_code_matrix | pinned, both values |
| frames.py:67 | `isinstance(payload, dict)` | test_frames::test_parse_rejects_bad_frames | test_cli_run::test_exit_code_matrix | pinned, both values |
| frames.py:70 | `type_id == 3` | test_executor::test_call_error_expectation | test_cli_run::test_exit_code_matrix | pinned, both values |
| frames.py:71 | `isinstance(data[2], dict)` | test_frames::test_parse_rejects_bad_frames | test_cli_run::test_exit_code_matrix | pinned, both values |
| frames.py:75 | `isinstance(code, str)` | test_frames::test_parse_rejects_bad_frames | test_executor::test_call_error_expectation | pinned, both values |
| frames.py:77 | `isinstance(description, str)` | test_frames::test_parse_rejects_bad_frames | test_executor::test_call_error_expectation | pinned, both values |
| frames.py:79 | `isinstance(details, dict)` | test_frames::test_parse_rejects_bad_frames | test_executor::test_call_error_expectation | pinned, both values |

### loader.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| loader.py:97 | `error is None` | test_loader::test_unknown_modifier_on_a_known_step_names_the_step | test_cli_run::test_exit_code_matrix | pinned, both values |
| loader.py:100 | `where` | - | test_loader::test_top_level_problems_are_reported_with_the_file | pinned, one value |
| loader.py:104 | `isinstance(value, str)` | test_loader::test_include_nested_fragment | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:106 | `unit == "ms"` | test_loader::test_every_step_kind_is_parsed | test_loader::test_include_inlines_fragment_steps | pinned, both values |
| loader.py:111 | `raw` | test_cli_run::test_exit_code_matrix | test_loader::test_every_step_kind_is_parsed | pinned, both values |
| loader.py:114 | `isinstance(call_error, str)` | test_loader::test_every_step_kind_is_parsed | test_loader::test_every_step_kind_is_parsed | pinned, both values |
| loader.py:117 | `"within" in raw` | test_coverage::test_unknown_ref_fails_check | test_loader::test_every_step_kind_is_parsed | pinned, both values |
| loader.py:119 | `call_error` | test_coverage::test_unknown_ref_fails_check | test_loader::test_every_step_kind_is_parsed | pinned, both values |
| loader.py:126 | `kind == "send"` | test_coverage::test_unknown_ref_fails_check | test_cli_run::test_exit_code_matrix | pinned, both values |
| loader.py:130 | `kind == "send_raw"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:132 | `kind == "set_reply"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:134 | `kind == "await"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:136 | `kind == "capture"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:138 | `kind == "sleep"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:140 | `kind == "disconnect"` | test_loader::test_include_inlines_fragment_steps | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:142 | `kind == "reconnect"` | test_loader::test_include_inlines_fragment_steps | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:144 | `kind == "trigger"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:151 | `isinstance(value, dict)` | test_cli_run::test_exit_code_matrix | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | pinned, both values |
| loader.py:152 | `ANY_OF in value` | test_coverage::test_unknown_ref_fails_check | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | pinned, both values |
| loader.py:154 | `isinstance(alternatives, list)` | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:154 | `alternatives` | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:156 | `len(value) > 1` | test_coverage::test_unknown_ref_fails_check | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | pinned, both values |
| loader.py:160 | `problem` | - | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | pinned, one value |
| loader.py:162 | `isinstance(value, list)` | test_cli_run::test_exit_code_matrix | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | pinned, both values |
| loader.py:165 | `problem` | - | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | pinned, one value |
| loader.py:172 | `isinstance(raw, dict)` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| loader.py:176 | `key in STEP_KINDS` | test_loader::test_unknown_step_key_reports_file_and_step_index | test_cli_run::test_exit_code_matrix | pinned, both values |
| loader.py:177 | `kind is None` | test_cli_run::test_exit_code_matrix | test_loader::test_unknown_step_key_reports_file_and_step_index | pinned, both values |
| loader.py:178 | `", ".join(repr(key) for key in raw)` | test_loader::test_unknown_step_key_reports_file_and_step_index | test_loader::test_unknown_step_key_reports_file_and_step_index | pinned, both values |
| loader.py:185 | `problem` | test_cli_run::test_exit_code_matrix | test_loader::test_unknown_modifier_on_a_known_step_names_the_step | pinned, both values |
| loader.py:187 | `kind == "await"` | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | pinned, both values |
| loader.py:187 | `raw.get("expect")` | test_cli_run::test_exit_code_matrix | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | pinned, both values |
| loader.py:189 | `problem` | test_cli_run::test_exit_code_matrix | test_loader::test_bad_any_of_is_a_scenario_error_naming_the_step | pinned, both values |
| loader.py:201 | `exc.strerror` | test_loader::test_an_unreadable_file_is_reported_with_the_system_reason | test_loader::test_an_unreadable_file_is_reported_with_the_system_reason | pinned, both values |
| loader.py:209 | `isinstance(step, Include)` | test_cli_run::test_exit_code_matrix | test_loader::test_include_inlines_fragment_steps | pinned, both values |
| loader.py:214 | `target.is_relative_to(vroot.resolve())` | test_loader::test_include_missing_or_escaping_path_is_error | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:218 | `target in chain` | test_coverage::test_unknown_ref_fails_check | test_loader::test_include_cycle_is_error | pinned, both values |
| loader.py:221 | `target.is_file()` | - | test_coverage::test_unknown_ref_fails_check | pinned, one value |
| loader.py:224 | `isinstance(doc, dict)` | test_loader::test_include_inlines_fragment_steps | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:225 | `isinstance(fragment, list)` | - | test_coverage::test_unknown_ref_fails_check | pinned, one value |
| loader.py:225 | `fragment` | - | test_coverage::test_unknown_ref_fails_check | pinned, one value |
| loader.py:236 | `isinstance(step, SendRaw)` | test_loader::test_needs_derived_from_steps | test_loader::test_needs_derived_from_steps | pinned, both values |
| loader.py:238 | `isinstance(step, SetReply)` | test_loader::test_needs_derived_from_steps | test_loader::test_needs_derived_from_steps | pinned, both values |
| loader.py:240 | `isinstance(step, Disconnect \| Reconnect)` | test_loader::test_needs_derived_from_steps | test_loader::test_needs_derived_from_steps | pinned, both values |
| loader.py:247 | `isinstance(doc, dict)` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| loader.py:250 | `problem` | test_cli_run::test_exit_code_matrix | test_loader::test_missing_spec_refs_is_error | pinned, both values |
| loader.py:252 | `doc["id"].startswith(f"{vdir}.")` | test_loader::test_version_dir_mismatch_is_error | test_cli_run::test_exit_code_matrix | pinned, both values |
| loader.py:256 | `doc["ocpp"] != VERSION_DIRS[vdir]` | test_cli_run::test_exit_code_matrix | test_loader::test_version_dir_mismatch_is_error | pinned, both values |
| loader.py:289 | `vdir not in VERSION_DIRS` | test_cli_run::test_exit_code_matrix | test_loader::test_unknown_version_is_rejected | pinned, both values |
| loader.py:292 | `vroot.is_dir()` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| loader.py:297 | `FRAGMENTS_DIR in path.relative_to(vroot).parts` | test_cli_run::test_exit_code_matrix | test_coverage::test_unknown_ref_fails_check | pinned, both values |
| loader.py:300 | `scenario.id in scenarios` | test_cli_run::test_exit_code_matrix | test_loader::test_duplicate_id_is_error | pinned, both values |
| loader.py:313 | `wanted_substrings` | test_cli_run::test_exit_code_matrix | test_loader::test_select_substring_and_tags_all_required | pinned, both values |
| loader.py:313 | `any(sub in s.id for sub in wanted_substrings)` | test_loader::test_select_substring_and_tags_all_required | test_loader::test_select_substring_and_tags_all_required | pinned, both values |
| loader.py:313 | `wanted_tags <= set(s.tags)` | test_loader::test_select_substring_and_tags_all_required | test_cli_run::test_exit_code_matrix | pinned, both values |

### profile.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| profile.py:49 | `f.name not in ("hooks",)` | test_profile::test_context_exposes_station_tokens_and_ids | test_executor::test_capture_feeds_later_templates | pinned, both values |
| profile.py:75 | `isinstance(current, dict)` | - | test_executor::test_set_reply_then_await_and_capture | pinned, one value |
| profile.py:75 | `part not in current` | test_executor::test_set_reply_then_await_and_capture | test_cli_run::test_unmet_profile_requirement_skips | pinned, both values |
| profile.py:78 | `current is not None` | - | test_executor::test_set_reply_then_await_and_capture | pinned, one value |
| profile.py:78 | `current != ""` | test_profile::test_has_hooks_and_tokens | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| profile.py:89 | `isinstance(value, dict)` | test_profile::test_invalid_values_are_setup_errors | test_profile::test_loads_every_key | pinned, both values |
| profile.py:89 | `all(         isinstance(k, str) and isinstance(v, str) and v for k,...` | test_profile::test_invalid_values_are_setup_errors | test_profile::test_loads_every_key | pinned, both values |
| profile.py:97 | `integer` | test_profile::test_loads_every_key | test_profile::test_a_wrong_number_kind_is_named | pinned, both values |
| profile.py:98 | `ok` | test_profile::test_invalid_values_are_setup_errors | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | pinned, both values |
| profile.py:98 | `isinstance(value, bool)` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_profile::test_invalid_values_are_setup_errors | pinned, both values |
| profile.py:98 | `math.isfinite(value)` | test_profile::test_non_finite_numbers_are_rejected_naming_the_key | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | pinned, both values |
| profile.py:98 | `value < minimum` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_profile::test_invalid_values_are_setup_errors | pinned, both values |
| profile.py:99 | `integer` | test_profile::test_a_wrong_number_kind_is_named | test_profile::test_a_wrong_number_kind_is_named | pinned, both values |
| profile.py:101 | `integer` | test_profile::test_integer_keys_stay_integers_and_timeouts_become_floats | test_profile::test_integer_keys_stay_integers_and_timeouts_become_floats | pinned, both values |
| profile.py:106 | `path is None` | test_cli_run::test_profile_problems_are_setup_errors | test_cli_run::test_exit_code_matrix | pinned, both values |
| profile.py:109 | `path.is_file()` | - | test_cli_run::test_profile_problems_are_setup_errors | pinned, one value |
| profile.py:115 | `raw is None` | test_cli_run::test_profile_problems_are_setup_errors | test_profile::test_empty_file_gives_defaults | pinned, both values |
| profile.py:117 | `isinstance(raw, dict)` | - | test_cli_run::test_profile_problems_are_setup_errors | pinned, one value |
| profile.py:119 | `k not in KEYS` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_profile::test_profile_unknown_key | pinned, both values |
| profile.py:120 | `unknown` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_profile::test_profile_unknown_key | pinned, both values |
| profile.py:124 | `key in ("station", "id_tokens", "hooks")` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_profile::test_loads_every_key | pinned, both values |
| profile.py:126 | `key in ("connector_id", "evse_id")` | test_profile::test_loads_every_key | test_profile::test_loads_every_key | pinned, both values |
| profile.py:128 | `key == "security_profile"` | test_profile::test_loads_every_key | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | pinned, both values |
| profile.py:130 | `values[key] > 3` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_profile::test_invalid_values_are_setup_errors | pinned, both values |
| profile.py:132 | `key in ("default_timeout", "hooks_timeout")` | test_profile::test_loads_every_key | test_profile::test_loads_every_key | pinned, both values |
| profile.py:134 | `key == "id_token_type"` | test_profile::test_loads_every_key | test_profile::test_id_token_type_outside_the_enum_is_a_setup_error_naming_the_key | pinned, both values |
| profile.py:135 | `value not in ID_TOKEN_TYPES` | test_profile::test_loads_every_key | test_profile::test_id_token_type_outside_the_enum_is_a_setup_error_naming_the_key | pinned, both values |
| profile.py:140 | `isinstance(value, str)` | - | test_profile::test_loads_every_key | pinned, one value |
| profile.py:140 | `value` | test_profile::test_invalid_values_are_setup_errors | test_profile::test_loads_every_key | pinned, both values |
| profile.py:144 | `"station" in values` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_profile::test_partial_station_is_merged_over_defaults | pinned, both values |

### report/_view.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| report/_view.py:43 | `parts.password` | test_cli_run::test_exit_code_matrix | - | pinned, one value |
| report/_view.py:43 | `parts.password` | test_cli_run::test_exit_code_matrix | - | pinned, one value |
| report/_view.py:46 | `s` | - | test_reports::test_secrets_redacted_everywhere | pinned, one value |
| report/_view.py:75 | `head` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_reports::test_junit_counts_no_footer | pinned, both values |
| report/_view.py:89 | `self.plans_url` | test_cli_run::test_exit_code_matrix | test_cli_run::test_quota_keeps_finished_results | pinned, both values |
| report/_view.py:89 | `self.plans_url not in (self.setup_error or "")` | test_reports::test_plans_link_not_repeated_when_the_message_has_it | test_cli_run::test_quota_keeps_finished_results | pinned, both values |
| report/_view.py:95 | `frame.direction == "event"` | test_reports::test_terminal_statuses_and_footer_last | test_reports::test_terminal_events_are_shown | pinned, both values |
| report/_view.py:96 | `frame.detail` | - | test_reports::test_terminal_events_are_shown | pinned, one value |
| report/_view.py:97 | `frame.event` | test_reports::test_terminal_events_are_shown | test_reports::test_terminal_events_are_shown | pinned, both values |
| report/_view.py:107 | `text` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| report/_view.py:136 | `meta.setup_error` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| report/_view.py:137 | `meta.plans_url` | - | test_cli_run::test_quota_keeps_finished_results | pinned, one value |

### report/junit.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| report/junit.py:35 | `res.spec_refs` | - | test_reports::test_junit_counts_no_footer | pinned, one value |
| report/junit.py:37 | `res.frames` | - | test_reports::test_junit_counts_no_footer | pinned, one value |
| report/junit.py:67 | `res.status == "fail"` | test_cli_run::test_setup_error_mid_run_keeps_results_and_writes_reports | test_reports::test_junit_counts_no_footer | pinned, both values |
| report/junit.py:70 | `res.status == "skipped"` | test_cli_run::test_setup_error_mid_run_keeps_results_and_writes_reports | test_cli_run::test_quota_keeps_finished_results | pinned, both values |
| report/junit.py:72 | `res.status == "warn"` | - | test_reports::test_junit_counts_no_footer | pinned, one value |
| report/junit.py:74 | `view.setup_error` | test_reports::test_junit_plans_link_appears_once_and_only_when_it_adds_something | test_reports::test_junit_never_names_the_default_adapter_in_reasons_or_setup_error | pinned, both values |
| report/junit.py:76 | `view.plans_extra` | test_reports::test_junit_plans_link_appears_once_and_only_when_it_adds_something | test_reports::test_junit_plans_link_appears_once_and_only_when_it_adds_something | pinned, both values |
| report/junit.py:79 | `view.plans_extra` | - | test_reports::test_junit_plans_link_appears_once_and_only_when_it_adds_something | pinned, one value |

### report/redact.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| report/redact.py:26 | `secret` | test_reports::test_redact_secrets_urls_and_headers | test_reports::test_redact_secrets_urls_and_headers | pinned, both values |

### report/terminal.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| report/terminal.py:19 | `color` | test_reports::test_terminal_statuses_and_footer_last | test_reports::test_terminal_color_uses_ansi_only_when_asked | pinned, both values |
| report/terminal.py:25 | `res.spec_refs` | - | test_reports::test_terminal_statuses_and_footer_last | pinned, one value |
| report/terminal.py:27 | `res.frames` | - | test_reports::test_terminal_statuses_and_footer_last | pinned, one value |
| report/terminal.py:30 | `skipped` | test_reports::test_terminal_says_how_many_earlier_frames_are_not_shown | test_reports::test_terminal_says_how_many_earlier_frames_are_not_shown | pinned, both values |
| report/terminal.py:48 | `res.status == "fail"` | - | test_reports::test_terminal_statuses_and_footer_last | pinned, one value |
| report/terminal.py:50 | `res.status in ("warn", "skipped")` | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | pinned, both values |
| report/terminal.py:50 | `res.reason` | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | pinned, both values |
| report/terminal.py:51 | `noted` | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | pinned, both values |
| report/terminal.py:54 | `view.setup_error` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| report/terminal.py:56 | `view.plans_extra` | - | test_cli_run::test_quota_keeps_finished_results | pinned, one value |
| report/terminal.py:58 | `view.plans_extra` | - | test_reports::test_plans_link_without_a_setup_error_shows_once_as_text | pinned, one value |
| report/terminal.py:61 | `c["warn"] == 1` | test_reports::test_terminal_summary_pluralizes_warnings | test_reports::test_terminal_summary_pluralizes_warnings | pinned, both values |

### runner.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| runner.py:41 | `root.is_dir()` | test_cli_run::test_missing_scenarios_dir_is_a_setup_error | test_cli_run::test_exit_code_matrix | pinned, both values |
| runner.py:43 | `any((root / vdir).is_dir() for vdir in VERSION_DIRS)` | test_cli_run::test_scenarios_dir_without_version_subdirectory_is_a_setup_error | test_cli_run::test_exit_code_matrix | pinned, both values |
| runner.py:60 | `scenarios_dir is not None` | test_cli_run::test_zero_matched_when_no_scenarios_exist_at_all | test_cli_run::test_exit_code_matrix | pinned, both values |
| runner.py:65 | `scenario.id in merged` | test_cli_run::test_exit_code_matrix | test_cli_run::test_duplicate_ids_across_roots_are_a_setup_error | pinned, both values |
| runner.py:77 | `substrings` | test_cli_run::test_exit_code_matrix | test_cli_run::test_zero_matched | pinned, both values |
| runner.py:77 | `any(sub in s.id for sub in substrings)` | test_cli_run::test_zero_matched | test_cli_run::test_exit_code_matrix | pinned, both values |
| runner.py:77 | `wanted_tags <= set(s.tags)` | test_cli_run::test_select_and_tag_filters | test_cli_run::test_exit_code_matrix | pinned, both values |
| runner.py:101 | `timing` | test_cli_run::test_exit_code_matrix | - | pinned, one value |

### schemas.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| schemas.py:35 | `kind == "response"` | test_cli_run::test_exit_code_matrix | test_cli_run::test_exit_code_matrix | pinned, both values |
| schemas.py:37 | `vdir == "v16"` | test_schemas::test_validate_bootnotification | test_cli_run::test_exit_code_matrix | pinned, both values |
| schemas.py:47 | `vdir == "v16"` | test_packaged_scenarios::test_v201_actions_are_known_ocpp_201_actions | test_cli_run::test_exit_code_matrix | pinned, both values |
| schemas.py:48 | `stem.endswith("Response")` | test_cli_run::test_exit_code_matrix | - | pinned, one value |
| schemas.py:50 | `stem.endswith("Request")` | test_schemas::test_known_actions | test_packaged_scenarios::test_v201_actions_are_known_ocpp_201_actions | pinned, both values |
| schemas.py:58 | `path.is_file()` | test_schemas::test_unknown_action_returns_error_not_exception | test_cli_run::test_exit_code_matrix | pinned, both values |
| schemas.py:77 | `_ACTION.fullmatch(action)` | - | test_cli_run::test_exit_code_matrix | pinned, one value |
| schemas.py:80 | `validator is None` | test_cli_run::test_exit_code_matrix | test_schemas::test_unknown_action_returns_error_not_exception | pinned, both values |
| schemas.py:89 | `isinstance(part, int)` | test_schemas::test_error_paths_write_list_indexes_in_brackets_and_keys_with_dots | test_schemas::test_error_paths_write_list_indexes_in_brackets_and_keys_with_dots | pinned, both values |

### templating.py

| Decision | Condition | Red when pinned True (shows the effect of False) | Red when pinned False (shows the effect of True) | Status |
| --- | --- | --- | --- | --- |
| templating.py:37 | `name` | - | test_executor::test_set_reply_then_await_and_capture | pinned, one value |
| templating.py:37 | `"" in parts` | test_executor::test_set_reply_then_await_and_capture | - | pinned, one value |
| templating.py:39 | `parts[0] in ctx` | test_executor::test_capture_of_a_placeholder_is_rendered_once_and_reused | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| templating.py:42 | `len(parts) == 1` | - | test_executor::test_capture_of_a_placeholder_is_rendered_once_and_reused | pinned, one value |
| templating.py:42 | `parts[0] in _BUILTINS` | test_executor::test_unresolved_template_fails_the_scenario | test_executor::test_capture_of_a_placeholder_is_rendered_once_and_reused | pinned, both values |
| templating.py:47 | `isinstance(current, dict)` | test_templating::test_template_paths_walk_into_lists_by_index | test_executor::test_capture_feeds_later_templates | pinned, both values |
| templating.py:47 | `part in current` | test_templating::test_render_unresolved_raises | test_executor::test_capture_feeds_later_templates | pinned, both values |
| templating.py:49 | `isinstance(current, list)` | test_templating::test_template_paths_walk_into_lists_by_index | test_templating::test_template_paths_walk_into_lists_by_index | pinned, both values |
| templating.py:49 | `part.isdigit()` | test_templating::test_template_paths_walk_into_lists_by_index | test_templating::test_template_paths_walk_into_lists_by_index | pinned, both values |
| templating.py:49 | `int(part) < len(current)` | test_templating::test_template_paths_walk_into_lists_by_index | test_templating::test_template_paths_walk_into_lists_by_index | pinned, both values |
| templating.py:58 | `isinstance(value, str)` | test_cli_run::test_exit_code_matrix | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| templating.py:60 | `whole` | test_cli_run::test_exit_code_matrix | test_templating::test_render_nested_and_type_preserving | pinned, both values |
| templating.py:63 | `isinstance(value, dict)` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| templating.py:65 | `isinstance(value, list)` | test_executor::test_set_reply_then_await_and_capture | test_templating::test_render_nested_and_type_preserving | pinned, both values |
| templating.py:78 | `path.startswith("$")` | test_templating::test_jsonpath_index_and_key | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| templating.py:82 | `pos < len(path)` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| templating.py:84 | `match` | - | test_executor::test_set_reply_then_await_and_capture | pinned, one value |
| templating.py:89 | `key is not None` | test_templating::test_jsonpath_index_and_key | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| templating.py:90 | `isinstance(current, dict)` | test_templating::test_jsonpath_errors_name_the_step_that_leads_nowhere | test_executor::test_set_reply_then_await_and_capture | pinned, both values |
| templating.py:94 | `isinstance(current, list)` | - | test_templating::test_jsonpath_index_and_key | pinned, one value |
| templating.py:98 | `key is not None` | test_templating::test_jsonpath_errors_name_the_step_that_leads_nowhere | test_templating::test_jsonpath_errors_name_the_step_that_leads_nowhere | pinned, both values |
