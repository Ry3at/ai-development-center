# Release checks · 0.1.0

## What was exercised

The tests use real local Git repositories, detached worktrees, SQLite transactions, subprocesses, timers, operating system signals and unit-test commands. The provider responses come from local fixtures. There is no network inference in this suite.

| Environment | Result |
|---|---|
| Linux x86-64, Python 3.12.16, SQLite 3.55.0, Git 2.56.1 | 29 tests passed |
| Linux x86-64, Python 3.13.5, SQLite 3.46.1, Git 2.56.1 | 29 tests passed |

The two interpreter runs cover the same 29 tests. Reproduce from the extracted project directory.

```bash
python3 -m unittest discover -s tests -v
bash start.sh
```

| Scenario | Evidence |
|---|---|
| Resource admission | Simulated low RAM, few CPUs, low free memory or disk select one worker. A larger profile admits two. A second supervisor cannot claim the same state root. |
| Parallel dispatch | Two real subprocess attempts overlap under a test override of the admission limit. The join starts after the last upstream attempt ends. |
| False success | An exit-zero fake tool call is retried. An incorrect edited file fails a named unit test. A no-op cannot succeed. |
| Watchdog | Silent and chatty processes hit separate deadlines. A child ignoring TERM cannot write its delayed marker. A silent attempt is replaced by a fresh successful attempt. |
| State recovery | Cancellation and reopening SQLite preserve the consumed budget. Completed patches can be reused. A crash after the final available attempt cannot trigger a new one. |
| Workspace integrity | Dirty source, undeclared changes, unexpected commits and symlink targets are rejected. An ignored worker file cannot leak into a check. |
| Artifact correctness | The generated patch passes Git's apply check, applies on the test baseline and passes all arithmetic tests there. A failing integration check suppresses the final patch. |
| CLI and provider boundary | The fake executable verifies flag order and argument handling in paths containing spaces. Missing opt-in, incompatible CLI, provider errors, rate limits and authorization failures are covered. |
| Local records | Tests check output bounds, selected redaction cases, absence of an inherited API key in check environments, HTML escaping, table structure and timing relationships. |

## Example trace

The two-worker [sample report](examples/sample-report.html) was generated from a real offline run with a test override permitting two workers. Durations measure local fixture processes. They are unsuitable as estimates of Nemotron latency or cost.

| Task | Attempt 1 | Attempt 2 |
|---|---|---|
| addition | RAW_TOOL_TEXT | Verified |
| multiplication | CHECK_FAILED | Verified |
| total | Verified after both prerequisites | Unused |

## Laptop verification · 2026-12-22

| Check | Observation |
|---|---|
| Baseline integrity | 25 of 25 files in commit `e4eeddf` matched the source text embedded in the original installer byte for byte. |
| Host | Ubuntu 26.04.1 LTS, Python 3.14.4, SQLite 3.46.1, Git 2.53.0. The profile admitted two workers with 8 CPU threads and 15.0 GiB RAM. |
| Original suite | 29 of 29 tests passed before making changes. |
| Development build 0.2.0.dev1 | 35 of 35 tests passed. Six added tests cover detached completion, exclusion and live opt-in, stop and resume, legacy crash reconciliation, profile precedence and isolated CLI discovery. |
| Real CLI | The default executable returned Rune desktop help. The bundled OpenCode CLI reported v2.6.4 and supported the required run flags. `python3 -m aidc doctor` passed. |
| Foreground and detached demos | Both completed three tasks in five attempts. Raw tool text and an incorrect multiply implementation triggered independent retries. All three final arithmetic checks passed. The detached run created a private log, patch and HTML report. |
| Recovery | A real detached process running a waiting stub was stopped and resumed. A simulated interrupted legacy database reconciled once and retained its consumed attempt. No OS reboot or power-loss test was performed. |

## Development build 0.2.0.dev2 · December 22, 2026

All 48 tests passed under Python 3.14.4 on Ubuntu 26.04.1. The 13 new cases cover runtime checks, error classification, redacted event summaries, first activity, heartbeat-only output, startup failure, and provider deadlines across process restarts. A simulated HTTP 429 with a 120-second delay blocked a second submission without spending another attempt. The offline demo remained available. A separate resume test confirmed that the original model route determines admission.

| Actual check | Observed result |
|---|---|
| `./local doctor` | CLI help and supported flags passed with the bundled OpenCode v2.6.4. |
| `./local doctor --runtime` | The session denied writes to standard OpenCode locations and refused a local listener. OpenRouter DNS resolution also failed. |
| Public smoke test with default runtime | `PROFILE_READ_ONLY` before the first event. A separate version probe confirmed an EROFS error opening the OpenCode log. |
| Public smoke test with temporary writable data, state and cache | One JSON error event. OpenCode reported that the standalone server exited before readiness. AIDC classified it as `STANDALONE_FAILED`. |
| Offline demo with two workers | Three tasks passed in five attempts. All five event summaries showed timing and counts. Final integration tests passed. |

The smoke tests exercised the installed OpenCode binary. There was no verified model response or model-generated patch. The account connection, route availability and real model throughput remain unverified. These session restrictions may differ from a normal user terminal. No desktop settings were changed.

## Development build 0.2.0.dev3 · December 22, 2026

All 63 automated tests passed on Python 3.14.4. The 15 additional tests exercise resource ceilings, service admission, secret handling, managed resume, isolation requirements and failure paths. Run `python3 -m unittest discover -s tests -v` from the checkout root to reproduce the suite.

| Evidence | Outcome |
|---|---|
| Actual detached execution | The arithmetic demo completed three tasks in five attempts with a patch and report. The initial malformed tool call and wrong answer were both recovered. |
| Host measurements | The supervisor read the current cgroup v2 hierarchy. It reported eight effective CPU slots and changed the one- or two-worker admission estimate as available memory crossed 5 GiB. |
| Simulated cgroup trees | Parent CPU and memory constraints, task pressure, missing files and incomplete hard limits were tested with controlled inputs. |
| Managed execution | A stand-in manager started the Python supervisor and exercised the admission handshake, real Git worktrees, task checks and report publication. Separate tests exercised the controller checks. The real user bus was inaccessible. The local unit verifier also failed during socket setup. No real unit or enforcement was verified. |
| Verification isolation | A stand-in launcher confirmed all four task checks and the integration check used the required command wrapper. Installed Bubblewrap 0.11.1 was denied namespace creation. The real probe rejected the job without host fallback. Actual namespace isolation remains unverified. |
| OpenRouter | The installed CLI's provider list command failed at log initialization on the read-only filesystem. No account conclusion follows. The existing connection was left unchanged. |

On a host with a functioning user service manager and namespace support, run `./local demo --service --isolate-checks` and inspect the resulting job with `./local status JOB_ID --events`. This offline exercise uses no provider. A successful launch acknowledges admission. Confirm the final state is PASSED and review the report.

## Development build 0.2.0.dev4 · December 22, 2026

All 71 tests passed in 47.3 seconds. Eight queue tests covered FIFO order, limits, submission during execution, cancellation, stopping an active batch, crash recovery, route and revision pinning, report escaping, service arguments and provider deferral. A local substitute exercised OpenCode calls and HTTP 429 handling. No API key or real inference was needed.

Three additional offline CLI submissions completed successfully. The first detached process disappeared when the command session ended. Its execution lock was free and both unfinished attempts were still recorded. Reconciliation marked one job interrupted and left the next submission waiting. Explicit resume finished the first job within its two-attempt budget. A second background batch completed the remaining two jobs in order with the command session kept open. Use foreground mode in short-lived execution environments.

All three combined patches had the same SHA-256 digest. Each passed Git's applicability check against its original clean revision and all three arithmetic tests after application in a separate disposable clone. The refreshed queue report linked to all three job reports and showed zero waiting jobs. Real managed execution, Bubblewrap isolation and live OpenRouter inference remain unverified in this environment.

## Development build 0.2.0.dev5 · December 22, 2026

All 77 Python tests passed with the dashboard dependencies installed. The six new tests cover host, origin and authorization checks, rejection of arbitrary command input, idempotency, cancellation, incremental events, provider controls, background dispatch, patch limits, symlink rejection and export escaping. The API tests use in-process ASGI requests. One test runs an actual detached offline supervisor and checks its result while a second demo stays queued.

The Angular 22.1.6 application compiled with strict template checking. A clean offline install from the package lock and a repeat build succeeded on Linux x86-64. The generated snapshot contained 11 offline demos. An additional local test harness ran the compiled JavaScript against a simulated DOM, exercised search, selection, timeline, events and patch viewing, then connected the client to FastAPI via an in-process transport and pipes. It submitted and cancelled a job, submitted a second demo, ran it and retrieved its patch and events.

The session denied TCP socket creation. The dashboard CLI reported the error and offered offline export. Playwright attempted to launch the installed Chromium binary, which terminated during sandbox initialization with an “Operation not permitted” error from shutdown. Screen layout, real browser interaction and end-to-end loopback HTTP remain unverified.

Reproduce from a built checkout with the dashboard dependencies installed.

```bash
.venv/bin/python -m unittest discover -s tests -v
(cd dashboard && npm run build && npm test)
```

The browser smoke test uses a disposable state folder. It needs a compatible Playwright Chromium installation or an explicit CHROME_BIN executable path. The Python CLI suite also runs without optional dependencies, skipping the HTTP tests in that case.

## Development build 0.2.0.dev6 · December 22, 2026

All 83 tests passed in 52.4 seconds. Six project tests exercised graph ordering, duplicate names, path rejection, command privacy, Git revision changes, altered worker settings, registration replacement, manifest immutability, scoped API authorization and dispatch by ID. A local executable standing in for OpenCode completed the three-task graph. Git accepted the generated patch in an applicability check against the unchanged source. A different waiting job remained queued.

The Angular build succeeded. The compiled application ran in a simulated DOM using an in-process FastAPI bridge. The test selected the final task, checked its two prerequisites and editable target, queued the approved example, started that exact job and inspected its patch and events. A separate demo control flow and an exported demo passed. A fresh arithmetic demo completed all three tasks in five attempts.

This session still denied TCP sockets and writes to the OpenCode profile. OpenRouter DNS failed. The live provider, browser layout and HTTP listener remain unverified. No model request was made for this increment.

## Live checks planned at dev6

1. Confirm a network-enabled session, the intended OpenRouter connection and permission to send the public example.
2. Run `./local doctor --runtime` and check the printed model route and runtime access.
3. With the intended OpenRouter account connected, run `./local smoke --live`. This uses one task and at most one OpenCode invocation. It may make several provider requests. Inspect the result, report and applied diff in a disposable copy if needed.
4. Only after that succeeds, use the public three-task example in README.md to evaluate real concurrency and rate limits. Keep private projects out of the free route.

A passing fixture suite establishes the orchestration behavior for the tested events. It cannot establish that a given provider will send the same events, respect tool calls, stay under quota or complete a long job. Investigate actual events before increasing concurrency or enabling unattended background execution.


## Development build 0.2.0.dev7 · December 22, 2026

The clean baseline at `1ad5531` passed 83 tests. The final Python 3.14.4 run passed **94 tests in 50.475 seconds** including the FastAPI tests. Added coverage includes bounded planner parsing, rejection of injected checks and unsafe targets, planner-to-worker dispatch, persistent usage across retries, legacy coverage, resource admission and authenticated event replay. The Angular build and both real Chromium suites passed.

```bash
./local doctor --runtime
.venv/bin/python -m unittest discover -s tests -v
(cd dashboard && npm run build && npm test && npm run test:connected)
./local usage
```

Runtime checks found writable OpenCode directories, a working listener, DNS resolution and the bundled CLI. The initial browser sandbox could not start inside the restricted workspace. Chromium passed using its own sandbox on the host. A separate Chrome session verified the actual local run history, registration graph, real usage tab and generated arithmetic draft at 1280 and 390 CSS pixels. The connected regression uses a disposable state folder, starts FastAPI, observes a streaming connection, runs an offline demo, inspects results and tests draft import, editing, validation and download. The server stops after each browser test.

### Public live evidence

Only public arithmetic data was used for these provider exercises. All calls used the configured `openrouter/nvidia/nemotron-3.5-super-vl:free` route through OpenCode. Job IDs below refer to local state, excluded from Git.

| Exercise | Evidence |
|---|---|
| Smoke `20261222-195827-c5076d84` | First activity after 3.769 s. Four step starts, four finishes, three tool events and one text event. One 10.18 s attempt produced a two-line addition function. Task and integration checks passed. Independent replay passed the named test and 10,201 integer pairs. This run predates metering. |
| Registered plan `20261222-195936-16d08290` | Two concurrent workers passed in 8.17 and 13.72 s. The dependent worker then passed in 49.03 s. Thirteen metered steps, 56,166 input and 2,274 output tokens. |
| Planner `ef41787a59cb405ba810cbd16fb8f9ae` | One step with 10,377 input and 214 output tokens. The public brief produced independent add and multiply tasks and a dependent total task. The local supervisor attached the named checks. The draft was reviewed before execution. |
| Generated plan `20261222-200208-46549502` | All three tasks passed on first attempts. Two concurrent workers, then the dependent task. Fourteen metered steps, 58,724 input and 2,094 output tokens. Elapsed job time 65.11 s. |
| Managed offline demo `20261222-201004-b03f64aa` | In separate verification state, the host systemd user manager launched a transient unit. The supervisor confirmed cgroup ceilings and required Bubblewrap verification. The job passed in five attempts including both expected retries. |

Both three-task patches changed only the three helper modules. Each passed Git's applicability check against `4bcd501412d2`, all three named arithmetic tests after replay in a disposable clone and 9,261 independent total-function comparisons. Neither changed its original checkout. OpenCode reported zero cost for all metered steps. This does not establish account billing, rate limit behavior under sustained load or a hard token cap. The planner and coding workers retain the OS user's normal access. Bubblewrap covered the verification commands in the managed demo.

## Development build 0.2.0.dev8 · December 23, 2026

All **110 Python tests passed in 60.876 seconds** with dashboard dependencies, LibreOffice Writer and Poppler installed. The strict Angular build and offline and connected Chromium tests passed. Browser coverage includes role-aware manifest import, switching review to a local gate, reassigning a document task and exporting the expected role IDs.

| Check | Observation |
|---|---|
| OpenCode profiles | The bundled CLI confirmed ten primary profiles and their deny rules in a disposable home. The interactive launcher opened OpenCode 2.6.4 in a fresh Git workspace. Typing the command prefix displayed both AIDC slash commands. This terminal check submitted no prompt. |
| Native planning | The tool-disabled planner returned three public arithmetic tasks in one metered step. Both independent workers precede the dependent total task. Offline reimport reproduced the role assignments and checks without another model call. |
| First specialist workflow | A terminated command session left an unfinished attempt. The lock was free and explicit resume of job `20261222-202220-b6c87806` preserved the spent attempt. The run passed its initial checks. Inspection found a missing closing Markdown fence that the reviewer had accepted. The example now checks fence balance and the literal import. |
| Strengthened live run | Job `20261222-202441-78290dce` passed on the first attempt for software, documents and review. Elapsed attempt times were 10.20, 15.18 and 18.97 seconds. OpenCode reported 31,343 input tokens, 850 output tokens and zero cost across eight metered steps. Changes were confined to `add.py` and `USAGE.md`. A separate replay passed the named unit test, the stricter document check and 10,201 integer addition cases. |
| Document delivery | The verified guide rendered locally to DOCX and PDF. Both came back through intake with the expected import, example and result. The PDF was inspected visually. A second delivery from another clean checkout at the pinned revision reproduced the original two files byte for byte. |
| Synthetic AI example | Local stand-ins ran the data, AI, software, document and review profiles with two real local gates. Python checks verified CSV data, predictions, holdout counts and the model card. Failure tests established that a broken gate blocks the next stream and a rejection prevents publication. No live model was used for this example. |

The live tests used only public arithmetic inputs through the existing OpenCode connection. The real planner, software, document and review profiles were exercised with the provider. The remaining profiles were checked for discovery and configuration. No repository was published or global OpenCode profile edited. The tests do not establish safe execution of untrusted plugins, perfect model review, document layout preservation or long-running throughput.

Reproduce the local checks from the checkout root.

```bash
./local doctor --runtime
./local agents --check
.venv/bin/python -m unittest discover -s tests -v
(cd dashboard && npm run build && npm test && npm run test:connected)
```

## Development build 0.3.0.dev1 · December 23, 2026

All **118 Python tests passed in 79.274 seconds** with dashboard dependencies. The Angular build and both Chromium suites passed. Runtime diagnostics succeeded and OpenCode discovered all ten specialist profiles. The browser tests used disposable state. The connected test checked a five-node mission graph at mobile width, followed a queue transition and cancellation, and imported a downloaded worker prompt edit as a second draft. The mission endpoint required authentication and excluded prompts, check arguments, absolute checkout paths and local notes.

| Check | Evidence |
|---|---|
| Live public addition | OpenCode planned one edit to `add.py`. Job `20261223-104143-738d671b` ran the software worker, local gate and a separate reviewer. The reviewer approved the diff. The final named unit test passed. The mission remained `AWAITING_ACCEPTANCE`. |
| Independent replay | In a fresh local clone at the same commit, `git apply --check` and application succeeded. The supplied addition test and every integer pair in the inclusive range −50 through 50 passed, totaling 10,201 pairs. The sample checkout stayed clean. |
| Model usage | The planner reported 2,103 input and 55 output tokens. The worker and reviewer together reported 21,061 input and 1,185 output tokens across eight steps. OpenCode reported zero cost. |
| Failure and approval tests | Local stand-ins triggered an incorrect result, a successful debugger retry, separate role accounting and a review veto. Tests checked stale approvals, checkout drift, job metadata changes, altered patches, delivery before acceptance and offline editor changes to protected policy. Live replanning was simulated to check that structured failures reached the planner and local notes stayed private. |
| Synthetic AI mission | Local OpenCode stand-ins produced the training data, classifier, metrics and Markdown model card. Real Python checks verified all four outputs. The test inspected the document worker's verified inputs, accepted the result and replayed the files for delivery. |

Only the public arithmetic example went through the configured provider for this milestone. Live debugger handoff and live AI experiment execution remain unverified. No private project source was submitted for these checks. Reproduce the local suites with the commands in the previous section.

## Development build 0.3.0.dev2 · December 23, 2026

All **128 Python tests passed in 87.914 seconds** with dashboard dependencies. Runtime diagnostics and discovery of all ten OpenCode profiles passed. The Angular build and offline and connected Chromium tests passed. The connected test checked the role override, recovery indicator, reported cost threshold, job usage progress and mobile layout using a disposable offline configuration.

| Check | Evidence |
|---|---|
| Project memory | Tests verified explicit selection, private-note exclusion, same-path ancestry, unrelated histories, a separate checkout and reviewer isolation. The documented offline two-mission walkthrough produced the selected lesson and policy in the second draft. |
| Routing and admission | Local stand-ins verified four distinct planner, software, debugger and reviewer model arguments. They also verified accounting, policy pinning, one worker, token and cost thresholds, missing costs and rejection of other provider prefixes. |
| Crash recovery | A test killed a disposable supervisor while its worker remained alive. Both batch recovery and manual resume deferred while the child held the lock. After the worker exited, a live-mode batch with a local stand-in reused the original job, counted the interrupted attempt and passed on attempt two. Separate tests covered opt-out, manual stop, profile drift and missing metrics. |
| Live OpenCode smoke | `./local smoke --live` job `20261223-110704-8c514daf` passed on its first attempt in 9.84 seconds of worker and verification time. OpenCode reported 14,322 input and 285 output tokens across three steps, with zero reported cost. The single-file patch implemented `return a + b`. A separate clean clone passed patch application, the named test and 10,201 integer pairs. |

The only live inference for this milestone used the public arithmetic smoke example and existing provider configuration. Distinct model routes and crash recovery were exercised with local stand-ins. Reported costs are advisory. Tests do not establish hard billing limits, recovery of remote requests after a disconnect or behavior across an actual reboot.

## Development build 0.3.0.dev3 · December 23, 2026

All **134 Python tests passed in 94.573 seconds**. The Angular build and three Chromium suites passed. Runtime diagnostics and discovery of all ten OpenCode profiles also passed.

| Check | Evidence |
|---|---|
| Management permissions | HTTP tests rejected other missions, cross-origin requests, duplicate fields, oversized commands, altered checkout state, stale snapshots, unapproved models, increased budgets and attempts to supply executable checks or source paths. An ordinary dashboard session had no mission controls. |
| Browser workflow | Chromium created an offline draft, reassigned a worker, chose a reviewer model and set limits. Dismissing approval left the queue empty. Confirming approval queued one job. The browser started the job, inspected usage and the complete diff, and accepted the result. A second draft used the planner adapter and was rejected. The form and patch review fit a 390-pixel viewport. |
| Execution and recovery | An actual background supervisor ran a temporary OpenCode stand-in in a disposable arithmetic checkout. One API test stopped a running worker, denied stop and resume from a different session and completed the same job on its second attempt. Acceptance checks rejected another job ID, a stale digest and an altered patch. |
| Existing state | Local inspection of `centroid-lab` returned a six-task draft. The three-task `arithmetic-v1` mission still had a verified patch awaiting acceptance. Both retained the pinned checkout and worker settings. |

This milestone used local stand-ins for planner, worker and reviewer calls. No new external inference was requested. The management tests establish local control flow and authorization behavior. They do not measure model quality or provider availability.

```bash
./local doctor --runtime
./local agents --check
.venv/bin/python -m unittest discover -s tests -v
(cd dashboard && npm run build && npm test && npm run test:connected && npm run test:management)
```

## Development build 0.3.0.dev4 · December 23, 2026

All **137 Python tests passed in 199.528 seconds** on the desktop. An earlier sandboxed run had one error during LibreOffice conversion. The full desktop run passed the PDF and DOCX round trip. The Angular build, all three Chromium suites, runtime diagnostics and discovery of ten OpenCode profiles passed.

| Check | Evidence |
|---|---|
| Revision integrity | API tests rejected cycles, edited file lists, check commands, role changes, mismatched jobs and stale sessions. A failed edit preserved the previous draft. A valid dependency change rebuilt the final verification prerequisites. |
| Replanning | Tests blocked planner calls for a draft and queued job. Replanning after rejection or cancellation produced an unqueued draft. The recorded planner input contained the previous state and excluded the private rejection explanation. |
| Browser review | Chromium exercised rejection, replanning, manual editing and comparison of revision 3 with revisions 2 and 1. The comparison fit a 390-pixel viewport. Reviewing the latest draft showed its changes with approval disabled until acknowledgement. |
| Saved missions | Separate Chromium sessions blocked non-GET and external requests. The six-task `centroid-lab` draft exposed four editable workers. The three-task `arithmetic-v1` review displayed the verified addition patch. Both remained at revision 1. |

The managed workflow used local OpenCode stand-ins. This build made no new external inference requests. The earlier live arithmetic smoke result is recorded under 0.3.0.dev2.

## Development build 0.3.0.dev5 · December 23, 2026

All **146 Python tests passed in 225.216 seconds** on the desktop with no skips. The Angular build and all three Chromium suites passed. Runtime diagnostics confirmed the configured OpenCode CLI, writable storage, loopback and OpenRouter DNS. Both ordinary and network-isolated agent discovery verified all ten profiles.

| Check | Evidence |
|---|---|
| Ordered scheduling | The CLI test selected two jobs in reverse submission order. Stale and duplicate selections failed before launch. The service command preserved both selections. The API rejected mixed-authority batches and allowed a separately authorized recovery while leaving an unapproved recovery untouched. |
| Daily admission | A local planner and worker each reported 130 tokens and $0.01. At the $0.02 threshold, the local gate passed, the reviewer remained at zero attempts, another job stayed queued and further planning was blocked. Raising the disposable limit let review finish without repeating edits. Tests covered missing cost, interrupted attempts, UTC rollover and invalid settings. |
| Worker isolation | The installed CLI found ten profiles without network or credentials. A local OpenCode substitute ran planning, editing and review in real Bubblewrap namespaces. It verified a private home, hidden host files and a read-only synthetic auth file. Verification used separate isolated checks. Review remained isolated after interruption and removal of the profile requirement. An unavailable namespace left a waiting job unclaimed. |
| Chromium | The Operations panel displayed workload and two daily thresholds. Dismissing confirmation left three jobs queued. Confirming two ordered selections left the unrelated mission queued and showed 1,040 reported tokens. Existing offline, connected and revision workflows passed. |
| Existing state | Read-only Chromium checks opened both saved missions together with external and non-GET requests blocked. Operations displayed four model routes at desktop and 390-pixel widths. The six-task classifier draft and three-task arithmetic result remained at revision 1. |

The full suite ran outside the command sandbox because that sandbox blocks Bubblewrap and LibreOffice. The namespace integration test skips on machines without namespace support. No new external inference was requested. Live provider authentication inside an isolated worker remains unverified. The public arithmetic smoke evidence is recorded under 0.3.0.dev2.

```bash
./local doctor --runtime
./local agents --check
./local agents --isolated
.venv/bin/python -m unittest discover -s tests -v
(cd dashboard && npm run build && npm run test:management && npm test && npm run test:connected)
```

## Development build 0.3.0.dev6 · December 24, 2026

All **157 Python tests passed in 123.659 seconds** on the desktop with no skips. The Angular build and all three Chromium suites passed. Runtime diagnostics and discovery of all ten OpenCode profiles passed in ordinary and network-isolated modes.

| Check | Evidence |
|---|---|
| Priority and holds | A bounded portfolio pass selected the higher priority mission first. Empty passes left unrelated queued jobs untouched. Future times and pauses blocked direct dispatch, ordinary batches and explicit picks. |
| Recurring projects | The CLI tests checked the run limit, missed intervals, duplicate series, failed runs, changed checkouts, replacement registrations, budget holds and a simulated crash between reservation and publication. A missing reserved job remained blocked. |
| Foreground watch | A separate real-time run used a disposable arithmetic registration with a one-minute interval, two authorized runs and a ten-second poll. Verified addition patches appeared after approximately 1 and 61 seconds. Another poll created no third job. The supervisor lock was available between passes. |
| Dashboard | Chromium scheduled, paused, edited and resumed an approved mission. It reached a result review from the decision list and saved, paused and resumed a four-run weekly project schedule. The server shut down with a queued event stream open and reopened on the same port. The same browser tab picked up the new authorization. |
| Saved state | A Chromium session blocking external requests and all non-GET traffic found two decisions and zero schedules. The six-task classifier draft and three-task arithmetic result opened with decision controls disabled pending acknowledgement. The verified patch contained the public addition change. There was no horizontal overflow at 390 pixels. |

The supervised execution tests used local OpenCode stand-ins. No external inference was requested. No watch process or recurring series was left running. These checks cover local scheduling and session behavior. Long-duration operation across suspend and reboot remains untested.

```bash
./local doctor --runtime
./local agents --check
./local agents --isolated
./local portfolio list
.venv/bin/python -m unittest discover -s tests -v
(cd dashboard && npm run build && npm run test:management && npm test && npm run test:connected)
```

## Development build 0.3.0.dev7 · December 24, 2026

| Area | Observed result |
|---|---|
| Runtime | The installed CLI passed compatibility checks. Loopback and OpenRouter DNS probes passed. OpenCode discovered ten profiles in a disposable home and in offline Bubblewrap. |
| Python | All 162 tests passed in 123.588 seconds. The five new tests cover workspace authorization, persistence, offline and generated plans, document intake, malformed inputs, fixed checks, accepted delivery and patch tampering. |
| Workspace | Chromium created a project from two files and a separate empty project. It previewed markup as literal text, selected a debugger and a review model, set usage thresholds, reviewed the plan, cancelled an approval and then approved and dispatched the job. The accepted ZIP contained the expected addition implementation. The input snapshot stayed unchanged. |
| Planning | Dismissing the live planner dialog made no call. A confirmed call reached a local stand-in. The planner input excluded the private fixture text and unassigned input name. The API refused invalid targets, roles, routes and command fields before planning. |
| Dashboard | The Angular build and all four browser suites passed. Workspace checks covered a 390-pixel viewport, draft and accepted mission navigation, and the downloaded file contents. Existing suites exercised offline export, graph editing, event streaming, scoped execution, revision comparison, batch scheduling and session restart. |
| Local state | The classifier mission stayed at draft revision 1. The public arithmetic mission stayed at revision 1 awaiting acceptance. No schedules were added. |

These workspace tests used local OpenCode stand-ins with real Git, supervisor processes and Bubblewrap checks. No external inference was requested for this build. Built-in format checks do not test runtime behavior. The previous public live arithmetic smoke is recorded under 0.3.0.dev2.

```bash
./local doctor --runtime
./local agents --check
./local agents --isolated
.venv/bin/python -m unittest discover -s tests -v
(cd dashboard && npm run build && npm run test:workspace && npm run test:management && npm test && npm run test:connected)
```

## Development build 0.4.0.dev1 · December 24, 2026

| Area | Observed result |
|---|---|
| Regression | All 168 Python tests passed in 138.357 seconds. The Angular build and all four Chromium suites passed. |
| Functional verification | A fixture wrote valid Python that subtracted the inputs. Two of three tests failed. The supervisor assigned the retry to the debugger. Its addition implementation passed all three cases during retry, combined gate, review and final integration. Chromium displayed the failed attempt and subsequent passes. |
| Test isolation | Read-only Bubblewrap prevented a write to the candidate. Missing isolation, early exit, zero tests, skipped tests and a raising module failed verification. Raw fixture output stayed out of the stored check record and retry feedback. A revision retained its trusted check. |
| Folder intake | Chromium selected two nested files across a path filter. An unselected document and a hidden file stayed outside the Git snapshot. API tests covered traversal, conflicting file and directory names, case conflicts, nested suite execution, ZIP paths and project continuation. |
| Follow-up | A fresh project retained the original base as its Git parent, the accepted output, untouched inputs and a link to the accepted mission. It had no remote or inherited jobs. The API rejected duplicate destinations, stale identities, unaccepted results and altered patches. A new draft used the new base. |
| Existing state | The public arithmetic mission remained at revision 1 awaiting acceptance. The classifier mission stayed at draft revision 1. No schedules were created. |

These tests used disposable repositories, real Git, Chromium, Bubblewrap and local OpenCode stand-ins. They did not contact external model providers. Functional checks establish only what the selected tests assert. The runner uses Python's standard library. General dependency installation and arbitrary browser command submission are outside this preset.

```bash
.venv/bin/python -m unittest discover -s tests -v
(cd dashboard && npm run build && npm run test:workspace && npm run test:management && npm test && npm run test:connected)
```

## Development build 0.4.0.dev2 · December 24, 2026

| Area | Observed result |
|---|---|
| Python | All 173 tests passed in two groups of 82 and 91. A combined rerun had been terminated during queue testing. A discovery comparison confirmed complete coverage without overlap, and the affected queue test passed. |
| Workflow library | The API built all five offline graphs with the expected roles, dependencies, isolated checks, combined gate and reviewer. Creating a draft left its job unset. A plain session could not read workflow details. |
| Versioning | The tests saved two revisions, retrieved the first in a new session, reused it against another Git base and confirmed that the second revision left an existing mission unchanged. Invalid paths, cyclic or unknown prerequisites, unapproved routes, missing suites, stale writes and custom check commands were rejected. |
| Team handoffs | The software workflow completed four editing tasks, a combined gate and an independent review with local stand-ins. Implementation saw the design. QA and documentation each saw the implementation in separate worktrees. The accepted ZIP contained all four outputs and the patch. A separate Bubblewrap replay ran the delivered fixture test successfully. |
| Dashboard | The Angular build and all four Chromium suites passed. The browser exercised a local recommendation, output removal, dependency renumbering, custom workflow revisions, cancelled replacement, reuse in another project and review of the expanded objective. The destination's stricter token threshold survived application. The preview fit a 390-pixel viewport. |
| State | The public arithmetic mission remained at revision 1 awaiting acceptance. The classifier experiment remained a draft. No schedules were added. |

These checks used temporary projects and local OpenCode stand-ins. The software team test demonstrates local coordination and delivery. The built-in checks compile generated tests. Only the separate trusted fixture replay executed the delivered test. No external model request was made for this milestone.

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_[a-m]*.py' -v
.venv/bin/python -m unittest discover -s tests -p 'test_[n-z]*.py' -v
(cd dashboard && npm run build && npm run test:workspace && npm run test:management && npm test && npm run test:connected)
```

## Development build 0.4.0.dev3 · December 24, 2026

All **183 Python tests** passed in two discovery groups of 90 and 93. The Angular build and all **five Chromium suites** passed. The experiment suite ran in both CPU-only and GPU-enabled configurations. The browser tests use disposable state, local fixtures and a sandboxed Chromium installation. Experiment download verification uses the system `unzip` command.

| Check | Observation |
|---|---|
| Data and fitting | Tests covered grouped stratification, repeatability, class coverage, invalid or nonfinite values, constant features, multiclass inputs and overlap. Changing holdout examples changed scores while leaving fitted parameters identical. |
| Supervisor | Tests rejected invalid options, stale snapshots, changed split hashes, duplicate IDs, concurrent supervisor access, missing GPU capacity and mismatched CPU and accelerator predictions. Ordinary sessions could not access the workspace experiment routes. |
| History and evidence | A second session read the original measurements. ZIP contents and SHA-256 checksums matched. A modified database report blocked export. The CLI refused to overwrite an existing ZIP. |
| Browser | Chromium exercised validation failure and recovery, changing the Gaussian variance floor, retaining it after revalidation, matching two runs and excluding a third split, persisted history, ZIP download and a 390-pixel viewport. JavaScript independently scored the public holdout from the downloaded JSON parameters and reproduced both candidate confusion matrices. |
| Hardware | On the GeForce GTX 960M, the CLI produced identical CPU and OpenCL profiles and scores. The worker checked every GPU prediction against the CPU. Training used one CPU in both modes. |

The public fixture used four training rows and four held-out rows. The majority baseline scored 2/4 with macro F1 of 0.3333. Nearest centroid and Gaussian naive Bayes each scored 4/4 with macro F1 of 1.0000. These known answers verify the evaluation path. The sample is too small to estimate real-world performance or GPU speedup. This phase made no external model calls.

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_[a-m]*.py' -q
.venv/bin/python -m unittest discover -s tests -p 'test_[n-z]*.py' -q
(cd dashboard && npm run build && npm run test:experiments && npm run test:workspace && npm run test:management && npm test && npm run test:connected)
# Optional on supported NVIDIA OpenCL hardware
(cd dashboard && AIDC_TEST_GPU=1 npm run test:experiments)
```

## Development build 0.4.0.dev4 · December 25, 2026

The runtime doctor passed with host loopback and DNS access. **187 Python tests** passed in groups of 90 and 97. The Angular build and all **six Chromium suites** passed. The new browser suite used an offline OpenCode stand-in in a private temporary project. Real model calls were verified separately through the same workspace backend.

### Live public arithmetic development

Both runs used the configured `openrouter/nvidia/nemotron-3.5-super-vl:free` route through OpenCode in disposable state. No private repository or user dataset was supplied. Job IDs identify the verification runs in that temporary state.

| Stage | Observed result |
|---|---|
| New project · `20261225-122533-ac08c697` | Starting from an empty snapshot, the planner proposed add.py and a software worker. The implementation, isolated checks and independent review passed. After patch inspection and acceptance, the preview passed four valid and four invalid CLI cases. |
| Follow-up · `20261225-123342-2ad7393d` | A verified copy retained the first delivery. The initial follow-up planner attempt hit the disposable profile’s 75-second idle timeout with no draft. A retry with a 170-second idle limit proposed a software task and dependent QA task. Both workers, combined checks and independent review passed on their first attempts. |
| Execution evidence | After review and acceptance, all eleven generated unittest cases passed in the isolated preview. Fourteen separate invocations checked addition, subtraction, signed numbers, zero, invalid flags, nonnumeric inputs and argument counts. The two exported files in [examples/development](examples/development/) also passed local unittest discovery. |

The initial job checks compiled Python. The separate post-acceptance runs above exercised behavior. The example verifies this small standard-library application. Web servers and dependency installation were outside the test.

### Regression coverage

- The workspace rejects stale turns, unknown roles, unsafe paths, model-supplied commands, protected test edits and incompatible model settings. Clarification creates no mission. A second session restored the conversation and draft.
- The Python preview rejected unaccepted, tampered and mismatched deliveries. Isolated checks verified literal arguments, read-only files, a private network namespace, no inherited test marker, no Git metadata, and failure on an empty test suite or unavailable sandbox.
- Chromium exercised cancelled planning, automatic project creation, clarification, proposed dependencies, restored history, approval, execution, patch acceptance, Python output, test counts, follow-up context, a separate local source edit and a 390-pixel viewport. Existing workspace, experiments, management, offline and connected suites passed.

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_[a-m]*.py' -q
.venv/bin/python -m unittest discover -s tests -p 'test_[n-z]*.py' -q
(cd dashboard && npm run build && npm run test:development && npm run test:workspace && npm run test:experiments && npm run test:management && npm test && npm run test:connected)
python3 -m unittest discover -s examples/development -v
```

## Development build 0.4.0.dev5 · December 25, 2026

All 192 Python tests passed in two discovery groups (91 and 101). The dashboard built successfully and all six Chromium suites passed using the commands above. After updating the planning instructions, the two guided development tests and the development browser suite passed again. Install the optional packages in [the runtime setup](README.md#run-an-accepted-application) and dashboard dependencies for full coverage.

- SQLite data persisted across package invocations. Failed commands and invalid outputs left earlier data intact. The browser downloaded a separate data archive.
- Pytest returned distinct results for passing, failing and empty files. FastAPI handled an in-process JSON request. Validation rejected remote URLs and malformed runtime data.
- Strict Angular compilation rejected invalid TypeScript. Chromium extracted a generated ZIP, opened the offline application and checked a button interaction.
- An independent local check of generated Python outputs exercised a multi-command SQLite workflow with synthetic data. Generated tests passed while additional scenarios found untested behavior. Runtime runs and independent experiments do not grant acceptance or change the job verdict.

## Development build 0.4.0.dev6 · December 28, 2026

The runtime doctor passed, all 200 Python tests passed, and the dashboard built and passed six Chromium suites. The tests used local OpenCode stand-ins. No external inference was used for this phase.

- The API exercised a broken implementation, a failing imported suite, a scoped debug attempt, a passing rerun and independent review. An impossible assertion exhausted the attempt budget without producing a result patch.
- Tests covered ambiguous ownership, budget persistence after interruption, rejected example fields, literal arguments, truncated output, skipped and empty suites, missing test completion and collection failures.
- Chromium inspected approved examples, caught a SQLite aggregation defect on the second invocation, verified the corrected total after an isolated rerun, checked the generated suite and reviewed the replacement patch. Accepted runtime data started empty.
- A separate offline replay of a generated application passed its original 17 tests and failed three additional regressions. The corrected copy passed the revised 17 tests and the three regressions. The replay used disposable files and synthetic inputs. It did not change any mission state.

Run after installing the dashboard and optional Python runtime dependencies.

```bash
./local doctor --runtime
.venv/bin/python -m unittest discover -s tests -q
(cd dashboard && npm run build && npm run test:development && npm run test:workspace && npm run test:experiments && npm run test:management && npm test && npm run test:connected)
```

## Development build 0.4.0.dev7 · December 28, 2026

All 203 Python tests passed in two discovery groups (99 and 104). The Angular dashboard built and all six Chromium suites passed. Model interactions used local OpenCode stand-ins.

- Two independent Python implementations failed separate suites. Two scoped debugger attempts repaired the candidates, then both suites passed on the next gate attempt. An exhausted or ineligible owner prevented partial reopening.
- The FastAPI runner persisted synthetic SQLite data across fresh application instances and checked HTTP 400, HTTP 200 and exact JSON values. A mismatched response blocked later dependent requests. Validation rejected remote URLs, unsupported methods, unassigned files and invalid JSON values.
- The development browser suite caught a CLI persistence error, an incorrect API response and a TypeScript compiler error in a single mission. Three debugger attempts repaired three separate files before one shared verification rerun and independent review.
- Chromium exercised an Angular button, forwarded its request to the isolated FastAPI preview through a test-only bridge, and rendered the result. The ordinary offline ZIP was tested separately. The automated gate compiles Angular and tests FastAPI independently. Nested Chromium sandbox startup failed on the test host, so generated applications do not run in a browser during the gate.

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_[a-m]*.py' -q
.venv/bin/python -m unittest discover -s tests -p 'test_[n-z]*.py' -q
(cd dashboard && npm run build && npm run test:development && npm run test:workspace && npm run test:experiments && npm run test:management && npm test && npm run test:connected)
```

## Development build 0.4.0.dev8 · December 28, 2026

The runtime doctor, all 207 Python tests (99 and 108 in the two groups above), the dashboard build and all six Chromium suites passed. Browser tests used disposable local projects and an OpenCode stand-in. No external inference was used.

- The new production preview replaced the test-only bridge. Chromium confirmed cancellation, sandbox isolation from the parent document, an Angular button calling FastAPI, SQLite data shared with the CLI, switching tables, a 390-pixel viewport and stopping the frame.
- A draft change request carried over to a fresh workspace. A second approval, execution and acceptance exercised a changed CLI with the previous frontend and backend. The inherited application launched with empty saved data and made a fresh request.
- Runtime tests verified persistence, HTTP failure rollback, bounded responses, stale job and data version rejection, and SQLite inspection including a quoted column name, pagination, binary values, nulls, invalid tables and pending journals.
- An offline replay of a previously accepted SQLite CLI stored one synthetic transaction. The new inspector returned the expected values across a six-column table. No existing runtime files or approval states changed.

## Development build 0.4.0.dev9 · December 29, 2026

The runtime doctor, both Python groups (99 and 108 tests), the Angular build and all six Chromium suites passed. These checks used temporary projects and a local OpenCode stand-in. No external inference was used.

- Workspace API tests covered denied access outside workspace mode, unaccepted results, stale revisions and jobs, invalid indices and tampered patches. They compared generated and inherited file contents and checked that a local edit preserved the accepted commit as its Git parent.
- Chromium followed a running specialist back to the run monitor, switched between original and accepted sources, searched inside a collapsed directory and opened an inherited Angular file. The application view ran the accepted CLI with a subtraction example. The suite also exercised Angular, FastAPI, SQLite and a 390-pixel viewport.
- A local document edit kept the generated Python implementation and left the original input unchanged. A separate follow-up carried a file path and draft request into the new project without invoking the planner. Repeated runs exposed source switching and draft initialization timing issues. The explorer now waits for source verification and the new project displays the draft while loading conversation history.

## Development build 0.4.0.dev10 · December 29, 2026

The runtime doctor, 210 Python tests (99 and 111 across the two discovery groups), Angular build and all six Chromium suites passed. Tests used disposable local projects and an OpenCode stand-in. No provider request was made for this phase.

- The editor tests compared the reviewed patch with the saved Git commit, verified that the original was unchanged and rejected invalid edits, path conflicts, duplicate files, stale bases and unsupported test targets.
- Isolated pytest checks ran against unsaved source and a new nested test file without Git history. A failing assertion passed after the implementation changed. The temporary review created no persistent project.
- Chromium highlighted the agents’ verified patch and a local two-file diff, including literal HTML text. The local suite showed two failing tests, cleared the result on edit and then passed all three tests. The browser saved the code and new document together and reopened both.
- Chromium cancelled a sharing confirmation before any planner invocation, then confirmed a question with one selected document. API tests checked that the stand-in received only the approved attachment and that discussion replies could not create missions. The tests also rejected stale, oversized and unapproved requests.

## Development build 0.4.0.dev11 · December 29, 2026

The runtime doctor, Angular build, 216 Python tests (100 and 116 across the two discovery groups) and all six Chromium suites passed. Tests used disposable local projects, real isolated verification tools and an OpenCode stand-in. No provider inference was used during this phase.

- The Chromium development workflow preserved loop settings across a clarification, reviewed the plan, ran a job and paused on failed CLI, FastAPI and Angular checks. The review identified three files. Dismissing the approval dialog kept the job paused. Approval and explicit resume led to repairs, fresh checks, independent review and human acceptance. The follow-up application also passed.
- A restarted API session recovered a pending round. The tests rejected read-only execution, premature resume, stale job and revision references, the wrong attempt and duplicate decisions. Waiting for approval consumed no active time. Cancelling preserved the original files.
- Automatic mode repaired two implementations in one round. Zero rounds prevented debugger dispatch. A spent cost threshold stopped the job before a repair decision. Invalid operator settings failed before planning.
- A sleeping worker with most of its active time already consumed was stopped at the remaining deadline. The run failed without publishing a patch or modifying the source checkout.

## Development build 0.4.0.dev12 · December 29, 2026

The runtime doctor, Angular build, 219 Python tests (100 and 119 across the two discovery groups) and all six Chromium suites passed. Verification used disposable projects, an OpenCode stand-in and real local verification tools. No external model requests were made for this phase.

- Chromium drafted a note from a reply, saved notes, ranked matches, searched, checked the mobile layout and cancelled sharing before a planner call. Two multibyte notes exceeded the byte budget. Clearing the selection re-enabled submission.
- Reloading the dashboard preserved saved notes. Editing a convention after planning left the original version visible at mission review. The accepted follow-up inherited the updated convention with sharing off. Its next planner request omitted project notes. The browser also drafted a note from implementation history and deleted a copied issue.
- API tests rejected stale, cross-project, duplicate, forged, unapproved and oversized selections before planning. A worker handoff contained the reviewed version after the source note changed. General job and mission summaries omitted the note text.
- A separate in-memory SQLite check filled a project to 64 notes and verified rejection of the next insert. A chain of 15 copies retained independent note identities and showed only the 12 most recent changes.

## Development build 0.4.0.dev13 · December 30, 2026

The runtime doctor, Angular build, 222 Python tests (100 and 122 across the two discovery groups) and all six Chromium suites passed. The installed OpenCode CLI verified all ten profiles with `./local agents --isolated` in offline Bubblewrap. Execution tests used disposable projects and an OpenCode stand-in. No provider inference was used.

- A test with two available worker slots required the software and data workers to start concurrently. The longer data-to-AI chain started first. A missing edit triggered a debugger retry. The AI worker received the verified dataset and the actual debugger assignment, while an unrelated software change remained outside its worktree.
- API tests preserved explicit edges, avoided a dependency cycle, protected QA ownership and rejected stale revisions, invalid roles and conflicting worker limits. A revised assignment survived a fresh API session and replanning. Requests without team coordination retained their previous behavior.
- Chromium carried a two-worker limit through a clarification. The team review showed an inferred prerequisite for a Python test. The browser revised the API specialist, approved the new draft, exercised checkpoint repairs, accepted the result and completed a follow-up with team coordination disabled. The suite also checked the mobile layout.

## Development build 0.4.0.dev14 · December 30, 2026

The runtime doctor, isolated OpenCode profile check, Angular build, 227 Python tests (100 and 127 across the discovery groups) and all seven Chromium suites passed. The new browser workflow runs with `cd dashboard && npm run test:roadmap`. Disposable projects and a local OpenCode stand-in exercised the planning and execution paths without external model requests.

- Chromium cancelled a roadmap proposal before any model invocation. The confirmed call received only the goal. The browser added, reordered and removed items, saved the list, reopened the workspace and confirmed the saved order.
- The first accepted mission paused at a milestone boundary. Manual continuation created a project with the accepted Python implementation. A second mission used that implementation to write documentation. Automatic preparation preserved both files and recorded two accepted items. Neither transition invoked the planner.
- API tests rejected stale versions, forged items, changed requests and early or duplicate progression. A clarification kept the item available. A rejected mission could be unlinked without counting as completed.
- Automatic preparation within a milestone preserved future requests locally. A simulated filesystem failure after acceptance rolled back progression and a manual retry succeeded.

## Development build 0.4.0.dev15 · December 30, 2026

The runtime doctor, Angular build, 237 Python tests (100 and 137 across the two discovery groups), all seven Chromium suites and isolated discovery of ten OpenCode profiles passed. Supervised execution used disposable projects, a local OpenCode stand-in and real local verification tools. No external model requests were made.

- Chromium checked the default human acceptance setting, disabled start button, milestone boundary and confirmation dialog. Dismissing the dialog left the planner input unchanged. The authorized two-item run completed without further operator actions. The next milestone stayed pending. Reopening the dashboard recovered the run summary and links to accepted work.
- Two missions used six metered calls with 780 combined input and output tokens and USD 0.06 of simulated cost. The second worker budget excluded both planners and the first job. Separate tests exhausted the cost threshold during planning and the token threshold before the reviewer could start.
- An isolated pytest failure led to a debugger repair, successful rerun and independent review. The extra call counted toward the shared budget. Reviewer rejection blocked acceptance and subsequent planning. Human review mode left a passing patch awaiting acceptance.
- API tests rejected changed or reordered requests, stale snapshots, invalid policies, duplicate starts, cross-milestone authorization and unapproved sharing. Missing usage, a planner question and deadline expiry halted the run. A stop request interrupted a sleeping worker. An abandoned record appeared as interrupted without making a model request.

## Development build 0.4.0.dev16 · December 30, 2026

All 241 Python tests passed across groups of 100, 56 and 85. The runtime doctor, ten isolated OpenCode profiles, the Angular build and all seven Chromium suites passed. Tests used disposable snapshots and a local OpenCode stand-in. Real application validation and live inference remain deferred.

- The workspace map identified Python classes and async methods, relative imports, cycles, indirect tests, TypeScript interfaces, re-exports and JavaScript methods. Markdown fences, CSV quoting and JSON keys were checked with synthetic private markers in excluded text. Unsupported, malformed and oversized files had no shareable outline.
- API tests rejected access outside workspace mode, dirty snapshots, duplicate paths, mismatched digests, extra client text, invalid consent and excess UTF-8 bytes. A selected import added the expected prerequisite to the coordinated plan. A subsequent request omitted the outlines.
- Chromium searched for a method, followed an import to its related test, opened the file and checked the layout at 390 pixels. Dismissing confirmation preserved the previous planner input. Confirming sent exactly the displayed outline with no full-file attachment. Sending and switching request modes cleared the selection.
- A parallel dispatch test originally set the two-worker capacity in the API process while launching a separate supervisor that could admit only one worker. The test now uses the approved queued job and runs the supervisor in the same process as the capacity fixture. Both workers must overlap and the AI worker must receive the debugger's verified output. Production resource admission is unchanged.

## Development build 0.4.0.dev17 · December 30, 2026

All 244 Python tests passed across groups of 100 and 144. The Angular build, all seven Chromium suites, the runtime doctor and ten isolated OpenCode profiles passed. Verification used disposable projects and the local OpenCode stand-in. Real application testing and provider inference remain deferred.

- Workspace tests checked access restrictions, latest-revision binding and a clean Git base. The report excluded source markers, planner instructions and unrelated tests. Repeated analysis left the mission unchanged. Dirty snapshots and superseded revisions were rejected.
- The analyzer traced a three-step import path to an unscheduled regression suite, distinguished a scheduled unittest from a pytest name match, linked CLI and API examples to their entry points and flagged a build-only Angular target. Tests also covered missing, transitive and cyclic prerequisites.
- Chromium checked the local report on a manual draft, including a 390-pixel viewport. Closing the prerequisite preview left the suggestion available. Saving the second revision changed the task order, removed the suggestion and required a fresh approval. The planner input stayed unchanged.

## Development build 0.4.0.dev18 · December 30, 2026

All 249 Python tests passed across discovery groups of 103 and 146. The Angular build and all seven Chromium suites passed. Verification used disposable local projects and an OpenCode stand-in. The runtime doctor and ten isolated OpenCode profiles passed. Real application tests and live provider inference remain deferred.

- Schedule tests compared the normal and coordinated dispatch orders, parallel edits and a proposed prerequisite. They checked the saved specification for unintended mutations and simulated low disk space. The forecast endpoint rejected ordinary dashboard sessions, stale revisions, dirty snapshots and queued jobs.
- A follow-up project inherited two matching synthetic measurements from an accepted parent, yielding a first-pass estimate of 260 tokens and USD 0.02. A separate project with the same files had no estimate. Unit tests checked exact role and model matching, medians, missing costs, zero costs, job thresholds and incomplete daily usage.
- Chromium compared one and two workers and the suggested order, inspected daily limits, dismissed an unsaved instruction preview and saved selected guidance on a later revision. It verified that prerequisites and the trusted suite stayed in place, approval remained a separate step, the planner input was unchanged and a 390-pixel viewport had no horizontal page overflow.

## Development build 0.4.0.dev19 · December 30, 2026

All 258 Python tests passed across discovery groups of 103 and 155. The Angular build, seven Chromium suites, runtime doctor and ten isolated OpenCode profiles passed.

### Project exercises

The [two starter repairs](examples/quality/) used scripted planner and worker responses. Each went through workspace import, draft review, baseline capture, approval, supervisor dispatch, offline pytest checks, result acceptance and ZIP retrieval. The original source stayed unchanged. Additional tests ran on the extracted implementation in a separate offline runtime.

| Exercise | Initial tests | After edits | Additional checks |
|---|---|---|---|
| Temperature conversion | 3/4 | 4/4 | 8/8 round trips |
| Nearest-centroid prediction | 3/4 | 4/4 | 4/4 covering empty groups, negatives, means and input preservation |
| [Previously generated calculator](examples/development/) | 11/11 | 9/11 with a deliberate fault, 11/11 restored | 14/14 independent CLI invocations on the original |

The calculator exercise replayed an earlier OpenCode delivery. Replacing subtraction with addition in a disposable copy flagged exactly two regressions. The independent invocations covered large signed integers, zero, invalid flags, argument counts and nonnumeric input.

### Live Nemotron attempts

Only synthetic development requests and file inventories were used for live planning. The configured free OpenRouter Nemotron route returned HTTP 403. OpenCode's free Nemotron Super VL and Lightning routes reported rate limiting. The planning attempts recorded zero metered steps and no cost data. No live plan or new model-generated patch was produced. No paid model was selected. The offline checks above do not establish live provider availability.

### Regression safeguards

- A repair that fixed one case and broke another left the pass count at one of two. AIDC identified both changes and the debugger restored both tests. A disappearing case blocked review despite every remaining test passing.
- Capturing 100 cases succeeded. A 101-case suite prevented the entire baseline from being saved. Skips, stale sessions and invalid confirmations were rejected. A revised plan needed fresh capture.
- Chromium dismissed the confirmation, ran a baseline, checked the mobile layout and compared the saved count with the final verification history. The local action left the planner input unchanged.
