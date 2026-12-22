# AI Development Center · 0.1.0

A local supervisor for OpenCode on a Linux laptop. Give it a small dependency graph of coding tasks and executable checks. It runs eligible tasks in parallel when resources allow, retries incomplete work within a fixed budget and leaves a reviewable Git patch.

## Start here on Ubuntu

Use a normal user account. Run these commands in the directory containing the ZIP file.

```bash
unzip AI-Development-Center-0.1.0.zip
cd ai-development-center
bash start.sh
```

You need Python 3.11 or newer with SQLite and a modern Git (2.31 or newer recommended). The supervisor uses the Python standard library. No pip packages, database server, Docker, root privileges or NVIDIA GPU are required. If the Ubuntu command line utilities are missing, install them with `sudo apt install python3 git unzip`.

The script creates a private profile if absent, runs a local demonstration and checks the OpenCode command via its help output. It does not install software, change your OpenCode configuration, access a model or require a key. Run `python3 -m aidc demo` alone to skip the OpenCode probe.

**Expected outcome.** The addition worker prints a fake tool call. The multiplication worker writes an incorrect function and claims success. Both are retried automatically. The dependent task starts after both fixes pass their tests. You should see `JOB PASSED`, three tasks and five attempts. A single worker is normal on a smaller laptop. [This example report](examples/sample-report.html) shows an offline run under a simulated two-slot resource policy. Open the HTML file locally to see its timeline.

## Verify the real connection

The packaged default is `openrouter/nvidia/nemotron-3.5-super-vl:free`. Confirm that this is the route you want in your profile. The free route has logging and data-use terms. Keep confidential code, personal data and secrets away from it. See [the provider notice](https://openrouter.ai/nvidia/nemotron-3.5-super-vl:free).

1. Use your existing OpenCode installation with OpenRouter already connected. If needed, launch `opencode`, use `/connect`, choose OpenRouter, then check `/models`. Keep API keys out of jobs, logs and AIDC configuration.
2. Run the compatibility check. The OpenCode executable must support `run --standalone --format json --agent build --model`. If OpenCode is in a custom location, set `opencode` to its absolute executable path in the profile.
3. Opt into the smoke test. It sends a generated arithmetic task using your configured provider. One worker invocation may make multiple API calls. The supervisor never adds `--auto` or expands OpenCode's permissions.

```bash
python3 -m aidc doctor
python3 -m aidc smoke --live
```

A passing smoke test requires the model to edit a file and pass a real unit test in a clean worktree. A successful `doctor` alone checks CLI compatibility only. Your existing context, compaction and reasoning settings stay with OpenCode. AIDC makes a fresh session per attempt. It never requests the full previous conversation.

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
- Use lowercase IDs starting with a letter, up to 40 characters. Digits, hyphens and underscores are allowed after the first letter. Each task must produce a nonempty change within its exact list of repository-relative files. Give each file one owner. Paths are literal, without glob expansion.
- A task sees its verified ancestors and the base commit. Make shared contracts prerequisites of their consumers. Write tests in advance and keep them outside the editable file lists.
- Each check is an array of executable and arguments, such as `["python3","-m","unittest","discover","-v"]`. Checks run in sequence from the fresh project root. Provide real checks that fail on missing functionality. Python's unittest discovery can report success when zero tests are found. Prefer named tests for task checks.
- No dependencies are installed. For a trusted Python project, activate its prebuilt virtual environment first or name its absolute Python executable in the checks. Ignored files, local virtual environments, node_modules, LFS data and submodule checkouts are absent from this snapshot. Use small projects without these dependencies for the first trial.

## Observe and recover

Run from the extracted folder in a second terminal. Substitute the printed job identifier for `JOB_ID`.

```bash
python3 -m aidc status
python3 -m aidc status JOB_ID --events
watch -n 3 python3 -m aidc status JOB_ID
```

The supervisor runs in the foreground. Keep the laptop awake and the terminal open. Ctrl+C requests an orderly stop. After a stop, resume with `python3 -m aidc resume JOB_ID` for the offline example or `python3 -m aidc resume JOB_ID --live` for real work. A hard crash can leave subprocesses or scratch folders. Inspect those before resuming. Use the same clean Git revision. Completed tasks are reused and interrupted attempts count against the budget. A finished failed job requires a new submission after you address the cause.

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

### Laptop profile

`init` prints the state directory. By default this is `~/.local/state/aidc` or `$XDG_STATE_HOME/aidc`. The only AIDC configuration file is `config.json` in that folder. Existing settings survive subsequent starts. To use a different directory, put `--home /absolute/private/path` before every subcommand.

| Field | Initial setting | Effect |
|---|---|---|
| workers | 1 or 2 | Host capacity is checked again at job launch. Choose 1 to reduce memory, heat or rate pressure. |
| attempts | 2 | Total invocations per task including the first. Allowed range 1–4. Demo always uses 2, smoke always uses 1. |
| idle_seconds | 300 | Maximum silence between recognized activity events. |
| task_seconds | 1800 | Maximum time per agent invocation, including chatty loops. |
| check_seconds | 180 | Maximum time per check command. |
| model | OpenRouter Nemotron 3.5 Super VL free route | Use the exact provider/model name supported by your OpenCode installation. |
| opencode | opencode | Find the executable in PATH or use an absolute path. |

Two workers require at least four available CPU threads, 11 GiB total RAM, 5 GiB available memory and 5 GiB of free space. These thresholds are conservative heuristics for remote inference. Larger repositories and builds need more space. At least 1 GiB free on the state volume is required for jobs. There is one active job per state directory.

### Troubleshooting

| Signal | What to check |
|---|---|
| RAW_TOOL_TEXT | Assistant text resembled a tool call. The supervisor discards this attempt and retries if allowed. It never executes that text. |
| NO_CHANGE or NO_EVENTS | Inspect the OpenCode session locally. Check model tool support, edit permissions, CLI JSON mode and the task's file list. |
| CHECK_FAILED | Read the attempt's check JSON. A short scrubbed excerpt may be sent on the next attempt. Fix any missing dependencies before rerunning. |
| IDLE_TIMEOUT or DEADLINE | Check model latency, permissions, network and whether a tool is waiting for input. Increase limits only after investigating. |
| AUTH_OR_PERMISSION or RATE_LIMIT | Verify OpenRouter credentials, edit permissions or available quota. New dispatch stops. Wait for quota recovery before restarting. |
| SCOPE_VIOLATION | The worker touched unrelated tracked files, staged a symlink, changed history or submitted a patch over 4 MiB. Review the project before another run. |
| LAUNCH_ERROR | Check the executable and environment paths on this laptop. |

CLI exit codes are 0 for success, 1 for a finished unsuccessful job, 2 for input or setup problems and 130 for an orderly interruption. `start.sh` treats missing OpenCode as an offline-only setup after the demo passes.

Run `python3 -m unittest discover -s tests -v` for the local test suite. Read [ARCHITECTURE.md](ARCHITECTURE.md) for design and milestones, and [VERIFICATION.md](VERIFICATION.md) for test evidence and limits.
