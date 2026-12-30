import pytest
from classifier import predict


def test_low():
    assert predict(1, {"a": [0, 2], "b": [8, 10]}) == "a"


def test_high():
    assert predict(9, {"a": [0, 2], "b": [8, 10]}) == "b"


def test_tie():
    assert predict(5, {"b": [8, 10], "a": [0, 2]}) == "a"


def test_empty():
    with pytest.raises(ValueError):
        predict(1, {})
