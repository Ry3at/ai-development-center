# AI Development Center
## Software architecture · laptop edition 0.4.0.dev19

**Decision.** Run the orchestration loop as a local Python process. OpenCode handles model calls and tools. A deterministic supervisor owns scheduling, time limits, acceptance and recovery. Each run produces a reviewable patch against a recorded Git revision.

**Scope.** The local supervisor provides persistent queues, parallel tasks, verification and explicit recovery for one trusted user on Linux. A transient user service, FastAPI control API and Angular dashboard are optional. External integrations remain planned work.

### Why this split matters

A conversation can stop without finishing a task. A model may print a tool call, claim success after writing incorrect code or reach the end of a long session. The supervisor can check a process, a Git diff and a test result independently of what the model says. A larger context window can still be useful within a session. The job survives across sessions through verified changes and explicit dependencies.

The cloud model handles inference. Local resources go to Git, Python, the OpenCode client and the project's tools. A small laptop can use a single worker without changing the job graph. There is no dependency on a continuously running database server, message broker, web server, GPU or separate planning model.

## Current execution path

```text
Trusted user
    │  CLI + manifest + clean Git project
    ▼
Preflight ─────► model/CLI capability check for live runs
    │
    ▼
Supervisor ◄───► SQLite run.db ─────► status and event history
    │                │
    │                └──────────────► verified patches and attempt metadata
    ▼
Ready queue, at most two occupied slots
    ├── worker A ──► fresh OpenCode process ──► scoped diff ──► clean checks
    └── worker B ──► fresh OpenCode process ──► scoped diff ──► clean checks
    │
    ▼
Release dependent tasks only after their inputs pass
    │
    ▼
Rebuild all patches from the pinned base ──► integration checks
    │
    └──► report.html and, on success, result.patch ──► human review
```

| Module | Responsibility | Main invariant |
|---|---|---|
| `aidc/__main__.py` | CLI, preflight, explicit live opt-in, signal handling | A demo cannot silently become a live run. |
| `functional.py` | Construct pinned Python suite commands and summarize test outcomes | Require an isolated read-only checkout, a completion record and a nonempty passing suite. |
| `workflows.py` | Define five team workflows and store versioned local configurations | No projects, jobs or provider permissions are created by saving or reading a template. |
| `forecast.py` | Simulate draft schedules and estimate first-pass usage from accepted attempts | Read-only. No model calls, resource reservations or changes to admission. |
| `impact.py` | Trace dependencies and compare related tests with a workspace plan | Advisory only. Uses the pinned inventory and existing checks. |
| `code_map.py` | Resolve local imports, related tests and approved outlines | Reads pinned Git blobs. Never executes project code. |
| `studio.py` | Store dashboard projects, construct fixed checks, preview inputs and package accepted outputs | No client-selected filesystem roots or executable commands. |
| `management.py` | Scope browser actions to named missions and their session drafts | Inherit the checkout, targets, checks and attempt budget. Bind decisions to the saved revision and job. |
| `background.py` | Start a new Linux session and redirect output to the job log | The worker must pass preflight and acquire the state lock before the launcher acknowledges startup. |
| `diagnostics.py` | Optional runtime checks, error guidance and event summaries | Runtime probes make no model request. Event summaries allow only fixed labels and numeric metrics. |
| `quota.py` | Store provider retry deadlines and check admission | Respect explicit wait times across CLI sessions under the existing state lock. |
| `service.py` | Start a transient user unit and verify resource ceilings | A service request cannot silently run unmanaged. |
| `limits.py` | Combine CPU, RAM and task limits across the cgroup hierarchy | A less restrictive child cannot increase available capacity above its parent. |
| `isolation.py` | Launch supervised model calls and verification in separate Bubblewrap environments | Each requested probe must pass before dispatch and resume. |
| `portfolio.py` | Persist mission schedules and finite project series in SQLite | A due pass uses explicit job IDs and never falls back to the full queue. |
| `operations.py` | Project open jobs, agent workload and daily usage into the dashboard | Only eligible managed missions have selectable job IDs. |
| `config.py` | Linux resource profile, validated settings and executable discovery | The controller leaves OpenCode's own profile intact. |
| `spec.py` | Validate a directed acyclic graph and file ownership, sort it and compute ancestors | Cycles, unknown dependencies and overlapping targets are rejected before launch. |
| `store.py` | Per-job SQLite transactions, state lock and atomic file replacement | Starting an attempt consumes its budget before the worker starts. |
| `agents.py` | Native OpenCode profiles, interactive launcher and command export | No profile changes in the registered source or global settings. |
| `compose.py` | Combine workflow dependencies and approved manifests | Workstreams share a base and downstream roots wait for all required integration gates. |
| `files.py` | Selected-file intake, verified delivery and text conversion | Local operations use new output paths and never dispatch a model. |
| `planner.py` | Produce an optional draft from a goal and target catalog | No model-supplied check commands or automatic worker launch. |
| `usage.py` | Validate numeric step metrics and summarize retained records | Missing invocation telemetry remains distinguishable from measured zero. |
| `engine.py` | Task scheduling, retry policy and verification | Only a verified task can release a dependency. |
| `process.py` | Process groups, stdin, event recognition, output limits, timeout and cleanup | No model text is executed by the supervisor. |
| `workspace.py` | Local shallow snapshot, detached worktrees and scoped patch extraction | The user's checkout stays outside the staging and verification path. |
| `report.py` | Static report from observed job data | Excludes prompts, test output and code. |
| `demo.py` and `fixture.py` | Create a public sample and reproduce failures offline | Demo workers run as actual subprocesses. No inference is simulated as a real provider response. |

## Contracts and state

### Planning and review

`plan BRIEF --live` takes the execution lock, checks admission and starts OpenCode's plan agent with a fresh temporary working directory. Its input contains planning instructions, a user-supplied goal, an allowlist of target names and optional role assignments. A role map selects the tool-disabled aidc-planner profile. Files assigned different roles cannot be grouped together. The local brief maps those targets to executable checks. The supervisor accepts at most 65,536 characters of assistant output, rejects reported tool use and validates a JSON task array. These checks occur after execution. They do not restrict access by OpenCode itself. One proposal may group files, subject to normal task and check limits. AIDC requires complete disjoint ownership and assigns checks from the brief before applying ordinary graph validation.

The proposal is a private manifest, independent of the project registry. The Angular editor loads a local JSON file into tab memory and exports a new file via a browser download. Its graph and validation run locally. Neither the planner nor the browser can change an approved registration. The user reviews prompts, files and command arrays, then explicitly registers or submits a manifest. This review boundary separates plan generation from the existing deterministic worker scheduler.

### Coordination across workstreams

The [team workflow](TEAMS.md) compiles to an ordinary job before approval. AIDC prefixes task IDs with the stream ID. Each root inherits the upstream integration gate IDs. Each gate depends on every leaf of its stream, preserving the original per-stream checks. A final review, if requested, depends on the remaining leaves. The same validator checks the complete graph for cycles, unknown dependencies, target conflicts and size. This keeps one SQLite history, one scheduler and one integration patch per project revision.

For a supervised specialist job, AIDC generates selected OpenCode primary profiles under the disposable scratch parent, outside the Git worktrees. It invokes a fresh process for each assignment. Roles are pinned in the manifest. The installed AIDC code supplies profile definitions and the configured model remains authoritative. Editing specialists have additional deny rules for shell, web search, fetch, question, external directories and subagents. The reviewer works in an empty directory with all tools denied. The prompt contains the prerequisite patches, up to 64 KiB of UTF-8 text. An unsupported diff or rejection stops that review. Malformed replies may retry within budget. A valid approval still needs the task checks to pass. Local gates run only checks. Both kinds store the task outcome without a patch, and downstream trees include only their editing ancestors.

Interactive sessions run in fresh retained Git roots under private state. AIDC supplies OpenCode agent files and two slash commands. The user controls provider calls in those sessions. Imported planner output passes the same schema and target checks as supervised planner output. An interactive review cannot set a job state.

Intake snapshots only selected text files or extracted document text. Delivery reconstructs a passed job in a separate clean tree at the recorded SHA and compares its combined patch with the published result. Only changed regular files inside the declared targets are copied. The renderer escapes text into a constrained HTML document for headless LibreOffice conversion. Office and PDF utilities run as the local user and should receive trusted inputs only.

### Job manifest

The caller supplies a JSON object with `title`, `tasks` and `checks`. Each task has a stable `id`, a standalone `prompt`, a `depends_on` array, an exact `files` list and one or more `checks`. The top-level checks assess the integrated result. The manifest is trusted executable input. AIDC invokes checks directly with argument vectors. A program named in a check can do anything permitted to that user.

Jobs contain 1–32 tasks with an optional role and 1–12 checks per task. Editing tasks own 1–64 paths. Gate and review tasks have an empty file list and at least one prerequisite. IDs are unique. Each target has a single owner, even across dependent tasks. A file cannot also be another target's parent directory. This sidesteps automated conflict resolution. Split features along file boundaries or assign all edits of a shared file to one task. Unrestricted no-change successes remain unsupported.

### Worker contract

A default editing invocation uses the following command. An explicit editing role selects its corresponding aidc-prefixed primary agent in place of build.

```bash
opencode run --standalone --format json --model "$MODEL" --agent build "$PROMPT"
```

The input contains the task, permitted paths and the last short diagnostic if present. The worker starts in a disposable Git worktree. Standard input is closed. No auto-approval or session continuation flag is added. A shell does not parse the prompt. OpenCode still controls its own tools, permissions and provider selection.

The parser accepts newline-delimited objects with a string `type`. It counts events, distinguishes common error and assistant-text shapes, and ignores heartbeat events for the quiet timer. Recognizable tool markers in assistant text trigger a retry. Text emitted by a native tool result is treated separately. Detection is heuristic and can misclassify legitimate examples or miss a new provider shape. A real diff and passing tests remain mandatory. The parser drops oversized record prefixes and saves event counts and kinds instead of full conversations.

For every completed worker invocation, `agent.json` records elapsed time, the first non-heartbeat activity delay when available, event counts, a bounded classification and any recognized retry deadline. The clock starts before process creation. First activity includes startup and can be an error. Heartbeats alone never satisfy the activity requirement. The status reader tolerates older records without timings, missing files and incomplete diagnostics.

### Provider admission

Read-only profile errors, standalone startup failures and recognized network outages stop further dispatch. The exception text stays out of the report. The CLI and HTML renderer use fixed explanations for the stored reason. A check command is evaluated independently, even if its output contains provider error strings.

For a structured rate-limit event the parser examines `headers` and `responseHeaders` on the event, error object and their data objects. It recognizes a positive integer delay or a future date with timezone information. The deadline is recorded in UTC epoch seconds, keyed by the provider prefix in the model route. The longest observed deadline wins. This conservative policy covers all models under that provider in a single AIDC state directory. It does not estimate remaining calls, account balances or token budgets.

Under the supervisor lock, new live submissions check the configured provider and resumed jobs check their original provider. Rejection precedes CLI launch and attempt consumption. Offline demos bypass the check. Expiry permits a new explicit submission. An HTTP 429 without a usable retry header stops the current job without guessing a wait time.

### Persistent records

One SQLite database lives under `jobs/<job-id>/run.db`. Job IDs have a UTC timestamp and random suffix. The core tables and the optional control row belong to one job.

| Record | Key | Persisted fields and purpose |
|---|---|---|
| job | single row | Manifest, mode, source path, pinned SHA, model, attempt limit and current state |
| tasks | task ID | State, consumed attempts, brief feedback and verified binary patch |
| attempts | task ID + ordinal | Start/end timestamps, reason, event count and last observed activity |
| usage | task ID + ordinal | Optional cumulative numeric step snapshot per worker attempt. Older databases acquire the table on their first metered progress update. |
| events | increasing sequence | Timestamp, optional task ID, state and brief reason |
| control | optional single row | Cooperative stop request for the active supervisor |

State transitions and the accompanying event use the same SQLite transaction. A successful editing task stores its patch in that transaction. The filesystem stores check summaries and candidate diffs for inspection. Downstream workers consume the verified database copy. A combined patch is written by temporary file and rename after integration checks. A crash between publication and the last database update may leave an artifact with a nonterminal job state. Treat only a `PASSED` job as publishable.

```text
Job      PENDING → RUNNING → VERIFYING → PASSED
                      │           │
                      ├───────────┴────► FAILED
                      └─ interrupted ──► INTERRUPTED → resume → RUNNING

Task     PENDING → RUNNING → VERIFYING → PASSED
             │         │          │
             │         └────┬─────┘
             │              ├── retry permitted → RETRY → RUNNING
             │              └── fatal or exhausted → FAILED
             └── dependency failure or dispatch stopped → BLOCKED
```

### Durable local queue

A submitted job can start in `QUEUED` before entering the ordinary `PENDING` state. The supervisor stages the SQLite database and all task rows in a private directory on the same volume. A rename publishes the complete job directory in one step. Submission and inspection remain available during an active run. A queue timestamp in metadata distinguishes submissions from direct runs and preserves compatibility with earlier records.

`work` takes the same nonblocking Linux file lock as direct execution, resume and reconciliation. It enumerates waiting records once, ordered by submission wall clock in nanoseconds with job ID as a tie breaker. This local ordering assumes a stable system clock. Inventory reads each job in its own transaction. A concurrent submission may miss the scan and wait for the next batch. Each state directory has a separate lock and queue.

Repeated `--pick` arguments select up to 32 distinct jobs in a specified order. A waiting job uses its ID and an abandoned job uses `recover:ID`. The selection must match the initial inventory under the execution lock. The launcher passes it through to the background or systemd child. An invalid selection fails before that child acknowledges startup. A cancelled job cannot be claimed even after successful selection. No other job replaces it.

1. Check dispatch consent, provider availability, isolation requirements and the saved source revision before claiming. Deferred jobs retain their budgets. A batch has no automatic retry timer.
2. Claim and cancellation both use `BEGIN IMMEDIATE` and check for `QUEUED` again. The winning transaction records either `PENDING` or terminal `CANCELLED`. Cancellation closes the tasks without starting attempts. A managed claim records the service requirement for recovery.
3. Execute one claimed job through the ordinary supervisor. A fatal attempt halts further dispatch for that provider in this batch. Explicit provider retry deadlines also survive restarts. A requested interruption ends the batch. After a crash, reconciliation only marks previously claimed or active jobs interrupted. After reconciliation, recovery requires explicit resume. Opted-in missions can be reclaimed before reconciliation.
4. Keep each SQLite record as the source of truth. The optional local HTML index contains titles, identifiers, model routes, states and progress with relative links to individual reports. Regeneration replaces the index atomically. It scans all job databases, so long-term retention matters for large histories.

## Scheduling and workspace mechanics

1. **Preflight.** Validate the graph, require a clean Git root, record HEAD and check disk space. For live runs, locate OpenCode and verify relevant flags from its help. A compatible CLI does not establish an authenticated provider session.
2. **Freeze the source.** Create a depth-one bare clone of the local HEAD through a local file URL. Compare its revision with the pinned SHA and remove its origin. Git commands disable hooks and ignore global and system Git configuration. Source changes after cloning do not change the snapshot.
3. **Choose ready tasks.** A stable topological ordering breaks ties. Tasks become eligible when every dependency has passed. An asyncio scheduler runs up to the effective number of workers. An occupied slot covers the agent, verification and any short backoff. Git preparation is synchronous and may briefly delay event handling on large repositories.
4. **Build one input.** Create a detached worktree at the base. Apply the transitive closure of verified prerequisite patches once in topological order. Commit prerequisites locally as a private baseline. Independent siblings see only the base and their own ancestors.
5. **Observe one attempt.** Persist its ordinal first. Launch the worker in a new process group. Read both streams concurrently, update activity about every two seconds and apply idle and absolute deadlines. On timeout or cancellation send TERM then KILL to the process group. A detached process that leaves this group can survive.
6. **Extract a candidate.** Reject a changed HEAD, empty diff, disallowed tracked paths, new symlinks, submodules and oversized patches. The 4 MiB limit is on the produced patch, not peak memory. Ignored untracked files never cross the boundary. Save the candidate for diagnosis.
7. **Verify independently.** Dispose of the worker tree. Build a clean worktree from the pinned base, active dependencies and candidate. Run the task's checks sequentially, then discard the check workspace. Store a patch only after every check succeeds.
8. **Integrate.** After all tasks pass, construct a clean worktree with every verified patch exactly once. Capture the combined diff before final checks so that check-generated edits cannot enter the deliverable. A failing integration check vetoes publication. The user reviews and applies a successful patch manually.

### Example with two branches

In the bundled arithmetic job, addition and multiplication have no dependencies. The total task depends on both. The first addition attempt emits raw tool text and exits successfully. Its output is discarded. The first multiplication attempt submits a bad change. Its real unit test fails. Both tasks are attempted again from clean inputs. The total task then imports the verified helpers. The final test suite runs against all three changes. This exercises the same scheduler, Git pipeline, process handling and acceptance rules as live mode.

## Recovery policy

| Observed condition | Current action |
|---|---|
| Inactivity for 300 seconds or a 1,800-second worker deadline | Terminate the process group and retry if budget remains. These clocks use monotonic time. |
| Raw tool text, no events, no diff, nonzero exit or ordinary provider error | Discard the attempt and start a fresh session with a concise failure reason. |
| Failed task check or check timeout | Save the candidate and a bounded diagnostic. Start again from the verified prerequisites if allowed. |
| Recognized rate limit, read-only storage, server startup failure, network outage, authentication or permission problem, missing executable or scope breach | Stop dispatching new work. Already active tasks may finish. Block remaining tasks. |
| Exhausted retry budget | Fail the task, block its descendants and let unaffected branches finish when dispatch is still enabled. |
| Integration check fails | End the job with no approved combined patch. |
| Ctrl+C or SIGTERM | Request cancellation, record interruption and retain verified work. |
| Crash, reboot or terminal loss | State may still read RUNNING. Check for orphan processes, then invoke resume. A surviving lock prevents a second supervisor. |

Resume uses the original revision, graph, model and attempt budget. Worker count and timeouts are re-read from the local profile. Interrupted attempts consume a slot in their retry budget. In-progress edits are discarded. Already verified tasks are reused and integration checks are repeated. The guarantee is bounded re-execution. External side effects cannot be undone. Jobs should be idempotent and avoid deployment, payments, network mutations and production state changes.

## Laptop resource policy

| Condition at job start | Effective limit |
|---|---|
| Below 1 GiB free disk space | Refuse launch |
| At least four effective CPU slots, 11 GiB total memory, 5 GiB available memory, 5 GiB free disk and 128 remaining task slots where constrained | Up to two workers |
| Smaller host or incomplete RAM measurements | One worker |

The profile and current capacity are combined by taking the lower bound. Free space is measured on the job volume. Admission starts from process CPU affinity and Linux `/proc/meminfo`. The current unified cgroup and each visible ancestor constrain the estimate through `cpu.max`, `memory.max`, `memory.current`, `pids.max` and `pids.current`. Unreadable usage under a known cap reduces concurrency to one. The profile does not measure GPU memory, battery or thermal pressure. Managed ceilings cover the whole job. They do not reserve resources for individual workers. Use a single worker when a build is large or a provider limits requests. A shallow clone plus two worktrees, check caches and reports still need disk space. A detached supervisor can survive terminal closure. Laptop suspend pauses useful work.

### Portfolio scheduling

The optional `portfolio.db` stores schedules and job reservations. A mission schedule uses an approved queue job ID as its identity. Each registered project series has a separate random ID and a fingerprint of the full registration, including the registration ID. Replacing a registration with another of the same name invalidates the old schedule. An operator can authorize 1–100 runs with intervals of 1–525600 minutes. The CLI accepts offset-aware timestamps. The browser uses UTC.

The supervisor lock serializes schedule changes and due passes. The runner selects due entries by descending priority, then ascending due time and ID. A pass has a default ceiling of 32 selections. The runner dispatches only selected jobs through the existing queue and returns without dispatch when the selection is empty. The ordinary queue and direct dispatch also check schedule holds before claiming waiting jobs. The optional foreground watch releases the state lock while sleeping, skips busy passes and reloads the profile at the next pass.

The runner checks the registered checkout, usage, cooldown and disk capacity before reserving a new occurrence. A transaction records the job ID and advances the next eligible time from the current pass. Publication follows the commit, so a crash between these steps leaves a visible `MISSING` entry. The scheduler cannot grant duplicate attempts by replaying the reservation. A queued occurrence keeps its ID. Only a passed occurrence permits the next one. Missed intervals generate at most one new job per series per pass. The original CLI controls still govern stop, cancellation, recovery and delivery.

### Dispatch pressure and usage

Each scheduling wave recomputes capacity, bounded by the initial worker count. Active attempts finish even if capacity falls. Low disk or an exhausted optional live job token threshold prevents new attempts and leaves unfinished work interrupted for explicit recovery. The threshold uses reported input plus output across all attempts, including retries. It does not bound a running call or the separate planning invocation. Parallel calls can overshoot.

OpenCode `step_finish` parts with valid input and output counts contribute numeric metrics. Progress replaces each SQLite snapshot in the same transaction as the event count. Summing the latest snapshots avoids counting periodic updates repeatedly. Planner metrics live in private per-invocation JSON. The CLI groups retained data by configured route and role and reports metered coverage. Provider invoices and remaining credit are outside this model.

Daily admission reads the latest retained invocation snapshots for the UTC day of each start. Legacy planner files use their modification timestamp. New planner invocations save a pending record before launching and replace it on completion. Demos and local gates are excluded. The profile's optional token and reported-cost thresholds apply before planner calls, live dispatch, resume and further scheduling waves. Unknown or unfinished usage blocks new admission under a configured threshold. Unknown cost alone matters only for a cost threshold. Local gates can still finish. The next required model call leaves the job interrupted, and an unclaimed job stays queued. This calculation scans local history and depends on its retention. It cannot reserve the cost of calls already in flight.

## Local job control

The foreground CLI and detached child share one execution path. The detached launcher starts a fresh session with closed input. It relays preflight diagnostics through a pipe until the child opens a private append-only log and redirects both output streams. A successful launch acknowledges admission. SQLite records completion, with the verified patch and HTML report stored alongside it.

The single state lock remains with the executing supervisor. At admission the supervisor creates a one-row control table in the job database if needed. A stop request sets a flag through a separate SQLite connection. The event loop checks it roughly every 200 ms when responsive. Cancellation uses the existing process-group cleanup and records interrupted tasks and job state in one transaction. Running attempts retain their consumed budget. A stop can race with completion. The final job state resolves that race.

After a crash, `reconcile` requires the same exclusive lock. It marks abandoned pending, running and verifying jobs interrupted. It does not kill processes, delete scratch trees, retry work or make model calls. Inspect any surviving workers before resuming. Each resume validates the original source revision and requires fresh live consent for provider jobs.

The CLI probes help in a temporary home without provider credentials. For the default command only, Rune desktop help triggers a second probe of `/usr/share/opencode/opencode-cli`. An explicit executable path remains authoritative. Actual model runs use the configured user profile.

### Managed user units

An explicit `--service` launch uses `systemd-run --user` with an ephemeral name, the checkout as working directory, and a fresh Linux session. The launcher only forwards the selected action, absolute paths or job ID and requested flags. The managed child repeats the normal admission path inside its unit. It confirms visible hard ceilings at or below the requested values before claiming work. The launcher receives an acknowledgement after the child takes the state lock, opens the job log and redirects its streams. Service-manager failure never selects another execution mode.

The unit requests a private umask, no new privileges, a mixed shutdown with a 30-second timeout, group termination on out-of-memory and no automatic restart. Managed submissions require managed resume. Current profile limits are checked again on resume. A surviving terminal state in SQLite determines completion. After an abrupt termination, use reconciliation before resuming abandoned work.

### Verification isolation

An opt-in probe executes a minimal Python check against an empty disposable directory. A successful probe enables the same Bubblewrap command builder for every task test and combined integration test. The Linux namespace policy uses a writable bind for the disposable worktree, read-only system programs, a fresh home, an empty temporary filesystem and a separate network namespace. The original source, supervisor state and OpenCode profile are outside those mounts. Each verification stage retains its normal timeout and process-group cleanup. Jobs persist their isolation choice. Legacy jobs retain the original behavior. Worker isolation is independent of verification isolation.

### OpenCode worker isolation

With `isolate_workers` enabled, supervised planner, editing and review processes run in fresh Bubblewrap namespaces. AIDC probes namespace creation before launch and records `WORKER_ISOLATION` in the job event stream before executing tasks. That event preserves the requirement through recovery. The offline profile check disables networking and mounts no credentials.

A live isolated invocation receives its writable working directory, read-only generated profiles when needed, the CLI and system programs. An empty home and temporary storage replace the host profile and cache. The process sees the host network, DNS configuration and certificate files. The standard OpenCode auth file, when present, is mounted read-only and remains readable to code in the namespace. Custom plugins, environment credentials and configuration overrides from the user's profile are excluded. Use trusted code. Stronger restrictions on outbound traffic and credential access remain open work.

## Trust boundaries

- **Code execution.** A worktree protects the ordinary edit workflow from conflicts. An agent, plugin, project configuration or ordinary host test can still access any file, network endpoint or credential available to its OS user. Only run trusted jobs and repositories. Use a restricted account or disposable VM for initial trials. Avoid production credentials.
- **Model traffic.** Live prompts, accessible repository content and a bounded excerpt of failed checks can reach the model provider. Check the [free endpoint's data policy](https://openrouter.ai/nvidia/nemotron-3.5-super-vl:free). Use public examples only on that endpoint. Choose a provider approved for the data before working with private material.
- **Secrets.** No key is required in the manifest or AIDC profile. The process runner supplies a small environment including home and PATH. OpenRouter credentials from the environment, selected proxy settings and OpenCode configuration paths are passed only to ordinary host-based live agents. OpenCode may use its own stored credentials. Check output receives best-effort redaction. Source, prompts, diffs and test records can still contain sensitive data. Prompt arguments may appear in local process listings.
- **Local records.** The CLI sets a restrictive umask. Keep the state location private. Run records and sample repositories accumulate until removed by the operator. Normal temporary worktrees are removed on exit. OpenCode session storage is separate.
- **Verification.** An exit code validates only the properties covered by that check. Protect trusted test files by omitting them from editable lists. Review all diffs. The supervisor does not merge, push, notify external parties or deploy.

## Mission coordination

The optional mission layer sits above the existing queue. The private state directory contains `missions.db`. Its three core tables store the initial brief and pinned policy, numbered plan snapshots with optional job IDs and decisions, and a chronological memory of notes and outcomes. Each job retains its own authoritative attempt log and artifacts. The mission state follows that job until an explicit decision. Dashboard projections omit the objective, notes, raw prompts, check arguments and absolute paths.

Mission writes use the supervisor lock. Approval reserves one job ID in SQLite before publishing the queued job directory. A crash in this gap leaves a missing job that requires a new revision. Dispatch and resume compare the job identity and metadata with the approved snapshot, including the clean Git commit, OpenCode setting, model, attempt limit and verification isolation. The existing managed service option may strengthen execution requirements. Changes to live host capacity and resource thresholds continue to apply.

Each editing attempt starts from the pinned base plus verified ancestors. Mission assignments are recorded alongside attempts in the job database. A local handoff JSON records verified input IDs, files and actual roles. After a failed software or AI check, another attempt uses the debugger within the same budget. The failed patch stays outside the next worktree. The supervisor joins the branch tips for local checks and requires a separate OpenCode review before final verification. The reviewer uses the configured model in a separate invocation. Mission acceptance compares the result patch with the digest saved on completion. Missing evidence prevents acceptance. The CLI requires acceptance before delivery and checks the published patch against a replay of the database patches.

The [team guide](TEAMS.md#coordinate-a-mission) describes approval and replanning. Live replanning sends structured outcomes from the prior revision. Local notes, rejection explanations and raw logs stay out of that request. AIDC never initiates a new planner call or grants a new execution budget on failure by itself.

### Project memory and admission

The `memory` table distinguishes reusable operator-authored lessons from private notes. Recall and selection require the original resolved checkout path and an equal or ancestral Git commit. The controller snapshots explicitly selected lesson IDs and text with the trusted mission policy. The planner and editing handoffs receive the selected text. The reviewer receives the original criteria and prerequisite changes. Neither recall nor planning automatically copies feedback from another mission.

The optional execution policy fixes role-to-model choices, worker concurrency, token and cost thresholds and abandoned-job recovery at creation. All routes use the same provider, so existing provider cooldowns and batch failure handling still apply. An attempt's actual specialist and the pinned model map determine its route in the usage summary, local report and dashboard. Host and profile limits remain in force. Admission reads stored usage snapshots before each scheduling wave. A configured mission threshold blocks new model tasks on missing measurements or an interrupted attempt. It does not cancel in-flight calls or cover planner invocations.

An opted-in job can rejoin a live FIFO batch under the supervisor lock after a crash. A per-job advisory lock is inherited by direct worker and check children, delaying replacement while any child retains that descriptor. A child that closes inherited descriptors or a remote request that survives a disconnect is outside this guarantee. Recovery rechecks mission identity and dispatch preconditions, honors recorded stop requests, and accounts for interrupted attempts. A deliberate interruption remains subject to manual resume.

## Registered task plans

The local CLI publishes a validated plan as a private JSON file under `projects/` in the state directory. Registration snapshots the manifest, checkout path, clean commit, model, OpenCode configuration string, verification policy and attempt limit. Each registration gets a random identity. Creation and removal use the supervisor lock. Enqueue, targeted dispatch, batch dispatch and resume check that identity and the saved plan. A managed claim can strengthen the job's service requirement. The stored worker setting identifies a command or path, without pinning its binary contents.

The dashboard can inspect registered projects. The CLI flag `--live-project NAME` additionally grants its session token authority over jobs for one registration ID. The server captures the approved plan at startup. Removing and replacing the named project cannot transfer that authority to the new registration. A browser confirmation provides a reminder about model usage. The actual authorization is the token combined with the server's launch policy. Every approved start invokes a targeted background CLI dispatch that repeats validation under the supervisor lock before the queue claim.

Task diagrams use longest prerequisite depth for graph placement. A stage is a visual grouping. The scheduler checks each task's actual prerequisites independently. Graph projections include task IDs, relative targets, dependency IDs, check counts, states and attempt counts. They omit prompts, absolute checkout paths and executable check arguments.

## Local dashboard and control API

The optional FastAPI service uses a single process bound to IPv4 loopback. The server generates a fresh bearer token on launch. The Angular app reads it from the URL fragment and removes the fragment before making requests. The three compiled dashboard assets and, in workspace mode, an empty preview frame are public. API requests require the exact host and port, an authorized token and a matching Origin when present. Responses disable caching. The launcher disables access logging, proxy headers and interactive API documentation.

| Implemented endpoint | Behavior |
|---|---|
| `GET /v1/workspace/templates` | List built-ins and the latest revision of each local workflow. |
| `GET /v1/workspace/templates/{key}/revisions/{version}` | Inspect an exact workflow configuration including reusable instructions and policy. |
| `GET /v1/workspace` | List workspace project IDs, pinned revisions, filenames and managed mission names. |
| `POST /v1/workspace` | Import files, save a workflow revision, plan a mission on a pinned base or continue from an accepted job. |
| `GET /v1/workspace/{project}/files/{index}` | Return a bounded text preview using a stored filename and Git blob. |
| `GET /v1/workspace/{mission}/delivery` | Reverify acceptance and replay patches to return changed files and the diff in a ZIP. |
| `GET /v1/workspace/{mission}/runtime/{job}` | Return the accepted job's current data version, filenames, sizes, SQLite indicators, available Python modules, Angular entry point availability and optional packages. |
| `GET /v1/workspace/{mission}/runtime/{job}/download` | Download saved application data as a separate ZIP. |
| `GET /v1/operations` | Show daily usage, task counts, open jobs, holds, schedules, pending decisions and authorized controls. |
| `GET /v1/management` | Return the session scope, permitted model choices and available editing specialists, or null in an ordinary session. |
| `GET /v1/management/{name}` | Inspect an authorized revision, including the full task manifest and the complete verified patch and digest when awaiting acceptance. |
| `GET /v1/management/{name}/history?base=N` | Read revision states, decision times, linked jobs and structured outcomes. Compare the latest tasks with revision N, defaulting to the previous revision when available. |
| `POST /v1/management` | Create or revise a draft locally or through OpenCode, approve and queue, reject or accept a result, start a selected batch or manage authorized schedules. |
| `GET /v1/agents` | List task role IDs and descriptions for the local editor. |
| `GET /v1/missions` | Read current revisions, states, linked jobs, task graphs, model routes, limits and selected lesson counts. |
| `GET /v1/projects` | List reviewed plans with graph metadata and session control availability. |
| `POST /v1/projects/{registration}/jobs` | Queue the registration enabled at launch. Requires an Idempotency-Key header. |
| `POST /v1/jobs/{id}/start` | Claim a waiting job for the authorized registration or mission by exact ID. |
| `POST /v1/jobs/{id}/resume` | Resume an interrupted authorized mission job under its original budget. |
| `GET /v1/jobs` | Return newest-first summaries of direct and queued jobs. |
| `GET /v1/jobs/{id}?after=N` | Return task states, dependencies, attempt metadata and up to 500 ordered events after sequence N. |
| `GET /v1/resources` | Current host capacity, configured and effective worker limits, optional token threshold. |
| `GET /v1/jobs/{id}/events` | Authenticated server-sent events after a sequence cursor. Last-Event-ID takes precedence over the after query parameter. |
| `GET /v1/jobs/{id}/patch` | Return a bounded text preview for a passed job. Reject symlinks and missing results. |
| `POST /v1/jobs` | Enqueue the bundled demo with an Idempotency-Key header. The process remembers the last 1,024 distinct submission keys until restart. |
| `POST /v1/work` | Launch one background queue batch with a one-job limit and live dispatch disabled. |
| `POST /v1/jobs/{id}/cancel` or `/stop` | Cancel or stop a demo or a job in the authorized project or mission scope. |

POST commands reject query parameters. Management accepts up to 512 KiB of UTF-8 JSON. Workspace commands allow 24 MiB on the wire for base64 uploads. These two endpoints reject duplicate JSON keys. Other commands take no body. The manager reconstructs the plan from the trusted brief. Clients supply text, role selections and bounded policy values. Management inherits editable files. Workspace planning permits validated relative paths. Intake checks path components before extracting each file separately. Tree validation rejects file and directory collisions, conflicting capitalization and overlapping targets before model access. Neither endpoint accepts checkout paths, arbitrary check commands or provider credentials. Live planning uses the existing OpenCode adapter on a worker thread. The CLI owns worker dispatch and recovery. Only the continuation command writes a verified patch to a new project clone. The source checkout stays unchanged. A successful launch acknowledges a worker session. Inspect the database-backed job status for actual execution and completion.

The dedicated `--workspace` mode adds the `workspaces` table to `missions.db`. Its rows bind project IDs to Git base hashes and ordered input names. Imports initialize a temporary checkout in a sibling of the state directory and rename it into place under the supervisor lock. The workspace token covers all projects created in this mode. Mission membership requires a workspace tag, exact source and base match. Derived drafts inherit the tag. Plan templates, unrelated CLI missions and registrations do not gain controls by sharing a filename or commit hash.

The workspace-only workflow library combines five bundled definitions with the `workspace_templates` table in `missions.db`. The composite key is the workflow name and revision. Under the supervisor lock, `save_template` checks the submitted version against the latest stored revision and appends a row. It validates the policy, paths, roles, checks and dependencies against the current project through the same brief builder used to create workspace drafts. No checkout binding, raw command or approval is stored in this table.

The Angular client uses local keyword and filename rules to suggest a workflow. Applying one copies data into the editable offline form. Prerequisites refer to earlier output IDs. At submission the server expands the optional objective placeholder, reconstructs the executable checks locally, rechecks the current model list and target project, and builds the graph. Explicit live planning excludes offline prompts and dependencies. A workflow reference identifies the starting revision in mission memory. Only the validated, pinned mission and the subsequent approval govern execution.

New workspace drafts use the existing planner validation and mission review stages. The server supplies fixed Python check programs with filenames as separate arguments and requires isolated verification. The planner has no checkout and receives no uploaded text. Execution is subject to the same explicit job authorization as managed missions. On download the server checks mission ownership, acceptance and digest, replays the job in a temporary Git checkout, checks the replayed digest and packages regular changed blobs and the exact patch in memory.

The `unittest` output preset takes an imported test module path. The server builds a fixed interpreter command and pins it in the worker, gate, review and final checks. The module cannot also be a target. Bubblewrap mounts the worktree read-only for this command. The supervisor checks the exit status and completion record, records counts in the per-check JSON and omits the raw test stream from feedback. Job detail returns bounded counts per attempt and for final verification. These results concern individual executions and should not be added together as distinct test coverage.

The `continue` command requires an accepted mission in the current workspace session, its exact revision and job, and an unused project ID. It repeats delivery verification under the supervisor lock. A separate local clone with no shared objects or configured remote receives the exact patch. AIDC compares the staged diff with the replay before committing. The new base has the original base as its Git parent. The `workspace_parents` table records parent project, mission, revision and job for navigation. Each new mission needs independent approval.

The `--manage` flag is mutually exclusive with workspace mode, live registration control and offline export. Each occurrence captures a named mission snapshot. The server keeps an in-memory authorization list for those snapshots and drafts created through the session. Model menus and validation use the originating template's choices. An external revision or metadata change invalidates the corresponding controls. Model choices are limited to the configured default, existing launch routes and same-provider options explicitly allowed at launch. Child missions inherit trusted checkout and verification settings and cannot raise the parent's limits. The UI defaults to offline drafting. New missions omit inherited lessons.

Mission scheduling requires the current mission, revision, waiting job and schedule version. Project series creation requires the exact registration captured by `--live-project`, a bounded run count, an interval, an earliest time and a priority. The server deduplicates series requests by session idempotency key and rejects overlapping unfinished series for the same registration. Pause and resume check schedule identity and version. Saved schedules outlive the session and need an explicit live runner for automatic execution.

During shutdown, event streams poll the server exit flag so waiting jobs cannot keep the HTTP process alive. Loopback sockets support restarting on the same port after disconnect. A replacement URL fragment triggers a reload to discard the old session and initialize the new one.

The `batch` action takes an ordered `picks` array. The server checks session membership, mission bindings, current policy, service requirements, provider cooldowns and daily admission. The background CLI independently rechecks job selection under lock and verifies each job before claiming it. A successful response acknowledges the supervisor. Selected jobs run sequentially and may be deferred. The Operations panel polls only while visible.

The `revise` action binds the current revision and job ID. An offline update supplies instructions and prerequisites for every editing task. The server preserves IDs and file assignments, validates the graph and rebuilds verification and review. A failed edit rolls back draft supersession. After rejection, failure, cancellation or a missing job, live replanning can regroup the original targets. It adds the previous graph, state, attempt codes and explicitly selected lessons to the original planner input. Worker prompts, check arguments, notes and rejection text stay out of that call. Only the submitting session advances its authorization after commit. Every new revision requires independent approval.

History reads the authorized mission in a SQLite read transaction. It compares tasks by ID and returns changes to prompts, roles, files, prerequisites and checks. It omits free-text memory entries and rejection reasons. Earlier jobs remain available for inspection without reopening their execution controls.

Management writes use the same supervisor lock and decision logic as CLI operations. Unique mission names prevent successful duplicate creation. State and revision checks prevent repeated approval or a second dispatch. Approval queues a job without starting it. The existing background launcher rechecks its binding and policy before execution. Acceptance requires the passed job ID and the digest from the result view. AIDC verifies the saved patch again. A truncated or modified patch cannot be accepted in the interface. These controls belong to the session bearer token. Browser confirmation dialogs remind the operator about data sharing and cost.

The Angular client opens a bearer-authenticated fetch stream for the selected waiting or active job. Each frame triggers an incremental detail refresh by sequence number. The server releases SQLite transactions before streaming and closes after replaying terminal events. Two-second polling refreshes resources and summaries and recovers after a disconnect. It drops stale detail responses when selection changes. The event view uses recorded supervisor transitions. Raw agent streams, prompts, checks and environment variables stay out of the event projection. Authorized mission inspection separately includes prompts and command arguments. Patch contents can still reveal source code. Offline export inlines the compiled application, styles and escaped demo-only data with network access disabled. The browser receives a read-only snapshot of at most 30 demos.

## Guided development

The workspace exposes a project manager through the existing read-only OpenCode planner profile. It uses the same metering, provider admission and process watchdogs as manual planning. The browser confirms the request, file inventory and any selected outlines, notes or history before sending. The server verifies the selected model, Git revision and latest turn number under the supervisor lock. The planner runs in an empty directory. The `develop` action rejects full-file attachments.

The separate `discuss` action requires an affirmative sharing flag and a list of zero to four saved files. The server resolves unique paths against the pinned project inventory and reads complete UTF-8 Git blobs up to 32 KiB combined. The browser's confirmation identifies the model and selected files. The server accepts only a JSON answer and stores the question and reply in the existing thread. A response may quote code. The browser clears attachment selection and turns off history inclusion after each successful discussion turn.

One response is either a question or a proposal for up to twelve edits. The supervisor translates file dependencies into task IDs, restricts roles to editing profiles, protects existing Python test suites and selects checks by file suffix. It reuses workspace path validation, mission storage, the combined verification gate and independent review. The manager cannot supply commands or approve execution. A successful response and any new draft share a SQLite transaction. The workspace shows the latest twenty turns, with up to three available for planning context. Failed planning leaves the conversation unchanged.

The workspace filters the dashboard's mission graph updates by project membership. The activity panel shows usage only when the loaded run matches the tracked job. The explorer can switch independently between the immutable input snapshot and an accepted result. Leaving the application view destroys the preview frame. Inserting a file reference adds its path to the unsent request.

Workspace-only GET requests to `/v1/workspace/{mission}/source/{revision}/{job}` return a sorted inventory and the changed paths. Appending a numeric index reads a bounded preview. Each read checks the session snapshot, revision, job, acceptance, clean base and patch digest. The server merges verified outputs with remaining input blobs, omitting deleted paths. The client cannot request arbitrary filesystem paths.

Source edits and follow-up requests use independent Git copies. Both `review_changes` and `save_changes` validate the snapshot or replay the verified delivery, check paths and enforce limits before staging the entire edit set. New files require an explicit creation flag. A review returns the staged Git diff. Optional pytest runs use only the reconstructed working files, excluding Git history and saved runtime data. The local diff viewer and mission review share a text-only renderer. The original verified patch digest still controls mission acceptance.

Saving commits all changes together. An edit based on an accepted mission records the accepted commit first and the local changes second in the same new project. Both operations remove the clone remote, preserve ancestry and begin without inherited approvals. Legacy single-file edit and continuation requests use the same path.

The optional Python preview verifies mission, revision, job and accepted patch again. It reconstructs the snapshot plus changes in a temporary directory without Git metadata. Only changed Python outputs are entry points. Bubblewrap mounts the project read-only with no network or user home. Python runs in isolated mode with literal arguments, a five-second CPU limit, 384 MiB address space, restricted file creation and a ten-second wall timeout. The browser shows bounded text or test counts. Preview never changes the job verdict. There is no host fallback.

### Workspace project map

Opening the map calls `GET /v1/workspace/{name}/map`. The workspace session verifies a clean, pinned project before each lookup. The server caches up to eight maps in memory by checkout, project, commit and inventory. Only supported blobs of at most 128 KiB enter a parser. Python runs `outline_worker.py` in isolated mode without site packages. Node runs `dashboard/outline.mjs` with the dashboard TypeScript compiler. Both read buffers over standard input with a restricted environment and an eight-second timeout per batch. They never import project modules or load project settings. Unsupported files and parser failures have no shareable outline.

The map keeps at most 40 symbols and considers up to 256 imports per file. Python module paths and relative JavaScript or TypeScript imports resolve against the saved inventory. Reverse traversal with a visited set finds reachable files matching the QA naming rules. These links do not qualify a suite for execution. The dashboard ranks files locally by distinct matching words in paths and symbols.

Guided `develop` and `discuss` accept an optional `outlines` object containing `approved: true` and one to six distinct path and digest references in `files`. Each SHA-256 digest covers the project, commit and exact outline shown. The server validates references and reconstructs the strings from the map. The compact UTF-8 JSON array fits 8 KiB. Only this array is added as `file_outlines` for the current manager request. Reverse links and test suggestions stay local. The selection is omitted from mission policy, subsequent replanning and supervised requests. Model responses may quote it.

### Change impact in plan review

The workspace-only endpoint `GET /v1/workspace/{mission}/impact/{revision}` validates session membership, latest revision, source and clean Git base. The report uses the saved specification and project map. It returns paths, task relationships and check labels. Source bodies, outlines, examples' payloads and prompts remain outside the report. The browser requests it independently when opening a review. Failure to load analysis leaves the existing review controls available.

For each editable file, breadth-first traversal over reverse imports records a shortest path to each downstream file. The report separates implementation consumers from code files with test naming conventions. It counts unique consumers outside the task set and unique related tests without a scheduled runner. Test candidates come from import links, assigned unittest checks, test targets and matching names in the same language family. Guided pytest suites and trusted unittest commands determine runner status. CLI examples and API requests link to their specified entry points. A code target without a linked scheduled test or explicit example is flagged even if it has a build or syntax check. These signals do not measure executed coverage.

For direct imports between distinct editing tasks, the analyzer skips prerequisites already satisfied through the task graph. It evaluates all remaining suggestions together and marks edges on cycles for manual review. Only nonconflicting edges enter the optional revision preview. The editor copies the worker settings and checks each proposed edge again. Saving uses the existing offline revision validator and requires a separate approval. This analysis never modifies a saved plan or sends input to OpenCode.

### Draft execution forecast

The workspace-only `GET /v1/workspace/{mission}/forecast/{revision}` uses the impact report's session, revision and clean snapshot checks and requires a draft. The dashboard fetches the forecast on demand. A failure leaves ordinary review available. Forecasts are transient and do not participate in supervisor admission.

The simulator uses the validated task order or the coordinated team's longest-chain priority. It schedules equal-duration groups with one and two editing slots and optionally recomputes the order after adding the nonconflicting import prerequisites to a copy. Local gates and independent review follow the edits. The slots figure takes the minimum of host capacity, configured workers and mission limit, falling to zero below 1 GiB of free disk. Neither a simulation nor a capacity reading reserves those slots.

The sample pool takes up to twenty accepted jobs on the current project plus the accepted deliveries in up to twelve parent links. Only completed, verified attempts with recorded usage from passing runs contribute. Actual role assignments and their pinned model routes distinguish debugger work from the original role. No unrelated project contributes a sample. Token estimates use the median of input plus output per role and model. Reported costs use a separate median if every included sample has a cost. Multiplying each median by the number of matching first-pass tasks, including independent review, gives the estimate. A missing route leaves the affected total unknown. The attempt ceiling uses the pinned per-task limit. Planning, local checks and extra attempts are excluded from first-pass estimates.

Mission thresholds and the configured job token limit are compared separately. When daily limits exist, the forecast subtracts usage across the local state directory since UTC midnight, including planning. Incomplete meters, active cooldowns and pinned configuration changes are surfaced without altering them. The real dispatch checks remain authoritative.

Verification suggestions use task roles, file types and local impact findings. Choosing suggestions copies the exact text to the unsaved offline revision editor. The existing validator preserves targets, policies and commands. New instructions reach workers only through a separately approved job.

### Workspace project memory

The workspace stores categorized notes in the `project_notes` table in the mission database, outside the project Git tree. The workspace API serves `GET /v1/workspace/{name}/memory` and accepts `add_note`, `edit_note` and `delete_note` on the existing workspace action endpoint. Writes check the project base under the supervisor lock. Edits and deletions additionally match the project, non-reused note ID and version. Local copies and accepted follow-ups fork current notes in the same transaction as project registration. History follows up to twelve parent links through local edits and accepted plan records.

Search and request matching run locally in Angular. Matching counts distinct shared words of at least three characters. It never selects a note. Both guided requests accept an optional `memory` object with `approved: true` and one to eight distinct ID and version references. The server resolves them against the named project before calling OpenCode. Compact UTF-8 JSON for the resolved records must fit 8 KiB. Only category and text go into the initial prompt.

A guided proposal stores the selected records in the existing mission lessons field. The management view displays the frozen versions. Live replanning and editing worker handoffs reuse that snapshot as background data. The general job and mission lists omit note bodies. Generated responses can repeat context, so the browser clears note selection and disables history inclusion after a successful turn with notes.

### Multi-mission roadmaps

Workspace mode maintains one versioned `project_roadmaps` record per participating project in the mission database. It stores ordered upcoming work, accepted history, checkpoint mode, an optional unique mission binding and the successor project. The scoped roadmap endpoint resolves the tracked mission's current revision and job on read. General project lists omit roadmap text.

An optional metered planning turn in the empty OpenCode planning directory receives a confirmed goal. Its response is restricted to milestone labels and requests. Saving the reviewed list is a separate local action. The guided `develop` action can reference the saved version and must start with the first request verbatim. It may append clarifications on new lines. A proposed mission and the binding commit together. Questions leave the item pending. The server rejects stale writes and locks the queue while a mission is linked. Failed, rejected, cancelled or missing jobs can be unlinked explicitly.

Workspace acceptance commits before optional local progression. In milestone mode, matching consecutive labels allow automatic progression. Automatic mode also prepares the final project. Manual progression checks the exact mission, revision, job and roadmap version. Both paths reuse verified delivery replay and register the successor, pending work, accepted history and copied notes in one SQLite transaction. The old roadmap becomes read-only. A failed replay leaves the acceptance intact and available for manual retry. Neither path initiates model traffic or queues another job.

### Supervised milestone execution

The workspace action `run_milestone` requires affirmative authorization bound to the project, Git base, roadmap version, configured model, exact ordered requests, acceptance policy and limits. It accepts a prefix of one to six pending items under one milestone label. Human review mode permits one item. The runner consumes the roadmap version and creates a private `milestone_runs` record before the first planner call. A mission memory event links each automatically approved revision to that authorization.

A non-daemon dashboard thread holds the existing supervisor lock across the entire run. The thread uses the same guided planner, task assignments, admission checks, isolated verification, repair logic and independent reviewer as a manual job. It never requests memory or conversation context. The planner's usage reduces the allowance for each job before its policy is saved. Finished attempts and the terminal review count toward the next admission decision. Reported costs can be incomplete when no cost threshold was set. Daily and per-job limits remain in force.

The roadmap response includes the latest run summary for participating projects. The browser polls for progress and live usage during execution. The `stop_milestone` action records cancellation in SQLite without waiting for the supervisor lock. The watcher cancels active planner and job tasks on stop, deadline or server shutdown. Automatic acceptance checks cancellation again under a write transaction. Acceptance uses the recorded patch digest, then the ordinary verified delivery replay prepares the next snapshot. Manual acceptance ends the run at the review checkpoint.

The runner never chooses another milestone, retries a rejected job or resumes an interrupted authorization. A status read that obtains the idle supervisor lock can identify an abandoned run. The operator can inspect or recover individual jobs separately.

### Guided specialist teams

The browser enables team coordination by default for guided planning. An optional `team` object accepts only a worker limit of one or two, which must match the development loop when present. Discussion requests and model responses cannot set this policy. Existing requests without it retain their previous scheduling behavior.

The supervisor maps generic software assignments to editing profiles by path and reserves proposed Python test suites for QA. For tasks without dependencies it considers design outputs, named data inputs for AI tasks, and implementation outputs for QA and documentation. Matching test and implementation stems narrow QA dependencies. It excludes descendants before adding edges and validates the graph after each change. On an initial guided plan, imports from explicitly selected outlines can add prerequisites between tasks targeting those files. Tasks with explicit prerequisites keep them.

The reviewed graph fixes the initial assignments. A local revision can change editing roles, instructions and prerequisites while preserving test ownership, checks, target files and limits. Later revisions derive roles from the latest saved graph. Live replanning can propose a new graph for those assignments. Each revision requires approval.

Dispatch prioritizes ready tasks by the length of the longest downstream dependency chain, preserving topological order for ties. The dashboard groups tasks by prerequisite depth. These groups impose no extra barriers. Concurrency remains subject to resource admission. On a recorded check failure or missing edit, the next eligible software, AI, data or operations attempt uses the debugger. Handoffs include the prior role, failure reason and actual roles of verified prerequisites. The workload monitor uses the same retry rules.

### Development loop controls

An optional `loop` on a guided `develop` request sets the repair mode, maximum behavior repair rounds, active execution seconds, worker ceiling and optional usage thresholds. Local validation runs before planning. The supervisor stores the repair and time controls in the mission snapshot. Worker and usage settings use the existing mission policy. Planner output cannot change these settings. Revisions and derived missions retain the loop controls.

When verification identifies eligible owners, the job database transaction that stores prior candidates and reopens the gate also records the failed gate attempt, task IDs and decision in `repair_rounds`. A group of owners consumes one repair round. Each attempt also counts against the configured per-task limit. A spent mission threshold prevents a fresh repair request.

Automatic rounds continue in the same scheduler. Checkpoint rounds enter `REPAIR_PENDING` and release the supervisor lock. The dashboard event stream closes, Operations lists the decision, and ordinary resume, batch recovery and reconciliation cannot launch the repairs. A managed decision must match the session snapshot, revision, job and pending gate attempt. Approval moves the job to `INTERRUPTED` for explicit resume. Cancellation moves it to `CANCELLED`. Both decisions are recorded locally. A repair pause publishes no result or completion digest.

The active-time budget sums job-level running intervals in the event log. Explicit interruptions and pending checkpoints end an interval. An abandoned run counts until interruption is recorded. Each execution uses the remaining duration for an asynchronous timeout and checks the budget again before publication. Timeout cleanup stops child processes, blocks unfinished tasks and records `TIME_LIMIT`. Synchronous Git operations and cleanup may extend elapsed wall time. Failed and cancelled jobs leave the baseline intact.

### Guided Python behavior checks

New guided missions freeze up to six literal CLI examples and twelve Python suite paths in the approved mission snapshot. Existing and proposed `test_*.py` files are included when the proposal edits Python. Examples can select a proposed Python implementation and pass literal arguments. The manager cannot choose the interpreter or runner. Management exposes the exact plan before approval and structured evidence for each gate attempt. Jobs created without this policy keep their original verification semantics.

After combined format checks, `mission-check` runs each example in a fresh Bubblewrap sandbox, carrying only validated temporary data between examples. Nonzero exits, truncated or redacted output and mismatches fail the step. Each suite runs separately with pytest and no example data. The runner reports collected, passing, failing and skipped counts and the first failing test definition line. Missing completion, skips, expected failures, empty suites and nonzero exits block success. The supervisor stores structured results in the job database. Console output and tracebacks stay out of the debugger feedback and dashboard. Project code and tests share an interpreter inside the sandbox. Review test quality and trustworthiness before accepting.

For a failed example the debugger can edit only its eligible entry file. A failed suite can select the sole eligible implementation or its single direct implementation prerequisite. Ambiguous failures, unavailable runtimes and exhausted attempts stop the job. New plans allow the supervisor to collect independent failures and reopen all identified owners in one SQLite transaction. If any identified owner has no attempts left, no repairs begin. The supervisor retains prior candidates in SQLite. An unfinished sibling supplies its previous candidate as context only. Each repair gets a single-file scope and consumes a normal attempt. The repair worktree includes other verified outputs for context. Git scope checks enforce single-file edits. The scheduler waits for all ancestors before replaying the complete gate from empty data. Interruptions retain the issue, prior candidate and consumed attempts. Review sees the replacement patch. Human acceptance is required unless the operator authorized automatic acceptance for this milestone.

The manager can include up to six bounded requests against one proposed FastAPI module. A networkless Python test client uses exact status and canonical JSON comparisons. The sequence carries only validated data files. A failed operation blocks the remaining dependent requests. An independent Angular build uses the same restricted compiler as the accepted application runtime. Only a diagnostic mapped to a declared TypeScript implementation can trigger a compiler repair. The supervisor forwards a path, line and diagnostic code. It does not forward compiler output, HTTP response bodies or raw test streams.

### Regression planning and comparison

The optional `regression: true` field on a guided `develop` request enables local analysis of validated planner outputs. AIDC checks the workspace map, suite names, editable paths and explicit task dependencies before appending a QA task for an uncovered Python module. It assigns the new suite a single implementation prerequisite and uses the existing planning limits, approval process and execution budget. This heuristic can miss gaps. It does not measure executed lines or assertion quality.

The `baseline` workspace action requires explicit confirmation, a current draft revision, a matching Git base and isolated checks. AIDC reconstructs the saved files from Git blobs in a temporary directory. Only existing suites protected from edits are eligible. Each runs in a separate offline runtime. A complete report contains 1–100 distinct pytest node IDs represented by truncated SHA-256 fingerprints, pass or fail outcomes and matching aggregate counts. Skips, expected failures, invalid receipts or failed collection prevent saving the whole baseline.

The mission database records one baseline for that revision. Capturing it refreshes the session snapshot and invalidates stale approvals from other sessions. Approval freezes the comparison data in the job. A revised plan starts without a baseline. Each gate attempt compares individual outcomes to the original snapshot and records aggregate changes for the dashboard. Disappearing tests and incomplete comparisons stop review. Ordinary failures can trigger an eligible implementation repair. All suites must still pass. The comparison depends on stable pytest IDs and trusted suites since project code and tests share an interpreter.

### Accepted application runtime

The `run_app`, `launch_angular`, `inspect_data` and `build_angular` workspace actions reuse the same acceptance and patch checks. Reconstruction allows up to 64 files totaling 16 MiB. The project manager prompt describes compatible entry points, shared interfaces and dependency ordering. Generated tests remain subject to review. A passing syntax check does not imply they ran.

The Python runtime worker limits CPU time to six seconds, wall time to twelve seconds and virtual memory to 384 MiB. Package commands run as modules with a disposable writable working directory. On success the supervisor validates the returned filenames and bytes, then saves up to 16 files totaling 4 MiB in the SQLite `runtime_data` table keyed by job. Stale data versions are rejected. Only the matching accepted job can load or download these files. The source archive and follow-up project exclude runtime data. The separate pytest and FastAPI modes mount the local runtime packages without saved files. They run a single test file with plugin autoload disabled or a single in-process HTTP request with redirects disabled.

The Angular compiler receives a read-only source tree, fixed compiler settings, installed dashboard dependencies and a fixed bundler. Bubblewrap isolates the build from the network and user home. AIDC ignores project build scripts and returns a ZIP containing a fixed HTML shell, the compiled script and optional CSS. Builds have a 40-second wall timeout and an 8 MiB bundle limit. The downloaded application runs in the user's browser outside the build sandbox.

### Interactive delivery preview

The workspace's public `/app-frame` contains only a fixed bootstrap. HTTP policy and the iframe both restrict it to a sandbox with scripts and an opaque origin. The document permits the hashed bootstrap and blob scripts, inline styles and data images. Direct network connections, forms, workers and child frames are blocked. The dashboard checks the sending frame and opaque origin, then transfers the compiled code and CSS through a dedicated MessageChannel. The application receives no bearer token. Stop or navigation closes the channel. The browser executes the accepted frontend outside Bubblewrap, so launch requires explicit user confirmation.

The optional fetch bridge forwards a method, local relative path and JSON body only. The dashboard chooses the mission, revision, accepted job, Python module, action and data version. It serializes requests and caps a preview at 50. Each request reconstructs the accepted tree and runs a FastAPI test client inside a networkless Bubblewrap process. The runtime validates the response envelope, discards headers and saves validated files only on HTTP 2xx. The downloaded ZIP contains no bridge. Existing source modules may be selected in a follow-up that changed only part of the application.

The SQLite viewer mounts a disposable copy of one saved file in a separate sandbox. The reader opens it read-only and immutable with trusted schema disabled. It restricts selection to ordinary tables and visible stored columns, quotes identifiers and binds the page offset. The API accepts no SQL. Nonempty journal or WAL files block inspection. Pages are bounded to 25 rows, 20 columns and 160 displayed characters per text cell. The reader returns no binary contents.

## Local classification experiments

The CLI and the workspace dashboard share `aidc.experiments`. Workspace sessions can validate and run experiments through `POST /v1/workspace`. Three GET routes under `/v1/experiments/{project}` expose history, an individual run and its evidence bundle. The experiment path creates no mission, planner invocation, scheduled work or external model usage.

**Inputs and identity.** The supervisor takes its exclusive lock, verifies the clean workspace revision and reads only selected CSV blobs at that Git base. Validation produces a profile and a SHA-256 digest covering the protocol version, ordered columns, target, training rows and held-out rows. The synchronous run repeats validation and checks that digest before fitting. History comparisons require identical split digests. Both source digests and the normalized split digest are available in the report.

**Execution.** A single-use Python process runs in an empty temporary directory with an explicit environment, isolated interpreter mode and the installed evaluator code. Only selected CSV text and evaluation settings cross stdin. Project code and arbitrary model imports are outside this protocol. The process uses one CPU, a 20-second soft CPU limit and a 35-second wall timeout. Admission requires at least 768 MiB available RAM and 1 GiB free disk. CPU mode limits virtual address space to 512 MiB.

**GPU scoring.** Admission checks one NVIDIA device via `nvidia-smi`, at least 512 MiB free device memory and utilization below 90%. The trusted OpenCL kernel scores standardized holdout vectors using double precision. Buffer dimensions follow the row, column and class limits. The worker checks every candidate prediction against the CPU before returning metrics. Driver address reservations preclude the CPU-mode address cap. GPU mode reports peak process RSS and a device snapshot at admission. It provides no hard RAM or VRAM quota.

**Evidence.** A successful run inserts one report under a unique project and experiment ID in `workspace_experiments` in the missions database. It includes training statistics, candidate parameters, per-class results, hardware and measured worker usage. Read and export paths check the report digest and its binding to the requested project and ID. ZIP checksums support local integrity checks. They provide no signature or protection against someone who can replace the data and recompute its hashes. The exported card limits its claims to these fixed algorithms and this split.

## Planned service extensions

The following items extend the local API and CLI.

| Layer | Design | Trigger for adding it |
|---|---|---|
| Local control | Reusable check catalogs, pause and approval controls | Browser submission of trusted projects |
| Storage | SQLAlchemy repository interfaces and migrations, SQLite first, optional PostgreSQL | Multiple supervisors or remote workers need transactional leases |
| Worker queue | Locally claim ready tasks first. Add Redis and Celery for distributed execution if needed | More than one worker host, durable scheduling across hosts |
| Isolation | Rootless containers per task, resource limits, read-only dependency caches, scoped outbound access | Before unattended work on less-trusted projects |
| Planning | Persist explicit review decisions and link multiple proposals to one project | Multi-user review |
| User interface | Compare proposals across missions and filter decisions by reviewer | Multi-user review |
| Integrations | GitLab feature branches, merge requests and CI results. Optional Rocket.Chat notifications through a transactional outbox | Explicit credentials and human approval of external actions |

### Proposed extensions to the API and reliability model

- `POST /v1/jobs` accepts a registered project ID, pinned SHA and validated graph. An idempotency key maps duplicates to a single job. Return HTTP 202 with job ID and event cursor.
- Extend job details with an inventory of bounded, authorized artifact references.
- `POST /v1/jobs/{id}/pause` stops new dispatch. `resume` restores eligible work. `cancel` terminates active workers and suppresses publication. Record the actor and state version for each decision.
- `GET /v1/jobs/{id}/artifacts/{artifact_id}` resolves stored IDs inside a registered project. The service will not accept arbitrary filesystem paths or arbitrary shell commands from a browser.
- A future worker claims a task with a lease, attempt ID and increasing generation number. Heartbeats renew the lease. A stale completion cannot replace a newer result. Persist task success and dependent readiness in one transaction. Retry only transient failures with bounded backoff and a per-project cost ceiling.
- Service storage adds projects, job dependencies, immutable artifacts, approvals, provider usage, leases and an outbox to the existing records. An outbox entry references the exact verified revision and patch. External delivery needs a deduplication key. Approval expires if the target revision or patch changes.

## Delivery sequence and acceptance gates

1. **Local execution, delivered in this package.** Verify offline failure recovery, a two-slot dependency graph and patch replay. The live OpenCode smoke and parallel arithmetic jobs passed on the target laptop.
2. **Reliability on the actual laptop.** The bundled CLI passes the help probe. Detached jobs and manual crash reconciliation work offline. Live CLI events and managed isolated demo checks passed. Evaluate retention and proactive quota management. Explicit retry deadlines are already enforced. Test suspend, abrupt termination and loss of connectivity.
3. **Parallel development hardening.** Bubblewrap verification and isolated worker tests passed. Evaluate per-worker toolchains, provider access and constrained outbound networking. Two real agents ran concurrently on public code. Extend conflict and failure testing.
4. **Local dashboard.** The optional versioned API and Angular client support demo control, event streaming, local draft editing and patch inspection. Registered plans support scoped dispatch. Browser tests exercise loopback access and offline export.
5. **GitLab and notifications.** Create draft merge requests after explicit approval and relay CI outcomes. Verify duplicate delivery protection and least-privilege tokens.
6. **Long-run validation.** Exercise overnight jobs, crash recovery, disk pressure, cost limits and backup restoration. Measure progress, time-to-recovery and intervention frequency before raising concurrency.

### Interface references

- [OpenCode CLI commands](https://opencode.ai/docs/cli/commands/) covers standalone runs, JSON output, agents and model flags.
- [OpenCode permissions](https://opencode.ai/docs/permissions/) describes the permission policy controlled by the local installation.
- [Git worktree](https://git-scm.com/docs/git-worktree) describes detached working trees.
- [OpenRouter model listing](https://openrouter.ai/nvidia/nemotron-3.5-super-vl:free) describes the model and free endpoint conditions.
