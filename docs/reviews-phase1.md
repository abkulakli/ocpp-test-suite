# Review results, phase 1

This page records what the final review of the first release found and what became of each
finding. The review (called Review B here) read the whole branch before the first public
release. Its findings are claims, so each one was reproduced in the code first, with a failing
test where the finding concerned code, and fixed only when the claim held.

The review also listed 42 mutants: small edits to the code, the docs and the CI files that the
tests are expected to notice. Each was applied to a scratch copy and the test suite was run. The
results are at the end.

Commit ids refer to the branch history of this repository. "Red" means a test failed, "green"
means it passed.

## Findings

| Id | Finding | Evidence | Status |
| --- | --- | --- | --- |
| I1 | The review read the adapter without any run against the live simulator API and a real CSMS. | Not testable in the unit suite. The adapter's tests use recorded-shape responses only. | **Fixed.** The end-to-end run on 2026-12-01 drove the adapter through the live simulator API against SteVe 3.15.0 (OCPP 1.6, 16 of 16 pass) and CitrineOS 2.1.0 (OCPP 2.0.1, 15 of 16 pass, one recorded deviation). Results: [docs/e2e-phase1.md](e2e-phase1.md). |
| I2 | JUnit XML could carry the simulator's name: the Frames block was not scrubbed, and the scrub removed illegal characters after it replaced the name, so a name split by one survived. | Two new tests were red on the code under review: `test_junit_frames_never_name_the_default_adapter` (an event frame whose reason names the simulator) and `test_junit_scrub_removes_the_name_even_when_an_illegal_character_splits_it`. Green after the fix. | **Fixed** in 6db21ff. |
| I3 | `NOTICE` named the MIT licence of the `ocpp` package but did not carry its permission text and copyright line, which the 206 shipped schema files need. | The licence text was taken from the `ocpp` 2.2.0 wheel (`licenses/LICENSE`); its line is "Copyright (c) 2019 The Mobility House". Two new tests were red: the full text in `NOTICE`, and `tools/sync_schemas.py` refusing to run without it. The built wheel lists `NOTICE` under `licenses/`. | **Fixed** in 0acc5bb. |
| I4 | `docs/mcdc-phase1.md` did not describe the final tree. | Confirmed: the adapter had no rows; the three conditions added later in `profile.py` had none and moved the rest (a script comparing each old row with the source at that commit found 30 of 332 rows on the wrong line, 29 of them in `profile.py`); the second operands at `adapters/simitnow.py` line 57 were missing, and the harness lists them. The pin harness was not in the repository. The reviewer's estimate that the adapter's both-values figure would fall to about 70% did not hold: see the numbers in `docs/mcdc-phase1.md`. | **Fixed** in 50465a4 (the harness `tools/mcdc_pin.py` and the pair tests) and 1cc9d39, with the regenerated page. The table is generated from the harness output, and pair tests were added where only a path-wide test noticed a condition. |
| I5 | `request_start` cited F02.FR.05, which constrains the station's next TransactionEvent that the scenario never checks. | A test that the ref is absent was red on the old file. After removing it, `ocpp-test coverage --write` moved F Remote Control from 8 to 7 and the OCPP 2.0.1 total from 34 to 33. | **Fixed** in 48d5563. |

### Minor findings

| Id | Finding | Status |
| --- | --- | --- |
| M1 | No project URLs, classifiers, keywords or OS marker; README links are relative and dead on the package index page. | **Fixed** in f5da081. A test reads the metadata and checks every README link. |
| M2 | A 745-line failed test run was committed under `docs/`. | **Fixed** in f5da081: removed, the history keeps it. |
| M3 | A PEP 440 pre-release tag such as `v0.2.0rc1` would move the floating `v1` tag and the `:1` images. | **Fixed** in f5da081: only `v0.x.y` and `v1.x.y` move them. A test runs the workflow step with a set of tags. |
| M4 | A scenario file ending in `.yml` was ignored without a hint. | **Fixed** in 6db21ff: both endings load. Red first. |
| M5 | A misspelled hook name in a profile is accepted and the scenario is skipped. | Deferred. |
| M6 | `--junit` with a missing directory failed after the whole run. | **Fixed** in 6db21ff: the directories are created before the run, and a bad path stops the run before it starts. Two tests, red first. |
| M7 | A profile file that is not UTF-8 gives a traceback. | Deferred. |
| M8 | CSMS text is printed to the terminal unfiltered. | Deferred. |
| M9 | The adapter name appears in the terminal header and the HTML meta line. | Deferred. It is data about the run. |
| M10 | The README commands and the Docker command are never executed or parsed by a test. | **Fixed** in ac26825: the commands are parsed with the real option definitions, the Docker mount is held against the Dockerfile. |
| M11 | `gap` events from the simulator are ignored silently. | Deferred. |
| M12 | Station-side requirements are cited as covered where a scenario only checks that the CSMS accepts the traffic (B01.FR.03, B01.FR.05, G01.FR.03, G01.FR.04, B12.FR.02). | **Fixed** in 7aa1d74: the five refs are dropped (every other FR ref the scenarios cite was checked against the specification text and binds the CSMS or both sides), the README coverage section, the matrix headers and the scenario guide say a requirement counts as covered only when a scenario checks the CSMS's behavior for it, and tests hold both. Coverage moved from 33 to 28 of 1292 for OCPP 2.0.1 (B Provisioning 9 to 6, G Availability 5 to 3); OCPP 1.6 is unchanged at 16 of 60. |
| M13 | The source distribution includes `tests/` but not the files some tests read. | Deferred. |
| M14 | Hooks need a POSIX system. | **Fixed** in f5da081: README says so and the package carries the POSIX classifier. |
| M15 | The HTML report prints the whole `--csms-url`, including a query token. | Deferred. |
| M16 | The marketing section complies with the one-paragraph rule. | No action. |
| M17 | `.dockerignore` names an internal tool directory. | **Fixed** in f5da081. |
| M18 | Error wording in the adapter. | No action. |

### Triage items from the fix-before-release table

| Item | Status |
| --- | --- |
| Frame lines in JUnit not scrubbed; scrub order | Fixed (I2). |
| Drop F02.FR.05 from `request_start` | Fixed (I5). |
| Project URLs and classifiers | Fixed (M1). |
| Failed-run transcript under `docs/` | Fixed (M2). |
| An internal tool directory named in `.dockerignore` | Fixed (M17). |
| `.yml` ignored silently | Fixed (M4). |
| Pin harness not committed | Fixed (I4), in 50465a4. |
| Note that the Action writes files owned by root | Fixed in f5da081: one sentence in the README Action section, with a test. |
| Report write failure overrides exit code 1 | Mostly fixed in 6db21ff: the report path is prepared before the run, so a bad path no longer surfaces after a long run. A write error that happens later (a full disk) still ends the run with exit code 2. Deferred. |
| The "50 replies" number in an adapter test mock | Fixed in dc90695: neutral wording. |

## Deferred

Everything in the review's "Can wait" list stays deferred, together with the minor findings
marked deferred above.

- Scenario loader: durations such as `0s`, `.inf` and `.nan` are accepted; a scenario that has
  both `reply` and `call_error` gets a cryptic message; extra keys in a fragment mapping are
  ignored; an unquoted `ocpp: 1.6` gives a confusing message; a group name is not checked against
  its folder; an unknown version raises `ValueError` (the CLI limits the choices, so users do not
  reach it).
- Frames and templating: the `validate` kind is not checked at run time; `NaN` and `Infinity` are
  accepted by the frame parser; the order in which the sync tool removes folders; the text of
  placeholders embedded in a larger string is not documented; `{{a.0}}` has no test.
- Executor: a huge integer in a profile raises `OverflowError`; a boot CallResult without a status
  is worded as "no response"; a hook's background child can outlive the run; the "nothing to
  read" wording; typing of the tuple discriminator; a deliberate disconnect whose `closed` event
  never arrives swallows a later real close.
- Reports: removing the URL leaves a dangling "Plans: "; a URL password containing a literal `@`
  outside `csms_url` is not masked.
- SimItNow adapter: polling can overrun the connect timeout; formatting markers; `basicAuth` with
  profile 0; cancelling during the create request or during cleanup after a server error is not
  guarded; the `"already"` substring match; a reconnect cannot tell its own connection from one
  made by the simulator.
- CLI: `--scenarios-dir` pointing at a file gives a usage error instead of the setup error.
- Executor marks: a trigger mark is taken without a pull; a mark applies to all later awaits;
  Pending-mode sends after boot.
- Scenarios: `trigger_status_notification` does not check that an EVSE is present; the silence
  policy is stricter than the OCPP-J rule.
- Tooling: the requirement extractor depends on the layout `pdftotext` produces.
- Release files: the floating `:1-action` image is by design; the base image is not pinned by
  digest; dependencies are not pinned; the README has no sample terminal output; the README states
  "16" scenarios per version by hand (the coverage test does not parse it).
- Test suite: the credentials-URL spec reads a shared lazy JUnit path; most negative specs cover
  OCPP 1.6 only.
- Minor findings M5, M7, M8, M9, M11, M13 and M15 above.

## Mutants

Each row is one change from the review's list. "Before" is the result on the tree the review read
(commit dc4b2a6), "after" the result on the final tree. The run used the whole suite, acceptance
specs included, stopped at the first failure. Every mutant was applied to a scratch copy; the
repository was never edited.

Before: 31 of 42 killed. After: **42 of 42 killed**.

| # | File | Change | Before | After | First failing test (after) |
| --- | --- | --- | --- | --- | --- |
| 1 | executor.py | late-answer deadline pushed out by 1000 s | killed | killed | `acceptance/test_cli_v16.py::test_reply_stamped_after_the_deadline_is_reported_as_late` |
| 2 | executor.py | hook failure message dropped (always None) | killed | killed | `acceptance/test_cli_v16.py::test_failing_hook_fails_scenario` |
| 3 | _matching.py | bool-vs-number guard: or changed to and | killed | killed | `test_matching.py::test_mismatches[expected6-actual6-b]` |
| 4 | report/redact.py | escaped secret variant no longer added | killed | killed | `test_reports.py::test_redact_secrets_urls_and_headers` |
| 5 | cli.py | setup-error exit code 2 changed to 3 | killed | killed | `acceptance/test_cli_v16.py::test_boot_rejected_is_setup_error` |
| 6 | cli.py | API key left out of the secrets given to the writers | killed | killed | `acceptance/test_cli_v16.py::test_secrets_never_printed` |
| 7 | runner.py | usage-limit skip drops the first unrun scenario | killed | killed | `acceptance/test_cli_v16.py::test_quota_exceeded_between_scenarios` |
| 8 | profile.py | security_profile upper bound 3 changed to 4 | survived | killed | `test_profile.py::test_invalid_values_are_setup_errors[security_profile: 4]` |
| 9 | frames.py | CALLERROR type id no longer accepted | killed | killed | `acceptance/test_cli_v16.py::test_all_core_scenarios_pass_against_correct_csms` |
| 10 | executor.py | clamp with min and max swapped | killed | killed | `test_executor.py::test_boot_pending_wait_is_the_answered_interval_up_to_the_upper_bound` |
| 11 | schemas.py | Draft 6 validator replaced by Draft 4 | killed | killed | `test_schemas.py::test_integer_accepts_300_0` |
| 12 | adapters/simitnow.py | API key header name changed | killed | killed | `test_adapter_simitnow.py::test_key_is_read_from_the_environment_when_the_adapter_is_built` |
| 13 | adapters/simitnow.py | frame log not requested at station creation | killed | killed | `test_adapter_simitnow.py::test_open_station_waits_for_connected` |
| 14 | adapters/simitnow.py | security profile 3 refusal moved to 4 | killed | killed | `test_adapter_simitnow.py::test_security_profile_3_is_refused_before_any_request` |
| 15 | adapters/simitnow.py | plans link changed | killed | killed | `test_adapter_simitnow.py::test_quota_error_mapped` |
| 16 | report/junit.py | Frames block back to cleaning only (the I2 hole) | survived | killed | `test_reports.py::test_junit_frames_never_name_the_default_adapter` |
| 17 | scenarios/v16 authorize_invalid | Accepted added to the allowed refusals | killed | killed | `test_packaged_scenarios.py::test_v16_authorize_invalid_accepts_each_refusal_for_an_unknown_identifier` |
| 18 | scenarios/v201 transaction_full | last seqNo 3 changed to 2 | killed | killed | `test_packaged_scenarios.py::test_v201_transactions_have_one_id_and_strictly_increasing_seq_no[v201.transactions.transaction_full]` |
| 19 | scenarios/v201 request_stop | transaction id match removed | killed | killed | `test_packaged_scenarios.py::test_v201_request_stop_pins_the_open_transaction` |
| 20 | scenarios/v16 heartbeat | spec ref changed to an unknown section | killed | killed | `test_coverage.py::test_not_wire_testable_requires_reason` |
| 21 | scenarios/v16 _fragments/boot | boot step no longer a setup step | killed | killed | `acceptance/test_cli_v16.py::test_boot_rejected_is_setup_error` |
| 22 | scenarios/v201 reset_on_idle | Immediate no longer accepted | killed | killed | `test_packaged_scenarios.py::test_v201_reset_scenarios_accept_either_reset_type[reset_on_idle-B11]` |
| 23 | action.yml | Action image tag :1-action changed to :1 | killed | killed | `test_action_yml.py::test_action_runs_the_published_action_image` |
| 24 | action.yml | csms-url no longer required | killed | killed | `test_action_yml.py::test_required_inputs_match_required_flags[csms-url]` |
| 25 | docker/action-entrypoint.sh | lenient input maps on false instead of true | killed | killed | `test_action_yml.py::test_every_optional_input_becomes_its_flag` |
| 26 | README.md | pip quickstart flag --cp-id misspelled --cp_id | survived | killed | `test_docs_match_code.py::test_every_ocpp_test_command_in_the_readme_parses` |
| 27 | README.md | Docker quickstart mount target /work changed to /word | survived | killed | `test_docs_match_code.py::test_the_docker_quickstart_mounts_the_images_working_directory` |
| 28 | docs/profile.md | id_token_type default shown as ISO15693 | survived | killed | `test_docs_match_code.py::test_the_documented_defaults_are_the_defaults_in_the_code` |
| 29 | Dockerfile | USER ocpp commented out | survived | killed | `test_packaging.py::test_the_default_image_really_drops_root_in_an_instruction_not_a_comment` |
| 30 | Dockerfile | curl no longer installed | survived | killed | `test_packaging.py::test_the_base_image_installs_curl_and_the_ca_bundle_in_an_instruction_not_a_comment` |
| 31 | release.yml | move-v1 no longer waits for pypi | killed | killed | `test_distribution.py::test_release_workflow_publishes_package_images_and_moves_v1` |
| 32 | release.yml | pypi job gets contents: write | killed | killed | `test_distribution.py::test_release_pypi_job_can_read_the_repository` |
| 33 | release.yml | floating-tag rule also lets v2 tags through | survived | killed | `test_packaging.py::test_only_plain_0x_and_1x_releases_move_the_floating_tag[v2.0.0-false]` |
| 34 | ci.yml | coverage threshold 80 changed to 0 | survived | killed | `test_docs_match_code.py::test_ci_and_release_hold_the_branch_coverage_bar_the_repo_promises` |
| 35 | pyproject.toml | console script points at run_command | survived | killed | `test_docs_match_code.py::test_the_console_script_in_pyproject_is_the_command_group` |
| 36 | pyproject.toml | adapter entry point class name misspelled | survived | killed | `test_docs_match_code.py::test_the_adapter_entry_points_in_pyproject_resolve_to_adapter_classes` |
| 37 | coverage/v16.yaml | entry 1.6:5.8 deleted | killed | killed | `test_coverage.py::test_not_wire_testable_requires_reason` |
| 38 | README.md | coverage block total changed | killed | killed | `test_coverage.py::test_the_committed_matrices_and_readme_pass_check` |
| 39 | examples/ocpp-test.yaml | remote_stop hook deleted | killed | killed | `test_distribution.py::test_example_profile_loads_and_covers_every_hook_the_scenarios_use` |
| 40 | examples/github-workflow.yml | input renamed ocpp-version | killed | killed | `test_distribution.py::test_example_workflow_uses_only_real_action_inputs_and_the_secret` |
| 41 | README.md | affiliation sentence of the disclaimer deleted | killed | killed | `test_distribution.py::test_the_disclaimer_is_in_the_readme_in_full` |
| 42 | report/footer.py | utm_medium=report changed to readme | killed | killed | `acceptance/test_cli_v16.py::test_all_core_scenarios_pass_against_correct_csms` |

Mutant 16 is the I2 hole itself. On the tree under review there was no test for it, so it
"survived" in the sense that nothing was red; the two new I2 tests are red on that tree and green
on the fix, and on the final tree the mutant that restores the old line is killed by the first of
them.

The eleven survivors of the first run, and what now kills them:

| # | Why nothing noticed | What kills it now |
| --- | --- | --- |
| 8 | No test used a security profile of 4, the first invalid value. | `test_invalid_values_are_setup_errors` with 4 and -1, and every listed level accepted. |
| 16 | No test put simulator text in a frame. | The two JUnit tests of I2. |
| 26, 27 | No test read the README commands. | `tests/test_docs_match_code.py` parses each command with the real option definitions and holds the Docker mount against the Dockerfile. |
| 28 | The docs test only looked for a substring that also appears elsewhere in the page. | The documented defaults are compared with the defaults in code. |
| 29, 30 | The Dockerfile tests matched text that a comment also contains. | The tests read instructions with comments removed. |
| 33 | No test ran the release script. | `tests/test_packaging.py` runs the step with a table of tags. |
| 34 | The CI files were not tested. | CI and release must run the coverage check with the same bar the repository states. |
| 35, 36 | The entry points in `pyproject.toml` were not resolved. | A test imports the targets and checks their types. |

None of the 42 is kept as an accepted survivor.
