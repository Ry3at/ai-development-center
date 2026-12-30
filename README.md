# AI Development Center · 0.4.0.dev19

Describe a software or AI project in the browser. AIDC uses OpenCode for planning, implementation and independent review. The local supervisor runs checks, manages retries and preserves your original files.

## Build your first application

From this configured checkout, run `./local dashboard --workspace` and open the full private URL printed in your terminal. Keep the terminal open. See [dashboard setup](#open-the-dashboard) on a fresh machine.

1. If an existing project is selected, choose **＋ New project**. Enter a **Development request**. You can leave the project ID blank when starting from scratch.

   > Build a Python command-line calculator using the standard library. Accept two signed integers, print their sum and return an error on invalid input. Include a separate test file with unittest cases.

2. Select **Start with OpenCode** and check the disclosure before sending. The project manager may ask a question. Answer in the same box, keeping the relevant conversation included. A draft shows the proposed files, agents and prerequisites. No workers start during planning.
3. Choose **Open draft** and **Review plan**. Inspect the [execution forecast](#forecast-a-draft), [change impact](#review-change-impact), instructions, files, [behavior checks](#check-behavior-before-acceptance) and model routes. Use **Revise plan** for task instructions and dependencies. To change the files or examples, return to **Workspace** and request another proposal. Each proposal gets its own draft.
4. Only authorize a project whose entire contents may be shared with the selected providers. Acknowledge the review, choose **Approve and queue**, then **Start live job**. Watch the timeline and usage. Planning and execution can incur separate charges.
5. After the job passes, choose **Manage** for that mission, then **Review result**. Inspect the patch, including any generated tests. A syntax check alone cannot establish that the program works. Choose **Accept result** only after review.
6. Under **Try the accepted application**, select the changed Python entry point. Enter `-5` and `8` on separate lines, then choose **Run Python**. Expect `3`. Select a generated `test_*.py` output and choose **Run tests without arguments** to run its unittest suite. Preview runs are separate from the recorded job verdict.
7. Choose **Download accepted ZIP** for changed files and the patch. Choose **Request another change** to keep developing in a new copy of the complete accepted project. Try “Preserve addition and add a subtraction option.” Enable context if you want to send the previous objective too.

**Try a real result offline.** The [public calculator and QA tests](examples/development/) came from two consecutive OpenCode missions. Run these from the AIDC root.

```bash
python3 examples/development/add.py --subtract 8 5
python3 -m unittest discover -s examples/development -v
```

**Current limits.** The guided workflow handles up to 12 editable files per draft. It defaults to one worker. Planning shares the request and file names. You can also select [file outlines](#explore-a-project-before-planning) and [project notes](#manage-project-memory). You can include up to three recent exchanges and the first 2,000 characters of the parent delivery objective. The manager receives no source bodies from the workspace during planning. Approved workers can read project files. Use **Manual setup** for explicit routes and trusted test inputs.

## Explore a project before planning

Start `./local dashboard --workspace`, open a project with saved files and expand **Project map** in the project manager. For an accepted delivery, choose **Prepare follow-up** to work from the verified changes. Browsing the map is local and uses no model calls.

1. Choose **Plan change** or **Ask a question**. Type your request. Files with matching names or symbols move up the list. You can also search directly under **Find a file or symbol**.
2. Select a file to see its symbols and line numbers. Follow **Imports** to the files it uses, **Used by** to files that import it or **Related tests** to tests that depend on it directly or indirectly. Choose **Open file** to read the saved file in the workspace.
3. Optionally choose **Select outline** for up to six files totaling 8 KiB. Check the preview below the request. Names, document headings and CSV headers can contain private information. AIDC treats the first CSV row as headers even when it contains data.
4. Confirm the request only if the preview is safe to share with the selected model. With **Coordinate specialist team** enabled, the coordinator can use imports in selected outlines to fill missing task prerequisites. Check these under **Review plan**.

Each selection applies to one question or initial plan. Switching modes or sending successfully clears the selection. Supervised runs skip outline sharing. Answers and plans can repeat shared details. Attaching full files to a question is a separate choice. Approved editing workers still have access to the project.

The map reads Python, TypeScript, JavaScript, TSX, JSX, Markdown headings, JSON object keys and CSV headers. It scans UTF-8 files up to 128 KiB each and lists up to 40 symbols per file. Static import matching can miss dynamic imports and aliases. Related tests are suggestions. The map never runs tests or changes which checks must pass.

## Forecast a draft

Choose **Review plan** on a guided or manual workspace draft, then open **Execution forecast**. This optional calculation uses local records. Opening or refreshing it makes no provider request, reserves no capacity and leaves the draft unchanged.

1. **Schedule** compares one and two editing workers. Tasks in the same column can overlap under the saved prerequisites. For example, two independent files can share a step. If one imports the other, inspect the suggested order and the [change impact](#review-change-impact) before deciding whether to revise. The simulation assumes equal task durations. Actual workers start as prerequisites finish, subject to the plan, configured worker limit and current host capacity.
2. **Usage and limits** shows model calls, retry limits, sample counts, estimated input plus output tokens and reported USD cost. AIDC uses verified attempts from accepted work in this project and its direct history. A new role or model can leave totals unknown. Check the remaining daily and job budgets even with a small estimate. In-flight calls, longer prompts and debugger retries can exceed the estimate.
3. **Verification** offers guidance for individual tasks, such as checking an invalid input or keeping AI evaluation data separate. Select only the instructions you want and choose **Preview instruction changes**. Edit the wording or close the draft to discard it. Saving creates a new revision for approval. Worker guidance adds no automated checks. To require a new executable test, request a new plan with that test.

The forecast counts one OpenCode invocation per editing task and one independent review. An invocation may include multiple model steps. Local checks use no model. Estimates exclude the planning call and retries. The attempt ceiling includes retries and repairs. Use **Refresh forecast** to recheck capacity, budget and provider cooldowns before approval.

## Review change impact

Open a guided or manual workspace draft and choose **Review plan**. The **Change impact** panel compares planned edits with the saved project locally. It makes no model calls and runs no tests.

1. Look for files outside the editing scope. For example, if `display.py` imports `calc.py` and `calc.py` imports `add.py`, an edit to `add.py` could affect both. Expand a target to see the import path and which tasks own the affected files.
2. Check the related tests. **Planned** identifies a pytest or unittest suite already in the plan. **Not scheduled** identifies a candidate to review separately. A filename match alone is weaker evidence than an import. Neither proves which behavior the test exercises.
3. For files with **No linked behavior check**, inspect the planned suites and examples. If needed, request a fresh draft with a specific regression test, CLI example or API request. For manual planning you can choose a trusted Python suite when creating the draft. An Angular build verifies compilation.
4. If one planned file imports another, check that its worker receives the updated dependency. **Preview prerequisite changes** opens the revision editor with the suggested order selected. Adjust it, then **Save revision** and review the new draft before approval. **Close draft** discards the preview. Conflicting orders require manual review.

Analysis uses the pinned snapshot. It can miss dynamic references, aliases, data dependencies and relationships introduced by the new code. The panel flags incomplete files. Suggestions never expand the editable scope, change test commands or pause a supervised run.

## Plan a project across multiple missions

Start `./local dashboard --workspace`. Select a project or enter a project ID and choose **Create local project** to start empty. In the project manager, expand **Project roadmap** and choose **Plan milestones**.

1. Use **Add roadmap item** to write each request yourself. Alternatively, describe the application under **Project goal** and choose **Suggest milestones with OpenCode**. This optional planning call shares only the goal and can incur charges. A proposal remains unsaved until you review it.

   > Build a Python expense tracker. First support adding and listing expenses with SQLite. Then add monthly totals and CSV export. Include regression tests and usage instructions for each increment.

2. Edit the requests and put them in dependency order. Use the same milestone label for consecutive related items. Each request should stand on its own and describe a testable change. You can save up to 24 upcoming items of 2,000 characters each.
3. Choose what happens after acceptance and select **Save roadmap**. The default pauses after each item. **Pause at milestone boundaries** prepares a copy automatically only when the next item has the same label. **Always prepare the next project** also creates a local project with the final accepted files.
4. Choose **Prepare next request**. Review the text and optionally select [project memory](#manage-project-memory) and [team settings](#coordinate-a-specialist-team). Confirm **Send to manager**. Only the current item goes into the request from the roadmap. If the manager asks a question, append your answer on a new line. A draft links the item to its mission. Review, approve, run and accept it as usual.
5. Choose **Return to roadmap** after acceptance. At a pause, select **Continue with accepted files**. The new project includes the verified changes, project notes, completed work and remaining requests. Each new OpenCode request, plan approval, job start and acceptance stays under your control.

Only an accepted mission advances the roadmap. You can revise a failed or rejected mission or choose **Return item to backlog** to unlink it and edit the queue. If automatic preparation fails, acceptance is preserved. Retry from the roadmap. Ordinary follow-ups and local edits create separate branches. Use the roadmap controls to carry the backlog forward.

## Run a supervised milestone

Open a saved roadmap in **Workspace** and expand **Run under supervision**. This option is available when the next request has no linked mission. Use the ordinary **Prepare next request** path when you want to inspect or edit each draft before it runs.

1. Choose **Run one item and wait for my review** for your first run. AIDC plans, approves and executes the next request, then waits for you to inspect the passing result. **Accept passing results and continue** also authorizes acceptance after local checks and independent OpenCode review. Choose up to six consecutive items in the same milestone. AIDC prepares a fresh local project after each automatic acceptance, overriding roadmap pauses only for this run.
2. Check the exact requests, model and files. Only authorize a trusted project if you can share all its contents and generated changes with that provider. The planner gets each current request and the file inventory. Editing workers can read the entire project. The reviewer receives the patch. The supervisor leaves conversation history, file outlines and project notes out of these planning requests.
3. Set a time limit in minutes, a shared input-plus-output token limit and an optional USD limit. Choose one or two workers and the number of automatic behavior repair rounds per job. Ordinary per-task retries still apply. The model chooses the plan within guided workspace restrictions. Some tasks have only format checks. Specify meaningful tests and expected results in the saved requests.
4. Check the authorization box, choose **Start supervised run** and confirm the disclosure. The roadmap shows progress, reported usage, the active phase and links to individual missions. Keep the dashboard server running. Closing the tab leaves the run active. The supervisor reserves the local execution slot until the run ends.

**Budget behavior.** Planning, implementation, repairs and review share one budget. Reported token and cost thresholds stop further calls. Calls already running can exceed them. Missing required usage stops the run. The timer includes planning and starts at authorization. Local cleanup or replay can finish after the deadline.

**Stopping and recovery.** Use **Stop milestone** to interrupt active work and prevent further progression. Earlier accepted projects remain available. A question, exhausted budget, failed job or reviewer rejection also ends the authorization. Inspect the latest project and mission before continuing. AIDC never restarts a milestone on its own. If the server exits unexpectedly, use `./local reconcile` to mark abandoned jobs interrupted before deciding whether to resume an individual job.

## Coordinate a specialist team

In **Workspace**, leave **Coordinate specialist team** enabled for a guided change. Try this request on a new project.

> Build an expense tracker with a Python command line interface in expenses.py. Store amounts in integer cents. Include test_expenses.py for adding expenses and calculating monthly totals, and a README.md with a worked example.

1. Choose a **Worker limit**. One worker runs tasks in sequence. Two lets independent tasks run together when the machine and configured profile allow it. The development loop uses the same limit.
2. Send the request and open **Review plan**. Look for **Specialist team**. In the example, check that QA and the documentation writer can see the implementation they need. Each task receives the original project and verified changes from its prerequisites. The stages show dependencies. Workers can start as soon as their own prerequisites pass.
3. Use **Edit team and prerequisites** to change a specialist, instructions or dependencies. Save the new revision and review it before approving. New Python test suites stay assigned to QA. To change the list of files or behavior examples, request a fresh proposal.
4. Approve and start the job. **Agent activity** shows handoffs such as **data → debug**. A failed task check or an attempt that produces no edit can send software, AI, data or operations work to the debugger. The retry uses the same files, attempts and budget. Combined behavior failures follow the [development loop](#run-a-development-loop).

OpenCode proposes the work. AIDC uses file names and roles to specialize generic assignments. It also considers imports from selected outlines when inferring missing dependencies. Review those suggestions, especially for ambiguous names. Turn off **Coordinate specialist team** to use the planner's validated assignments and dependencies directly. Guided changes require independent review and human acceptance. Only an explicitly authorized [supervised milestone](#run-a-supervised-milestone) can accept results automatically.

## Run a development loop

Start `./local dashboard --workspace`. In **Development request**, describe the feature and give concrete examples of correct behavior. For an expense tracker, try this request.

> Add monthly totals to the existing expense tracker. Support a month with no transactions and exclude transactions outside the selected month. Preserve the existing CLI. Add a new pytest suite for both month boundaries, refunds and empty months. Use temporary test data.

1. Select **Configure development loop** before sending the request. Start with **Ask before each repair round**, one round, 30 active minutes and one worker. Set optional input-plus-output token and USD thresholds. The profile's attempt limit determines how many rounds are available.
2. Send the request and open the draft. Check **Development loop**, the files, model choices and **Behavior checks before review**. If the proposed checks miss an important case, ask for a revised proposal before approval. AIDC can only diagnose failures in checks it actually runs.
3. After reviewing what the workers can access, choose **Approve and queue**, then **Start live job**. The monitor shows the current phase, repair rounds, active time and reported usage. Up to two workers can run independent tasks when the profile and available resources permit.
4. On **REPAIR PENDING**, open the mission and select **Review repairs**. Inspect the failed checks and proposed files. Choose **Approve repairs** and then **Resume live job** to continue. **Cancel repairs and job** ends this run without changing the source project. Use **Revise plan** to create a fresh draft after cancellation or failure.
5. After repairs, AIDC reruns the combined checks with fresh test data. The independent reviewer sees the revised patch. Inspect **Review result** and the verification history before **Accept result**. Acceptance keeps the original project intact. Use **Prepare follow-up** to work on a copy of the accepted result.

**Automatic repairs** skips the intermediate repair decision. Both modes require initial plan authorization and final acceptance. Zero rounds disables repairs for combined behavior failures. Per-task retries for individual checks still follow the profile. AIDC stops if a failure cannot be assigned safely, any proposed owner has exhausted its attempts, or a required runtime is unavailable.

**Budget behavior.** Active time covers execution, checks and review across resumes. Queue time and checkpoint waits are excluded. The limit is 1–1,440 minutes. Token and cost thresholds stop new model calls based on reported usage. Running calls can exceed them. Missing required usage blocks further calls. The planner call is billed separately. Leaving the option unchecked preserves the existing guided workflow.

## Work on an existing project

Start `./local dashboard --workspace`, open the private link and select your project in **Workspace**.

1. In **Agent activity**, select the mission you want to follow. The panel refreshes every two seconds with each specialist’s files, task state and attempt count. Use **View run** for the timeline and model usage or **View mission** for review and approval.
2. Choose **Browse accepted files** to see what the agents delivered. **Source** switches between the original project snapshot and accepted missions. A project started from a prompt can have zero inputs and still have a complete accepted application.
3. Use **Find a file** to search paths, including collapsed folders. Open a file to read its first 32 KiB. **Insert path in request** adds the name to your draft without copying the contents. **Edit a copy** lets you change a complete UTF-8 text file up to 32 KiB. **Save as new project** keeps the other files, preserves Git history and opens the new project.
4. On an accepted result, choose **Application** to [run the application](#run-an-accepted-application). Return to **Code** to inspect the files. Leaving the preview closes its running browser frame.
5. To ask OpenCode for a change, type your request and choose **Prepare follow-up**. The workspace opens a new project with the accepted files and your unsent request. Saved runtime data stays with the original delivery. Check the request, choose whether to include the previous objective, then select **Send to manager**. You still review and approve the new plan separately.

## Manage project memory

Open an existing project in **Workspace** and expand **Project memory** in the project manager. If you're viewing an accepted result, choose **Prepare follow-up** first.

1. Save a goal, decision, convention, issue or implementation detail. For an expense tracker, try the convention “Store amounts as integer cents. Round only for display.” You can also choose **Draft note from reply** or open **Implementation history** and choose **Draft implementation note**. Review the text and choose **Save note**.
2. Choose **Plan change** or **Ask a question** and type a request such as “Add a monthly total for amounts in each category.” Notes with matching words appear first. Search or filter by category, then check **Include in request** on the notes you want to share.
3. Review **Selected project memory** beside the request. Confirm the disclosure to send those notes through OpenCode. A question uses the selection for that turn. A plan preserves those versions for live revisions and approved editing workers. Check them again under **Review plan**. Answers and generated tasks may quote shared text.

The local database holds up to 64 notes of 2,000 characters each per project. A selection can contain up to eight notes and 8 KiB including metadata. Selecting notes is optional. Changing request mode clears the selection. Sharing recent exchanges is a separate choice. Keep secrets out of notes.

Saving local edits as a new project or preparing a follow-up copies the current notes with sharing off. Later edits and deletions apply only to the selected project. Copies and earlier mission records keep their saved text. Implementation history shows up to 12 steps leading to this project, including planned targets and locally edited file names. Review the accepted patch for actual changes.

## Edit, test and ask questions

In **Workspace**, choose an input snapshot or an accepted result. Try this local workflow with a calculator project.

1. Open `add.py`, choose **Edit a copy** and change the implementation. Open another file to edit it too. To add a test, expand **New file**, enter `tests/test_sum.py` and choose **Create in editor**. For a calculator exposing `add(a, b)`, try this test.

   ```python
   from add import add

   def test_signed_sum():
       assert add(-5, 8) == 3
   ```

2. Select **Review changes**. The diff shows additions, removals and file names. Click a file under **Local changes** to resume editing. **Cancel edit** discards just the open edit.
3. Choose a **Local test suite** and select **Test current files**. Confirm that you trust the code. AIDC runs the selected `test_*.py` suite with pytest in an isolated copy that includes all unsaved changes. Inspect the console, fix failures and run again. A new edit clears the previous result. This requires the [local Python runtime](#run-an-accepted-application). These checks leave mission verdicts unchanged.
4. Choose **Save as new project** to keep all changes in one Git commit. The project keeps the other files and its Git ancestry. Save before reloading the page. Unsaved edits live in the current browser tab. You can edit or create up to 12 nonempty UTF-8 files of 32 KiB each, subject to the 64-file and 16 MiB project limits.

**Discuss saved code with OpenCode.** In a project snapshot, choose **Ask a question**. For a question about specific code, open a saved file and select **Attach for question**. Check the attachment list and review the confirmation before sending. You can share up to four files totaling 32 KiB. Only select files you are authorized to send to the provider. For accepted results, first use **Prepare follow-up** to make a local snapshot.

**Ask OpenCode** sends the question, project file names, selected file contents, selected outlines or notes and any enabled conversation context. The answer creates no mission. Attachments clear after a successful answer. Answers can quote code and remain in local conversation history. Review recent replies before opting into history on another request.

**Plan change** returns to the approval workflow. Describe the change, review the proposed tasks and authorize execution separately. After a successful run, use **Review result** to inspect the agents’ highlighted diff before accepting.

## Check behavior before acceptance

For a new guided Python project, give the manager specific examples of correct behavior. Try this in **Development request**.

> Build a standard-library Python CLI in total.py. Take a single signed integer and add it to a running total in a local SQLite database. Print only the new total. Include a test_total.py suite with invalid input cases. Include two CLI examples on the same empty database. Passing 8 should print 8, then passing -5 should print 3.

In **Review plan**, find **Behavior checks before review**. Verify the proposed arguments and expected values. Check that the plan includes tests. A plan with neither examples nor suites has no automated Python behavior coverage. You can also import your own `test_*.py` files before planning. For independent coverage, write assertions against your requirements. A generated test can repeat the implementation's mistake.

After you approve and start the job, AIDC runs the examples in order with disposable data and then executes each Python suite with pytest. Each example must exit successfully and match the expected console text after trimming. Use pytest for expected errors, variable output and file contents. A suite must run at least one test with no failures or skips. [Install the runtime packages](#run-an-accepted-application) before approving a plan with suites.

On failure, AIDC can ask the OpenCode debugger to repair multiple files within the existing budget. Each debugger edits one file. It reruns verification from scratch before sending the combined changes to the reviewer. Use **Timeline** or `./local status JOB_ID` for progress. Inspect **Verification history** in the mission review for the failing step and rerun. If the owner is unclear or retries run out, review the failed plan and revise it. Only a passing job can reach **Accept result**.

**FastAPI and Angular.** For a web project try this request.

> Create a FastAPI application in api.py exposing app and a standalone Angular 22 frontend in src/main.ts. POST /add with [8, -5] should insert the sum into a relative SQLite database and return {"total":3}. GET /total on the same database should return {"total":3}. Include both requests as checks in this order. Reject an empty list with HTTP 400. Include a separate Python regression suite. The Angular app should let me enter two numbers and display the running total. Use relative fetch calls with JSON bodies and responses.

Review each method, path, JSON body, expected status and response. The gate runs up to six requests in sequence, sharing temporary data files across fresh app instances. CLI examples and API checks have separate storage. Use a relative filename for SQLite. Each JSON body and expected response must fit 2,048 characters in compact JSON. Check `test_*.py` coverage for other cases.

When the plan includes changes under `src/` and the project has `src/main.ts`, AIDC also compiles Angular before review. This checks TypeScript, templates and bundling. The gate does not run browser interactions or deploy a server. Verify browser integration separately before release.

These checks apply to new guided drafts. Existing jobs and manual plans keep their previous checks.

## Compare Python tests before and after edits

1. Import a trusted project with its existing `test_*.py` files. For a guided development request, optionally select **Propose missing Python regression tests**. AIDC looks for matching suite names, imports and planned test dependencies. It can propose a separate QA task after an implementation task, subject to file and task limits. Check the proposed cases yourself. A filename match alone says little about coverage. Extra workers can incur charges after approval.
2. In **Review plan → Behavior checks before review**, choose **Run test baseline**. Confirm the saved suites you trust. This runs the original snapshot offline and uses no model. The button appears when the draft has existing protected suites. Newly proposed suites only run after implementation.
3. Check how many cases already pass. An existing failure is a valid starting point. Each suite must complete with 1–100 distinct cases and no skips or expected failures. A new draft revision needs its own baseline.
4. Approve the plan separately. Check **Verification history** after execution. Each attempt reports how many cases stayed green, were fixed, regressed, still fail, disappeared or were added. Any missing test or incomplete comparison blocks review. All tests must pass, including new cases.

**Try two small repairs.** Import both files from one directory into a fresh project. Each starts with three passing tests and one failure.

| Starter | Development request |
|---|---|
| [Temperature converter](examples/quality/degrees/) | Fix `f_to_c` in temperature.py. Convert Fahrenheit to Celsius without rounding. Preserve `c_to_f` and the existing tests. |
| [Nearest-centroid classifier](examples/quality/centroid/) | Implement `predict` in classifier.py. Choose the label whose mean is closest to x. Break ties by the smallest label. Reject empty groups or lists with ValueError. Leave inputs and tests unchanged. |

For a reproducible offline run with scripted OpenCode responses, install the dashboard and runtime dependencies and run the following command. The supervisor executes both projects, tests the changes and checks each downloaded result against additional cases.

```bash
.venv/bin/python -m unittest discover -s tests -p test_studio.py -k quality_ -v
```

## Run an accepted application

Restart an older dashboard with `./local dashboard --workspace` after active jobs finish. Open the new private URL and select the accepted delivery. Under **Try the accepted application**, choose a Python output or launch the Angular application. Review the code before running it and use synthetic data. Runtime results are separate from the job verdict.

**Python and SQLite.** For a package, choose its CLI module in **Python output**. Start with `--help` in **Arguments** and **Run with saved data**. Enter each argument on its own line, without the Python interpreter, module name or shell quotes. For example, a tracker that supports an add command might take the following arguments.

```text
add
--amount
12.50
--category
Food
--description
Apples
--date
2026-02-20
```

Replace the entire argument box with `list` and choose **Run with saved data** again. Use the same button for every command that needs the database. To export, enter `export`, `--file` and `expenses.csv` on three lines if supported by your app. Choose **Download data ZIP** to back up the database and CSV separately from the source ZIP.

Use simple relative filenames in the working directory. Successful commands replace the delivery's saved files, including deletions. Failed commands leave the previous version intact. A delivery can store up to 16 files totaling 4 MiB. Other deliveries and follow-up projects start without these files. Back up important data separately. Python runs are noninteractive and limited to 10 seconds for basic previews or 12 seconds for the extended runtime.

**Tests and FastAPI.** To enable these optional tools on a fresh checkout, install the separate runtime packages after setup.

```bash
.venv/bin/python -m pip install --only-binary=:all: --no-compile --target .venv/aidc-runtime -r requirements-runtime.txt
```

Choose **Refresh runtime**, select a generated `test_*.py` and choose **Run pytest**. For a FastAPI module exposing `app`, open **Test a FastAPI endpoint**, enter a method, path and optional JSON body. **Send local request** uses a fresh test client without saved files. **Send with saved data** loads this delivery's files and saves changes only for a successful HTTP response.

**Inspect a database.** Under **Saved data**, choose **Inspect SQLite** beside a database file. Switch tables with **Database table**. The inspector reads a copy, shows 25 rows at a time and limits the display to the first 20 ordinary columns. It abbreviates long cells and shows binary sizes. Close or checkpoint any open SQLite journals first. A new data version closes the old table view. Reopen it to see the latest rows.

### Launch an Angular and FastAPI app

1. Open an accepted mission containing `src/main.ts` with an `app-root` component. For an example, use the [web project request](#check-behavior-before-acceptance) above.
2. Under **Connect FastAPI**, select the module exposing `app`, such as `api.py`, or leave **Frontend only** selected. Choose **Launch application** and review the confirmation. Only run code you trust. A connected app can read and replace this delivery's data.
3. Interact with the application inside the preview. The dashboard forwards relative JSON `fetch` requests to the selected module. Each request creates a fresh FastAPI instance. Use relative SQLite files for persistence. The preview supports up to 50 requests per launch, 8 KiB of JSON input and 64 KiB of UTF-8 response per request. Arbitrary external services, uploaded files, custom authentication headers and WebSockets are outside this preview.
4. Choose **Stop preview** when done. A request already running can finish. **Build Angular ZIP** still exports a standalone frontend without the API connection.
5. Enter feedback in **Next change (optional)**, then choose **Request another change**. AIDC creates a local copy of the complete accepted project and fills the development box. Review the text and choose **Send to manager** when ready. Each new mission needs separate approval and acceptance. The accepted follow-up can launch the previous frontend and backend even if this round changed another file.

## Start here on Ubuntu

Run from the root of this Git checkout using a normal Linux account. The [project history](PROJECT_HISTORY.md) covers the original design, local restoration and open milestones.

```bash
./local init
./local doctor
./local demo --background
./local status
```

The `local` launcher uses private state in `.aidc/aidc/` in this checkout and resolves relative arguments from the checkout root. The commands below use the Python module directly. Use `./local` in place of `python3 -m aidc` to always select this checkout's profile. For an offline foreground setup and demonstration in the default profile, run `bash start.sh`.

You need Python 3.11 or newer with SQLite and a modern Git (2.31 or newer recommended). The supervisor uses the Python standard library. No pip packages, database server, Docker, root privileges or NVIDIA GPU are required. If the Ubuntu command line utilities are missing, install them with `sudo apt install python3 git`.

The start.sh script creates a private profile if absent, runs a local demonstration and checks the OpenCode command via its help output. It does not install software, change your OpenCode configuration, access a model or require a key. Run `python3 -m aidc demo` alone to skip the OpenCode probe.

**Expected outcome.** The addition worker prints a fake tool call. The multiplication worker writes an incorrect function and claims success. Both are retried automatically. The dependent task starts after both fixes pass their tests. You should see `JOB PASSED`, three tasks and five attempts. A single worker is normal on a smaller laptop. [This example report](examples/sample-report.html) shows an offline run under a simulated two-slot resource policy. Open the HTML file locally to see its timeline.

## Start a project in the browser

Run `./local dashboard --workspace` and open the private URL printed in your terminal. See [dashboard setup](#open-the-dashboard) if you need to build the UI.

1. Choose a lowercase project ID. Start empty, add individual files or choose a project folder. Tick the files you want from the folder to preserve their relative paths. **Create local project** makes a private Git snapshot. Click an input to preview it.
2. For guided development, describe the change and choose **Send to manager**. To define the team yourself, choose **Manual setup**, then enter a unique mission ID, title and objective. Choose a [team workflow](#reuse-a-team-workflow) or build your own. Use **Assign** to edit an existing input or enter a new output name. Choose a specialist and a check for each output. Select **Python tests** to run a trusted suite against a Python output. Set worker and usage limits.
3. Choose **Save offline draft** to plan locally. Alternatively, confirm **Generate live draft** to send the objective, output names and roles to the configured OpenCode planner. Project files stay local during planning.
4. Choose **Revise plan** to edit instructions and dependencies. **Review plan** shows the inputs, assigned outputs, models and commands. Only approve projects whose entire contents may be shared with those models. Approval makes the job eligible for a live batch. **Start live job** runs it directly.
5. After a successful run, use **Manage** and **Review result** to inspect the patch. Accept it to enable **Download accepted ZIP**. The ZIP contains changed files under `outputs/` and the verified `result.patch`.
6. Choose **Continue from accepted result** and enter a new project ID. The new Git snapshot includes the original inputs and the accepted patch. It links back to the parent mission and starts without any approved work.

To edit locally, open an input and choose **Edit a copy**. **Save as new project** creates a separate Git snapshot with that change. The editor supports complete text previews up to 32 KiB. No model is called and no approval transfers.

The workspace session grants access to all dashboard-created projects in this state directory. Keep its URL private. See [workspace limits and permissions](TEAMS.md#dashboard-projects) for document conversion, execution boundaries and custom tests.

### Run a local classification experiment

1. Create a workspace project with [train.csv](examples/evaluation/train.csv) and [holdout.csv](examples/evaluation/holdout.csv). Choose **Experiments**, select `train.csv` for training, leave the class column at `label` and select `holdout.csv` as the holdout. This example needs both files.
2. Select **Validate data**. Check the features, class counts and split ID. Enter a lowercase experiment ID such as `trial-1` and select **Train and evaluate**. Training runs locally on one CPU. GPU scoring is optional.
3. Inspect accuracy, macro F1 and each model's confusion matrix. The majority baseline gets two of four examples right. Both candidates get all four right on this tiny example. Use a larger representative sample to assess performance.
4. Change the Gaussian variance floor and use a new ID. **Compare accuracy on this split** shows differences in percentage points against a run using the same data partition. Save independent test data for a final check after tuning.
5. **Download model and evidence** exports the fitted parameters, metrics, model card and checksums. Treat these as sensitive. They include class names, feature names and statistics learned from your data. The ZIP omits the input CSVs.

The CLI can also create a project and run the same protocol. Use a new project ID for import. For an existing workspace, skip import and use its project ID and snapshot-relative paths.

```bash
./local experiment import lab examples/evaluation/train.csv examples/evaluation/holdout.csv
./local experiment run lab trial-1 train.csv --holdout holdout.csv
./local experiment run lab trial-2 train.csv --holdout holdout.csv --variance-floor 0.1
./local experiment list lab
./local experiment export lab trial-2 trial-2.zip
```

Use UTF-8 CSVs with one header row, 1–32 numeric features and a class column (`--target`, default `label`). Each file allows 2 MiB and 10,000 data rows. Use 2–16 classes and at least two training examples per class. Both files need the same ordered headers and classes, with no identical feature vectors across files.

For a single CSV, omit `--holdout`. AIDC groups identical vectors and uses a deterministic stratified split. Supply at least three distinct vectors per class. The default `--seed 42 --percent 20` targets 20% of distinct vectors per class. Other percentages are 30 and 40. Check the resulting row counts when examples repeat.

For optional GPU scoring add `--gpu`. This requires one NVIDIA GPU with a working OpenCL double-precision runtime. Each prediction must match the CPU result. AIDC stops on missing support or disagreement. See [resource limits](ARCHITECTURE.md#local-classification-experiments). The evaluator runs built-in algorithms without invoking OpenCode, executing project scripts or making provider requests.

### Reuse a team workflow

In **Manual setup**, type an objective such as “Implement a Python function to validate a shipping address.” The **Workflow library** recommends a team using keywords and file types in the browser. Choose **Preview Software development** or select another team. Expand each output to inspect its check and instructions. **Apply workflow** fills the offline form. Adjust paths, roles, prerequisites and resource limits before saving a draft.

The software workflow starts with a design, then implementation. QA and documentation can proceed together after the implementation passes its check. Combined checks and independent review follow. A generated test file receives a syntax check. To exercise behavior, select a trusted test input for the implementation as described below.

**Save team as workflow** stores reusable instructions and settings in the local library. Use `{{objective}}` in an instruction to insert the destination mission's objective. Applying a workflow creates no job and makes no provider request. See the [five teams and revision guide](TEAMS.md#reusable-workflows).

### Try a functional test

Use **Input files** to select [add.py](examples/arithmetic/add.py) and [test_add.py](examples/workspace/test_add.py) individually. Assign only `add.py` to **software**. Choose **Python tests** and select `test_add.py` as the trusted suite. Ask the worker to return the sum of two integers. Save an offline draft and inspect the check before approving any model access.

During execution, **Timeline** reports the number of tests, problems and skips per attempt and at final verification. The supplied suite checks positive, negative and zero inputs. A subtraction implementation fails two cases. If budget remains, AIDC routes a failed software check to the debugger.

## Start a mission

A mission keeps an objective, its plan revisions, local notes, approvals and job results across sessions. Start with the synthetic classifier and model card. These commands create a fresh Git workspace and a draft from a bundled proposal. They make no provider calls.

```bash
./local intake .aidc/mission-lab examples/team/inputs/verify.py
./local mission create lab .aidc/mission-lab examples/team/brief.json --from-opencode examples/team/proposal.json
./local mission show lab --output .aidc/lab-plan.json
./local dashboard
```

Open **Missions** to inspect the graph or **Plan editor → Open manifest** to edit the exported plan. Use `./local mission list` to return to existing work. The [mission walkthrough](TEAMS.md#coordinate-a-mission) covers live planning, offline edits, approval, debugger retries and acceptance. Execution requires explicit authorization. Use only material authorized for your configured provider.

### Reuse project knowledge and set limits

Run `./local mission recall .aidc/mission-lab` for local history after following the example above. Save reusable guidance with `./local mission remember lab "Keep holdout cases separate from training data."`. Only explicitly selected lesson IDs enter a new mission. Review their text before authorizing any model calls.

Add `--policy examples/team/policy.json` when creating a mission to try one worker and per-job usage thresholds. To choose a model by specialist, add a `models` map to your own copy. See [project memory and mission policies](TEAMS.md#project-memory-and-mission-policies) for routing, costs and crash recovery. Existing missions retain their settings.

## Coordinate OpenCode specialists

The [team guide](TEAMS.md) walks through an AI experiment, its documentation, local checks and independent review. The examples below check the installed agent profiles and prepare a draft without calling a model.

```bash
./local agents --check
./local compose examples/team/workflow.json --output .aidc/team-draft.json
./local dashboard
```

Open **Plan editor → Open manifest** and select the draft. Assign roles and review the checks before registering the project. Each workstream has a local integration gate. Downstream work receives only verified prerequisites. The optional final reviewer can veto publication.

Run `./local opencode` for an interactive OpenCode workspace with `/aidc-plan` and `/aidc-review`. Check the interactive model and permissions before submitting anything. The launcher leaves registered repositories and global configuration untouched. Use `./local plan BRIEF --from-opencode REPLY --output MANIFEST` to validate an interactive JSON proposal offline. See [TEAMS.md](TEAMS.md) for role definitions, file intake, verified delivery, and local DOCX and PDF conversion.

## Open the dashboard

The optional Angular 22 dashboard supports offline export and several local session types. This checkout has been built locally. The commands below run from the project root.

| Command | What opens |
|---|---|
| `./local dashboard --export` | Prints the path to a standalone HTML file. Open it in your browser. The newest 30 offline demos include searchable runs, timelines, event logs and verified patch previews. |
| `./local dashboard` | Prints a private URL. Open the complete URL in your browser while the process runs. This mode lists all local jobs and allows offline demo controls. |
| `./local dashboard --workspace` | Opens the project workspace for local file intake, mission creation, execution controls and accepted downloads. |
| `./local dashboard --manage lab` | Opens mission management for the saved **lab** mission and new missions derived during this session. |
| `./local dashboard --live-project NAME` | Allows live job controls and finite recurring schedules for one registered project. |

The connected dashboard uses FastAPI on `127.0.0.1:8765`. Change the port with `--port 8877` if needed. Keep the printed URL private. Its random fragment authorizes that server session. The page removes the fragment from the address bar and keeps the token in memory. Use the original terminal URL again after reloading. Stop the server with Ctrl+C. A previously launched background batch may continue after the server exits.

Choose **Queue demo** to submit a disposable arithmetic job. **Run next demo** starts one eligible offline job in submission order, even if a different job is selected. Use **Cancel job** on a waiting demo or **Stop job** on an active one. Provider jobs are read-only by default. The browser cannot register arbitrary host repositories, upload executable manifests or change approved checks. Workspace continuation applies a verified patch only to a new local copy. The selected active or waiting job streams events. The UI also polls every two seconds for recovery, usage and host capacity. An interrupted mission can be resumed from its management session. Jobs requiring the systemd user service still use the CLI.

### Monitor several missions

Open **Operations** in the connected dashboard to see the day's model usage, open jobs and task counts by agent. The panel refreshes every two seconds while open. **Inspect** opens the selected job's timeline. To manage both prepared missions in this checkout, run

```bash
./local dashboard --manage centroid-lab --manage arithmetic-v1
```

Each `--manage` grants control of that mission and its session drafts. Launching the dashboard makes no model calls. Approve individual plans in **Missions**. Then choose **Select** beside queued missions in the desired order. Check the numbered selections before confirming **Start live batch**. Only those jobs are included. AIDC runs one job at a time with up to two concurrent tasks per job. See the [batch guide](TEAMS.md#schedule-across-missions) for recovery and deferred work.

**Decisions needed** links to drafts and verified results awaiting human review. **Portfolio schedules** shows the next eligible times, priorities and job states. [Schedule due work](#schedule-due-work) to run selected missions later or repeat an approved project.

### Manage missions in the browser

After the offline quick start, run `./local dashboard --manage lab`. For the prepared example in this checkout, use `./local dashboard --manage centroid-lab`. Open the private URL and choose **New mission**. Edit the objective, assign agents, set resource limits and save an offline draft. **Plan with OpenCode** is a separate live option. It sends the objective, relative target names and roles to the planner after confirmation.

Choose **Review plan** to inspect file ownership, instructions and commands. **Approve and queue** makes a job eligible for a live batch. **Start live job** dispatches that specific job. After verification, use **Manage** and **Review result** to inspect and accept the patch. Acceptance leaves your source checkout untouched. See the [management guide](TEAMS.md#manage-a-mission-in-the-dashboard) for model selection, permissions and recovery.

Use **Revise plan** to change instructions and dependencies locally under the same mission name. **History** compares the current plan with any earlier revision. After a rejection, failure, cancellation or missing job, **Replan with OpenCode** can also propose a replacement. Each draft needs fresh approval.

Keep the management URL private. Its bearer token authorizes provider calls and decisions for the selected scope and permits reading current and historical task prompts and check arguments. Use this mode only with trusted missions and provider-approved content.

For a new checkout on Linux x86-64, build the optional components once. The tested toolchain was Python 3.14 and Node 26. The CLI continues to work independently.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dashboard.txt
.venv/bin/python -m pip install --only-binary=:all: --no-compile --target .venv/aidc-runtime -r requirements-runtime.txt
(cd dashboard && npm ci && npm run build)
./local dashboard
```

If loopback sockets are unavailable, run `./local dashboard --export` after the UI build. The export only needs Python's standard library. The standalone file has no live controls or network dependencies. Regenerate it after more demos. Both modes show up to 256 KiB of a verified patch. Keep the local state and reports private.

## Verify the real connection

The packaged default is `openrouter/nvidia/nemotron-3.5-super-vl:free`. Confirm that this is the route you want in your profile. The free route has logging and data-use terms. Keep confidential code, personal data and secrets away from it. See [the provider notice](https://openrouter.ai/nvidia/nemotron-3.5-super-vl:free).

1. Use your existing OpenCode installation with OpenRouter already connected. If needed, launch `opencode`, use `/connect`, choose OpenRouter, then check `/models`. Keep API keys out of jobs, logs and AIDC configuration.
2. Run the compatibility check. The OpenCode executable must support `run --standalone --format json --agent build --model`. If OpenCode is in a custom location, set `opencode` to its absolute executable path in the profile.
3. Opt into the smoke test. It sends a generated arithmetic task using your configured provider. One worker invocation may make multiple API calls. The supervisor never adds `--auto` or expands OpenCode's permissions.

```bash
./local doctor --runtime && ./local smoke --live
```

The optional `doctor --runtime` checks conventional OpenCode data, log, state and cache paths for write access. It briefly opens an ephemeral loopback listener and performs a bounded DNS lookup for OpenRouter when using that provider. A configured HTTPS or all-protocol proxy skips the direct lookup. This diagnostic makes no model call. Run it in the same shell and environment you intend to use for live tasks. These checks are advisory for custom installations.

A passing smoke test requires the model to edit a file and pass a real unit test in a clean worktree. A successful `doctor` alone checks CLI compatibility only. Your existing context, compaction and reasoning settings stay with OpenCode. AIDC makes a fresh session per attempt. It never requests the full previous conversation.

## Draft a plan with OpenCode

The planner is optional. Start with the [public brief](examples/brief.json) after the smoke test succeeds.

```bash
./local plan examples/brief.json --live --output .aidc/draft.json
./local usage
./local dashboard
```

A brief supplies a title, a goal, a map of 1–32 target filenames to trusted check commands, and final integration checks. AIDC prompts OpenCode with the goal, target names and optional per-target roles in an empty temporary directory. Review both for sensitive material first. OpenCode uses the existing profile, plugins and permissions. This directory provides no OS sandbox. The command uses the configured model and makes one planner invocation, which can involve multiple provider requests.

The planner chooses task boundaries, prompts and dependencies. Briefs may pin each target to an editing role using a `roles` map. AIDC requires coverage of every target exactly once, rejects unknown paths, extra fields and cycles, and attaches the supplied checks locally. A rejected proposal never starts a coding worker. Successful drafts are stored in the state directory under `plans/ID/manifest.json`. The optional output path must be new. Planner telemetry is stored beside the draft in `usage.json`.

Choose **Plan editor → Open manifest** in the connected dashboard. Open the saved file or [examples/job.json](examples/job.json). To build from scratch, fill in the initial task and use **Add task**. Select graph nodes to edit their prompts, targets, checks and prerequisite buttons. Renaming a task updates its links. Disabled prerequisite buttons prevent cycles. Changes stay in the tab. Download before reloading. The editor accepts local files up to 4 MiB and never submits them to the API.

**Review every prompt, target and executable check in the saved JSON.** The planner's text may contain unsafe instructions. Use the reviewed manifest with `./local project add NAME REPO MANIFEST` and the queue controls below, or with `./local run REPO MANIFEST --live`. Existing registrations remain unchanged. The CLI repeats validation before accepting a manifest.

## Run a project

Use trusted repositories and trusted manifests. Agents and checks run as your Linux user. Git worktrees separate edits but provide no operating system sandbox. Read the [trust boundaries](ARCHITECTURE.md#trust-boundaries) before enabling real work.

Try all three tasks on a disposable project first. This example uses a temporary folder, a local Git identity for one commit and the supplied public files.

```bash
project="$(mktemp -d)"
cp examples/arithmetic/*.py "$project/"
git -C "$project" init -q
git -C "$project" add .
git -C "$project" -c user.name="Local demo" -c user.email=demo@localhost commit -qm "Starting point"
python3 -m aidc run "$project" examples/job.json --live
```

For your own project, copy [job.json](examples/job.json) outside its working directory. Adapt the prompts, target files, prerequisites and verification commands. Commit or set aside all changes first. Use the root directory of an existing local Git checkout. AIDC copies its current commit into private storage and does not apply the output to the source.

```bash
python3 -m aidc run ~/projects/my-app ~/jobs/my-job.json --live
```

- A manifest contains `title`, `tasks` and a final `checks` array. Every task has `id`, `depends_on`, `prompt`, `files` and `checks`. All fields are required. The scheduler sorts dependencies.
- Use lowercase IDs starting with a letter, up to 40 characters. Digits, hyphens and underscores are allowed after the first letter. Each editing task must produce a nonempty change within its exact list of repository-relative files. Optional review and gate tasks have prerequisites and no editable files. Give each file one owner. Paths are literal, without glob expansion.
- A task sees its verified ancestors and the base commit. Make shared contracts prerequisites of their consumers. Write tests in advance and keep them outside the editable file lists.
- Each check is an array of executable and arguments, such as `["python3","-m","unittest","discover","-v"]`. Checks run in sequence from the fresh project root. Provide real checks that fail on missing functionality. Python's unittest discovery can report success when zero tests are found. Prefer named tests for task checks.
- No dependencies are installed. For a trusted Python project, activate its prebuilt virtual environment first or name its absolute Python executable in the checks. Ignored files, local virtual environments, node_modules, LFS data and submodule checkouts are absent from this snapshot. Use small projects without these dependencies for the first trial.

## Register a project and inspect its graph

Review the complete manifest, including every check command and prompt, before registration. Choose a trusted, clean Git repository outside the state directory. Keep secrets out of the project and manifest. Registration stores a private copy of the plan. It does not launch a worker.

```bash
./local project add my-app ~/projects/my-app ~/jobs/my-job.json
./local project list
./local dashboard
```

Open **Projects** to inspect a plan. The graph groups tasks by dependency depth. Tasks in the same stage may run concurrently subject to available workers. Select a task to inspect its prerequisites, downstream tasks and editable files. Timelines in both dashboard modes also show the graph with actual task states.

Add `--isolate-checks` during registration to require Bubblewrap. The registered Git revision, worker setting, model route, attempt budget and manifest stay fixed. Editing the original manifest has no effect on existing registrations. To update a plan, review and register it under a new name. Removing a registration with `./local project remove my-app` invalidates its waiting and interrupted jobs. It retains the repository and job history. Cancel obsolete waiting entries separately. A replacement with the same name receives a fresh identity.

### Enable a single project for live work

First verify the public smoke test and the provider's data policy. For one trusted project only, start the connected dashboard with `./local dashboard --live-project my-app`. **Anyone with the private URL can run that registered plan and authorize recurring work.** Saved schedules persist after the server exits. Keep the URL private. Opening the page makes no model request.

1. Choose **Projects**, verify the plan, then confirm **Queue project job**. This creates a real provider job. It is eligible for a subsequent CLI live batch.
2. Select the queued job, choose **Start live job** and confirm the model and attempt limit. This starts only the selected ID. Cancel waiting jobs or stop active ones with the existing controls.
3. Review the timeline, events and verified patch. AIDC leaves the original checkout unchanged.

The CLI equivalents are `./local project queue my-app --live` followed by `./local dispatch JOB_ID --live`. Targeted dispatch supports `--background` or `--service`. Use `./local dispatch JOB_ID` for one queued demo. Preflight errors preserve the waiting state and attempt budget.

## Schedule due work

Run `./local portfolio list` for a local preview of schedules and outstanding mission decisions. Opening the dashboard or listing schedules makes no model calls. Schedules persist in the AIDC state directory. No service is installed or started automatically.

**Schedule one approved mission.** In a `--manage` session, open **Operations**, choose **Schedule** beside a waiting mission, and set its earliest UTC time and priority. Blank time means now. Editing a paused schedule keeps it paused. Each schedule binds one approved job. A fresh revision needs separate approval.

**Repeat a registered project.** In a `--live-project` session, review the project graph and select **Operations → Schedule project**. Enter an interval in minutes and a total of 1–100 runs. Each run gets a fresh job and attempt budget on the same pinned checkout. Confirm only for projects approved for unattended processing by the configured provider. A changed registration invalidates the schedule.

The CLI equivalents below use example identifiers and an explicit UTC time. Replace them with the approved job ID or registered project name. Use only the scheduling command appropriate for your work.

```bash
./local portfolio schedule JOB_ID --at 2027-01-15T08:00:00Z --priority 90 --live
./local portfolio repeat my-app --every-minutes 1440 --runs 3 --priority 30 --live
./local portfolio list
./local portfolio pause SCHEDULE_ID
./local portfolio resume SCHEDULE_ID --live
```

**Start the runner deliberately.** Use `./local portfolio run --live` for one pass, or `./local portfolio run --live --watch 60` to poll in the foreground every 60 seconds between passes. Stop with Ctrl+C. Each pass considers only due schedules across this state directory. Higher priority runs first, followed by earlier due time and schedule ID. Priorities range from 0 to 100 and default to 50. Add `--limit N` to reduce the default maximum of 32 selections per pass.

Future times and pauses also block ordinary queue batches and direct starts of waiting jobs. Once eligible, a queued job can still be dispatched manually. The ordinary queue retains its usual order. The portfolio runner creates recurring project jobs only when due. It skips missed intervals and waits for a successful job before creating another. A failure, cancellation, interruption or missing job stops progression. Inspect the last job before taking action. [Daily limits](#daily-limits-across-missions) apply across schedules.

## Queue multiple jobs

Submit now and start a finite batch when you want work to run. This example uses only offline demos.

```bash
./local demo --enqueue
./local demo --enqueue
./local queue
./local work --limit 1
./local queue --report
./local work
./local queue --report
```

Open the printed `queue.html` locally for waiting jobs, active and interrupted jobs, and the 20 most recent submissions with a final outcome. Follow a completed job's title to its report. Reports show queue wait separately from elapsed time since dispatch. Run `./local queue --report` again to refresh the snapshot.

- Each `work` command takes one snapshot. It runs eligible jobs in submission order by default. Later submissions wait for the next command. There is no resident worker.
- Use `./local work --pick JOB_B --pick JOB_A` to run only those two demos in that order. Substitute actual job IDs. Add `--live` for approved provider jobs. Use `--pick recover:JOB_ID` for a specific abandoned mission with recovery enabled. A duplicate, unknown or ineligible selection rejects the list before dispatch.
- Use `./local cancel JOB_ID` for a waiting job. This is final and consumes no attempts. Use `./local stop JOB_ID` for an active job. If interrupted, the batch ends and the remaining jobs stay queued. Use `resume` for interrupted jobs.
- Add `--enqueue` to `smoke --live` or `run REPO MANIFEST --live` to save a provider job. Submission records the validated manifest, clean Git revision, model and attempt limit without contacting OpenCode. Add `--isolate-checks` at submission to require it. Keep the source available at its original revision.
- Review the queue before running `work --live`. This authorizes all eligible provider jobs in that snapshot, subject to `--limit`. Deferred jobs stay queued and do not count toward the limit. Reasons include a changed checkout, unavailable isolation or an active provider cooldown.
- `work --background` and `work --service` print a batch ID and log path under `batches/`. The launcher confirms startup before individual jobs are checked. Inspect the log for deferrals and the final outcome. Environments that terminate child processes when a command ends may require foreground execution.
- A foreground batch exits with 0 for normal completion, 1 if a job failed, 2 for deferrals without failures or a command error, and 130 on orderly interruption. A fatal provider or scope error defers further jobs on that provider for the batch. Unrelated jobs can still run.

## Managed execution and isolated checks

Both controls are optional. Start with the offline demo in a Ubuntu user session that supports these features.

| Command | Behavior |
|---|---|
| `./local demo --service` | Start a transient systemd user unit and require its CPU, memory and task ceilings. |
| `./local demo --isolate-checks` | Run every verification command in a fresh Bubblewrap namespace. |
| `./local demo --service --isolate-checks` | Combine both controls. |
| `./local resume JOB_ID --service` | Recover an interrupted managed demo. Add `--live` for a provider job. |

The service uses the same status, stop, event and report commands as `--background`. Choose one launch mode. AIDC prints the unit name and job ID after admission. The unit runs once, without a boot installation, auto-restart or automatic resubmission. Use `./local status JOB_ID --events` to check the outcome. A managed job needs `--service` again on resume.

The default ceilings for the whole unit are 400% CPU (four CPU equivalents), 12 GiB memory and 512 Linux tasks including threads. To change one or more limits, add the optional `service_limits` object to the existing profile. For example, `"service_limits": {"cpu_percent": 200, "memory_mib": 6144, "tasks": 256}` reduces the limits for a smaller host. The supervisor checks visible cgroup v2 ceilings before starting. Missing limits or an unavailable manager stop the launch.

A managed live worker relies on OpenCode's existing user profile and the environment available to the user manager. The launcher does not add your shell's API key, custom OpenCode configuration or proxy settings to the unit command. Keep credentials in OpenCode. Test the public smoke job in the foreground before using managed live mode.

**Verification isolation.** Each isolated check receives the verification tree at `/work`, read-only `/usr`, a fresh temporary directory, a private home and a minimal environment. Host network, home-based toolchains and user-installed dependencies are absent. AIDC tests namespace creation before dispatch. If the probe fails, it stops without rerunning the check directly. The isolation requirement is stored on the job and reapplied on resume.

### Isolate OpenCode workers

Run `./local agents --isolated` to check namespace support and all ten OpenCode profiles offline. This check uses an empty home with no provider credentials. To enable isolation for supervised planners, editing agents and reviewers, add `"isolate_workers": true` to the [AIDC profile](#laptop-profile). This setting is optional and independent of `--isolate-checks`. Use both to isolate model processes and verification. Once an isolated job starts, AIDC requires worker isolation on resume even if the profile later changes.

Each invocation uses Bubblewrap with a fresh home and temporary storage. The CLI sees its working directory, generated agent profiles, system programs, DNS and certificate files. Live calls share the host network. When present, OpenCode's standard `$XDG_DATA_HOME/opencode/auth.json` (normally under `~/.local/share`) is mounted read-only for OpenCode. Code running inside the worker can read that file. Use trusted repositories, checks and CLI binaries. Shell API keys, proxy settings, user plugins, custom OpenCode configuration and other login stores are excluded. Authentication methods requiring profile writes may fail. There is no automatic fallback to a host worker. The separate interactive `./local opencode` session uses your ordinary profile.

## Observe and recover

Run from the checkout root. Substitute the printed job identifier for `JOB_ID`.

```bash
python3 -m aidc status
python3 -m aidc status JOB_ID --events
watch -n 3 python3 -m aidc status JOB_ID
```

Use `./local status JOB_ID --events` to see the last 50 attempts with available event summaries, followed by the last 50 state transitions. First activity measures elapsed time from launching the worker to its first non-heartbeat JSON event. An error counts as activity. A short time does not establish that the model responded. Only recognized event types are named, with unknown types combined under `other`.

By default the supervisor stays in the foreground. Ctrl+C requests an orderly interruption. Add `--background` to `demo`, `smoke`, `run` or `resume` to launch a separate session. The launcher prints the job ID and log location after preflight. Exit code 0 from this launcher means the supervisor started. Check the final job state before using a patch.

```bash
./local status JOB_ID --events
./local stop JOB_ID
./local status JOB_ID
# Wait for INTERRUPTED and completion of cleanup before resuming.
./local resume JOB_ID --background
```

A stop is cooperative. A job that finishes before it observes the request can still pass. Every live CLI submission and live resume requires `--live`. Test with the public example in the foreground before considering unattended use. Background logs stay in the job directory as `supervisor.log`. Closing the terminal leaves the job running on a normal Linux session. Logout, reboot and laptop suspend can still interrupt work.

After a supervisor crash, check for surviving workers and scratch folders. For a mission created with `recover_abandoned` enabled, a subsequent `./local work --live` can reclaim it before reconciliation. This command also runs other eligible queued jobs. Use `./local reconcile` to mark abandoned jobs interrupted when the state lock is free. Reconciliation never starts a worker. Resume explicitly with the original clean source revision. Completed tasks are reused and interrupted attempts count against the budget. A finished failed job requires a new submission after you address the cause.

### Results

The printed artifacts path contains `run.db`, one subdirectory per attempted task, integration check records and, on normal completion, `report.html`. The latter is a static local report. `result.patch` is the only combined deliverable. Use it only when the job reports `PASSED`. Candidate patches may be wrong. Check the original revision, inspect the diff and apply only after review.

```bash
# Replace these paths with the printed source and artifacts paths.
repo=/absolute/path/to/your/project
patch=/absolute/path/to/artifacts/result.patch
git -C "$repo" rev-parse HEAD
git -C "$repo" apply --stat "$patch"
less "$patch"
git -C "$repo" apply --check "$patch"
```

After approving the diff on the recorded base, `git -C "$repo" apply "$patch"` writes the edits locally. AIDC does not commit or push to your project.

### Model usage and resource admission

`./local usage` summarizes retained planner and worker records by model route. The dashboard **Usage** tab breaks down the selected job by attempt. Counts come from OpenCode step events and can be incomplete, especially for interrupted or legacy runs. Unmetered invocations are excluded from totals. Reported costs are estimates from OpenCode. A missing cost appears as unknown. Use provider records for billing.

The capacity row estimates the worker ceiling from the dashboard process and local policy. Managed units may have tighter limits. The scheduler checks CPU, memory, process slots and free disk between dispatches. Falling below 1 GiB free disk interrupts pending work once active attempts finish. Free space and resume explicitly.

An optional positive integer `job_token_limit` in the AIDC profile pauses further live worker attempts when cumulative reported input plus output reaches the threshold. In-flight work may exceed it. Cache and reasoning fields are displayed separately. This is a soft admission check, with no enforcement for missing metrics or the separate planner call. Review usage and raise or remove the threshold before resuming a paused job. No threshold is configured by default.

### Daily limits across missions

The optional `daily_token_limit` and `daily_cost_limit_usd` fields in the [AIDC profile](#laptop-profile) cover supervised planning, replanning, worker attempts, debugging and review in one state directory. AIDC counts retained records by invocation start date in UTC. The token total includes input and output. Demos, verification commands, interactive OpenCode and work outside this directory are excluded. Inspect totals with `./local usage` or **Operations**.

When a threshold is reached, new live jobs stay queued. An active job may finish local checks and pauses if it needs another model call. Resume interrupted jobs explicitly after the next UTC midnight or after reviewing the limit. Missing or interrupted usage blocks further calls under either threshold. Missing cost blocks calls under a cost threshold. Parallel and in-flight calls can exceed a limit. Removing history changes the totals. Use provider billing controls for a hard spending cap.

### Laptop profile

`init` prints the state directory. An explicit `--home` takes priority, followed by `$XDG_STATE_HOME/aidc`. Otherwise the CLI uses `~/.local/state/aidc` unless that directory is absent and a local `.aidc/aidc/config.json` already exists. The only AIDC configuration file is `config.json` in that folder. Existing settings survive subsequent starts. To use a different directory, put `--home /absolute/private/path` before every subcommand.

| Field | Initial setting | Effect |
|---|---|---|
| workers | 1 or 2 | Host capacity is checked again at job launch. Choose 1 to reduce memory, heat or rate pressure. |
| daily_token_limit | Unset | Positive integer up to 10¹² input and output tokens across supervised calls per UTC day. |
| daily_cost_limit_usd | Unset | Positive reported cost threshold in USD, up to 1,000,000 per UTC day. |
| isolate_workers | Off | Require Bubblewrap for supervised OpenCode calls. See [worker isolation](#isolate-opencode-workers). |
| attempts | 2 | Total invocations per task including the first. Allowed range 1–4. Demo always uses 2, smoke always uses 1. |
| idle_seconds | 300 | Maximum silence between recognized activity events. |
| task_seconds | 1800 | Maximum time per agent invocation, including chatty loops. |
| check_seconds | 180 | Maximum time per check command. |
| model | OpenRouter Nemotron 3.5 Super VL free route | Use the exact provider/model name supported by your OpenCode installation. |
| opencode | opencode | Find the executable in PATH. For the Ubuntu Rune desktop launcher, try its bundled CLI. An explicit path overrides discovery. |

Two workers require at least four effective CPU slots, 11 GiB total RAM, 5 GiB available memory, 5 GiB of free space and at least 128 remaining Linux task slots when a limit is visible. The scheduler accounts for parent cgroups as well as the current one. These thresholds are conservative heuristics for remote inference. Larger repositories and builds need more space. At least 1 GiB free on the state volume is required for jobs. There is one active job per state directory.

### Troubleshooting

| Signal | What to check |
|---|---|
| RAW_TOOL_TEXT | Assistant text resembled a tool call. The supervisor discards this attempt and retries if allowed. It never executes that text. |
| NO_CHANGE or NO_EVENTS | Inspect the OpenCode session locally. Check model tool support, edit permissions, CLI JSON mode and the task's file list. |
| CHECK_FAILED | Read the attempt's check JSON. A short scrubbed excerpt may be sent on the next attempt. Fix any missing dependencies before rerunning. |
| IDLE_TIMEOUT or DEADLINE | Check model latency, permissions, network and whether a tool is waiting for input. Increase limits only after investigating. |
| PROFILE_READ_ONLY | Check access to OpenCode logs and state in the current environment. Use `./local doctor --runtime`. |
| STANDALONE_FAILED | The OpenCode server exited before becoming ready. Check loopback access and local OpenCode logs. |
| NETWORK_UNAVAILABLE | Check name resolution, provider connectivity and proxy settings. |
| AUTH_OR_PERMISSION | Verify the provider connection, model access and edit permissions. |
| RATE_LIMIT | Check the quota and retry time printed by `./local doctor`. Submit again after the limit clears. |
| SCOPE_VIOLATION | The worker touched unrelated tracked files, staged a symlink, changed history or submitted a patch over 4 MiB. Review the project before another run. |
| LAUNCH_ERROR | Check the executable and environment paths on this laptop. |

A recognized rate limit stops further dispatch. If the CLI includes a valid `Retry-After` header in a structured rate-limit error, AIDC saves the deadline in `cooldowns.json` in the state directory. AIDC rejects new live jobs and live resumes for that provider until the deadline. The supervisor never resubmits automatically. Without a usable header there is no cross-job delay. Offline demos and other providers remain available.

Foreground CLI exit codes are 0 for success, 1 for a finished unsuccessful job, 2 for input or setup problems and 130 for an orderly interruption. `start.sh` treats missing OpenCode as an offline-only setup after the demo passes.

Run `python3 -m unittest discover -s tests -v` for the local test suite. Read [ARCHITECTURE.md](ARCHITECTURE.md) for design and milestones, and [VERIFICATION.md](VERIFICATION.md) for test evidence and limits.
