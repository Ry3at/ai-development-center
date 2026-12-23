# Running specialist teams with AIDC and OpenCode

Use AIDC to coordinate the job. Use OpenCode to plan, edit, or review individual assignments. AIDC records each attempt in SQLite, validates dependencies, runs trusted checks and leaves the final patch for your review. Everything in the first walkthrough runs locally until you explicitly opt into inference.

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
