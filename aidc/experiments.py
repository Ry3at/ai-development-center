"""Workspace experiment records and bounded dispatch of the built-in evaluator."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zipfile

from . import __version__, evaluation, gpu, missions, workspace
from .config import Problem, resources
from .spec import require
from .store import exclusive

ALGORITHMS = {"majority": "Majority class", "centroid": "Nearest centroid", "gaussian": "Gaussian naive Bayes"}


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS workspace_experiments(
        project TEXT, name TEXT, created REAL, report TEXT, digest TEXT,
        PRIMARY KEY(project,name))""")


def hardware(home):
    host = resources(home)
    return dict(cpu=host["cpu"], available_mib=int(host["available"]*1024),
                disk_gib=int(host["disk"]), gpu=gpu.status())


def admit(host, device):
    require(host["cpu"] >= 1 and host["available_mib"] >= 768 and host["disk_gib"] >= 1,
            "Free at least 768 MiB RAM and 1 GiB disk before starting an experiment")
    if device == "gpu":
        card = host["gpu"]
        require(card and card["free_mib"] >= 512 and card["utilization"] < 90,
                "GPU unavailable or busy. Require one NVIDIA GPU with 512 MiB free and utilization below 90%")


def execute(data, device, split, floor):
    request = json.dumps(dict(data=data, device=device, split=split, variance_floor=floor), ensure_ascii=False).encode()
    worker = Path(__file__).with_name("experiment_worker.py").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            proc = subprocess.run([sys.executable, "-I", "-S", "-B", str(worker)], input=request, cwd=tmp,
                                  env={"HOME": tmp, "LC_ALL": "C.UTF-8", "PATH": "/usr/bin:/bin",
                                       "CUDA_CACHE_DISABLE": "1"}, capture_output=True, timeout=35)
        except subprocess.TimeoutExpired:
            raise Problem("Experiment exceeded its time budget. Try a smaller dataset") from None
    require(proc.returncode == 0, "Local evaluator failed. Check device support and resource limits")
    try:
        report = json.loads(proc.stdout)
    except ValueError:
        raise Problem("Incomplete evaluator result") from None
    if "error" in report:
        raise Problem(report["error"])
    return report


def dataset(source, row, name):
    require(isinstance(name, str) and name.lower().endswith(".csv") and name in json.loads(row["files"]),
            "Select a CSV from this project")
    blob = workspace.git(source, "cat-file", "blob", row["base"] + ":" + name)
    require(len(blob) <= evaluation.LIMIT, "Limit each CSV to 2 MiB")
    return blob.decode("utf-8")


def command(studio, body):
    fields = {"action", "project", "base", "dataset", "holdout", "target", "seed", "percent"}
    run = body.get("action") == "run_experiment"
    if run:
        fields.update({"name", "device", "split", "variance_floor"})
    require(set(body) == fields and (run or body["action"] == "validate_experiment"),
            "Invalid experiment fields")
    device, split = body.get("device", "cpu"), body.get("split")
    require(isinstance(body["target"], str) and 1 <= len(body["target"]) <= 80,
            "Choose a class column")
    floor = body.get("variance_floor")
    require(body["holdout"] is None or isinstance(body["holdout"], str), "Choose a holdout file")
    require(all(body[k] is None or type(body[k]) is int for k in ("seed", "percent")), "Invalid split options")
    if run:
        require(type(floor) in (float, int) and floor in (1e-9, 0.0001, 0.01, 0.1, 1),
                "Select a supported variance floor")
        require(isinstance(body["name"], str) and re.fullmatch("[a-z][a-z0-9_-]{0,39}", body["name"]),
                "Use a lowercase experiment ID up to 40 characters")
        require(device in ("cpu", "gpu") and isinstance(split, str) and re.fullmatch("[0-9a-f]{64}", split),
                "Validate the split and choose CPU or GPU scoring")
    with exclusive(studio.home), missions.database(studio.home, write=True) as db:
        source, row = studio.project(db, body["project"])
        require(row["base"] == body["base"], "Stale project revision")
        if run:
            require(not db.execute("SELECT 1 FROM workspace_experiments WHERE project=? AND name=?",
                                   (row["name"], body["name"])).fetchone(), "Experiment ID already used")
        host = hardware(studio.home)
        admit(host, device)
        data = dict(data=dataset(source, row, body["dataset"]), target=body["target"],
                    seed=body["seed"], percent=body["percent"], holdout=None)
        if body["holdout"] is not None:
            require(body["holdout"] != body["dataset"], "Choose a different holdout file")
            data["holdout"] = dataset(source, row, body["holdout"])
        report = execute(data, device, split, floor)
        if not run:
            return dict(profile=report["profile"], hardware=host)
        report.update(project=row["name"], base=row["base"], name=body["name"], created=time.time(),
                      dataset=body["dataset"], test_file=body["holdout"], device=device, version=__version__,
                      hardware=host, variance_floor=floor)
        raw = json.dumps(report, sort_keys=True, allow_nan=False)
        checksum = evaluation.digest(raw)
        db.execute("INSERT INTO workspace_experiments VALUES(?,?,?,?,?)",
                   (row["name"], body["name"], report["created"], raw, checksum))
        return public(report, checksum)


def public(report, checksum):
    return {**{k: v for k, v in report.items() if k != "model"}, "digest": checksum}


def verified(row, project, name):
    require(row, "Experiment not found in this project")
    require(evaluation.digest(row["report"]) == row["digest"], "Experiment record changed. Cannot verify measurements")
    report = json.loads(row["report"])
    require(report["name"] == name and report["project"] == project, "Experiment binding changed")
    return report


def catalog(home, project):
    history = []
    with missions.database(home) as db:
        require(db.execute("SELECT 1 FROM workspaces WHERE name=?", (project,)).fetchone(),
                "Unknown workspace project")
        rows = db.execute("SELECT * FROM workspace_experiments WHERE project=? ORDER BY created DESC", (project,))
        for row in rows:
            report = verified(row, project, row["name"])
            profile = report["profile"]
            history.append(dict(name=report["name"], created=report["created"], dataset=report["dataset"],
                                target=profile["target"], device=report["device"], split=profile["split"],
                                count=profile["holdout"], variance_floor=report["variance_floor"],
                                accuracy={k: score["accuracy"] for k, score in report["scores"].items()}))
    return dict(hardware=hardware(home), history=history)


def read(home, project, name, *, download=False):
    with missions.database(home) as db:
        row = db.execute("SELECT * FROM workspace_experiments WHERE project=? AND name=?",
                         (project, name)).fetchone()
        report = verified(row, project, name)
        return archive(report, row["digest"]) if download else public(report, row["digest"])


def card(report):
    profile, scores = report["profile"], report["scores"]
    lines = [f"# Model card for {report['name']}", "", f"Project {report['project']} at Git revision {report['base']}.",
             f"AIDC {report['version']} with {profile['protocol']}.",
             "", "## Data and method", "",
             f"The training split contains {profile['training']} examples. The holdout has {profile['holdout']}.",
             f"The data has {len(profile['features'])} numeric features and {len(profile['labels'])} classes.",
             "The majority baseline uses training frequencies. The candidates use training-only standardization.",
             "Nearest centroid uses squared Euclidean distance. Gaussian naive Bayes uses empirical class priors.",
             f"The Gaussian variance floor was {report['variance_floor']} in standardized feature space.",
             "Equal scores resolve to the first label in lexical order.",
             "A separate CSV supplied the holdout." if report["test_file"] else
             f"Stratified split with seed {profile['seed']} targeted {profile['percent']}% of distinct vectors per class.",
             "Scoring ran on the GPU with CPU agreement." if report["device"] == "gpu" else "Scoring ran on the CPU.",
             "", "## Held-out results", "", "| Model | Correct | Accuracy | Macro F1 | Change vs baseline |",
             "|---|---:|---:|---:|---:|"]
    for key, title in ALGORITHMS.items():
        s = scores[key]
        delta = f"{100*s['accuracy_delta']:+.2f} pp" if key != "majority" else "Reference"
        lines.append(f"| {title} | {s['correct']}/{s['count']} | {s['accuracy']:.2%} | {s['macro_f1']:.4f} | {delta} |")
    lines += ["", "## Limitations", "",
              "Use these measurements for exploratory classification on this exact split only.",
              "The overlap check catches identical feature vectors. It cannot detect related subjects, future data or label leakage.",
              "Small samples and repeated selection on the holdout can overstate performance. Use independent data before deployment.",
              "", "## Evidence", "", f"Split SHA-256 `{profile['split']}`.",
              "See metrics.json for file digests, class names, sample counts, resource use and confusion matrices.",
              "Matrices use actual classes as rows and predicted classes as columns in the recorded label order.",
              "Model parameters are in model.json. Subtract center and divide by spread elementwise.",
              "For each class, minimize offset plus the sum of weight times squared distance from mean across features.", ""]
    return "\n".join(lines)


def archive(report, checksum):
    model = dict(report["model"], features=report["profile"]["features"], target=report["profile"]["target"],
                 protocol=report["profile"]["protocol"], split=report["profile"]["split"])
    files = {"model-card.md": card(report).encode(),
             "metrics.json": json.dumps(public(report, checksum), indent=2, sort_keys=True).encode(),
             "model.json": json.dumps(model, indent=2, sort_keys=True).encode()}
    files["SHA256SUMS"] = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                                  for name, data in files.items()).encode()
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for name, data in files.items():
            out.writestr(name, data)
    return buffer.getvalue()


def arguments(sub):
    cmd = sub.add_parser("experiment", help="train and compare local CSV classifiers without a provider")
    ops = cmd.add_subparsers(dest="operation", required=True)
    for action in ("import", "list", "run", "export"):
        op = ops.add_parser(action)
        op.add_argument("project", help="workspace project ID")
        if action == "import":
            op.add_argument("files", nargs="+", type=Path, help="selected training and holdout CSVs")
        if action in ("run", "export"):
            op.add_argument("name", help="experiment ID")
        if action == "export":
            op.add_argument("destination", type=Path, help="new ZIP file")
        if action == "run":
            op.add_argument("dataset", help="CSV path inside the snapshot")
            op.add_argument("--target", default="label")
            op.add_argument("--holdout", help="a separate CSV path inside the snapshot")
            op.add_argument("--seed", type=int)
            op.add_argument("--percent", type=int, choices=[20, 30, 40])
            op.add_argument("--gpu", action="store_true", help="require OpenCL scoring with a CPU cross-check")
            op.add_argument("--variance-floor", type=float, default=1e-9, choices=[1e-9, 0.0001, 0.01, 0.1, 1])


def cli(home, args):
    import base64
    from .studio import Studio

    studio = Studio(home, ())
    if args.operation == "import":
        files = []
        total = 0
        require(len(args.files) <= 64, "Select up to 64 CSV files")
        for path in args.files:
            require(path.suffix.lower() == ".csv" and not path.is_symlink() and path.is_file()
                    and path.stat().st_size <= evaluation.LIMIT, "Select regular CSV files up to 2 MiB each")
            raw = path.read_bytes()
            total += len(raw)
            require(total <= 16*1024**2, "Limit the selected files to 16 MiB")
            files.append(dict(name=path.name, data=base64.b64encode(raw).decode()))
        studio.command(dict(action="import", project=args.project, files=files))
        print("Created local workspace", args.project)
    elif args.operation == "list":
        results = catalog(home, args.project)
        print(json.dumps(results, indent=2))
    elif args.operation == "export":
        data = read(home, args.project, args.name, download=True)
        with args.destination.open("xb") as stream:
            stream.write(data)
        print("Exported", args.destination)
    else:
        with missions.database(home) as db:
            _, row = studio.project(db, args.project)
        params = dict(project=args.project, base=row["base"], dataset=args.dataset, holdout=args.holdout,
                      target=args.target, seed=args.seed, percent=args.percent)
        if args.holdout is None:
            params.update(seed=42 if args.seed is None else args.seed, percent=args.percent or 20)
        profile = command(studio, dict(params, action="validate_experiment"))["profile"]
        result = command(studio, dict(params, action="run_experiment", name=args.name, split=profile["split"],
                                      variance_floor=args.variance_floor, device="gpu" if args.gpu else "cpu"))
        print("Split", profile["split"], "training", profile["training"], "holdout", profile["holdout"])
        for key, title in ALGORITHMS.items():
            score = result["scores"][key]
            print(title, f"{score['correct']}/{score['count']}", f"accuracy {score['accuracy']:.2%}",
                  f"macro F1 {score['macro_f1']:.4f}")
        print(result["device"], result["usage"])
    return 0
