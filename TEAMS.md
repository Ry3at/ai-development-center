# Running specialist teams with AIDC and OpenCode

Use AIDC to coordinate the job. Use OpenCode to plan, edit, or review individual assignments. AIDC records each attempt in SQLite, validates dependencies, runs trusted checks and leaves the final patch for your review. Everything in the first walkthrough runs locally until you explicitly opt into inference.

## Coordinate a mission

Use the [offline quick start](README.md#start-a-mission) to create the **lab** mission. Its [brief](examples/team/brief.json) gives the objective, each editable file and its trusted checks, optional role assignments and final checks. The [proposal](examples/team/proposal.json) contains only worker instructions, task IDs, file assignments and dependencies. AIDC supplies the checks and specialist profiles. Each mission covers one clean Git revision and up to 30 target files. Keep trusted checks outside the editable targets.

To use the OpenCode planner instead, replace `--from-opencode examples/team/proposal.json` in the create command with `--live` when you have permission to send the goal, relative file names and roles. The planner works in an empty directory. Interactive OpenCode proposals use the same JSON array format. Reserve `mission-check` and `mission-review` for the coordinator.

**Review and revise.** AIDC saves the initial plan as revision 1. Check the actual prompts, file ownership, dependencies, commands and model before approving. Omit the optional roles map to let AIDC infer roles from file names. Provide a complete map for ambiguous targets such as metrics or model configuration.

```bash
./local mission list
./local mission show lab --revision 1
./local mission note lab "Compare reported counts to the holdout checks."
```

In **Plan editor**, open the exported manifest, adjust worker instructions or dependencies, then choose **Download plan**. Import the download locally with the current revision number.

```bash
./local mission replan lab 1 --from-editor "$HOME/Downloads/aidc-plan.json"
./local mission show lab --revision 2
```

The previous draft remains in history as `SUPERSEDED`. All targets must still appear once with their original roles and checks. Preserve the final verification and review tasks. If dependencies change which tasks finish each branch, update the prerequisites of `mission-check` to include every branch tip. AIDC rejects changes to the trusted policy. A different objective, checkout revision, role map or set of checks needs a new mission.

**Authorize execution.** The next example assumes revision 2. Substitute the current draft number and the exact printed job ID. Use these commands only for trusted projects you may share with the provider. Workers can read the checkout and receive previous check diagnostics. The reviewer receives the objective and complete prerequisite diff. To isolate check commands, specify `--isolate-checks` during creation. [Worker isolation](README.md#isolate-opencode-workers) is a separate profile setting.

```bash
./local mission approve lab 2 --live
./local dispatch JOB_ID --live
./local status JOB_ID --events
./local mission show lab
```

Approval queues a job eligible for any subsequent `work --live` batch. Targeted dispatch starts just that job. The **Missions** panel shows the latest graph and links to the run. The timeline and usage view show which agent handled each attempt. A failed software or AI check routes the next remaining attempt to the debugger on a fresh worktree. Only verified inputs reach downstream tasks. A local integration gate and a separate tool-disabled reviewer must pass before final verification.

**Decide on the result.** Open **Patch** and inspect the local check records and reviewer verdict. Only the exact passed job can be accepted. Acceptance records the decision. Delivery replays verified patches and writes changed files to a new folder. The source checkout stays untouched.

```bash
./local mission accept lab JOB_ID
./local deliver JOB_ID .aidc/lab-delivery
```

For a draft or a result awaiting acceptance, use `./local mission reject lab 2 "Reason for review"` to decline it. After rejection, failure, cancellation or loss of the linked job, request a new draft using `./local mission replan lab 2 --live` or import a replacement with `--from-opencode FILE` or `--from-editor FILE`. Live replanning adds the previous graph, stage status and attempt reason codes to the original planner input. Notes and rejection text stay local. Use the editor to translate your feedback into specific instructions. Each revision needs fresh approval. Resume an interrupted job with `./local resume JOB_ID --live` to keep its spent attempts.

## Dashboard projects

Launch `./local dashboard --workspace`. The [guided walkthrough](README.md#build-your-first-application) starts with a development request. Choose **Manual setup** for the [explicit team workflow](README.md#start-a-project-in-the-browser). This session can read all dashboard project inputs, manage their missions and authorize provider calls. Other missions retain the ordinary monitor view. Use a separate `--manage NAME` session for individual trusted mission controls.

In guided Python development, review the [behavior checks](README.md#check-behavior-before-acceptance) before approval. The manager proposes CLI examples and FastAPI requests. AIDC selects existing and new Python suites and detects Angular entry points. Multiple failed checks can reopen several tasks in one gate retry. When a check identifies an eligible implementation, the debugger receives the candidate and the other completed files. It may edit only the reopened file. The original task and the verification gate each need a remaining attempt. Replanning and revising the same mission preserve its checks. Request a new proposal in the workspace to change the examples.

- **Inputs.** Select up to 64 nonempty visible files with distinct relative paths. For folder intake, the browser lists files locally and starts with none selected. Filter the list and tick the files to import. The folder name is stripped. Hidden entries, common dependency directories and reserved agent configuration are omitted from the picker. Individual files import at the top level. Each must fit in 8 MiB. Both the uploads and extracted text must fit in 16 MiB total. Source and data files use UTF-8. DOCX, ODT and text PDF inputs become plain text with an extra `.txt` suffix. PDF intake needs `pdftotext`. Formatting, images and macros are excluded. Check the first 32 KiB using the preview. Only select trusted files without secrets.
- **Storage.** The local launcher keeps private Git snapshots in `.aidc/aidc-workspaces/PROJECT_ID`. A project has one fixed base. Import another project or continue from an accepted result for a different starting point. Changing projects clears the unsaved form. Saved missions persist across sessions. AIDC checks the original checkout before planning, approval and delivery.
- **Outputs.** Assign up to 12 output paths. Use forward slashes and consistent capitalization. Each path may have up to 16 components and 200 UTF-8 bytes. Hidden paths and agent configuration are excluded. For example, assign `train.py` to **ai** with the Python check, `metrics.json` to **data** with the JSON check and `report.md` to **documents** with the text check. In **Revise plan**, make a report depend on the tasks that produce its evidence. Only assigned files can appear in the patch. Workers may read any input in their snapshot.
- **Verification.** Bubblewrap is required for workspace checks. The fixed checks read nonempty UTF-8 files up to 8 MiB and optionally compile Python without execution, parse JSON or check CSV column counts. The separate **Python tests** option runs a selected suite as described below. Use a trusted CLI brief for other commands, dependency environments or existing Git checkouts. OpenCode worker isolation is a separate configuration option.
- **Models and cost.** Extra choices require `--allow-model PROVIDER/MODEL` at launch. Existing missions retain their pinned routes. Guided planning sends the request, file inventory and any included context to the configured default model. Manual live planning sends the objective, output names and assignments for a new plan. Include any input references it needs explicitly in the objective. Confirming a live plan may incur charges. The mission thresholds cover job calls. The daily limits also cover planning.
- **Delivery.** Inspect the full result before accepting. AIDC replays the patches and checks the accepted digest before creating the download. Unchanged inputs stay out of the ZIP. Keep your original files and review generated code before running it.

### Reusable workflows

Open a project in `./local dashboard --workspace` and choose **Manual setup**. The library suggests a team using English keywords in your objective and extensions of input files. This recommendation runs locally. You can always select a different team. All five built-ins use format or syntax checks and end with combined verification and an independent reviewer.

| Workflow | Task sequence | Default worker limit |
|---|---|---|
| Software development | Architect designs an interface. Software implements it. QA and documents independently prepare tests and usage instructions. | 2 |
| AI engineering | Data describes the schema. AI prepares separate training and evaluation programs. Documents prepares a model card. | 1 |
| Data analysis | Data profiles the inputs and writes an analysis program. QA checks assumptions. Documents reports evidence and limitations. | 1 |
| Documentation | Documents prepares an outline and guide. QA checks claims against inputs. | 1 |
| Quality assurance | QA creates a test plan and regression tests. Operations writes a runbook. | 1 |

**Apply and adapt.** Inspect every path, especially those that match an existing project file. Applying selects offline planning, preserves the mission ID, title and objective, and loads the roles, checks, explicit model routes and worker limit. The form keeps the lower of two token thresholds and the lower of two cost thresholds. These values remain editable until saved. The supervisor still applies global admission limits. If a model is unavailable, reopen the workspace with the appropriate `--allow-model` option. Replace a missing trusted suite with an approved input in the destination project.

**Set the order.** An output can depend on any earlier output. Use the prerequisite buttons to select which verified changes a worker receives. Removing an output drops its links and renumbers the remaining dependencies. Use **Revise plan** for more general dependency edits after saving a draft. Blank instructions use the current objective. The optional `{{objective}}` placeholder inserts it once alongside specialist instructions. Switching to live planning asks OpenCode to generate fresh instructions and dependencies after confirmation. The planner receives only the objective, output names and roles.

**Save for another project.** In offline mode, expand **Save team as workflow**, supply a lowercase ID and optional description, then choose **Save workflow**. Review your instructions for project-specific or sensitive text before confirming. The workspace token can read saved instructions. Output paths, check types, trusted suite names, instructions, dependencies, specialist roles, worker limits, usage thresholds and explicit model routes are reusable. The library stores no file bodies, checkout location, mission ID, objective field, job or approval. Any literal project details you type into the instructions or description will persist.

**Reuse revisions.** Select your saved team to preview the latest revision. Enter a previous number and choose **View revision** to recover an older configuration. **Save new revision** adds a version to the current workflow. If another session saved first, refresh the library and review the current revision, or choose a fresh ID for a separate copy. Built-ins are read-only. Mission review shows the starting workflow ID and revision. Existing missions retain their own checked task graph and settings.

**Test coverage.** The default teams can write code and tests. They do not automatically execute newly generated test files, train models or establish empirical results. Choose a trusted suite for functional verification. Review generated tests before using them as trusted inputs in a later project.

**Measured AI results.** For numeric classification, open [Experiments](README.md#run-a-local-classification-experiment) on the workspace snapshot. This runs the built-in majority, nearest centroid and Gaussian naive Bayes models. The resulting card describes only those runs. A team-written training script still needs separate execution and verification before you can claim results for it. To evaluate CSVs produced by a team, first continue from its accepted result into a new workspace.

### Verify behavior in the workspace

Use a trusted input named `test_*.py`, for example `tests/test_math.py`. The suffix after `test_` may contain letters, numbers and underscores. Choose **Python tests** on the output under test. Leave the suite unassigned. The plan pins the check to that output and disallows making its suite editable, even by another task. The [example walkthrough](README.md#try-a-functional-test) uses three arithmetic cases.

AIDC compiles the target, loads the selected module with Python's standard-library `unittest` and runs it against a read-only checkout in Bubblewrap without network access. The project root is on the Python import path. Temporary files can use `/tmp`. Third-party site packages are disabled. The suite needs to exercise the intended output. Treat the suite and project code as executable, and review both. Isolation does not guarantee truthful results from malicious code.

The test runs after its worker and again at the combined gate, review and final verification. Add prerequisites for other files that a worker's tests need. Failures, errors, unexpected successes, skips, expected failures, zero tests and missing completion records block success. **Timeline** shows counts for each run. Failure feedback for these checks includes counts or an incomplete-test message. AIDC discards the raw test stream. Model access to the project remains subject to your job approval.

### Continue after acceptance

Choose **Continue from accepted result**, supply a fresh project ID and choose **Create follow-up project**. AIDC checks the mission, revision, job and accepted digest. It clones the original local repository, removes the remote, applies the verified patch and commits it in the new copy. The new project preserves unchanged files and directories and links to the accepted mission. The old project stays pinned. Existing jobs, budgets, schedules and approvals do not transfer. The new project must fit the 64-file and 16 MiB limits. A ZIP download remains available separately.

## Manage a mission in the dashboard

Start with an existing trusted mission. The [quick start](README.md#start-a-mission) creates **lab** offline. Use the complete private URL printed by the launcher.

```bash
./local dashboard --manage lab
```

The **Missions** panel opens on the first selected mission. Each mission named with `--manage` and the new missions derived from it in this session have management controls. Other missions retain their read-only graphs. Closing the server ends its authorization. A saved draft or running job persists. Start a new session with the desired mission name to return to it.

1. Choose **New mission**. Supply a unique lowercase name, title and objective. The dashboard reuses the template's clean Git commit, target files, check commands, attempt count and check isolation. It leaves out previous lessons and private notes. Use the CLI for a new checkout, target catalog, lesson selection or verification policy.
2. Choose **Use current tasks** for local drafting. Edit the assigned specialists and worker instructions. Existing dependencies stay in place. Alternatively, **Plan with OpenCode** asks the selected planner to regroup the same targets and choose dependencies. It sends the objective, relative paths and role map and can incur separate charges. Neither option starts workers.
3. Set concurrency, token and reported cost thresholds. A child can tighten existing limits. The interface defaults to one worker when the parent has no worker limit. Recovery can be enabled only if the parent permits it. The model menus offer the configured default and the launch mission's selected routes. Add approved options by repeating `--allow-model PROVIDER/MODEL` at launch. Each model must use the configured provider. Verify access, price and data handling before use.
4. Save the draft, then select **Review plan**. Verify the commit, attempt count, model routes, editable files, dependencies, prompts and exact command arguments. A review of a mission with selected lessons shows their IDs. Read the text with `./local mission show NAME` before approval. To decline a plan, enter a local reason and select **Reject revision**.
5. Check the acknowledgement and confirm **Approve and queue**. A later `work --live` batch may claim this job. To dispatch it directly, select **Start live job** in its job summary. Workers can read the checkout and receive diagnostic output. The reviewer receives the objective and diff. Only authorize content the configured models may process.
6. Monitor **Timeline**, **Events**, **Usage** and **Patch**. A waiting job can be cancelled. Request a cooperative stop for an active job and use **Resume live job** for an interrupted one. Attempts already made count toward the original limit. A job that requires the systemd user service needs `./local resume JOB_ID --live --service`.
7. Choose **Manage** for the selected job, then **Review result**. Inspect the complete verified diff and either accept that result or reject the revision with a reason. Deliver accepted files from the terminal with `./local deliver JOB_ID NEW_FOLDER`. No browser action applies, commits or publishes a patch.

### Revise and compare a mission

Select **Revise plan** on a draft to edit worker instructions and prerequisites locally. The editor disables dependencies that would create a cycle. **Save revision** keeps the mission name and records the previous draft as `SUPERSEDED`. AIDC rebuilds the final verification step to cover every branch. Saving leaves the new draft unqueued. Use **New mission** to change assignments or budgets.

After rejection, failure, cancellation or loss of the linked job, you can edit locally or choose **Replan with OpenCode**. Confirming replanning discards unsaved edits and sends the original goal, targets, roles, any selected lessons, previous task graph, state and attempt outcomes to the planner. Notes and rejection text stay local. Planning may incur charges outside the execution budget. To give the workers specific feedback from a rejection, edit the new draft before approval.

Choose **History** to see decision times, unsuccessful attempts and budget stops. Expand an earlier revision and choose **Inspect job** to open its job when available. **Review plan** automatically compares the latest two revisions. Use **Compare with** to select an earlier one. AIDC matches tasks by ID, so a renamed task appears as a removal and an addition. Check the changes before approving a fresh execution budget.

If you revise through the CLI or another dashboard session, restart the dashboard to authorize the new revision. The standalone **Plan editor** and `mission replan --from-editor` remain available for file-based editing.

### Schedule across missions

For two trusted missions, use `./local dashboard --manage FIRST --manage SECOND` with their actual names. Each mission keeps its own model choices and resource limits. Extra routes supplied with `--allow-model` apply to all named templates and must use their configured provider.

1. Review and approve each revision separately. Approving immediately makes that job eligible for a general live batch. Avoid running an unrestricted `work --live` while preparing a selection.
2. Open **Operations**. The workload table groups outstanding tasks by assigned specialist. Ready tasks have met their prerequisites. They may still need a free worker slot, budget or provider access. Inspect individual jobs to see their graph, attempts and events.
3. Use **Select** in the order you want jobs to start. Choose **Remove** and select again to move an item to the end. You can select up to 32 jobs. Confirm **Start live batch** after checking the exact mission names, revisions and job IDs. Closing the dashboard leaves a launched batch running.
4. Inspect the jobs after launch. A job can stay queued if its checkout changed or resources, isolation or model access are unavailable. A failed job can leave later work eligible. A stop request on the active job interrupts the batch. Remaining queued jobs keep their original approval.
5. After a supervisor crash, use **Select recovery** only for an abandoned job with recovery enabled. The supervisor must be idle and the old worker lock released. The selection preserves the spent attempts. For a deliberate stop, use **Resume live job**. Jobs requiring the user service still use the CLI.

The equivalent ordered CLI batch is `./local work --live --pick JOB_B --pick JOB_A`. For recovery alone, use `./local work --live --pick recover:JOB_ID`. Omitting every `--pick` restores the full queue snapshot in submission order. Use a separate [portfolio pass](README.md#schedule-due-work) to restrict a run to due schedules.

[Daily limits](README.md#daily-limits-across-missions) apply across all managed sessions that use the same state directory. A new approval or a fresh execution budget leaves the day's totals intact.

### Review scheduled work

Open **Operations → Decisions needed** to find drafts awaiting plan approval and completed mission patches awaiting acceptance. Choose a mission to see its current revision. Read-only sessions show the graph. Use a session launched with `--manage NAME` to review the plan or result and record a decision.

To defer an approved mission, choose **Schedule** in Operations. Higher priorities run first in a portfolio pass. Use **Edit schedule** to change the time or priority. Pausing keeps the job queued and blocks direct starts. A schedule change in another session requires reopening the form before saving. To prevent a general batch from claiming a job before you finish scheduling it, keep that batch stopped until the schedule is saved.

For recurring work, use a reviewed registration and an explicit run count. **Schedule project** appears in an authorized `--live-project NAME` session. Check the commit, model, number of attempts per task, interval and total run count. Every occurrence can incur charges. A fresh job receives a fresh attempt budget. No scheduled action approves a mission draft, accepts a result or delivers a patch.

Use `./local portfolio list` before starting the [foreground runner](README.md#schedule-due-work). This runner covers the entire state directory, including schedules from other dashboard sessions. Closing a dashboard leaves saved schedules in place. To suspend a schedule, use the pause control or `./local portfolio pause SCHEDULE_ID`. Stopping an active job is a separate action.

## Project memory and mission policies

A mission note stays with its mission. A **lesson** is guidance that you choose to make reusable across missions. Use concise, non-sensitive text and keep secrets out of the command line. The following example continues the offline **lab** walkthrough.

```bash
./local mission remember lab "Keep holdout cases separate from training data."
./local mission recall .aidc/mission-lab
```

Recall lists local revisions, outcomes, failed attempts and lessons for the same checkout path at the current commit or an ancestor. It requires a clean checkout. It omits ordinary notes, rejection explanations and raw model or check output. A different clone or an unrelated branch history cannot supply a lesson. Use the printed numeric lesson ID in place of `ID` below.

```bash
./local mission create lab-next .aidc/mission-lab examples/team/brief.json \
  --context ID --policy examples/team/policy.json \
  --from-opencode examples/team/proposal.json
./local mission show lab-next
```

This saves an offline draft. Select up to eight distinct lessons within 8 KiB by repeating `--context`. AIDC copies the selected text into the mission snapshot. Live planning, replanning and editing for that mission can send this text to the provider. The reviewer receives the objective and diff. Selected lesson text can also appear indirectly in generated results. The mission list shows the number of selected lessons. The authorized review view also lists their IDs.

The [sample policy](examples/team/policy.json) keeps the default model. To choose different models, add an optional `models` object keyed by specialist name. For example, `"models": {"review": "openrouter/nvidia/nemotron-3.5-super-vl:free"}` routes reviews through that specific model when the configured provider is OpenRouter. Confirm availability and permitted data use for each selected model. AIDC checks the identifier and provider locally. It does not test availability until a live call.

| Policy field | Effect |
|---|---|
| `models` | Select any subset of the ten specialist profiles, including `planner`, `debug` and `review`. Use the same provider prefix as the configured default. Unlisted roles use the default. Local gates use no model. |
| `workers` | Cap concurrency at one or two. Lower host and profile limits still apply. |
| `token_limit` | Stop starting new model calls once reported input plus output reaches this positive integer. |
| `cost_limit_usd` | Stop starting new model calls once OpenCode's cumulative reported cost reaches this positive dollar amount. |
| `recover_abandoned` | Allow the next live work batch to reclaim an abandoned job. Defaults to false. |

**Budget behavior.** Thresholds apply to one approved execution, including retries, debugging and review. Planning and replanning are separate invocations. In-flight and parallel calls may overshoot the thresholds. Provider billing can differ from reported cost. Use one worker to reduce concurrency. Missing required metrics or an interrupted model attempt blocks further model dispatch under a mission threshold. A local gate can still run. If another model call is required, the job fails with `TOKEN_LIMIT`, `COST_LIMIT` or `METER_UNAVAILABLE`. Inspect the **Events** and **Usage** tabs or `./local mission show NAME`. A new revision needs fresh approval and gets its own execution budget. The separate profile-wide `job_token_limit` retains its existing pause and resume behavior.

**Recovery behavior.** With recovery enabled, `./local work --live` can pick up an abandoned pending, running or verifying job as part of the ordinary queue batch. It can also dispatch other approved jobs. There is no resident service or automatic model call on startup. AIDC rechecks the approved revision, configuration, worker lock and service requirements. It preserves completed patches and spent attempts. A stop request or an explicitly interrupted job needs manual attention. Use `./local reconcile` followed by targeted `./local resume JOB_ID --live` for manual recovery. Check for surviving processes and leftover scratch directories after an abrupt termination.

## Prepare a software and AI workflow

Run from the AIDC checkout. Choose fresh paths for new workspaces and output files. This checkout already has the prepared example at `.aidc/experiment-workspace` and `.aidc/experiment.json`.

```bash
./local doctor --runtime
./local agents --check
./local intake .aidc/lab examples/team/inputs/verify.py
./local compose examples/team/workflow.json --output .aidc/lab.json
./local dashboard
```

Open **Plan editor → Open manifest** and choose `.aidc/lab.json`. Select a node to see its inputs, downstream tasks, role, file list, instructions and checks. The dropdown lets you reassign work. The descriptions explain each role. Review executable checks and prompts. Save any edits using **Download plan**. Keep the final manifest outside the target checkout.

The example uses a synthetic one-dimensional nearest-centroid classifier. The [workflow](examples/team/workflow.json) combines [experiment tasks](examples/team/experiment.json) and a [publication task](examples/team/publication.json) on one clean revision.

| Stage | Owner | Deliverable or decision |
|---|---|---|
| 1 | Data and AI workers in independent trees | Four labeled CSV rows and a Python classifier |
| 2 | Software worker | JSON counts for a separate four-case evaluation |
| 3 | Local experiment gate | Check the data, model behavior and evaluation counts together |
| 4 | Document worker | A Markdown model card with the verified result and limitations |
| 5 | Local publication gate | Check the model card |
| 6 | Independent reviewer | Approve or reject the combined changes |
| Final | AIDC | Replay all four patches once and run the complete verification suite |

The small synthetic evaluation exercises the workflow. It gives no evidence of real-world model quality.

### Execute after review

The following example assumes the unmodified lab paths above. Substitute your downloaded manifest if you edited it. Registration pins the clean commit, model route, worker configuration and exact reviewed graph. A new registration needs a fresh name.

```bash
./local project add lab .aidc/lab .aidc/lab.json
./local project list
```

Only authorize provider use for approved material. The configured free route may receive repository data, prompts, diffs and failure excerpts. Never include API keys in files. For the connected interface, launch `./local dashboard --live-project lab` and use **Projects → Queue project job** followed by **Start live job**. For the terminal, run the following commands instead. Replace JOB_ID with the returned identifier.

```bash
./local project queue lab --live
./local dispatch JOB_ID --live
./local status JOB_ID --events
./local usage
./local deliver JOB_ID .aidc/lab-result
./local render .aidc/lab-result/model-card.md .aidc/lab-result/model-card.docx
```

`deliver` requires a passed job. It uses the original clean source revision. If the checkout moved, supply `--source /path/to/clean-copy` at that exact commit. AIDC verifies the combined diff against the stored result before writing regular files to a **new** directory. Deletions remain in the patch. Delivery copies file contents with private permissions. Apply the reviewed patch separately to preserve Git modes and deletions. The registered checkout stays unchanged.

## Choose a role

Omit the optional task `role` to retain the existing OpenCode `build` behavior. Use a short role name in the manifest, for example `"role": "ai"`. The CLI adds the `aidc-` prefix for the corresponding native agent.

| Role | Assignment |
|---|---|
| `architect` | Design records, contracts, migration plans and constraints |
| `software` | Implementation, interfaces and integrations |
| `ai` | Model code, reproducible training and evaluation logic |
| `data` | Schemas, transformations, data quality and provenance |
| `qa` | New tests with independent checks outside the editable targets |
| `debug` | Failure analysis and focused fixes |
| `documents` | Evidence-based documentation, guides and model cards |
| `operations` | Local build, configuration and automation files |
| `review` | Tool-disabled independent assessment of prerequisite text changes |
| `gate` | Local verification only, with no OpenCode call |

The separate `aidc-planner` proposes the graph. It cannot appear as a task role. New editing profiles deny shell, subagent, question, web fetch, web search and external directory actions. The supervisor owns checks and concurrency. The review and specialist planning profiles deny tools. Agent configuration, plugins and permissions belong to OpenCode. A worktree and an agent profile do not provide OS isolation. Use only trusted inputs, profiles and repositories.

Every editing task needs a unique ID, prompt, at least one exclusively owned target, prerequisite list and check commands. Checks must detect real defects independently. A QA task can edit its assigned test files, so keep acceptance tests outside its ownership. A gate or review task needs at least one prerequisite, an empty files list, a nonempty prompt and checks. Gate prompts describe their purpose. Reviewer prompts specify acceptance criteria.

A reviewer sees the full prerequisite text patches, limited to 64 KiB in total. Binary and unsupported diffs fail closed. An explicit rejection ends that review without trying for a different decision. Inspect the private `JOB_ID/TASK/ATTEMPT/review.json` in the jobs folder. Treat the reason as untrusted model text. Correct the task and resubmit after review. Local checks and human review still matter.

## Plan interactively or automatically

**Interactive OpenCode.** Run `./local opencode` from a terminal. It opens the compatible CLI in a new Git workspace under the private state directory's `interactive/` folder. This workspace has its own agents and commands and contains no registered source. It persists after exit. Verify the selected model before sending anything. Interactive sessions use OpenCode's settings and are outside AIDC's attempt, quota and usage accounting.

1. In a second terminal, run `./local plan examples/team/brief.json --print-request`. Inspect the goal, filenames and role assignments.
2. In OpenCode, use `/aidc-plan` with that request. Save the returned JSON array to a file such as `.aidc/reply.json` in the AIDC checkout. The command proposes work and cannot write the reply to disk itself.
3. Run `./local plan examples/team/brief.json --from-opencode .aidc/reply.json --output .aidc/imported.json`. This offline command validates the proposal, assigns roles and attaches the original local checks. Inspect the draft before registration. Interactive `/aidc-review` provides advisory feedback on supplied text. It cannot mark a supervised job passed.

**Automatic OpenCode planning.** Run `./local plan examples/team/brief.json --live --output .aidc/planned.json` for one model invocation. The brief maps each target to an editing role and a set of trusted checks. These choices remain local policy. The model receives the role assignments, goal and filenames. Its response must contain only task IDs, prompts, dependencies and allowed filenames. Checks and roles cannot be supplied in the response. A brief without a roles map retains the original `plan` agent. Planning and composition are separate options. Use a reviewed draft as a stream manifest to add stream checks and final review.

**Use the profiles elsewhere.** Run `./local agents --export NEW_DIRECTORY` to write the [OpenCode agent profiles](https://opencode.ai/docs/agents/) and [slash commands](https://opencode.ai/docs/commands/) under a fresh `.opencode` directory. AIDC does not install global settings, change your existing agents, or copy credentials.

## Compose workstreams

A workflow has a title, one to sixteen streams, final checks and optional review criteria. Each stream has a unique ID, a relative path to a trusted manifest and a list of prerequisite stream IDs. Keep all streams on the same project and base. AIDC prefixes task IDs with the stream ID and a hyphen, joins the leaves through a local gate and connects each downstream root to all required gates. Only verified ancestor patches pass between tasks. Separate streams can progress independently within the existing worker limit.

The compiled manifest is subject to the same 32-task limit, including gates and review. IDs must fit 40 characters after prefixing. Target ownership must remain disjoint across streams. Changing a source manifest does not update an already compiled or registered plan.

## Work with files outside Git

`./local intake NEW_FOLDER FILE...` creates a local Git project from selected individual files. It accepts visible regular files up to 8 MiB each, at most 64 items and 32 MiB of total text. Duplicate basenames are rejected. UTF-8 files such as Python, JSON, CSV, Markdown and logs retain their bytes. DOCX, ODT and text PDFs become files ending in `.txt`. Inspect the converted text for omissions and private material before any model call.

This is text extraction. It does not preserve layout, comments, images, formulas or tracked changes. Scanned PDFs require OCR elsewhere. `pdftotext` is needed for PDF intake. `./local render INPUT.md OUTPUT.pdf` or `OUTPUT.docx` uses headless LibreOffice Writer with a separate temporary profile. The renderer supports paragraphs, simple headings, inline code and fenced code blocks. It escapes raw HTML. Rendered copies are derived artifacts, outside the verified patch. Inspect them before sharing.
