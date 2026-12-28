# MC/DC of the phase 1 code

Scope: every decision in `src/ocpp_test_suite/` (`if`, conditional expressions, `while`,
comprehension filters, and the operands of `and` / `or`, including ones whose value is returned
or assigned). A condition is one atomic predicate inside such a decision. The last operand of a
value `or` / `and` that is a literal (`x or []`) is a default value and not a condition; constants
are left out too.

```
lines and branches 99% (1825 statements, 19 missed; 590 branches, 12 partly covered)
pinning rule 426 of 426 conditions (100%)
both values  338 of 426 conditions (79.3%)
```

Measured on commit 1cc9d39 by `tools/mcdc_pin.py` (426 conditions, 852 pins, 200 of them re-run
once without the generic tests). The package has changed since; conditions added later are at the
end of this page.

## How to read the numbers

No tool measures MC/DC for Python, so this is not a measured MC/DC value. It is a derived figure
with a stated method, and the method is in the repository so anyone can repeat it:

```
python tools/mcdc_pin.py run --out pins.json     # about 30 minutes on 15 workers
python tools/mcdc_pin.py report pins.json        # the numbers
python tools/mcdc_pin.py markdown pins.json      # the tables below
```

* A **pin** replaces one condition by `True` or by `False` in a scratch copy of the tree and runs
  the unit suite (`tests/`, without `tests/acceptance`) with `-x`. The first failing test is
  recorded. The real tree is never edited.
* The **pinning rule** counts a condition when at least one of its two pins turns a test red.
  That shows some test depends on the condition. It does not show which behaviour the test checks.
* **Both values** counts a condition when each of its two pins turns a test red: the suite
  notices the condition being forced true and being forced false. This is the stricter figure and
  the closer one to MC/DC. Quote it together with the pinning rule.
* A **generic** test is the first red test for pins in 20 or more different decisions. Four tests
  qualify (listed below). They walk a whole path, so almost any wrong value breaks them, and a pin
  they alone report says little about the condition. Every pin that only a generic test reported
  was re-run with the four deselected. A pin that no other test notices would be marked "(generic)"
  in the tables; the final run has none. Other broad tests (whole-run CLI tests, the coverage command end to end) are the
  first red test for many pins as well, so the both-values figure includes pins that a broad test
  witnesses.
  The limit of 20 was chosen after a first run showed the break in the counts (24 decisions for
  the fourth test, 13 for the fifth). A limit of 5 would also have flagged the large executor
  tests, which do state both outcomes of the conditions they cover.
* Conditions that only one value turns red are marked "one value": the suite distinguishes one
  value of the condition and relies on the unchanged code for the other. There are 88 of them.
* Seven pins make the code loop until the 150-second limit of the harness instead of failing a
  test. They are counted red and shown as "(hangs)": the deadline checks in the adapter's connect
  and settle waits and its paging cursor, the executor's polling loop, and the boot resend limit.
  A hang would stop a CI run, but it is not a failing test.
* Not seen by this method: arithmetic, statement order, `for` loops, `try` / `except` branches,
  `max` / `min` clamping and conditions inside call arguments (those other than `and` / `or`).
  Pin those by hand when changing them.

The four generic tests:

* `test_adapter_simitnow::test_key_is_read_from_the_environment_when_the_adapter_is_built`
* `test_cli_run::test_exit_code_matrix`
* `test_condition_pairs::test_the_flag_zero_overrides_a_profile_that_asks_for_one_and_no_flag_keeps_the_profile`
* `test_executor::test_set_reply_then_await_and_capture`

The adapter (`adapters/simitnow.py`) has 80 conditions: 80 pinned, 67 with both values. The
earlier estimate that its both-values figure would be near 70% once the happy-path test was
discounted did not hold: the pins that first fail in the happy-path test also fail in other, more
specific tests when it is left out, except one, which got its own test.

## Per file

| File | Conditions | Pinned | Both values red |
| --- | ---: | ---: | ---: |
| _framelog.py | 16 | 16 | 13 |
| _hooks.py | 6 | 6 | 5 |
| _matching.py | 19 | 19 | 13 |
| adapters/__init__.py | 3 | 3 | 3 |
| adapters/simitnow.py | 80 | 80 | 67 |
| cli.py | 26 | 26 | 23 |
| coverage.py | 21 | 21 | 15 |
| executor.py | 73 | 73 | 57 |
| frames.py | 15 | 15 | 12 |
| loader.py | 56 | 56 | 47 |
| profile.py | 37 | 37 | 30 |
| report/_view.py | 14 | 14 | 8 |
| report/junit.py | 8 | 8 | 6 |
| report/redact.py | 1 | 1 | 1 |
| report/terminal.py | 12 | 12 | 7 |
| runner.py | 9 | 9 | 8 |
| schemas.py | 9 | 9 | 7 |
| templating.py | 21 | 21 | 16 |
| **Total** | 426 | 426 | 338 |

## Table

"Red when pinned True" names the first test that failed when the condition was forced to `True`;
it exercises the condition when it is false. The next column is the mirror case. "-" means that
pin left every test green. The name is the first failing test in suite order, not necessarily
the most specific one. Tests named `test_condition_pairs::...` state one condition from both
sides and exist for that purpose.

### _framelog.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 19 | `frame.detail` | test_executor::test_close_instead_of_answer_fails_or_warns | test_executor::test_close_instead_of_answer_fails_or_warns | both values |
| 20 | `detail.get("reason")` | - | test_executor::test_unexpected_close_fails | one value |
| 74 | `action not in known_actions(self.ocpp)` | test_cli_run::test_secrets_never_reach_reports | test_executor::test_call_error_expectation | both values |
| 77 | `errors` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_secrets_never_reach_reports | both values |
| 79 | `self.lenient` | test_cli_run::test_secrets_never_reach_reports | test_executor::test_schema_error_strict_and_lenient | both values |
| 85 | `frame.direction == "event"` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_close_instead_of_answer_fails_or_warns | both values |
| 86 | `frame.event == "closed"` | test_adapter_simitnow::test_executor_frame_log_ignores_gap_events | test_executor::test_close_instead_of_answer_fails_or_warns | both values |
| 87 | `self.close_credit > 0` | test_executor::test_close_instead_of_answer_fails_or_warns | test_executor::test_planned_disconnect_and_reconnect_are_not_failures | both values |
| 95 | `frame.direction == "from_csms"` | test_condition_pairs::test_a_malformed_frame_is_a_failure_only_when_the_csms_sent_it | test_condition_pairs::test_a_malformed_frame_is_a_failure_only_when_the_csms_sent_it | both values |
| 99 | `isinstance(message, Call)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_secrets_never_reach_reports | both values |
| 100 | `from_station` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_cli_run::test_secrets_never_reach_reports | both values |
| 106 | `isinstance(message, CallResult)` | test_executor::test_call_error_expectation | test_cli_run::test_secrets_never_reach_reports | both values |
| 108 | `from_station` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_schema_failure_in_a_station_reply_is_labelled_as_the_simulator | both values |
| 112 | `self.sent.get(message.uid)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_secrets_never_reach_reports | both values |
| 114 | `action is not None` | - | test_cli_run::test_secrets_never_reach_reports | one value |
| 116 | `from_station` | test_executor::test_call_error_expectation | - | one value |

### _hooks.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 27 | `self.timed_out` | test_condition_pairs::test_hook_outcome_fails_for_each_cause_and_not_for_a_clean_exit | - | one value |
| 27 | `self.error is not None` | test_condition_pairs::test_hook_outcome_fails_for_each_cause_and_not_for_a_clean_exit | test_condition_pairs::test_hook_outcome_fails_for_each_cause_and_not_for_a_clean_exit | both values |
| 27 | `self.code != 0` | test_condition_pairs::test_hook_outcome_fails_for_each_cause_and_not_for_a_clean_exit | test_condition_pairs::test_hook_outcome_fails_for_each_cause_and_not_for_a_clean_exit | both values |
| 31 | `self.error is not None` | test_condition_pairs::test_hook_outcome_message_names_the_one_cause_it_has | test_condition_pairs::test_hook_outcome_message_names_the_one_cause_it_has | both values |
| 33 | `self.timed_out` | test_condition_pairs::test_hook_outcome_message_names_the_one_cause_it_has | test_condition_pairs::test_hook_outcome_message_names_the_one_cause_it_has | both values |
| 35 | `self.stderr_tail` | test_condition_pairs::test_hook_outcome_message_names_the_one_cause_it_has | test_condition_pairs::test_hook_outcome_message_names_the_one_cause_it_has | both values |

### _matching.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 13 | `isinstance(expected, bool)` | test_executor::test_send_match_pass_and_mismatch_fail | test_matching::test_mismatches[expected6-actual6-b] | both values |
| 13 | `isinstance(actual, bool)` | test_executor::test_send_match_pass_and_mismatch_fail | test_matching::test_mismatches[expected7-actual7-n] | both values |
| 14 | `isinstance(expected, bool)` | test_matching::test_mismatches[expected7-actual7-n] | test_matching::test_matches[expected5-actual5] | both values |
| 14 | `isinstance(actual, bool)` | test_matching::test_mismatches[expected6-actual6-b] | test_matching::test_matches[expected5-actual5] | both values |
| 14 | `expected == actual` | - | test_matching::test_matches[expected5-actual5] | one value |
| 27 | `isinstance(expected, dict)` | test_executor::test_await_skips_calls_that_do_not_match_and_takes_one_that_does | test_matching::test_matches[expected7-actual7] | both values |
| 27 | `len(expected) == 1` | - | test_matching::test_matches[expected7-actual7] | one value |
| 28 | `isinstance(options, list)` | test_executor::test_send_match_pass_and_mismatch_fail | test_matching::test_matches[expected7-actual7] | both values |
| 30 | `any(problem is None for problem in problems)` | test_matching::test_mismatches[expected8-actual8-s] | test_matching::test_matches[expected7-actual7] | both values |
| 33 | `isinstance(expected, dict)` | test_executor::test_send_match_pass_and_mismatch_fail | test_executor::test_send_match_pass_and_mismatch_fail | both values |
| 34 | `isinstance(actual, dict)` | test_matching::test_mismatches[expected2-actual2-a] | test_executor::test_send_match_pass_and_mismatch_fail | both values |
| 37 | `key not in actual` | test_executor::test_send_match_pass_and_mismatch_fail | test_matching::test_matches[expected9-actual9] | both values |
| 40 | `problem` | - | test_executor::test_send_match_pass_and_mismatch_fail | one value |
| 43 | `isinstance(expected, list)` | test_executor::test_send_match_pass_and_mismatch_fail | test_matching::test_matches[expected3-actual3] | both values |
| 44 | `isinstance(actual, list)` | - | test_matching::test_matches[expected3-actual3] | one value |
| 47 | `any(mismatch(item, candidate, path) is None for candidate in actual)` | test_matching::test_mismatches[expected4-actual4-l] | test_matching::test_matches[expected3-actual3] | both values |
| 50 | `_same_scalar(expected, actual)` | test_executor::test_send_match_pass_and_mismatch_fail | test_executor::test_send_match_pass_and_mismatch_fail | both values |
| 56 | `key is None` | - | test_executor::test_await_timeout_reports_how_many_calls_arrived_and_why_none_matched | one value |
| 62 | `len(text) <= 80` | - | test_executor::test_await_timeout_reports_how_many_calls_arrived_and_why_none_matched | one value |

### adapters/__init__.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 137 | `ep.name == name` | test_adapters_contract::test_load_adapter_unknown_name_lists_installed | test_adapter_simitnow::test_entry_point_loads_the_adapter | both values |
| 138 | `matches` | test_adapters_contract::test_load_adapter_unknown_name_lists_installed | test_adapter_simitnow::test_entry_point_loads_the_adapter | both values |
| 139 | `", ".join(installed_adapter_names())` | test_adapters_contract::test_load_adapter_unknown_name_lists_installed | test_adapters_contract::test_load_adapter_unknown_name_lists_installed | both values |

### adapters/simitnow.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 57 | `"." not in host` | test_adapter_simitnow::test_bad_key | test_adapter_simitnow::test_private_urls_flagged[ws://localhost:9000/ocpp] | both values |
| 57 | `host.endswith(_LOCAL_SUFFIXES)` | test_adapter_simitnow::test_bad_key | test_adapter_simitnow::test_private_urls_flagged[ws://csms.local/ocpp] | both values |
| 72 | `host is None` | test_adapter_simitnow::test_private_urls_flagged[ws://localhost:9000/ocpp] | test_adapter_simitnow::test_unparsable_urls_are_left_to_the_simulator[] | both values |
| 72 | `_is_local_host(host)` | test_adapter_simitnow::test_bad_key | test_adapter_simitnow::test_private_urls_flagged[ws://localhost:9000/ocpp] | both values |
| 84 | `parts.scheme in ("http", "https")` | test_adapter_simitnow::test_malformed_api_url_from_the_environment_is_a_setup_error[ftp://x.test] | test_adapter_simitnow::test_adapter_shape | both values |
| 84 | `bool(parts.hostname)` | test_adapter_simitnow::test_malformed_api_url_from_the_environment_is_a_setup_error[http://] | test_adapter_simitnow::test_adapter_shape | both values |
| 87 | `valid` | - | test_adapter_simitnow::test_adapter_shape | both values |
| 111 | `isinstance(data, dict)` | test_adapter_simitnow::test_create_error_with_a_json_list_body_deletes_the_station | test_adapter_simitnow::test_open_station_waits_for_connected | both values |
| 119 | `moment.tzinfo is None` | - | test_adapter_simitnow::test_timestamp_without_a_zone_is_utc | one value |
| 126 | `isinstance(record, dict)` | test_adapter_simitnow::test_unknown_records_are_skipped_but_do_not_break_numbering | test_adapter_simitnow::test_open_station_waits_for_connected | both values |
| 129 | `kind == "frame"` | test_adapter_simitnow::test_open_station_waits_for_connected | test_adapter_simitnow::test_send_and_frames_roundtrip | both values |
| 132 | `direction is None` | test_adapter_simitnow::test_send_and_frames_roundtrip | test_adapter_simitnow::test_unknown_records_are_skipped_but_do_not_break_numbering | both values |
| 132 | `isinstance(raw, str)` | test_adapter_simitnow::test_unknown_records_are_skipped_but_do_not_break_numbering | test_adapter_simitnow::test_send_and_frames_roundtrip | both values |
| 135 | `kind == "gap"` | test_adapter_simitnow::test_open_station_waits_for_connected | test_adapter_simitnow::test_every_record_kind_is_converted | both values |
| 138 | `kind == "connection"` | - | test_adapter_simitnow::test_open_station_waits_for_connected | one value |
| 140 | `event == "opened"` | test_adapter_simitnow::test_failed_record_names_the_csms_and_the_reason_and_deletes | test_adapter_simitnow::test_open_station_waits_for_connected | both values |
| 143 | `event in ("closed", "failed")` | test_adapter_simitnow::test_unknown_records_are_skipped_but_do_not_break_numbering | test_adapter_simitnow::test_failed_record_names_the_csms_and_the_reason_and_deletes | both values |
| 144 | `event == "closed"` | - | test_adapter_simitnow::test_every_record_kind_is_converted | one value |
| 173 | `base_url` | test_adapter_simitnow::test_adapter_shape | test_adapter_simitnow::test_constructor_base_url_wins_over_the_environment | both values |
| 173 | `os.environ.get(BASE_URL_ENV)` | test_adapter_simitnow::test_adapter_shape | test_adapter_simitnow::test_base_url_from_the_environment | both values |
| 173 | `DEFAULT_BASE_URL` | test_adapter_simitnow::test_adapter_shape | test_adapter_simitnow::test_adapter_shape | both values |
| 176 | `api_key is not None` | test_condition_pairs::test_an_explicit_api_key_beats_the_environment_and_the_environment_fills_in_when_none | test_adapter_simitnow::test_bad_key | both values |
| 192 | `self._api_key` | test_adapter_simitnow::test_error_text_without_a_key_is_passed_through | test_adapter_simitnow::test_api_key_echoed_by_the_server_is_scrubbed | both values |
| 197 | `self._http is not None` | test_adapter_simitnow::test_bad_key | - | one value |
| 199 | `self._owned is None` | - | test_adapter_simitnow::test_bad_key | one value |
| 205 | `self._stations` | test_adapter_simitnow::test_cancelled_open_deletes_the_station | test_adapter_simitnow::test_own_http_client_stays_while_another_station_is_open | both values |
| 205 | `self._owned is not None` | test_adapter_simitnow::test_no_key_no_request | test_adapter_simitnow::test_cancelled_open_deletes_the_station | both values |
| 211 | `station is None` | test_adapter_simitnow::test_polled_records_stay_in_the_cache_and_count_in_seq | test_adapter_simitnow::test_unknown_handle | both values |
| 233 | `self._api_key` | test_adapter_simitnow::test_bad_key | test_adapter_simitnow::test_open_station_waits_for_connected | both values |
| 241 | `problem == "url"` | test_adapter_simitnow::test_bad_key | test_adapter_simitnow::test_a_url_httpx_rejects_at_request_time_is_a_setup_error | both values |
| 245 | `problem == "timeout"` | test_adapter_simitnow::test_bad_key | test_adapter_simitnow::test_network_error_names_the_base_url_and_cleans_up | both values |
| 249 | `problem == "network"` | test_adapter_simitnow::test_bad_key | test_adapter_simitnow::test_api_key_never_in_exception_text | both values |
| 254 | `response.status_code in (401, 403)` | test_adapter_simitnow::test_open_station_waits_for_connected | test_adapter_simitnow::test_bad_key | both values |
| 256 | `response.status_code == 429` | - | test_adapter_simitnow::test_quota_error_mapped | one value |
| 262 | `data.get("message")` | test_adapter_simitnow::test_create_400_leaves_nothing_behind_and_shows_the_message | test_adapter_simitnow::test_set_reply_error_shows_the_server_message | both values |
| 262 | `data.get("error")` | test_adapter_simitnow::test_create_400_leaves_nothing_behind_and_shows_the_message | test_adapter_simitnow::test_create_400_leaves_nothing_behind_and_shows_the_message | both values |
| 263 | `isinstance(text, str)` | test_adapter_simitnow::test_create_error_without_a_json_body_deletes_the_station | test_adapter_simitnow::test_create_400_leaves_nothing_behind_and_shows_the_message | both values |
| 268 | `error == "quota_exceeded"` | test_adapter_simitnow::test_frame_log_limit_is_not_a_quota_error | test_adapter_simitnow::test_quota_error_mapped | both values |
| 272 | `isinstance(text, str)` | test_adapter_simitnow::test_quota_error_without_a_message_has_a_default | test_adapter_simitnow::test_quota_error_mapped | both values |
| 276 | `error == "frame_log_limit"` | test_adapter_simitnow::test_other_429_is_a_plain_setup_error | test_adapter_simitnow::test_frame_log_limit_is_not_a_quota_error | both values |
| 284 | `response.status_code in ok` | test_adapter_simitnow::test_error_while_waiting_deletes_the_station | test_adapter_simitnow::test_open_station_waits_for_connected | both values |
| 287 | `detail` | - | test_adapter_simitnow::test_create_400_leaves_nothing_behind_and_shows_the_message | one value |
| 306 | `response.status_code >= 500` | test_adapter_simitnow::test_create_400_leaves_nothing_behind_and_shows_the_message | test_adapter_simitnow::test_create_error_without_a_json_body_deletes_the_station | both values |
| 311 | `self._api_key` | test_adapter_simitnow::test_no_key_no_request | test_adapter_simitnow::test_bad_key | both values |
| 317 | `hint is not None` | test_adapter_simitnow::test_bad_key | test_adapter_simitnow::test_private_url_fails_before_any_request | both values |
| 319 | `spec.security_profile == 3` | test_adapter_simitnow::test_bad_key | test_adapter_simitnow::test_security_profile_3_is_refused_before_any_request | both values |
| 326 | `spec.password` | test_adapter_simitnow::test_no_password_sends_no_security_block | test_adapter_simitnow::test_password_becomes_basic_auth | both values |
| 331 | `response.status_code == 409` | test_adapter_simitnow::test_create_error_without_a_json_body_deletes_the_station | test_adapter_simitnow::test_create_409_right_after_our_own_delete_is_retried | both values |
| 332 | `spec.cp_id in self._released` | test_adapter_simitnow::test_create_409_for_an_id_we_did_not_delete_is_not_retried | test_adapter_simitnow::test_create_409_right_after_our_own_delete_is_retried | both values |
| 333 | `time.monotonic() < settle_until` | (hangs) | test_adapter_simitnow::test_create_409_right_after_our_own_delete_is_retried | both values |
| 338 | `response.status_code == 409` | test_adapter_simitnow::test_open_station_waits_for_connected | test_adapter_simitnow::test_create_409_means_a_station_with_that_id_exists | both values |
| 367 | `frame.detail` | test_adapter_simitnow::test_failed_record_names_the_csms_and_the_reason_and_deletes | test_adapter_simitnow::test_failed_record_names_the_csms_and_the_reason_and_deletes | both values |
| 368 | `frame.event == "connected"` | test_adapter_simitnow::test_failed_record_names_the_csms_and_the_reason_and_deletes | test_adapter_simitnow::test_open_station_waits_for_connected | both values |
| 370 | `frame.event == "closed"` | test_adapter_simitnow::test_a_gap_record_while_waiting_does_not_end_the_wait | test_adapter_simitnow::test_failed_record_names_the_csms_and_the_reason_and_deletes | both values |
| 370 | `verb == "connect"` | test_adapter_simitnow::test_reconnect_ignores_the_close_of_the_earlier_connection | test_adapter_simitnow::test_closed_before_opened_is_a_failed_open | both values |
| 370 | `detail.get("code") is None` | test_adapter_simitnow::test_reconnect_ignores_the_close_of_the_earlier_connection | test_adapter_simitnow::test_reconnect_that_fails_names_the_reason | both values |
| 371 | `detail.get("reason")` | test_adapter_simitnow::test_failed_record_names_the_csms_and_the_reason_and_deletes | test_adapter_simitnow::test_failed_record_names_the_csms_and_the_reason_and_deletes | both values |
| 377 | `time.monotonic() >= deadline` | test_adapter_simitnow::test_open_station_waits_for_connected | (hangs) | both values |
| 395 | `response.status_code != 404` | test_adapter_simitnow::test_close_station_tolerates_a_station_that_is_already_gone | test_adapter_simitnow::test_close_station_reports_other_errors_but_forgets_the_station | both values |
| 411 | `response.status_code == 409` | - | test_adapter_simitnow::test_send_while_the_station_is_still_connecting_is_retried | one value |
| 411 | `connecting` | - | test_adapter_simitnow::test_send_while_the_station_is_still_connecting_is_retried | one value |
| 411 | `time.monotonic() < deadline` | (hangs) | test_adapter_simitnow::test_send_while_the_station_is_still_connecting_is_retried | both values |
| 420 | `response.status_code == 409` | - | test_adapter_simitnow::test_send_when_not_connected | one value |
| 420 | `_body(response).get("error") == "not_connected"` | test_adapter_simitnow::test_send_that_stays_connecting_gives_up | test_adapter_simitnow::test_send_when_not_connected | both values |
| 430 | `isinstance(message_id, str)` | test_adapter_simitnow::test_send_response_with_a_non_string_message_id | test_adapter_simitnow::test_send_and_frames_roundtrip | both values |
| 442 | `reply is not None` | test_adapter_simitnow::test_set_reply_and_restore | test_adapter_simitnow::test_set_reply_and_restore | both values |
| 444 | `call_error is not None` | test_adapter_simitnow::test_set_reply_and_restore | test_adapter_simitnow::test_set_reply_call_error | both values |
| 457 | `response.status_code == 409` | - | test_adapter_simitnow::test_disconnect_when_already_down_is_fine | one value |
| 457 | `"already" in self._detail(response)` | test_adapter_simitnow::test_network_call_that_stays_connecting_gives_up | test_adapter_simitnow::test_disconnect_when_already_down_is_fine | both values |
| 474 | `await self._network(handle, "connect")` | test_adapter_simitnow::test_reconnect_then_send_like_the_reconnect_reboot_scenario | test_adapter_simitnow::test_reconnect_then_send_like_the_reconnect_reboot_scenario | both values |
| 482 | `f.seq > after_seq` | test_adapter_simitnow::test_send_and_frames_roundtrip | test_adapter_simitnow::test_polled_records_stay_in_the_cache_and_count_in_seq | both values |
| 489 | `station.cursor` | test_adapter_simitnow::test_first_read_sends_no_after_cursor | test_adapter_simitnow::test_polled_records_stay_in_the_cache_and_count_in_seq | both values |
| 495 | `body.get("gap")` | test_adapter_simitnow::test_polled_records_stay_in_the_cache_and_count_in_seq | test_adapter_simitnow::test_gap_flag_on_the_response_becomes_a_gap_event | both values |
| 498 | `body.get("frames")` | test_adapter_simitnow::test_open_station_waits_for_connected | test_adapter_simitnow::test_open_station_waits_for_connected | both values |
| 500 | `converted is not None` | test_adapter_simitnow::test_unknown_records_are_skipped_but_do_not_break_numbering | test_adapter_simitnow::test_open_station_waits_for_connected | both values |
| 504 | `isinstance(cursor, str)` | - | test_adapter_simitnow::test_polled_records_stay_in_the_cache_and_count_in_seq | one value |
| 504 | `cursor != station.cursor` | (hangs) | test_adapter_simitnow::test_polled_records_stay_in_the_cache_and_count_in_seq | both values |
| 505 | `moved` | - | test_adapter_simitnow::test_polled_records_stay_in_the_cache_and_count_in_seq | one value |
| 507 | `body.get("hasMore")` | test_adapter_simitnow::test_open_station_waits_for_connected | test_adapter_simitnow::test_frames_pages_until_has_more_is_false_and_numbers_continuously | both values |
| 507 | `moved` | (hangs) | test_adapter_simitnow::test_frames_pages_until_has_more_is_false_and_numbers_continuously | both values |

### cli.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 72 | `path is not None` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_report_paths_are_checked_before_the_run | both values |
| 123 | `scenarios` | test_cli_run::test_zero_matched | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 132 | `password` | test_cli_run::test_password_from_env | test_cli_run::test_password_from_env | both values |
| 134 | `security_profile is None` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 152 | `s` | test_cli_run::test_only_secrets_that_are_set_are_redacted[args0-None-expected0] | test_cli_run::test_only_secrets_that_are_set_are_redacted[args1-None-expected1] | both values |
| 154 | `no_color` | test_cli_run::test_color_needs_a_terminal_and_no_no_color_flag[True-False-True] | test_cli_run::test_color_needs_a_terminal_and_no_no_color_flag[True-True-False] | both values |
| 154 | `sys.stdout.isatty()` | test_cli_run::test_color_needs_a_terminal_and_no_no_color_flag[False-False-False] | test_cli_run::test_color_needs_a_terminal_and_no_no_color_flag[True-False-True] | both values |
| 157 | `junit_path is not None` | test_cli_run::test_password_from_env | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 159 | `html_path is not None` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_secrets_never_reach_reports | both values |
| 163 | `outcome.setup_error` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_setup_error_mid_run_keeps_results_and_writes_reports | both values |
| 165 | `any(r.status == "fail" for r in outcome.results)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_secrets_never_reach_reports | both values |
| 179 | `', '.join(s.tags)` | test_cli_run::test_list_offline | test_cli_run::test_list_offline | both values |
| 180 | `', '.join(s.requires)` | test_cli_run::test_list_offline | test_cli_run::test_list_offline | both values |
| 182 | `', '.join(s.spec_refs)` | test_cli_run::test_list_offline | test_cli_run::test_list_offline | both values |
| 184 | `len(scenarios) == 1` | test_cli_run::test_list_offline | test_distribution::test_the_example_scenarios_in_the_docs_load_and_list | both values |
| 227 | `write` | - | test_coverage::test_not_wire_testable_requires_reason | one value |
| 227 | `check` | - | test_coverage::test_readme_block_stale | one value |
| 232 | `coverage_matrix.readme_block(text) is None` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_an_end_marker_before_the_start_marker_is_missing_markers | both values |
| 238 | `write` | test_coverage::test_readme_block_stale | test_coverage::test_not_wire_testable_requires_reason | both values |
| 240 | `coverage_matrix.readme_block(text) != table` | test_coverage::test_not_wire_testable_requires_reason | test_coverage::test_readme_block_stale | both values |
| 244 | `check` | test_coverage::test_markdown_flag_prints_the_table | test_coverage::test_unknown_ref_fails_check | both values |
| 244 | `write` | test_coverage::test_markdown_flag_prints_the_table | test_coverage::test_an_end_marker_before_the_start_marker_is_missing_markers | both values |
| 246 | `check` | - | test_coverage::test_unknown_ref_fails_check | one value |
| 248 | `found if check else marker_problems` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | both values |
| 248 | `check` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | both values |
| 250 | `check` | test_coverage::test_check_and_write_say_what_they_did | test_coverage::test_check_and_write_say_what_they_did | both values |

### coverage.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 91 | `total` | - | test_coverage::test_markdown_counts | one value |
| 99 | `isinstance(doc, dict)` | - | test_coverage::test_unknown_ref_fails_check | one value |
| 100 | `isinstance(entries, dict)` | - | test_coverage::test_unknown_ref_fails_check | one value |
| 104 | `value` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_not_wire_testable_requires_reason | both values |
| 105 | `isinstance(value, dict)` | - | test_coverage::test_unknown_ref_fails_check | one value |
| 115 | `version == "1.6"` | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | test_coverage::test_markdown_counts | both values |
| 116 | `ref.startswith("1.6J:")` | test_coverage::test_markdown_counts | test_coverage::test_markdown_counts | both values |
| 120 | `ref.startswith("OCPP-J:")` | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | both values |
| 122 | `_GENERIC.match(ref)` | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | both values |
| 125 | `match` | - | test_coverage::test_blocks_of_ocpp_201_are_the_functional_block_letters | one value |
| 139 | `req.status not in STATUSES` | test_condition_pairs::test_a_not_wire_testable_entry_needs_a_text_reason_that_is_not_blank | test_coverage::test_an_unknown_status_fails_check | both values |
| 143 | `req.status == NOT_WIRE_TESTABLE` | test_condition_pairs::test_a_requirement_a_scenario_cites_cannot_be_not_wire_testable | test_condition_pairs::test_a_not_wire_testable_entry_needs_a_text_reason_that_is_not_blank | both values |
| 144 | `isinstance(req.reason, str)` | test_condition_pairs::test_a_not_wire_testable_entry_needs_a_text_reason_that_is_not_blank | test_condition_pairs::test_a_not_wire_testable_entry_needs_a_text_reason_that_is_not_blank | both values |
| 144 | `req.reason.strip()` | test_condition_pairs::test_a_not_wire_testable_entry_needs_a_text_reason_that_is_not_blank | test_condition_pairs::test_a_not_wire_testable_entry_needs_a_text_reason_that_is_not_blank | both values |
| 146 | `req.id in cited` | test_condition_pairs::test_a_not_wire_testable_entry_needs_a_text_reason_that_is_not_blank | test_condition_pairs::test_a_requirement_a_scenario_cites_cannot_be_not_wire_testable | both values |
| 156 | `req.status == NOT_WIRE_TESTABLE` | test_condition_pairs::test_only_planned_and_not_wire_testable_entries_are_counted_apart | test_condition_pairs::test_only_planned_and_not_wire_testable_entries_are_counted_apart | both values |
| 162 | `b in order` | - | test_coverage::test_the_committed_matrices_and_readme_pass_check | one value |
| 175 | `r.block not in OUTSIDE_TOTAL` | test_coverage::test_markdown_counts | test_coverage::test_markdown_counts | both values |
| 176 | `r.block in OUTSIDE_TOTAL` | test_coverage::test_the_committed_matrices_and_readme_pass_check | test_coverage::test_markdown_counts | both values |
| 203 | `start < 0` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_the_readme_needs_the_markers | both values |
| 203 | `end < start` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_an_end_marker_before_the_start_marker_is_missing_markers | both values |

### executor.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 129 | `task.cancelled()` | test_executor::test_hook_env_failure_timeout | - | one value |
| 132 | `error is not None` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_unexpected_hook_task_error_fails_with_a_reason | both values |
| 136 | `outcome.failed` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_hook_env_failure_timeout | both values |
| 140 | `task.done()` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_hook_env_failure_timeout | both values |
| 141 | `problem` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_hook_env_failure_timeout | both values |
| 145 | `self.hooks` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_hook_env_failure_timeout | both values |
| 161 | `hit` | test_executor::test_log_lag_tolerated | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 163 | `time.monotonic() >= end` | test_executor::test_log_lag_tolerated | (hangs) | both values |
| 170 | `isinstance(step, Send)` | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | test_cli_run::test_secrets_never_reach_reports | both values |
| 174 | `step.setup` | test_executor::test_send_match_pass_and_mismatch_fail | test_executor::test_failing_setup_step_aborts_the_run | both values |
| 179 | `isinstance(step, SendRaw)` | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | test_executor::test_capability_raised_mid_run_is_a_skip | both values |
| 181 | `isinstance(step, SetReply)` | test_executor::test_malformed_frame_from_csms_fails | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | both values |
| 182 | `step.reply is not None` | - | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | one value |
| 184 | `isinstance(step, Await)` | test_executor::test_malformed_frame_from_csms_fails | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | both values |
| 186 | `isinstance(step, Capture)` | test_executor::test_malformed_frame_from_csms_fails | test_executor::test_await_timeout_and_mismatch_and_capture_errors | both values |
| 188 | `isinstance(step, Sleep)` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_sleep_step_waits | both values |
| 190 | `isinstance(step, Disconnect)` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_planned_disconnect_and_reconnect_are_not_failures | both values |
| 193 | `isinstance(step, Reconnect)` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_planned_disconnect_and_reconnect_are_not_failures | both values |
| 195 | `isinstance(step, Trigger)` | - | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | one value |
| 216 | `path.lstrip().startswith("{{")` | test_executor::test_await_timeout_and_mismatch_and_capture_errors | test_executor::test_capture_of_a_placeholder_is_rendered_once_and_reused | both values |
| 221 | `self.last is None` | test_executor::test_await_timeout_and_mismatch_and_capture_errors | test_executor::test_capture_after_a_call_error_does_not_read_the_previous_reply | both values |
| 231 | `step.match is not None` | - | test_executor::test_await_timeout_and_mismatch_and_capture_errors | one value |
| 239 | `call.action == step.action` | - | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | one value |
| 239 | `mark is None` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | both values |
| 239 | `frame.seq > mark` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | both values |
| 245 | `match is None` | test_executor::test_await_timeout_and_mismatch_and_capture_errors | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | both values |
| 245 | `mismatch(match, call.payload) is None` | test_executor::test_await_timeout_and_mismatch_and_capture_errors | test_executor::test_await_skips_calls_that_do_not_match_and_takes_one_that_does | both values |
| 249 | `taken is None` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | both values |
| 251 | `calls` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_executor::test_await_timeout_and_mismatch_and_capture_errors | both values |
| 265 | `step.setup` | - | test_cli_run::test_setup_error_mid_run_keeps_results_and_writes_reports | one value |
| 265 | `step.action == "BootNotification"` | - | test_cli_run::test_setup_error_mid_run_keeps_results_and_writes_reports | one value |
| 267 | `reply is not None` | test_executor::test_boot_without_a_response_message_is_named_as_such | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 268 | `status == self.profile.expected_boot_status` | test_cli_run::test_setup_error_mid_run_keeps_results_and_writes_reports | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 270 | `reply is None` | test_executor::test_boot_pending_then_accepted | - | one value |
| 270 | `status != "Pending"` | test_executor::test_boot_pending_then_accepted | test_executor::test_boot_rejected_raises | both values |
| 270 | `resends >= BOOT_MAX_RESENDS` | test_executor::test_boot_pending_then_accepted | (hangs) | both values |
| 273 | `isinstance(interval, int \| float)` | test_executor::test_boot_pending_with_an_interval_that_is_no_number_waits_the_lower_bound | test_executor::test_boot_pending_wait_is_the_answered_interval_up_to_the_upper_bound | both values |
| 278 | `resends` | test_executor::test_boot_failure_text_counts_resends_only_when_there_were_some | test_executor::test_boot_failure_text_counts_resends_only_when_there_were_some | both values |
| 281 | `status is not None` | test_executor::test_boot_without_a_response_message_is_named_as_such | test_executor::test_boot_pending_forever_raises_after_three_resends | both values |
| 296 | `match is not None` | - | test_executor::test_send_match_pass_and_mismatch_fail | one value |
| 298 | `expect.within is not None` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | one value |
| 305 | `self.log.replies.get(uid)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 305 | `next( (("closed", f) for f in self.log.stray_closes if f.seq > mark), None )` | test_executor::test_send_timeout_names_action | test_executor::test_close_instead_of_answer_fails_or_warns | both values |
| 306 | `f.seq > mark` | - | test_executor::test_close_instead_of_answer_fails_or_warns | one value |
| 310 | `hit is None` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_send_timeout_names_action | both values |
| 312 | `hit[0] == "closed"` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_close_instead_of_answer_fails_or_warns | both values |
| 316 | `expect.close_is_warn` | test_executor::test_close_instead_of_answer_fails_or_warns | test_executor::test_close_instead_of_answer_fails_or_warns | both values |
| 322 | `frame.at > deadline` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_late_response_reported_as_late | both values |
| 327 | `isinstance(message, CallError)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_call_error_expectation | both values |
| 328 | `expect.call_error is None` | test_executor::test_call_error_expectation | test_executor::test_call_error_expectation | both values |
| 331 | `message.description` | test_executor::test_an_unexpected_call_error_names_its_description_only_when_it_has_one | test_executor::test_an_unexpected_call_error_names_its_description_only_when_it_has_one | both values |
| 333 | `message.code not in expect.call_error` | test_executor::test_call_error_expectation | test_executor::test_call_error_expectation | both values |
| 339 | `expect.call_error is not None` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_call_error_expectation | both values |
| 345 | `expect.match is not None` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_send_match_pass_and_mismatch_fail | both values |
| 346 | `problem` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_send_match_pass_and_mismatch_fail | both values |
| 353 | `expect.within is not None` | test_executor::test_send_raw_outcomes | - | one value |
| 360 | `frame.seq > mark` | - | test_executor::test_send_raw_outcomes | one value |
| 362 | `f.seq > mark` | - | test_executor::test_send_raw_outcomes | one value |
| 365 | `hit is None` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | both values |
| 367 | `expect.no_answer_is_warn` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | both values |
| 371 | `hit[0] == "closed"` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | both values |
| 374 | `expect.close_is_warn` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | both values |
| 379 | `expect.call_error is not None` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | both values |
| 379 | `error.code not in expect.call_error` | test_executor::test_send_raw_outcomes | test_executor::test_send_raw_outcomes | both values |
| 387 | `isinstance(st, Trigger)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_trigger_without_a_hook_is_skipped_before_any_station | both values |
| 389 | `profile.has(key)` | test_cli_run::test_unmet_profile_requirement_skips | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | both values |
| 399 | `level == "fail"` | test_executor::test_close_instead_of_answer_fails_or_warns | test_cli_run::test_secrets_never_reach_reports | both values |
| 400 | `failures` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_secrets_never_reach_reports | both values |
| 402 | `level == "warn"` | - | test_executor::test_close_instead_of_answer_fails_or_warns | one value |
| 403 | `warnings` | test_cli_run::test_run_suite_marks_rest_skipped_on_quota | test_executor::test_close_instead_of_answer_fails_or_warns | both values |
| 425 | `unmet` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_unmet_profile_requirement_skips | both values |
| 428 | `missing` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_executor::test_requires_and_capability_skips_without_opening_station | both values |
| 439 | `log.has_failure()` | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | - | one value |

### frames.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 50 | `isinstance(data, list)` | - | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | one value |
| 50 | `data` | test_frames::test_parse_rejects_bad_frames[[]] | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 53 | `isinstance(type_id, bool)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | one value |
| 53 | `isinstance(type_id, int)` | - | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | one value |
| 55 | `type_id not in (2, 3, 4)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | both values |
| 58 | `len(data) != expected_len` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | both values |
| 61 | `isinstance(uid, str)` | - | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 63 | `type_id == 2` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 65 | `isinstance(action, str)` | - | test_cli_run::test_secrets_never_reach_reports | both values |
| 67 | `isinstance(payload, dict)` | - | test_cli_run::test_secrets_never_reach_reports | both values |
| 70 | `type_id == 3` | test_executor::test_call_error_expectation | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 71 | `isinstance(data[2], dict)` | - | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 75 | `isinstance(code, str)` | - | test_executor::test_call_error_expectation | both values |
| 77 | `isinstance(description, str)` | - | test_executor::test_call_error_expectation | both values |
| 79 | `isinstance(details, dict)` | - | test_executor::test_call_error_expectation | both values |

### loader.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 98 | `error is None` | test_loader::test_unknown_modifier_on_a_known_step_names_the_step | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 101 | `where` | - | test_loader::test_top_level_problems_are_reported_with_the_file | one value |
| 105 | `isinstance(value, str)` | test_condition_pairs::test_a_duration_in_milliseconds_is_scaled_and_one_in_seconds_is_not | test_condition_pairs::test_a_duration_in_milliseconds_is_scaled_and_one_in_seconds_is_not | both values |
| 107 | `unit == "ms"` | test_condition_pairs::test_a_duration_in_milliseconds_is_scaled_and_one_in_seconds_is_not | test_condition_pairs::test_a_duration_in_milliseconds_is_scaled_and_one_in_seconds_is_not | both values |
| 112 | `raw` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_condition_pairs::test_an_expectation_reads_call_error_as_one_name_or_a_list_and_within_only_when_given | both values |
| 115 | `isinstance(call_error, str)` | test_condition_pairs::test_an_expectation_reads_call_error_as_one_name_or_a_list_and_within_only_when_given | test_condition_pairs::test_an_expectation_reads_call_error_as_one_name_or_a_list_and_within_only_when_given | both values |
| 118 | `"within" in raw` | test_condition_pairs::test_an_expectation_reads_call_error_as_one_name_or_a_list_and_within_only_when_given | test_condition_pairs::test_an_expectation_reads_call_error_as_one_name_or_a_list_and_within_only_when_given | both values |
| 120 | `call_error` | test_condition_pairs::test_an_expectation_reads_call_error_as_one_name_or_a_list_and_within_only_when_given | test_condition_pairs::test_an_expectation_reads_call_error_as_one_name_or_a_list_and_within_only_when_given | both values |
| 127 | `kind == "send"` | test_coverage::test_unknown_ref_fails_check | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 131 | `kind == "send_raw"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | both values |
| 133 | `kind == "set_reply"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | both values |
| 135 | `kind == "await"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | both values |
| 137 | `kind == "capture"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | both values |
| 139 | `kind == "sleep"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | both values |
| 141 | `kind == "disconnect"` | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | test_coverage::test_unknown_ref_fails_check | both values |
| 143 | `kind == "reconnect"` | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | test_coverage::test_unknown_ref_fails_check | both values |
| 145 | `kind == "trigger"` | test_coverage::test_unknown_ref_fails_check | test_coverage::test_unknown_ref_fails_check | both values |
| 152 | `isinstance(value, dict)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | both values |
| 153 | `ANY_OF in value` | test_coverage::test_unknown_ref_fails_check | - | both values |
| 155 | `isinstance(alternatives, list)` | - | test_coverage::test_unknown_ref_fails_check | both values |
| 155 | `alternatives` | - | test_coverage::test_unknown_ref_fails_check | both values |
| 157 | `len(value) > 1` | test_coverage::test_unknown_ref_fails_check | - | both values |
| 161 | `problem` | - | - | one value |
| 163 | `isinstance(value, list)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | both values |
| 166 | `problem` | - | - | one value |
| 173 | `isinstance(raw, dict)` | - | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | one value |
| 177 | `key in STEP_KINDS` | test_loader::test_unknown_step_key_reports_file_and_step_index | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 178 | `kind is None` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_loader::test_unknown_step_key_reports_file_and_step_index | both values |
| 179 | `", ".join(repr(key) for key in raw)` | test_loader::test_unknown_step_key_reports_file_and_step_index | test_loader::test_unknown_step_key_reports_file_and_step_index | both values |
| 186 | `problem` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_loader::test_unknown_modifier_on_a_known_step_names_the_step | both values |
| 188 | `kind == "await"` | - | - | both values |
| 188 | `raw.get("expect")` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | both values |
| 190 | `problem` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | both values |
| 202 | `exc.strerror` | test_loader::test_an_unreadable_file_is_reported_with_the_system_reason | test_loader::test_an_unreadable_file_is_reported_with_the_system_reason | both values |
| 202 | `exc` | test_loader::test_an_unreadable_file_is_reported_with_the_system_reason | test_loader::test_an_unreadable_file_is_reported_with_the_system_reason | both values |
| 210 | `isinstance(step, Include)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_loader::test_include_inlines_fragment_steps | both values |
| 215 | `target.is_relative_to(vroot.resolve())` | test_loader::test_include_missing_or_escaping_path_is_error | test_coverage::test_unknown_ref_fails_check | both values |
| 219 | `target in chain` | test_coverage::test_unknown_ref_fails_check | test_loader::test_include_cycle_is_error | both values |
| 222 | `target.is_file()` | - | test_coverage::test_unknown_ref_fails_check | one value |
| 225 | `isinstance(doc, dict)` | test_loader::test_include_inlines_fragment_steps | test_coverage::test_unknown_ref_fails_check | both values |
| 226 | `isinstance(fragment, list)` | - | test_coverage::test_unknown_ref_fails_check | one value |
| 226 | `fragment` | - | test_coverage::test_unknown_ref_fails_check | one value |
| 237 | `isinstance(step, SendRaw)` | test_loader::test_needs_derived_from_steps | test_loader::test_needs_derived_from_steps | both values |
| 239 | `isinstance(step, SetReply)` | test_loader::test_needs_derived_from_steps | test_loader::test_needs_derived_from_steps | both values |
| 241 | `isinstance(step, Disconnect \| Reconnect)` | test_loader::test_needs_derived_from_steps | test_loader::test_needs_derived_from_steps | both values |
| 248 | `isinstance(doc, dict)` | - | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | one value |
| 251 | `problem` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_loader::test_missing_spec_refs_is_error | both values |
| 253 | `doc["id"].startswith(f"{vdir}.")` | test_loader::test_version_dir_mismatch_is_error | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 257 | `doc["ocpp"] != VERSION_DIRS[vdir]` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_loader::test_version_dir_mismatch_is_error | both values |
| 290 | `vdir not in VERSION_DIRS` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_loader::test_unknown_version_is_rejected | both values |
| 293 | `vroot.is_dir()` | - | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | one value |
| 298 | `FRAGMENTS_DIR in path.relative_to(vroot).parts` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_coverage::test_unknown_ref_fails_check | both values |
| 301 | `scenario.id in scenarios` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_loader::test_duplicate_id_is_error | both values |
| 314 | `wanted_substrings` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_loader::test_select_substring_and_tags_all_required | both values |
| 314 | `any(sub in s.id for sub in wanted_substrings)` | test_loader::test_select_substring_and_tags_all_required | test_loader::test_select_substring_and_tags_all_required | both values |
| 315 | `wanted_tags <= set(s.tags)` | test_loader::test_select_substring_and_tags_all_required | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |

### profile.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 53 | `f.name not in ("hooks",)` | test_profile::test_context_exposes_station_tokens_and_ids | test_executor::test_capture_feeds_later_templates | both values |
| 79 | `isinstance(current, dict)` | - | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | one value |
| 79 | `part not in current` | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | test_cli_run::test_unmet_profile_requirement_skips | both values |
| 82 | `current is not None` | - | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | one value |
| 82 | `current != ""` | test_profile::test_has_hooks_and_tokens | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | both values |
| 82 | `current != {}` | - | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | one value |
| 93 | `isinstance(value, dict)` | - | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | both values |
| 93 | `all( isinstance(k, str) and isinstance(v, str) and v for k, v in value.items() )` | - | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | both values |
| 94 | `isinstance(k, str)` | - | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | one value |
| 94 | `isinstance(v, str)` | - | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | both values |
| 94 | `v` | - | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | both values |
| 98 | `allowed is not None` | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | - | both values |
| 98 | `name not in allowed` | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | - | both values |
| 99 | `unknown` | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | - | both values |
| 108 | `integer` | test_profile::test_loads_every_key | - | both values |
| 109 | `ok` | - | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | both values |
| 109 | `isinstance(value, bool)` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | - | both values |
| 109 | `math.isfinite(value)` | test_profile::test_non_finite_numbers_are_rejected_naming_the_key[.nan-default_timeout] | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | both values |
| 109 | `value < minimum` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | - | both values |
| 110 | `integer` | - | - | both values |
| 112 | `integer` | test_profile::test_integer_keys_stay_integers_and_timeouts_become_floats | test_profile::test_integer_keys_stay_integers_and_timeouts_become_floats | both values |
| 117 | `path is None` | test_cli_run::test_profile_problems_are_setup_errors | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 120 | `path.is_file()` | - | test_cli_run::test_profile_problems_are_setup_errors | one value |
| 126 | `raw is None` | test_cli_run::test_profile_problems_are_setup_errors | test_profile::test_empty_file_gives_defaults | both values |
| 128 | `isinstance(raw, dict)` | - | test_cli_run::test_profile_problems_are_setup_errors | one value |
| 130 | `k not in KEYS` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_profile::test_profile_unknown_key | both values |
| 131 | `unknown` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_profile::test_profile_unknown_key | both values |
| 135 | `key in ("station", "id_tokens", "hooks")` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | both values |
| 137 | `key in ("connector_id", "evse_id")` | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | both values |
| 139 | `key == "security_profile"` | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | both values |
| 141 | `values[key] > 3` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | - | both values |
| 143 | `key in ("default_timeout", "hooks_timeout")` | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | both values |
| 145 | `key == "id_token_type"` | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | test_profile::test_id_token_type_outside_the_enum_is_a_setup_error_naming_the_key[iso14443] | both values |
| 146 | `value not in ID_TOKEN_TYPES` | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | test_profile::test_id_token_type_outside_the_enum_is_a_setup_error_naming_the_key[iso14443] | both values |
| 151 | `isinstance(value, str)` | - | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | one value |
| 151 | `value` | - | test_distribution::test_example_profile_loads_and_covers_every_hook_the_scenarios_use | both values |
| 155 | `"station" in values` | test_cli_run::test_password_flag_overrides_env_and_profile_security_profile | test_profile::test_partial_station_is_merged_over_defaults | both values |

### report/_view.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 43 | `parts.password` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | one value |
| 43 | `parts.password` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | one value |
| 46 | `s` | - | test_reports::test_secrets_redacted_everywhere | one value |
| 75 | `head` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_condition_pairs::test_classname_is_the_id_without_its_last_part_or_the_whole_id_when_it_has_no_dot | both values |
| 75 | `self.scenario_id` | test_condition_pairs::test_classname_is_the_id_without_its_last_part_or_the_whole_id_when_it_has_no_dot | test_condition_pairs::test_classname_is_the_id_without_its_last_part_or_the_whole_id_when_it_has_no_dot | both values |
| 89 | `self.plans_url` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_quota_keeps_finished_results | both values |
| 89 | `self.plans_url not in (self.setup_error or "")` | test_reports::test_plans_link_not_repeated_when_the_message_has_it | test_cli_run::test_quota_keeps_finished_results | both values |
| 89 | `self.setup_error` | test_cli_run::test_quota_keeps_finished_results | test_reports::test_plans_link_not_repeated_when_the_message_has_it | both values |
| 95 | `frame.direction == "event"` | test_reports::test_terminal_statuses_and_totals_last | test_reports::test_terminal_events_are_shown | both values |
| 96 | `frame.detail` | - | test_reports::test_terminal_events_are_shown | one value |
| 97 | `frame.event` | test_reports::test_terminal_events_are_shown | test_reports::test_terminal_events_are_shown | both values |
| 107 | `text` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 136 | `meta.setup_error` | - | test_cli_run::test_setup_error_mid_run_keeps_results_and_writes_reports | one value |
| 137 | `meta.plans_url` | - | test_cli_run::test_quota_keeps_finished_results | one value |

### report/junit.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 39 | `res.spec_refs` | test_condition_pairs::test_the_failure_text_names_the_spec_refs_only_when_there_are_some | test_condition_pairs::test_the_failure_text_names_the_spec_refs_only_when_there_are_some | both values |
| 41 | `res.frames` | - | test_reports::test_junit_counts_and_no_links | one value |
| 71 | `res.status == "fail"` | test_cli_run::test_setup_error_mid_run_keeps_results_and_writes_reports | test_condition_pairs::test_the_failure_text_names_the_spec_refs_only_when_there_are_some | both values |
| 74 | `res.status == "skipped"` | test_cli_run::test_setup_error_mid_run_keeps_results_and_writes_reports | test_cli_run::test_quota_keeps_finished_results | both values |
| 76 | `res.status == "warn"` | test_condition_pairs::test_a_warning_goes_to_junit_system_out_and_a_pass_does_not | test_condition_pairs::test_a_warning_goes_to_junit_system_out_and_a_pass_does_not | both values |
| 78 | `view.setup_error` | test_reports::test_junit_plans_link_appears_once_and_only_when_it_adds_something | test_reports::test_junit_never_names_the_default_adapter_in_reasons_or_setup_error | both values |
| 80 | `view.plans_extra` | test_reports::test_junit_plans_link_appears_once_and_only_when_it_adds_something | test_reports::test_junit_plans_link_appears_once_and_only_when_it_adds_something | both values |
| 83 | `view.plans_extra` | - | test_reports::test_junit_plans_link_appears_once_and_only_when_it_adds_something | one value |

### report/redact.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 26 | `secret` | test_reports::test_redact_secrets_urls_and_headers | test_reports::test_redact_secrets_urls_and_headers | both values |

### report/terminal.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 19 | `color` | test_reports::test_terminal_statuses_and_totals_last | test_reports::test_terminal_color_uses_ansi_only_when_asked | both values |
| 25 | `res.spec_refs` | test_condition_pairs::test_the_failure_text_names_the_spec_refs_only_when_there_are_some | test_condition_pairs::test_the_failure_text_names_the_spec_refs_only_when_there_are_some | both values |
| 27 | `res.frames` | - | test_reports::test_terminal_statuses_and_totals_last | one value |
| 30 | `skipped` | test_reports::test_terminal_says_how_many_earlier_frames_are_not_shown | test_reports::test_terminal_says_how_many_earlier_frames_are_not_shown | both values |
| 48 | `res.status == "fail"` | - | test_condition_pairs::test_the_failure_text_names_the_spec_refs_only_when_there_are_some | one value |
| 50 | `res.status in ("warn", "skipped")` | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | both values |
| 50 | `res.reason` | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | both values |
| 51 | `noted` | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | test_reports::test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason | both values |
| 54 | `view.setup_error` | - | test_cli_run::test_setup_error_mid_run_keeps_results_and_writes_reports | one value |
| 56 | `view.plans_extra` | - | test_cli_run::test_quota_keeps_finished_results | one value |
| 58 | `view.plans_extra` | - | test_reports::test_plans_link_without_a_setup_error_shows_once_as_text | one value |
| 61 | `c["warn"] == 1` | test_reports::test_terminal_summary_pluralizes_warnings[0-warnings] | test_reports::test_terminal_summary_pluralizes_warnings[1-warning] | both values |

### runner.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 41 | `root.is_dir()` | test_cli_run::test_missing_scenarios_dir_is_a_setup_error[run] | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 43 | `any((root / vdir).is_dir() for vdir in VERSION_DIRS)` | test_cli_run::test_scenarios_dir_without_version_subdirectory_is_a_setup_error[run] | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 60 | `scenarios_dir is not None` | test_cli_run::test_zero_matched_when_no_scenarios_exist_at_all | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 65 | `scenario.id in merged` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_duplicate_ids_across_roots_are_a_setup_error | both values |
| 77 | `substrings` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_zero_matched | both values |
| 77 | `any(sub in s.id for sub in substrings)` | test_cli_run::test_zero_matched | test_cli_run::test_adapter_name_is_the_real_one | both values |
| 77 | `wanted_tags <= set(s.tags)` | test_cli_run::test_select_and_tag_filters | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 101 | `timing` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | - | one value |
| 101 | `TIMING` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |

### schemas.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 35 | `kind == "response"` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 37 | `vdir == "v16"` | test_schemas::test_validate_bootnotification[2.0.1-good1-bad1] | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 47 | `vdir == "v16"` | test_packaged_scenarios::test_v201_actions_are_known_ocpp_201_actions | test_cli_run::test_secrets_never_reach_reports | both values |
| 48 | `stem.endswith("Response")` | test_cli_run::test_secrets_never_reach_reports | - | one value |
| 50 | `stem.endswith("Request")` | test_schemas::test_known_actions | test_packaged_scenarios::test_v201_actions_are_known_ocpp_201_actions | both values |
| 58 | `path.is_file()` | test_schemas::test_unknown_action_returns_error_not_exception | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | both values |
| 77 | `_ACTION.fullmatch(action)` | - | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | one value |
| 80 | `validator is None` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_schemas::test_unknown_action_returns_error_not_exception | both values |
| 89 | `isinstance(part, int)` | test_schemas::test_error_paths_write_list_indexes_in_brackets_and_keys_with_dots | test_schemas::test_error_paths_write_list_indexes_in_brackets_and_keys_with_dots | both values |

### templating.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 37 | `name` | - | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | one value |
| 37 | `"" in parts` | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | - | one value |
| 39 | `parts[0] in ctx` | test_executor::test_capture_of_a_placeholder_is_rendered_once_and_reused | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | both values |
| 42 | `len(parts) == 1` | - | test_executor::test_capture_of_a_placeholder_is_rendered_once_and_reused | one value |
| 42 | `parts[0] in _BUILTINS` | test_executor::test_unresolved_template_fails_the_scenario | test_executor::test_capture_of_a_placeholder_is_rendered_once_and_reused | both values |
| 47 | `isinstance(current, dict)` | test_templating::test_template_paths_walk_into_lists_by_index | test_executor::test_capture_feeds_later_templates | both values |
| 47 | `part in current` | test_templating::test_render_unresolved_raises | test_executor::test_capture_feeds_later_templates | both values |
| 49 | `isinstance(current, list)` | test_templating::test_template_paths_walk_into_lists_by_index | test_templating::test_template_paths_walk_into_lists_by_index | both values |
| 49 | `part.isdigit()` | test_templating::test_template_paths_walk_into_lists_by_index | test_templating::test_template_paths_walk_into_lists_by_index | both values |
| 49 | `int(part) < len(current)` | test_templating::test_template_paths_walk_into_lists_by_index | test_templating::test_template_paths_walk_into_lists_by_index | both values |
| 58 | `isinstance(value, str)` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | both values |
| 60 | `whole` | test_cli_run::test_scenarios_run_in_sorted_order_one_station_at_a_time | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | both values |
| 63 | `isinstance(value, dict)` | test_templating::test_render_nested_and_type_preserving | test_condition_pairs::test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error | both values |
| 65 | `isinstance(value, list)` | test_templating::test_render_nested_and_type_preserving | test_templating::test_render_nested_and_type_preserving | both values |
| 78 | `path.startswith("$")` | test_templating::test_jsonpath_index_and_key | test_executor::test_capture_feeds_later_templates | both values |
| 82 | `pos < len(path)` | test_executor::test_capture_feeds_later_templates | test_executor::test_await_timeout_and_mismatch_and_capture_errors | both values |
| 84 | `match` | - | test_executor::test_capture_feeds_later_templates | one value |
| 89 | `key is not None` | test_templating::test_jsonpath_index_and_key | test_executor::test_await_timeout_and_mismatch_and_capture_errors | both values |
| 90 | `isinstance(current, dict)` | test_templating::test_jsonpath_errors_name_the_step_that_leads_nowhere | test_executor::test_capture_feeds_later_templates | both values |
| 94 | `isinstance(current, list)` | - | test_templating::test_jsonpath_index_and_key | one value |
| 98 | `key is not None` | test_templating::test_jsonpath_errors_name_the_step_that_leads_nowhere | test_templating::test_jsonpath_errors_name_the_step_that_leads_nowhere | both values |

## Conditions added after phase 1

The figures and tables above are for the phase 1 code and were not measured again. Conditions
added later are pinned on their own and listed here.

### features, after_send and the hook ids

```
pinning rule 9 of 9 conditions (100%)
both values  9 of 9 conditions (100%)
```

The `profile.py` rows were measured on commit 19ab802 with `tools/mcdc_pin.py run --only
profile.py:78 profile.py:79 profile.py:124 profile.py:161 --tests tests/test_profile.py
tests/test_executor.py tests/test_cli_run.py tests/test_loader.py`. The `executor.py` rows were
measured on commit bc52814 with `--only executor.py:257 executor.py:258 executor.py:347
executor.py:351 --tests tests/test_executor.py`.

A `-` in a row marked "both values" is a red test whose parameter id has spaces, which the
harness does not record by name.

#### executor.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 257 | `step.after_send` | test_executor::test_after_send_ignores_a_call_from_before_the_last_send | test_executor::test_after_send_ignores_a_call_from_before_the_last_send | both values |
| 258 | `m is not None` | test_executor::test_set_reply_then_await_and_capture | test_executor::test_await_after_a_trigger_ignores_calls_that_arrived_before_it | both values |
| 347 | `first_attempt` | test_executor::test_after_send_keeps_the_first_attempts_position_without_the_stations_frames | test_executor::test_after_send_counts_from_the_first_attempt_of_a_resent_boot[True] | both values |
| 351 | `first_attempt` | test_executor::test_after_send_counts_from_the_first_attempt_of_a_resent_boot[True] | test_executor::test_after_send_ignores_a_call_logged_ahead_of_the_stations_own_frame | both values |

#### profile.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 78 | `head == "features"` | test_profile::test_has_hooks_and_tokens | test_profile::test_only_the_named_features_are_set | both values |
| 79 | `dot` | test_profile::test_only_the_named_features_are_set | test_profile::test_only_the_named_features_are_set | both values |
| 124 | `isinstance(value, list)` | - | test_profile::test_only_the_named_features_are_set | both values |
| 124 | `all(item in FEATURES for item in value)` | test_profile::test_bad_features_are_a_setup_error_that_lists_the_allowed_names[[ev_schedule]] | test_profile::test_only_the_named_features_are_set | both values |
| 161 | `key == "features"` | test_profile::test_loads_every_key | test_profile::test_only_the_named_features_are_set | both values |

### Unknown features in requires and the after_send timeout message

```
pinning rule 4 of 4 conditions (100%)
both values  4 of 4 conditions (100%)
```

Measured on commit 9e37f14 with `tools/mcdc_pin.py run --only loader.py:285 executor.py:275 --tests
tests/test_loader.py tests/test_executor.py tests/test_cli_run.py`.

#### executor.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 275 | `step.after_send` | test_executor::test_a_plain_await_timeout_keeps_its_message | test_executor::test_an_await_after_send_timeout_says_no_call_came_after_the_last_send | both values |

#### loader.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 285 | `head == "features"` | test_loader::test_requires_accepts_every_known_feature_and_any_other_name | test_loader::test_requires_rejects_an_unknown_feature_and_lists_the_known_ones[features.ev_schedule] | both values |
| 285 | `dot` | test_loader::test_requires_accepts_every_known_feature_and_any_other_name | test_loader::test_requires_rejects_an_unknown_feature_and_lists_the_known_ones[features.ev_schedule] | both values |
| 285 | `feature not in FEATURES` | test_loader::test_requires_accepts_every_known_feature_and_any_other_name | test_loader::test_requires_rejects_an_unknown_feature_and_lists_the_known_ones[features.ev_schedule] | both values |

### The $ignore_case match operator

```
pinning rule 9 of 9 conditions (100%)
both values  8 of 9 conditions (88.9%)
```

Measured on commit 4f71e77 with `tools/mcdc_pin.py run --only _matching.py:55 _matching.py:57
_matching.py:97 _matching.py:112 loader.py:171 loader.py:172 loader.py:174 --tests
tests/test_matching.py tests/test_loader.py`.

#### _matching.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 55 | `operator == IGNORE_CASE` | test_matching::test_matches[expected0-actual0] | test_matching::test_the_ignore_case_operator[want0-actual0-True] | both values |
| 57 | `_same_text(wanted, actual)` | test_matching::test_the_ignore_case_operator[want3-actual3-False] | test_matching::test_the_ignore_case_operator[want0-actual0-True] | both values |
| 97 | `key == IGNORE_CASE` | - | test_matching::test_the_ignore_case_operator[want0-actual0-True] | one value |
| 112 | `isinstance(wanted, str)` | test_matching::test_the_ignore_case_operator[want7-actual7-False] | test_matching::test_the_ignore_case_operator[want0-actual0-True] | both values |
| 112 | `isinstance(actual, str)` | test_matching::test_the_ignore_case_operator[want5-actual5-False] | test_matching::test_the_ignore_case_operator[want0-actual0-True] | both values |
| 112 | `wanted.lower() == actual.lower()` | test_matching::test_the_ignore_case_operator[want3-actual3-False] | test_matching::test_the_ignore_case_operator[want0-actual0-True] | both values |

#### loader.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 171 | `IGNORE_CASE in value` | test_loader::test_every_step_kind_is_parsed | - | both values |
| 172 | `isinstance(value[IGNORE_CASE], str)` | - | test_loader::test_the_ignore_case_operator_loads_with_a_string_or_a_placeholder | both values |
| 174 | `len(value) > 1` | test_loader::test_the_ignore_case_operator_loads_with_a_string_or_a_placeholder | - | both values |

### One scenario file for 2.0.1 and 2.1

Measured on commit 1cec19b with `tools/mcdc_pin.py run --only loader.py:87 loader.py:90
loader.py:274 loader.py:275 loader.py:280 loader.py:324 loader.py:356 loader.py:380 loader.py:391
loader.py:394 --tests tests/test_loader.py tests/test_cli_run.py`. Lines 87 and 90 are the note
that the duplicate id error adds to the path of a shared file.

#### loader.py

| Line | Condition | Red when pinned True | Red when pinned False | Status |
| --- | --- | --- | --- | --- |
| 87 | `part in VERSION_DIRS` | test_loader::test_a_v21_file_with_the_id_of_a_shared_one_is_a_duplicate | test_loader::test_duplicate_id_is_error | both values |
| 90 | `scenario.id.startswith("v21.")` | test_loader::test_a_duplicate_without_a_shared_scenario_does_not_name_also[v201-2.0.1] | test_loader::test_a_v21_file_with_the_id_of_a_shared_one_is_a_duplicate | both values |
| 90 | `folder == "v201"` | test_loader::test_a_v21_file_with_the_id_of_a_shared_one_is_a_duplicate | test_loader::test_a_v21_file_with_the_id_of_a_shared_one_is_a_duplicate | both values |
| 274 | `any(t.is_relative_to(root) for root in allowed)` | test_loader::test_include_missing_or_escaping_path_is_error | test_loader::test_include_inlines_fragment_steps | both values |
| 275 | `inside` | test_loader::test_include_missing_or_escaping_path_is_error | test_loader::test_include_inlines_fragment_steps | both values |
| 280 | `t.is_file()` | test_loader::test_a_v21_file_includes_from_v21_first_and_then_from_v201 | test_loader::test_a_v21_file_includes_from_v21_first_and_then_from_v201 | both values |
| 324 | `"also" in doc` | test_loader::test_loads_and_sorts_by_id | test_loader::test_also_is_only_for_a_file_in_v201[v16-1.6] | both values |
| 324 | `vdir != "v201"` | test_loader::test_a_v201_file_with_also_loads_under_both_versions | test_loader::test_also_is_only_for_a_file_in_v201[v16-1.6] | both values |
| 356 | `FRAGMENTS_DIR not in p.relative_to(vroot).parts` | test_loader::test_include_inlines_fragment_steps | test_loader::test_loads_and_sorts_by_id | both values |
| 380 | `vdir == "v21"` | test_loader::test_an_include_that_leaves_the_allowed_folders_is_refused[v16-1.6-../v201/_fragments/x.yaml] | test_loader::test_a_v21_file_includes_from_v21_first_and_then_from_v201 | both values |
| 391 | `vdir == "v21"` | test_loader::test_a_v201_file_with_also_loads_under_both_versions | test_loader::test_a_v201_file_with_also_loads_under_both_versions | both values |
| 394 | `"also" in doc` | test_loader::test_loads_the_2_1_version_directory_by_either_name | test_loader::test_a_v201_file_with_also_loads_under_both_versions | both values |
