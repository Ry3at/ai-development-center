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

The local runtime restricts network access. No provider request, package installation, machine-wide service change or external push was performed. The desktop configuration was preserved. The CLI help check exercises only command compatibility. It does not confirm authentication or a working model.

## Remaining live checks

1. Confirm a network-enabled session, the intended OpenRouter connection and permission to send the public example.
2. Run `./local doctor` and check the printed model route.
3. With the intended OpenRouter account connected, run `python3 -m aidc smoke --live`. This uses one task and at most one OpenCode invocation. It may make several provider requests. Inspect the result, report and applied diff in a disposable copy if needed.
4. Only after that succeeds, use the public three-task example in README.md to evaluate real concurrency and rate limits. Keep private projects out of the free route.

A passing fixture suite establishes the orchestration behavior for the tested events. It cannot establish that a given provider will send the same events, respect tool calls, stay under quota or complete a long job. Investigate actual events before increasing concurrency or enabling unattended background execution.
