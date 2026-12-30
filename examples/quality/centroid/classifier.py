"""Replace this placeholder predictor with a one-dimensional nearest-centroid rule."""


def predict(x, groups):
    if not groups:
        raise ValueError("empty training data")
    return sorted(groups)[0]
