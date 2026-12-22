"""Public toy classifier acceptance tests. Keep outside editable targets."""
import csv
import json
from pathlib import Path
import unittest


class Experiment(unittest.TestCase):
    def test_data(self):
        with open("train.csv", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows, [["value", "label"], ["0", "low"], ["2", "low"],
                                ["8", "high"], ["10", "high"]])

    def test_model(self):
        from classifier import predict
        self.assertEqual(predict([(1, "z"), (3, "z"), (9, "a")], 5), "z")
        self.assertEqual(predict([(1, "z"), (3, "z"), (9, "a")], 5.5), "a")
        self.assertEqual(predict([(0, "x"), (6, "y"), (8, "z")], 7.5), "z")
        with self.assertRaises(ValueError):
            predict([], 5)

    def test_metrics(self):
        from classifier import predict
        with open("train.csv", newline="") as stream:
            rows = [(float(r["value"]), r["label"]) for r in csv.DictReader(stream)]
        holdout = [(1, "low"), (3, "low"), (7, "high"), (9, "high")]
        hits = sum(predict(rows, x) == label for x, label in holdout)
        self.assertEqual(hits, 4)
        self.assertEqual(json.loads(Path("metrics.json").read_text()),
                         {"correct": hits, "count": len(holdout)})

    def test_card(self):
        text = Path("model-card.md").read_text().lower()
        self.assertTrue(text.startswith("# "))
        for phrase in ("synthetic", "centroid", "4/4", "limitation"):
            self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
