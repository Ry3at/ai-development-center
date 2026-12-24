"""Reproducible, local classification. Fitting never receives the holdout rows."""
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
import math
from statistics import fmean, pstdev

from .config import Problem
from .spec import require

VERSION = "classification-v1"
LIMIT = 2 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def read_csv(text, target):
    require(len(text.encode("utf-8")) <= LIMIT, "Limit each CSV to 2 MiB")
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    records = []
    try:
        columns = [cell.strip() for cell in next(reader, [])]
        require(2 <= len(columns) <= 33 and len(set(columns)) == len(columns)
                and all(0 < len(c) <= 80 and c.isprintable() for c in columns),
                "Use unique headers, one class column and 1 to 32 numeric features")
        require(target in columns, "Class column missing from CSV header")
        pos = columns.index(target)
        for row in reader:
            require(len(records) < 10000, "Limit each CSV to 10,000 rows")
            require(len(row) == len(columns), f"Incorrect column count at line {reader.line_num}")
            label = row.pop(pos).strip()
            require(0 < len(label) <= 80 and label.isprintable(), f"Invalid class at line {reader.line_num}")
            try:
                vector = tuple(map(float, row))
            except ValueError:
                raise Problem(f"Non-numeric or missing feature at line {reader.line_num}") from None
            require(all(math.isfinite(x) and abs(x) <= 1e12 for x in vector),
                    f"Use finite feature values within ±1 trillion at line {reader.line_num}")
            records.append((vector, label))
    except csv.Error:
        raise Problem(f"Malformed CSV at line {reader.line_num}") from None
    require(records, "Expected data below the CSV header")
    return columns, records


def partition(rows, seed, percent):
    """Stable stratified split, keeping repeated feature vectors together."""
    require(type(seed) is int and 0 <= seed <= 2147483647 and type(percent) is int and percent in (20, 30, 40),
            "Use a nonnegative 32-bit signed seed and a 20, 30 or 40 percent holdout")
    groups = defaultdict(dict)
    seen = {}
    for vector, label in rows:
        require(seen.setdefault(vector, label) == label, "Identical feature vectors have conflicting labels")
        groups[label].setdefault(vector, []).append((vector, label))
    train, test = [], []
    for label in sorted(groups):
        block = groups[label]
        keys = sorted(block, key=lambda x: digest(json.dumps([seed, x])))
        require(len(keys) >= 3, "Automatic splitting needs three distinct feature vectors per class")
        n = min(len(keys)-2, max(1, round(len(keys)*percent/100)))
        for i, vector in enumerate(keys):
            (test if i < n else train).extend(block[vector])
    return train, test


def prepare(data, holdout, target, seed=None, percent=None):
    columns, rows = read_csv(data, target)
    if holdout is None:
        train, test = partition(rows, seed, percent)
    else:
        require(seed is None and percent is None, "A separate holdout takes no split options")
        headers, test = read_csv(holdout, target)
        require(columns == headers, "The training and holdout headers must match in order")
        train = rows
    training = Counter(label for _, label in train)
    testing = Counter(label for _, label in test)
    require(2 <= len(training) <= 16 and min(training.values()) >= 2,
            "Use 2 to 16 classes with at least two training examples per class")
    require(training.keys() == testing.keys(), "Both sets must cover the same classes")
    require({x for x, _ in train}.isdisjoint(x for x, _ in test),
            "Training and holdout share feature vectors. Remove overlap before scoring")
    labels = sorted(training)
    profile = dict(protocol=VERSION, target=target, features=[c for c in columns if c != target],
                   labels=labels, training=len(train), holdout=len(test),
                   distribution=[dict(label=k, training=training[k], holdout=testing[k]) for k in labels],
                   source_sha256=digest(data), holdout_sha256=digest(holdout) if holdout is not None else None,
                   seed=seed, percent=percent)
    profile["split"] = digest(json.dumps([VERSION, columns, target, train, test], separators=(",", ":")))
    return profile, train, test


def scale(vector, center, spread):
    return [(v-c)/s for v, c, s in zip(vector, center, spread, strict=True)]


def fit(train, variance_floor=1e-9):
    """Both candidates minimize offset + sum(weight * (x - mean)^2) per class."""
    center, spread = [], []
    for column in zip(*(v for v, _ in train)):
        center.append(fmean(column))
        spread.append(max(pstdev(column), 1e-12))
    groups = defaultdict(list)
    for vector, label in train:
        groups[label].append(scale(vector, center, spread))
    labels = sorted(groups)
    majority = max(labels, key=lambda k: len(groups[k]))
    centroid, gaussian = [], []
    for label in labels:
        columns = list(zip(*groups[label]))
        means = list(map(fmean, columns))
        variances = [max(pstdev(col)**2, variance_floor) for col in columns]
        prior = len(groups[label]) / len(train)
        centroid.append(dict(mean=means, weight=[1.0]*len(means), offset=0.0))
        gaussian.append(dict(mean=means, weight=[1/v for v in variances],
                             offset=sum(map(math.log, variances))-2*math.log(prior)))
    return dict(center=center, spread=spread, labels=labels, majority=majority, variance_floor=variance_floor,
                candidates=dict(centroid=centroid, gaussian=gaussian))


def predict(params, vectors):
    result = []
    for vector in vectors:
        scores = []
        for cls in params:
            score = cls["offset"]
            for x, mean, weight in zip(vector, cls["mean"], cls["weight"], strict=True):
                score += (x-mean)*(x-mean)*weight
            scores.append(score)
        result.append(min(range(len(scores)), key=scores.__getitem__))
    return result


def metrics(labels, truth, predicted):
    matrix = [[0]*len(labels) for _ in labels]
    for actual, guess in zip(truth, predicted, strict=True):
        matrix[actual][guess] += 1
    per_class = []
    for i, label in enumerate(labels):
        hits = matrix[i][i]
        count = sum(matrix[i])
        guesses = sum(r[i] for r in matrix)
        per_class.append(dict(label=label, support=count, precision=hits/guesses if guesses else 0,
                              recall=hits/count, f1=2*hits/(count+guesses)))
    correct = sum(row[i] for i, row in enumerate(matrix))
    return dict(correct=correct, count=len(truth), accuracy=correct/len(truth),
                macro_f1=fmean(c["f1"] for c in per_class), per_class=per_class, confusion=matrix)


def evaluate(train, test, accelerator=None, variance_floor=1e-9):
    model = fit(train, variance_floor)
    labels = model["labels"]
    truth = [labels.index(label) for _, label in test]
    vectors = [scale(x, model["center"], model["spread"]) for x, _ in test]
    baseline = metrics(labels, truth, [labels.index(model["majority"])]*len(test))
    scores = {"majority": baseline}
    for key, params in model["candidates"].items():
        predictions = predict(params, vectors)
        if accelerator:
            gpu = accelerator(params, vectors)
            require(gpu == predictions, "GPU and CPU predictions disagree. No result published")
            predictions = gpu
        scores[key] = metrics(labels, truth, predictions)
        scores[key]["accuracy_delta"] = scores[key]["accuracy"]-baseline["accuracy"]
    return model, scores
