"""Local workflow starters. Content is copied into drafts and grants no execution authority."""
import json
import re

from .spec import require


def output(name, role, check, prompt, *dependencies):
    return dict(name=name, role=role, check=check, prompt="{{objective}}\n\n" + prompt,
                depends_on=[f"task{n}" for n in dependencies])


def starter(key, label, description, *outputs, workers=1):
    return dict(id=key, version=1, builtin=True, label=label, description=description,
                outputs=list(outputs), policy=dict(workers=workers, models={}))


STARTERS = {item["id"]: item for item in (
    starter("software", "Software development", "Design the interface, implement it, then prepare tests and usage guidance.",
            output("docs/design.md", "architect", "text",
                   "Specify the public interface, constraints, failure behavior and acceptance criteria."),
            output("src/feature.py", "software", "python",
                   "Implement the agreed interface. Follow existing project conventions and handle errors explicitly.", 1),
            output("tests/test_feature.py", "qa", "python",
                   "Write independent unittest cases for the public behavior, boundaries and failure paths. Do not claim execution.", 2),
            output("docs/usage.md", "documents", "text",
                   "Document the implemented interface, setup, examples and limitations using the verified inputs.", 2),
            workers=2),
    starter("ai", "AI engineering", "Define the data contract, build a reproducible experiment and document evaluation.",
            output("data/schema.json", "data", "json",
                   "Describe input fields, labels, units and missing values using supplied evidence. Mark assumptions."),
            output("src/train.py", "ai", "python",
                   "Implement a deterministic training pipeline using the schema. Prevent leakage and keep holdout data separate.", 1),
            output("src/evaluate.py", "ai", "python",
                   "Implement held-out evaluation against a baseline. Report metrics and sample counts only when run.", 2),
            output("docs/model-card.md", "documents", "text",
                   "Describe intended use, data provenance, metrics, risks and limitations. Mark unmeasured results explicitly.", 3)),
    starter("analysis", "Data analysis", "Prepare a reproducible analysis and an independent quality assessment.",
            output("analysis/profile.json", "data", "json",
                   "Inventory the supplied data, field definitions and quality risks. Flag unknown values without guessing."),
            output("analysis/analyze.py", "data", "python",
                   "Write a reproducible analysis with explicit missing-data handling and validation of input units.", 1),
            output("analysis/validation.md", "qa", "text",
                   "Review assumptions and specify independent checks for bias, missing records and incorrect aggregates.", 2),
            output("analysis/report.md", "documents", "text",
                   "Explain the method and quality limitations. Distinguish observed evidence from proposed analysis.", 3)),
    starter("documentation", "Documentation", "Plan an audience-specific document and check claims against sources.",
            output("docs/outline.md", "documents", "text",
                   "Identify audience, key questions, supplied sources, gaps and a useful reading order."),
            output("docs/guide.md", "documents", "text",
                   "Write a clear guide using the outline and supplied evidence. Cite sources and flag missing information.", 1),
            output("docs/fact-check.md", "qa", "text",
                   "Cross-check claims, examples and references against the inputs. List unsupported claims and unresolved questions.", 2)),
    starter("qa", "Quality assurance", "Map risk to regression tests and provide repeatable verification instructions.",
            output("qa/test-plan.md", "qa", "text",
                   "Map the objective to normal, boundary, failure and regression scenarios with expected outcomes."),
            output("tests/test_regression.py", "qa", "python",
                   "Write unittest cases for the highest-risk paths without weakening existing checks. Do not claim execution.", 1),
            output("qa/runbook.md", "operations", "text",
                   "Document prerequisites, repeatable local verification steps, expected results and failure triage.", 2))
)}


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS workspace_templates("
               "name TEXT, version INTEGER, description TEXT, outputs TEXT, policy TEXT, PRIMARY KEY(name,version))")


def catalog(db):
    basic = [{k: item[k] for k in ("id", "version", "builtin", "label", "description")}
             for item in STARTERS.values()]
    rows = db.execute("SELECT name,MAX(version) FROM workspace_templates GROUP BY name ORDER BY name")
    return basic + [dict(id=name, version=n, label=name, builtin=False) for name, n in rows]


def read(db, key, version):
    require(isinstance(key, str) and type(version) is int and 1 <= version <= 2147483647,
            "Choose a workflow and revision")
    if key in STARTERS:
        require(version == STARTERS[key]["version"], "Unknown built-in workflow revision")
        return STARTERS[key]
    row = db.execute("SELECT * FROM workspace_templates WHERE name=? AND version=?", (key, version)).fetchone()
    require(row, "Unknown saved workflow revision")
    return dict(id=key, label=key, version=version, builtin=False, description=row["description"],
                outputs=json.loads(row["outputs"]), policy=json.loads(row["policy"]))


def save(db, body):
    """Call under the supervisor lock after validating the recipe against its source project."""
    name, expected, description = body["id"], body["version"], body["description"]
    require(isinstance(name, str) and re.fullmatch("[a-z][a-z0-9_-]{0,39}", name) and name not in STARTERS,
            "Use a lowercase custom workflow ID up to 40 characters")
    require(isinstance(description, str) and len(description) <= 240 and description.isprintable(),
            "Use a one-line description up to 240 characters")
    current = db.execute("SELECT MAX(version) FROM workspace_templates WHERE name=?", (name,)).fetchone()[0] or 0
    require(type(expected) is int and expected == current,
            "Workflow already exists or changed. Reload the library or choose another ID")
    db.execute("INSERT INTO workspace_templates VALUES(?,?,?,?,?)",
               (name, current+1, description, json.dumps(body["outputs"]), json.dumps(body["policy"])))
    return dict(id=name, version=current+1)
