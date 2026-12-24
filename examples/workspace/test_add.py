"""Small trusted regression suite for the dashboard's Python tests option."""
import unittest

from add import add


class Addition(unittest.TestCase):
    def test_positive(self):
        self.assertEqual(add(2, 5), 7)

    def test_negative(self):
        self.assertEqual(add(-5, -2), -7)

    def test_zero(self):
        self.assertEqual(add(0, 0), 0)
