"""Small known-answer tests for the local classification protocol."""
import json
from pathlib import Path
import unittest

from aidc import evaluation as ev
from aidc.config import Problem

EXAMPLE = Path(__file__).parents[1] / "examples/evaluation"
TRAIN = (EXAMPLE / "train.csv").read_text()
TEST = (EXAMPLE / "holdout.csv").read_text()


class EvaluationTests(unittest.TestCase):
    def test_explicit_scores_and_serialized_parameters(self):
        profile, train, test = ev.prepare(TRAIN, TEST, "label")
        self.assertEqual(profile["features"], ["value"])
        self.assertEqual(profile["labels"], ["high", "low"])
        model, scores = ev.evaluate(train, test)
        self.assertEqual(scores["majority"]["accuracy"], .5)
        self.assertEqual(scores["majority"]["confusion"], [[2, 0], [2, 0]])
        self.assertAlmostEqual(scores["majority"]["macro_f1"], 1/3)
        self.assertEqual(scores["majority"]["per_class"][1]["precision"], 0)
        restored = json.loads(json.dumps(model))
        for key in ("centroid", "gaussian"):
            self.assertEqual(scores[key]["accuracy_delta"], .5)
            self.assertEqual(scores[key]["macro_f1"], 1)
            self.assertEqual(scores[key]["confusion"], [[2, 0], [0, 2]])
            self.assertEqual(ev.predict(restored["candidates"][key], [[0.0]]), [0])

    def test_holdout_cannot_change_training(self):
        _, train, test = ev.prepare(TRAIN, TEST, "label")
        _, other, extra = ev.prepare(TRAIN, "value,label\n-99999,high\n-1,low\n", "label")
        model, scores = ev.evaluate(train, test)
        other_model, other_scores = ev.evaluate(other, extra)
        self.assertEqual(model, other_model)
        self.assertEqual(model["center"], [5])
        self.assertNotEqual(scores["centroid"]["accuracy"], other_scores["centroid"]["accuracy"])

    def test_reproducible_grouped_stratification(self):
        data = TRAIN + TEST.split("\n", 1)[1] + "1,low\n3,low\n"
        first = ev.prepare(data, None, "label", 123, 30)
        self.assertEqual(first, ev.prepare(data, None, "label", 123, 30))
        profile, train, test = first
        self.assertTrue({x for x, _ in train}.isdisjoint(x for x, _ in test))
        self.assertEqual(profile["training"]+profile["holdout"], 10)
        self.assertNotEqual(profile["split"], ev.prepare(data, None, "label", 456, 40)[0]["split"])

    def test_validation(self):
        for bad in ("", "value,value\n0,low", TRAIN+"0\n", TRAIN+"nan,low\n",
                    TRAIN+"inf,low\n", TRAIN+"4,\n", TRAIN+"missing,low\n", TRAIN+'4,"no'):
            with self.subTest(bad=bad), self.assertRaises(Problem):
                ev.prepare(bad, TEST, "label")
        for bad in (TRAIN, TEST.replace("value", "other"), TEST.replace("low", "unknown"), TEST+"2.0,low\n"):
            with self.subTest(bad=bad), self.assertRaises(Problem):
                ev.prepare(TRAIN, bad, "label")
        for seed, percent in ((True, 20), (1, 50), (-1, 30), (1, 20)):
            with self.assertRaises(Problem):
                ev.prepare(TRAIN, None, "label", seed, percent)
        with self.assertRaises(Problem):
            ev.prepare(TRAIN+"0,high\n", None, "label", 7, 20)

    def test_multiclass_and_constant_column(self):
        training = "x,class,y\n1,a,0\n2,a,0\n4,b,0\n5,b,0\n7,c,0\n8,c,0\n"
        holdout = "x,class,y\n1.5,a,0\n4.5,b,0\n7.5,c,0\n"
        profile, train, test = ev.prepare(training, holdout, "class")
        self.assertEqual(profile["features"], ["x", "y"])
        model, scores = ev.evaluate(train, test)
        self.assertEqual(model["majority"], "a")
        self.assertEqual(scores["gaussian"]["correct"], 3)
        self.assertEqual(scores["centroid"]["correct"], 3)

    def test_accelerator_mismatch_rejected(self):
        _, train, test = ev.prepare(TRAIN, TEST, "label")
        with self.assertRaisesRegex(Problem, "disagree"):
            ev.evaluate(train, test, lambda params, vectors: [0]*len(vectors))

    def test_device_admission(self):
        from aidc.experiments import admit
        host = dict(cpu=1, available_mib=1024, disk_gib=1, gpu=None)
        admit(host, "cpu")
        for changed in (dict(cpu=0), dict(available_mib=767), dict(disk_gib=0)):
            with self.assertRaises(Problem):
                admit(dict(host, **changed), "cpu")
        for card in (None, dict(free_mib=200, utilization=1), dict(free_mib=2048, utilization=99)):
            with self.assertRaises(Problem):
                admit(dict(host, gpu=card), "gpu")
        admit(dict(host, gpu=dict(free_mib=1024, utilization=12)), "gpu")

    def test_cli_import_run_list_export(self):
        from contextlib import redirect_stdout
        import io
        import tempfile
        import zipfile
        from aidc.__main__ import main

        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()) as log:
            root = Path(tmp)
            cli = ["--home", str(root / "state"), "experiment"]
            self.assertEqual(main([*cli, "import", "lab", str(EXAMPLE/"train.csv"), str(EXAMPLE/"holdout.csv")]), 0)
            self.assertEqual(main([*cli, "run", "lab", "trial", "train.csv", "--holdout", "holdout.csv"]), 0)
            self.assertIn("Nearest centroid 4/4", log.getvalue())
            self.assertEqual(main([*cli, "list", "lab"]), 0)
            self.assertIn('"name": "trial"', log.getvalue())
            args = [*cli, "export", "lab", "trial", str(root/"result.zip")]
            self.assertEqual(main(args), 0)
            self.assertTrue(zipfile.is_zipfile(root/"result.zip"))
            with self.assertRaises(FileExistsError):
                main(args)
