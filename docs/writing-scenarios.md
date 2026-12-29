# Writing scenarios

A scenario is one YAML file that says what the simulated station does and what the CSMS must do in return. The packaged scenarios live in `src/ocpp_test_suite/scenarios/`; yours can live anywhere.

## Where files go

```
my-scenarios/
  v16/
    core/
      heartbeat_is_fast.yaml
    _fragments/
      boot.yaml
  v201/
    ...
  v21/
    ...
```

Run them next to the packaged ones with `--scenarios-dir my-scenarios`. The folder must hold `v16/`, `v201/`, `v21/` or any of them; a `v201/` folder alone can add 2.1 scenarios with [`also`](#one-file-for-201-and-21). Files end in `.yaml` or `.yml`. Files below a `_fragments` folder are step lists, not scenarios. A scenario id that exists twice, in your folder and in the package, is an error.

`ocpp-test list --ocpp 1.6 --scenarios-dir my-scenarios` loads and validates every file without contacting a simulator, so run it after each edit. A mistake in a file is reported with the file name and the step number (`steps[3]`).

## The file

```yaml
id: v16.core.heartbeat_is_fast
title: Heartbeat is answered within a second
ocpp: "1.6"
spec_refs: ["1.6:4.6"]
summary: The central system answers a Heartbeat within one second.
tags: [core]
requires: []
steps:
  - include: _fragments/boot.yaml
  - send: Heartbeat
    expect:
      within: 1s
```

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | `<v16\|v201\|v21>.<group>.<name>`: lower-case letters, digits and underscores. It starts with `v16.`, `v201.` or `v21.`, matching the version folder the file sits in. The group in the id is not tied to a folder name. |
| `title` | yes | One line for the report. |
| `ocpp` | yes | `"1.6"`, `"2.0.1"` or `"2.1"`, matching the folder. |
| `also` | no | Only in `v201/`, and only `["2.1"]`: the file is a 2.1 scenario too. See [below](#one-file-for-201-and-21). |
| `spec_refs` | yes | The requirements the scenario checks, by id or section number (`B01`, `F03.FR.01`, `1.6:4.8`; `1.6J:` marks the OCPP-J 1.6 guide and `1.6S:` the OCPP 1.6 security extension). Cite them; do not copy specification text into a scenario. Cite a requirement only when the scenario checks the CSMS's behavior for it: a requirement that binds only the charging station is not covered by a scenario that merely sends the simulator's traffic to the CSMS. |
| `summary` | yes | One sentence in your own words saying what passes. |
| `tags` | no | Words you can select with `--tag`. |
| `requires` | no | Profile keys the scenario needs, such as `id_token.valid`, `hooks.remote_start` or `features.ev_schedules` (the names are in [profile.md](profile.md#optional-features)). A missing key skips the scenario. A `trigger` step adds its hook to this list on its own. |
| `steps` | yes | At least one step. |

### One file for 2.0.1 and 2.1

A scenario that reads the same under OCPP 2.0.1 and 2.1 is written once, in `v201/`:

```yaml
ocpp: "2.0.1"
also: ["2.1"]
```

A file with the id `v201.availability.heartbeat` then loads twice: under that id and, under `--ocpp 2.1`, as `v21.availability.heartbeat` with `ocpp` 2.1. Everything else is the same, `spec_refs` included, so both `coverage/v201.yaml` and `coverage/v21.yaml` must know the ids it cites. Payloads are checked against the schemas of the version that runs. A file in `v21/` with the id of a shared scenario is an error. If the two versions need different steps, leave `also` out and write one file in each folder. A file goes into `v21/` only when 2.1 differs from 2.0.1 or the scenario is for 2.1 only. Such a file may include a fragment of `v201/`: the loader looks in `v21/_fragments/` first and then in `v201/_fragments/`.

## Steps

Each step is a mapping with one main key.

### send

The station sends a request and waits for the CSMS to answer.

```yaml
- send: StartTransaction
  payload:
    connectorId: "{{profile.connector_id}}"
    idTag: "{{id_token.valid}}"
    meterStart: 0
    timestamp: "{{now}}"
  expect:
    within: 5s
    match:
      idTagInfo:
        status: Accepted
```

Without `expect`, the answer must arrive within `default_timeout` and be a normal response that passes schema validation. `expect` can hold:

- `within`: the time limit, as seconds (`5`) or a string (`5s`, `500ms`).
- `match`: a fragment the response payload must contain. See [Matching](#matching).
- `call_error`: a code, or a list of codes, that counts as the right answer. Any of them passes, and a normal response then fails.
- `close_is_warn`: if the CSMS closes the connection instead of answering, report a warning instead of a failure.

`setup: true` marks a step the rest of the run depends on. If it fails, the whole run stops with a setup error instead of failing one scenario. The shared boot fragment uses it for the registration message.

`resend_while_pending: true` is for a BootNotification later in a scenario, for example after a reboot, when the steps that follow need a registered station. A `Pending` answer is then not final: the station waits the interval the CSMS gave and sends the message again, up to three times, with the same limits as the registration message. `expect` judges the answer that ends the wait. The scenario fails when the CSMS answers `Rejected` or is still at `Pending` after the last resend. With `expected_boot_status: Pending` in the profile nothing is resent. The field is allowed on BootNotification only, and a `setup: true` step behaves the same with or without it.

### send_raw

Sends text exactly as written, for negative checks. The CSMS is expected to answer with an error frame.

```yaml
- send_raw: '[2,"{{uuid}}","NoSuchAction",{}]'
  expect:
    call_error: [NotImplemented]
    close_is_warn: true
```

`no_answer_is_warn: true` makes silence a warning rather than a failure, for the cases where the specification leaves the behaviour open. `no_answer_is_ok: true` makes silence the right answer, for a frame a CSMS should ignore, such as a CallResult for a call it never made. Keep `within` short when you use it, because the step waits the whole time to be sure nothing comes back. A closed connection still counts as the CSMS answering. So does a CallError, but without `call_error` any CallError to the frame passes. When none is right, write `call_error: [none]`, a code that does not exist.

### set_reply

Sets what the station answers when the CSMS calls an action. Use it before a trigger so the CSMS gets a sensible answer.

```yaml
- set_reply: RemoteStopTransaction
  reply:
    status: Accepted
```

Use `call_error: <code>` instead of `reply` to make the station answer with an error. Give neither to restore the simulator's default.

### trigger and await

`trigger` runs the profile hook of that name. `await` then waits for the CSMS to call the station.

```yaml
- trigger: remote_stop
- await: RemoteStopTransaction
  within: 30s
  match:
    transactionId: "{{transaction_id}}"
```

`within` is required on `await`. Only calls that arrive after the hook started count. The call's payload becomes available to a following `capture`. How hooks behave is in [profile.md](profile.md#trigger-hooks).

`after_send: true` on an `await` counts only the calls that arrived after the last `send` or `send_raw`. For a `send` that means the calls logged after the station's own message; for a `send_raw`, the calls logged after the step began. A `BootNotification` that is sent again while the CSMS answers Pending counts from its first attempt. Use it when the CSMS should call because of that message, and an earlier call of the same action must not pass for it. A call that arrives before the CSMS answers the message counts. When a trigger also came earlier, the later of the two starting points applies. Without an earlier send the option changes nothing.

```yaml
- send: NotifyEVChargingNeeds
  payload: {}  # the message's fields
- await: SetChargingProfile
  within: 30s
  after_send: true
```

### capture

Stores values from the last response (or the last awaited call) under names you can use later.

```yaml
- capture:
    transaction_id: $.transactionId
```

The path starts with `$` and supports `.key` and `[0]`. A value that is a `{{...}}` placeholder is rendered once and kept, which is how a scenario makes one id and reuses it:

```yaml
- capture:
    transaction_id: "{{uuid}}"
```

### sleep, disconnect, reconnect

`sleep: 1s` waits. `disconnect: true` drops the station's connection; `reconnect: true` opens it again. A connection that closes without a `disconnect` step fails the scenario.

### include

`include: _fragments/boot.yaml` inlines the steps of a fragment, relative to the version folder. A shared file reads `v201/_fragments`. A file in `v21/` reads `v21/_fragments` first and then `v201/_fragments`. Fragments can include other fragments; cycles are an error. A fragment is a list of steps, or a mapping with a `steps` key.

## Matching

`match` holds a fragment, not the whole payload:

- An object matches when every key you list is present and matches. Extra keys in the payload are fine.
- A list matches when each item you list matches at least one item in the payload. Order and extra items do not matter.
- Anything else must be equal. `1` and `true` are different values.
- `$any_of` accepts alternatives, for a field where the specification allows several answers:

```yaml
match:
  idTagInfo:
    status:
      $any_of: [Invalid, Blocked, Expired]
```

An object with `$any_of` has no other keys, and the list is not empty.

Three more operators check a value without naming it. Each is written as `true` and is the only key of its object:

- `$empty` wants nothing: the key is absent, or its value is `null` or an empty string, list or object. `0` and `false` are values.
- `$not_empty` wants a key that is present with a value that is none of those.
- `$future` wants a timestamp later than the clock of the machine that runs the suite. A timestamp without a zone is read as UTC. Text that is not a timestamp does not match.

```yaml
match:
  localAuthorizationList:
    $empty: true
  idTag:
    $not_empty: true
  expiryDate:
    $future: true
```

`$ignore_case` takes a string, or a placeholder for one, and is also the only key of its object. It matches a string that differs at most in upper and lower case. Use it where the protocol's type is case-insensitive, such as an identifierString. Anything that is not a string does not match.

```yaml
match:
  checksum:
    $ignore_case: "{{checksum}}"
```

All four also work as alternatives inside `$any_of`.

## Placeholders

`{{name}}` and `{{a.b}}` inside any string are replaced when the step runs. A string that is exactly one placeholder keeps the value's type, so `connectorId: "{{profile.connector_id}}"` sends a number. A placeholder inside longer text becomes text.

| Name | Value |
| --- | --- |
| `now` | The current UTC time in ISO 8601 with milliseconds and a trailing `Z`. |
| `uuid` | A fresh UUID on every use. Capture it to keep one. |
| `station.vendor`, `station.model`, `station.serial` | From the profile. |
| `id_token.valid`, `id_token.invalid` | From the profile. |
| `id_token.expired`, `id_token.blocked`, `id_token.sibling`, `id_token.master` | From the profile, which may leave them out. A scenario that uses one lists it in `requires`. |
| `profile.connector_id`, `profile.evse_id`, `profile.id_token_type` | From the profile. |
| `profile.second_evse_id` | From the profile, which may leave it out. A scenario that uses it lists `second_evse_id` in `requires`. |
| `cp_id` | The charge point id. |
| any `capture` name | The captured value. |

A placeholder that points to nothing fails the scenario with the name in the message.

## What decides the verdict

- Every frame in the log, in both directions, is checked against the message schemas of the OCPP version. A violation fails the scenario, or warns with `--lenient`.
- A step that does not hold fails the scenario at once and later steps do not run.
- A frame the CSMS sends that is not valid OCPP fails the scenario.
- A scenario whose steps need something the simulator cannot do (sending raw text, setting a reply, dropping the connection) is skipped, not failed.

## Naming and citing

Cite requirements by id and describe the behaviour in your own words. The OCPP specifications belong to the Open Charge Alliance; scenario text must not reproduce them. Keep ids lower case and stable, since they are the names CI systems show and keep history for.
