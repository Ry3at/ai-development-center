# AI Development Center · project handoff

The December 22, 2026 discussion was titled **OpenCode Overview**. This document records the recovered requirements, decisions and open work. The shared view exposed only the final two user messages directly. Earlier requirements were recovered from prior conversation context, the visible replies and the release files. This is a working summary. The original conversation remains separate.

## What led to the project

1. The initial evaluation covered OpenCode, Claude Code, how OpenRouter can route model requests, and local progress and usage displays. OpenCode is the first worker implementation. Alternative harnesses and plugins were considered.
2. The target model is `openrouter/nvidia/nemotron-3.5-super-vl:free`. Keep the user's long context configuration and existing permissions. Frequent compaction and a small enforced context window interfere with long coding sessions. Keep tuning options minimal.
3. A key failure was the model printing tool-call markup instead of invoking a tool. A worker can also stall, finish early or report success after an incorrect edit. Recognize these separately and use an independent test and patch review before accepting work.
4. The goal is to let several workers make progress in parallel without repeated requests to continue. Give each attempt its own worktree and session. Persist task dependencies, failure reasons, attempt counts and verified results outside the model conversation.
5. The selected design was a self-hosted development center. A deterministic Python supervisor handles resources, scheduling, retries and verification. A planner may eventually propose tasks. The first implementation accepts a trusted manual graph. Start with one or two local workers, keep retry budgets finite and require human review of results.
6. Develop incrementally on the laptop, maintain Git history, preserve settings, test each stage and update architecture alongside code. Use the existing work folder for edits. Avoid replacement archives. Keep private repositories off the public test route. Merges and external integrations require a separate decision.

## Restored baseline

The original installer contained 25 UTF-8 project files, including the architecture, tests, demo and example HTML report. The installation was restored from these embedded file literals without running the bootstrap launcher or opening another development session. Local Git commit `e4eeddf` preserves the original 0.1.0 tree. The standalone installer and local test logs are retained outside Git under `../.import/`. The original ZIP was not downloaded separately.

The baseline ran locally on Ubuntu 26.04.1 with Python 3.14.4. All 29 tests passed. The desktop launcher returned Rune help for the run command. The package's separate CLI supported the required flags. See [verification](VERIFICATION.md) for what was subsequently tested.

## Development sequence

| Milestone | Outcome |
|---|---|
| 0.1 | Local supervisor, dependency scheduling, recovery, worktrees, SQLite, verification and HTML reports. Restored and tested. |
| 0.2 | CLI discovery, runtime checks, detached execution, graceful stop, resume, reconciliation, event timing and provider retry deadlines are implemented. Live model validation passed in dev7. |
| 0.3 | Add container isolation, resource controls and parallel public integration tests. |
| 0.4 | Add a local FastAPI service, event streaming and Angular dashboard with review controls. |
| 0.5 | Integrate GitLab review and CI, then optional Rocket.Chat notifications with explicit approval. |
| 1.0 | Validate long jobs, crash recovery, backup restoration, quota management and disk limits. |

## December 22 runtime checks

The installed CLI ran the public smoke entry point. Its normal log directory was read-only under the session restrictions. With temporary writable data, state and cache directories, the CLI emitted a structured error before its standalone server became ready. The session independently rejected a loopback listener and failed to resolve OpenRouter. These results concern this execution environment. They do not establish an account problem. No live model response was verified.

## Managed execution and isolation · 0.2.0.dev3

Added optional systemd user services with CPU, memory and task ceilings, cgroup-aware worker selection and opt-in Bubblewrap isolation for verification commands. Each managed launch requires visible limits. A job that requires isolation cannot quietly drop it on resume. Ordinary detached mode remains available.

The user reported that OpenRouter is connected in OpenCode. Leave credentials there. The current session blocked OpenCode's log write before it could list providers and also denied local sockets, user manager access and namespace creation. No credential was requested or copied into AIDC. See [verification](VERIFICATION.md) for the limits of testing.

## Persistent local queue · 0.2.0.dev4

The CLI now stores waiting jobs and can run a finite batch in the foreground, in a detached session or under the existing managed service option. The worker requires fresh consent for provider jobs. Cancellation, explicit recovery and the HTML queue snapshot use the same local job records. Three offline jobs passed, including one recovered after its command session ended. Their patches matched and replayed successfully in independent copies.

## Local dashboard · 0.2.0.dev5

Added optional FastAPI and Angular components on a separate development track while live OpenCode and host isolation checks remain blocked. The connected app monitors local jobs and controls offline demos. Its self-contained export displays the latest demo history without running a server. The Angular build and in-process control flow passed. Loopback and an actual browser remain to be verified on a host that permits them.

## Registered projects and task graphs · 0.2.0.dev6

Codex continued development in the original checkout. OpenCode remains the configured coding worker. The project registry pins reviewed task plans and permits a single registration per dashboard session for live execution. A named dispatch command targets one waiting job. The graph inspector is available in both exported demo histories and the connected monitor. The local arithmetic example is registered for inspection. No private project was registered.

## Validation planned at dev6

Start with the public arithmetic smoke task in a network-enabled session with the user's OpenRouter connection and explicit live opt-in. Check the actual JSON event types, the accepted diff, verification outcome and elapsed time. Only after a successful smoke test should the public three-task example be tried with real concurrency. Keep the existing model configuration. Measure rate limiting before increasing worker counts. Verify the managed service and isolated checks with the offline demo in a user session that supports those features. Retention, proactive quota management and full coding-worker isolation remain open.


## Verified planning and monitoring · 0.2.0.dev7

The original 83 tests passed before development. The public OpenCode smoke run, two parallel three-task runs and independent patch replay passed on the configured OpenRouter route. The second graph came from the new planner after review. Local browser tests exercised the connected Angular application and offline export. A transient systemd user unit ran the offline demo with Bubblewrap verification.

The planner turns an explicit goal and allowed targets into a draft using local checks. The browser edits local manifests and the CLI retains registration authority. Authenticated event streaming supplements polling. OpenCode step usage is recorded per worker attempt and planner invocation. Resource admission responds to changing host capacity, disk pressure and an optional per-job input and output token threshold. The default profile and OpenCode settings remain unchanged.

Next work includes durable review history, isolation for coding workers, retention, recovery after host sleep and provider quota testing over longer runs. See [verification](VERIFICATION.md) for observed limits.

## OpenCode specialist workflows · 0.2.0.dev8

The [team guide](TEAMS.md) covers the new coordination layer. AIDC composes independently reviewed streams into a single graph for a single clean repository. Explicit task roles select OpenCode primary profiles, while local gates verify each stream before dependent work begins. Optional independent review can veto publication. Existing manifests retain their original worker. The visual editor, usage summary, run status, and new HTML reports identify assignments.

The interactive launcher includes planning and review commands. Interactive plans can return to AIDC through local validation. AIDC can also create a clean workspace from selected files, deliver verified output files, and render simple documents locally. Global OpenCode agents, commands and credentials remain outside the project.

The public software, documentation and review workflow passed live after a Markdown formatting check was added. The synthetic AI example exercised the full scheduler with local stand-ins. It remains a small reproducibility example. Coding-worker OS isolation, extended load testing and retained-state cleanup remain open.

## Persistent missions · 0.3.0.dev1

The local coordinator now records an objective, numbered plans, approval decisions, notes and results across sessions. A trusted brief supplies the allowed files and checks. OpenCode can propose the task graph, or an operator can import one offline. The coordinator assigns specialists, connects verified prerequisites, routes failed software and AI checks to the debugger within the existing attempt limit, and adds mandatory combined checks and independent review. The operator accepts a specific passed result before delivery.

The [mission walkthrough](TEAMS.md#coordinate-a-mission) covers the new CLI and the visual editor. The connected dashboard shows current mission revisions and links to the job timeline. Revision approval and acceptance stay in the CLI. The public addition mission passed live. A separate synthetic classifier mission exercised data, AI, software and document handoffs with local stand-ins.

Recovery after host sleep, stronger isolation for coding workers, retention policies and extended resource testing remain open. Mission memory is scoped to one objective. The operator initiates replanning and approves each new budget.

## Project memory and resource policies · 0.3.0.dev2

Missions can now reuse operator-selected lessons from the same Git checkout and its history. Ordinary notes remain private to their original mission. The [team guide](TEAMS.md#project-memory-and-mission-policies) includes an offline two-mission example and a [sample policy](examples/team/policy.json).

A trusted policy can select OpenCode models by specialist under the configured provider, limit worker concurrency, and stop further model dispatch at reported usage thresholds. The mission graph shows routing and limits. The job usage view and reports identify each attempt's model. Abandoned jobs can opt into recovery during the next live work batch. A crash test exercised an actual surviving child process and a replacement supervisor.

The existing missions and global OpenCode configuration were left unchanged. Outstanding work includes long-running workload tests, worker isolation, storage retention and live evaluation of distinct specialist models.

## Scoped dashboard management · 0.3.0.dev3

The dashboard can now manage the CLI-selected mission and new missions derived within the session. The [management guide](TEAMS.md#manage-a-mission-in-the-dashboard) covers offline and OpenCode planning, specialist assignments, model selection, budget controls and human decisions.

The server keeps the original checkout, targets, checks and attempt count. New drafts require approval before entering the live queue. Operators can start, stop, resume or cancel eligible jobs and inspect a verified patch before acceptance. The ordinary dashboard retains read-only provider access. Existing missions and global OpenCode configuration were preserved.

Local integration tests covered browser workflows and a real background supervisor using a disposable OpenCode stand-in. The new management path still needs longer live workload evaluation. The CLI remains responsible for creating the initial trusted mission, changing the project scope and delivering accepted files.

## Mission revisions and review history · 0.3.0.dev4

The [managed dashboard](TEAMS.md#revise-and-compare-a-mission) can save changes to worker instructions and prerequisites under the same mission name. AIDC checks for cycles, rebuilds final verification and preserves the earlier revision. Every replacement starts as a draft with its own approval step.

The history panel compares the current plan with any earlier revision and links decisions to job results. After a rejection, failure, cancellation or loss of the linked job, operators can request a new proposal through OpenCode. The planner receives structured outcomes. Private notes and rejection explanations stay local.

The CLI and dashboard share the rules for replacing a draft. A revision saved in one session invalidates older management sessions for that mission. Existing mission records and OpenCode configuration were preserved.

## Cross-mission operations · 0.3.0.dev5

The connected dashboard now has an **Operations** panel for daily model usage, open jobs, recovery eligibility and outstanding work by agent. A session can manage multiple explicitly named missions. The [batch guide](TEAMS.md#schedule-across-missions) explains how to approve each plan, choose the order and inspect progress. Exact job selections survive background and service launch. Unselected jobs keep their place in the ordinary queue.

Optional daily token and reported-cost thresholds cover supervised planning and execution in the same state directory. AIDC defers new calls when the required measurements are missing and can pause an active job before the next model task. Execution remains sequential across jobs under the supervisor lock.

Optional [worker isolation](README.md#isolate-opencode-workers) uses Bubblewrap for planning, editing and review. A real namespace test used a local stand-in, synthetic credential storage and the arithmetic checkout. The installed OpenCode CLI discovered all ten profiles in a separate offline namespace. Existing profile settings and saved missions stayed unchanged.

Open work includes evaluating live provider compatibility inside worker namespaces, controlling outbound traffic, handling long-running workloads and defining how usage accounting should survive history retention.

## Portfolio scheduling and decisions · 0.3.0.dev6

The [portfolio runner](README.md#schedule-due-work) saves priorities and earliest start times for individual approved mission jobs. A separate bounded series can repeat a registered project on the same clean Git revision. The operator chooses a single pass or a foreground watch. The runner honors the existing supervisor lock and daily admission limits. No startup service was installed.

The [Operations panel](TEAMS.md#review-scheduled-work) shows pending decisions and saved schedules. Authorized sessions can schedule, pause and resume work. Checks against the saved revision, registration and schedule version prevent stale controls from acting on replacement work. Mission approval and patch acceptance remain human decisions.

A Chromium restart test uncovered a queued event stream that kept the server open and a tab that retained the old session after a new private URL was opened. Both cases are covered by regression tests. The original classifier draft and public arithmetic result remain at revision 1. No schedules were created in the user's state directory.

Open work includes long-running laptop suspend and recovery tests, provider compatibility inside worker namespaces, restricted outbound traffic and usage retention.

## Dashboard project workspace · 0.3.0.dev7

The [project workspace](README.md#start-a-project-in-the-browser) lets the operator start with an empty project or selected files, preview local inputs, define outputs and assign specialists. Offline drafting is the default. The OpenCode planning option requires separate confirmation. Drafts continue through the existing mission graph, revision history, approval, scheduling and acceptance workflow.

Private Git snapshots live alongside the state directory. Workspace missions use fixed format checks in Bubblewrap. Accepted ZIP downloads include the verified patch and changed files. The original checkout stays at its pinned revision. The CLI remains the entry point for repository trees and custom executable tests.

The [verification record](VERIFICATION.md) covers 162 Python tests and four Chromium suites with disposable fixtures. Remaining work includes trusted project-specific test presets, multi-directory imports and creating a follow-up snapshot from accepted outputs. Live provider compatibility inside worker namespaces remains unverified.

## Advanced project engineering · 0.4.0.dev1

The [December 24 situation report](output/pdf/aidc-situation-2026-12-24.pdf) and [editable HTML](output/pdf/aidc-situation-2026-12-24.html) record the preceding 0.3.0.dev7 baseline. The first 0.4 development build addresses three gaps identified in that assessment.

The [workspace](README.md#start-a-project-in-the-browser) preserves selected relative paths from a folder. A trusted Python test module can verify behavior at each editing attempt and during combined verification. The job timeline shows test counts. In a disposable project the correct syntax of a subtraction implementation passed compilation, but two arithmetic tests failed. The debugger's correction passed all three tests.

An operator can continue from an accepted result in a new local project. AIDC verifies the delivery, commits the patch in a separate clone and records the originating mission and job. No old approval carries forward.

Further work includes reusable team configurations, evaluation of AI models against held-out data, richer office document workflows and long-duration recovery testing. Live provider operation inside isolated worker namespaces remains unverified.

## Reusable team workflows · 0.4.0.dev2

The [workflow library](TEAMS.md#reusable-workflows) adds team configurations for software development, AI engineering, data analysis, documentation and quality assurance. The browser suggests a starting point from the objective and input file types. Selecting or editing a workflow stays local. The operator can define dependencies directly in the workspace before saving a draft.

Custom configurations have numbered revisions. They preserve role assignments, instructions, checks, output paths, dependencies and resource settings. Project files, mission objectives and approvals remain separate. AIDC checks paths, test inputs and allowed models again when creating the destination mission. A saved revision cannot change an existing plan.

A disposable software project exercised design, implementation, independent QA and documentation, combined verification and review through accepted delivery. A separate local check ran the delivered fixture test. The next open area is reproducible AI evaluation against held-out data, including baseline comparisons and verified measurements for model cards.

## Local experimentation and model evaluation · 0.4.0.dev3

The [experiment workspace](README.md#run-a-local-classification-experiment) now validates numeric CSVs from a project snapshot, fits two classifiers and measures them against a majority baseline. Operators can supply a separate holdout or use reproducible stratified splits. Runs record their settings, split, source digests, hardware, runtime, memory use and per-class measurements. The dashboard compares compatible runs and exports model parameters, a generated model card and supporting evidence.

The public example ran through the CLI and Chromium with CPU and NVIDIA OpenCL scoring. The CPU and GPU predictions agreed. An independent JavaScript replay of the downloaded parameters matched the saved confusion matrices. The [verification record](VERIFICATION.md) describes the small sample and its limits.

The evaluator supports fixed numeric classification models. Further work includes independent evaluation of reviewed team-generated training programs, richer office document workflows and long-duration recovery testing.

## Guided software development · 0.4.0.dev4

The workspace now starts with [a natural-language request](README.md#build-your-first-application). OpenCode can ask for clarification or propose the files, specialists and dependencies. AIDC supplies verification rules and saves a draft. The user can review the proposal, approve execution, inspect the patch, run accepted Python outputs and request another change. Manual team setup and local experiments remain available.

Two live public arithmetic missions exercised this path. An initial addition program became a calculator with subtraction and eleven QA tests. The [accepted example](examples/development/) is available for offline use. The workspace also supports local source edits in new Git copies without model access.

The manager currently sees filenames and optional conversation context. Source-aware planning, previews for web applications and dependency-specific build environments remain open.

## Local application runtime · 0.4.0.dev5

The [accepted application controls](README.md#run-an-accepted-application) support Python packages with persistent SQLite and CSV files, isolated pytest runs, local FastAPI requests and offline Angular 22 builds. The project manager now receives guidance on entry points, file dependencies and behavior tests. Running tasks show activity and their idle limits. The management view briefly retries when job completion precedes publication of the result digest.

Runtime files belong to a single accepted job. Longer-lived integrated web services, arbitrary dependencies and automated execution of generated tests before acceptance remain open.

## Pre-acceptance verification and repair · 0.4.0.dev6

New guided Python drafts include [reviewable behavior checks](README.md#check-behavior-before-acceptance). The supervisor runs approved CLI examples and Python suites on the combined implementation before review. A failed check can reopen one implementation for a bounded debugger attempt. The gate runs again from empty temporary data. The timeline, mission review and terminal status show structured results.

An offline replay of a previously generated SQLite application demonstrated the value of independent tests. All 17 generated tests passed on the original project, while three extra regression tests exposed defects. A separate corrected copy passed the revised 17 tests and all three regressions. The existing accepted delivery was preserved.

Automatic repair currently needs a single eligible file owner. Browser-driven acceptance scenarios for generated web applications and multi-file diagnosis remain open.

## Multi-file repair and web verification · 0.4.0.dev7

New guided projects can repair several independently identified files in one verification cycle. Each debugger stays within its own task and the original budget. CLI, pytest, FastAPI and Angular results appear together in the timeline and review. Ordered API checks support SQLite-backed operations with synthetic data. Angular compilation uses the local offline toolchain.

The public repository is [Ry3at/ai-development-center](https://github.com/Ry3at/ai-development-center). Workspace jobs and provider credentials remain local. Generated web applications still need separate end-to-end browser verification before deployment.

## Interactive application workspace · 0.4.0.dev8

Accepted Angular applications can [run inside the dashboard](README.md#launch-an-angular-and-fastapi-app) with an optional connection to a selected FastAPI module. The CLI and connected requests share versioned data within the delivery. Users can inspect saved SQLite tables, describe the next change, and open a separate project with the request ready for review.

The browser test went through two accepted missions, including a follow-up that reused unchanged frontend and API files with a new data store. The pre-acceptance gate still checks frontend compilation and API behavior separately.

## Unified project workspace · 0.4.0.dev9

The [development workspace](README.md#work-on-an-existing-project) brings the file explorer, editor, OpenCode project manager, application preview and agent activity together. Users can inspect the complete accepted project, including unchanged inputs, and switch back to the original snapshot. A file reference adds only its path to a draft.

Editing an accepted file creates one independent project with separate commits for the verified delivery and the local change. Preparing a follow-up copies the verified files and carries the unsent request into the new workspace. Both actions stay local.

## Continuous editing and testing · 0.4.0.dev10

The [project editor](README.md#edit-test-and-ask-questions) keeps several files open, creates new files and reviews changes together. Users can run a selected pytest suite against unsaved changes and save the complete set as one local commit. The same highlighted diff viewer displays verified agent patches before acceptance.

The OpenCode project manager can answer questions without drafting a mission. A user can explicitly attach saved files for one question, review the disclosure and decide whether to share conversation history. The existing plan, worker and acceptance approvals remain separate.

## Autonomous development loops · 0.4.0.dev11

Guided plans can now [set limits and choose when to pause](README.md#run-a-development-loop). Automatic mode coordinates repairs within the reviewed limits. Checkpoint mode records a pending decision for the failed verification attempt, lists the files and releases the supervisor until the operator approves and resumes or cancels.

The run monitor shows active time, reported model usage, repair history and the current phase. A fresh verification pass and independent review remain mandatory before the operator can accept a result. The original source project stays unchanged across failed, cancelled and successful attempts.

## Persistent project memory · 0.4.0.dev12

The workspace now supports [searchable notes](README.md#manage-project-memory) for goals, decisions, conventions, issues and implementation details. Users can draft notes from a conversation or the project's implementation history. Saved copies and accepted follow-ups inherit independent notes.

The browser ranks relevant notes locally and shows the size and contents of a selection before sharing. The supervisor checks each version before contacting OpenCode. A mission retains the versions used during planning for review, live replanning and approved editing workers.

## Dynamic specialist teams · 0.4.0.dev13

The [guided workspace](README.md#coordinate-a-specialist-team) now builds a reviewable specialist team from the OpenCode proposal. AIDC uses file names and roles to assign specialist work and fill missing prerequisites. Operators can adjust assignments and dependencies in a new draft before approval. Python test suites stay with QA.

The supervisor prioritizes ready work on the longest dependency chains. Independent tasks can use two workers within the approved limits. A debugger can take over eligible failed attempts. The workspace shows the change of specialist, and downstream workers receive the verified result with its actual author role.

## Multi-mission project management · 0.4.0.dev14

The [project roadmap](README.md#plan-a-project-across-multiple-missions) stores an ordered backlog with milestone labels and accepted history. Users can write requests themselves or review a proposed breakdown from OpenCode. A guided mission tracks one item across revisions.

After acceptance, the workspace can pause after each item, pause at milestone boundaries or automatically prepare the next local project. The next mission starts from the verified files. Operators retain control over sharing, execution and acceptance.

## Supervised milestone execution · 0.4.0.dev15

The [supervised run](README.md#run-a-supervised-milestone) option authorizes a bounded sequence of roadmap requests. Users can run one item through independent review or authorize automatic acceptance and progression within a single milestone. Guided development remains available for reviewing every draft.

The workspace monitors progress, shared model usage, repair attempts and the current project. A stop request interrupts execution while preserving accepted work. Questions, budget limits, missing required usage and failed reviews halt progression.

## Local project map and planning context · 0.4.0.dev16

The [project map](README.md#explore-a-project-before-planning) connects saved files to their symbols, imports and related tests. Developers can search by name, follow links and compare the files matching a planned change. Markdown, CSV and JSON outlines support documentation and data work.

The operator can preview and approve individual outlines for a question or initial plan. The team coordinator can use selected imports to fill missing handoffs while preserving explicit dependencies. Supervised milestones continue to plan from the request and file inventory.

## Change impact and regression planning · 0.4.0.dev17

The [plan review](README.md#review-change-impact) now traces affected files and explains how related tests were found. It shows which suites and examples are already scheduled, identifies gaps and flags incomplete maps. Both manual and guided workspace plans use the same local analysis.

When a planned file imports another file in the same plan, the operator can preview missing prerequisites in the revision editor. Conflicting suggestions stay out of the preview. Saving and approval remain separate decisions.

## Draft execution forecast · 0.4.0.dev18

The [execution forecast](README.md#forecast-a-draft) compares one and two workers, shows how suggested prerequisites affect parallel work and reports current capacity. The operator can compare estimated first-pass usage with mission, job and daily limits. Estimates draw on verified attempts from accepted work on matching roles and models.

The verification view offers task-specific guidance for software, AI, data, tests and documentation. Choosing a suggestion opens an unsaved revision. The original automated checks and approval process remain in place.

## Regression planning and verification · 0.4.0.dev19

Guided Python development can now [propose QA tasks and compare test results](README.md#compare-python-tests-before-and-after-edits). Operators can run protected suites on the saved project before approving changes. The dashboard identifies newly failing and missing tests even when the passing count looks unchanged. Each repair is checked against the same starting point.

Two public starter projects exercise the software and AI workflows. Their offline delivery tests check a temperature conversion and a nearest-centroid classifier with extra cases withheld from the workers.
